"""The training-data review pages (D35), served inside the researcher interface at ``/training-data/``.

The pages are built outside the repository, because they carry snippets of the training corpora
(``data/scratch/training-data-view/``: ``index.html`` for OLMo 3, more corpora listed in ``sites.json``
beside it). Each page lists entries found in a model's training data; Sérgio ticks the ones worth
preserving, and the ticks are saved into that page's review sheet (Markdown, ``- [x] <url> …``).
Queueing stays a separate step (``training_data_search.py ticked SHEET``, then ``archive queue-add``).

Until 5 Dec 2026 a scratch server of its own served them on port 8765 (LaunchAgent
``org.sogice.review-page``). Sérgio asked for one hub with less running, so the same routes, checks and
sheet format now live here, under one prefix:

GET  /training-data/                 OLMo 3's page        GET|POST /training-data/ticks          its sheet's ticks
GET  /training-data/c/SLUG/          another corpus        GET|POST /training-data/c/SLUG/ticks   its ticks
GET  /training-data/sites, /sites    the corpus menu (the pages ask for ``/sites``)

A POST passes the interface's own checks first (expected host, one of its origins, JSON). Only addresses
already in a sheet can be ticked; the rest of the file is untouched. A page with ``"ticks": false`` (the
Pile: no addresses) is read-only. sites.json is read on every request, so publishing needs no restart.

GET  /training-data/compare          the sources side by side (Sérgio, 6 Dec: "so we can see the graph of
                                     each and all together and I can select the sources"): an interface page,
                                     with the interface's strict policy, read from the data each built page
                                     carries (its entries and its concept counts), cached until the page changes.
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

PREFIX = "/training-data"
BOX = re.compile(r"^(- )\[([ xX])\]( <(https?://[^>\s]+)>.*)$")
SLUG = r"[a-z0-9_-]{1,40}"
# the pages are single files with their own inline style and script; nothing else is allowed in
PAGE_CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self' 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'")
BACK = ('<p style="margin:0;padding:.5rem 1rem;font:14px system-ui,sans-serif;background:#f3f1ec;'
        'border-bottom:1px solid #ddd"><a href="/" style="color:#1f5c4d">← Researcher</a>'
        f'<span style="color:#888"> · </span><a href="{PREFIX}/compare" style="color:#1f5c4d">Compare the sources</a></p>')

ROOT = "root"                  # OLMo 3's page, in the comparison's address
COLOURS = 5                    # .src-0 … .src-4 in app.css, given in the menu's order; never cycled
TOPS = (15, 30, 60)
KINDS = {"all": "Concepts and organisations", "term": "Concepts only", "organization": "Organisations only"}
VIEWS = {"together": "All together", "each": "Each source"}
TIER_RANK = {"high": 0, "medium": 1, "low": 2}
SEC = {"new": "new site", "known": "known site", "held": "already held"}
DATA = re.compile(rb'<script type="application/json" id="data">(.*?)</script>', re.S)
_CACHE: dict[tuple, tuple] = {}


def read_ticks(sheet: Path) -> list[str]:
    out: list[str] = []
    with open(sheet, encoding="utf-8") as f:
        for line in f:
            m = BOX.match(line.rstrip("\n"))
            if m and m.group(2) in "xX" and m.group(4) not in out:
                out.append(m.group(4))
    return out


def write_ticks(sheet: Path, wanted: set[str]) -> dict:
    """Rewrite the sheet's boxes: ticked for the wanted addresses, open for the rest (atomically)."""
    lines, known, changed = [], set(), 0
    with open(sheet, encoding="utf-8") as f:
        for line in f:
            raw = line.rstrip("\n")
            m = BOX.match(raw)
            if m:
                known.add(m.group(4))
                new = f"{m.group(1)}[{'x' if m.group(4) in wanted else ' '}]{m.group(3)}"
                changed += new != raw
                raw = new
            lines.append(raw + "\n")
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(sheet), prefix=".review-sheet.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.writelines(lines)
    os.replace(tmp, sheet)
    return {"ticked": len(wanted & known), "changed": changed, "unknown": sorted(wanted - known)}


