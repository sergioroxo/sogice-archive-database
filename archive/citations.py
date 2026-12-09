"""Cited claims and reference entries (rule citations/v1, Sérgio's W2, accepted 9 Dec 2026).

In his week-2 sample Sérgio moved the speaker of three statements whose words come from a cited work: the cited
work became the speaker and the citing author the intermediary (items 1, 2 and 4: a resource-list entry, a claim
followed by note [30], and one followed by "(Fredriksen-Goldsen … 2015; Herrick et al., 2013)"). He accepted: "a
software rule does what you did, on all of them, each an undoable decision; entries of a reference list become cites
records instead of statements. A summary written against the cited work (item 10) stays the summariser's."
Software only, no model; citations and entries are found by their shape.

**Cited claims** (``cited_claims``). A reader statement in the author's own voice (editorial narration, or the
source's claim with no named speaker, no quoted party) that carries a citation:

- an *author–year* citation right after the quote (closing punctuation at most between) or ending it:
  "(Austin, Herrick, & Proescholdbell, 2016)", "(Kim and Kim, 2021)", "(Williams Institute, 2016; Power et al.,
  2014)". Names and years only: "(Grand Rapids: Zondervan, 2015)" and "(Fall 2016)" are not citations;
- a *note marker* ("[30]", a superscript) that the note-marker resolver (``archive/notes.py``, rule notes/v1)
  ties to one note naming a work. A marker whose note cannot be found is left as it is and counted: the cited work
  cannot be named.

The statement then reads as Sérgio's rulings do: speaker the cited work (the citation as written, or the note's
words), intermediary the citing author (the speaker it had), attribution ``paraphrase_attributed``; the stance is
unchanged. Left alone: a statement whose speaker already names the cited author (the reader gave the cited work
as speaker); a quote in the first person or about the author's own study ("We used…", "Our analysis…"), one whose
subject is a work ("The paper looked at…", "an article … entitled", "in contrast to another study") and one citing
several works inside it (``about_the_work``); a quote that names the cited author itself ("Spitzer (2003) found…", "Kirk and Madsen
propose…"): those are the author's account of the work, for or against it, and stay the summariser's (item 10); a
note longer than ``MAX_NOTE`` characters (an explanatory note, not a work's name); disputed statements (they wait
for review) and records a person has ruled on.

**Reference entries** (``reference_entries``). A reader statement in the source's own voice whose words are an
entry of a reference or resource list:

- inside a note or reference list the resolver finds under a Notes, References, Sources, Bibliography… heading
  (``notes.find_lists``), the entry being the note that holds the quote;
- or a line shaped as an entry: "Surname, I. (1999). Title. Journal, 9(3), 1–2."; "Name Name, Title (Place:
  Publisher, 1999)"; "Surname, First. “Title.”" with a year; "Title (2020)" followed by "Book by …" or an address
  (item 1's resource list). The quote covers most of the line.

Each entry becomes, as a note does under notes/v1, a usage (the entry's words, located by software, the source's
own narration) and a relation ``<this source> cites <the entry>``; an entry notes/v1 (or an earlier run) already
recorded is linked, not made again. The reader statement is superseded, its decision naming the relation.

Every change is a decision under ``rule:citations/v1``; ``python -m archive citations --undo RUN_ID`` reverses a run
(``archive.rule_runs``). Statements this rule changed are left alone next time, so running it again does nothing
new except on readings made since.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from . import notes
from .db import canonical_json, record_decision, utc_now
from .passages import sha256_text

RULE = "citations/v1"
ACTOR_ID = f"rule:{RULE}"
JOB = "citations"
OWN_VOICE = ("editorial_narration", "source_claim_without_named_speaker")
MAX_NOTE = 400              # a longer note explains more than it names: the cited work is not clear
MIN_COVER = 0.6             # share of an entry line a reader's quote covers
MAX_LINE = 400              # an entry line is no longer than this
MAX_GAP = 3                 # closing punctuation between a quote and the citation after it
# what a note marker looks like ("[3]", a superscript, "retracted.1"): only then is the note resolver asked
MARKERISH = re.compile(r"\[\d{1,3}\]|[⁰¹²³⁴⁵⁶⁷⁸⁹]|(?<=[A-Za-z.,;:!?\"”’)])\d{1,3}\b")

# --------------------------------------------------------------------------- author–year citations

_YEAR = r"(?:1[6-9]\d\d|20\d\d)[a-z]?"
_SURNAME = r"[A-Z][\w'’\-]+(?:\s(?:van|von|de|der|del|da|di|du|le|la|dos|das)\s[A-Z][\w'’\-]+)?"
_NAMES = (rf"{_SURNAME}(?:(?:,\s|\s(?:&|and)\s|,\s(?:&|and)\s){_SURNAME})*"
          r"(?:,?\s(?:et\sal\.?|and\scolleagues|and\sothers))?")
_NOT_A_NAME = (r"(?!(?:Spring|Summer|Fall|Autumn|Winter|January|February|March|April|May|June|July|August|"
               r"September|October|November|December|Issue|Vol|Volume|No|Edition|Updated|Revised|Accessed|Retrieved|"
               r"Published|Copyright|Est|Founded|Since|Circa|Ca|In|By|From|Before|After|Until|Through)\b)")
_BODY = r"[A-Z][\w&'’\-]+(?:\s(?:of|for|and|on|the|&)?\s?[A-Z][\w&'’\-]+){0,6}"
_ONE = (rf"(?:(?:see|see\salso|e\.g\.|cf\.|as\scited\sin|also|reviewed\sin)\,?\s)?{_NOT_A_NAME}(?:{_NAMES}|{_BODY}),?\s"
        rf"{_YEAR}(?:,\s{_YEAR})*(?:,\s(?:p|pp)\.\s?\d+(?:[-–]\d+)?)?")
CITATION = re.compile(rf"\((?:{_ONE})(?:;\s*(?:{_ONE}))*\)")
_AFTER = re.compile(rf"^[\"”’'.,;:)]{{0,{MAX_GAP}}}\s?(?P<c>{CITATION.pattern})")
_ENDING = re.compile(rf"(?P<c>{CITATION.pattern})[\"”’'.,;:]{{0,2}}$")
_NOT_SURNAMES = {"see", "also", "cf", "et", "al", "and", "the", "of", "for", "on", "as", "cited", "in", "reviewed",
                 "institute", "association", "american", "national", "university", "center", "centre", "society",
                 "foundation", "council", "organization", "organisation", "world", "health", "department"}


def flat(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def author_year(passage: str, start: int, end: int) -> tuple[str, int, int] | None:
    """The author–year citation right after a quote (closing punctuation at most between) or ending it: (the
    citation as written, its start, its end in the passage), or None."""
    m = _AFTER.match(passage[end:end + 600])
    if m:
        return m.group("c"), end + m.start("c"), end + m.end("c")
    m = _ENDING.search(passage[start:end])
    if m:
        return m.group("c"), start + m.start("c"), start + m.end("c")
    return None


def cited_names(citation: str) -> set[str]:
    """The surnames (and body names) a citation gives, folded: the words that would name the cited work."""
    words = re.findall(r"[A-Z][\w'’\-]+", citation)
    return {w.casefold() for w in words if len(w) >= 3 and w.casefold() not in _NOT_SURNAMES}


def names_the_cited(quote_without_citation: str, names: set[str]) -> bool:
    """The quote names the cited author itself: an account of the work (item 10), which stays the summariser's."""
    words = {w.casefold() for w in re.findall(r"[\w'’\-]+", quote_without_citation)}
    return bool(words & names)


