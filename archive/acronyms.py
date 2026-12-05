"""Acronyms a source spells out, and a check on every acronym the matcher attached (rule acronyms/v1).

Sérgio, 24 Nov 2026 (docs/ACRONYMS.md): exact matching attaches "SSA" to same-sex attraction and "ILGA" to
ILGA World by the acronym alone. The source itself often says what it means. Software only, no model:

1. ``find_pairs``: every "full form (SHORT)" and "SHORT (full form)" in every passage goes into the table
   ``abbreviation``, both forms located. Strict: the full form's word initials spell the short form in
   order, starting with its first word, and it does not run across the end of a sentence.
2. ``check``: each acronym match gets a status from what its own source says (glossary pairs from
   ``definitions.abbreviation`` count too):

   - ``spelled_out``: the source spells the acronym as the record's own wording;
   - ``other_meaning``: only as something else ("skadelig seksuell atferd (SSA)"), or the source names
     another registry organisation with the acronym ("ILGA-Europe" beside "ILGA"): held;
   - ``mixed``: both: held;
   - ``ambiguous``: two records share the acronym and the source does not say which: held;
   - ``unexplained``: never spelled out: kept;
   - ``unexplained_alone``: a lexicon acronym never spelled out in a source with no other change-effort
     term: kept, and listed for a second look.

   Held means ``disputed`` (not published) by a decision of rule acronyms/v1 that quotes the evidence. A
   hold whose reason has gone (Sérgio added the wording to the lexicon) is lifted by an undo. A match a
   person has ruled on is never changed. Nothing is merged and nothing is attached.
3. ``report_markdown``: grouped so that Sérgio rules once per pair or name, not once per match.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from .db import canonical_json, read_copy_sql, record_decision, utc_now
from .definitions import _cell, _full_key, abbreviation as glossary_abbreviation, abbreviation_key, acronym_like
from .reconcile import _effective_last
from .seeds import expands, is_acronym, normalize_label
from .urls import short_hash

RULE = "acronyms/v1"
RULE_ID = f"rule:{RULE}"
HOLD = ("other_meaning", "mixed", "ambiguous")
STATUSES = ("spelled_out", "spelled_differently", "other_meaning", "mixed", "ambiguous", "unexplained",
            "unexplained_alone")
_QUOTES = "\"'“”‘’«»"
_IN_PARENS = re.compile(r"\(\s*([A-Z0-9][A-Za-z0-9.&+\-]{0,11}?)(?:s|['’]s)?\s*(?=[),;])")
_BEFORE_PARENS = re.compile(r"(?<![\w.&+\-])([A-Z0-9][A-Za-z0-9.&+\-]{0,11}?)(?:s|['’]s)?[ \t]*\(([^()]{3,200})\)")
_WORD = re.compile(r"[^\s/()\[\]]+")
_ENDS_SENTENCE = re.compile(r"[.!?;:][" + _QUOTES + r")\]]*$")
_LONGER = re.compile(r"[ \-–]([A-Z][\w’']+)")


# --- finding the pairs -------------------------------------------------------------------------------

def _letters(short: str) -> list[str]:
    return [ch for ch in short.upper() if ch.isalpha()]


def _initial(word: str) -> str:
    return word.lstrip(_QUOTES + "([").upper()[:1]


def _max_words(letters: list[str]) -> int:
    """At most min(letters + 5, letters × 2) words, as in Schwartz and Hearst (2003)."""
    return min(len(letters) + 5, 2 * len(letters))


def _humps(span: str) -> str:
    """Words for the initials: slashes split, and so do capitals inside a word ("SameSex")."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", span.replace("/", " "))


def full_before(short: str, text: str, paren: int) -> tuple[int, int] | None:
    """The shortest run of words just before ``text[paren]`` == '(' whose initials spell the short form."""
    letters = _letters(short)
    if len(letters) < 2:
        return None
    window = max(0, paren - 400)
    words = list(_WORD.finditer(text, window, paren))
    if window and words and words[0].start() == window:
        words = words[1:]                                   # cut by the window
    if not words:
        return None
    last = words[-1]
    end = last.start() + len(last.group(0).rstrip(_QUOTES + ",;:"))
    for k in range(1, min(len(words), _max_words(letters)) + 1):
        word = words[-k]
        if k > 1 and _ENDS_SENTENCE.search(word.group(0)):
            return None                                     # the full form does not cross a sentence end
        if _initial(word.group(0)) != letters[0]:
            continue
        start = word.start() + len(word.group(0)) - len(word.group(0).lstrip(_QUOTES + "(["))
        if start < end and expands(short, _humps(text[start:end])):
            return start, end
    return None


