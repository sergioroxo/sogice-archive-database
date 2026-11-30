"""The archive's glossaries, term lists and terminology pieces: a list to read first (no model, read-only).

    .venv/bin/python scripts/glossary_sources.py --db data/archive.db              # writes data/reports/glossaries.txt
    .venv/bin/python scripts/reading_order.py --db data/archive.db --language en \\
        --first data/reports/glossaries.txt --out data/reports/order-en.txt

Sérgio (23 Nov 2026): the sources that are a lexicon, glossary or terminology teach how each side uses and
defines the terms, so they are read first. A source is listed when

- its title or web address names terminology (``TERMINOLOGY``, in several languages: glossary, terminology,
  lexicon, vocabulary, definition(s), style guide, language guide, "words matter"…);
- it has text (passages), is not merged into another source and is not a search engine's results page;
- it is not in the ``--exclude`` file (ids, one per line, with the reason as a ``#`` comment).

The rule reads titles and addresses only: a report with a glossary section inside is not listed (its readers
read the section with the rest). Order: change-effort matches per 1,000 characters (exact matches of concepts
outside ``archive.match.NOT_COUNTED``), densest first, so conversion-therapy glossaries lead; ties by id. A
source under ``SHORT`` characters is marked "short": a single dictionary entry (one term per page), or a
landing page where the glossary itself is not in the archive (worth fetching: the UNHCR and IOM glossaries).

The file feeds ``reading_order.py --first``, which keeps only the sources still to read in its language, so
one list serves English now and Portuguese and Spanish later. Each line: id, then a comment with language,
characters, density and title.
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from archive.match import NOT_COUNTED  # noqa: E402
from archive.__main__ import SelectionError, sources_from_file  # noqa: E402

TERMINOLOGY = re.compile(
    r"glossar|glossaire|terminolog|lexic|lexik|lexique|léxico|lessico|vocabular|wörterbuch|woordenlijst|"
    r"ordliste|ordlista|sanasto|słownik|slovník|definitions?\b|définition|definición|definição|definizion|"
    r"begriff|términos|termos\b|key terms|list of terms|language guide|words matter|style ?guide|"
    r"media reference", re.I)
SEARCH_PAGE = re.compile(r"//(?:www\.)?(?:google|bing|duckduckgo|yahoo)\.[a-z.]+/(?:search|html)", re.I)
SHORT = 1000


def glossaries(conn: sqlite3.Connection, excluded: set[str] = frozenset()) -> list[dict]:
    notation = dict(conn.execute("SELECT id, COALESCE(notation, '') FROM concept"))
    rows = conn.execute("SELECT id, COALESCE(title, ''), COALESCE(url, '') FROM source WHERE merged_into IS NULL")
    out = []
    for sid, title, url in rows:
        if sid in excluded or SEARCH_PAGE.search(url) or not (TERMINOLOGY.search(title) or TERMINOLOGY.search(url)):
            continue
        languages, chars = Counter(), 0
        for language, length in conn.execute(
                "SELECT COALESCE(p.language, ''), length(p.text) FROM passage p JOIN source_version v"
                " ON v.id = p.version_id WHERE v.source_id = ?", (sid,)):
            languages[language] += length
            chars += length
        if not chars:
            continue
        hits = sum(1 for (cid,) in conn.execute(
            "SELECT u.concept_id FROM usage u JOIN passage p ON p.id = u.passage_id JOIN source_version v"
            " ON v.id = p.version_id WHERE v.source_id = ? AND u.found_by = 'exact_match' AND u.concept_id"
            " LIKE 'term:%' AND u.review_state NOT IN ('rejected', 'superseded')", (sid,))
            if notation.get(cid, "") not in NOT_COUNTED)
        out.append({"id": sid, "title": title, "url": url, "language": languages.most_common(1)[0][0] or "?",
                    "chars": chars, "density": hits * 1000 / chars, "short": chars < SHORT})
    return sorted(out, key=lambda r: (-r["density"], r["id"]))


def render(found: list[dict], excluded: int) -> str:
    by_language = Counter(r["language"] for r in found)
    lines = [f"# glossaries, term lists and terminology pieces ({time.strftime('%Y-%m-%d')}, scripts/glossary_sources.py)",
             f"# {len(found)} sources ({', '.join(f'{k} {v}' for k, v in by_language.most_common())}); "
             f"{sum(r['short'] for r in found)} short; {excluded} excluded by --exclude",
             "# order: change-effort matches per 1,000 characters, densest first"]
    for r in found:
        title = re.sub(r"\s+", " ", r["title"] or r["url"])[:90]
        lines.append(f"{r['id']}  # {r['language']}, {r['chars']} chars, {r['density']:.2f} per 1,000"
                     + (", short" if r["short"] else "") + f": {title}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "archive.db")
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "reports" / "glossaries.txt")
    parser.add_argument("--exclude", type=Path, help="ids not to list, one per line, with the reason as a comment")
    args = parser.parse_args(argv)
    try:
        excluded = set(sources_from_file(args.exclude)) if args.exclude else set()
    except SelectionError as exc:
        raise SystemExit(str(exc))
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        found = glossaries(conn, excluded)
    finally:
        conn.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(found, len(excluded)), encoding="utf-8")
    languages = defaultdict(int)
    for r in found:
        languages[r["language"]] += 1
    print(f"{len(found)} sources ({dict(sorted(languages.items(), key=lambda kv: -kv[1]))}), "
          f"{sum(r['short'] for r in found)} short; written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
