"""Credit lines: what a source says it was adapted from, reprinted from or built on (rule credits/v1).

Sérgio's week-1 sample (24 Nov 2026) found that the readers missed "Adapted with permission from the Safe
Zone Project" at the end of a glossary and "Many of these definitions were developed using the work of our
wonderful colleagues at TransHub" at the end of a web page. A reader works section by section and asks who
says what; a line that credits the whole text to someone else is easy to pass over. This pass finds those
lines across a whole source (``read.source_units``: every passage, merged copies included). Software only,
no model; English first.

1. **Phrases** (``PHRASES``): adapted (with permission) from, reprinted / reproduced / republished /
   excerpted from, based on the work (materials, glossary…) of, developed using the work of, used with
   permission of, courtesy of, originally published (appeared, posted) in / on / by, and "Source(s):"
   opening a line. A phrase counts only where it credits the text itself:

   - after a few words that name this text ("This article was…", "Many of these definitions were…",
     "Definitions…", "The definitions in this glossary are…"), or
   - opening a sentence or a line (a note number or a bracket before it is allowed) for the phrases that
     can stand alone ("Adapted with permission from the Safe Zone Project."). "Based on" and "developed
     using" never stand alone: "Based on the work of Troiden (1989), Pitt detailed…" credits a model,
     not the text.

   Media credits (photo, image, video, illustration, cover, logo) are left out.
2. **The credit line** is a usage: the sentence, its words located by software in the passage (offsets,
   never a model's), attributed to the source's author, else its publisher (``definitions.speaker_of``),
   editorial narration. ``found_by`` is 'exact_match': software matching a fixed phrase list, like the
   seed vocabularies; the usage names no concept or entity.
3. **The names it credits** (``credited_names``): what follows the phrase up to the end of the sentence,
   from its first capitalised word or web address, split at commas and semicolons, each cut before a
   bracket, a date or a page. Each becomes a relation ``<this source> cites <name>`` with the usage as its
   evidence. ``cites`` ("the subject text cites, quotes or references the object") is the vocabulary's
   type for this; a type of its own (adapted_from) would have to be added to the list the readers are
   given, which would change the frozen reading prompt, so the kind of credit (adapted, reprinted, based
   on, courtesy…) is kept in each decision and is in the quote. A name links to a registry entity only by
   its exact label or a variant (``definitions.Names``); any other name is a candidate in the report and
   is never added to the registry.
4. **Decisions**: every usage and relation gets a 'propose' decision under ``rule:credits/v1`` with the
   quote, the phrase and the kind. Running a source again supersedes its earlier credit records (a
   'supersede' decision each), except those a reviewer or the researcher has ruled on. ``undo(run_id)``
   rejects a run's records with an 'undo' decision each.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .db import canonical_json, record_decision, utc_now
from .passages import sha256_text

RULE = "credits/v1"
ACTOR_ID = f"rule:{RULE}"
JOB = "credits"
MAX_PREFIX_WORDS = 12       # words naming the text before the phrase ("Many of these definitions were")
MAX_SENTENCE_CHARS = 400    # a credit line is short; longer runs are prose
MAX_NAME_WORDS = 16       # a book's title can be long

_PERMISSION = r"(?:\s+(?:here|and\s+used))?(?:\s+(?:with|by)\s+(?:the\s+)?(?:kind\s+)?permission)?"
# (kind, pattern, may stand alone at the start of a sentence or line)
PHRASES = (
    ("adapted", r"adapted" + _PERMISSION + r"\s+(?:from|by)", True),
    ("reprinted", r"reprinted" + _PERMISSION + r"\s+(?:from|by|of)", True),
    ("reproduced", r"reproduced" + _PERMISSION + r"\s+(?:from|by|of)", True),
    ("republished", r"republished" + _PERMISSION + r"\s+(?:from|by)", True),
    ("excerpted", r"excerpted" + _PERMISSION + r"\s+from", True),
    ("used_with_permission", r"used\s+(?:here\s+)?(?:with|by)\s+(?:the\s+)?(?:kind\s+)?permission\s+(?:of|from)", True),
    ("courtesy", r"(?:provided\s+|printed\s+|reproduced\s+)?courtesy\s+of", True),
    ("originally_published", r"originally\s+(?:published|appeared|posted|printed)\s+(?:in|on|by|at)", True),
    ("based_on", r"based\s+(?:up)?on\s+(?:the\s+)?(?:work|materials?|glossary|glossaries|resources?|definitions?|"
                 r"terminology|guide|toolkit|research)\s+(?:of|by|from|developed\s+by|created\s+by|produced\s+by)", False),
    ("developed_using", r"developed\s+(?:using|with|from|out\s+of)\s+(?:the\s+)?(?:work|materials?|resources?|"
                        r"glossary|definitions?)\s+(?:of|from|by)", False),
    ("source_line", r"(?<![^\n])[ \t]*sources?\s*:", True),
)
_PHRASE = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern, _ in PHRASES), re.IGNORECASE)
STANDS_ALONE = {kind for kind, _, alone in PHRASES if alone}
# Words that name the text being read, opening the sentence before the phrase ("Many of these definitions
# were", "This article was", "The definitions in this glossary are", "Definitions").
_SELF = re.compile(r"^\W*(?:(?:many|most|some|all|much|parts?|portions?|sections?)\s+of\s+)?(?:(?:this|these|our)\s+"
                   r"|the\s+(?:definitions?|terms|terminology|glossary|content|material|text|following)\b"
                   r"|(?:definitions?|terms|terminology|content|material|glossary)\b)", re.IGNORECASE)
_MEDIA = re.compile(r"\b(?:photos?|photograph\w*|images?|pictures?|pic|video|illustrations?|illustrated|cover|"
                    r"logo|icon|artwork|graphic)\b", re.IGNORECASE)
# What may stand before a phrase that opens a sentence: a note number (1, 17, xvii, [3]), a bracket, a dash.
_OPENER = re.compile(r"^[\s\W\d_]*(?:[ivxlc]{1,6}\.?)?[\s\W\d_]*$", re.IGNORECASE)
_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|"
           "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|spring|summer|autumn|fall|winter")
# A date or a page, not a name: opens with a month or season, or is only numbers ("101–102"), or a year not
# followed by a name ("2021 ‘Because…"; "2016 LGBTQ Equality VCP" is a name).
_DATE = re.compile(rf"^(?:(?:{_MONTHS})\b|[\d\s/.\-–,]+$|\d{{4}}\b(?!\s+(?-i:[A-Z])))", re.IGNORECASE)
_NOT_A_NAME = re.compile(r"^(?:retrieved|accessed|available|all rights|used with|copyright|©|see |the following|"
                         r"permission|p\.|pp\.|page|vol\.|no\.|isbn|doi|refs?\b|references?\b|table|figure|fig\b|"
                         r"chapter|appendix)\b", re.IGNORECASE)
_STREET = r"(?:street|st|avenue|ave|road|rd|boulevard|blvd|lane|ln|drive|suite|way|place|pl)\b"
_ZIP = re.compile(r"^(?:[A-Z]{2}|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+\d{5}(?:-\d{4})?\b")    # "CO 80920", "Illinois 60188"
_DEGREES = {"phd", "ph.d", "md", "ma", "m.a", "ms", "msc", "lcsw", "psyd", "edd", "dmin", "jd", "mdiv", "rn", "lmft",
            "lpc", "dd", "th.d", "thd"}
_CONNECTORS = {"of", "and", "the", "for", "in", "on", "at", "to", "a", "an", "&", "de", "du", "des", "la", "le", "y", "e"}
_TITLE_DOT = re.compile(r"\b(Dr|Mr|Mrs|Ms|St|Fr|Rev|Revd|Prof|Sr|Jr|Inc|Ltd|Co)\.(?=\s)")
_COMPANY = {"inc", "ltd", "llc", "llp", "co", "corp", "plc", "gmbh", "pty ltd", "pty"}
_LEAD_IN = re.compile(rf"^(?:the\s+)?(?:(?:{_MONTHS})\s+)?(?:\d{{4}}\s+)?(?:edition|issue|volume|number|newsletter)\s+"
                      rf"of\s+", re.IGNORECASE)


# --------------------------------------------------------------------------- finding credit lines

@dataclass
class Credit:
    kind: str           # adapted, reprinted, … (PHRASES)
    phrase: str         # the phrase as written
    start: int          # the credit line in the passage text (the usage's offsets)
    end: int
    names: list[str] = field(default_factory=list)   # what it credits, as written
    following: bool = False                          # "adapted from the following sources:" (a list follows)

    def quote(self, text: str) -> str:
        return text[self.start:self.end]


def _sentence_start(text: str, at: int) -> int:
    """Where the sentence holding ``at`` starts: after the last full stop, line break or opening bracket."""
    lo = max(0, at - MAX_SENTENCE_CHARS)
    best = lo if lo else 0
    for m in re.finditer(r"[.!?][\"'”’)\]]*\s+|\n|[(\[]|—|\|", text[lo:at]):
        best = lo + m.end()
    return best


_ABBREVIATIONS = {"dr", "mr", "mrs", "ms", "st", "fr", "rev", "revd", "prof", "inc", "ltd", "co", "no", "vol", "al",
                  "jr", "sr", "ed", "eds", "pp", "p", "dept", "univ", "assn", "intl", "u.s", "e.g", "i.e"}


def _sentence_end(text: str, start: int, opened: str | None) -> int:
    """Where the sentence that goes on at ``start`` ends: a full stop before a capital, a line break, the
    bracket that opened it, or the end of the passage."""
    hi = min(len(text), start + MAX_SENTENCE_CHARS)
    closing = {"(": ")", "[": "]"}.get(opened or "")
    pattern = r"\n|[.!?](?=[\"'”’)\]]*(?:\s+[A-Z\[(*•]|\s*$))" + (rf"|\{closing}" if closing else "")
    for m in re.finditer(pattern, text[start:hi]):
        end = start + m.start()
        if text[end] == ".":
            word = re.search(r"([\w&]+)$", text[max(0, end - 12):end])
            if word and (len(word.group(1)) == 1 or word.group(1).casefold() in _ABBREVIATIONS):
                continue          # an initial ("Warren C. Lathe") or an abbreviation ("Dr.", "Inc.")
        return end + 1 if text[end] in ".!?" else end
    return hi


def _inside_prose(text: str, start: int) -> bool:
    """A bracket opened in the middle of a sentence ("family unity (courtesy of the Mormons)"): a remark in the
    prose, not a credit line."""
    if not start or text[start - 1] not in "([":
        return False
    before = text[text.rfind("\n", 0, start - 1) + 1:start - 1].rstrip()
    return bool(before) and before[-1] not in ".!?:\"”’"


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and (text[start].isspace() or text[start] in "*•–—-|"):
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def credited_names(span: str) -> tuple[list[str], bool]:
    """The names a credit gives, as written, and whether it points at a list that follows ("the following")."""
    span = re.sub(r"\s+", " ", span).strip(" .;:,")
    if re.match(r"^(?:the\s+)?following\b", span, re.IGNORECASE):
        return [], True
    span = _LEAD_IN.sub("", span)
    span = re.sub(r"^(?:adapted|reprinted|reproduced|excerpted)\s+from\s+", "", span, flags=re.IGNORECASE)
    span = re.sub(r"(?<!\w)_|_(?!\w)", "", span)                     # markup: _Title_
    span = re.sub(r"\s*\([^()]*\)", "", span)                        # "(Durham, North Carolina)", "(2015)"
    span = re.split(r",?\s*(?:P\.?\s?O\.?\s*Box|Box\s+\d)|\s+\d{2,6}\s+(?:[\w.]+\s+){1,4}?" + _STREET, span,
                    flags=re.IGNORECASE)[0]                           # an address follows
    span = _TITLE_DOT.sub(lambda m: m.group(1) + "\x00", span)    # "Dr. Socarides": not the end of a name
    first = re.search(r"(?<![\w'’])(?:[A-Z0-9]|www\.|https?://)", span)
    if not first or len(span[:first.start()].split()) > 8:
        return [], False
    names = []
    # parts: at a semicolon, at a comma (not before an initial: "Hines, M."), at a slash with a space after it
    parts = re.split(r"\s*;\s*|\s*,[\"”’]?\s+(?![A-Z]\.)|\s*/\s+", span[first.start():])
    for i, part in enumerate(parts):   # "Harold Shaw Publishers, Colorado Springs, CO 80920": the city and on, out
        if i and _ZIP.match(part.strip()):
            parts = parts[:i - 1] if i > 1 else parts[:i]
            break
    for part in parts:
        part = re.split(r"\s+\(|\s*\[|\s+(?:in|on|at)\s+(?:\d|(?:" + _MONTHS + r")\b)|\s+with\s+(?:the\s+)?(?:kind\s+)?"
                        r"permission\b|\s+and\s+(?:is|are|was|were|used|reprinted|reproduced)\b|(?<!\b[A-Z])\.\s",
                        part, flags=re.IGNORECASE)[0]
        part = part.strip(" .;:,\"'“”‘’")
        if re.match(r"(?:www\.|https?://)", part, re.IGNORECASE):
            part = part.split()[0].rstrip(".,;:)")      # a web address ends at a space
        part = re.sub(r"^(?:the|our)\s+", "", part, flags=re.IGNORECASE) if part[:1].islower() else part
        if part.casefold().rstrip(".") in _COMPANY:   # "Creators Syndicate, Inc."
            continue
        part = part.replace("\x00", ".")
        if not part or _DATE.match(part) or _NOT_A_NAME.match(part) or not re.search(r"[A-Za-z]", part):
            continue
        if part.split()[0].casefold().rstrip(".") in _DEGREES:          # "Ph.D - Thursday May 31"
            continue
        if sum(1 for w in part.split() if w[:1].islower() and w.casefold() not in _CONNECTORS) > 3:
            continue                                                  # prose, not a name
        if not re.match(r"(?:[A-Z0-9]|www\.|https?://)", part) or len(part.split()) > MAX_NAME_WORDS:
            continue
        if part not in names:
            names.append(part)
    return names, False


def find_credits(text: str) -> list[Credit]:
    """Credit lines in one passage's text."""
    found: list[Credit] = []
    for m in _PHRASE.finditer(text):
        kind = m.lastgroup
        start = _sentence_start(text, m.start())
        prefix = text[start:m.start()]
        opened = text[start - 1] if start and text[start - 1] in "([" else None
        alone = kind in STANDS_ALONE and _OPENER.match(prefix) is not None and not _inside_prose(text, start)
        self_named = len(prefix.split()) <= MAX_PREFIX_WORDS and _SELF.search(prefix) is not None
        if not (alone or self_named):
            continue
        if _MEDIA.search(text[max(start, m.start() - 40):m.start()]):
            continue
        if kind == "courtesy" and text[m.start():m.end()].isupper():   # "COURTESY OF X (COUPLE)": a picture caption
            continue
        end = _sentence_end(text, m.end(), opened)
        names, following = credited_names(text[m.end():end])
        if not names and not following:
            continue
        s, e = _trim(text, start if self_named else m.start(), end)   # a note number before it is not quoted
        if any(c.start <= s < c.end for c in found):   # two phrases in one line: one credit line
            continue
        found.append(Credit(kind, m.group(0).strip(), s, e, names, following))
    return found


