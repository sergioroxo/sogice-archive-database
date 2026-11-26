"""Text reuse in the archive: shared texts, whose words they are, and where they travelled (no model, read-only).

    .venv/bin/python scripts/text_reuse.py build [--db data/archive.db] [--focus "Frank Worthen"]
    .venv/bin/python scripts/text_reuse.py who "Frank Worthen"        # sources carrying text attributed to X
    .venv/bin/python scripts/text_reuse.py cluster reuse_…            # all sources reusing cluster C
    .venv/bin/python scripts/text_reuse.py route reuse_…              # the route of cluster C by date
    .venv/bin/python scripts/text_reuse.py quote "words of a quote"   # every source holding these words in order

``build`` compares every preserved copy (about a minute for the whole archive) and writes
``data/reports/text-reuse-<date>.json.gz`` (the clusters, for the other commands) and ``…md`` (the report).
The other commands read the newest result (or ``--result``). Method: ``docs/REUSE.md``; code: ``archive/reuse.py``.
The database is opened read-only (``?mode=ro``); a copy made with ``sqlite3 -readonly … ".backup …"`` works too.
Reports go only under ``data/`` when inside the repository (the repository is public).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive import reuse  # noqa: E402

REPORTS = ROOT / "data" / "reports"


def open_read_only(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise SystemExit(f"no database at {path}")
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def safe_folder(folder: Path) -> Path:
    folder = folder.resolve()
    inside = folder == ROOT or ROOT in folder.parents
    if inside and not (folder == ROOT / "data" or (ROOT / "data") in folder.parents):
        raise SystemExit(f"{folder} is inside the public repository but not under data/")
    return folder


def newest_result(folder: Path = REPORTS) -> Path:
    found = sorted(folder.glob("text-reuse-*.json*"))
    if not found:
        raise SystemExit(f"no text-reuse-*.json.gz in {folder}: run `build` first")
    return found[-1]


def cmd_build(args) -> None:
    folder = safe_folder(Path(args.out_dir))
    conn = open_read_only(Path(args.db))
    result = reuse.build(conn, log=lambda m: print(m, flush=True), work_dir=args.work_dir)
    stem = f"text-reuse-{date.today().isoformat()}"
    json_path = reuse.save(result, folder / f"{stem}.json.gz")
    md_path = folder / f"{stem}.md"
    md_path.write_text(reuse.to_markdown(result, conn, focus=args.focus, database=str(args.db)), encoding="utf-8")
    c = result["counts"]
    print(f"{c['clusters']:,} clusters: {c['circulation']['clusters']:,} circulation, "
          f"{c['furniture']['clusters']:,} furniture\n{json_path}\n{md_path}")


def _member_line(m: dict) -> str:
    spans = "; ".join(f"{x['version_id']} {x['char_start']}–{x['char_end']}"
                      + (" (readers skip)" if x["set_aside_from_reading"] else "") for x in m["copies"])
    return (f"{m['date'] or 'no date':10}  {m['date_kind']:22}  {m['site']:30}  {m['source_id']}  "
            f"{reuse._cell(m['title'], 60)}  [{spans}]")


def cmd_who(args) -> None:
    result = reuse.load(Path(args.result) if args.result else newest_result())
    found = reuse.carrying(result, open_read_only(Path(args.db)), args.name)
    if args.json:
        print(json.dumps({k: v for k, v in found.items() if k not in ("attributed", "parts", "named")}
                         | {"attributed": [i["cluster"]["id"] for i in found["attributed"]],
                            "parts": [c["id"] for c in found["parts"]],
                            "named": [i["cluster"]["id"] for i in found["named"]]}, ensure_ascii=False, indent=1))
        return
    print(f"Registry: {', '.join(e['id'] for e in found['entities']) or 'no entity'}; "
          f"{found['mention_passages']} passages name it (full text)")
    print(f"\nSources carrying text attributed to {args.name}: {len(found['sources'])}")
    for item in found["attributed"]:
        c = item["cluster"]
        print(f"\n{c['id']}  {'in most members' if item['most'] else 'in a few members'}; "
              f"{c['kind']}, {c['records']} sources, {c['n_sites']} sites, {c['words']} words — "
              + "; ".join(f"{reuse.LABELS[n['label']]} ({'/'.join(n['kinds'])}, {n['sources']})" for n in item["names"]))
        for m in c["members"]:
            print("  " + _member_line(m))
    if found["parts"]:
        print(f"\nShorter texts inside them: {', '.join(c['id'] for c in found['parts'])}")
    print(f"\nTexts naming {args.name} without attribution: {len(found['named'])}")
    for item in found["named"]:
        print(f"  {item['cluster']['id']}  {item['cluster']['records']} sources, {item['how']}: "
              f"{reuse._cell(item['cluster']['text'], 90)}")


def cmd_cluster(args) -> None:
    result = reuse.load(Path(args.result) if args.result else newest_result())
    c = reuse.find_cluster(result, args.id)
    if c is None:
        raise SystemExit(f"no cluster {args.id}")
    if args.json:
        print(json.dumps(c, ensure_ascii=False, indent=1))
        return
    print(f"{c['id']}  {c['kind']}, {c['records']} sources on {c['n_sites']} sites, {c['words']} words, "
          f"{'word for word' if c['exact'] else 'near copies'}; hint {reuse.HINTS[c['hint']]}")
    print(f"Whose words: {reuse._who(c, 6)}")
    if c["part_of"]:
        print("Part of: " + ", ".join(p["id"] for p in c["part_of"]))
    print(f"\n{reuse._cell(c['text'], 400)}\n")
    for m in c["members"]:
        print(_member_line(m))


def cmd_route(args) -> None:
    result = reuse.load(Path(args.result) if args.result else newest_result())
    c = reuse.find_cluster(result, args.id)
    if c is None:
        raise SystemExit(f"no cluster {args.id}")
    print(f"{c['id']}: earliest evidence first (not proof of origin; independent origins unresolved)")
    for r in reuse.route(c):
        print(f"  {r['date'] or 'no date':10}  {r['date_kind']:22}  {r['site']:30}  {r['source_id']}  "
              f"{reuse._cell(r['title'], 60)}")


def cmd_quote(args) -> None:
    conn = open_read_only(Path(args.db))
    found = reuse.quote_sources(conn, args.text)
    spans: dict[str, list[tuple[int, int, str]]] = {}
    if args.result or sorted(REPORTS.glob("text-reuse-*.json*")):
        result = reuse.load(Path(args.result) if args.result else newest_result())
        for c in result["clusters"]:
            for m in c["members"]:
                for x in m["copies"]:
                    spans.setdefault(x["version_id"], []).append((x["char_start"], x["char_end"], c["id"]))
    print(f"{len(found)} sources hold these words in order")
    for f in found:
        holding = sorted({cid for s, e, cid in spans.get(f["version_id"], [])
                          if s <= f["char_start"] and f["char_end"] <= e})
        print(f"  {f['source_id']}  {f['version_id']} {f['char_start']}–{f['char_end']}"
              + (f"  in clusters: {', '.join(holding)}" if holding else ""))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="find and describe all reuse; write the result and the report")
    b.add_argument("--db", default=str(ROOT / "data" / "archive.db"))
    b.add_argument("--out-dir", default=str(REPORTS))
    b.add_argument("--work-dir", default=None, help="folder for the temporary anchor index (default: system temp)")
    b.add_argument("--focus", action="append", default=[], help="a person or organisation for a worked example")
    b.set_defaults(func=cmd_build)
    for name, func, arg in (("who", cmd_who, "name"), ("cluster", cmd_cluster, "id"), ("route", cmd_route, "id"),
                            ("quote", cmd_quote, "text")):
        p = sub.add_parser(name)
        p.add_argument(arg)
        p.add_argument("--db", default=str(ROOT / "data" / "archive.db"))
        p.add_argument("--result", default=None)
        p.add_argument("--json", action="store_true")
        p.set_defaults(func=func)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