def full_after(short: str, text: str, start: int, end: int) -> tuple[int, int] | None:
    """The shortest opening of ``text[start:end]`` (a parenthesis) whose initials spell the short form and
    that ends there or at a punctuation mark."""
    letters = _letters(short)
    if len(letters) < 2:
        return None
    lead = re.match(r"[\s" + _QUOTES + r"]*(?:(?:the|an?)\s+)?", text[start:end], re.IGNORECASE)
    words = list(_WORD.finditer(text, start + lead.end(), end))
    if not words or _initial(words[0].group(0)) != letters[0]:
        return None
    first = words[0].start() + len(words[0].group(0)) - len(words[0].group(0).lstrip(_QUOTES + "(["))
    for k in range(1, min(len(words), _max_words(letters)) + 1):
        word = words[k - 1]
        stop = word.start() + len(word.group(0).rstrip(_QUOTES + ".,;:"))
        if _initial(word.group(0)) != letters[-1] or stop <= first:
            continue
        if not re.match(r"[\s" + _QUOTES + r"]*(?:$|[.,;:–—\-(])", text[stop:end]):
            continue
        if expands(short, _humps(text[first:stop])):
            return first, stop
    return None


def pairs_in(text: str) -> list[tuple[str, int, int, str, int, int]]:
    """(short form, start, end, full form, start, end) for each pair the text spells out."""
    out, seen = [], set()
    for m in _IN_PARENS.finditer(text):
        short = m.group(1)
        if acronym_like(short) and (span := full_before(short, text, m.start())):
            out.append((short, m.start(1), m.end(1), text[span[0]:span[1]], *span))
    for m in _BEFORE_PARENS.finditer(text):
        short = m.group(1)
        if acronym_like(short) and (span := full_after(short, text, m.start(2), m.end(2))):
            out.append((short, m.start(1), m.end(1), text[span[0]:span[1]], *span))
    return [p for p in out if not ((p[1], p[4]) in seen or seen.add((p[1], p[4])))]


def find_pairs(conn: sqlite3.Connection, *, log=print) -> dict:
    """Rebuild the table ``abbreviation`` from every passage (the function commits). Ids are stable."""
    conn.row_factory = sqlite3.Row
    run_id = f"run_{uuid.uuid4().hex}"
    now = utc_now()
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'matching', ?, ?)",
                     (run_id, canonical_json({"job": "abbreviations", "rule": RULE}), now))
    rows, passages = [], 0
    for p in conn.execute("SELECT p.id, p.text, v.source_id FROM passage p JOIN source_version v ON v.id = p.version_id"
                          f" WHERE {read_copy_sql('v')}"):   # once per page: not the copies a vision copy stands in for
        passages += 1
        for short, s0, s1, full, f0, f1 in pairs_in(p["text"]):
            rows.append(("abb_" + short_hash(f"{p['id']}|{s0}|{f0}"), p["id"], p["source_id"], short, s0, s1,
                         full, f0, f1, run_id, now))
        if passages % 20000 == 0:
            log(f"{passages} passages, {len(rows)} pairs")
    with conn:
        conn.execute("DELETE FROM abbreviation")
        conn.executemany("INSERT OR IGNORE INTO abbreviation(id, passage_id, source_id, short_form, short_start,"
                         " short_end, full_form, full_start, full_end, run_id, created_at)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
        counts = {"passages": passages, "pairs": len(rows), "sources": len({r[2] for r in rows}),
                  "short_forms": len({abbreviation_key(r[3]) for r in rows})}
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({"job": "abbreviations", "rule": RULE, "counts": counts}), run_id))
    return {"run_id": run_id, **counts}


# --- the check ---------------------------------------------------------------------------------------

def _words(text: str) -> list[str]:
    return _full_key(_humps(re.sub(r"\s*&\s*", " and ", text))).split()


def _inside(short: list[str], long: list[str]) -> bool:
    it = iter(long)
    return all(w in it for w in short)


_STOP = {"of", "for", "and", "the", "on", "in", "to", "a", "an", "or", "de", "da", "do", "das", "dos", "e", "la",
         "el", "y", "der", "die", "und", "og", "och"}


def _stems(words: list[str]) -> list[str]:
    return [w[:5] for w in words if w not in _STOP]


