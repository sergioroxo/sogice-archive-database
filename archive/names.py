"""Names in one source (rule names/v1): cut and first names, and the document's own authors.

Sérgio's week-2 sample (decision W4, accepted 9 Dec 2026) found the readers cutting or shortening names, mostly in
captions ("Ella Ros" for Ella Rose; "Adam" beside "Adam Rodwell"), and authorship relations the
wrong way round or with three authors in one (his item 21). He accepted: "within one source, a cut or first name
joins the one full name it begins, and is left alone when more than one fits. A document's authors come from its
recorded authors, one relation each; reversed pairs are turned round." His note: "always saves the name as we can
later check the connections": the name as written stays in the decision that joins it. Software only, no model.

**Speakers** (``join_speakers``). Within one source (its merged copies included), a reader statement's speaker is
joined to a full name another statement of the same source gives, when exactly one fits:

- a *first name*: one word, the first word of the full name ("Dan" → "Dan Example");
- a *cut name*, in captions and transcripts only (timed passages, where words are cut): the full name's words with
  the last one cut short by two letters or more, keeping three ("Adam Rod" → "Adam Rodwell"). One letter less
  is an ending, not a cut ("Ella Rose" / "Ella Roses"), so those are left alone.

A full name is two to five words that read as a person's name (``authors.plausible``: no organisation words,
digits, brackets, "'s" or lists). A role word ("Pastor", "Host") is never a first name. Cut names are joined first,
so "Adam" with "Adam Rod" and "Adam Rodwell" fits one full name. When two or more full names fit ("Paul":
Paul Sample and Paul Writer) nothing changes and the report lists it. Disputed statements (they wait for review) and
records a person has ruled on are left alone. Each join is an 'edit' of the speaker under ``rule:names/v1`` with
the name as written (``new_state.as_written``) and the full name's own statements counted.

**Authorship** (``authorship``). Authored_by relations the readers made about the document itself (one end is its
title, or its main title before a colon):

- *turned round*: "<person> authored_by <this document>" becomes "<this document> authored_by <person>" (an 'edit');
- for every author the source records (``source.author``, from ``archive authors``): the relations naming that
  author are *confirmed*, one kept and the others folded into it ('merge'), so each recorded author has one
  relation; a relation naming several recorded authors in one end ("A; B; C") is *split* into one per author (the
  relations that already exist are used; one is made for an author who has none, with the same quote as evidence),
  and the bundled relation is superseded ('split');
- an author the readings never name gets no relation (there is no quote to rest it on); the report counts them.

Recorded authors may change (W5 improves them). Every authorship decision keeps the authors it relied on
(``new_state.authors``); when a source's recorded authors are no longer those, the earlier names/v1 authorship
decisions on it are undone first and the source is done again. A second run with the same authors changes nothing.
``undo(run_id)`` (``archive.rule_runs``) reverses a run.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from . import authors as authors_mod
from . import rules as rules_mod
from .db import canonical_json, record_decision, utc_now
from .rules import fold

RULE = "names/v1"
ACTOR_ID = f"rule:{RULE}"
JOB = "names"
MIN_CUT = 2        # letters a cut word lacks at least: one letter less is an ending ("Muse" / "Muses")
MIN_STEM = 3       # letters a cut word keeps at least
PARTICLES = {"van", "von", "de", "der", "den", "da", "do", "dos", "das", "del", "della", "di", "du", "la", "le", "bin",
             "ibn", "al", "el", "y", "e", "st", "ten", "ter"}
ROLE_WORDS = {"host", "cohost", "co-host", "guest", "interviewer", "interviewee", "narrator", "speaker", "moderator",
              "presenter", "caller", "audience", "participant", "respondent", "author", "editor", "panelist",
              "panellist", "pastor", "father", "mother", "brother", "sister", "reverend", "rev", "bishop", "doctor",
              "dr", "professor", "prof", "judge", "senator", "minister", "president", "director", "chair", "member",
              "student", "unknown", "voice", "man", "woman", "boy", "girl", "friend", "mom", "mum", "dad", "pastora"}
# Single title, office and profession words from the relation rules' lists ("Magistrate", "Rabbi", "Psychologist").
ROLE_WORDS |= {p[0] for p in (rules_mod.TITLES + rules_mod.POSITIONS + rules_mod.PROFESSIONS + rules_mod.SITTING_ROLES)
               if len(p) == 1} | {"magistrate", "justice", "officer", "sheriff", "governor", "mayor", "king", "queen",
                                  "prince", "princess", "lord", "lady", "sir", "saint", "st"}
# Words that make a name a body's, an event's or a document's, never a person's (besides ``authors.ORG_WORDS``).
NOT_A_PERSON = {w.casefold() for w in authors_mod.ORG_WORDS} | {
    "movement", "conference", "verdict", "sheet", "report", "blog", "news", "media", "press", "radio", "podcast",
    "channel", "party", "club", "school", "library", "series", "magazine", "summit", "forum", "hospital", "clinic",
    "therapy", "ministries", "outreach", "exhibit", "transcript", "minutes", "glossary", "guide", "toolkit",
    "statement", "church", "group", "world", "online", "team", "staff", "panel", "office",
    # faith words that name a body or a movement ("Catholic Strength Now"), never a person
    "catholic", "catholics", "christian", "christians", "evangelical", "evangelicals", "anglican", "baptist",
    "methodist", "lutheran", "pentecostal", "presbyterian", "protestant", "mormon", "adventist", "muslim", "jewish",
    "islamic", "strength", "now"}


# --------------------------------------------------------------------------- speakers

def name_part(label: str | None) -> str:
    """The name in a speaker label, before any role after a comma ("Dan Example, pastor")."""
    return re.sub(r"\s+", " ", (label or "").split(",")[0]).strip()


def full_name(name: str | None) -> bool:
    """A person's full name as written: two to five words of letters (initials and hyphens allowed), each
    capitalised but not all in capitals, plausible as a person's name (``authors.plausible``), no organisation or
    title word ("Revoice Conference", "Magistrate Example")."""
    name = (name or "").strip()
    if not name or re.search(r"['’]s\b|\bet al\b", name) or name.isupper():
        return False
    words = name.split()
    if not 2 <= len(words) <= 5 or not all(re.fullmatch(r"[^\W\d_][^\W\d_'’\-.]*", w) for w in words):
        return False
    if not all(w[:1].isupper() or w.lower() in PARTICLES for w in words):
        return False
    if fold(words[0]) in ROLE_WORDS or {fold(w) for w in words} & NOT_A_PERSON:   # a title before the name
        return False
    return authors_mod.plausible(name, set())


def short_name(label: str | None) -> bool:
    """A label that may be a first or cut name: one to three words of letters, no role, not an acronym."""
    label = (label or "").strip()
    if not label or "," in label or not re.fullmatch(r"[^\W\d_][^\W\d_'’\-.]*(?: [^\W\d_][^\W\d_'’\-.]*){0,2}", label):
        return False
    if label.isupper() and len(label) > 1:
        return False
    words = fold(label).split()
    return bool(words) and label[:1].isupper() and not any(w in ROLE_WORDS for w in words)


def begins(short: str, full: str, *, timed: bool) -> tuple[str, int] | None:
    """Whether a short name begins a full name, and how: ('first', 0) for its first word; ('cut', letters missing)
    for its words with the last one cut short (captions and transcripts only). None otherwise."""
    s, f = fold(short).split(), fold(full).split()
    if not s or len(f) < 2 or s == f:
        return None
    if len(s) == 1 and s[0] == f[0]:
        return "first", 0
    if not timed or len(s) > len(f):
        return None
    last, word = s[-1], f[len(s) - 1]
    if s[:-1] == f[:len(s) - 1] and word.startswith(last) and word != last and len(last) >= MIN_STEM:
        return "cut", len(word) - len(last)
    return None


def plan_joins(labels: Counter, *, timed: bool) -> tuple[dict, dict]:
    """Which speaker labels join which full name: ({label: (full name, kind)}, {label: [full names]} that fit more
    than one). ``labels`` counts the source's statements by speaker label.

    Every full name a short name begins counts as fitting it; a cut of one letter ("Muse" in "Muses") is an ending,
    so it fits but never joins. Cut names are resolved first, so a first name whose full names are one person
    written whole and cut ("Adam Rodwell", "Adam Rod") fits one."""
    fulls: dict[str, Counter] = defaultdict(Counter)       # folded full name -> how it is written
    for label, n in labels.items():
        name = name_part(label)
        if full_name(name):
            fulls[fold(name)][name] += n
    written = {key: forms.most_common(1)[0][0] for key, forms in fulls.items()}
    shorts = [label for label in labels if short_name(label)]
    how = {x: {key: begins(x, written[key], timed=timed) for key in written} for x in shorts}
    how = {x: {key: h for key, h in found.items() if h} for x, found in how.items()}
    joinable = lambda h: h[0] == "first" or h[1] >= MIN_CUT
    cut: dict[str, str] = {}
    for x in shorts:                                        # cut names first ("Adam Rod" -> "Adam Rodwell")
        found = how[x]
        if fold(x) in written and len(found) == 1 and all(h[0] == "cut" and joinable(h) for h in found.values()):
            cut[fold(x)] = next(iter(found))
    resolve = lambda key: cut.get(key, key)
    joins, ambiguous = {}, {}
    for x in shorts:
        targets = {resolve(key) for key in how[x]} - {fold(x)}
        if len(targets) > 1:
            ambiguous[x] = sorted(written[t] for t in targets)
        elif len(targets) == 1:
            target = next(iter(targets))
            direct = how[x].get(target)
            if direct is None or joinable(direct):
                kind = direct[0] if direct else next(iter(how[x].values()))[0]
                joins[x] = (written[target], kind)
    return joins, ambiguous


def _family(conn: sqlite3.Connection, source_id: str) -> list[str]:
    return [r[0] for r in conn.execute(
        """WITH RECURSIVE family(id) AS (SELECT ? UNION SELECT s.id FROM source s JOIN family f ON s.merged_into = f.id)
           SELECT id FROM family""", (source_id,))]


def timed_source(conn: sqlite3.Connection, source_id: str) -> bool:
    """Captions or a transcript: passages with times."""
    family = _family(conn, source_id)
    marks = ",".join("?" for _ in family)
    return bool(conn.execute(f"""SELECT 1 FROM passage p JOIN source_version v ON v.id = p.version_id
                                 WHERE v.source_id IN ({marks}) AND p.time_start IS NOT NULL LIMIT 1""", family).fetchone())


def statements(conn: sqlite3.Connection, source_id: str) -> list[dict]:
    """The readers' standing statements in a source (located usages of reading runs naming no entity or concept)."""
    family = _family(conn, source_id)
    marks = ",".join("?" for _ in family)
    return [dict(r) for r in conn.execute(
        f"""SELECT u.id, u.speaker, u.quote, u.review_state FROM source_version v
            CROSS JOIN passage p ON p.version_id = v.id CROSS JOIN usage u ON u.passage_id = p.id
            JOIN run r ON r.id = u.run_id
            WHERE v.source_id IN ({marks}) AND r.role = 'reading' AND +u.entity_id IS NULL AND +u.concept_id IS NULL
            AND u.evidence_state <> 'unlocated' AND u.review_state NOT IN ('rejected', 'superseded')
            AND u.speaker IS NOT NULL ORDER BY u.id""", family)]


