"""Draw pilot-v1: a random, stratified selection of sources for the recall and precision audits (no model).

docs/ORCHESTRATION.md, S17. Read-only on the database; prints the draw and, with ``--write``, freezes it as a
JSON file that is never overwritten (a new draw is a new name: pilot-v2).

    .venv/bin/python scripts/pilot_selection.py --db data/archive.db              # show the draw
    .venv/bin/python scripts/pilot_selection.py --db data/archive.db --write      # freeze evaluation/pilot-v1.json

Population: the sources in the reading orders (``data/reports/order-<lang>.txt``, from
``scripts/reading_order.py``), without the test-set sources. English is stratified by what is known before
reading:

- format: web page; document (PDF, Word, the researcher's own files); transcript (captions, video, audio);
  social post;
- period: before 2010; 2010s; 2020s; undated (the publication date, else the Wayback capture date, which is
  a latest possible date).

Sources over ``LONG`` characters are a stratum of their own with ``LONG_TAKE`` sources. The other English
places are shared in proportion to each cell's size, at least ``MIN_CELL`` per cell (a smaller cell gives
all it has). Other languages: a simple random draw. At most ``PER_SITE`` sources per website over the whole
pilot. A quarter of each stratum, drawn at random, is sealed: read by the pipeline, never looked at by a
session that tunes; the researcher's gold sample for regression tests comes from it.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NAME = "pilot-v1"
PLAN = {"en": 310, "pt": 30, "es": 30, "fr": 30}
LONG, LONG_TAKE = 100_000, 5
MIN_CELL = 8
PER_SITE = 2
SEALED_SHARE = 0.25
SOCIAL_SITES = ("facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com", "threads.net", "reddit.com")
WAYBACK = re.compile(r"^https?://web\.archive\.org/web/[^/]+/(.*)$")


def read_order(path: Path) -> list[tuple[str, int]]:
    """(source id, characters) in the order file's order."""
    out = []
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        sid = line.split("#")[0].strip()
        m = re.search(r"([\d,]+) chars?\b", line)
        out.append((sid, int(m.group(1).replace(",", "")) if m else 0))
    return out


PLATFORMS = ("youtube.com", "youtu.be", "vimeo.com", "rumble.com") + SOCIAL_SITES
CONTENT_PATHS = ("watch", "embed", "shorts", "v", "video", "videos", "p", "reel", "status", "permalink.php",
                 "story.php", "posts", "")


def site(url: str | None) -> str:
    """The website a source comes from. On a platform (YouTube, Facebook, X…) the website is the channel or
    account when the address names one, else the item itself: a platform is many publishers, not one."""
    if not url:
        return ""
    m = WAYBACK.match(url)
    inner = m.group(1) if m else url
    if m and not re.match(r"^https?://", inner):
        inner = "http://" + inner
    parts = urlsplit(inner)
    host = (parts.hostname or "").lower()
    host = host[4:] if host.startswith("www.") else host
    if any(host == d or host.endswith("." + d) for d in PLATFORMS):
        segments = [x for x in parts.path.lower().split("/") if x]
        if segments and segments[0] in ("channel", "c", "user") and len(segments) > 1:
            return f"{host}/{segments[0]}/{segments[1]}"
        if segments and segments[0] not in CONTENT_PATHS and not segments[0].endswith(".php"):
            return f"{host}/{segments[0]}"
        return f"{host}{parts.path.lower()}?{parts.query}"   # an item without a named publisher: no cap
    return host


def describe(conn: sqlite3.Connection, sid: str) -> dict:
    s = conn.execute("SELECT url, archive_url, published_date, captured_date FROM source WHERE id = ?", (sid,)).fetchone()
    mimes = {r[0] for r in conn.execute("SELECT mime_type FROM source_version WHERE source_id = ?", (sid,))}
    routes = {r[0] for r in conn.execute("SELECT acquisition_route FROM source_version WHERE source_id = ?", (sid,))}
    kinds = {r[0] for r in conn.execute("SELECT kind_hint FROM source_target WHERE source_id = ?", (sid,))}
    domain = site(s["url"] or s["archive_url"]) if s else ""
    if kinds & {"video", "youtube", "audio"} or "text/vtt" in mimes:
        fmt = "transcript"
    elif "social" in kinds or any(domain.split("/")[0] == d or domain.split("/")[0].endswith("." + d)
                                  for d in SOCIAL_SITES):
        fmt = "social"
    elif "manual_upload" in routes or any(m and ("pdf" in m or "word" in m) for m in mimes) or kinds & {"pdf", "docx"}:
        fmt = "document"
    else:
        fmt = "web page"
    year = None
    for value in ((s["published_date"], s["captured_date"]) if s else ()):
        if value and value[:4].isdigit():
            year = int(value[:4])
            break
    period = "undated" if year is None else "before 2010" if year < 2010 else "2010s" if year < 2020 else "2020s"
    return {"format": fmt, "period": period, "site": domain}