def sameness(full: str, wordings: list[str]) -> str | None:
    """How a full form a source gives compares with the record's wordings: ``same`` (case, punctuation and
    plural endings folded, or one inside the other in order when the shorter has two words or more);
    ``variant`` (another wording of the same name: more than half of the shorter one's words in common,
    two at least: "National Association of Research and Therapy of Homosexuality"); ``unknown`` when the
    record has no wording to compare (only its acronym); else None."""
    mine = _words(full)
    best = None
    comparable = [w for w in wordings if _words(w) and not is_acronym(w)]
    if not comparable:
        return "unknown"
    for wording in comparable:
        theirs = _words(wording)
        if mine == theirs:
            return "same"
        shorter, longer = sorted((mine, theirs), key=len)
        if len(shorter) >= 2 and _inside(shorter, longer):
            return "same"
        a, b = _stems(mine), _stems(theirs)
        common = len(set(a) & set(b))
        if common >= 2 and common > min(len(set(a)), len(set(b))) / 2:
            best = "variant"
    return best


def consistent(full: str, wordings: list[str]) -> bool:
    return sameness(full, wordings) is not None


def wordings(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """record id -> its wordings, the preferred one first."""
    out: dict[str, list[str]] = defaultdict(list)
    for query in ("SELECT id, pref_label FROM concept UNION ALL SELECT id, label FROM entity",
                  """SELECT concept_id, label FROM concept_label WHERE review_state NOT IN ('rejected', 'superseded')
                     UNION ALL SELECT entity_id, label FROM entity_variant
                     WHERE review_state NOT IN ('rejected', 'superseded')"""):
        for target, label in conn.execute(query):
            if label and label not in out[target]:
                out[target].append(label)
    return out


def _is_acronym_match(quote: str, labels: list[str]) -> bool:
    if not is_acronym(quote):
        return False
    return "-" not in quote or any(expands(quote, w) for w in labels if not is_acronym(w))


def acronym_matches(conn: sqlite3.Connection, labels: dict) -> list[dict]:
    rows = conn.execute(
        """SELECT u.id, u.quote, u.concept_id, u.entity_id, u.passage_id, u.char_start, u.char_end, u.review_state,
                  v.source_id FROM usage u JOIN passage p ON p.id = u.passage_id
                  JOIN source_version v ON v.id = p.version_id
           WHERE u.found_by = 'exact_match' AND u.review_state NOT IN ('rejected', 'superseded')""")
    out = []
    for r in rows:
        target = r["concept_id"] or r["entity_id"]
        if _is_acronym_match(r["quote"], labels.get(target, [])):
            out.append({**dict(r), "target": target})
    return out


def _evidence_quote(conn: sqlite3.Connection, a: sqlite3.Row) -> str:
    """The located pair with its parenthesis: "skadelig seksuell atferd (SSA)"."""
    start, end = min(a["short_start"], a["full_start"]), max(a["short_end"], a["full_end"])
    text = conn.execute("SELECT substr(text, ?, ?) FROM passage WHERE id = ?",
                        (start + 1, end - start + 1, a["passage_id"])).fetchone()[0]
    text = text if text.endswith(")") else text[:-1]
    return re.sub(r"\s+", " ", text).strip()


def source_evidence(conn: sqlite3.Connection, source_ids: set) -> dict:
    """source id -> short form key -> [{full, quote, kind, id}]: the pairs found in the text and the
    glossary pairs (definitions)."""
    out: dict = defaultdict(lambda: defaultdict(list))
    for a in conn.execute("SELECT * FROM abbreviation"):
        if a["source_id"] in source_ids:
            out[a["source_id"]][abbreviation_key(a["short_form"])].append({
                "full": re.sub(r"\s+", " ", a["full_form"]), "kind": "abbreviation", "id": a["id"],
                "quote": _evidence_quote(conn, a)})
    for d in conn.execute(
            """SELECT d.id, d.source_id, d.term, d.kind, d.refers_to, u.quote FROM definition d
               JOIN usage u ON u.id = d.usage_id WHERE d.review_state NOT IN ('rejected', 'superseded')"""):
        if d["source_id"] in source_ids and (found := glossary_abbreviation(dict(d))):
            out[d["source_id"]][abbreviation_key(found["short"])].append({
                "full": found["full"], "kind": "definition", "id": d["id"],
                "quote": d["term"] + ": " + re.sub(r"\s+", " ", d["quote"])})
    return out


def source_matches(conn: sqlite3.Connection, source_ids: set) -> tuple[dict, dict, set]:
    """From the exact matches of the sources: the registry names matched there (evidence that an acronym
    may mean another record); the records each names in full, not by acronym (source id -> record ->
    the words); and the sources with a change-effort term that is not an acronym."""
    names, in_full, on_topic = defaultdict(list), defaultdict(dict), set()
    for r in conn.execute(
            """SELECT v.source_id, u.quote, u.concept_id, u.entity_id, c.scheme FROM usage u
               JOIN passage p ON p.id = u.passage_id JOIN source_version v ON v.id = p.version_id
               LEFT JOIN concept c ON c.id = u.concept_id
               WHERE u.found_by = 'exact_match' AND u.review_state NOT IN ('rejected', 'superseded')"""):
        sid = r["source_id"]
        if is_acronym(r["quote"]):
            continue
        if r["scheme"] == "term":
            on_topic.add(sid)
        if sid not in source_ids:
            continue
        target = r["concept_id"] or r["entity_id"]
        in_full[sid].setdefault(target, re.sub(r"\s+", " ", r["quote"]))
        if r["entity_id"]:
            words = re.sub(r"\s+", " ", r["quote"])
            item = {"full": words, "kind": "usage", "target": r["entity_id"], "quote": words}
            if item not in names[sid]:
                names[sid].append(item)
    return names, in_full, on_topic


def _token(acronym: str, text: str) -> bool:
    return bool(re.search(r"(?<![A-Za-z])" + re.escape(acronym) + r"(?![A-Za-z])", text)) and text != acronym


def judge(matches: list[dict], evidence: dict, labels: dict, others: dict, in_full: dict,
          on_topic: set) -> dict[str, dict]:
    """usage id -> {status, evidence (the items that decided it), reason}. The source naming the record in
    full elsewhere ("same-sex attraction" beside "SSA") counts as spelling it out."""
    spans = defaultdict(set)
    for m in matches:
        spans[(m["passage_id"], m["char_start"], m["char_end"])].add(m["target"])
    out = {}
    for m in matches:
        key = abbreviation_key(m["quote"])
        given = evidence.get(m["source_id"], {}).get(key, [])
        judged = [(e, sameness(e["full"], labels.get(m["target"], []))) for e in given]
        mine = [{**e, "variant": how in ("variant", "unknown")} for e, how in judged if how]
        theirs = [e for e, how in judged if not how]
        if all(e.get("variant") for e in mine) and m["target"] in in_full.get(m["source_id"], {}):
            words = in_full[m["source_id"]][m["target"]]
            mine.append({"full": words, "kind": "full_match", "quote": words})
        if m["entity_id"]:
            theirs += [e for e in others.get(m["source_id"], []) if e["target"] != m["target"]
                       and _token(m["quote"], e["full"])]
        shared = spans[(m["passage_id"], m["char_start"], m["char_end"])] - {m["target"]}
        name = labels.get(m["target"], [m["target"]])[0]
        if mine and theirs:
            status = "mixed"
            reason = (f"The source spells {m['quote']} as its record's wording (“{mine[0]['full']}”) and also "
                      + (f"names another registry record with it: “{theirs[0]['full']}” ({theirs[0]['target']})."
                         if theirs[0]["kind"] == "usage" else f"as “{theirs[0]['full']}”."))
        elif mine and all(e.get("variant") for e in mine):
            status = "spelled_differently"
            reason = f"The source spells {m['quote']} as “{mine[0]['full']}”, another wording of {name}."
        elif mine:
            status, reason = "spelled_out", f"The source spells {m['quote']} as “{mine[0]['full']}”."
        elif theirs:
            status = "other_meaning"
            reason = (f"The source gives {m['quote']} as “{theirs[0]['full']}”, not as {name} "
                      f"({m['target']}).") if theirs[0]["kind"] != "usage" else (
                      f"The source names another registry record with {m['quote']}: “{theirs[0]['full']}” "
                      f"({theirs[0]['target']}).")
        elif shared:
            status = "ambiguous"
            reason = (f"{m['quote']} is a name of {len(shared) + 1} records ({', '.join(sorted(shared | {m['target']}))})"
                      " and the source does not say which.")
        elif m["concept_id"] and m["source_id"] not in on_topic:
            status, reason = "unexplained_alone", f"{m['quote']} is never spelled out, and the source has no other change-effort term."
        else:
            status, reason = "unexplained", f"{m['quote']} is never spelled out in the source."
        out[m["id"]] = {"status": status, "evidence": (theirs + [e for e in mine if e.get("variant")] or mine)[:4],
                        "reason": reason}
    return out


def assess(conn: sqlite3.Connection) -> tuple[list[dict], dict]:
    """Every acronym match and its verdict; changes nothing."""
    conn.row_factory = sqlite3.Row
    labels = wordings(conn)
    matches = acronym_matches(conn, labels)
    sources = {m["source_id"] for m in matches}
    names, in_full, on_topic = source_matches(conn, sources)
    return matches, judge(matches, source_evidence(conn, sources), labels, names, in_full, on_topic)


def check(conn: sqlite3.Connection, *, hold: bool = True) -> dict:
    """Judge every acronym match; hold or release by rule acronyms/v1 (the function commits)."""
    matches, verdicts = assess(conn)
    counts = Counter(f"status:{v['status']}" for v in verdicts.values())
    run_id = f"run_{uuid.uuid4().hex}"
    inputs = {"job": "acronym check", "rule": RULE, "matches": len(matches), "hold": hold}
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                     (run_id, canonical_json(inputs), utc_now()))
        for m in matches if hold else []:
            verdict = verdicts[m["id"]]
            last = _effective_last(conn, "usage", m["id"], skip_audits=True)
            ours = bool(last) and last["actor_id"] == RULE_ID
            if last and not ours and last["action"] != "propose":
                counts["kept_ruled_on"] += 1
                continue
            held = ours and last["action"] == "dispute" and m["review_state"] == "disputed"
            if verdict["status"] in HOLD:
                if held:
                    counts["still_held"] += 1
                elif m["review_state"] == "proposed":
                    conn.execute("UPDATE usage SET review_state = 'disputed' WHERE id = ?", (m["id"],))
                    record_decision(conn, actor_kind="model", actor_id=RULE_ID, run_id=run_id, action="dispute",
                                    target_table="usage", target_id=m["id"], reason=verdict["reason"],
                                    quote=verdict["evidence"][0]["quote"] if verdict["evidence"] else m["quote"],
                                    previous_state={"review_state": "proposed"},
                                    new_state={"review_state": "disputed", "rule": RULE, "status": verdict["status"],
                                               "evidence": [{k: e[k] for k in ("kind", "full") if k in e}
                                                            | {"id": e.get("id") or e.get("target")}
                                                            for e in verdict["evidence"]]})
                    counts["held"] += 1
            elif held:
                previous = json.loads(last["previous_state"] or "{}").get("review_state", "proposed")
                conn.execute("UPDATE usage SET review_state = ? WHERE id = ?", (previous, m["id"]))
                record_decision(conn, actor_kind="model", actor_id=RULE_ID, run_id=run_id, action="undo",
                                target_table="usage", target_id=m["id"], reverts_decision_id=last["id"],
                                reason=f"The hold no longer applies: {verdict['reason']}",
                                previous_state={"review_state": "disputed"}, new_state={"review_state": previous})
                counts["released"] += 1
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({**inputs, "counts": dict(counts)}), run_id))
    return {"run_id": run_id, "rule": RULE, "matches": len(matches), "counts": dict(sorted(counts.items())),
            "verdicts": verdicts, "matches_list": matches}