def ruled_by_people(conn: sqlite3.Connection, table: str, record_id: str) -> bool:
    from .reconcile import _effective_last
    last = _effective_last(conn, table, record_id, skip_audits=True)
    return bool(last) and last["action"] != "propose" and not last["actor_id"].startswith("rule:")


def join_speakers(conn: sqlite3.Connection, source_id: str, *, run_id: str | None) -> tuple[Counter, list[dict], list[dict]]:
    """Join the cut and first names of one source (caller commits; ``run_id`` None: change nothing)."""
    from .review import _set
    counts: Counter = Counter()
    rows = statements(conn, source_id)
    labels = Counter(r["speaker"] for r in rows)
    joins, ambiguous = plan_joins(labels, timed=timed_source(conn, source_id))
    done: list[dict] = []
    for x, (target, kind) in sorted(joins.items()):
        mine = [r for r in rows if r["speaker"] == x]
        item = {"source_id": source_id, "as_written": x, "full_name": target, "kind": kind,
                "statements": 0, "full_name_statements": sum(n for label, n in labels.items()
                                                             if fold(name_part(label)) == fold(target)),
                "kept_disputed": 0, "kept_ruled": 0, "quote": mine[0]["quote"] if mine else ""}
        for r in mine:
            if r["review_state"] == "disputed":
                item["kept_disputed"] += 1
                continue
            if ruled_by_people(conn, "usage", r["id"]):
                item["kept_ruled"] += 1
                continue
            item["statements"] += 1
            if run_id is None:
                continue
            before = _set(conn, "usage", r["id"], {"speaker": target})
            how = ("its first name" if kind == "first" else "the name cut short (captions cut words)")
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="edit",
                            target_table="usage", target_id=r["id"], quote=r["quote"],
                            reason=f"[speakers] In this source '{x}' is {how} of one full name only, '{target}' "
                                   f"({item['full_name_statements']} statements give it); joined. The name as written "
                                   f"is kept in this decision (Sérgio, W4: \"always saves the name\").",
                            previous_state=before,
                            new_state={"speaker": target, "rule": RULE, "part": "speakers", "kind": kind,
                                       "as_written": x})
        counts["speakers_joined"] += item["statements"]
        counts[f"speakers_joined:{kind}"] += item["statements"]
        counts["speakers_kept_disputed"] += item["kept_disputed"]
        counts["speakers_kept_ruled"] += item["kept_ruled"]
        if item["statements"]:
            counts["names_joined"] += 1
        done.append(item)
    left = [{"source_id": source_id, "as_written": x, "fits": fits_, "statements": labels[x]}
            for x, fits_ in sorted(ambiguous.items())]
    counts["names_left_ambiguous"] += len(left)
    counts["speakers_left_ambiguous"] += sum(x["statements"] for x in left)
    return counts, done, left