_OWN_WORK = re.compile(r"\b(?:we|our|us|this (?:study|paper|article|report|review|chapter|book|survey|analysis|research)|"
                       r"the (?:present|current) (?:study|paper|article|report|review|analysis|research)|"
                       r"(?:was|were) (?:applied|used|chosen|selected) (?:to|as|for|because))\b", re.I)
_ABOUT_A_WORK = re.compile(r"\b(?:(?:the|this|that|these|those|one|another|a|an|their|his|her|its|each|both|either|"
                           r"neither) (?:study|studies|article|articles|paper|papers|report|review|book|survey|trial|"
                           r"commentary|commentaries|chapter|analysis|sample|authors?)|entitled|titled|"
                           r"in (?:\w+ )?contrast|contrary to|unlike|adapted from|based on an? (?:item|scale|measure|"
                           r"question)|published|findings of|mis-?cited|often cited|cited as)\b", re.I)


def about_the_work(quote_without_citation: str) -> str | None:
    """Why the quote is the author's own words about a work or about their own study, which stay the summariser's
    (item 10), or None: first person or this study ("We used Question 9…", "Our analysis…"); a work as the subject
    ("The paper looked at…", "an article … entitled", "in marked contrast to … another study"); several works
    cited inside it ("higher than in Canada (Salway et al., 2020) and the USA (Blosnich…)")."""
    if _OWN_WORK.search(quote_without_citation):
        return "own_work"
    if _ABOUT_A_WORK.search(quote_without_citation):
        return "about_a_work"
    if CITATION.search(quote_without_citation) or MARKERISH.search(quote_without_citation):
        return "several_works"
    return None