# --- groups: one ruling each -------------------------------------------------------------------------

def _group() -> dict:
    return {"matches": 0, "sources": set(), "full": "", "quote": "", "source": ""}


def _add(g: dict, m: dict, e: dict | None = None) -> None:
    g["matches"] += 1
    g["sources"].add(m["source_id"])
    if e and not g["full"]:
        g["full"], g["quote"], g["source"] = e["full"], e["quote"], m["source_id"]
        g["evidence_id"] = e.get("id") if e.get("kind") == "abbreviation" else None


def wording_groups(matches: list[dict], verdicts: dict) -> tuple[dict, dict, dict]:
    """(other wordings of the record, full forms meaning something else, other registry names beside the
    acronym), each keyed (acronym, record, folded words), with the matches and sources behind it."""
    variants, other, names = defaultdict(_group), defaultdict(_group), defaultdict(_group)
    for m in matches:
        v = verdicts[m["id"]]
        for e in v["evidence"]:
            if e.get("variant"):
                _add(variants[(m["quote"], m["target"], _full_key(e["full"]))], m, e)
            elif e["kind"] == "usage" and v["status"] in HOLD:
                _add(names[(m["quote"], m["target"], e["full"])], m, {**e, "full": e["full"]})
                names[(m["quote"], m["target"], e["full"])]["other"] = e["target"]
            elif e["kind"] in ("abbreviation", "definition") and v["status"] in HOLD:
                _add(other[(m["quote"], m["target"], _full_key(e["full"]))], m, e)
    return variants, other, names