def _cached(path, build):
    """build(path), kept until the file's time or size changes (a page is rebuilt, a tick saved)."""
    st = os.stat(path)
    stamp, key = (st.st_mtime_ns, st.st_size), (build.__name__, str(path))
    hit = _CACHE.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    value = build(path)
    _CACHE[key] = (stamp, value)
    return value


def _page_data(path) -> dict:
    """What a built page carries, cut down to what the comparison needs: (address, site, section, tier)
    per entry, and its concept counts ({label: (kind, occurrences)})."""
    m = DATA.search(Path(path).read_bytes())
    if not m:
        raise ValueError("the page carries no data")
    # the builder writes "<\/" and "<\!--" so the HTML stays safe; "\!" is not a JSON escape
    data = json.loads(m.group(1).decode("utf-8").replace("<\\!", "<!"))
    entries = [((item.get("url") or None) if item.get("sec") != "noaddr" else None, str(item.get("site") or ""),
                str(item.get("sec") or ""), str((item.get("rel") or {}).get("tier") or "low"))
               for item in data.get("items", []) if isinstance(item, dict)]
    counts = {str(r[0]): (str(r[1]), r[2]) for r in data.get("counts", [])
              if isinstance(r, list) and len(r) == 3 and isinstance(r[2], int)}
    return {"entries": entries, "counts": counts}


