"""Trace sources through the pipeline: what was done to each and what it found (no model, read-only).

    .venv/bin/python scripts/source_trace.py --db data/archive.db --source src_… [--source …] [--sources-file F]

Writes one page per source, ``data/reports/trace/<source_id>.md``, and an index of every page in that folder,
``data/reports/trace/index.md`` (docs/TRACE.md). A page has three parts:

1. **Steps**: a Mermaid flowchart of the steps the schema records for the source (preserved, text, language,
   passages, exact matching, the two readers, reconcile, the stance pass, tagging, review rulings), each done,
   to do, failed or not applicable, with counts and dates.
2. **What was found**: a Mermaid graph with the source in the middle: the speakers on one side; the concepts,
   entities, tags and excerpts on the other; the relations the readers proposed between them. Every node and
   edge carries its confidence tier. The largest ``--max-nodes`` are drawn; the rest are listed under it.
3. **The facts**: the same in tables, with quotes trimmed to 120 characters.

Tiers:

- **high**: an exact match of a lexicon wording that is not held, two readers agree, or a ruling confirmed it;
- **one reader**: one reader (or one tagger) only, or not compared yet;
- **disputed**: the readers disagree; it waits for review;
- **held**: wordings held for verification ('disputed' rows in ``concept_label``), which the matcher skips.
  None is shown as found; the page lists where they occur in the text.

The database is opened read-only (``?mode=ro``). Pages are written only inside the output folder, which must
be under ``data/`` when it lies inside the repository (the repository is public).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive import definitions, paths, reconcile, review, stance, tag  # noqa: E402
from archive.__main__ import SelectionError, sources_from_file  # noqa: E402
from archive.atomic_io import atomic_write_text  # noqa: E402
from archive.config import ConfigError, load_models_config  # noqa: E402
from archive.match import LabelSpec, eligible_labels, furniture_hashes, inside_url, label_pattern, load_rules  # noqa: E402
from archive.seeds import is_acronym, normalize_label  # noqa: E402

STEPS = (("preserved", "Fetched and preserved"), ("text", "Text extracted"), ("language", "Language"),
         ("passages", "Passages cut"), ("matching", "Exact matching"), ("reading_first", "First reader"),
         ("reading_second", "Second reader"), ("reconcile", "Reconcile"), ("stance", "Stance pass"),
         ("tagging", "Tagging"), ("definitions", "Definitions"), ("review", "Review rulings"))
STEP_EDGES = (("preserved", "text"), ("text", "language"), ("language", "passages"), ("passages", "matching"),
              ("passages", "reading_first"), ("passages", "reading_second"), ("reading_first", "reconcile"),
              ("reading_second", "reconcile"), ("reconcile", "stance"), ("stance", "tagging"), ("tagging", "review"),
              ("passages", "definitions"), ("definitions", "review"))
DONE, TODO, FAILED, NA = "done", "to do", "failed", "not applicable"
SYMBOL = {DONE: "✓", TODO: "·", FAILED: "✗", NA: "–"}
STATUS_CLASS = {DONE: "done", TODO: "todo", FAILED: "failed", NA: "na"}
HIGH, ONE, DISPUTED, HELD = "high", "one reader", "disputed", "held"
TIER_RANK = {HIGH: 0, ONE: 1, DISPUTED: 2}
TIER_CLASS = {HIGH: "high", ONE: "one", DISPUTED: "disputed", HELD: "held"}
TIER_COLOUR = {HIGH: "#2e7d32", ONE: "#b26a00", DISPUTED: "#c62828", HELD: "#9e9e9e"}
GONE = ("rejected", "superseded")
TEXT_FAILED_FLAGS = {"no_text", "challenge_page"}
RULERS = {"rules": "rule", "review": "reviewer", "publisher rulings": "reviewer"}   # run job -> who rules
QUOTE_CHARS = 120
LABEL_CHARS = 48
DEFAULT_MAX_NODES = 30
KIND_ORDER = ("concept", "tag", "excerpt", "speaker", "entity", "name")   # the found graph takes them in turn
MARKER = "<!-- source-trace "
SOURCE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_MERMAID_SAFE = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,:/'?!+=_-")
_MD_SPECIAL = re.compile(r"([\\`*_\[\]|<>#~])")
CLASS_DEFS = (
    "classDef done fill:#e3f4e1,stroke:#2e7d32,color:#1b3d1b",
    "classDef todo fill:#ffffff,stroke:#757575,stroke-dasharray:4 3,color:#424242",
    "classDef failed fill:#fde0dc,stroke:#c62828,stroke-width:2px,color:#5d1a14",
    "classDef na fill:#eeeeee,stroke:#bdbdbd,color:#757575",
    "classDef source fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#0d2c54",
    "classDef high fill:#e3f4e1,stroke:#2e7d32,color:#1b3d1b",
    "classDef one fill:#fff4d6,stroke:#b26a00,stroke-dasharray:5 3,color:#4a2c00",
    "classDef disputed fill:#fde0dc,stroke:#c62828,stroke-dasharray:2 2,color:#5d1a14",
    "classDef held fill:#f5f5f5,stroke:#9e9e9e,stroke-dasharray:1 3,color:#616161",
)


# --------------------------------------------------------------------------- escaping

def mermaid_text(value, limit: int = LABEL_CHARS) -> str:
    """Text safe inside a quoted Mermaid label: one line, at most ``limit`` characters, and every character
    other than ASCII letters, digits and plain punctuation written as a Mermaid entity code (``#34;``), so
    quotes, brackets, '#', '<', backticks and any script (Cyrillic, Greek, Arabic, CJK…) cannot break the
    diagram. Control and format characters (line breaks, bidi marks, zero-width joiners) are dropped."""
    text = unicodedata.normalize("NFC", "" if value is None else str(value))
    text = "".join(" " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch for ch in text
                   if unicodedata.category(ch) not in ("Cf", "Cs", "Co", "Cn"))
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + "…"
    return "".join(ch if ch in _MERMAID_SAFE else f"#{ord(ch)};" for ch in text)


def mermaid_label(*lines, limit: int = LABEL_CHARS) -> str:
    return "<br/>".join(mermaid_text(line, limit) for line in lines if line not in (None, ""))


def one_line(value) -> str:
    return " ".join(str("" if value is None else value).split())


def trim(value, limit: int = QUOTE_CHARS) -> str:
    text = one_line(value)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def md(value, limit: int | None = None) -> str:
    """Text safe in a Markdown table cell or heading: one line, Markdown and HTML characters escaped."""
    text = trim(value, limit) if limit else one_line(value)
    return _MD_SPECIAL.sub(r"\\\1", text).replace("&", "&amp;")


def context(text: str, start: int, end: int, limit: int = QUOTE_CHARS) -> str:
    """The words at [start, end) in bold, with as much of their surroundings as fits in ``limit``."""
    word = one_line(text[start:end])
    room = max(0, limit - len(word) - 2)
    before, after = one_line(text[max(0, start - room):start]), one_line(text[end:end + room])
    before = before[-(room // 2):] if room // 2 else ""
    after = after[:room - len(before)]
    lead = "…" if start - len(before) > 0 and before else ""
    tail = "…" if end + len(after) < len(text) and after else ""
    left = " " if before and text[start - 1:start].isspace() else ""
    right = " " if after and text[end:end + 1].isspace() else ""
    return f"{lead}{md(before)}{left}**{md(trim(word, limit))}**{right}{md(after)}{tail}"


def day(timestamp) -> str:
    return str(timestamp)[:10] if timestamp else ""


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


def counts_text(counter: Counter, order=None) -> str:
    keys = order or sorted(counter, key=lambda k: (-counter[k], str(k)))
    return ", ".join(f"{k} {counter[k]:,}" for k in keys if counter.get(k))


# --------------------------------------------------------------------------- records

@dataclass
class Step:
    key: str
    title: str
    status: str = TODO
    facts: list = field(default_factory=list)
    date: str = ""


@dataclass
class Item:
    """A node of the found graph: a concept, entity, speaker, tag, excerpt kind or a relation's named end."""
    key: str
    kind: str
    label: str
    detail: str = ""
    tiers: Counter = field(default_factory=Counter)
    exact: int = 0
    mentions: int = 0
    readers: set = field(default_factory=set)
    furniture: int = 0
    example: str = ""
    example_rank: tuple = ()
    links: int = 0
    link_tier: str | None = None

    @property
    def count(self) -> int:
        return sum(self.tiers.values())

    @property
    def tier(self) -> str:
        found = [t for t in self.tiers if self.tiers[t]]
        if found:
            return min(found, key=TIER_RANK.get)
        return self.link_tier or ONE

    def offer(self, rank: tuple, example: str) -> None:
        if example and (not self.example_rank or rank < self.example_rank):
            self.example, self.example_rank = example, rank


@dataclass
class Link:
    """A relation the readers proposed, between two items."""
    id: str
    subject: str
    object: str
    type: str
    tier: str | None
    state: str
    confidence: str
    quote: str
    ruled: str


@dataclass
class Trace:
    source: dict
    steps: list
    items: dict
    links: list
    held: list
    held_total: int
    notes: list
    other: Counter

    @property
    def statuses(self) -> str:
        return "".join(SYMBOL[s.status] for s in self.steps)

    @property
    def next_step(self) -> str:
        """The first failed step (to look at first), else the first step to do."""
        failed = [s for s in self.steps if s.status == FAILED]
        if failed:
            return f"{failed[0].title} (failed)"
        return next((s.title for s in self.steps if s.status == TODO), "")


def rows(conn: sqlite3.Connection, sql: str, args=()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, args)]