def longer_names(conn: sqlite3.Connection, matches: list[dict], labels: dict) -> dict:
    """(acronym, record, next word) -> group: an organisation acronym followed by a capitalised word that,
    with it, is not a registry name ("ILGA Portugal", "NARTH Bulletin")."""
    known = {normalize_label(label) for ws in labels.values() for label in ws}
    out = defaultdict(_group)
    for m in matches:
        if not m["entity_id"]:
            continue
        after = conn.execute("SELECT substr(text, ?, 30) FROM passage WHERE id = ?",
                             (m["char_end"] + 1, m["passage_id"])).fetchone()[0] or ""
        hit = _LONGER.match(after)
        if hit and normalize_label(m["quote"] + after[:hit.end()]) not in known:
            name = f"{m['quote']} {hit.group(1)}"
            _add(out[(m["quote"], m["target"], hit.group(1))], m, {"full": name, "quote": name})
    return out


def candidate_pairs(conn: sqlite3.Connection, labels: dict) -> dict:
    """short form key -> {short, fulls (Counter), sources}: pairs the sources spell out where neither the
    short nor the full form is a lexicon or registry wording."""
    known = {normalize_label(label) for ws in labels.values() for label in ws}
    seen = defaultdict(lambda: {"sources": set(), "fulls": Counter(), "short": "", "example": None})
    for a in conn.execute("SELECT * FROM abbreviation ORDER BY source_id, passage_id, short_start"):
        full = re.sub(r"\s+", " ", a["full_form"])
        if normalize_label(a["short_form"]) in known or normalize_label(full) in known:
            continue
        g = seen[abbreviation_key(a["short_form"])]
        g["sources"].add(a["source_id"])
        g["fulls"][full] += 1
        g["short"] = g["short"] or a["short_form"]
        if g["example"] is None:
            g["example"] = (_evidence_quote(conn, a), a["source_id"])
    return seen