# --------------------------------------------------------------------------- reference entries by shape

_ENTRY_LEAD = r"(?:\d{1,3}[.)]?\s+|[⁰¹²³⁴⁵⁶⁷⁸⁹]+\s*|[-•*]\s+)?"
_AUTHOR_YEAR = re.compile(rf"^{_ENTRY_LEAD}[A-Z][\w'’\-]+(?: [A-Z][\w'’\-]+)?,\s+(?:[A-Z]\.\s?(?:-?[A-Z]\.\s?)?){{1,3}}"
                          rf".*?\(?{_YEAR}\)?[.,]", re.S)
_PUBLISHER = re.compile(rf"\([A-Z][^()]*:\s[^()]+,\s*{_YEAR}\)")
_JOURNAL = re.compile(rf"\bdoi\b|\bvol\.\s?\d|\bpp?\.\s?\d|\b\d+\s?\(\d+\)\s?[:,]\s?\d|\b\d{{1,3}}:\d+[-–]\d+|"
                      rf"Journal of|\bISBN\b|\bPress\b|\bPublish", re.I)
_TITLE_SENTENCE = re.compile(r"[.?!]\s[A-Z“\"][^.]{5,}[.?!]")
_NAME_TITLE_PUBLISHER = re.compile(rf"^{_ENTRY_LEAD}(?:[A-Z][\w'’.\-]+ ){{1,3}}[A-Z][\w'’\-]+, .{{5,}}"
                                   rf"\([A-Z][^()]*:\s[^()]+,\s*{_YEAR}\)", re.S)
_SURNAME_FIRST_QUOTED = re.compile(rf"^{_ENTRY_LEAD}[A-Z][\w'’\-]+, [A-Z][\w.'’\-]+(?: [A-Z][\w.'’\-]+)?\. [“\"]")
_TITLE_YEAR = re.compile(rf"^[A-Z0-9“\"].{{8,180}}\s\({_YEAR}\)\.?$", re.S)
_BY_LINE = re.compile(r"^(?:Book by |Books? by |By |Edited by |https?://|www\.|[a-z0-9.-]+\.(?:com|org|net)/)", re.I)
_ENTRY_START = re.compile(rf"^{_ENTRY_LEAD}[A-Z][\w'’\-]+,\s+[A-Z]|^\d{{1,3}}[.)]\s|^[⁰¹²³⁴⁵⁶⁷⁸⁹]|^[-•*]\s")
_FINISHED = re.compile(r"(?:[.)\]”\"]|\d|/\S*)\s*$")