def json_ids(values) -> str:
    return json.dumps(sorted(set(values)))


def loads(text, default):
    try:
        return json.loads(text) if text else default
    except (TypeError, ValueError):
        return default


CONFIDENCE_WORDS = (("two_readers_agree", "agree"), ("one_reader", "one reader"), ("readers_disagree", "disagree"),
                    ("single_reading", "single reading"))


def pair_counts(assessments: list, tables: tuple, words=CONFIDENCE_WORDS) -> str:
    """'agree 21, one reader 42, disagree 43': each compared pair counted once (both copies are assessed)."""
    pairs: dict = defaultdict(set)
    for a in assessments:
        if a["target_table"] in tables:
            pairs[a["confidence"]].add(frozenset((a["target_id"], a["counterpart_id"] or a["target_id"])))
    return ", ".join(f"{word} {len(pairs[key]):,}" for key, word in words if pairs.get(key))


def configured_models(cfg) -> dict:
    out = {}
    for role in ("reading", "reading_second", "stance", "stance_second", "tagging", "tagging_second",
                 "definitions", "definitions_second"):
        try:
            out[role] = cfg.model_for(role)
        except ConfigError:
            out[role] = None
    return out


def record_tier(review_state: str | None, confidence: str | None = None, *, exact: bool = False) -> str | None:
    """The tier of one record; None when it no longer stands (rejected or superseded)."""
    if review_state in GONE:
        return None
    if review_state == "confirmed":
        return HIGH
    if review_state == "disputed":
        return DISPUTED
    if exact or confidence == "two_readers_agree":
        return HIGH
    return ONE


# --------------------------------------------------------------------------- the tracer