def allocate(sizes: dict, places: int, minimum: int) -> dict:
    """Places per cell: proportional (largest remainder), at least ``minimum`` (or the cell's size)."""
    take = {k: min(n, minimum) for k, n in sizes.items()}
    left = places - sum(take.values())
    if left < 0:
        raise ValueError("more cells than places: lower MIN_CELL")
    room = {k: sizes[k] - take[k] for k in sizes}
    total = sum(room.values())
    if total and left:
        quotas = {k: left * room[k] / total for k in sizes}
        extra = {k: min(room[k], int(q)) for k, q in quotas.items()}
        rest = left - sum(extra.values())
        for k in sorted(sizes, key=lambda k: (-(quotas[k] - int(quotas[k])), k)):
            if rest <= 0:
                break
            if extra[k] < room[k]:
                extra[k] += 1
                rest -= 1
        take = {k: take[k] + extra[k] for k in sizes}
    return take


def draw(conn: sqlite3.Connection, orders: dict, exclude: set, *, seed: int, plan: dict = PLAN) -> dict:
    """The selection as a dict (not written). ``orders``: {language: [(source id, characters)]}."""
    conn.row_factory = sqlite3.Row
    rng = random.Random(seed)
    per_site: Counter = Counter()
    chosen, population = [], {}
    for lang in sorted(plan, key=lambda l: (l != "en", l)):
        pool = [(sid, chars) for sid, chars in orders.get(lang, []) if sid not in exclude]
        info = {sid: {**describe(conn, sid), "chars": chars} for sid, chars in pool}
        cells: dict = defaultdict(list)
        for sid, _ in pool:
            i = info[sid]
            if lang != "en":
                key = f"{lang}"
            elif i["chars"] > LONG:
                key = "en / long"
            else:
                key = f"en / {i['format']} / {i['period']}"
            cells[key].append(sid)
        population.update({k: len(v) for k, v in cells.items()})
        want = plan[lang]
        if lang == "en":
            long_take = min(LONG_TAKE, len(cells.get("en / long", [])))
            sizes = {k: len(v) for k, v in cells.items() if k != "en / long"}
            places = allocate(sizes, want - long_take, MIN_CELL)
            if long_take:
                places["en / long"] = long_take
        else:
            places = {lang: min(want, len(cells.get(lang, [])))}
        for key in sorted(places):
            members = sorted(cells[key])
            rng.shuffle(members)
            got = []
            for sid in members:
                if len(got) >= places[key]:
                    break
                if info[sid]["site"] and per_site[info[sid]["site"]] >= PER_SITE:
                    continue
                per_site[info[sid]["site"]] += 1
                got.append(sid)
            sealed = set(rng.sample(got, round(len(got) * SEALED_SHARE))) if got else set()
            chosen += [{"id": sid, "language": lang, "stratum": key, "part": "sealed" if sid in sealed else "open",
                        "chars": info[sid]["chars"], "site": info[sid]["site"]} for sid in got]
    return {"name": NAME, "drawn": time.strftime("%Y-%m-%d"), "seed": seed, "plan": plan,
            "rules": {"long_chars": LONG, "long_take": LONG_TAKE, "min_cell": MIN_CELL, "per_site": PER_SITE,
                      "sealed_share": SEALED_SHARE},
            "population": dict(sorted(population.items())), "excluded_test_set": len(exclude),
            "sources": chosen}


def summary(selection: dict) -> str:
    by = Counter((s["stratum"], s["part"]) for s in selection["sources"])
    lines = [f"{selection['name']}, seed {selection['seed']}: {len(selection['sources'])} sources, "
             f"{sum(1 for s in selection['sources'] if s['part'] == 'sealed')} sealed, "
             f"{sum(s['chars'] for s in selection['sources']) / 1e6:.1f} million characters", "",
             "| Stratum | Population | Open | Sealed |", "|---|---:|---:|---:|"]
    for key, n in selection["population"].items():
        lines.append(f"| {key} | {n} | {by[(key, 'open')]} | {by[(key, 'sealed')]} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    from archive import read, testset
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", type=Path, default=ROOT / "data" / "archive.db")
    p.add_argument("--orders", type=Path, default=ROOT / "data" / "reports", help="folder with order-<lang>.txt")
    p.add_argument("--testset", type=Path, default=ROOT / "evaluation" / "testset_2026-11-10.json")
    p.add_argument("--seed", type=int, default=20261119)
    p.add_argument("--out", type=Path, default=ROOT / "evaluation" / f"{NAME}.json")
    p.add_argument("--write", action="store_true", help="freeze the draw (never overwrites)")
    args = p.parse_args(argv)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    orders = {lang: read_order(args.orders / f"order-{lang}.txt") for lang in PLAN
              if (args.orders / f"order-{lang}.txt").exists()}
    data = testset.load_testset(args.testset)
    exclude = set()
    for e in data["entries"]:
        for s in testset.entry_sources(e):
            try:
                exclude.add(read.keeper(conn, s))
            except read.ReadError:
                pass
    selection = draw(conn, orders, exclude, seed=args.seed, plan=PLAN)
    print(summary(selection))
    if args.write:
        if args.out.exists():
            print(f"{args.out} exists: a frozen draw is never overwritten (draw a new version instead)", file=sys.stderr)
            return 2
        # The repository is public: the frozen file holds opaque ids, not website or account names (a platform
        # account may be a private person's). describe() recomputes the site from the database.
        frozen = {**selection, "sources": [{k: v for k, v in s.items() if k != "site"} for s in selection["sources"]]}
        args.out.write_text(json.dumps(frozen, indent=1, ensure_ascii=False) + "\n")
        print(f"written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