# --------------------------------------------------------------------------- authorship of the document itself

def _main_title(title: str) -> str:
    return re.split(r"\s*[:|–—]\s+|\s+-\s+", title or "", maxsplit=1)[0].strip()


def names_document(label: str | None, title: str | None) -> bool:
    """The label is the document's title, or its main title (before a colon), letters folded (ligatures too)."""
    x, t = fold(label), fold(title)
    if not x or not t:
        return False
    main = fold(_main_title(title or ""))
    return x == t or (len(main) >= 12 and (x == main or (t.startswith(x) and len(x) >= len(main))))


def person_names(label: str | None) -> list[str]:
    """The people named in one relation end: 'A; B; C', 'A, B and C', 'A & B', or one 'Surname, I.' name."""
    label = re.sub(r"\s+", " ", label or "").strip()
    m = re.fullmatch(r"([^\W\d_][\w'’\-]+(?: [^\W\d_][\w'’\-]+)?), ((?:[A-Z]\.\s?){1,3}|[A-Z][a-z'’\-]+(?: [A-Z]\.)?)",
                     label)
    if m:                                                     # "Wolpe, J." / "Xu, Yinuo": one name, surname first
        return [f"{m.group(2).strip()} {m.group(1)}"]
    parts = [p.strip() for p in re.split(r";|\s&\s|,?\s+and\s+", label) if p.strip()]
    names = []
    for part in parts:
        pieces = [p.strip() for p in part.split(",") if p.strip()]
        names += pieces if len(pieces) > 1 and all(len(p.split()) >= 2 for p in pieces) else [part]
    return names


