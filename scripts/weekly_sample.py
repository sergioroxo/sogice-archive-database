"""Sérgio's weekly sample (D9, S6 step 5): a blind file of records to check, and a separate key.

The weekly sample is a Markdown file in ``data/review/researcher/`` and its key. Sérgio answers it either in
the researcher interface (``python -m archive serve``, S7: each answer is recorded at once as his decision)
or on the file (a verdict and a line under each item; a session then records them with ``--record``). This
script writes the file and its key; it opens the database read-only and calls no model.

What is drawn (``MIX``, 40 items by default, D9): records the pipeline produced and nobody has ruled on,
by kind and by how sure the pipeline is, so each kind's error rate can be measured against his judgement:

- statements (readings, after ``reconcile``): agreed by both readers; found by one reader (published as
  "found by one reader" and never measured); disputed pairs (shown as two readings, A and B);
- relations: agreed; held (one reader); disputed pairs; confirmed or rejected by the software rules
  (``rule:relations/…``), which no person has checked;
- definitions (``archive/definitions.py``): agreed; one reader.

The file is blind: no model names, no agreement, no rule. The key (``data/review/keys/``) holds the
record ids, the kind and stratum, and which model each reading came from. Test-set sources (both splits)
are left out, so the weekly sample and the evaluation stay apart, and so are records already drawn in an
earlier week. Blind recall passages (S17) join once the codebook (``docs/CODEBOOK.md``) is settled.

From week 2, ``REPEATS`` item(s) he already ruled on come back unannounced, exactly as he saw them (his
answers removed). They change no record; the results compare his two verdicts, so the pipeline is measured
against a person whose own consistency is known (Sérgio, 24 Nov: "humans will fail, and will get distracted").

    .venv/bin/python scripts/weekly_sample.py --week 1
    .venv/bin/python scripts/weekly_sample.py --week 1 --record --dry-run   # then without --dry-run

Recording (``--record``) reads his verdicts back, with the key and a corrections file
(``week-NN-corrections.json`` next to the sample: for each item whose note says what the right value is,
the fields to set, or a note the archive cannot hold yet, or "hold" to leave it for a question), and makes
each one a researcher ruling (``archive/researcher.py``), all in one run that ``--undo RUN_ID`` reverses:

- agree → confirm; correct → edit with the corrected fields, or dispute with the correction as a note;
- disagree → a relation or definition is rejected; a statement is disputed (with any field he gave);
- two readings: the one he picks is confirmed and the other rejected; both → both confirmed; neither →
  both rejected.

It then writes ``week-NN-results.md``: how often each kind was right as recorded, with a 95% interval. A
relation's verdict judges its "stated by" too, and the sample says so (W8, 9 Dec 2026). A rule-rejected
relation is recorded as rejected, so his "agree" there overturns the rule (W7, 9 Dec 2026); the results show the
rules' rulings upheld or overturned.
A week answered in the interface needs no recording: ``--results`` reads his answers from the decisions
(``archive/researcher.py``, ``answers``) and writes the same file.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive import db, paths, researcher, testset  # noqa: E402
from archive.stats import shown  # noqa: E402
from archive.urls import host_of  # noqa: E402

MIX = (   # (kind, stratum, count, part): part "random" or "high-stakes" (D9)
    ("statement", "agreed", 7, "random"),
    ("statement", "one_reader", 9, "random"),
    ("relation", "agreed", 3, "random"),
    ("relation", "one_reader", 4, "random"),
    ("definition", "agreed", 4, "random"),
    ("definition", "one_reader", 3, "random"),
    ("statement", "disputed", 4, "high-stakes"),
    ("relation", "disputed", 2, "high-stakes"),
    ("relation", "rule_confirmed", 2, "high-stakes"),
    ("relation", "rule_rejected", 2, "high-stakes"),
)
REPEATS = 1   # items he already ruled on, shown again unannounced, to measure his own consistency (24 Nov)
CONFIDENCE = {"agreed": "two_readers_agree", "one_reader": "one_reader", "disputed": "readers_disagree"}
CONTEXT = 350
STANCE_WORDS = {"endorses": "in favour of change efforts", "criticizes": "against change efforts",
                "denies": "denies something about change efforts", "minimizes": "plays down harm",
                "acknowledges": "acknowledges", "reports": "reports neutrally", "describes": "describes neutrally",
                "mixed": "mixed", "unclear": "unclear", "unknown": "not given", "not_applicable": "no position"}


def open_read_only(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def excluded_sources(testset_file: Path) -> set:
    """Test-set sources, both splits (only their ids are read)."""
    if not testset_file.exists():
        return set()
    data = testset.load_testset(testset_file)
    return {s for e in data["entries"] for s in testset.entry_sources(e)}


def drawn_before(keys_dir: Path) -> set:
    out: set = set()
    for path in sorted(keys_dir.glob("researcher-week-*.json")):
        for item in json.loads(path.read_text(encoding="utf-8")).get("items", []):
            out.update(item["ids"])
    return out


def _source_of(conn, passage_id: str) -> str:
    row = conn.execute("SELECT s.id, s.merged_into FROM passage p JOIN source_version v ON v.id = p.version_id"
                       " JOIN source s ON s.id = v.source_id WHERE p.id = ?", (passage_id,)).fetchone()
    return row["merged_into"] or row["id"]


def statements(conn) -> list[dict]:
    """Current statements of the readers with their current assessment (relation-only evidence left out)."""
    return [dict(r) for r in conn.execute(
        """SELECT u.id, u.passage_id, u.char_start, u.char_end, u.quote, u.speaker, u.quoted_party,
                  u.attribution_mode, u.stance, u.review_state, r.model, a.confidence, a.counterpart_id,
                  COALESCE(s.merged_into, s.id) AS source_id
           FROM usage u JOIN assessment a ON a.target_table = 'usage' AND a.target_id = u.id AND a.current = 1
           JOIN run r ON r.id = u.run_id AND r.role = 'reading'
           JOIN passage p ON p.id = u.passage_id JOIN source_version v ON v.id = p.version_id
           JOIN source s ON s.id = v.source_id
           WHERE u.entity_id IS NULL AND u.evidence_state = 'located'
             AND u.review_state NOT IN ('rejected', 'superseded')
             AND NOT (u.stance = 'not_applicable' AND u.attribution_mode = 'unknown'
                      AND EXISTS (SELECT 1 FROM relation_usage ru WHERE ru.usage_id = u.id))""")]


def relations(conn) -> list[dict]:
    rows = [dict(r) for r in conn.execute(
        """SELECT x.id, x.subject_label, x.type, x.object_label, x.attribution, x.review_state,
                  a.confidence, a.counterpart_id, u.passage_id, u.char_start, u.char_end, u.quote, r.model,
                  (SELECT d.actor_id || ' ' || d.action FROM decision d WHERE d.target_table = 'relation'
                     AND d.target_id = x.id AND d.actor_id LIKE 'rule:relations/%' ORDER BY d.seq DESC LIMIT 1) AS rule
           FROM relation x JOIN assessment a ON a.target_table = 'relation' AND a.target_id = x.id AND a.current = 1
           JOIN relation_usage ru ON ru.relation_id = x.id JOIN usage u ON u.id = ru.usage_id
           JOIN run r ON r.id = u.run_id
           WHERE x.review_state <> 'superseded' AND u.passage_id IS NOT NULL
           GROUP BY x.id""")]
    for r in rows:
        r["source_id"] = _source_of(conn, r["passage_id"])
        # a rule's ruling counts only while the relation stands as it left it: relations/v2 reopened some of v1's
        # rejections (an 'edit'), and those are open relations again
        action = (r.get("rule") or "").rsplit(" ", 1)[-1]
        if action not in ("reject", "confirm") or r["review_state"] != {"reject": "rejected", "confirm": "confirmed"}[action]:
            r["rule"] = None
    return rows


def definition_rows(conn) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT d.id, d.term, d.shared, d.kind, d.refers_to, d.usage_id, d.source_id, d.review_state, u.passage_id, u.char_start,
                  u.char_end, u.quote, r.model, a.confidence,
                  (SELECT COUNT(*) FROM definition o WHERE o.usage_id = d.usage_id) AS list_size
           FROM definition d JOIN usage u ON u.id = d.usage_id JOIN run r ON r.id = d.run_id
           JOIN assessment a ON a.target_table = 'definition' AND a.target_id = d.id AND a.current = 1
           WHERE d.review_state NOT IN ('rejected', 'superseded')""")]