def entry_shape(line: str, next_line: str = "") -> str | None:
    """What kind of reference entry a line is (None if it reads as prose)."""
    line = line.strip()
    if not line or len(line) > MAX_LINE:
        return None
    if _AUTHOR_YEAR.match(line) and (_JOURNAL.search(line) or _PUBLISHER.search(line) or _TITLE_SENTENCE.search(line)):
        return "author_year"
    if _NAME_TITLE_PUBLISHER.match(line):
        return "name_title_publisher"
    if _SURNAME_FIRST_QUOTED.match(line) and re.search(_YEAR, line):
        return "surname_first_title"
    if _TITLE_YEAR.match(line) and _BY_LINE.match(next_line.strip()):
        return "title_year_by"
    return None


def _line_span(text: str, start: int, end: int) -> tuple[int, int]:
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    return a, len(text) if b < 0 else b


def entry_line(text: str, start: int, end: int) -> tuple[int, int, str] | None:
    """The reference entry a quote is (its start, end and shape in the passage), or None. The entry runs over the
    lines the quote touches and, while it reads as unfinished, the lines after it (up to three); a "Book by" line
    under a title is part of it."""
    a, b = _line_span(text, start, end)
    line = text[a:b]
    if not line.strip():
        return None
    cover = len(re.sub(r"\s", "", text[start:end])) / max(1, len(re.sub(r"\s", "", line)))
    if cover < MIN_COVER:
        return None
    nxt_a = b + 1
    nxt_b = text.find("\n", nxt_a)
    nxt_b = len(text) if nxt_b < 0 else nxt_b
    next_line = text[nxt_a:nxt_b] if nxt_a <= len(text) else ""
    shape = entry_shape(line, next_line)
    if shape is None:
        return None
    if shape == "title_year_by":
        if re.match(r"^(?:Books? by |By |Edited by )", next_line.strip(), re.I):
            b = nxt_b
        return a, b, shape
    for _ in range(3):                              # an entry the page breaks over lines
        if _FINISHED.search(text[a:b]) or b >= len(text):
            break
        nxt_b = text.find("\n", b + 1)
        nxt_b = len(text) if nxt_b < 0 else nxt_b
        following = text[b + 1:nxt_b]
        if not following.strip() or _ENTRY_START.match(following.strip()):
            break
        b = nxt_b
    return a, b, shape


def entry_label(entry: str) -> str:
    """The entry as the relation names it: spaces folded, without its number or bullet."""
    return re.sub(rf"^{_ENTRY_LEAD}", "", flat(entry)).strip().rstrip(" ;,")


# --------------------------------------------------------------------------- the readers' statements

def statements(conn: sqlite3.Connection, source_id: str) -> list[dict]:
    """The readers' standing, located statements in a source (its merged copies too), not disputed, with their
    passage. Evidence-only usages of relations (no stance, no attribution) are not statements."""
    from .names import _family
    family = _family(conn, source_id)
    marks = ",".join("?" for _ in family)
    return [dict(r) for r in conn.execute(
        f"""SELECT u.id, u.passage_id, u.char_start, u.char_end, u.quote, u.speaker, u.quoted_party, u.intermediary,
                   u.attribution_mode, u.stance, u.review_state, u.language, p.version_id, p.text AS passage_text,
                   p.sequence FROM source_version v CROSS JOIN passage p ON p.version_id = v.id
            CROSS JOIN usage u ON u.passage_id = p.id JOIN run r ON r.id = u.run_id AND r.role = 'reading'
            WHERE v.source_id IN ({marks}) AND +u.entity_id IS NULL AND +u.concept_id IS NULL
            AND u.char_start IS NOT NULL AND u.review_state NOT IN ('rejected', 'superseded', 'disputed')
            AND NOT (u.stance = 'not_applicable' AND u.attribution_mode = 'unknown'
                     AND EXISTS (SELECT 1 FROM relation_usage ru WHERE ru.usage_id = u.id))
            ORDER BY p.sequence, u.char_start""", family)]


def _handled(conn: sqlite3.Connection, usage_id: str) -> bool:
    """Ruled on by a person, or by this rule before: left alone."""
    from .reconcile import _effective_last
    last = _effective_last(conn, "usage", usage_id, skip_audits=True)
    return bool(last) and last["action"] != "propose" and (not last["actor_id"].startswith("rule:")
                                                           or last["actor_id"] == ACTOR_ID)