# --- the report --------------------------------------------------------------------------------------

def _titles(conn: sqlite3.Connection) -> dict:
    return {r[0]: r[1] or "" for r in conn.execute("SELECT id, title FROM source")}


def snapshot(conn: sqlite3.Connection, result: dict) -> dict:
    """What the next run compares with: held matches, candidate pairs and longer names, by sources."""
    labels = wordings(conn)
    matches, verdicts = result["matches_list"], result["verdicts"]
    held = sorted(r[0] for r in conn.execute(
        """SELECT u.id FROM usage u WHERE u.review_state = 'disputed' AND u.found_by = 'exact_match' AND
           (SELECT d.actor_id FROM decision d WHERE d.target_table = 'usage' AND d.target_id = u.id
            ORDER BY d.seq DESC LIMIT 1) = ?""", (RULE_ID,)))
    return {"run_id": result["run_id"], "made": utc_now(), "held": held,
            "statuses": dict(Counter(v["status"] for v in verdicts.values())),
            "candidates": {k: {"short": g["short"], "sources": len(g["sources"]), "full": g["fulls"].most_common(1)[0][0]}
                           for k, g in candidate_pairs(conn, labels).items()},
            "longer": {f"{q} {w}": len(g["sources"]) for (q, _, w), g in longer_names(conn, matches, labels).items()}}


def since_markdown(now: dict, before: dict | None) -> list[str]:
    """What changed since the last check: the connections that were not there before."""
    lines = ["## Since the last check", ""]
    if not before:
        return lines + ["The first check: nothing to compare with.", ""]
    lines.append(f"Compared with the check of {before.get('made', '?')[:16].replace('T', ' ')} (`{before.get('run_id')}`).")
    lines.append("")
    held, was = set(now["held"]), set(before.get("held", []))
    lines.append(f"- Held: {len(held)} (newly {len(held - was)}, lifted {len(was - held)}).")
    old = before.get("candidates", {})
    new = sorted(((k, c) for k, c in now["candidates"].items() if c["sources"] >= 2 and old.get(k, {}).get("sources", 0) < 2),
                 key=lambda i: -i[1]["sources"])
    grown = sorted(((k, c, old[k]["sources"]) for k, c in now["candidates"].items()
                    if k in old and old[k]["sources"] >= 2 and c["sources"] >= old[k]["sources"] + 2),
                   key=lambda i: -(i[1]["sources"] - i[2]))
    lines.append(f"- Pairs now spelled out in two sources or more that were not before: {len(new)}"
                 + (": " + "; ".join(f"{c['short']} = {c['full']} ({c['sources']})" for _, c in new[:20]) if new else "")
                 + ("; …" if len(new) > 20 else "") + ".")
    lines.append(f"- Pairs in at least two more sources than before: {len(grown)}"
                 + (": " + "; ".join(f"{c['short']} {was_n} → {c['sources']}" for _, c, was_n in grown[:20]) if grown else "")
                 + ("; …" if len(grown) > 20 else "") + ".")
    longer_old = before.get("longer", {})
    appeared = sorted((n, s) for n, s in now["longer"].items() if s >= 2 and longer_old.get(n, 0) < 2)
    lines.append(f"- Longer names now in two sources or more: {len(appeared)}"
                 + (": " + "; ".join(f"{n} ({s})" for n, s in appeared[:20]) if appeared else "") + ".")
    return lines + [""]