def candidates(conn, kind: str, stratum: str) -> list[list[dict]]:
    """Items of one stratum; an item is a list of records (two for a disputed pair)."""
    if kind == "definition":
        rows = [r for r in definition_rows(conn) if r["confidence"] == CONFIDENCE[stratum]]
        return [[r] for r in rows]
    rows = statements(conn) if kind == "statement" else relations(conn)
    if stratum.startswith("rule_"):
        action = {"rule_confirmed": "confirm", "rule_rejected": "reject"}[stratum]
        return [[r] for r in rows if (r.get("rule") or "").endswith(" " + action)]
    if kind == "relation":
        rows = [r for r in rows if not r.get("rule")]   # rule-decided relations are their own strata
    if stratum != "disputed":
        return [[r] for r in rows if r["confidence"] == CONFIDENCE[stratum]
                and (kind == "relation" or r["review_state"] != "disputed")]
    by_id = {r["id"]: r for r in rows}
    pairs, seen = [], set()
    for r in rows:
        other = by_id.get(r["counterpart_id"])
        if r["confidence"] == "readers_disagree" and other and frozenset((r["id"], other["id"])) not in seen:
            seen.add(frozenset((r["id"], other["id"])))
            pairs.append(sorted((r, other), key=lambda x: x["id"]))
    return pairs