def recorded_authors(conn: sqlite3.Connection, source_id: str) -> list[str]:
    row = conn.execute("SELECT author FROM source WHERE id = ?", (source_id,)).fetchone()
    value = (row[0] if row else None) or ""
    return [n for part in value.split(";") if part.strip() and not part.strip().startswith("and ")
            for n in authors_mod.split_names(part)]


def _author_of(name: str, recorded: list[str]) -> str | None:
    from .reconcile import same_person
    hits = [a for a in recorded if same_person(name, a)]
    return hits[0] if len(hits) == 1 else None


def _person(name: str, recorded: list[str]) -> bool:
    """A recorded author, or a name that reads as a person's (not a publisher, body or document)."""
    if _author_of(name, recorded) is not None:
        return True
    return authors_mod.plausible(name, set()) and not {fold(w) for w in name.split()} & NOT_A_PERSON


def authorship_relations(conn: sqlite3.Connection, source_id: str) -> list[dict]:
    """Standing authored_by relations of the readers in this source (not disputed: those wait for review)."""
    family = _family(conn, source_id)
    marks = ",".join("?" for _ in family)
    return [dict(r) for r in conn.execute(
        f"""SELECT DISTINCT x.*, MIN(u.quote) AS quote, MIN(r.model) AS model,
                   (SELECT confidence FROM assessment a WHERE a.target_table = 'relation' AND a.target_id = x.id
                    AND a.current = 1) AS confidence
            FROM relation x JOIN relation_usage ru ON ru.relation_id = x.id JOIN usage u ON u.id = ru.usage_id
            JOIN run r ON r.id = u.run_id JOIN passage p ON p.id = u.passage_id
            JOIN source_version v ON v.id = p.version_id
            WHERE v.source_id IN ({marks}) AND r.role = 'reading' AND x.type = 'authored_by'
            AND x.review_state IN ('proposed', 'confirmed') GROUP BY x.id ORDER BY x.created_at, x.id""", family)]