# --------------------------------------------------------------------------- recording

def _registry_entity(names, label: str) -> str | None:
    """The registry entity a credited name is the exact label or a variant of (one only), else None."""
    from .seeds import normalize_label
    forms = [normalize_label(label)]
    if forms[0].startswith("the "):
        forms.append(forms[0][4:])
    for form in forms:
        hits = names.entities.get(form, ())
        if len(hits) == 1:
            return next(iter(hits))
    return None


def _document_label(conn: sqlite3.Connection, source_id: str) -> str:
    row = conn.execute("SELECT title, publisher, url FROM source WHERE id = ?", (source_id,)).fetchone()
    return (row["title"] or row["publisher"] or row["url"] or source_id).strip()


def _ruled_by_people(conn: sqlite3.Connection, table: str, record_id: str) -> bool:
    from .reconcile import _effective_last
    last = _effective_last(conn, table, record_id, skip_audits=True)
    return bool(last) and not last["actor_id"].startswith("rule:")


def earlier_records(conn: sqlite3.Connection, source_id: str) -> tuple[list[str], list[str]]:
    """The standing usages and relations of earlier credit runs on this source."""
    runs = [r[0] for r in conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = ? AND outcome = 'succeeded'",
                                       (JOB,))]
    if not runs:
        return [], []
    marks = ",".join("?" for _ in runs)
    usages = [r[0] for r in conn.execute(
        f"""SELECT u.id FROM usage u JOIN passage p ON p.id = u.passage_id JOIN source_version v ON v.id = p.version_id
            JOIN source s ON s.id = v.source_id WHERE u.run_id IN ({marks}) AND COALESCE(s.merged_into, s.id) = ?
            AND u.review_state NOT IN ('rejected', 'superseded')""", (*runs, source_id))]
    relations: list[str] = []
    for usage_id in usages:
        relations += [r[0] for r in conn.execute(
            """SELECT r.id FROM relation r JOIN relation_usage ru ON ru.relation_id = r.id
               WHERE ru.usage_id = ? AND r.review_state NOT IN ('rejected', 'superseded')""", (usage_id,))]
    return usages, relations