def draw(conn, *, seed: int, mix=MIX, exclude_sources: set = frozenset(), exclude_ids: set = frozenset()) -> list[dict]:
    rng = random.Random(seed)
    items = []
    for kind, stratum, count, part in mix:
        pool = [group for group in candidates(conn, kind, stratum)
                if group[0]["source_id"] not in exclude_sources and not {r["id"] for r in group} & exclude_ids]
        pool.sort(key=lambda g: g[0]["id"])
        for group in rng.sample(pool, min(count, len(pool))):
            if len(group) == 2:
                rng.shuffle(group)   # A and B in a random order
            items.append({"kind": kind, "stratum": stratum, "part": part, "records": group, "available": len(pool)})
    rng.shuffle(items)
    return items


# --------------------------------------------------------------------------- rendering

def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def in_context(conn, passage_id: str, start: int, end: int, width: int = CONTEXT) -> str:
    text = conn.execute("SELECT text FROM passage WHERE id = ?", (passage_id,)).fetchone()[0]
    left, right = max(0, start - width), min(len(text), end + width)
    before, after = text[left:start], text[end:right]
    if left > 0 and " " in before:
        before = before[before.index(" ") + 1:]
    if right < len(text) and " " in after:
        after = after[:after.rindex(" ")]
    return ("…" if left > 0 else "") + _flat(before) + " ⟦" + _flat(text[start:end]) + "⟧ " + _flat(after) \
        + ("…" if right < len(text) else "")


def source_line(conn, source_id: str) -> str:
    s = conn.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone()
    if s["published_date"]:
        when = f"{s['published_date']} (published, {s['published_date_certainty']})"
    elif s["captured_date"]:
        when = f"{s['captured_date']} (Wayback capture)"
    else:
        when = "no date"
    return f"{_flat(s['title']) or '(no title)'} — {host_of(s['url'])}, {when} · `{source_id}`"


def links_line(conn, source_id: str, passage_id: str) -> str:
    """Where to see the whole source: the page, its Wayback copy, and the text the archive holds."""
    s = conn.execute("SELECT url, archive_url FROM source WHERE id = ?", (source_id,)).fetchone()
    v = conn.execute("SELECT v.text_path FROM passage p JOIN source_version v ON v.id = p.version_id WHERE p.id = ?",
                     (passage_id,)).fetchone()
    parts = [f"[page]({s['url']})"]
    if s["archive_url"]:
        parts.append(f"[Wayback copy]({s['archive_url']})")
    if v and v["text_path"]:
        parts.append(f"[text held](file://{(paths.data_dir() / v['text_path']).resolve()})")
    return "**Links:** " + " · ".join(parts)


def _reading(r: dict) -> str:
    quoting = f"; quoting {r['quoted_party']}" if r.get("quoted_party") else ""
    return (f"spoken by **{_flat(r['speaker']) or 'unknown'}** ({r['attribution_mode'].replace('_', ' ')}{quoting}); "
            f"stance: **{STANCE_WORDS.get(r['stance'], r['stance'])}**")


def _relation(r: dict) -> str:
    """A relation as he judges it: the two names, the type, and who states it (W8, 9 Dec 2026: his verdict covers
    the "stated by" too, so it is always shown, even when the readers gave none)."""
    by = _flat(r.get("attribution")) or "not recorded"
    return f"**{_flat(r['subject_label'])}** — {r['type'].replace('_', ' ')} → **{_flat(r['object_label'])}** (stated by {by})"