def _latest_snapshot(folder: Path) -> dict | None:
    found = sorted(folder.glob("acronyms-*.json"))
    return json.loads(found[-1].read_text(encoding="utf-8")) if found else None


def report_markdown(conn: sqlite3.Connection, result: dict, *, now: dict | None = None,
                    before: dict | None = None) -> str:
    conn.row_factory = sqlite3.Row
    matches, verdicts = result["matches_list"], result["verdicts"]
    labels = wordings(conn)
    titles = _titles(conn)
    pairs = conn.execute("SELECT COUNT(*), COUNT(DISTINCT source_id) FROM abbreviation").fetchone()
    now = now or snapshot(conn, result)
    status = Counter(v["status"] for v in verdicts.values())
    c = result["counts"]
    lines = [f"# Acronym check ({time.strftime('%Y-%m-%d')})", "",
             f"Rule {RULE} (`archive/acronyms.py`, docs/ACRONYMS.md); software only. Run `{result['run_id']}`.", "",
             "## Totals", "",
             f"- Pairs the sources spell out in their own text: {pairs[0]} in {pairs[1]} sources; glossary "
             "definitions count too.",
             f"- Acronym matches checked: {len(matches)}: " + "; ".join(f"{s.replace('_', ' ')} {status.get(s, 0)}"
                                                                     for s in STATUSES) + ".",
             f"- Held by this rule now (disputed, not published): {len(now['held'])}. This run: held {c.get('held', 0)}, "
             f"released {c.get('released', 0)}; a person had ruled on {c.get('kept_ruled_on', 0)} (left as they are).",
             ""]
    lines += since_markdown(now, before)
    by_acronym = defaultdict(Counter)
    for m in matches:
        by_acronym[(m["quote"], m["target"])][verdicts[m["id"]]["status"]] += 1
    lines += ["## By acronym", "",
              "| Acronym | Record | Matches | " + " | ".join(s.replace("_", " ") for s in STATUSES) + " |",
              "|---|---|---:|" + "---:|" * len(STATUSES)]
    for (quote, target), n in sorted(by_acronym.items(), key=lambda i: -sum(i[1].values())):
        lines.append(f"| {quote} | `{target}` | {sum(n.values())} | " + " | ".join(str(n.get(s, 0)) for s in STATUSES) + " |")
    variants, other, names = wording_groups(matches, verdicts)
    lines += ["", "## Spelled out as something else (one ruling each)", "",
              "Each row is one full form a source gives an acronym that is not its record's wording. If it is a "
              "wording of the same record, it goes into the lexicon or the registry (a dated seed file) and the "
              "holds lift on the next run; if it is another meaning, the holds stay.", ""]
    if other:
        lines += ["| Acronym | Record | Spelled out as | Sources | Matches held | Example |", "|---|---|---|---:|---:|---|"]
        for (quote, target, _), g in sorted(other.items(), key=lambda i: (-len(i[1]["sources"]), i[0])):
            lines.append(f"| {quote} | `{target}` | {_cell(g['full'], 80)} | {len(g['sources'])} | {g['matches']} | "
                         f"{_cell(g['quote'], 120)} ({_cell(titles.get(g['source']), 50)}, `{g['source']}`) |")
    else:
        lines.append("None.")
    lines += ["", "## Spelled differently: another wording of the same name (not held)", "",
              "The source's full form shares most of its words with the record's wording (Foundation for "
              "Federation, of for for), or the record has no full wording to compare. Kept as they are. Candidate "
              "wordings, and a record of how sources name the organisation or term; a wording Sérgio accepts goes "
              "in through a dated seed file.", ""]
    if variants:
        lines += ["| Acronym | Record | Spelled as | Sources | Matches |", "|---|---|---|---:|---:|"]
        for (quote, target, _), g in sorted(variants.items(), key=lambda i: (i[0][0], -len(i[1]["sources"]))):
            lines.append(f"| {quote} | `{target}` | {_cell(g['full'], 100)} | {len(g['sources'])} | {g['matches']} |")
    else:
        lines.append("None.")
    lines += ["", "## Another registry name with the same acronym in the source", "",
              "The source also names another registry record that contains the acronym, so the bare acronym may "
              "mean either: held.", ""]
    if names:
        lines += ["| Acronym | Record | Other name in the source | Its record | Sources | Matches held |",
                  "|---|---|---|---|---:|---:|"]
        for (quote, target, full), g in sorted(names.items(), key=lambda i: -len(i[1]["sources"])):
            lines.append(f"| {quote} | `{target}` | {_cell(full, 60)} | `{g['other']}` | {len(g['sources'])} | {g['matches']} |")
    else:
        lines.append("None.")
    lines += ["", "## Ambiguous: one acronym, several records", ""]
    ambiguous = Counter((m["quote"], m["target"]) for m in matches if verdicts[m["id"]]["status"] == "ambiguous")
    lines += [f"- {q} → `{t}`: {n} matches held" for (q, t), n in ambiguous.most_common()] or ["None."]
    lines += ["", "## Longer names around organisation acronyms (not registry names)", "",
              "An organisation acronym followed by a capitalised word: a branch or another organisation (ILGA "
              "Portugal), another wording of the same one (ILGA World), or the organisation's own product "
              "(SEGM Summary). Nothing is held for these; a branch or organisation added to the registry (a dated "
              "seed file) is matched as the longer name, and the bare acronym in its sources is then held. "
              "Listed when in two sources or more.", "",
              "| Acronym | Record | Longer name | Sources | Matches |", "|---|---|---|---:|---:|"]
    for (quote, target, word), g in sorted(longer_names(conn, matches, labels).items(),
                                           key=lambda i: (-len(i[1]["sources"]), i[0])):
        if len(g["sources"]) >= 2:
            lines.append(f"| {quote} | `{target}` | {quote} {word} | {len(g['sources'])} | {g['matches']} |")
    alone = defaultdict(Counter)
    for m in matches:
        if verdicts[m["id"]]["status"] == "unexplained_alone":
            alone[m["quote"]][m["source_id"]] += 1
    lines += ["", "## Never spelled out, and nothing else on the topic (lexicon acronyms)", "",
              "Kept, not held: most are sources that use the acronym as insiders do. Worth a look for another "
              "meaning.", ""]
    for quote, per in sorted(alone.items(), key=lambda i: -len(i[1])):
        lines += [f"### {quote}: {len(per)} sources", ""]
        lines += [f"- {_cell(titles.get(sid), 80) or '(no title)'} (`{sid}`): {n}" for sid, n in per.most_common(25)]
        if len(per) > 25:
            lines.append(f"- … and {len(per) - 25} more")
        lines.append("")
    if not alone:
        lines += ["None.", ""]
    lines += candidates_markdown(conn, labels)
    return "\n".join(lines) + "\n"