def _authorship_decisions(conn: sqlite3.Connection, source_id: str) -> list[sqlite3.Row]:
    """Standing names/v1 authorship decisions on this source (not undone)."""
    rows = conn.execute("""SELECT * FROM decision WHERE actor_id = ? AND json_extract(new_state, '$.part') = 'authorship'
                           AND json_extract(new_state, '$.source_id') = ? ORDER BY seq DESC""",
                        (ACTOR_ID, source_id)).fetchall()
    return [d for d in rows if not conn.execute("SELECT 1 FROM decision WHERE reverts_decision_id = ?",
                                                (d["id"],)).fetchone()]


def _withdraw(conn: sqlite3.Connection, run_id: str, source_id: str, recorded: list[str]) -> int:
    """Undo earlier authorship decisions made on other recorded authors than the source has now."""
    from .review import _set
    earlier = _authorship_decisions(conn, source_id)
    if not earlier or all(json.loads(d["new_state"]).get("authors") == recorded for d in earlier):
        return 0
    n = 0
    for d in earlier:                                         # newest first
        if ruled_by_people(conn, d["target_table"], d["target_id"]) and \
                _last_id(conn, d["target_table"], d["target_id"]) != d["id"]:
            continue
        if d["action"] == "propose":
            current = _set(conn, d["target_table"], d["target_id"], {"review_state": "rejected"})
            previous = {"review_state": "rejected"}
        else:
            previous = json.loads(d["previous_state"] or "null")
            if not previous:
                continue
            current = _set(conn, d["target_table"], d["target_id"], previous)
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="undo",
                        target_table=d["target_table"], target_id=d["target_id"], reverts_decision_id=d["id"],
                        reason=f"[authorship] The source's recorded authors changed (now {recorded or 'none'}); "
                               f"this earlier decision rested on {json.loads(d['new_state']).get('authors')}.",
                        previous_state=current, new_state=previous)
        n += 1
    return n


def _last_id(conn: sqlite3.Connection, table: str, record_id: str) -> str | None:
    from .reconcile import _effective_last
    last = _effective_last(conn, table, record_id, skip_audits=True)
    return last["id"] if last else None