def credit_source(conn: sqlite3.Connection, source_id: str, *, run_id: str, names, units: list[dict] | None = None,
                  languages: tuple[str, ...] = ("en",)) -> tuple[Counter, list[dict]]:
    """Find and record the credit lines of one source (caller commits). Returns (counts, what was found)."""
    from . import read
    from .definitions import speaker_of
    counts: Counter = Counter()
    found: list[dict] = []
    now = utc_now()
    old_usages, old_relations = earlier_records(conn, source_id)
    for table, ids in (("relation", old_relations), ("usage", old_usages)):
        for record_id in ids:
            if _ruled_by_people(conn, table, record_id):
                counts["kept_ruled"] += 1
                continue
            conn.execute(f"UPDATE {table} SET review_state = 'superseded' WHERE id = ?", (record_id,))
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="supersede",
                            target_table=table, target_id=record_id, reason=f"[{RULE}] Found again by {run_id}.",
                            previous_state={"review_state": "proposed"}, new_state={"review_state": "superseded"})
            counts[f"superseded_{table}s"] += 1
    if units is None:
        units, _ = read.source_units(conn, source_id)
    speaker = speaker_of(conn, source_id)
    document = _document_label(conn, source_id)
    for unit in units:
        if languages and unit.get("language") not in languages:
            continue
        text = unit["text"]
        for credit in find_credits(text):
            quote = credit.quote(text)
            usage_id = f"use_{uuid.uuid4().hex[:20]}"
            conn.execute(
                "INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker, attribution_mode,"
                " stance, language, found_by, run_id, created_at, evidence_state, review_state)"
                " VALUES (?,?,?,?,?,?,?, 'editorial_narration', 'not_applicable', ?, 'exact_match', ?, ?, 'located',"
                " 'proposed')",
                (usage_id, unit["passage_id"], credit.start, credit.end, quote, sha256_text(quote), speaker,
                 unit.get("language"), run_id, now))
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                            target_table="usage", target_id=usage_id, quote=quote,
                            reason=f"[{RULE}] Credit line ({credit.kind}): the text says it is {credit.phrase!r} "
                                   + (", ".join(credit.names) if credit.names else "a list that follows")
                                   + "; found by software (a fixed phrase list), located in the passage.",
                            new_state={"rule": RULE, "credit": credit.kind, "phrase": credit.phrase,
                                       "names": credit.names, "following": credit.following})
            counts["credit_lines"] += 1
            counts[f"kind:{credit.kind}"] += 1
            item = {"source_id": source_id, "usage_id": usage_id, "kind": credit.kind, "quote": quote,
                    "passage_id": unit["passage_id"], "following": credit.following, "names": []}
            for name in credit.names:
                entity_id = _registry_entity(names, name)
                relation_id = f"rel_{uuid.uuid4().hex[:20]}"
                conn.execute(
                    "INSERT INTO relation(id, subject_label, type, object_entity_id, object_label, attribution,"
                    " attributed_source_id, layer, resolution_status, created_at, evidence_state, review_state)"
                    " VALUES (?,?, 'cites', ?,?,?,?, 'asserted', ?, ?, 'located', 'proposed')",
                    (relation_id, document, entity_id, name, speaker, source_id,
                     "object_resolved" if entity_id else "unresolved", now))
                conn.execute("INSERT INTO relation_usage(relation_id, usage_id, role) VALUES (?, ?, 'evidence')",
                             (relation_id, usage_id))
                record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                                target_table="relation", target_id=relation_id, quote=quote,
                                reason=f"[{RULE}] {document!r} cites {name!r}: the credit line ({credit.kind}) names it"
                                       + (f"; registry entity {entity_id} (exact label or variant)." if entity_id
                                          else "; not in the registry (a candidate, not added)."),
                                new_state={"rule": RULE, "credit": credit.kind, "object_entity_id": entity_id})
                counts["relations"] += 1
                counts["registry" if entity_id else "candidates"] += 1
                item["names"].append({"name": name, "entity_id": entity_id, "relation_id": relation_id})
            found.append(item)
    return counts, found