def blank_block(block: str, n: int, pair: bool) -> str:
    """An earlier item as he saw it, renumbered, with his answers removed."""
    block = re.sub(r"^## \d+ ·", f"## {n} ·", block.strip(), count=1)
    block = re.sub(r"^- Verdict[^\n]*$", "- Verdict (A / B / both / neither): " if pair
                   else "- Verdict (agree / disagree / correct): ", block, flags=re.M)
    return re.sub(r"^- Note:[^\n]*$", "- Note: ", block, flags=re.M)


def _passage_of(conn, table: str, record_id: str) -> str | None:
    sql = {"usage": "SELECT passage_id FROM usage WHERE id = ?",
           "definition": "SELECT u.passage_id FROM definition d JOIN usage u ON u.id = d.usage_id WHERE d.id = ?",
           "relation": "SELECT u.passage_id FROM relation_usage ru JOIN usage u ON u.id = ru.usage_id"
                       " WHERE ru.relation_id = ? AND u.passage_id IS NOT NULL"}[table]
    row = conn.execute(sql, (record_id,)).fetchone()
    return row[0] if row else None


def interface_verdicts(conn, week: int) -> dict:
    """{item: {"verdict", "said", "note"}} from his answers in the interface (standing decisions)."""
    if conn is None:
        return {}
    out = {}
    for key, a in researcher.answers(conn, f"week-{week:02d}#").items():
        out[int(key.split("#")[1])] = {"verdict": a["verdict"], "said": a["verdict"], "note": a.get("note") or ""}
    return out


def repeat_candidates(folder: Path, week: int, conn=None) -> list[dict]:
    """Items of earlier weeks he gave a verdict on (never a repeat of a repeat), with the block he saw: verdicts
    from the filled-in file and, with ``conn``, his answers in the interface."""
    out = []
    for path in sorted((folder / "keys").glob("researcher-week-*.json")):
        key = json.loads(path.read_text(encoding="utf-8"))
        sample = folder / "researcher" / f"week-{key['week']:02d}-{key['date']}.md"
        if key["week"] >= week or not sample.exists():
            continue
        text = sample.read_text(encoding="utf-8")
        verdicts = {**read_verdicts(text), **interface_verdicts(conn, key["week"])}
        blocks = {int(re.match(r"## (\d+)", b).group(1)): b for b in re.split(r"\n(?=## \d+ · )", text)[1:]}
        for item in key["items"]:
            v = verdicts.get(item["n"])
            if item.get("part") != "repeat" and v and v["verdict"] and item["n"] in blocks:
                out.append({"kind": item["kind"], "stratum": "repeat", "part": "repeat", "key": item,
                            "block": blocks[item["n"]],
                            "repeat_of": {"week": key["week"], "n": item["n"], "verdict": v["verdict"], "said": v["said"]}})
    return out


def render_item(conn, n: int, item: dict) -> list[str]:
    if item.get("block"):   # a repeat: as he saw it, with the links added if that week had none
        old = item["key"]
        text = blank_block(item["block"], n, len(old["ids"]) == 2)
        passage = _passage_of(conn, old["table"], old["ids"][0])
        if "**Links:**" not in text and passage:
            text = re.sub(r"(\*\*Source:\*\*[^\n]*\n)", lambda m: m.group(1) + "\n"
                          + links_line(conn, old["source_id"], passage) + "\n", text, count=1)
        return text.rstrip().split("\n") + [""]
    records, kind = item["records"], item["kind"]
    first = records[0]
    lines = [f"## {n} · {kind.capitalize()}", "", f"**Source:** {source_line(conn, first['source_id'])}", "",
             links_line(conn, first["source_id"], first["passage_id"]), "",
             "> " + in_context(conn, first["passage_id"], first["char_start"], first["char_end"]), ""]
    if len(records) == 2:
        if kind == "statement" and re.sub(r"\W+", "", records[1]["quote"]) != re.sub(r"\W+", "", first["quote"]):
            lines += [f"(Reading B marks: “{_flat(records[1]['quote'])}”)", ""]
        show = _reading if kind == "statement" else _relation
        lines += ["**Two readings of the marked words:**", "", f"- A: {show(records[0])}", f"- B: {show(records[1])}", "",
                  "- Verdict (A / B / both / neither): ", "- Note: ", ""]
        return lines
    if kind == "statement":
        lines.append(f"**Recorded:** {_reading(first)}.")
    elif kind == "relation":
        lines.append(f"**Recorded:** the source states {_relation(first)}.")
    else:
        shared = (f" The text gives these words as the explanation of {first['list_size']} terms; this is one of them."
                  if first["shared"] else "")
        if first.get("kind") == "names":
            lines.append(f"**Recorded:** the text names **“{_flat(first['term'])}”** as a form of "
                         f"**{_flat(first['refers_to']) or 'something else'}** in the marked words (it does not define it).{shared}")
        else:
            lines.append(f"**Recorded:** the text defines **“{_flat(first['term'])}”** with the marked words.{shared}")
    lines += ["", "- Verdict (agree / disagree / correct): ", "- Note: ", ""]
    return lines