def authorship(conn: sqlite3.Connection, source_id: str, *, run_id: str | None) -> tuple[Counter, list[dict]]:
    """Turn round, confirm, split and fold the readers' authorship relations about this document (caller commits;
    ``run_id`` None: change nothing, report what would be done)."""
    from .review import _reversed, _set
    from .rules import _settled
    counts: Counter = Counter()
    done: list[dict] = []
    row = conn.execute("SELECT title FROM source WHERE id = ?", (source_id,)).fetchone()
    title = row[0] if row else None
    if not title:
        return counts, done
    recorded = recorded_authors(conn, source_id)
    if run_id is not None:
        counts["authorship_withdrawn"] += _withdraw(conn, run_id, source_id, recorded)
    base = {"rule": RULE, "part": "authorship", "source_id": source_id, "authors": recorded}

    def decide(action, rel_id, values, reason, quote, extra=None):
        if run_id is None:
            return
        before = _set(conn, "relation", rel_id, values) if values else {}
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action=action,
                        target_table="relation", target_id=rel_id, quote=quote, reason=f"[authorship] {reason}",
                        audit_verdict="pass" if action in ("confirm", "merge") else "not_audited",
                        previous_state=before or None, new_state={**values, **base, **(extra or {})})

    forward: list[dict] = []
    for r in authorship_relations(conn, source_id):
        # a person's ruling stands (a relation they confirmed anchors its author); a relation another rule ruled on
        # is left alone; one this rule ruled on before (same authors) is kept as it is
        r["locked"] = ruled_by_people(conn, "relation", r["id"])
        last = _last_actor(conn, r["id"])
        earlier = last == ACTOR_ID
        if r["locked"] and r["review_state"] != "confirmed":
            continue
        if not r["locked"] and not earlier and _settled(conn, r["id"]):
            continue
        about_subject, about_object = names_document(r["subject_label"], title), names_document(r["object_label"], title)
        if about_subject == about_object:
            continue                                            # not about this document (or both ends are it)
        person = r["subject_label"] if about_object else r["object_label"]
        names = person_names(person)
        if not names or not all(_person(n, recorded) for n in names):
            counts["authorship_not_a_person"] += 1
            continue
        if about_object:                                        # "<person> authored_by <this document>"
            if r["locked"] or earlier:
                continue
            values = _reversed(conn, r["id"])
            decide("edit", r["id"], values, f"'{person}' authored_by the document itself runs the wrong way round; "
                                            f"turned round: the document authored_by '{person}'.", r["quote"])
            r.update(values)
            counts["authorship_turned"] += 1
            done.append({"source_id": source_id, "relation_id": r["id"], "action": "turned", "person": person,
                         "quote": r["quote"]})
        r["names"], r["earlier"] = names, earlier
        forward.append(r)
    if not recorded:
        return counts, done
    by_author: dict[str, list[dict]] = defaultdict(list)
    for r in forward:
        authors = [_author_of(n, recorded) for n in r["names"]]
        if len(r["names"]) == 1:
            if authors[0]:
                by_author[authors[0]].append(r)
            continue
        if r["locked"] or r["earlier"]:
            continue                                            # a person's bundle stays as they left it
        if not all(authors):
            counts["authorship_bundle_left"] += 1
            continue
        r["split_for"] = list(zip(r["names"], authors))         # a bundle of recorded authors: one relation each
    # every recorded author that a reading names: one relation, confirmed
    kept: dict[str, dict] = {}
    for author, group in by_author.items():
        group.sort(key=lambda x: (not x["locked"], x["review_state"] != "confirmed",
                                  x.get("confidence") != "two_readers_agree", x["created_at"], x["id"]))
        keep = group[0]
        kept[author] = keep
        if keep["review_state"] != "confirmed":
            decide("confirm", keep["id"], {"review_state": "confirmed"},
                   f"'{author}' is one of the document's recorded authors (source.author); the reading's "
                   f"'{keep['object_label']}' names that author.", keep["quote"], {"author": author})
            counts["authorship_confirmed"] += 1
            done.append({"source_id": source_id, "relation_id": keep["id"], "action": "confirmed", "person": author,
                         "quote": keep["quote"]})
        for other in group[1:]:
            if other["locked"]:
                continue
            decide("merge", other["id"], {"review_state": "superseded"},
                   f"Same authorship as {keep['id']} ('{author}'); folded into it so each recorded author has one "
                   "relation.", other["quote"], {"merged_into": keep["id"], "author": author})
            counts["authorship_folded"] += 1
            done.append({"source_id": source_id, "relation_id": other["id"], "action": "folded", "person": author,
                         "quote": other["quote"]})
    for r in forward:
        if not r.get("split_for"):
            continue
        parts = []
        for name, author in r["split_for"]:
            if author in kept:
                parts.append(kept[author]["id"])
                continue
            new_id = f"rel_{uuid.uuid4().hex[:20]}"
            parts.append(new_id)
            counts["authorship_made"] += 1
            if run_id is None:
                continue
            conn.execute("""INSERT INTO relation(id, subject_entity_id, subject_concept_id, subject_label, type,
                            object_label, attribution, attributed_source_id, layer, resolution_status, created_at,
                            evidence_state, review_state)
                            VALUES (?,?,?,?, 'authored_by', ?,?,?,?, ?, ?, ?, 'proposed')""",
                         (new_id, r["subject_entity_id"], r["subject_concept_id"], r["subject_label"], name,
                          r["attribution"], r["attributed_source_id"], r["layer"],
                          "subject_resolved" if (r["subject_entity_id"] or r["subject_concept_id"]) else "unresolved",
                          utc_now(), r["evidence_state"]))
            for (usage_id, role) in conn.execute("SELECT usage_id, role FROM relation_usage WHERE relation_id = ?",
                                                 (r["id"],)).fetchall():
                conn.execute("INSERT INTO relation_usage(relation_id, usage_id, role) VALUES (?,?,?)",
                             (new_id, usage_id, role))
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
                            target_table="relation", target_id=new_id, quote=r["quote"], audit_verdict="pass",
                            reason=f"[authorship] Split from {r['id']}, which names several recorded authors in one "
                                   f"end: the document authored_by '{name}' (recorded author '{author}'), the same "
                                   "quote its evidence.",
                            new_state={**base, "split_from": r["id"], "author": author})
            # confirmed at once, so reconcile (which finds it through the readers' quote) leaves it as it is
            decide("confirm", new_id, {"review_state": "confirmed"},
                   f"'{author}' is one of the document's recorded authors (source.author).", r["quote"],
                   {"author": author})
            kept[author] = {"id": new_id}
        decide("split", r["id"], {"review_state": "superseded"},
               f"'{r['object_label']}' names {len(r['split_for'])} recorded authors in one end; split into one relation "
               f"each ({', '.join(parts)}).", r["quote"], {"split_into": parts})
        counts["authorship_split"] += 1
        done.append({"source_id": source_id, "relation_id": r["id"], "action": "split", "person": r["object_label"],
                     "quote": r["quote"], "into": parts})
    named = {a for a in recorded if a in kept}
    counts["authors_recorded"] += len(recorded)
    counts["authors_with_a_relation"] += len(named)
    counts["authors_never_named"] += len(recorded) - len(named)
    return counts, done