def run(conn: sqlite3.Connection, source_ids: list[str], *, languages: tuple[str, ...] = ("en",)) -> dict:
    """Find the credit lines of these sources in one run (commits)."""
    from .definitions import Names
    conn.row_factory = sqlite3.Row
    run_id = f"run_{uuid.uuid4().hex}"
    names = Names(conn)
    totals: Counter = Counter()
    found: list[dict] = []
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'matching', ?, ?)",
                     (run_id, canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                              "languages": list(languages)}), utc_now()))
        for sid in source_ids:
            counts, items = credit_source(conn, sid, run_id=run_id, names=names, languages=languages)
            totals += counts
            totals["sources_with_credits"] += bool(items)
            found += items
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                                 "languages": list(languages), "counts": dict(totals)}), run_id))
    return {"run_id": run_id, "sources": len(source_ids), "counts": dict(sorted(totals.items())), "found": found}


def undo(conn: sqlite3.Connection, run_id: str, *, reason: str, actor_id: str = "sergio") -> int:
    """Reject every standing record a credits run proposed (an 'undo' decision each); returns how many."""
    undone = 0
    with conn:
        for d in conn.execute("""SELECT * FROM decision WHERE run_id = ? AND action = 'propose' AND actor_id = ?
                                 ORDER BY seq DESC""", (run_id, ACTOR_ID)).fetchall():
            table, record_id = d["target_table"], d["target_id"]
            state = conn.execute(f"SELECT review_state FROM {table} WHERE id = ?", (record_id,)).fetchone()[0]
            if state in ("rejected", "superseded") or _ruled_by_people(conn, table, record_id):
                continue
            conn.execute(f"UPDATE {table} SET review_state = 'rejected' WHERE id = ?", (record_id,))
            record_decision(conn, actor_kind="researcher", actor_id=actor_id, action="undo", target_table=table,
                            target_id=record_id, reason=reason, reverts_decision_id=d["id"],
                            previous_state={"review_state": state}, new_state={"review_state": "rejected"})
            undone += 1
    return undone