def render(conn, items: list[dict], week: int, date: str) -> str:
    lines = [f"# Weekly sample, week {week} ({date})", "",
             f"{len(items)} records the pipeline produced, drawn at random by kind. They are "
             "shown blind: no models, no agreement, no rule. Under each, fill in the verdict and, if you like, a "
             "line. A session records your verdicts as researcher decisions and works out the error rate per kind.",
             "",
             "- **Statement:** are the marked words a statement worth recording, is the speaker right, is the stance "
             "toward change efforts right? *agree*, *disagree* (say what is wrong), or *correct* (write the right "
             "speaker or stance).",
             "- **Relation:** does the source state this, about these two, in the marked words, and is it stated by "
             "the one named? Your verdict covers the *stated by* too: if only that is wrong, answer *correct* and "
             "write who states it.",
             "- **Definition:** do the marked words explain this term in this text?",
             "- **Two readings (A / B):** which reading of the marked words is right: A, B, both or neither?",
             "", "⟦ ⟧ marks the recorded words; the rest is the text around them.", ""]
    for n, item in enumerate(items, 1):
        lines += render_item(conn, n, item)
    return "\n".join(lines)


def keys(items: list[dict], week: int, date: str, seed: int) -> dict:
    def entry(n, it):
        if it.get("block"):
            old = it["key"]
            return {"n": n, "kind": old["kind"], "stratum": "repeat", "part": "repeat", "repeat_of": it["repeat_of"],
                    "source_id": old["source_id"], "table": old["table"], "ids": old["ids"],
                    "readings": old.get("readings", {})}
        return None
    return {"week": week, "date": date, "seed": seed, "mix": [list(m) for m in MIX],
            "items": [entry(n, it) or {"n": n, "kind": it["kind"], "stratum": it["stratum"], "part": it["part"],
                       "available": it["available"], "source_id": it["records"][0]["source_id"],
                       "table": {"statement": "usage"}.get(it["kind"], it["kind"]),
                       "ids": [r["id"] for r in it["records"]],
                       "readings": {label: r.get("model") for label, r in zip("AB", it["records"])}}
                      for n, it in enumerate(items, 1)]}


# --------------------------------------------------------------------------- recording his verdicts

VERDICT = re.compile(r"\s*(agree|disagree|correct|both|neither|a|b)\b", re.IGNORECASE)
RIGHT, CORRECTED, WRONG = "right as recorded", "corrected", "wrong"


def read_verdicts(text: str) -> dict:
    """{item number: {"verdict", "said", "note"}} from a filled-in sample file."""
    out = {}
    for block in re.split(r"\n(?=## \d+ · )", text)[1:]:
        n = int(re.match(r"## (\d+)", block).group(1))
        said = (re.search(r"^- Verdict[^:]*:(.*)$", block, re.M) or [None, ""])[1].strip()
        note = (re.search(r"^- Note:(.*)$", block, re.M) or [None, ""])[1].strip()
        m = VERDICT.match(said)
        out[n] = {"verdict": m.group(1).lower() if m else None, "said": said, "note": note}
    return out


def plan(key: dict, verdicts: dict, corrections: dict, primary_model: str | None = None) -> tuple[list[dict], list[dict]]:
    """The rulings to record, and the items left out (held for a question, or with no verdict)."""
    rulings, left = [], []
    for item in key["items"]:
        n, table, ids = item["n"], item["table"], item["ids"]
        if item.get("part") == "repeat":   # measures him, changes no record
            continue
        v, c = verdicts.get(n) or {}, corrections.get(str(n)) or {}
        if c.get("verdict"):   # his later word on an item (he misread it, or answered a question about it)
            v = {**v, "verdict": c["verdict"], "said": c.get("said", c["verdict"])}
        if c.get("hold"):
            left.append({"n": n, "why": c["hold"]})
            continue
        if not v.get("verdict"):
            left.append({"n": n, "why": f"no verdict read from {v.get('said')!r}"})
            continue
        reason = f"Weekly sample, week {key['week']}, item {n}: {v['said']}" + (f". Note: {v['note']}" if v["note"] else "")
        base = {"n": n, "table": table, "reason": reason, "verdict": v["verdict"], "kind": item["kind"],
                "stratum": item["stratum"]}
        try:   # the same mapping as an answer given in the interface (archive/researcher.py)
            made = researcher.rulings_for(table, ids, v["verdict"], fields=c.get("fields"), note=c.get("note"),
                                          readings=item.get("readings"), primary_model=primary_model)
        except researcher.ResearcherError as exc:
            left.append({"n": n, "why": f"{exc} (corrections file)" if v["verdict"] == "correct" else str(exc)})
            continue
        rulings += [{**base, **r} for r in made]
    return rulings, left