@dataclass
class Entry:
    passage_id: str
    start: int                  # in the passage
    end: int
    shape: str                  # note list style (arrow, numbered, bullet) or a line shape
    heading: str = ""
    number: int | None = None

    @property
    def key(self) -> tuple:
        return self.passage_id, self.start, self.end


def _note_lists(text: str) -> list:
    if not re.search(r"(?im)^[ \t#*\-–—\d.]*(?:notes?|end\s?notes?|foot\s?notes?|references?|sources?|bibliography|"
                     r"works\s+cited|citations?|literature)\b", text):
        return []
    return notes.find_lists(text)


def find_entries(conn: sqlite3.Connection, rows: list[dict]) -> dict[str, Entry]:
    """{statement id: the reference entry it is} for the statements in the source's own voice that are entries."""
    found: dict[str, Entry] = {}
    by_version: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r["attribution_mode"] in OWN_VOICE + ("unknown",) and not (r["quoted_party"] or "").strip():
            by_version[r["version_id"]].append(r)
    for version_id, stmts in by_version.items():
        text, spans = notes.version_text(conn, version_id)
        offset = {s["passage_id"]: s["start"] for s in spans}
        lists = _note_lists(text)
        for st in stmts:
            a, b = offset[st["passage_id"]] + st["char_start"], offset[st["passage_id"]] + st["char_end"]
            entry = None
            for lst in lists:
                if not (lst.start <= a and b <= lst.end + 5):
                    continue
                for note in lst.notes:
                    if note.start - 12 <= a < note.end:
                        works, _ = notes.names_a_work(note.text(text), references=lst.references)
                        base = offset[st["passage_id"]]
                        n_start, n_end = max(note.start, base), min(note.end, base + len(st["passage_text"]))
                        if works and n_end > n_start:
                            entry = Entry(st["passage_id"], n_start - base, n_end - base, lst.style, lst.heading,
                                          note.number)
                        break
                break
            if entry is None:
                line = entry_line(st["passage_text"], st["char_start"], st["char_end"])
                if line:
                    entry = Entry(st["passage_id"], line[0], line[1], line[2])
            if entry is not None:
                while entry.end > entry.start and st["passage_text"][entry.end - 1].isspace():
                    entry.end -= 1
                while entry.start < entry.end and st["passage_text"][entry.start].isspace():
                    entry.start += 1
                if entry.end > entry.start:
                    found[st["id"]] = entry
    return found


def note_citations(conn: sqlite3.Connection, source_id: str) -> dict[str, list[dict]]:
    """{statement id: [the notes its markers point at]}, from the note-marker resolver (every language)."""
    out: dict[str, list[dict]] = defaultdict(list)
    for item in notes.find_in_source(conn, source_id, languages=())["notes"]:
        for st in item["statements"]:
            out[st].append(item)
    return out


def _notes_relation(conn: sqlite3.Connection, source_id: str, note: dict) -> str | None:
    """The standing cites relation notes/v1 recorded for this note, if any."""
    row = conn.execute(
        """SELECT r.id FROM relation r JOIN relation_usage ru ON ru.relation_id = r.id JOIN usage u ON u.id = ru.usage_id
           JOIN run ON run.id = u.run_id WHERE u.passage_id = ? AND json_extract(run.inputs, '$.job') = 'notes'
           AND r.type = 'cites' AND r.review_state NOT IN ('rejected', 'superseded')
           AND u.char_start < ? AND u.char_end > ? LIMIT 1""",
        (note["passage_id"], note["end"] - note["passage_start"], note["start"] - note["passage_start"])).fetchone()
    return row[0] if row else None