# --------------------------------------------------------------------------- report

def report_markdown(conn: sqlite3.Connection, result: dict) -> str:
    found = result["found"]
    counts = result["counts"]
    titles = dict(conn.execute("SELECT id, COALESCE(title, url) FROM source").fetchall())
    lines = [f"# Credit lines ({RULE})", "",
             f"Run `{result['run_id']}` over {result['sources']} sources: {counts.get('credit_lines', 0)} credit lines "
             f"in {counts.get('sources_with_credits', 0)} sources, {counts.get('relations', 0)} names credited "
             f"({counts.get('registry', 0)} registry entities, {counts.get('candidates', 0)} candidates).",
             "", "Each line is a usage (the words located in the text, attributed to the source); each name a "
             "relation `<source> cites <name>`. Names not in the registry are candidates for Sérgio, never added. "
             "Undo the run: `python -m archive credits --undo RUN_ID`.", "",
             "| Kind | Lines |", "|---|---:|"]
    lines += [f"| {k.split(':', 1)[1]} | {n} |" for k, n in sorted(counts.items()) if k.startswith("kind:")]
    lines += ["", "## By source", ""]
    for item in found:
        names = ", ".join(f"{n['name']} ({n['entity_id']})" if n["entity_id"] else f"{n['name']} (candidate)"
                          for n in item["names"]) or ("a list that follows" if item["following"] else "")
        quote = re.sub(r"\s+", " ", item["quote"])[:220].replace("|", "/")
        lines.append(f"- **{titles.get(item['source_id'], item['source_id'])}** (`{item['source_id']}`), "
                     f"{item['kind']}: “{quote}” → {names}")
    candidates = Counter(n["name"] for item in found for n in item["names"] if not n["entity_id"])
    if candidates:
        lines += ["", "## Candidates (names not in the registry)", "", "| Name | Credit lines |", "|---|---:|"]
        lines += [f"| {name.replace('|', '/')} | {n} |" for name, n in candidates.most_common()]
    return "\n".join(lines) + "\n"


def write_report(conn: sqlite3.Connection, result: dict, folder: Path) -> Path:
    import time
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = folder / f"credits-{stamp}.md"
    path.write_text(report_markdown(conn, result), encoding="utf-8")
    (folder / f"credits-{stamp}.json").write_text(json.dumps({k: v for k, v in result.items()}, ensure_ascii=False,
                                                             indent=1), encoding="utf-8")
    return path