@dataclass
class TrainingView:
    index: Path          # OLMo 3's page
    sheet: Path          # its review sheet

    def sites(self) -> dict:
        """The other pages, from sites.json beside the root page (none if absent or unreadable)."""
        try:
            data = json.loads((Path(self.index).parent / "sites.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        pages = [p for p in data.get("pages", []) if isinstance(p, dict)
                 and re.fullmatch(SLUG, str(p.get("slug", ""))) and isinstance(p.get("sheet"), str)
                 and isinstance(p.get("html"), str)]
        return {"root_title": data.get("root_title") or "OLMo 3", "root_items": data.get("root_items"), "pages": pages}

    def menu(self) -> dict:
        s = self.sites()
        return {"pages": [{"title": s["root_title"], "url": f"{PREFIX}/", "items": s["root_items"]}]
                + [{"title": p.get("title") or p["slug"], "url": f"{PREFIX}/c/{p['slug']}/", "items": p.get("items"),
                    "ticks": p.get("ticks", True)} for p in s["pages"]]}

    def page(self, slug: str | None) -> dict | None:
        """The root page (slug None) or a listed corpus: its html, sheet and whether it may be ticked."""
        if slug is None:
            return {"html": str(self.index), "sheet": str(self.sheet), "ticks": True}
        return next((p for p in self.sites()["pages"] if p["slug"] == slug), None)

    def route(self, path: str) -> tuple[str, dict | None] | None:
        """("html" | "ticks" | "menu" | "slash", page) for a path of this view, or None."""
        if path in ("/sites", f"{PREFIX}/sites"):
            return "menu", None
        if path in (f"{PREFIX}/compare", f"{PREFIX}/compare/"):
            return "compare", None
        if path == PREFIX:
            return "slash", None
        if path == f"{PREFIX}/":
            return "html", self.page(None)
        if path == f"{PREFIX}/ticks":
            return "ticks", self.page(None)
        if m := re.fullmatch(rf"{PREFIX}/c/({SLUG})(/|/ticks)?", path):
            if not m.group(2):
                return "slash", None
            page = self.page(m.group(1))
            return ("ticks" if m.group(2) == "/ticks" else "html"), page
        return None

    def html(self, page: dict) -> bytes:
        """The page as built, with a link back to the hub after <body>."""
        data = Path(page["html"]).read_bytes()
        return data.replace(b"<body>", b"<body>" + BACK.encode("utf-8"), 1)

    def summary(self) -> dict:
        """For the overview: the corpora, their entries and how many are ticked."""
        out = []
        for p in self.menu()["pages"]:
            page = self.page(None) if p["url"] == f"{PREFIX}/" else self.page(p["url"].split("/")[-2])
            try:
                ticked = len(read_ticks(Path(page["sheet"]))) if page.get("ticks", True) else None
            except OSError:
                ticked = None
            out.append({**p, "ticked": ticked})
        return {"pages": out}

    def catalogue(self) -> list[dict]:
        """Every source, OLMo 3 first, in the menu's order; the order gives each its colour."""
        s = self.sites()
        out = [{"key": ROOT, "title": s["root_title"], "html": str(self.index), "sheet": str(self.sheet),
                "ticks": True, "url": f"{PREFIX}/", "items": s["root_items"]}]
        out += [{"key": p["slug"], "title": p.get("title") or p["slug"], "html": p["html"], "sheet": p["sheet"],
                 "ticks": p.get("ticks", True), "url": f"{PREFIX}/c/{p['slug']}/", "items": p.get("items")}
                for p in s["pages"] if p["slug"] != ROOT]
        for i, c in enumerate(out):
            c["colour"] = i if i < COLOURS else None
        return out

    def compare(self, keys, top: int = 15, kind: str = "all", *, none_means_all: bool = True) -> dict:
        """The chosen sources (all when none is, on a first visit), each on its own and together: entries
        counted once per address, concept counts added up, the sites with the most pages."""
        cat = self.catalogue()
        wanted = set(keys)
        chosen = [c for c in cat if c["key"] in wanted] or (cat if none_means_all else [])
        sources, missing = [], []
        seen: dict[str, list] = {}                     # address -> [site, section, best tier, {sources}]
        noaddr, noaddr_tiers, ticked = 0, Counter(), set()
        concepts: dict[str, dict] = defaultdict(dict)
        kinds: dict[str, str] = {}
        per_site: dict[str, Counter] = defaultdict(Counter)
        for c in chosen:
            try:
                data = _cached(c["html"], _page_data)
            except (OSError, ValueError) as exc:
                missing.append({**c, "error": str(exc)[:200]})
                continue
            entries = data["entries"]
            secs = Counter(x[2] for x in entries if x[0])
            try:
                ticks = _cached(c["sheet"], read_ticks) if c["ticks"] else None
            except OSError:
                ticks = None
            ticked.update(ticks or ())
            own_sites = Counter()
            for url, site, sec, tier in entries:
                if not url:
                    noaddr += 1
                    noaddr_tiers[tier] += 1
                    continue
                own_sites[site] += 1
                per_site[site][c["key"]] += 1
                hit = seen.get(url)
                if hit is None:
                    seen[url] = [site, sec, tier, {c["key"]}]
                else:
                    hit[3].add(c["key"])
                    if TIER_RANK.get(tier, 2) < TIER_RANK.get(hit[2], 2):
                        hit[2] = tier
            mine = []
            for label, (k, n) in data["counts"].items():
                kinds.setdefault(label, k)
                if kind in ("all", k) and n:
                    concepts[label][c["key"]] = n
                    mine.append((label, n))
            sources.append({**c, "entries": len(entries), "addressed": sum(secs.values()), "new": secs["new"],
                            "known": secs["known"], "held": secs["held"],
                            "noaddr": sum(1 for x in entries if not x[0]),
                            "new_sites": len({x[1] for x in entries if x[0] and x[2] == "new"}),
                            "high": sum(1 for x in entries if x[3] == "high"),
                            "ticked": None if ticks is None else len(ticks),
                            "counted": any(n for _, n in data["counts"].values()),
                            "concepts": sorted(mine, key=lambda r: (-r[1], r[0].lower()))[:top],
                            "concepts_n": len(mine),
                            "sites": sorted(own_sites.items(), key=lambda r: (-r[1], r[0]))[:top]})
        site_sec = {}
        for site, sec, _, _ in seen.values():
            site_sec.setdefault(site, sec)
        secs = Counter(v[1] for v in seen.values())
        tiers = Counter(v[2] for v in seen.values()) + noaddr_tiers
        together = {"entries": len(seen) + noaddr, "addressed": len(seen), "new": secs["new"], "known": secs["known"],
                    "held": secs["held"], "noaddr": noaddr, "high": tiers["high"],
                    "new_sites": len({v[0] for v in seen.values() if v[1] == "new"}),
                    "ticked": len(ticked) if any(s["ticked"] is not None for s in sources) else None,
                    "shared": sum(1 for v in seen.values() if len(v[3]) > 1)}
        rows = [{"label": label, "kind": kinds.get(label, ""), "values": v, "total": sum(v.values())}
                for label, v in concepts.items()]
        rows.sort(key=lambda r: (-r["total"], r["label"].lower()))
        distinct = Counter(v[0] for v in seen.values())
        site_rows = [{"site": site, "sec": site_sec.get(site, ""), "values": dict(per_site[site]), "total": n}
                     for site, n in sorted(distinct.items(), key=lambda r: (-r[1], r[0]))[:top]]
        return {"all": cat, "sources": sources, "missing": missing, "together": together,
                "concepts": rows[:top], "concepts_n": len(rows), "sites": site_rows,
                "site_sec": {r[0]: site_sec.get(r[0], "") for s in sources for r in s["sites"]}}


# --------------------------------------------------------------------------- the comparison page

def _e(value) -> str:
    return _html.escape(str(value), quote=True)


def _n(value) -> str:
    return f"{value:,}" if isinstance(value, int) else "–"


def _cls(source: dict) -> str:
    return f"src-{source['colour']}" if source.get("colour") is not None else "src-x"


def _swatch(source: dict) -> str:
    return f'<span class="swatch {_cls(source)}" aria-hidden="true"></span>'


def _width(n: int, peak: int) -> str:
    return f"{n / peak * 100:.2f}" if peak else "0"


def _row(label: str, bar: str, value: int, tip: str) -> str:
    return (f'<div class="bar-row" tabindex="0"><span class="bar-label">{label}</span>'
            f'<span class="bar-track">{bar}</span><span class="bar-value">{_n(value)}</span>'
            f'<span class="tip" role="tooltip"><span class="tip-head">{label}</span>{tip}</span></div>')


def _tip_line(source: dict | None, name: str, n: int, extra: str = "") -> str:
    return (f'<span class="tip-line{extra}">{_swatch(source) if source else ""}<span>{_e(name)}</span>'
            f'<b>{_n(n)}</b></span>')


def _site_label(site: str, sec: str) -> str:
    return f'{_e(site)} <span class="bar-tag">{_e(SEC.get(sec, ""))}</span>' if sec in SEC else _e(site)


def _stacked(rows: list[dict], sources: list[dict], label, *, single: bool = False, unit: str = "") -> str:
    """One bar per row; one segment per source in the sources' order (or one neutral bar when single)."""
    peak = max((r["total"] for r in rows), default=0)
    out = []
    for r in rows:
        parts = [(s, r["values"].get(s["key"], 0)) for s in sources]
        parts = [(s, n) for s, n in parts if n]
        if single:
            bar = f'<span class="seg src-all" data-w="{_width(r["total"], peak)}"></span>'
        else:
            bar = "".join(f'<span class="seg {_cls(s)}" data-w="{_width(n, peak)}"></span>' for s, n in parts)
        tip = "".join(_tip_line(s, s["title"], n) for s, n in parts)
        if len(parts) > 1 or single:
            tip += _tip_line(None, unit or "Together", r["total"], " total")
        out.append(_row(label(r), bar, r["total"], tip))
    return f'<div class="bars">{"".join(out)}</div>'


def _single(rows: list[tuple], source: dict, label) -> str:
    peak = max((r[1] for r in rows), default=0)
    return '<div class="bars">' + "".join(
        _row(label(r), f'<span class="seg {_cls(source)}" data-w="{_width(r[1], peak)}"></span>', r[1],
             _tip_line(source, source["title"], r[1])) for r in rows) + "</div>"


def _legend(sources: list[dict]) -> str:
    return ('<div class="legend">' + "".join(f'<span class="legend-item">{_swatch(s)}{_e(s["title"])}</span>'
                                            for s in sources) + "</div>")


def _form(data: dict, view: str, top: int, kind: str) -> str:
    chosen = {s["key"] for s in data["sources"]} | {m["key"] for m in data["missing"]}
    chips = "".join(
        f'<label class="chip"><input type="checkbox" name="s" value="{_e(c["key"])}"'
        f'{" checked" if c["key"] in chosen else ""}>{_swatch(c)}<span>{_e(c["title"])}</span>'
        f'<span class="chip-n">{_n(c.get("items"))}</span></label>' for c in data["all"])

    def radios(name, options, current):
        return "".join(f'<label class="opt"><input type="radio" name="{name}" value="{_e(v)}"'
                       f'{" checked" if v == current else ""}><span>{_e(t)}</span></label>' for v, t in options)

    tops = "".join(f'<option value="{t}"{" selected" if t == top else ""}>Top {t}</option>' for t in TOPS)
    return (f'<form class="compare-form panel" method="get" action="{PREFIX}/compare" data-autosubmit>'
            f'<input type="hidden" name="f" value="1">'
            f'<fieldset class="chips"><legend>Sources</legend>{chips}</fieldset>'
            f'<div class="compare-options">'
            f'<fieldset class="opts"><legend>Graph</legend>{radios("view", VIEWS.items(), view)}</fieldset>'
            f'<fieldset class="opts"><legend>Concepts</legend>{radios("kind", KINDS.items(), kind)}</fieldset>'
            f'<label class="opts-select"><span>Rows</span><select name="top">{tops}</select></label>'
            f'<button class="button primary js-hide" type="submit">Show</button></div></form>')


def _summary(data: dict) -> str:
    cols = (("entries", "Entries"), ("addressed", "With an address"), ("new_sites", "New sites"),
            ("new", "Pages on new sites"), ("known", "New pages, known sites"), ("held", "Already held"),
            ("noaddr", "No address"), ("high", "High"), ("ticked", "Ticked"))
    head = "".join(f'<th class="num">{_e(t)}</th>' for _, t in cols)
    body = []
    for s in data["sources"]:
        cells = "".join(f'<td class="num">{"read only" if k == "ticked" and not s["ticks"] else _n(s[k])}</td>'
                        for k, _ in cols)
        body.append(f'<tr><td>{_swatch(s)}<a href="{_e(s["url"])}">{_e(s["title"])}</a></td>{cells}</tr>')
    for m in data["missing"]:
        body.append(f'<tr><td>{_swatch(m)}<a href="{_e(m["url"])}">{_e(m["title"])}</a></td>'
                    f'<td colspan="{len(cols)}" class="muted">its page could not be read ({_e(m["error"])})</td></tr>')
    note = ""
    if len(data["sources"]) > 1:
        t = data["together"]
        cells = "".join(f'<td class="num">{_n(t[k])}</td>' for k, _ in cols)
        body.append(f'<tr class="together"><td>Together<span class="muted"> · each address once</span></td>{cells}</tr>')
        note = (f'<p class="muted chart-note">{_n(t["shared"])} addresses are on two or more of the chosen sheets. '
                "Documents without an address can't be matched across corpora, so they are added up.</p>")
    return (f'<section class="panel"><h2>The review sheets</h2><div class="table-wrap"><table class="history compare-table">'
            f'<thead><tr><th>Source (opens its review page)</th>{head}</tr></thead><tbody>{"".join(body)}</tbody>'
            f'</table></div>{note}</section>')


def _concepts(data: dict, view: str, top: int, kind: str) -> str:
    sources = data["sources"]
    what = {"all": "concept or organisation", "term": "concept", "organization": "organisation"}[kind]
    blank = [s for s in sources if not s["counted"]]
    banner = ""
    if blank:
        banner = (f'<p class="banner">No concept counts yet on the page of {_e(", ".join(s["title"] for s in blank))}: '
                  "its page carries none (or only zeros), so it adds nothing here until it is rebuilt.</p>")
    base = ("Occurrences of each {w}'s specific labels (the labels most of whose sampled pages pass the "
            "rule) in all of the corpus, the LGBT field as well as change efforts.").format(w=what)
    if view == "each":
        cards = []
        for s in sources:
            inner = (_single(s["concepts"], s, lambda r: _e(r[0])) if s["concepts"]
                     else '<p class="muted">No counts on its page.</p>')
            cards.append(f'<div class="multiple"><h3>{_swatch(s)}{_e(s["title"])}'
                         f'<span class="muted"> · top {min(top, s["concepts_n"])} of {s["concepts_n"]}</span></h3>{inner}</div>')
        chart = f'<div class="multiples">{"".join(cards)}</div>'
        note = f"{base} Each graph has its own scale: the corpora differ in size by an order of magnitude or more."
    else:
        rows = data["concepts"]
        chart = (_legend(sources) if len(sources) > 1 else "") + (
            _stacked(rows, sources, lambda r: _e(r["label"])) if rows else '<p class="muted">No counts.</p>')
        note = (f"{base} Top {min(top, data['concepts_n'])} of {data['concepts_n']}."
                + (" All together adds the counts up. The corpora overlap in part (Dolma 1.7 includes C4), so a "
                   "document in two of them is counted in each." if len(sources) > 1 else ""))
    table = ""
    if data["concepts"]:
        head = "".join(f'<th class="num">{_swatch(s)}{_e(s["title"])}</th>' for s in sources)
        body = "".join(f'<tr><td>{_e(r["label"])}</td>'
                       + "".join(f'<td class="num">{_n(r["values"].get(s["key"], 0))}</td>' for s in sources)
                       + f'<td class="num"><b>{_n(r["total"])}</b></td></tr>' for r in data["concepts"])
        table = (f'<details class="fold numbers"><summary>The numbers as a table</summary><div class="table-wrap">'
                 f'<table class="history"><thead><tr><th>{_e(what.capitalize())}</th>{head}<th class="num">Together</th>'
                 f'</tr></thead><tbody>{body}</tbody></table></div></details>')
    return (f'<section class="panel chart"><h2>How often each {_e(what)} occurs in the training data</h2>'
            f'<p class="muted chart-note">{_e(note)}</p>{banner}{chart}{table}</section>')


def _sites(data: dict, view: str, top: int) -> str:
    sources = [s for s in data["sources"] if s["addressed"]]
    if not sources:
        return ""
    if view == "each":
        cards = "".join(
            f'<div class="multiple"><h3>{_swatch(s)}{_e(s["title"])}</h3>'
            + _single(s["sites"], s, lambda r: _site_label(r[0], data["site_sec"].get(r[0], ""))) + "</div>"
            for s in sources)
        chart, note = f'<div class="multiples">{cards}</div>', "Pages listed on each source's review sheet, by site."
    else:
        chart = _stacked(data["sites"], sources, lambda r: _site_label(r["site"], r["sec"]), single=True,
                         unit="Different pages")
        note = ("Pages listed on the chosen review sheets, by site, each address counted once; "
                "hover a bar for how many each sheet lists.")
    return (f'<section class="panel chart"><h2>Sites with the most pages <span class="muted">(top {top})</span></h2>'
            f'<p class="muted chart-note">{_e(note)}</p>{chart}</section>')


def compare_html(data: dict, *, view: str = "together", top: int = 15, kind: str = "all") -> str:
    """The comparison page's body."""
    head = ('<header class="page-head"><h1>Training data</h1><p class="lede">What open models were trained on that '
            "touches the topic, corpus by corpus. Choose the sources to compare. Each source's review page lists "
            "the pages found there, to tick the ones worth preserving (D35).</p></header>")
    form = _form(data, view, top, kind)
    if not data["sources"] and not data["missing"]:
        return head + form + '<section class="empty"><h2>Choose at least one source</h2></section>'
    if not data["sources"]:
        return head + form + _summary(data)
    return head + form + _summary(data) + _concepts(data, view, top, kind) + _sites(data, view, top)