def _existing_cites(conn: sqlite3.Connection, entry: Entry) -> str | None:
    """A standing cites relation an earlier notes or citations run recorded for this entry (overlapping words)."""
    row = conn.execute(
        """SELECT r.id FROM relation r JOIN relation_usage ru ON ru.relation_id = r.id JOIN usage u ON u.id = ru.usage_id
           JOIN run ON run.id = u.run_id WHERE u.passage_id = ? AND json_extract(run.inputs, '$.job') IN ('notes', ?)
           AND r.type = 'cites' AND r.review_state NOT IN ('rejected', 'superseded')
           AND u.char_start < ? AND u.char_end > ? ORDER BY r.created_at LIMIT 1""",
        (entry.passage_id, JOB, entry.end, entry.start)).fetchone()
    return row[0] if row else None


# --------------------------------------------------------------------------- one source

def cite_source(conn: sqlite3.Connection, source_id: str, *, run_id: str | None, names=None) -> tuple[Counter, list[dict]]:
    """Apply citations/v1 to one source (caller commits; ``run_id`` None: change nothing)."""
    from .credits import _document_label
    from .definitions import speaker_of
    from .review import _set
    counts: Counter = Counter()
    found: list[dict] = []
    rows = [r for r in statements(conn, source_id)]
    if not rows:
        return counts, found
    rows = [r for r in rows if not _handled(conn, r["id"])]
    entries = find_entries(conn, rows)
    # ---- reference entries: one cites record per entry, the statements superseded
    by_entry: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r["id"] in entries:
            by_entry[entries[r["id"]].key].append(r)
    document = _document_label(conn, source_id) if by_entry else ""
    speaker = speaker_of(conn, source_id) if by_entry else ""
    now = utc_now()
    for key, stmts in by_entry.items():
        entry = entries[stmts[0]["id"]]
        passage = stmts[0]["passage_text"]
        words = passage[entry.start:entry.end]
        label = entry_label(words)
        relation_id = _existing_cites(conn, entry)
        made = relation_id is None
        where = (f"note {entry.number} of the list under {entry.heading!r}" if entry.number is not None
                 else f"a reference entry ({entry.shape.replace('_', ' ')})")
        counts["entries"] += 1
        counts[f"entries:{entry.shape}"] += 1
        counts["entries_linked" if not made else "entries_recorded"] += 1
        item = {"part": "reference_entry", "source_id": source_id, "entry": label, "shape": entry.shape,
                "statements": [s["id"] for s in stmts], "quotes": [s["quote"] for s in stmts], "relation_id": relation_id}
        if run_id is not None and made:
            usage_id = f"use_{uuid.uuid4().hex[:20]}"
            conn.execute(
                "INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker, attribution_mode,"
                " stance, language, found_by, run_id, created_at, evidence_state, review_state)"
                " VALUES (?,?,?,?,?,?,?, 'editorial_narration', 'not_applicable', ?, 'exact_match', ?, ?, 'located',"
                " 'proposed')",
                (usage_id, entry.passage_id, entry.start, entry.end, words, sha256_text(words), speaker,
                 stmts[0]["language"], run_id, now))
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                            target_table="usage", target_id=usage_id, quote=words,
                            reason=f"[reference_entry] {where}, which the readers took as a statement; found by "
                                   "software (its shape), located in the passage.",
                            new_state={"rule": RULE, "part": "reference_entry", "shape": entry.shape,
                                       "statements": item["statements"]})
            entity_id = notes._registry_entity(names, {"title": notes.title_of(words), "note": label}) if names else None
            relation_id = f"rel_{uuid.uuid4().hex[:20]}"
            conn.execute(
                "INSERT INTO relation(id, subject_label, type, object_entity_id, object_label, attribution,"
                " attributed_source_id, layer, resolution_status, created_at, evidence_state, review_state)"
                " VALUES (?,?, 'cites', ?,?,?,?, 'asserted', ?, ?, 'located', 'proposed')",
                (relation_id, document, entity_id, label, speaker, source_id,
                 "object_resolved" if entity_id else "unresolved", now))
            conn.execute("INSERT INTO relation_usage(relation_id, usage_id, role) VALUES (?, ?, 'evidence')",
                         (relation_id, usage_id))
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                            target_table="relation", target_id=relation_id, quote=words,
                            reason=f"[reference_entry] {document!r} cites the work its {where} names"
                                   + (f"; registry entity {entity_id}." if entity_id else
                                      "; not in the registry (a candidate, not added)."),
                            new_state={"rule": RULE, "part": "reference_entry", "statements": item["statements"],
                                       "object_entity_id": entity_id})
            item["relation_id"] = relation_id
        for s in stmts:
            counts["statements_to_cites"] += 1
            if run_id is None:
                continue
            before = _set(conn, "usage", s["id"], {"review_state": "superseded"})
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="supersede",
                            target_table="usage", target_id=s["id"], quote=s["quote"],
                            reason=f"[reference_entry] These words are {where}, not a statement: recorded as "
                                   f"{document!r} cites it ({item['relation_id']}) instead (Sérgio, W2).",
                            previous_state=before,
                            new_state={"review_state": "superseded", "rule": RULE, "part": "reference_entry",
                                       "replaced_by": item["relation_id"], "entry": label})
        found.append(item)
    # ---- cited claims: the cited work speaks, the citing author relays
    noted = None
    for r in rows:
        if r["id"] in entries or r["attribution_mode"] not in OWN_VOICE or (r["quoted_party"] or "").strip():
            continue
        text, start, end = r["passage_text"], r["char_start"], r["char_end"]
        citation = author_year(text, start, end)
        kind, cited, numbers, relations = None, None, [], []
        if citation:
            words, c_start, c_end = citation
            rest = text[start:min(end, c_start)] if c_start >= start else text[start:end]
            if names_the_cited(rest, cited_names(words)):
                counts["cited_left:names_the_cited_author"] += 1
                continue
            why = about_the_work(rest)
            if why:
                counts[f"cited_left:{why}"] += 1
                continue
            kind, cited = "author_year", flat(words)
        else:
            if not MARKERISH.search(text[start:end + 8]):
                continue                                    # no note marker in or after it: nothing to resolve
            if noted is None:
                noted = note_citations(conn, source_id)
            items = noted.get(r["id"])
            if not items:
                continue
            if any(len(i["note"]) > MAX_NOTE for i in items):
                counts["cited_left:long_note"] += 1
                continue
            if any(i["title"] and i["title"].casefold() in r["quote"].casefold() for i in items):
                counts["cited_left:names_the_cited_work"] += 1
                continue
            body = re.sub(r"(?:\[\d{1,3}(?:[ ,–-]+\d{1,3})*\]|[⁰¹²³⁴⁵⁶⁷⁸⁹]+|(?<=[A-Za-z.,;:!?\"”’)])\d{1,3})"
                          r"[\"”’'.,;:)]{0,3}\s*$", "", r["quote"])          # the quote without its last marker
            why = about_the_work(body)
            if why:
                counts[f"cited_left:{why}"] += 1
                continue
            kind = "note"
            cited = " ; ".join(dict.fromkeys(i["note"] for i in items))
            numbers = [i["number"] for i in items]
            relations = [x for x in (_notes_relation(conn, source_id, i) for i in items) if x]
        old = r["speaker"]
        if names_the_cited(old or "", cited_names(cited)):
            counts["cited_left:speaker_is_the_cited"] += 1      # the reader already gave the cited work as speaker
            continue
        counts["cited"] += 1
        counts[f"cited:{kind}"] += 1
        item = {"part": "cited", "source_id": source_id, "usage_id": r["id"], "kind": kind, "cited": cited,
                "citing": old, "quote": r["quote"], "notes": numbers}
        found.append(item)
        if run_id is None:
            continue
        values = {"speaker": cited, "intermediary": old, "attribution_mode": "paraphrase_attributed"}
        before = _set(conn, "usage", r["id"], values)
        how = (f"the author–year citation {cited}" if kind == "author_year"
               else f"note {', '.join(map(str, numbers))} (\"{cited[:160]}\")")
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="edit",
                        target_table="usage", target_id=r["id"], quote=r["quote"],
                        reason=f"[cited] The words, in the author's own voice, carry {how}: the cited work speaks and "
                               f"{old!r} relays it (Sérgio's week-2 rulings, W2).",
                        previous_state=before,
                        new_state={**values, "rule": RULE, "part": "cited", "kind": kind, "notes": numbers,
                                   "cites": relations})
    # markers the resolver could not tie to a note
    if noted is not None or rows:
        counts["cited_left:marker_without_note"] += _unresolved_markers(rows, entries, noted or {}, counts)
    return counts, found