def outcome(item: dict, verdict: str) -> str:
    """How the record as it stands fared. A rule-rejected relation stands as the rule's rejection, so his "agree"
    (the source does state it) or a correction overturns the rule, and only "disagree" upholds it (W7, 9 Dec 2026:
    weeks 1 and 2 counted his agree there as right)."""
    if len(item["ids"]) == 2:
        return RIGHT if verdict == "both" else WRONG   # a dispute is a false alarm when both readings are right
    if item.get("stratum") == "rule_rejected":
        return RIGHT if verdict == "disagree" else WRONG
    return {"agree": RIGHT, "correct": CORRECTED}.get(verdict, WRONG)


RULE_WORDS = {RIGHT: "rule upheld", CORRECTED: "rule upheld once corrected", WRONG: "rule overturned"}


def effective(verdicts: dict, corrections: dict) -> dict:
    """His verdicts, with the later word the corrections file records for an item."""
    out = dict(verdicts)
    for n, c in corrections.items():
        if c.get("verdict") and int(n) in out:
            out[int(n)] = {**out[int(n)], "verdict": c["verdict"], "said": c.get("said", c["verdict"])}
    return out


def consistency(folder: Path, upto: int, conn=None) -> list[dict]:
    """Every repeated item up to this week: his verdict then and now (a later word on the first one noted)."""
    out = []
    for path in sorted((folder / "keys").glob("researcher-week-*.json")):
        key = json.loads(path.read_text(encoding="utf-8"))
        sample = folder / "researcher" / f"week-{key['week']:02d}-{key['date']}.md"
        if key["week"] > upto or not sample.exists():
            continue
        now = {**read_verdicts(sample.read_text(encoding="utf-8")), **interface_verdicts(conn, key["week"])}
        for item in key["items"]:
            if item.get("part") != "repeat" or not (now.get(item["n"]) or {}).get("verdict"):
                continue
            then = item["repeat_of"]
            fixes = folder / "researcher" / f"week-{then['week']:02d}-corrections.json"
            later = (json.loads(fixes.read_text(encoding="utf-8")).get(str(then["n"])) or {}).get("verdict") \
                if fixes.exists() else None
            out.append({"week": key["week"], "n": item["n"], "then": then, "now": now[item["n"]]["verdict"],
                        "later": later, "same": now[item["n"]]["verdict"] == then["verdict"]})
    return out