def _last_actor(conn: sqlite3.Connection, relation_id: str) -> str | None:
    from .reconcile import _effective_last
    last = _effective_last(conn, "relation", relation_id, skip_audits=True)
    return last["actor_id"] if last else None


# --------------------------------------------------------------------------- run, report

def run(conn: sqlite3.Connection, source_ids: list[str], *, dry_run: bool = False,
        parts: tuple[str, ...] = ("speakers", "authorship")) -> dict:
    """Apply names/v1 to these sources in one run (``dry_run``: change nothing, report what it would do)."""
    conn.row_factory = sqlite3.Row
    run_id = None if dry_run else f"run_{uuid.uuid4().hex}"
    totals: Counter = Counter()
    joined: list[dict] = []
    ambiguous: list[dict] = []
    authorship_done: list[dict] = []
    if run_id:
        with conn:
            conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                         (run_id, canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                                  "parts": list(parts)}), utc_now()))
    for sid in source_ids:          # one transaction per source: a reading job writing meanwhile is not held up
        with conn:
            if "speakers" in parts:
                counts, done, left = join_speakers(conn, sid, run_id=run_id)
                totals += counts
                joined += [d for d in done if d["statements"]]
                ambiguous += left
            if "authorship" in parts:
                counts, done = authorship(conn, sid, run_id=run_id)
                totals += counts
                authorship_done += done
    if run_id:
        with conn:
            conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                         (utc_now(), canonical_json({"job": JOB, "rule": RULE, "sources": len(source_ids),
                                                     "parts": list(parts), "counts": dict(totals)}), run_id))
    return {"run_id": run_id, "sources": len(source_ids), "counts": dict(sorted(totals.items())), "joined": joined,
            "ambiguous": ambiguous, "authorship": authorship_done}