class Tracer:
    def __init__(self, conn: sqlite3.Connection, models: dict):
        self.conn = conn
        self.models = models
        self._furniture: set | None = None
        self._held: list | None = None
        self.last_match = conn.execute("""SELECT id, started_at FROM run WHERE role = 'matching'
                                          AND outcome = 'succeeded' ORDER BY started_at DESC LIMIT 1""").fetchone()

    # ---- shared, computed once
    def furniture(self) -> set:
        if self._furniture is None:
            self._furniture = furniture_hashes(self.conn)
        return self._furniture

    def held_specs(self) -> list[dict]:
        """Wordings held for verification, as the matcher lists them (reason 'held'), with its pattern."""
        if self._held is None:
            try:
                _, excluded = eligible_labels(self.conn, load_rules())
            except (OSError, ValueError):
                excluded = []
            self._held = []
            for e in excluded:
                if e["reason"] != "held":
                    continue
                target = e["target"]
                row = self.conn.execute("SELECT pref_label FROM concept WHERE id = ?", (target,)).fetchone() \
                    or self.conn.execute("SELECT label FROM entity WHERE id = ?", (target,)).fetchone()
                spec = LabelSpec(e["label"].strip(), target, None, is_acronym(e["label"]))
                self._held.append({"label": spec.label, "target": target, "name": row[0] if row else target,
                                   "pattern": label_pattern(spec)})
        return self._held

    # ---- one source
    def trace(self, source_id: str) -> Trace:
        c = self.conn
        src = dict(c.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone())
        versions = rows(c, "SELECT * FROM source_version WHERE source_id = ? ORDER BY created_at, id", (source_id,))
        vids = json_ids(v["id"] for v in versions)
        passages = rows(c, """SELECT id, version_id, sequence, char_start, char_end, language, text_sha256, created_at
                              FROM passage WHERE version_id IN (SELECT value FROM json_each(?))
                              ORDER BY version_id, sequence""", (vids,))
        usages = rows(c, """SELECT u.*, p.sequence AS passage_sequence, p.text_sha256 AS passage_sha
                            FROM usage u JOIN passage p ON p.id = u.passage_id
                            WHERE p.version_id IN (SELECT value FROM json_each(?))
                            ORDER BY p.version_id, p.sequence, u.char_start, u.id""", (vids,))
        reading_runs = rows(c, """SELECT * FROM run WHERE role = 'reading' AND json_extract(inputs, '$.source_id') = ?
                                  ORDER BY started_at""", (source_id,))
        readers = [m for m in (self.models.get("reading"), self.models.get("reading_second")) if m]
        current = {r["model"]: dict(r) for r in reconcile.current_readings(c, source_id, readers)} if readers else {}
        current_ids = {r["id"]: r["model"] for r in current.values()}
        assessments = rows(c, """SELECT a.*, json_extract(r.inputs, '$.rule') AS rule FROM assessment a
                                 LEFT JOIN run r ON r.id = a.run_id WHERE a.source_id = ? AND a.current = 1""",
                           (source_id,))
        assessed = {(a["target_table"], a["target_id"]): a for a in assessments}
        relation_ids = {r["relation_id"]: r["usage_id"] for r in c.execute(
            """SELECT ru.relation_id, ru.usage_id FROM relation_usage ru JOIN usage u ON u.id = ru.usage_id
               JOIN passage p ON p.id = u.passage_id WHERE p.version_id IN (SELECT value FROM json_each(?))
               ORDER BY ru.role = 'evidence'""", (vids,))}   # the evidence usage, where there is one
        usage_ids = [u["id"] for u in usages]
        tags = rows(c, """SELECT g.*, c.pref_label, c.scheme, r.model AS run_model FROM tag g
                          JOIN concept c ON c.id = g.concept_id JOIN run r ON r.id = g.run_id
                          WHERE g.usage_id IN (SELECT value FROM json_each(?))""", (json_ids(usage_ids),))
        assets = rows(c, "SELECT a.*, r.model AS run_model FROM asset a JOIN run r ON r.id = a.run_id"
                         " WHERE a.source_id = ?", (source_id,))
        tag_runs = rows(c, """SELECT * FROM run WHERE json_extract(inputs, '$.job') = ?
                              AND json_extract(inputs, '$.source_id') = ? ORDER BY started_at""", (tag.JOB, source_id))
        claims = [r[0] for r in c.execute("SELECT DISTINCT claim_id FROM claim_usage WHERE usage_id IN "
                                          "(SELECT value FROM json_each(?))", (json_ids(usage_ids),))]
        decisions = self.decisions({
            "source": [source_id], "usage": usage_ids, "relation": list(relation_ids), "claim": claims,
            "tag": [g["id"] for g in tags], "asset": [a["id"] for a in assets],
            "run": [r["id"] for r in reading_runs + tag_runs]})
        reverted = {d["reverts_decision_id"] for d in decisions if d["action"] == "undo"}
        standing = [d for d in decisions if d["action"] != "undo" and d["id"] not in reverted]

        steps = [Step(key, title) for key, title in STEPS]
        by_key = {s.key: s for s in steps}
        self.step_preserved(by_key["preserved"], src, versions)
        self.step_text(by_key["text"], versions)
        self.step_language(by_key["language"], src, passages)
        self.step_passages(by_key["passages"], versions, passages)
        self.step_matching(by_key["matching"], passages, usages)
        relations = rows(c, "SELECT * FROM relation WHERE id IN (SELECT value FROM json_each(?))",
                         (json_ids(relation_ids),))
        for key, role in (("reading_first", "reading"), ("reading_second", "reading_second")):
            self.step_reading(by_key[key], self.models.get(role), role, reading_runs, current, usages, relations,
                              relation_ids, passages)
        other_runs = [r for r in reading_runs if r["model"] not in readers]
        if other_runs:
            note = Counter(f"{r['model']} {r['prompt_version'] or ''} {r['outcome']}".strip() for r in other_runs)
            by_key["reading_first"].facts.append("other readings, not compared: " + counts_text(note))
        self.step_reconcile(by_key["reconcile"], current, assessments, usages, relation_ids)
        statements = tag.statements_for(c, source_id, primary_model=self.models.get("reading"))[0] if current else []
        self.step_stance(by_key["stance"], source_id, current, statements, standing)
        self.step_tagging(by_key["tagging"], source_id, current, statements, tag_runs, tags, assets, assessments)
        self.step_definitions(by_key["definitions"], source_id, assessments)
        self.step_review(by_key["review"], source_id, current, standing)

        notes = []
        if src.get("merged_into"):
            notes.append(f"Merged into `{src['merged_into']}`: trace that source for its pipeline.")
        last_on_source = [d for d in standing if d["target_table"] == "source" and d["action"] in ("reject", "confirm")]
        if last_on_source and last_on_source[-1]["action"] == "reject":
            d = last_on_source[-1]
            notes.append(f"Rejected by the {d['actor_kind']} on {day(d['created_at'])}: {trim(d['reason'], 200)}")
        if notes:   # nothing more will be done to it
            for s in steps:
                if s.status == TODO:
                    s.status = NA
                    s.facts.insert(0, "source merged or rejected")
        step_jobs = {None, "reconcile", "rules", "review", "publisher rulings", stance.JOB, "stance rule", tag.JOB,
                     "compare tags", "actor rules", "check", definitions.JOB, "compare definitions"}
        other = Counter(d["job"] or d["actor_kind"] for d in standing
                        if d["job"] not in step_jobs and d["actor_kind"] != "researcher")

        items, links = self.found(source_id, usages, current_ids, assessed, relations, relation_ids, tags, assets,
                                  passages)
        held, total = self.held_in_text(versions)
        return Trace(src, steps, items, links, held, total, notes, other)

    def decisions(self, targets: dict) -> list[dict]:
        out = []
        for table, ids in targets.items():
            if not ids:
                continue
            out += rows(self.conn, """
                SELECT d.seq, d.id, d.created_at, d.actor_kind, d.actor_id, d.action, d.target_table, d.target_id,
                       d.reason, d.audit_verdict, d.reverts_decision_id, d.new_state,
                       json_extract(r.inputs, '$.job') AS job, r.model AS run_model, r.prompt_version
                FROM decision d LEFT JOIN run r ON r.id = d.run_id
                WHERE d.target_table = ? AND d.target_id IN (SELECT value FROM json_each(?))""",
                        (table, json_ids(ids)))
        return sorted(out, key=lambda d: d["seq"])

    # ---- steps
    def step_preserved(self, step: Step, src: dict, versions: list) -> None:
        targets = rows(self.conn, "SELECT route, kind_hint, hold FROM source_target WHERE source_id = ?", (src["id"],))
        attempts = rows(self.conn, """SELECT f.outcome, f.created_at FROM fetch_attempt f
                                      JOIN source_target t ON t.id = f.target_id WHERE t.source_id = ?
                                      ORDER BY f.created_at""", (src["id"],))
        if versions:
            step.status = DONE
            routes = Counter(v["acquisition_route"] for v in versions)
            step.facts.append(f"{plural(len(versions), 'copy', 'copies')}: {counts_text(routes)}")
            mimes = sorted({v["mime_type"] for v in versions if v["mime_type"]})
            if mimes:
                step.facts.append(", ".join(mimes))
            step.date = day(min(v["created_at"] for v in versions))
        elif attempts:
            step.status = FAILED
            step.date = day(attempts[-1]["created_at"])
        else:
            held = sorted({t["hold"] for t in targets if t["hold"]})
            step.facts.append(f"held: {', '.join(held)}" if held else "not fetched yet" if targets else "no target to fetch")
        if attempts:
            step.facts.append("attempts: " + counts_text(Counter(a["outcome"] for a in attempts)))
        step.facts.append("Wayback link: " + ("yes" if src.get("archive_url") else "none"))

    def step_text(self, step: Step, versions: list) -> None:
        if not versions:
            step.facts.append("waits for a preserved copy")
            return
        flags = Counter(f for v in versions for f in loads(v["quality_flags"], []))
        with_text = [v for v in versions if v["text_sha256"] or v["text_path"]]
        usable = [v for v in with_text if not set(loads(v["quality_flags"], [])) & TEXT_FAILED_FLAGS]
        tools = sorted({v["extraction_tool"] for v in with_text if v["extraction_tool"]})
        if usable:
            step.status = DONE
            step.date = day(max(v["created_at"] for v in usable))
        elif with_text:
            step.status = FAILED
            step.facts.append("no usable text")
            step.date = day(max(v["created_at"] for v in with_text))
        else:
            step.facts.append("text not extracted yet")
        if tools:
            step.facts.append(", ".join(tools))
        if flags:
            step.facts.append("flags: " + ", ".join(sorted(flags)))

    def step_language(self, step: Step, src: dict, passages: list) -> None:
        if not passages:
            step.facts.append("waits for passages" + (f" (recorded: {src['language']})" if src.get("language") else ""))
            return
        chars = Counter()
        for p in passages:
            chars[p["language"] or "none"] += p["char_end"] - p["char_start"]
        total = sum(chars.values()) or 1
        shares = ", ".join(f"{lang} {100 * n / total:.0f}%" for lang, n in chars.most_common(3))
        if src.get("language") or any(p["language"] for p in passages):
            step.status = DONE
            step.facts.append(f"source: {src.get('language') or 'not set'}")
        else:
            step.facts.append("not detected yet")
        step.facts.append(f"passages: {shares}")

    def step_passages(self, step: Step, versions: list, passages: list) -> None:
        if passages:
            step.status = DONE
            chars = sum(p["char_end"] - p["char_start"] for p in passages)
            step.facts.append(f"{plural(len(passages), 'passage')}, {plural(chars, 'character')}")
            if len({p['version_id'] for p in passages}) > 1:
                step.facts.append(f"over {len({p['version_id'] for p in passages})} copies")
            step.date = day(max(p["created_at"] for p in passages))
        else:
            step.facts.append("waits for text" if versions else "waits for a preserved copy")

    def step_matching(self, step: Step, passages: list, usages: list) -> None:
        exact = [u for u in usages if u["found_by"] == "exact_match" and u["review_state"] not in GONE]
        if exact:
            step.status = DONE
            terms = [u for u in exact if u["concept_id"]]
            names = [u for u in exact if u["entity_id"]]
            step.facts.append(f"{plural(len(terms), 'term usage')}, {plural(len({u['concept_id'] for u in terms}), 'concept')}")
            step.facts.append(f"{plural(len(names), 'name usage')}, "
                              f"{plural(len({u['entity_id'] for u in names}), 'entity', 'entities')}")
            furniture = sum(u["passage_sha"] in self.furniture() for u in exact)
            if furniture:
                step.facts.append(f"{furniture:,} in repeated page blocks")
            step.date = day(max(u["created_at"] for u in exact))
        elif not passages:
            step.facts.append("waits for passages")
        elif self.last_match and self.last_match["started_at"] >= max(p["created_at"] for p in passages):
            step.status = DONE
            step.facts.append("nothing found")
            step.date = day(self.last_match["started_at"])
        else:
            step.facts.append("not matched since the passages were cut")

    def step_reading(self, step: Step, model: str | None, role: str, runs: list, current: dict, usages: list,
                     relations: list, relation_ids: dict, passages: list) -> None:
        if not model:
            step.status = NA
            step.facts.append(f"no model for role {role}")
            return
        mine = [r for r in runs if r["model"] == model]
        cur = current.get(model)
        step.facts.append(model)
        if cur:
            step.status = DONE
            statements = sum(1 for u in usages if u["run_id"] == cur["id"] and u["found_by"] == "model"
                             and not u["entity_id"])
            run_usages = {u["id"] for u in usages if u["run_id"] == cur["id"]}
            rels = sum(1 for rid, uid in relation_ids.items() if uid in run_usages)
            step.facts.append(f"{cur['prompt_version']}: {plural(statements, 'statement')}, {plural(rels, 'relation')}")
            uncovered = loads(cur["inputs"], {}).get("uncovered_passages") or []
            if uncovered:
                step.facts.append(f"{plural(len(uncovered), 'passage')} not covered")
            step.date = day(cur["finished_at"] or cur["started_at"])
            later = [r for r in mine if r["started_at"] > cur["started_at"] and r["outcome"] != "succeeded"]
            if later:
                step.facts.append(f"later run {later[-1]['outcome']} {day(later[-1]['started_at'])}")
            earlier = Counter(f"{r['prompt_version']} {r['outcome']}" for r in mine
                              if r["id"] != cur["id"] and r["started_at"] < cur["started_at"])
            if earlier:
                step.facts.append("earlier runs: " + counts_text(earlier))
        elif mine and mine[-1]["outcome"] == "running":
            step.facts.append(f"running since {day(mine[-1]['started_at'])}")
            step.date = day(mine[-1]["started_at"])
        elif mine and mine[-1]["outcome"] == "failed":
            step.status = FAILED
            step.facts.append(f"{mine[-1]['prompt_version']}: {trim(mine[-1]['error'] or 'failed', 60)}")
            step.date = day(mine[-1]["finished_at"] or mine[-1]["started_at"])
        elif not passages:
            step.facts.append("waits for passages")
        else:
            step.facts.append("not read yet")

    def step_reconcile(self, step: Step, current: dict, assessments: list, usages: list, relation_ids: dict) -> None:
        if not current:
            step.facts.append("waits for readings")
            return
        mine = [a for a in assessments if a["target_table"] in ("usage", "relation")]
        run_ids = {r["id"] for r in current.values()}
        found_any = any(u["run_id"] in run_ids for u in usages)
        if not mine:
            if found_any:
                step.facts.append("not compared yet")
            else:
                step.status = NA
                step.facts.append("the readings found nothing to compare")
            return
        newest = max(r["started_at"] for r in current.values())
        compared = max(a["created_at"] for a in mine)
        step.status = DONE if compared >= newest else TODO
        if step.status == TODO:
            step.facts.append("a reading is newer than the last comparison")
        for table, word in (("usage", "statements"), ("relation", "relations")):
            text = pair_counts(mine, (table,))
            if text:
                step.facts.append(f"{word}: {text}")
        rules = sorted({a["rule"] for a in mine if a["rule"]})
        if rules:
            step.facts.append(", ".join(rules))
        step.date = day(compared)

    def step_stance(self, step: Step, source_id: str, current: dict, statements: list, standing: list) -> None:
        if not current:
            step.facts.append("waits for reading")
            return
        if not statements:
            step.status = NA
            step.facts.append("no statements to ask about")
            return
        models = [m for m in (self.models.get("stance"), self.models.get("stance_second")) if m]
        ids = {s["id"] for s in statements}
        answers = [d for d in standing if d["job"] == stance.JOB and d["action"] == "audit"
                   and d["target_table"] == "usage" and d["target_id"] in ids]
        answered = {m: {d["target_id"] for d in answers if d["run_model"] == m} for m in models}
        set_by_rule = [d for d in standing if d["actor_id"] == stance.RULE_ID and d["target_id"] in ids]
        failed = False
        for run in self.conn.execute("SELECT inputs FROM run WHERE role = 'audit' AND json_extract(inputs, '$.job') = ?",
                                     (stance.JOB,)):
            if any(f.get("source_id") == source_id for f in loads(run[0], {}).get("failed") or []):
                failed = True
        for m in models:
            step.facts.append(f"{m}: {len(answered[m]):,}/{len(ids):,} answered")
        if set_by_rule:
            step.facts.append(f"{stance.RULE} set {plural(len(set_by_rule), 'stance')}")
        if models and all(len(answered[m]) == len(ids) for m in models):
            step.status = DONE
        elif failed:
            step.status = FAILED
        if answers:
            step.date = day(max(d["created_at"] for d in answers))

    def step_tagging(self, step: Step, source_id: str, current: dict, statements: list, runs: list, tags: list,
                     assets: list, assessments: list) -> None:
        if not current:
            step.facts.append("waits for reading")
            return
        if not statements:
            step.status = NA
            step.facts.append("no statements to tag")
            return
        models = [m for m in (self.models.get("tagging"), self.models.get("tagging_second")) if m]
        cur = {r["model"]: dict(r) for r in tag.current_taggings(self.conn, source_id, models)}
        failed = False
        for m in models:
            mine = [r for r in runs if r["model"] == m]
            if m in cur:
                n = sum(1 for g in tags if g["run_id"] == cur[m]["id"])
                x = sum(1 for a in assets if a["run_id"] == cur[m]["id"])
                step.facts.append(f"{m}: {cur[m]['prompt_version']}, {plural(n, 'tag')}, {plural(x, 'excerpt')}")
            elif mine and mine[-1]["outcome"] == "failed":
                failed = True
                step.facts.append(f"{m}: failed {day(mine[-1]['started_at'])}")
            else:
                step.facts.append(f"{m}: not tagged yet")
        compared = pair_counts(assessments, ("tag", "asset"),
                               (("two_readers_agree", "agree"), ("one_reader", "one tagger"), ("readers_disagree", "disagree")))
        if compared:
            step.facts.append("compared: " + compared)
        ran = all(m in cur for m in models) and models
        if ran and (compared or not any(g["run_id"] in {r["id"] for r in cur.values()} for g in tags)):
            step.status = DONE
        elif ran:
            step.facts.append("not compared yet")
        elif failed:
            step.status = FAILED
        if cur:
            step.date = day(max(r["finished_at"] or r["started_at"] for r in cur.values()))

    def step_definitions(self, step: Step, source_id: str, assessments: list) -> None:
        """The definitions pass (docs/DEFINITIONS.md): glossaries and terminology texts only."""
        models = [m for m in (self.models.get("definitions"), self.models.get("definitions_second")) if m]
        runs = rows(self.conn, """SELECT * FROM run WHERE role = 'extraction' AND json_extract(inputs, '$.job') = ?
                                  AND json_extract(inputs, '$.source_id') = ? ORDER BY started_at""",
                    (definitions.JOB, source_id))
        if not runs:
            step.status = NA
            step.facts.append("not read for definitions (glossaries and terminology texts)")
            return
        cur = {r["model"]: dict(r) for r in definitions.current_runs(self.conn, source_id, models)}
        failed = False
        for m in models:
            mine = [r for r in runs if r["model"] == m]
            if m in cur:
                n, terms = self.conn.execute("SELECT COUNT(*), COUNT(concept_id) FROM definition WHERE run_id = ?",
                                             (cur[m]["id"],)).fetchone()
                step.facts.append(f"{m}: {plural(n, 'definition')}, {terms:,} of lexicon terms")
            elif mine and mine[-1]["outcome"] == "failed":
                failed = True
                step.facts.append(f"{m}: failed {day(mine[-1]['started_at'])}")
            else:
                step.facts.append(f"{m}: not read yet")
        compared = pair_counts(assessments, ("definition",),
                               (("two_readers_agree", "agree"), ("one_reader", "one reader"), ("readers_disagree", "disagree")))
        if compared:
            step.facts.append("compared: " + compared)
        if models and all(m in cur for m in models):
            step.status = DONE if compared or not any(
                self.conn.execute("SELECT 1 FROM definition WHERE run_id = ? LIMIT 1", (r["id"],)).fetchone()
                for r in cur.values()) else TODO
            if step.status == TODO:
                step.facts.append("not compared yet")
        elif failed:
            step.status = FAILED
        if cur:
            step.date = day(max(r["finished_at"] or r["started_at"] for r in cur.values()))

    def step_review(self, step: Step, source_id: str, current: dict, standing: list) -> None:
        rulings = Counter()
        dates = []
        for d in standing:
            who = "researcher" if d["actor_kind"] == "researcher" else RULERS.get(d["job"])
            if who and d["action"] not in ("propose", "audit"):
                rulings[who] += 1
                dates.append(d["created_at"])
        try:
            waiting = Counter(i.kind.replace("_", " ") for i in review.find_issues(self.conn, [source_id]))
        except Exception as exc:   # the page is still written; the node says why the queue is missing
            waiting = Counter()
            step.facts.append(f"queue not computed: {trim(exc, 50)}")
        if waiting:
            step.facts.append("waiting: " + counts_text(waiting))
        if rulings:
            step.facts.append("rulings: " + counts_text(rulings, ["rule", "reviewer", "researcher"]))
            step.date = day(max(dates))
        if waiting:
            step.status = TODO
        elif rulings:
            step.status = DONE
        elif not current:
            step.facts.append("waits for reading")
        else:
            step.status = NA
            step.facts.append("nothing to review")

    # ---- what was found
    def found(self, source_id, usages, current_ids, assessed, relations, relation_ids, tags, assets,
              passages) -> tuple[dict, list]:
        c = self.conn
        items: dict = {}
        concept_names = {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT id, pref_label, scheme FROM concept WHERE id IN (SELECT value FROM json_each(?))",
            (json_ids(u["concept_id"] for u in usages if u["concept_id"]),))}
        entity_ids = {u["entity_id"] for u in usages if u["entity_id"]}
        entity_ids |= {r[k] for r in relations for k in ("subject_entity_id", "object_entity_id") if r[k]}
        entity_names = {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT id, label, kind FROM entity WHERE id IN (SELECT value FROM json_each(?))", (json_ids(entity_ids),))}
        primary = self.models.get("reading")
        both = {m for m in current_ids.values()}
        texts: dict = {}

        def passage_text(pid):
            if pid not in texts:
                row = c.execute("SELECT text FROM passage WHERE id = ?", (pid,)).fetchone()
                texts[pid] = row[0] if row else ""
            return texts[pid]

        def concept_item(cid):
            label, scheme = concept_names.get(cid, (cid, "concept"))
            return items.setdefault(cid, Item(cid, "concept", label, scheme))

        def entity_item(eid):
            label, kind = entity_names.get(eid, (eid, "entity"))
            return items.setdefault(eid, Item(eid, "entity", label, kind))

        mention_readers: dict = defaultdict(set)
        mention_counts: Counter = Counter()
        for u in usages:
            rank = (u["passage_sequence"], u["char_start"] or 0)
            if u["found_by"] == "exact_match":
                tier = record_tier(u["review_state"], exact=True)
                if tier is None:
                    continue
                it = concept_item(u["concept_id"]) if u["concept_id"] else entity_item(u["entity_id"]) \
                    if u["entity_id"] else None
                if it is None:
                    continue
                it.tiers[tier] += 1
                it.exact += 1
                it.furniture += u["passage_sha"] in self.furniture()
                if (not it.example_rank or it.example_rank[0] > 0) and u["char_start"] is not None:
                    it.offer((0,) + rank, context(passage_text(u["passage_id"]), u["char_start"], u["char_end"]))
                continue
            if u["run_id"] not in current_ids or u["review_state"] in GONE:
                continue
            model = current_ids[u["run_id"]]
            if u["entity_id"]:   # a name a reader recorded (relation ends, speakers)
                mention_readers[u["entity_id"]].add(model)
                mention_counts[u["entity_id"]] += 1
                it = entity_item(u["entity_id"])
                if not it.example_rank and u["char_start"] is not None:
                    it.offer((1,) + rank, context(passage_text(u["passage_id"]), u["char_start"], u["char_end"]))
                continue
            if model != primary and u["review_state"] == "disputed":
                continue   # a disputed pair is counted once, on the first reader's copy
            a = assessed.get(("usage", u["id"]))
            tier = record_tier(u["review_state"], a["confidence"] if a else None)
            speaker = one_line(u["speaker"]) or "unknown"
            key = "speaker:" + normalize_label(speaker)
            it = items.setdefault(key, Item(key, "speaker", speaker, "speaker"))
            it.tiers[tier] += 1
            it.readers.add(model)
            it.offer((TIER_RANK[tier],) + rank, md(trim(u["quote"])))
            if u["concept_id"]:
                ci = concept_item(u["concept_id"])
                ci.tiers[tier] += 1
                ci.mentions += 1
        for eid, n in mention_counts.items():
            it = entity_item(eid)
            tier = HIGH if len(mention_readers[eid]) >= 2 and mention_readers[eid] >= both else ONE
            it.tiers[tier] += n
            it.mentions += n
            it.readers |= mention_readers[eid]

        links = []
        usage_by_id = {u["id"]: u for u in usages}
        for r in sorted(relations, key=lambda r: r["id"]):
            u = usage_by_id.get(relation_ids.get(r["id"]))
            if u is None or u["run_id"] not in current_ids:
                continue
            a = assessed.get(("relation", r["id"]))
            tier = record_tier(r["review_state"], a["confidence"] if a else None)
            ends = []
            for side in ("subject", "object"):
                eid, cid, label = r[f"{side}_entity_id"], r[f"{side}_concept_id"], r[f"{side}_label"]
                if eid:
                    ends.append(entity_item(eid).key)
                elif cid:
                    ends.append(concept_item(cid).key)
                else:
                    key = "name:" + normalize_label(label or "?")
                    items.setdefault(key, Item(key, "name", one_line(label) or "?", "name, not in the registry"))
                    ends.append(key)
            for key in ends:
                if tier:
                    it = items[key]
                    it.links += 1
                    if it.link_tier is None or TIER_RANK[tier] < TIER_RANK[it.link_tier]:
                        it.link_tier = tier
            links.append(Link(r["id"], ends[0], ends[1], r["type"], tier, r["review_state"],
                              a["confidence"] if a else "", trim(u["quote"]), self.ruled_by(r["id"])))

        for g in tags:
            if g["review_state"] in GONE:
                continue
            a = assessed.get(("tag", g["id"]))
            tier = record_tier(g["review_state"], a["confidence"] if a else None)
            key = f"tag:{g['concept_id']}:{g['mode']}"
            it = items.setdefault(key, Item(key, "tag", g["pref_label"], f"{g['scheme']}, {g['mode']}"))
            it.tiers[tier] += 1
            it.readers.add(g["run_model"])
            it.offer((TIER_RANK[tier], g["cue_start"] or 0), md(trim(g["cue"])) if g["cue"] else "")
        for x in assets:
            if x["review_state"] in GONE:
                continue
            a = assessed.get(("asset", x["id"]))
            tier = record_tier(x["review_state"], a["confidence"] if a else None)
            key = f"excerpt:{x['kind']}"
            it = items.setdefault(key, Item(key, "excerpt", x["kind"].replace("_", " "), "excerpt"))
            it.tiers[tier] += 1
            it.offer((TIER_RANK[tier], x["char_start"]), md(trim(x["label"] or x["text"])))
        return items, links

    def ruled_by(self, relation_id: str) -> str:
        """Who last ruled on a relation (a rule, a reviewer or the researcher), from the decisions still standing."""
        decisions = rows(self.conn, """SELECT d.id, d.action, d.actor_kind, d.actor_id, d.reverts_decision_id,
                                              json_extract(r.inputs, '$.job') AS job
                                       FROM decision d LEFT JOIN run r ON r.id = d.run_id
                                       WHERE d.target_table = 'relation' AND d.target_id = ? ORDER BY d.seq""",
                         (relation_id,))
        reverted = {d["reverts_decision_id"] for d in decisions if d["action"] == "undo"}
        last = ""
        for d in decisions:
            if d["action"] in ("undo", "propose", "audit") or d["id"] in reverted:
                continue
            who = "researcher" if d["actor_kind"] == "researcher" else RULERS.get(d["job"])
            if who:
                last = f"{who} ({d['actor_id']}): {d['action']}"
        return last

    def held_in_text(self, versions: list) -> tuple[list, int]:
        specs = self.held_specs()
        if not specs or not versions:
            return [], len(specs)
        found = []
        texts = [r[0] for r in self.conn.execute(
            "SELECT text FROM passage WHERE version_id IN (SELECT value FROM json_each(?)) ORDER BY version_id, sequence",
            (json_ids(v["id"] for v in versions),))]
        for spec in specs:
            n, example = 0, ""
            for text in texts:
                for m in spec["pattern"].finditer(text):
                    if inside_url(text, m.start(), m.end()):
                        continue
                    n += 1
                    example = example or context(text, m.start(), m.end())
            if n:
                found.append({"label": spec["label"], "name": spec["name"], "count": n, "example": example})
        return sorted(found, key=lambda h: (-h["count"], h["label"])), len(specs)


# --------------------------------------------------------------------------- pages

def steps_diagram(steps: list) -> list[str]:
    out = ["```mermaid", "flowchart LR"]
    for s in steps:
        label = mermaid_label(f"{SYMBOL[s.status]} {s.title}", s.status, *s.facts[:4], s.date)
        out.append(f'  {s.key}["{label}"]:::{STATUS_CLASS[s.status]}')
    out += [f"  {a} --> {b}" for a, b in STEP_EDGES]
    out += ["  " + d for d in CLASS_DEFS[:4]]
    return out + ["```"]


SHAPES = {"concept": ('(["', '"])'), "entity": ('["', '"]'), "name": ('["', '"]'), "speaker": ('("', '")'),
          "tag": ('{{"', '"}}'), "excerpt": ('[/"', '"/]')}
UNITS = {"speaker": "statement", "tag": "statement", "excerpt": "excerpt"}


def item_detail(it: Item) -> str:
    parts = [it.detail] if it.detail else []
    if it.exact:
        parts.append(f"{it.exact:,} exact")
    if it.kind == "entity" and it.mentions:
        parts.append(f"named {it.mentions:,}x by " + ("both readers" if len(it.readers) >= 2 else "one reader"))
    if it.kind in ("speaker", "tag", "excerpt") and it.count:
        parts.append(", ".join(f"{it.tiers[t]:,} {t}" for t in (HIGH, ONE, DISPUTED) if it.tiers[t]))
    return ", ".join(parts)


def chosen(trace: Trace, max_nodes: int) -> tuple[list, list, list, list]:
    """The items and links drawn, and those left for the table under the diagram."""
    ranked = sorted(trace.items.values(), key=lambda it: (-(it.count + it.links), TIER_RANK.get(it.tier, 3), it.label))
    queues = {kind: [it for it in ranked if it.kind == kind and (it.count or it.links)] for kind in KIND_ORDER}
    drawn = []
    while len(drawn) < max_nodes and any(queues.values()):   # the largest of each kind in turn
        for kind in KIND_ORDER:
            if queues[kind] and len(drawn) < max_nodes:
                drawn.append(queues[kind].pop(0))
    rest = [it for it in ranked if it.key in {x.key for q in queues.values() for x in q}]
    keys = {it.key for it in drawn}
    standing = [lk for lk in trace.links if lk.tier]
    drawn_links = [lk for lk in standing if lk.subject in keys and lk.object in keys]
    rest_links = [lk for lk in standing if lk not in drawn_links]
    return drawn, rest, drawn_links, rest_links


def found_diagram(trace: Trace, drawn: list, links: list) -> list[str]:
    src = trace.source
    out = ["```mermaid", "graph LR",
           f'  SRC[["{mermaid_label(src.get("title") or src.get("url") or src["id"], src["id"], limit=60)}"]]:::source']
    ids = {it.key: f"n{i}" for i, it in enumerate(drawn, 1)}
    edges: list = []   # (line, tier)
    for it in drawn:
        left, right = SHAPES.get(it.kind, ('["', '"]'))
        tier = it.tier
        out.append(f"  {ids[it.key]}{left}{mermaid_label(it.label, item_detail(it))}{right}:::{TIER_CLASS[tier]}")
        if not it.count:
            continue   # a relation's named end only: linked through its relations
        unit = UNITS.get(it.kind, "usage")
        text = mermaid_text(f"{plural(it.count, unit)}, {tier}")
        arrow = "-->" if tier == HIGH else "-.->"
        if it.kind == "speaker":
            edges.append((f'  {ids[it.key]} {arrow}|"{text}"| SRC', tier))
        else:
            edges.append((f'  SRC {arrow}|"{text}"| {ids[it.key]}', tier))
    for lk in links:
        arrow = "-->" if lk.tier == HIGH else "-.->"
        edges.append((f'  {ids[lk.subject]} {arrow}|"{mermaid_text(f"{lk.type}, {lk.tier}")}"| {ids[lk.object]}',
                      lk.tier))
    if trace.held:
        n = sum(h["count"] for h in trace.held)
        out.append(f'  HELD["{mermaid_label(f"held wordings: {n:,} in the text", "not counted as found")}"]:::held')
        edges.append(("  SRC -.- HELD", HELD))
    out += [line for line, _ in edges]
    by_tier: dict = defaultdict(list)
    for i, (_, tier) in enumerate(edges):
        by_tier[tier].append(str(i))
    for tier, idx in by_tier.items():
        dash = "" if tier == HIGH else ",stroke-dasharray:4 3"
        out.append(f"  linkStyle {','.join(idx)} stroke:{TIER_COLOUR[tier]},stroke-width:1.5px{dash}")
    out += ["  " + d for d in CLASS_DEFS[4:]]
    return out + ["```"]


def table(header: list, body: list) -> list[str]:
    if not body:
        return ["None.", ""]
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + \
        ["| " + " | ".join(str(x) for x in r) + " |" for r in body] + [""]


def marker(trace: Trace, max_nodes: int) -> str:
    kinds = Counter(it.kind for it in trace.items.values() if it.count)
    data = {"source_id": trace.source["id"], "title": trim(trace.source.get("title") or trace.source.get("url") or "", 90),
            "language": trace.source.get("language") or "", "statuses": trace.statuses, "next": trace.next_step,
            "found": {"concepts": kinds["concept"], "entities": kinds["entity"], "speakers": kinds["speaker"],
                      "relations": sum(1 for lk in trace.links if lk.tier), "tags": kinds["tag"],
                      "held": sum(h["count"] for h in trace.held)},
            "traced": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "max_nodes": max_nodes}
    text = json.dumps(data, ensure_ascii=True, sort_keys=True).replace("--", "-\\u002d")
    return f"{MARKER}{text} -->"


def render(trace: Trace, *, db_name: str, max_nodes: int) -> str:
    src = trace.source
    title = src.get("title") or src.get("url") or src["id"]
    lines = [marker(trace, max_nodes), f"# Trace: {md(title, 160)}", ""]
    facts = [f"`{src['id']}`"]
    if src.get("url"):
        facts.append(md(src["url"], 160))
    for key, word in (("publisher", "publisher"), ("author", "author"), ("language", "language"),
                      ("published_date", "published"), ("country", "country")):
        if src.get(key):
            facts.append(f"{word} {md(src[key], 80)}")
    lines += [" · ".join(facts), "",
              f"Traced {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC from `{md(db_name)}`, read-only. "
              "How to read this page: `docs/TRACE.md`.", ""]
    for note in trace.notes:
        lines += [f"> **{md(note)}**", ""]
    lines += [f"Steps: `{trace.statuses}` (✓ done, · to do, ✗ failed, – not applicable)"
              + (f". Next: **{md(trace.next_step)}**." if trace.next_step else ". Nothing left to do."), ""]

    lines += ["## 1. Steps", ""] + steps_diagram(trace.steps) + [""]
    lines += table(["Step", "Status", "What the database records", "Date"],
                   [[s.title, f"{SYMBOL[s.status]} {s.status}", md("; ".join(s.facts)), s.date] for s in trace.steps])
    if trace.other:
        lines += ["Other recorded decisions on this source's records: " + md(counts_text(trace.other)) + ".", ""]

    drawn, rest, drawn_links, rest_links = chosen(trace, max_nodes)
    lines += ["## 2. What was found", "",
              "The source is in the middle: speakers point to it; what it contains is on the other side. Tiers: "
              "**high** (solid green: exact match of a wording that is not held, two readers agree, or confirmed by "
              "a ruling), **one reader** (dashed amber), **disputed** (dashed red). Shapes: stadium = lexicon "
              "concept, box = entity or a name not in the registry, rounded = speaker, hexagon = tag, "
              "parallelogram = excerpt.", ""]
    if drawn or trace.held:
        lines += found_diagram(trace, drawn, drawn_links) + [""]
    else:
        lines += ["Nothing found yet.", ""]
    if rest or rest_links:
        lines += [f"Not drawn ({len(rest):,} items, {len(rest_links):,} relations; the diagram shows the {max_nodes} "
                  "largest):", ""]
        lines += table(["Kind", "Label", "Count", "Tier"],
                       [[it.kind, md(it.label, 80), f"{it.count:,}", it.tier] for it in rest])
        if rest_links:
            lines += table(["Subject", "Relation", "Object", "Tier"],
                           [[md(trace.items[lk.subject].label, 60), md(lk.type), md(trace.items[lk.object].label, 60),
                             lk.tier] for lk in rest_links])
    if trace.held_total:
        if trace.held:
            n = sum(h["count"] for h in trace.held)
            lines += [f"**Held wordings.** The lexicon holds {trace.held_total:,} wordings for verification "
                      f"('disputed' labels, which the matcher skips). {plural(len(trace.held), 'of them occurs', 'of them occur')} "
                      f"in this text ({plural(n, 'time')}); they are not counted as found (table below).", ""]
        else:
            lines += [f"**Held wordings.** The lexicon holds {trace.held_total:,} wordings for verification "
                      "('disputed' labels, which the matcher skips); none occurs in this text.", ""]

    lines += ["## 3. The facts", "", "Quotes are trimmed to 120 characters; exact matches show their words in bold "
              "with the text around them.", ""]
    items = sorted(trace.items.values(), key=lambda it: (it.kind != "concept", -it.count, it.label))
    found = [it for it in items if it.kind in ("concept", "entity") and it.count]
    lines += ["### Concepts and entities", ""] + table(
        ["Kind", "Label", "Tier", "Exact matches", "Named by readers", "Example"],
        [[md(it.detail), md(it.label, 80), it.tier, f"{it.exact:,}" + (f" ({it.furniture:,} in page blocks)" if it.furniture else ""),
          f"{it.mentions:,}" + (f" ({len(it.readers)} reader{'s' if len(it.readers) != 1 else ''})" if it.mentions else ""),
          it.example] for it in found])
    speakers = [it for it in items if it.kind == "speaker"]
    lines += ["### Speakers (the readers' statements)", ""] + table(
        ["Speaker", "Tier", "High", "One reader", "Disputed", "Example"],
        [[md(it.label, 80), it.tier, it.tiers[HIGH], it.tiers[ONE], it.tiers[DISPUTED], it.example] for it in speakers])
    lines += ["### Relations", ""] + table(
        ["Subject", "Relation", "Object", "Tier", "State", "Readers", "Ruled by", "Quote"],
        [[md(trace.items[lk.subject].label, 60), md(lk.type), md(trace.items[lk.object].label, 60),
          lk.tier or "not shown", lk.state, md(lk.confidence.replace("_", " ")), md(lk.ruled), md(lk.quote)]
         for lk in sorted(trace.links, key=lambda lk: (lk.tier is None, TIER_RANK.get(lk.tier, 3), lk.type))])
    tag_items = [it for it in items if it.kind in ("tag", "excerpt")]
    lines += ["### Tags and excerpts", ""] + table(
        ["Tag", "List, mode", "Tier", "High", "One tagger", "Disputed", "Example (cue)"],
        [[md(it.label, 80), md(it.detail), it.tier, it.tiers[HIGH], it.tiers[ONE], it.tiers[DISPUTED], it.example]
         for it in tag_items])
    lines += ["### Held wordings in this text (not counted as found)", ""] + table(
        ["Wording", "Concept", "Occurrences", "Example"],
        [[md(h["label"]), md(h["name"]), f"{h['count']:,}", h["example"]] for h in trace.held])
    return "\n".join(lines).rstrip() + "\n"


def read_marker(path: Path) -> dict | None:
    try:
        with path.open(encoding="utf-8") as fh:
            first = fh.readline().strip()
    except OSError:
        return None
    if not first.startswith(MARKER) or not first.endswith("-->"):
        return None
    try:
        return json.loads(first[len(MARKER):-3].strip())
    except ValueError:
        return None


def render_index(out_dir: Path) -> str:
    entries = sorted(filter(None, (read_marker(p) for p in out_dir.glob("*.md") if p.name != "index.md")),
                     key=lambda e: e["source_id"])
    failed = sum("✗" in e["statuses"] for e in entries)
    todo = sum("·" in e["statuses"] for e in entries)
    legend = ", ".join(f"{i} {title.lower()}" for i, (_, title) in enumerate(STEPS, 1))
    lines = ["# Source traces", "",
             f"{plural(len(entries), 'source')} traced: {failed:,} with a failed step, {todo:,} with steps to do. "
             "One page per source (`scripts/source_trace.py`, read-only; how to read them: `docs/TRACE.md`).", "",
             f"Steps, one character each, in order: {legend}. "
             "`✓` done, `·` to do, `✗` failed, `–` not applicable.", ""]
    body = []
    for e in entries:
        f = e.get("found", {})
        found = ", ".join(plural(f[k], k[:-1] if k != "entities" else "entity", k)
                          for k in ("concepts", "entities", "speakers", "relations", "tags") if f.get(k))
        if f.get("held"):
            found += f"{'; ' if found else ''}held wordings {f['held']:,}"
        body.append([f"[{e['source_id']}]({e['source_id']}.md)", md(e.get("title"), 70), md(e.get("language")),
                     f"`{e['statuses']}`", md(e.get("next")), found, e.get("traced", "")])
    return "\n".join(lines + table(["Source", "Title", "Lang", "Steps", "Next", "Found", "Traced"], body)).rstrip() + "\n"


# --------------------------------------------------------------------------- command line

class TraceError(ValueError):
    pass


def connect_ro(path: Path) -> sqlite3.Connection:
    path = Path(path)
    if not path.is_file():
        raise TraceError(f"no database at {path}")
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def check_out_dir(out_dir: Path) -> Path:
    """The output folder, resolved. Inside the repository it must be under data/ (ignored by git)."""
    out = Path(out_dir).resolve()
    allowed = [Path(paths.data_dir()).resolve(), (ROOT / "data").resolve()]
    if out.is_relative_to(ROOT.resolve()) and not any(out.is_relative_to(a) for a in allowed):
        raise TraceError(f"{out_dir}: inside the repository, traces go under data/ (the repository is public)")
    return out


def page_path(out_dir: Path, source_id: str) -> Path:
    if not SOURCE_ID.match(source_id):
        raise TraceError(f"not a source id: {source_id!r}")
    path = (out_dir / f"{source_id}.md").resolve()
    if path.parent != out_dir:
        raise TraceError(f"{source_id!r} would be written outside {out_dir}")
    return path


def run(db_path: Path, source_ids: list[str], out_dir: Path, *, max_nodes: int = DEFAULT_MAX_NODES,
        models_config: Path | None = None, log=print) -> list[Path]:
    """Trace the sources and rewrite the index. Unknown or unsafe ids stop it before anything is written."""
    out = check_out_dir(out_dir)
    wanted = list(dict.fromkeys(source_ids))
    if not wanted:
        raise TraceError("nothing to trace: give --source or --sources-file")
    targets = {sid: page_path(out, sid) for sid in wanted}
    models = configured_models(load_models_config(models_config))
    conn = connect_ro(db_path)
    try:
        known = {r[0] for r in conn.execute("SELECT id FROM source WHERE id IN (SELECT value FROM json_each(?))",
                                            (json_ids(wanted),))}
        missing = [sid for sid in wanted if sid not in known]
        if missing:
            raise TraceError(f"unknown source ids: {', '.join(missing[:10])}" + (" …" if len(missing) > 10 else ""))
        tracer = Tracer(conn, models)
        written = []
        for n, sid in enumerate(wanted, 1):
            trace = tracer.trace(sid)
            atomic_write_text(targets[sid], render(trace, db_name=Path(db_path).name, max_nodes=max_nodes))
            written.append(targets[sid])
            log(f"[{n}/{len(wanted)}] {sid} {trace.statuses} -> {targets[sid]}")
    finally:
        conn.close()
    index = out / "index.md"
    atomic_write_text(index, render_index(out))
    log(f"index: {index}")
    return written


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", type=Path, default=paths.database_path())
    p.add_argument("--source", action="append", default=[], metavar="ID")
    p.add_argument("--sources-file", type=Path, metavar="FILE", help="one source id per line; '#' comments")
    p.add_argument("--out", type=Path, default=paths.reports_dir() / "trace")
    p.add_argument("--max-nodes", type=int, default=DEFAULT_MAX_NODES, help="nodes drawn in the found graph")
    p.add_argument("--models", type=Path, default=None, help="models config (default config/models.yaml)")
    args = p.parse_args(argv)
    try:
        ids = (sources_from_file(args.sources_file) if args.sources_file else []) + args.source
        run(args.db, ids, args.out, max_nodes=max(1, args.max_nodes), models_config=args.models)
    except (TraceError, SelectionError, ConfigError) as exc:
        print(f"source_trace: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