def _unresolved_markers(rows: list[dict], entries: dict, noted: dict, counts: Counter) -> int:
    """Own-voice statements with a bracketed marker after them whose note the resolver could not find (counted)."""
    n = 0
    for r in rows:
        if r["id"] in entries or r["id"] in noted or r["attribution_mode"] not in OWN_VOICE:
            continue
        after = r["passage_text"][r["char_end"]:r["char_end"] + 20]
        if re.match(r"^[\"”’'.,;:)]{0,3}\s?\[\d{1,3}(?:[ ,–-]+\d{1,3})*\]", after) or \
                re.search(r"\[\d{1,3}(?:[ ,–-]+\d{1,3})*\][\"”’'.,;:]{0,2}$", r["quote"]):
            n += 1
    return n


# --------------------------------------------------------------------------- run, report

def run(conn: sqlite3.Connection, source_ids: list[str], *, dry_run: bool = False) -> dict:
    """Apply citations/v1 to these sources in one run (``dry_run``: change nothing)."""
    from .definitions import Names
    conn.row_factory = sqlite3.Row
    run_id = None if dry_run else f"run_{uuid.uuid4().hex}"
    names = Names(conn)
    totals: Counter = Counter()
    found: list[dict] = []
    if run_id:
        with conn:
            conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'matching', ?, ?)",
                         (run_id, canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids)}), utc_now()))
    for sid in source_ids:          # one transaction per source: a reading job writing meanwhile is not held up
        with conn:
            counts, items = cite_source(conn, sid, run_id=run_id, names=names)
        totals += counts
        totals["sources_changed"] += bool(items)
        found += items
    if run_id:
        with conn:
            conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                         (utc_now(), canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                                     "counts": dict(totals)}), run_id))
    return {"run_id": run_id, "sources": len(source_ids), "counts": dict(sorted(totals.items())), "found": found}