def as_written(conn: sqlite3.Connection, source_id: str | None = None) -> list[dict]:
    """Every standing join: the name as written, the full name it joined, the statement and source (W4's "always
    saves the name", so the connections can be checked later)."""
    rows = conn.execute("""SELECT d.target_id, d.new_state, d.created_at, u.speaker,
                                  COALESCE(s.merged_into, s.id) AS source_id
                           FROM decision d JOIN usage u ON u.id = d.target_id JOIN passage p ON p.id = u.passage_id
                           JOIN source_version v ON v.id = p.version_id JOIN source s ON s.id = v.source_id
                           WHERE d.actor_id = ? AND d.target_table = 'usage' AND d.action = 'edit'
                           AND NOT EXISTS (SELECT 1 FROM decision x WHERE x.reverts_decision_id = d.id)
                           ORDER BY d.seq""", (ACTOR_ID,)).fetchall()
    out = []
    for r in rows:
        state = json.loads(r["new_state"])
        if source_id and r["source_id"] != source_id:
            continue
        out.append({"usage_id": r["target_id"], "source_id": r["source_id"], "as_written": state.get("as_written"),
                    "joined_to": state.get("speaker"), "kind": state.get("kind"), "speaker_now": r["speaker"],
                    "when": r["created_at"]})
    return out


def report_markdown(conn: sqlite3.Connection, result: dict) -> str:
    titles = dict(conn.execute("SELECT id, COALESCE(title, url) FROM source").fetchall())
    c = result["counts"]
    lines = [f"# Names in one source ({RULE})", "",
             (f"Run `{result['run_id']}`" if result["run_id"] else "Dry run") + f" over {result['sources']} sources. "
             f"Speakers: {c.get('speakers_joined', 0)} statements joined to a full name ({c.get('names_joined', 0)} "
             f"names); {c.get('names_left_ambiguous', 0)} names left because more than one full name fits "
             f"({c.get('speakers_left_ambiguous', 0)} statements). Authorship: {c.get('authorship_turned', 0)} turned "
             f"round, {c.get('authorship_confirmed', 0)} confirmed as a recorded author, {c.get('authorship_folded', 0)} "
             f"folded, {c.get('authorship_split', 0)} split ({c.get('authorship_made', 0)} relations made).", "",
             "Undo: `python -m archive names --undo RUN_ID --reason …`.", "", "| Count | n |", "|---|---:|"]
    lines += [f"| {k} | {n} |" for k, n in sorted(c.items())]
    lines += ["", "## Names joined", "", "| Source | As written | Full name | Kind | Statements |", "|---|---|---|---|---:|"]
    for j in sorted(result["joined"], key=lambda j: -j["statements"]):
        lines.append(f"| {titles.get(j['source_id'], j['source_id'])[:60]} (`{j['source_id']}`) | {j['as_written']} | "
                     f"{j['full_name']} | {j['kind']} | {j['statements']} |")
    lines += ["", "## Left: more than one full name fits", "", "| Source | Name | Fits | Statements |",
              "|---|---|---|---:|"]
    for a in sorted(result["ambiguous"], key=lambda a: -a["statements"]):
        lines.append(f"| `{a['source_id']}` | {a['as_written']} | {'; '.join(a['fits'])} | {a['statements']} |")
    lines += ["", "## Authorship", ""]
    for d in result["authorship"]:
        lines.append(f"- `{d['relation_id']}` {d['action']}: {d['person']} (`{d['source_id']}`)")
    return "\n".join(lines) + "\n"


def write_report(conn: sqlite3.Connection, result: dict, folder: Path) -> Path:
    import time
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = folder / f"names-{stamp}.md"
    path.write_text(report_markdown(conn, result), encoding="utf-8")
    (folder / f"names-{stamp}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
