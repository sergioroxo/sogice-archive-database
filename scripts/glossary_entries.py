"""Definitions in the archive's glossaries, found by their layout (no model, read-only).

    .venv/bin/python scripts/glossary_entries.py --db data/archive.db --sources-file data/reports/glossaries.txt

Sérgio (23 Nov 2026): the glossaries are read first because they show how each source defines each term.
The reading prompt (read-v4) asks for statements, not definitions, so definitions need their own pass. This
is its first, software-only part: lines laid out as an entry,

    Term: definition            Term - definition            - Term – definition

where the term is short (at most ``MAX_TERM_WORDS`` words, no full stop) and the definition has at least
``MIN_DEF_WORDS`` words. Each entry keeps its passage, character offsets and verbatim text, so it can be cited
and located like any usage. Lines that only look like entries (``NOT_TERMS``: "Note:", "Source:", "Page 3:"…)
are left out. Glossaries laid out otherwise (a headword alone on its line, tables, prose) need the model pass
(``docs/RELATED_TOOLS.md``, D32).

Each term is compared with the lexicon, after the archive's label normalisation, with and without a
parenthetical ("Asexual (Ace)"): a live label, a held wording, an entity, or not in the lexicon. The report
(``data/reports/glossary-entries-<date>.md``) counts entries per glossary, lists the lexicon concepts the
glossaries define (and how many sources define each), and the terms defined by several glossaries that the
lexicon lacks. Entries are written to ``data/scratch/glossary-entries-<date>.json`` for the next steps.
Nothing is written to the database.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from archive.__main__ import SelectionError, sources_from_file  # noqa: E402
from archive.seeds import normalize_label  # noqa: E402

MAX_TERM_WORDS = 7
MAX_TERM_CHARS = 70
MIN_DEF_WORDS = 4
SEVERAL = 3
ENTRY = re.compile(
    r"^[ \t]*(?:[-•*·▪◦][ \t]+)?"                              # an optional bullet
    r"(?P<term>[\w\"“'(][^\n:]*?)"                              # the term
    r"[ \t]*(?::|[ \t][-–—][ \t]|[-–—][ \t])[ \t]*"              # a colon, or a dash with a space after
    r"(?P<definition>\S[^\n]*?)[ \t]*$", re.M)
NOT_TERMS = {
    "note", "notes", "source", "sources", "example", "examples", "see", "see also", "related", "related terms",
    "also", "page", "figure", "table", "tip", "warning", "q", "a", "question", "answer", "by", "author", "date",
    "updated", "last updated", "published", "posted", "tags", "category", "categories", "share", "email", "phone",
    "tel", "contact", "address", "website", "web", "url", "http", "https", "www", "copyright", "photo", "image",
    "credit", "read more", "click here", "summary", "abstract", "keywords", "doi", "isbn", "vol", "volume",
    "chapter", "section", "part", "step", "definition", "definitions", "term", "terms", "glossary", "for example",
    "e g", "i e", "nb", "ps", "edit", "reply", "comment", "comments", "follow", "subscribe", "menu", "search",
}


MAX_DEF_CHARS = 800
LETTER_HEADING = re.compile(r"^[A-Z] (?=[A-Z])")             # "R Radical Feminism": an index letter run in


def _clean_term(term: str) -> str:
    return LETTER_HEADING.sub("", term.strip().strip("\"“”'*").strip())


def _is_entry(m: re.Match) -> tuple[str, str] | None:
    term, definition = _clean_term(m.group("term")), m.group("definition").lstrip(":–—- \t")
    words = re.findall(r"\w+", term)
    key = " ".join(w.lower() for w in words)
    if (not words or len(words) > MAX_TERM_WORDS or len(term) > MAX_TERM_CHARS or "." in term.rstrip(".")
            or key in NOT_TERMS or key.split(" ")[0] in ("http", "https", "www", "retrieved") or "http" in key
            or term[:1].isdigit() or (term[:1].islower() and len(words) >= 4)
            or len(re.findall(r"\w+", definition)) < MIN_DEF_WORDS):
        return None
    return term, definition


def entries(text: str) -> list[dict]:
    """Entry lines of one passage: term and definition with their offsets in ``text``. A definition runs on over
    the following lines (a PDF breaks lines) until a blank line or the next entry."""
    lines, pos = [], 0
    for line in text.split("\n"):
        lines.append((pos, line))
        pos += len(line) + 1
    out, i = [], 0
    while i < len(lines):
        start, line = lines[i]
        m = ENTRY.match(line)
        found = _is_entry(m) if m else None
        if not found:
            i += 1
            continue
        term, definition = found
        t_start = start + m.start("term") + m.group("term").find(term.split(" ")[0])
        d_start = start + m.start("definition") + (len(m.group("definition")) - len(definition))
        d_end = start + m.end("definition")
        j = i + 1
        while j < len(lines) and lines[j][1].strip() and d_end - d_start < MAX_DEF_CHARS:
            nm = ENTRY.match(lines[j][1])
            label = " ".join(w.lower() for w in re.findall(r"\w+", _clean_term(nm.group("term")))) if nm else ""
            if nm and (_is_entry(nm) or label in NOT_TERMS or re.match(r"[ \t]*[-•*·▪◦][ \t]", lines[j][1])):
                break                                         # the next entry, a "Note:" line, or a bullet
            d_end = lines[j][0] + len(lines[j][1].rstrip())
            j += 1
        out.append({"term": term, "term_start": t_start, "term_end": t_start + len(term),
                    "definition": text[d_start:d_end], "def_start": d_start, "def_end": d_end})
        i = j
    return out


def _variants(term: str) -> list[str]:
    base = re.sub(r"\s*\([^)]*\)\s*", " ", term).strip()
    forms = [term, base]
    forms += [part.strip() for part in re.split(r"\s*/\s*", base) if part.strip()]   # "AFAB / AMAB"
    return list(dict.fromkeys(f for f in forms if f))


def classify(conn: sqlite3.Connection, term: str) -> dict:
    for form in _variants(term):
        key = normalize_label(form)
        rows = conn.execute(
            "SELECT l.concept_id, l.review_state, COALESCE(c.notation, '') FROM concept_label l JOIN concept c"
            " ON c.id = l.concept_id WHERE l.normalized_label = ? AND c.scheme = 'term'"
            " AND c.review_state NOT IN ('rejected', 'superseded') AND l.review_state NOT IN ('rejected', 'superseded')",
            (key,)).fetchall()
        live = [r for r in rows if r[1] != "disputed"]
        if live:
            return {"status": "lexicon", "concept": live[0][0], "notation": live[0][2]}
        if rows:
            return {"status": "held", "concept": rows[0][0], "notation": rows[0][2]}
        entity = conn.execute(
            "SELECT v.entity_id FROM entity_variant v JOIN entity e ON e.id = v.entity_id WHERE v.normalized_label = ?"
            " AND e.review_state NOT IN ('rejected', 'superseded')", (key,)).fetchone()
        if entity:
            return {"status": "entity", "concept": entity[0], "notation": ""}
    return {"status": "new", "concept": None, "notation": ""}


def glossary_entries(conn: sqlite3.Connection, source_ids: list[str]) -> list[dict]:
    found = []
    for sid in source_ids:
        title = conn.execute("SELECT COALESCE(title, url, '') FROM source WHERE id = ?", (sid,)).fetchone()
        for pid, text in conn.execute(
                "SELECT p.id, p.text FROM passage p JOIN source_version v ON v.id = p.version_id"
                " WHERE v.source_id = ? ORDER BY v.created_at, p.sequence", (sid,)):
            for e in entries(text):
                found.append({"source": sid, "title": (title or [""])[0], "passage": pid, **e,
                              **classify(conn, e["term"])})
    return found


def render(found: list[dict], sources: list[str], date: str) -> str:
    per_source = defaultdict(list)
    for e in found:
        per_source[e["source"]].append(e)
    status = defaultdict(int)
    for e in found:
        status[e["status"]] += 1
    lines = [f"# Definitions in the glossaries, by layout ({date})", "",
             "Software only (`scripts/glossary_entries.py`): lines laid out as *Term: definition* or *Term – "
             "definition*, with passage and offsets. Glossaries laid out otherwise wait for the model pass (D32).", "",
             f"**{len(found)} entries** in {len(per_source)} of {len(sources)} glossaries: "
             + ", ".join(f"{k} {v}" for k, v in sorted(status.items(), key=lambda kv: -kv[1])) + ".", "",
             "## Entries per glossary", "", "| Glossary | Entries | In the lexicon | Held | New |", "|---|---:|---:|---:|---:|"]
    for sid in sorted(per_source, key=lambda s: -len(per_source[s])):
        es = per_source[sid]
        lines.append(f"| {re.sub(r'[|]', '/', es[0]['title'])[:70]} | {len(es)} | "
                     f"{sum(e['status'] == 'lexicon' for e in es)} | {sum(e['status'] == 'held' for e in es)} | "
                     f"{sum(e['status'] == 'new' for e in es)} |")
    none = [s for s in sources if s not in per_source]
    lines += ["", f"No entries found by layout in {len(none)} glossaries (headword lines, tables or prose: model pass).", ""]
    by_concept = defaultdict(set)
    for e in found:
        if e["status"] in ("lexicon", "held", "entity"):
            by_concept[(e["concept"], e["notation"])].add(e["source"])
    lines += ["## Lexicon concepts the glossaries define", "", "| Concept | Kind | Glossaries |", "|---|---|---:|"]
    lines += [f"| {c} | {n} | {len(s)} |" for (c, n), s in sorted(by_concept.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    by_term = defaultdict(lambda: {"sources": set(), "forms": set()})
    for e in found:
        if e["status"] == "new":
            key = normalize_label(re.sub(r"\s*\([^)]*\)\s*", " ", e["term"]).strip())
            by_term[key]["sources"].add(e["source"])
            by_term[key]["forms"].add(e["term"])
    several = sorted(((len(v["sources"]), k, sorted(v["forms"])[0]) for k, v in by_term.items()
                      if len(v["sources"]) >= SEVERAL), reverse=True)
    lines += ["", f"## Terms {SEVERAL} or more glossaries define that the lexicon lacks", "",
              "Candidates only: most will be general LGBTQ+ vocabulary, some the lexicon needs.", "",
              "| Term | Glossaries |", "|---|---:|"]
    lines += [f"| {form} | {n} |" for n, _, form in several]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "archive.db")
    parser.add_argument("--sources-file", type=Path, default=ROOT / "data" / "reports" / "glossaries.txt")
    parser.add_argument("--language", default="en", help="keep glossaries whose passages are mostly this language")
    parser.add_argument("--out", type=Path, help="default data/reports/glossary-entries-<date>.md")
    args = parser.parse_args(argv)
    try:
        ids = sources_from_file(args.sources_file)
    except SelectionError as exc:
        raise SystemExit(str(exc))
    date = time.strftime("%Y-%m-%d")
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        keep = []
        for sid in ids:
            chars = dict(conn.execute(
                "SELECT COALESCE(p.language, ''), SUM(length(p.text)) FROM passage p JOIN source_version v"
                " ON v.id = p.version_id WHERE v.source_id = ? GROUP BY 1", (sid,)).fetchall())
            if chars and chars.get(args.language, 0) * 2 > sum(chars.values()):
                keep.append(sid)
        found = glossary_entries(conn, keep)
    finally:
        conn.close()
    out = args.out or ROOT / "data" / "reports" / f"glossary-entries-{date}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(found, keep, date), encoding="utf-8")
    scratch = out.parent.parent / "scratch" / f"glossary-entries-{date}.json" if not args.out else out.with_suffix(".json")
    scratch.parent.mkdir(parents=True, exist_ok=True)
    scratch.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(found)} entries in {len({e['source'] for e in found})} of {len(keep)} glossaries; written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