def report_markdown(conn: sqlite3.Connection, result: dict) -> str:
    titles = dict(conn.execute("SELECT id, COALESCE(title, url) FROM source").fetchall())
    c = result["counts"]
    lines = [f"# Cited claims and reference entries ({RULE})", "",
             (f"Run `{result['run_id']}`" if result["run_id"] else "Dry run") + f" over {result['sources']} sources: "
             f"{c.get('cited', 0)} statements now spoken by the work they cite ({c.get('cited:author_year', 0)} "
             f"author–year, {c.get('cited:note', 0)} by a note); {c.get('statements_to_cites', 0)} reference-list "
             f"statements became {c.get('entries', 0)} cites records ({c.get('entries_linked', 0)} already recorded by "
             "notes/v1). Undo: `python -m archive citations --undo RUN_ID --reason …`.", "",
             "| Count | n |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(c.items())]
    lines += ["", "## Cited claims", ""]
    for i in (x for x in result["found"] if x["part"] == "cited"):
        lines.append(f"- {titles.get(i['source_id'], i['source_id'])[:60]} (`{i['usage_id']}`): “{flat(i['quote'])[:140]}” "
                     f"→ speaker {i['cited'][:160]}, relayed by {i['citing']}")
    lines += ["", "## Reference entries", ""]
    for i in (x for x in result["found"] if x["part"] == "reference_entry"):
        lines.append(f"- {titles.get(i['source_id'], i['source_id'])[:60]}: {len(i['statements'])} statement(s) → cites "
                     f"“{i['entry'][:200]}” ({i['shape']})")
    return "\n".join(lines) + "\n"


def write_report(conn: sqlite3.Connection, result: dict, folder: Path) -> Path:
    import time
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = folder / f"citations-{stamp}.md"
    path.write_text(report_markdown(conn, result), encoding="utf-8")
    (folder / f"citations-{stamp}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