def results(key: dict, verdicts: dict, left: list[dict], run_id: str | None, repeats: list[dict] = ()) -> str:
    held = {x["n"] for x in left}
    lines = [f"# Weekly sample, week {key['week']}: results", "",
             f"Drawn {key['date']} (seed {key['seed']}); recorded as researcher rulings in "
             + ", ".join(f"run `{r}`" for r in run_id.split(", "))
             + f" (undo a run: `scripts/weekly_sample.py --week {key['week']} --undo RUN_ID`)." if run_id else
             f"Drawn {key['date']} (seed {key['seed']}); not recorded yet (dry run).", "",
             "Right as recorded: agree (or, for two readings, both right: the dispute was a false alarm). "
             "Corrected: right once a field is changed. Wrong: disagree, or a pick between two readings. "
             "A relation as recorded includes its *stated by*: his verdict judges that too (W8, 9 Dec 2026). "
             "A relation a rule rejected is recorded as rejected: his *agree* (the source states it) or a correction "
             "overturns the rule and counts as wrong; *disagree* upholds it (W7, 9 Dec 2026). "
             "Intervals are 95% (Wilson); with a handful of items they are wide.", "",
             "| Kind | Stratum | Items | Right as recorded | Corrected | Wrong |", "|---|---|---:|---:|---:|---:|"]
    seen, rules_rows = [], []
    for kind, stratum, *_ in key["mix"]:
        group = [i for i in key["items"] if (i["kind"], i["stratum"]) == (kind, stratum) and i["n"] not in held]
        if not group or (kind, stratum) in seen:
            continue
        seen.append((kind, stratum))
        got = [outcome(i, verdicts[i["n"]]["verdict"]) for i in group]
        cells = [shown(got.count(x), len(got)) for x in (RIGHT, CORRECTED, WRONG)]
        lines.append(f"| {kind} | {stratum.replace('_', ' ')} | {len(group)} | " + " | ".join(cells) + " |")
        if stratum.startswith("rule_"):
            rules_rows.append((stratum, group, got))
    if rules_rows:
        lines += ["", "## The software rules", "",
                  "How the relation rules' rulings fared against his verdict (on a rejection, agree means the rule "
                  "was wrong).", "", "| Rule ruling | Items | Verdicts | Rule upheld | Rule overturned |",
                  "|---|---:|---|---:|---:|"]
        for stratum, group, got in rules_rows:
            said = ", ".join(f"item {i['n']} {verdicts[i['n']]['verdict']} → {RULE_WORDS[g]}" for i, g in zip(group, got))
            upheld = sum(g != WRONG for g in got)
            lines.append(f"| {stratum.replace('rule_', '')} | {len(group)} | {said} | {shown(upheld, len(got))} | "
                         f"{shown(len(got) - upheld, len(got))} |")
    if left:
        lines += ["", "Not recorded:", ""] + [f"- item {x['n']}: {x['why']}" for x in left]
    if repeats:
        mine = [r for r in repeats if r["week"] == key["week"]]
        lines += ["", "## His consistency (items shown again, unannounced)", ""]
        for r in mine:
            lines.append(f"- Item {r['n']} was week {r['then']['week']} item {r['then']['n']}: then **{r['then']['verdict']}**"
                         + (f" (later corrected to {r['later']})" if r["later"] and r["later"] != r["then"]["verdict"] else "")
                         + f", now **{r['now']}**: {'the same' if r['same'] else 'different'}.")
        lines.append(f"- So far: {shown(sum(r['same'] for r in repeats), len(repeats))} of repeated items got the same "
                     "verdict again.")
    notes = [(n, v) for n, v in sorted(verdicts.items()) if v["note"] or v["verdict"] in ("correct", "disagree")]
    lines += ["", "## His notes", "", "| Item | Kind | Stratum | Verdict | Note |", "|---:|---|---|---|---|"]
    by_n = {i["n"]: i for i in key["items"]}
    for n, v in notes:
        lines.append(f"| {n} | {by_n[n]['kind']} | {by_n[n]['stratum'].replace('_', ' ')} | {_flat(v['said'])} | "
                     f"{_flat(v['note']).replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def record(db_path: Path, folder: Path, week: int, *, dry_run: bool, items: list[int] | None = None) -> int:
    key = json.loads((folder / "keys" / f"researcher-week-{week:02d}.json").read_text(encoding="utf-8"))
    sample = folder / "researcher" / f"week-{week:02d}-{key['date']}.md"
    fixes = folder / "researcher" / f"week-{week:02d}-corrections.json"
    verdicts = read_verdicts(sample.read_text(encoding="utf-8"))
    corrections = json.loads(fixes.read_text(encoding="utf-8")) if fixes.exists() else {}
    try:
        from archive.config import load_models_config
        primary = load_models_config().model_for("reading")
    except Exception:
        primary = None
    rulings, left = plan(key, verdicts, corrections, primary)
    if items:   # only these items, as a run of their own (a later word on an item already recorded)
        rulings = [r for r in rulings if r["n"] in items]
        left = [x for x in left if x["n"] in items]
    for r in rulings:
        print(f"item {r['n']:>2} {r['table']:10} {r['id']:28} {r['action']:8}"
              + (f" fields {r['fields']}" if r.get("fields") else "") + (" + note" if r.get("note") else ""))
    for x in left:
        print(f"item {x['n']:>2} not recorded: {x['why']}")
    run_id = None
    if not dry_run:
        conn = db.connect(db_path)
        conn.execute("PRAGMA busy_timeout = 30000")
        with conn:
            run_id = researcher.start_run(conn, "weekly sample", week=week, sample=sample.name, items=items or "all")
            for r in rulings:
                researcher.rule(conn, run_id, r["table"], r["id"], r["action"], reason=r["reason"],
                                fields=r.get("fields"), note=r.get("note"))
        conn.close()
    out = folder / "researcher" / f"week-{week:02d}-results.md"
    runs = [run_id] if run_id else []
    if items or dry_run:   # the results cover the whole week: name every run recorded for it
        try:
            conn = db.connect(db_path)
            runs = [r[0] for r in conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'weekly sample'"
                                               " AND json_extract(inputs, '$.week') = ? ORDER BY started_at", (week,))]
            conn.close()
        except sqlite3.Error:
            pass
    whole, still_left = plan(key, verdicts, corrections, primary)
    out.write_text(results(key, effective(verdicts, corrections), still_left, ", ".join(runs) or None,
                           consistency(folder, week)), encoding="utf-8")
    print(f"{len(rulings)} rulings{' (dry run)' if dry_run else ''}, run {run_id}; results: {out}")
    return 0