def candidates_markdown(conn: sqlite3.Connection, labels: dict, limit: int = 60) -> list[str]:
    """Short forms spelled out in two sources or more where neither form is a lexicon or registry label."""
    rows = sorted(((k, g) for k, g in candidate_pairs(conn, labels).items() if len(g["sources"]) >= 2),
                  key=lambda i: (-len(i[1]["sources"]), i[0]))
    lines = ["## Pairs the lexicon and the registry do not have (candidates)", "",
             f"{len(rows)} short forms spelled out in two sources or more, neither form a label; the {min(limit, len(rows))}"
             " most common. Candidates for Sérgio, through a dated seed file; nothing is added from here.", "",
             "| Short form | Full forms (most common first) | Sources |", "|---|---|---:|"]
    for _, g in rows[:limit]:
        fulls = " / ".join(f for f, _ in g["fulls"].most_common(3))
        lines.append(f"| {g['short']} | {_cell(fulls, 160)} | {len(g['sources'])} |")
    return lines + [""]


def write_report(conn: sqlite3.Connection, result: dict, folder: Path) -> Path:
    """The report, and next to it the snapshot the next check compares with (not for a report-only run)."""
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    before = _latest_snapshot(folder)
    now = snapshot(conn, result)
    path = folder / f"acronyms-{stamp}.md"
    path.write_text(report_markdown(conn, result, now=now, before=before), encoding="utf-8")
    if result["run_id"].startswith("run_"):
        (folder / f"acronyms-{stamp}.json").write_text(json.dumps(now, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