def results_from_interface(db_path: Path, folder: Path, week: int) -> int:
    """``week-NN-results.md`` for a week answered in the interface (his answers are already decisions)."""
    key = json.loads((folder / "keys" / f"researcher-week-{week:02d}.json").read_text(encoding="utf-8"))
    conn = open_read_only(db_path)
    verdicts = interface_verdicts(conn, week)
    left = [{"n": i["n"], "why": "not answered yet"} for i in key["items"]
            if i["n"] not in verdicts and i.get("part") != "repeat"]
    runs = [r[0] for r in conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'weekly sample'"
                                       " AND json_extract(inputs, '$.week') = ? AND json_extract(inputs, '$.via') = 'interface'",
                                       (week,))]
    out = folder / "researcher" / f"week-{week:02d}-results.md"
    out.write_text(results(key, verdicts, left, ", ".join(runs) or None, consistency(folder, week, conn)), encoding="utf-8")
    conn.close()
    print(f"{len(verdicts)} of {len(key['items'])} items answered in the interface; results: {out}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--week", type=int, required=True)
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--seed", type=int, help="default: 2026 * 100 + week")
    p.add_argument("--testset", type=Path, default=ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--folder", type=Path, default=paths.data_dir() / "review")
    p.add_argument("--record", action="store_true", help="record his filled-in verdicts as researcher rulings")
    p.add_argument("--dry-run", action="store_true", help="with --record: show the rulings, write nothing to the database")
    p.add_argument("--undo", metavar="RUN_ID", help="reverse the rulings of one recorded week")
    p.add_argument("--items", type=int, nargs="+", help="with --record: only these items, as a run of their own")
    p.add_argument("--results", action="store_true",
                   help="write the results of a week answered in the researcher interface (read-only)")
    args = p.parse_args(argv)
    if args.undo:
        conn = db.connect(args.db)
        n = researcher.undo_run(conn, args.undo, reason=f"weekly sample week {args.week} undone")
        conn.close()
        print(f"{n} rulings undone")
        return 0
    if args.record:
        return record(args.db, args.folder, args.week, dry_run=args.dry_run, items=args.items)
    if args.results:
        return results_from_interface(args.db, args.folder, args.week)
    seed = args.seed if args.seed is not None else 2026 * 100 + args.week
    date = time.strftime("%Y-%m-%d")
    out = args.folder / "researcher" / f"week-{args.week:02d}-{date}.md"
    key = args.folder / "keys" / f"researcher-week-{args.week:02d}.json"
    if key.exists():
        print(f"week {args.week} already drawn: {key}", file=sys.stderr)
        return 2
    conn = open_read_only(args.db)
    items = draw(conn, seed=seed, exclude_sources=excluded_sources(args.testset),
                 exclude_ids=drawn_before(args.folder / "keys"))
    rng = random.Random(seed + 1)
    earlier = repeat_candidates(args.folder, args.week, conn)
    for again in rng.sample(earlier, min(REPEATS, len(earlier))):
        items.insert(rng.randrange(len(items) + 1), again)
    out.parent.mkdir(parents=True, exist_ok=True)
    key.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(conn, items, args.week, date), encoding="utf-8")
    key.write_text(json.dumps(keys(items, args.week, date, seed), ensure_ascii=False, indent=1), encoding="utf-8")
    conn.close()
    short = [f"{k} {s}: {sum(1 for i in items if (i['kind'], i['stratum']) == (k, s))}/{c}" for k, s, c, _ in MIX]
    short.append(f"repeated: {sum(1 for i in items if i.get('part') == 'repeat')}")
    print(f"{out}\n{key}\n" + "\n".join(short))
    return 0


if __name__ == "__main__":
    sys.exit(main())
