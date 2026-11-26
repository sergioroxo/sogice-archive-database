"""Text reuse: the same text carried by more than one source (no model, read-only).

A testimony, a press release or a ministry's article is often carried by several sites: reprinted
word for word, quoted at length, or copied with small edits. This module finds those shared texts,
groups them into **reuse clusters**, says whose words each one is when the archive knows, and keeps
page furniture (a site repeating its own menus and footers) apart from circulation between sites.

How (software only):

1. **Words.** Each preserved copy's text (its passages joined; copies flagged as bot-check or missing
   pages are skipped) is cut into words, compared without case, accents' composed forms, punctuation
   or spacing. Copies of one source and of sources merged into it count under the keeper.
2. **Anchors.** Every run of eight words gets a hash; one in four (by hash value, so the same run is
   kept in every copy) is an anchor. A shared text of 20 words or more almost always shares anchors.
3. **Pairs.** Anchors carried by two or more keepers link copies. Between sites, each site's first
   copy stands for the site (all pairs up to ``CLIQUE_SITES`` sites, one hub beyond); inside a site,
   each copy is linked to the site's first one. So a menu on 300 pages costs 300 links, not 45,000.
4. **Segments.** For each linked pair, anchors in the same order and close together make a chain; the
   chain is widened word by word while both texts agree. A segment is kept when both sides are at
   least ``MIN_WORDS`` words and share at least ``MIN_SIMILARITY`` of their anchors.
5. **Clusters.** Segments are joined when they link two copies, or when two segments in one copy
   cover mostly the same words (half of the shorter). A cluster is one shared text: each member is a
   source, with its copies, offsets and passages.

What a cluster says, and what it does not:

* **Sizes are records.** Forty reproductions are forty member sources. How many of them copied each
  other, or one lost original, is not known: the number of independent origins stays unresolved.
* **Kind.** ``furniture`` when every member is on one site (the site repeating itself); otherwise
  ``circulation``. A member counts on its keeper's site (registrable domain; a channel for YouTube
  and Vimeo). "One publisher" is noted when several sites carry one publisher name.
* **Set aside from reading.** Passages repeated word for word on three or more sources are page
  furniture for the matcher and the readers (``archive/match.py``), so the readers never saw them.
  Each copy says whether its shared text lies wholly in such passages.
* **Dates.** A member's date is the earliest the archive can show: a published date from page
  metadata, or the earliest Wayback capture. The earliest member is the earliest *evidence*, never
  proof of origin. A live fetch shows only that the text existed when it was fetched.
* **Attribution**, per member and then for the cluster, each marked:

  - ``stated_in_text``: a byline, signature, author line, copyright line or "reprinted from" line
    inside the shared text or next to it (``ATTRIBUTION_WINDOW`` characters), located by software;
    or the page's author (``source.author``, which ``archive/authors.py`` takes only from what the
    page prints) when the shared text is most of that page;
  - ``from_reading``: the readers' usages inside the shared text: the speaker, or the party the
    speaker quotes;
  - ``unknown``: neither.

  A name the shared text merely mentions (an exact match of a registry entity) is listed as
  *named in the text*, never as its author: an author is never inferred from proximity alone.
"""
from __future__ import annotations

import gzip
import json
import re
import sqlite3
import tempfile
import unicodedata
import zlib
from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .fingerprints import site_of
from .match import FURNITURE_SOURCES, furniture_hashes
from .read import SKIP_FLAGS
from .seeds import normalize_label
from .urls import short_hash

SHINGLE = 8                 # words per hashed run
SAMPLE = 4                  # keep a run as an anchor when its hash is divisible by this
MIN_WORDS = 20              # a shared text is at least this long on both sides
MIN_SIMILARITY = 0.25       # share of anchors both sides of a segment carry
MAX_GAP = 30                # words between two anchors of one chain
DRIFT = 25                  # how far the two texts may shift against each other inside one chain
JOIN_GAP = 30               # chains of one pair this close in both copies are one segment (an edited sentence)
CLIQUE_SITES = 12           # above this many sites, an anchor links each site to one hub only
OVERLAP = 0.5               # two segments in one copy join when they share half of the shorter
ATTRIBUTION_WINDOW = 300    # characters before and after the shared text searched for a byline
EXCERPT = 600               # characters of each copy's shared text kept in the result
PAGE_SHARE = 0.5            # the page's author counts when the shared text is this much of the page
CHANNEL_SITES = frozenset({"youtube.com", "vimeo.com"})
SETTINGS = dict(shingle=SHINGLE, sample=SAMPLE, min_words=MIN_WORDS, min_similarity=MIN_SIMILARITY,
                max_gap=MAX_GAP, drift=DRIFT, join_gap=JOIN_GAP, clique_sites=CLIQUE_SITES, overlap=OVERLAP,
                attribution_window=ATTRIBUTION_WINDOW, page_share=PAGE_SHARE)

STATED, READING, UNKNOWN = "stated_in_text", "from_reading", "unknown"
LABELS = {STATED: "stated in the text", READING: "from the reading", UNKNOWN: "unknown"}
FURNITURE, CIRCULATION = "furniture", "circulation"

_MOD = (1 << 61) - 1
_BASE = 1_000_003
_WORD = re.compile(r"\w+")


# --------------------------------------------------------------------------- words and anchors

def word_key(word: str) -> int:
    """A word's comparison form as a number: case-folded, NFKC (ligatures, full-width forms)."""
    if not word.isascii():
        word = unicodedata.normalize("NFKC", word)
    return zlib.crc32(word.casefold().encode("utf-8"))


def word_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in _WORD.finditer(text)]


def word_ids(text: str) -> array:
    return array("I", (word_key(m.group()) for m in _WORD.finditer(text)))


def run_hashes(ids, k: int = SHINGLE) -> list[int]:
    """Hash of every run of ``k`` words (position i covers words i … i+k-1), rolling, the same in every copy."""
    n = len(ids)
    if n < k:
        return []
    top = pow(_BASE, k - 1, _MOD)
    h = 0
    for i in range(k):
        h = (h * _BASE + ids[i]) % _MOD
    out = [h]
    for i in range(k, n):
        h = ((h - ids[i - k] * top) * _BASE + ids[i]) % _MOD
        out.append(h)
    return out


def anchors(ids, k: int = SHINGLE, sample: int = SAMPLE) -> list[tuple[int, int]]:
    """(hash, position) of the runs kept as anchors, each hash once (its first place in the copy)."""
    seen, out = set(), []
    for pos, h in enumerate(run_hashes(ids, k)):
        if h % sample == 0 and h not in seen:
            seen.add(h)
            out.append((h, pos))
    return out


# --------------------------------------------------------------------------- copies

@dataclass
class Copy:
    """One preserved copy (source_version) with what the clusters need to know about its source."""
    idx: int
    version_id: str
    source_id: str          # the copy's own source (may be a merged copy)
    keeper: str             # the source it counts under
    site: str
    route: str
    captured_at: str | None
    text_sha256: str | None


@dataclass
class SourceInfo:
    id: str
    url: str | None
    title: str | None
    publisher: str | None
    author: str | None
    published_date: str | None
    published_date_certainty: str | None
    site: str = ""


def _keeper_of(merged: dict[str, str | None], source_id: str) -> str:
    seen = set()
    while merged.get(source_id) and source_id not in seen:
        seen.add(source_id)
        source_id = merged[source_id]
    return source_id


def source_site(url: str | None, publisher: str | None, source_id: str) -> str:
    """The site a source counts on: its registrable domain; on a video platform, the channel."""
    if not url:
        return f"(no address) {source_id}"
    site = site_of(url)
    if site in CHANNEL_SITES:
        channel = normalize_label(publisher or "")
        return f"{site}/{channel}" if channel and channel != normalize_label(site.split('.')[0]) else f"{site}/?"
    return site


def load_copies(conn: sqlite3.Connection) -> tuple[list[Copy], dict[str, SourceInfo]]:
    """Every copy with passages, except flagged copies and repeats of a text its keeper already has."""
    sources = {r["id"]: r for r in conn.execute(
        "SELECT id, url, title, publisher, author, published_date, published_date_certainty, merged_into FROM source")}
    merged = {sid: r["merged_into"] for sid, r in sources.items()}
    info: dict[str, SourceInfo] = {}
    for sid, r in sources.items():
        info[sid] = SourceInfo(sid, r["url"], r["title"], r["publisher"], r["author"], r["published_date"],
                               r["published_date_certainty"])
        info[sid].site = source_site(r["url"], r["publisher"], sid)
    copies: list[Copy] = []
    seen_texts: set[tuple[str, str]] = set()
    rows = conn.execute("""
        SELECT v.id, v.source_id, v.acquisition_route, v.captured_at, v.quality_flags, v.text_sha256
        FROM source_version v WHERE EXISTS (SELECT 1 FROM passage p WHERE p.version_id = v.id)
        ORDER BY v.id""").fetchall()
    for r in rows:
        if set(json.loads(r["quality_flags"] or "[]")) & SKIP_FLAGS or r["source_id"] not in sources:
            continue
        keeper = _keeper_of(merged, r["source_id"])
        if r["text_sha256"]:
            if (keeper, r["text_sha256"]) in seen_texts:
                continue
            seen_texts.add((keeper, r["text_sha256"]))
        copies.append(Copy(len(copies), r["id"], r["source_id"], keeper, info[keeper].site,
                           r["acquisition_route"], r["captured_at"], r["text_sha256"]))
    return copies, info


def copy_texts(conn: sqlite3.Connection, version_ids=None):
    """(version_id, text) in version order, the passages joined (they are gap-free)."""
    if version_ids is None:
        rows = conn.execute("SELECT version_id, text FROM passage ORDER BY version_id, sequence")
    else:
        ids = sorted(set(version_ids))
        rows = (r for i in range(0, len(ids), 500) for r in conn.execute(
            f"SELECT version_id, text FROM passage WHERE version_id IN ({','.join('?' * len(ids[i:i + 500]))})"
            " ORDER BY version_id, sequence", ids[i:i + 500]))
    current, parts = None, []
    for version_id, text in rows:
        if version_id != current:
            if current is not None:
                yield current, "".join(parts)
            current, parts = version_id, []
        parts.append(text)
    if current is not None:
        yield current, "".join(parts)


# --------------------------------------------------------------------------- pairs and segments

def link_pairs(members: list[tuple[int, int]], copies: list[Copy]) -> list[tuple[int, int, int, int]]:
    """Links for one anchor carried by ``members`` [(copy idx, position)]: (a, pos_a, b, pos_b), a < b.

    Between sites: each site's first copy stands for the site; all pairs up to CLIQUE_SITES sites, else
    a star from the first site. Inside a site: every copy to the site's first copy. Never within a keeper.
    """
    by_site: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for d, pos in sorted(members):
        by_site[copies[d].site].append((d, pos))
    reps = [group[0] for group in by_site.values()]
    reps.sort()
    out = []

    def add(x, y):
        if copies[x[0]].keeper != copies[y[0]].keeper:
            a, b = (x, y) if x[0] < y[0] else (y, x)
            out.append((a[0], a[1], b[0], b[1]))

    if len(reps) <= CLIQUE_SITES:
        for i in range(len(reps)):
            for j in range(i + 1, len(reps)):
                add(reps[i], reps[j])
    else:
        for other in reps[1:]:
            add(reps[0], other)
    for group in by_site.values():
        for other in group[1:]:
            add(group[0], other)
    return out


def chains(points, max_gap: int = MAX_GAP, drift: int = DRIFT) -> list[list[tuple[int, int]]]:
    """Group anchor pairs (pos_a, pos_b) into chains running forward in both copies on about one diagonal."""
    open_, done = [], []
    for pa, pb in sorted(points):
        still = []
        for ch in open_:
            (done if pa - ch[-1][0] > max_gap else still).append(ch)
        open_ = still
        for ch in open_:
            la, lb = ch[-1]
            if 0 < pa - la <= max_gap and 0 < pb - lb <= max_gap and abs((pb - pa) - (lb - la)) <= drift:
                ch.append((pa, pb))
                break
        else:
            open_.append([(pa, pb)])
    return sorted(done + open_)


@dataclass
class Segment:
    a: int
    a0: int
    a1: int
    b: int
    b0: int
    b1: int
    exact: bool
    similarity: float


def _sampled(ids, start: int, end: int, k: int, sample: int) -> set[int]:
    return {h for h in run_hashes(ids[start:end], k) if h % sample == 0}


def align(a: int, ta, b: int, tb, points, *, k: int = SHINGLE, sample: int = SAMPLE,
          min_words: int = MIN_WORDS, min_similarity: float = MIN_SIMILARITY) -> list[Segment]:
    """Segments shared by copies a and b (word arrays ta, tb) from their common anchors."""
    spans = []
    for ch in chains(points):
        a0, a1 = ch[0][0], ch[-1][0] + k
        b0, b1 = ch[0][1], ch[-1][1] + k
        if spans and 0 <= a0 - spans[-1][1] <= JOIN_GAP and 0 <= b0 - spans[-1][3] <= JOIN_GAP:
            spans[-1] = [spans[-1][0], max(a1, spans[-1][1]), spans[-1][2], max(b1, spans[-1][3])]
        else:
            spans.append([a0, a1, b0, b1])
    out = []
    for a0, a1, b0, b1 in spans:
        while a0 > 0 and b0 > 0 and ta[a0 - 1] == tb[b0 - 1]:
            a0, b0 = a0 - 1, b0 - 1
        while a1 < len(ta) and b1 < len(tb) and ta[a1] == tb[b1]:
            a1, b1 = a1 + 1, b1 + 1
        if min(a1 - a0, b1 - b0) < min_words:
            continue
        exact = ta[a0:a1] == tb[b0:b1]
        if exact:
            similarity = 1.0
        else:
            sa, sb = _sampled(ta, a0, a1, k, sample), _sampled(tb, b0, b1, k, sample)
            similarity = len(sa & sb) / max(len(sa), len(sb), 1)
        if similarity >= min_similarity:
            out.append(Segment(a, a0, a1, b, b0, b1, exact, round(similarity, 3)))
    return out


# --------------------------------------------------------------------------- clusters

class _Union:
    def __init__(self):
        self.parent: list[int] = []

    def add(self) -> int:
        self.parent.append(len(self.parent))
        return len(self.parent) - 1

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, x: int, y: int) -> None:
        rx, ry = self.find(x), self.find(y)
        if rx != ry:
            self.parent[max(rx, ry)] = min(rx, ry)


def cluster_segments(segments: list[Segment], overlap: float = OVERLAP) -> list[dict]:
    """Connected groups of segments: {copy idx: [(start, end) word spans, merged]}, plus the segments.

    Two segments in one copy join only when they cover about the same words (``overlap`` of the longer):
    a short quote inside a long shared text stays a cluster of its own, recorded as a part of the longer
    one (``parts_of``). Joining on the shorter would chain every text that quotes a report to every
    compilation that reprints it.
    """
    uf = _Union()
    nodes: list[tuple[int, int, int]] = []
    per_copy: dict[int, list[int]] = defaultdict(list)
    for seg in segments:
        x, y = uf.add(), uf.add()
        nodes += [(seg.a, seg.a0, seg.a1), (seg.b, seg.b0, seg.b1)]
        per_copy[seg.a].append(x)
        per_copy[seg.b].append(y)
        uf.union(x, y)
    for ids in per_copy.values():
        ids.sort(key=lambda n: nodes[n][1])
        active: list[int] = []
        for n in ids:
            _, s, e = nodes[n]
            active = [m for m in active if nodes[m][2] > s]
            for m in active:
                shared = min(e, nodes[m][2]) - max(s, nodes[m][1])
                if shared >= overlap * max(e - s, nodes[m][2] - nodes[m][1]):
                    uf.union(n, m)
            active.append(n)
    groups: dict[int, dict] = {}
    for i, seg in enumerate(segments):
        root = uf.find(2 * i)
        group = groups.setdefault(root, {"spans": defaultdict(list), "segments": []})
        group["segments"].append(seg)
    for n, (copy, s, e) in enumerate(nodes):
        groups[uf.find(n)]["spans"][copy].append((s, e))
    out = []
    for group in groups.values():
        merged = {}
        for copy, spans in group["spans"].items():
            spans.sort()
            joined = [list(spans[0])]
            for s, e in spans[1:]:
                if s <= joined[-1][1]:
                    joined[-1][1] = max(joined[-1][1], e)
                else:
                    joined.append([s, e])
            merged[copy] = [tuple(x) for x in joined]
        out.append({"spans": merged, "segments": group["segments"]})
    return out


def parts_of(groups: list[dict], contained: float = 0.9) -> dict[int, Counter]:
    """For each cluster, the longer clusters it lies inside, with the number of copies where it does."""
    per_copy: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for ci, g in enumerate(groups):
        for d, spans in g["spans"].items():
            per_copy[d] += [(s, e, ci) for s, e in spans]
    found: dict[int, dict[int, set]] = defaultdict(lambda: defaultdict(set))
    for d, items in per_copy.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda x: (x[0], -x[1]))
        active: list[tuple[int, int, int]] = []
        for s, e, ci in items:
            active = [x for x in active if x[1] > s]
            for ps, pe, pi in active:
                if pi != ci and pe - ps > e - s and min(e, pe) - max(s, ps) >= contained * (e - s):
                    found[ci][pi].add(d)
            active.append((s, e, ci))
    return {ci: Counter({pi: len(ds) for pi, ds in parents.items()}) for ci, parents in found.items()}


def attach_siblings(groups: list[dict], copies: list[Copy], words: list) -> int:
    """Add the other copies of a member's source (merged copies, other captures) that carry the same text.

    They are never linked to one another (one source is one record), so each is aligned here to the
    member copy's shared text. Only copies that hold it are added: an earlier capture from before the
    text was posted gives no date for it.
    """
    siblings: dict[str, list[int]] = defaultdict(list)
    for c in copies:
        siblings[c.keeper].append(c.idx)
    cached: dict[int, dict[int, int]] = {}

    def anchor_map(d: int) -> dict[int, int]:
        if d not in cached:
            cached[d] = {h: pos for h, pos in anchors(words[d])}
        return cached[d]

    added = 0
    for g in groups:
        for d in list(g["spans"]):
            for other in siblings[copies[d].keeper]:
                if other in g["spans"]:
                    continue
                theirs = anchor_map(other)
                for s, e in g["spans"][d]:
                    points = [(pos, theirs[h]) for h, pos in anchor_map(d).items() if s <= pos and pos + SHINGLE <= e
                              and h in theirs]
                    for seg in align(d, words[d], other, words[other], points):
                        if min(seg.a1, e) - max(seg.a0, s) >= OVERLAP * (e - s):
                            # the alignment may run on past the member's span: keep the matching part only
                            b0, b1 = seg.b0 + max(0, s - seg.a0), seg.b1 - max(0, seg.a1 - e)
                            if b1 - b0 >= MIN_WORDS:
                                g["spans"].setdefault(other, []).append((b0, b1))
                                g["segments"].append(seg)
                                added += 1
    return added


# --------------------------------------------------------------------------- the whole archive

def find_segments(conn: sqlite3.Connection, copies: list[Copy], *, log=print, work_dir: Path | None = None
                  ) -> tuple[list[Segment], list[array], dict]:
    """Anchors of every copy into a temporary index; links; aligned segments. Returns segments, word ids, stats."""
    by_version = {c.version_id: c for c in copies}
    words: list[array] = [array("I")] * len(copies)
    stats = Counter()
    with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
        index = sqlite3.connect(Path(tmp) / "anchors.db")
        index.executescript("PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;"
                            "CREATE TABLE fp(h INTEGER, d INTEGER, k INTEGER, pos INTEGER);")
        keeper_no: dict[str, int] = {}
        for version_id, text in copy_texts(conn):
            c = by_version.get(version_id)
            if c is None:
                continue
            ids = word_ids(text)
            words[c.idx] = ids
            k = keeper_no.setdefault(c.keeper, len(keeper_no))
            found = anchors(ids)
            index.executemany("INSERT INTO fp VALUES (?,?,?,?)", ((h, c.idx, k, pos) for h, pos in found))
            stats["copies"] += 1
            stats["words"] += len(ids)
            stats["anchors"] += len(found)
            if stats["copies"] % 2000 == 0:
                log(f"  {stats['copies']} copies, {stats['words']:,} words")
        index.commit()
        log(f"{stats['copies']} copies, {stats['words']:,} words, {stats['anchors']:,} anchors; grouping")
        index.executescript("CREATE INDEX fp_h ON fp(h, k);"
                            "CREATE TABLE shared AS SELECT h FROM fp GROUP BY h HAVING COUNT(DISTINCT k) >= 2;")
        stats["shared_anchors"] = index.execute("SELECT COUNT(*) FROM shared").fetchone()[0]
        pairs: dict[tuple[int, int], array] = {}
        current, members = None, []

        def flush():
            for a, pa, b, pb in link_pairs(members, copies):
                pairs.setdefault((a, b), array("Q")).append((pa << 32) | pb)

        for h, d, pos in index.execute(
                "SELECT f.h, f.d, f.pos FROM fp f JOIN shared s ON s.h = f.h ORDER BY f.h"):
            if h != current:
                if members:
                    flush()
                current, members = h, []
            members.append((d, pos))
        if members:
            flush()
        index.close()
    stats["linked_pairs"] = len(pairs)
    log(f"{stats['shared_anchors']:,} anchors in two or more sources; {len(pairs):,} linked pairs; aligning")
    segments: list[Segment] = []
    mask = (1 << 32) - 1
    for (a, b), packed in pairs.items():
        points = [(v >> 32, v & mask) for v in packed]
        segments += align(a, words[a], b, words[b], points)
    stats["segments"] = len(segments)
    return segments, words, dict(stats)


def _date(value: str | None) -> str | None:
    return value[:10] if value else None


def member_date(copies_of_member: list[Copy], sources: list[SourceInfo]) -> tuple[str | None, str]:
    """The earliest date the archive can show for a member, and what kind of date it is."""
    options = []
    for src in sources:
        if src.published_date and src.published_date_certainty != "unknown":
            options.append((src.published_date[:10], f"published ({src.published_date_certainty})"))
    for c in copies_of_member:
        if c.route == "wayback" and c.captured_at:
            options.append((_date(c.captured_at), "Wayback capture"))
    if options:
        return min(options)
    fetched = [_date(c.captured_at) for c in copies_of_member if c.captured_at and c.route == "live_fetch"]
    if fetched:
        return min(fetched), "fetched (live)"
    return None, "no date"


def _passages_for(conn: sqlite3.Connection, version_ids: list[str]) -> dict[str, list[tuple]]:
    out: dict[str, list[tuple]] = defaultdict(list)
    ids = sorted(set(version_ids))
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for r in conn.execute(f"SELECT version_id, id, char_start, char_end, text_sha256 FROM passage"
                              f" WHERE version_id IN ({','.join('?' * len(chunk))}) ORDER BY version_id, sequence",
                              chunk):
            out[r[0]].append((r[1], r[2], r[3], r[4]))
    return out


# --------------------------------------------------------------------------- attribution

_NAME_WORD = r"[^\W\d_][\w'’.\-]*"
_PARTICLE = r"(?:de|da|das|do|dos|van|von|der|den|du|la|le|di|del|of|for|and|the|in|on|at|&)"
_NAME = rf"(?P<name>{_NAME_WORD}(?:[ \t]+(?:{_PARTICLE}[ \t]+){{0,2}}{_NAME_WORD}){{0,5}})"
_STATEMENTS = (
    ("byline", "author", re.compile(
        rf"(?m)^[ \t]*(?:(?:Written|Posted|Authored|Compiled)[ \t]+)?[Bb]y[ \t]*:?[ \t]+{_NAME}")),
    ("byline", "author", re.compile(rf"(?<=[ \t])By[ \t]+{_NAME}")),     # "Title By Name", capital B, mid-line
    ("author line", "author", re.compile(
        rf"\b(?:Authors?|Auteur|Autor|Autora|Writer)[ \t]*:[ \t]*{_NAME}")),
    ("signature", "author", re.compile(rf"(?m)^[ \t]*[—–―][ \t]*{_NAME}")),
    ("copyright", "rights holder", re.compile(
        rf"(?:©|\([cC]\)|\bCopyright\b)[ \t]*(?:©[ \t]*)?(?:\d{{4}}(?:[ \t]*[-–][ \t]*\d{{4}})?[ \t,]*)?"
        rf"(?:by[ \t]+)?(?:the[ \t]+)?{_NAME}")),
    ("reprinted from", "taken from", re.compile(
        rf"\b(?:[Rr]eprinted|[Rr]epublished|[Rr]eproduced|[Ee]xcerpted|[Aa]dapted|[Rr]eposted|[Uu]sed|[Tt]aken)"
        rf"(?:[ \t]+(?:with|by)[ \t]+(?:kind[ \t]+)?permission)?[ \t]+(?:from|of)[ \t]+(?:the[ \t]+)?{_NAME}")),
    ("source line", "taken from", re.compile(
        rf"(?m)^[ \t]*(?:Source|Originally[ \t]+(?:published|appeared)[ \t]+(?:in|on|by)|"
        rf"First[ \t]+published[ \t]+(?:in|on|by)|Courtesy[ \t]+of)[ \t]*:?[ \t]+(?:the[ \t]+)?{_NAME}")),
)
_NOT_NAMES = frozenset({
    "god", "jesus", "christ", "lord", "holy", "spirit", "grace", "faith", "the", "this", "that", "his", "her", "our",
    "their", "my", "your", "all", "rights", "reserved", "click", "read", "more", "share", "email", "phone", "posted",
    "comments", "comment", "reply", "home", "menu", "search", "january", "february", "march", "april", "may",
    "june", "july", "august", "september", "october", "november", "december", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "admin", "staff", "guest", "anonymous", "unknown", "editor",
    "permission", "courtesy", "photo", "image", "video", "audio", "scripture", "bible", "new", "king", "james",
    "eds", "ed", "vol", "pp", "the author", "author", "authors"})
_DATE_WORDS = frozenset({"january", "february", "march", "april", "may", "june", "july", "august", "september",
                         "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep",
                         "sept", "oct", "nov", "dec", "monday", "tuesday", "wednesday", "thursday", "friday",
                         "saturday", "sunday", "posted", "updated", "published"})
_ABBREVIATIONS = frozenset({"jr", "sr", "st", "dr", "mr", "mrs", "ms", "rev", "fr", "prof", "hon", "sen", "rep"})
_TAIL = frozenset({"de", "da", "das", "do", "dos", "van", "von", "der", "den", "du", "la", "le", "di", "del", "of",
                   "for", "and", "the", "in", "on", "at", "&"})


def clean_stated_name(raw: str) -> str | None:
    """A stated name as a reader would cite it, or None when it is not a name (a phrase, a date, a pronoun)."""
    words = raw.strip(" \t,;:'’").split()
    for i, w in enumerate(words):              # a full stop ends the name, unless it closes an initial or a title
        if w.endswith(".") and len(w.strip(".")) > 1 and w.strip(".").casefold() not in _ABBREVIATIONS:
            words = words[:i + 1]
            break
    cut = next((i for i, w in enumerate(words) if i and w.casefold().strip(".,") in _DATE_WORDS), None)
    words = words[:cut] if cut else words                               # "Tim Wilkins February 7" → "Tim Wilkins"
    words = [w.rstrip(".") if i == len(words) - 1 and len(w.strip(".")) > 1 else w for i, w in enumerate(words)]
    while words and words[-1].casefold() in _TAIL:
        words.pop()
    capitals = [w for w in words if w.casefold() not in _TAIL]
    if len(capitals) < 2 or len(words) > 7:
        return None
    if any(not w[0].isupper() for w in capitals):
        # stop at the first word that is not a name word ("Frank Worthen writes" → "Frank Worthen")
        cut = next(i for i, w in enumerate(words) if w.casefold() not in _TAIL and not w[0].isupper())
        return clean_stated_name(" ".join(words[:cut]))
    if re.split(r"['’]", capitals[0].casefold())[0] in _NOT_NAMES or "rights reserved" in " ".join(words).casefold():
        return None
    return " ".join(words).strip(" .,;:'’")


# Where each kind of statement stands when it speaks for the text: a byline heads it, a signature closes it;
# a copyright, "reprinted from" or source line may stand at either end.
_ZONES = {"byline": ("top",), "author line": ("top",), "signature": ("bottom",),
          "copyright": ("top", "bottom"), "reprinted from": ("top", "bottom"), "source line": ("top", "bottom")}


def stated_names(text: str, start: int, end: int, window: int = ATTRIBUTION_WINDOW) -> list[dict]:
    """Bylines and similar statements that speak for text[start:end]: a byline or author line at its top
    (``window`` characters before it or after its start), a signature at its end (``window`` characters
    either side of its end), a copyright, "reprinted from" or source line at either. A byline further
    inside a long text heads a part of it, and one after the text heads the next text: neither is used."""
    zones = {"top": (max(0, start - window), min(end, start + window)),
             "bottom": (max(start, end - window), min(len(text), end + window))}
    out, seen = [], set()
    for kind, role, pattern in _STATEMENTS:
        for zone in _ZONES[kind]:
            lo, hi = zones[zone]
            for m in pattern.finditer(text, lo, hi):
                if not lo <= m.start() < hi:
                    continue
                name = clean_stated_name(m.group("name"))
                if not name:
                    continue
                s, e = m.start("name"), m.start("name") + len(name)
                if (s, kind) in seen:
                    continue
                seen.add((s, kind))
                where = ("before" if m.start() < start else "after" if m.start() >= end
                         else "at the start" if zone == "top" else "at the end")
                out.append({"name": name, "kind": kind, "role": role, "where": where, "char_start": s,
                            "char_end": e, "statement": re.sub(r"\s+", " ", text[m.start():e]).strip()})
    return out


class Registry:
    """Entity names as the matcher knows them (held wordings left out), for linking stated names."""

    def __init__(self, conn: sqlite3.Connection):
        self.by_name: dict[str, set[str]] = defaultdict(set)
        self.labels: dict[str, str] = {}
        self.kinds: dict[str, str] = {}
        for r in conn.execute("SELECT id, label, kind FROM entity WHERE review_state NOT IN ('rejected', 'superseded')"):
            self.labels[r["id"]] = r["label"]
            self.kinds[r["id"]] = r["kind"]
            self.by_name[normalize_label(r["label"])].add(r["id"])
        for r in conn.execute("SELECT entity_id, label FROM entity_variant"
                              " WHERE review_state NOT IN ('rejected', 'superseded', 'disputed')"):
            if r["entity_id"] in self.labels:
                self.by_name[normalize_label(r["label"])].add(r["entity_id"])

    def resolve(self, name: str) -> str | None:
        found = self.by_name.get(normalize_label(name), set())
        return min(found) if len(found) == 1 else None

    def search(self, query: str) -> list[str]:
        """Entities whose name or a variant contains the query (normalised)."""
        q = normalize_label(query)
        return sorted({e for name, ids in self.by_name.items() if q and q in name for e in ids})


def reader_usages(conn: sqlite3.Connection, passage_ids: list[str]) -> dict[str, list[dict]]:
    """The readers' usages with a speaker or a quoted party, by passage."""
    out: dict[str, list[dict]] = defaultdict(list)
    ids = sorted(set(passage_ids))
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for r in conn.execute(f"""
            SELECT u.id, u.passage_id, u.char_start, u.char_end, u.speaker, u.speaker_entity_id, u.quoted_party,
                   u.quoted_party_entity_id, u.attribution_mode, u.stance, r.model
            FROM usage u LEFT JOIN run r ON r.id = u.run_id
            WHERE u.found_by = 'model' AND u.char_start IS NOT NULL
              AND u.review_state NOT IN ('rejected', 'superseded')
              AND u.passage_id IN ({','.join('?' * len(chunk))})""", chunk):
            speaker = (r["speaker"] or "").strip()
            quoted = (r["quoted_party"] or "").strip()
            if (speaker and speaker.casefold() != "unknown") or quoted:
                out[r["passage_id"]].append(dict(r))
    return out


def named_entities(conn: sqlite3.Connection, passage_ids: list[str]) -> dict[str, list[tuple]]:
    """Exact matches of registry entities, by passage: (start, end, entity id)."""
    out: dict[str, list[tuple]] = defaultdict(list)
    ids = sorted(set(passage_ids))
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for r in conn.execute(f"""
            SELECT passage_id, char_start, char_end, entity_id FROM usage
            WHERE found_by = 'exact_match' AND entity_id IS NOT NULL
              AND review_state NOT IN ('rejected', 'superseded')
              AND passage_id IN ({','.join('?' * len(chunk))})""", chunk):
            out[r[0]].append((r[1], r[2], r[3]))
    return out


# --------------------------------------------------------------------------- hints (for reading the report only)

_BOOKS = ("Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|Samuel|Kings|Chronicles|Ezra|Nehemiah|"
          "Esther|Job|Psalms?|Proverbs|Ecclesiastes|Isaiah|Jeremiah|Lamentations|Ezekiel|Daniel|Hosea|Joel|Amos|"
          "Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi|Matthew|Mark|Luke|John|Acts|"
          "Romans|Corinthians|Galatians|Ephesians|Philippians|Colossians|Thessalonians|Timothy|Titus|Philemon|"
          "Hebrews|James|Peter|Jude|Revelation|Gen|Lev|Deut|Rom|Cor|Matt|Mt|Rev")
_SCRIPTURE_REF = re.compile(rf"\b(?:[123]\s?)?(?:{_BOOKS})\.?\s+\d{{1,3}}\s?:\s?\d{{1,3}}")
_CITATION = re.compile(r"\b(?:19|20)\d{2}[a-z]?\)|\(\d{4}[a-z]?[),;]|\b(?:19|20)\d{2}\s*;\s*\d+|\bet al\b|\bdoi\b"
                       r"|\bpp?\.\s*\d|\b\d+\s*\(\d+\)\s*[:,]?\s*\d+|\b\d+\s*:\s*\d+\s*[–-]\s*\d+|\bJournal\b"
                       r"|\b[A-Z][\w'’-]+,\s+(?:[A-Z]\.[\s-]?){1,3}"         # APA authors: "Spitzer, R. L."
                       r"|\b[A-Z][\w'’-]+\s+[A-Z]{1,3}[,.]"                   # Vancouver authors: "Higbee M,"
                       r"|Google Scholar|PubMed|Crossref|CrossRef"
                       r"|\b(?:19|20)\d{2}\.(?=\s|$)|\b(?:University )?Press\b|\b(?:[Ee]ds?|Vol|No)\."
                       r"|\b(?:Accessed|Retrieved)\b|https?://|\b[A-Z][a-z]+, [A-Z][a-z]+\.\s")  # Chicago: "Boswell, John."
_TEMPLATE = re.compile(r"cookie|privacy policy|terms of (?:use|service)|all rights reserved|subscribe|newsletter|"
                       r"leave a (?:reply|comment)|required fields|skip to (?:main )?content|share this|powered by|"
                       r"log ?in\b|sign up|follow us|posted in|read more|open access article|creative commons|"
                       r"distributed under the terms|no part of this (?:book|publication)|internet archive|"
                       r"wayback machine|chip in|donat\w*", re.I)
HINTS = {"references": "reference list", "scripture": "scripture", "template": "template", None: "prose"}


def text_signals(text: str, start: int, end: int, window: int = ATTRIBUTION_WINDOW) -> dict:
    """What a shared text looks like: reference-list density, digits, template phrases, scripture nearby."""
    body = text[start:end]
    words = _WORD.findall(body)
    n = max(len(words), 1)
    return {"citations": round(len(_CITATION.findall(body)) / n, 3),
            "digits": round(sum(w.isdigit() for w in words) / n, 3),
            "template_phrases": len(_TEMPLATE.findall(body)),
            "scripture_ref": bool(_SCRIPTURE_REF.search(text, max(0, start - window), min(len(text), end + window)))}


def hint(signals: dict, words: int, scripture_anywhere: bool) -> str | None:
    """A software guess at what kind of shared text this is: only for grouping the report, never a finding."""
    if signals["digits"] >= 0.4 or (signals["template_phrases"] >= 2
                                     and (words <= 150 or signals["template_phrases"] >= 0.01 * words)):
        return "template"
    if signals["citations"] >= 0.06:
        return "references"
    if scripture_anywhere and words <= 400:
        return "scripture"
    return None


# --------------------------------------------------------------------------- describing clusters

def describe(conn: sqlite3.Connection, groups: list[dict], copies: list[Copy], info: dict[str, SourceInfo], *,
             furniture: set | None = None, log=print) -> list[dict]:
    """Clusters as records (in the order of ``groups``): members (sources) with copies, offsets, passages,
    dates and attribution; ``part_of`` names the longer clusters a cluster lies inside."""
    furniture = furniture_hashes(conn) if furniture is None else furniture
    registry = Registry(conn)
    member_versions = sorted({copies[d].version_id for g in groups for d in g["spans"]})
    log(f"describing {len(groups):,} clusters over {len(member_versions):,} copies")
    by_version = {c.version_id: c for c in copies}
    passages = _passages_for(conn, member_versions)
    all_passages = [p[0] for v in member_versions for p in passages[v]]
    readings = reader_usages(conn, all_passages)
    names = named_entities(conn, all_passages)
    needs: dict[int, list] = defaultdict(list)
    for g in groups:
        for d, spans in g["spans"].items():
            needs[d] += spans
    excerpts: dict[tuple[int, int, int], dict] = {}
    for version_id, text in copy_texts(conn, member_versions):
        c = by_version[version_id]
        spans = word_spans(text)
        for s, e in needs[c.idx]:
            cs, ce = spans[s][0], spans[e - 1][1]
            share = (e - s) / max(len(spans), 1)
            excerpts[(c.idx, s, e)] = _copy_record(c, text, cs, ce, e - s, share, passages[version_id], furniture,
                                                   readings, names, registry, info)
    out = [_cluster_record(g, copies, info, excerpts, registry) for g in groups]
    for child, parents in parts_of(groups).items():
        out[child]["part_of"] = [{"id": out[p]["id"], "copies": n} for p, n in parents.most_common()]
        for p in parents:
            out[p]["parts"] += 1
    return out


def _copy_record(c: Copy, text: str, cs: int, ce: int, words: int, share: float, passages: list[tuple],
                 furniture: set, readings: dict, names: dict, registry: Registry,
                 info: dict[str, SourceInfo]) -> dict:
    touched = [p for p in passages if p[1] < ce and p[2] > cs]
    record = {
        "version_id": c.version_id, "source_id": c.source_id, "char_start": cs, "char_end": ce, "words": words,
        "share_of_copy": round(share, 3),
        "passages": [{"passage_id": pid, "char_start": max(cs, ps) - ps, "char_end": min(ce, pe) - ps}
                     for pid, ps, pe, _ in touched],
        "set_aside_from_reading": bool(touched) and all(p[3] in furniture for p in touched),
        "excerpt": text[cs:min(ce, cs + EXCERPT)],
        "signals": text_signals(text, cs, ce),
    }
    attributions = []
    for st in stated_names(text, cs, ce):
        p = next((p for p in passages if p[1] <= st["char_start"] < p[2]), None)
        attributions.append({**{k: st[k] for k in ("name", "kind", "role", "where", "statement")},
                             "label": STATED, "entity_id": registry.resolve(st["name"]),
                             "passage_id": p[0] if p else None,
                             "char_start": st["char_start"] - p[1] if p else None,
                             "char_end": st["char_end"] - p[1] if p else None})
    page = info.get(c.source_id)
    if page and page.author and share >= PAGE_SHARE:
        for name in [n.strip() for n in page.author.split(";") if n.strip()]:
            attributions.append({"name": name, "kind": "page author", "role": "author", "where": "page",
                                 "statement": f"the page's author (source.author), the shared text being"
                                              f" {share:.0%} of the page", "label": STATED,
                                 "entity_id": registry.resolve(name), "passage_id": None,
                                 "char_start": None, "char_end": None})
    for pid, ps, pe, _ in touched:
        for u in readings.get(pid, []):
            us, ue = ps + u["char_start"], ps + u["char_end"]
            if us < cs or ue > ce:
                continue
            speaker = (u["speaker"] or "").strip()
            quoted = (u["quoted_party"] or "").strip()
            words_of = quoted or speaker
            entity = u["quoted_party_entity_id"] if quoted else u["speaker_entity_id"]
            attributions.append({"name": words_of, "kind": "quoted party" if quoted else "speaker",
                                 "role": "speaker", "where": "inside", "label": READING,
                                 "entity_id": entity or registry.resolve(words_of),
                                 "statement": f"{u['model'] or 'reader'}: speaker {speaker or '?'}"
                                              + (f", quoting {quoted}" if quoted else "")
                                              + f" ({u['attribution_mode']}, {u['stance']})",
                                 "usage_id": u["id"], "passage_id": pid, "char_start": u["char_start"],
                                 "char_end": u["char_end"]})
    record["attribution"] = attributions
    named = Counter()
    for pid, ps, pe, _ in touched:
        for s, e, entity in names.get(pid, []):
            if cs <= ps + s and ps + e <= ce:
                named[entity] += 1
    record["names_in_text"] = [{"entity_id": e, "label": registry.labels.get(e, e), "mentions": n}
                               for e, n in named.most_common()]
    return record


def _cluster_record(g: dict, copies: list[Copy], info: dict[str, SourceInfo], excerpts: dict,
                    registry: Registry) -> dict:
    by_keeper: dict[str, list[tuple[Copy, dict]]] = defaultdict(list)
    for d, spans in g["spans"].items():
        for s, e in spans:
            by_keeper[copies[d].keeper].append((copies[d], excerpts[(d, s, e)]))
    members = []
    for keeper, items in by_keeper.items():
        src = info[keeper]
        date, date_kind = member_date([c for c, _ in items],
                                      [src] + [info[c.source_id] for c, _ in items if c.source_id != keeper])
        members.append({
            "source_id": keeper, "site": src.site, "url": src.url, "title": src.title, "publisher": src.publisher,
            "author": src.author, "date": date, "date_kind": date_kind,
            "copies": [x for _, x in sorted(items, key=lambda it: (it[0].version_id, it[1]["char_start"]))],
        })
    members.sort(key=lambda m: (m["date"] or "9999", m["source_id"]))
    sites = Counter(m["site"] for m in members)
    publishers = {normalize_label(m["publisher"]) for m in members if m["publisher"]}
    all_copies = [x for m in members for x in m["copies"]]
    rep = max(all_copies, key=lambda x: (x["words"], x["version_id"]))
    first = members[0]
    kind = FURNITURE if len(sites) == 1 else CIRCULATION
    seed = " ".join(re.findall(r"\w+", first["copies"][0]["excerpt"].casefold())[:64])
    return {
        "id": "reuse_" + short_hash(f"{first['source_id']}|{seed}", 12),
        "kind": kind,
        "hint": hint(rep["signals"], rep["words"], any(x["signals"]["scripture_ref"] for x in all_copies)),
        "one_publisher": kind == CIRCULATION and len(publishers) == 1 and all(m["publisher"] for m in members),
        "records": len(members), "copies": len(all_copies),
        "n_sites": len(sites), "sites": dict(sites.most_common()),
        "words": rep["words"], "exact": all(s.exact for s in g["segments"]),
        "similarity_min": min(s.similarity for s in g["segments"]),
        "set_aside_from_reading": sum(1 for m in members if all(x["set_aside_from_reading"] for x in m["copies"])),
        "earliest": {"source_id": first["source_id"], "site": first["site"], "date": first["date"],
                     "date_kind": first["date_kind"]},
        "independent_origins": "unresolved",
        "part_of": [], "parts": 0,
        "text": rep["excerpt"],
        "attribution": _cluster_attribution(members, registry),
        "members": members,
    }


def _cluster_attribution(members: list[dict], registry: Registry) -> dict:
    """Whose words: every name stated or read, with its label and how many member sources support it."""
    tally: dict[tuple[str, str], dict] = {}
    for m in members:
        for x in m["copies"]:
            for a in x["attribution"]:
                key = (a["entity_id"] or normalize_label(a["name"]), a["label"])
                item = tally.setdefault(key, {"name": registry.labels.get(a["entity_id"], a["name"]),
                                              "entity_id": a["entity_id"], "label": a["label"],
                                              "kinds": Counter(), "roles": Counter(), "sources": set()})
                item["kinds"][a["kind"]] += 1
                item["roles"][a["role"]] += 1
                item["sources"].add(m["source_id"])
    names = sorted(({**v, "kinds": dict(v["kinds"]), "roles": dict(v["roles"]), "sources": len(v["sources"]),
                     "source_ids": sorted(v["sources"])} for v in tally.values()),
                   key=lambda v: (v["label"] != STATED, -v["sources"], v["name"]))
    status = STATED if any(n["label"] == STATED for n in names) else READING if names else UNKNOWN
    named = Counter()
    labels = {}
    for m in members:
        for e in {n["entity_id"] for x in m["copies"] for n in x["names_in_text"]}:
            named[e] += 1
            labels[e] = registry.labels.get(e, e)
    return {"status": status, "names": names,
            "named_in_text": [{"entity_id": e, "label": labels[e], "sources": n} for e, n in named.most_common()]}


# --------------------------------------------------------------------------- exact passage repeats

def exact_repeats(conn: sqlite3.Connection, copies: list[Copy], info: dict[str, SourceInfo]) -> dict:
    """Passages repeated word for word (same hash) across keepers; how many of the matcher's furniture blocks
    (3+ sources) are carried by more than one site; and the sources whose text is mostly such blocks, which
    the readers therefore barely see."""
    keeper = {c.version_id: c.keeper for c in copies}
    holders: dict[str, set[str]] = defaultdict(set)
    sizes: dict[str, Counter] = defaultdict(Counter)          # keeper -> {hash: characters}
    for h, v, n in conn.execute("SELECT text_sha256, version_id, length(text) FROM passage"):
        if v in keeper:
            holders[h].add(keeper[v])
            sizes[keeper[v]][h] = max(sizes[keeper[v]][h], n)
    repeated = {h: ks for h, ks in holders.items() if len(ks) >= 2}
    furniture = {h: ks for h, ks in repeated.items() if len(ks) >= FURNITURE_SOURCES}
    cross = {h: ks for h, ks in furniture.items() if len({info[k].site for k in ks}) >= 2}
    mostly = []
    for k, chars in sizes.items():
        total = sum(chars.values())
        hidden = sum(n for h, n in chars.items() if h in furniture)
        if total and hidden / total >= 0.5:
            across = sum(n for h, n in chars.items() if h in cross)
            mostly.append({"source_id": k, "site": info[k].site, "title": info[k].title, "characters": total,
                           "skipped_share": round(hidden / total, 3), "across_sites_share": round(across / total, 3)})
    mostly.sort(key=lambda m: (-m["characters"] * m["skipped_share"], m["source_id"]))
    return {"hashes_in_2_or_more_sources": len(repeated),
            "records": sum(len(ks) for ks in repeated.values()),
            "furniture_hashes": len(furniture),
            "furniture_records": sum(len(ks) for ks in furniture.values()),
            "furniture_hashes_on_2_or_more_sites": len(cross),
            "furniture_records_on_2_or_more_sites": sum(len(ks) for ks in cross.values()),
            "sources_mostly_skipped": len(mostly),
            "sources_mostly_skipped_across_sites": sum(1 for m in mostly if m["across_sites_share"] >= 0.5),
            "characters_mostly_skipped": sum(m["characters"] for m in mostly),
            "mostly_skipped": mostly[:40]}


# --------------------------------------------------------------------------- build

def build(conn: sqlite3.Connection, *, log=print, work_dir: Path | None = None) -> dict:
    """Find, cluster and describe all reuse in the archive. Reads only."""
    copies, info = load_copies(conn)
    log(f"{len(copies):,} copies to compare")
    segments, words, stats = find_segments(conn, copies, log=log, work_dir=work_dir)
    groups = cluster_segments(segments)
    stats["sibling_copies_added"] = attach_siblings(groups, copies, words)
    del words
    clusters = describe(conn, groups, copies, info, furniture=furniture_hashes(conn), log=log)
    clusters.sort(key=lambda c: (-c["n_sites"], -c["records"], -c["words"], c["id"]))
    return {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "settings": SETTINGS,
            "counts": {**stats, **summary(clusters)}, "exact_passages": exact_repeats(conn, copies, info),
            "clusters": clusters}


def summary(clusters: list[dict]) -> dict:
    def tally(kind):
        mine = [c for c in clusters if c["kind"] == kind]
        top = [c for c in mine if not c["part_of"]]
        return {"clusters": len(mine), "records": sum(c["records"] for c in mine),
                "whole_texts": len(top), "parts_of_longer": len(mine) - len(top),
                "word_for_word": sum(1 for c in mine if c["exact"]),
                "set_aside_from_reading": sum(1 for c in mine if c["set_aside_from_reading"] == c["records"]),
                "partly_set_aside": sum(1 for c in mine if 0 < c["set_aside_from_reading"] < c["records"]),
                "records_set_aside": sum(c["set_aside_from_reading"] for c in mine),
                "hints": dict(Counter(HINTS[c["hint"]] for c in mine)),
                "attribution": dict(Counter(c["attribution"]["status"] for c in mine)),
                "records_distribution": {str(k): v for k, v in sorted(
                    Counter(min(c["records"], 10) for c in mine).items())}}
    return {"clusters": len(clusters), FURNITURE: tally(FURNITURE), CIRCULATION: tally(CIRCULATION)}


# --------------------------------------------------------------------------- questions

def mentions(conn: sqlite3.Connection, name: str, *, limit: int = 5000) -> dict[str, list[tuple[int, int]]]:
    """Where the name's words stand in order in a passage (case ignored): full text, not a registry match."""
    words = _WORD.findall(name)
    if not words:
        return {}
    pattern = re.compile(r"(?<!\w)" + r"\W+".join(re.escape(w) for w in words) + r"(?!\w)", re.I)
    out: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for r in conn.execute("SELECT p.id, p.text FROM passage_fts f JOIN passage p ON p.pk = f.rowid"
                          " WHERE passage_fts MATCH ? LIMIT ?", ('"' + " ".join(words) + '"', limit)):
        for m in pattern.finditer(r[1]):
            out[r[0]].append(m.span())
    return dict(out)


def _mentioned(cluster: dict, found: dict[str, list[tuple[int, int]]]) -> int:
    """Member sources whose shared text holds one of the found mentions."""
    n = 0
    for m in cluster["members"]:
        if any(s >= p["char_start"] and e <= p["char_end"]
               for x in m["copies"] for p in x["passages"] for s, e in found.get(p["passage_id"], [])):
            n += 1
    return n


def carrying(result: dict, conn: sqlite3.Connection, name: str) -> dict:
    """Sources carrying text attributed to a person or organisation (stated in the text or from the reading),
    clusters that are parts of such texts, and texts that only name them."""
    registry = Registry(conn)
    entity_ids = set(registry.search(name))
    variants = {normalize_label(name)} | {n for n, ids in registry.by_name.items() if ids & entity_ids}
    found = mentions(conn, name)
    attributed, named = [], []
    for c in result["clusters"]:
        hits = [n for n in c["attribution"]["names"]
                if (n["entity_id"] and n["entity_id"] in entity_ids)
                or any(v and v in normalize_label(n["name"]) for v in variants)]
        if hits:
            share = max(n["sources"] for n in hits) / c["records"]
            attributed.append({"cluster": c, "names": hits, "share": round(share, 3), "most": share >= 0.5})
            continue
        by_registry = next((e["sources"] for e in c["attribution"]["named_in_text"] if e["entity_id"] in entity_ids), 0)
        by_text = _mentioned(c, found)
        if by_registry or by_text:
            named.append({"cluster": c, "sources": max(by_registry, by_text),
                          "how": "registry match" if by_registry else "full-text search (not a registry match)"})
    ids = {item["cluster"]["id"] for item in attributed}
    parts = [c for c in result["clusters"] if c["id"] not in ids and any(p["id"] in ids for p in c["part_of"])]
    sources = defaultdict(set)
    for item in attributed:
        for m in item["cluster"]["members"]:
            sources[m["source_id"]].add(item["cluster"]["id"])
    pages = [dict(r) for r in conn.execute(
        "SELECT id, url, title, author FROM source WHERE author LIKE ? ORDER BY id", (f"%{name}%",))]
    return {"query": name, "entities": [{"id": e, "label": registry.labels[e], "kind": registry.kinds[e]}
                                         for e in sorted(entity_ids)],
            "attributed": attributed, "parts": parts, "named": named, "mention_passages": len(found),
            "page_author": pages, "sources": {k: sorted(v) for k, v in sorted(sources.items())}}


def find_cluster(result: dict, cluster_id: str) -> dict | None:
    return next((c for c in result["clusters"] if c["id"] == cluster_id), None)


def route(cluster: dict) -> list[dict]:
    """Members in date order (undated last): where the text was carried, by the earliest evidence of each."""
    return [{"date": m["date"], "date_kind": m["date_kind"], "site": m["site"], "source_id": m["source_id"],
             "title": m["title"], "url": m["url"]} for m in cluster["members"]]


def quote_sources(conn: sqlite3.Connection, quote: str, *, limit: int = 2000) -> list[dict]:
    """Every source whose text holds the quote's words in order (case, punctuation and spacing ignored).
    The full-text index finds candidates by the first twelve words; software confirms the whole quote."""
    words = _WORD.findall(quote)
    if not words:
        return []
    phrase = '"' + " ".join(words[:12]) + '"'
    target = array("I", (word_key(w) for w in words))
    found = {}
    rows = conn.execute("""
        SELECT p.version_id, COALESCE(s.merged_into, s.id) AS keeper, v.quality_flags FROM passage_fts f
        JOIN passage p ON p.pk = f.rowid JOIN source_version v ON v.id = p.version_id JOIN source s ON s.id = v.source_id
        WHERE passage_fts MATCH ? LIMIT ?""", (phrase, limit)).fetchall()
    versions = {r[0]: r[1] for r in rows if not set(json.loads(r[2] or "[]")) & SKIP_FLAGS}
    n = len(target)
    for version_id, text in copy_texts(conn, list(versions)):
        ids = word_ids(text)
        for i in range(len(ids) - n + 1):
            if ids[i] == target[0] and ids[i:i + n] == target:
                spans = word_spans(text)
                found.setdefault(versions[version_id], {"source_id": versions[version_id], "version_id": version_id,
                                                        "char_start": spans[i][0], "char_end": spans[i + n - 1][1]})
                break
    return sorted(found.values(), key=lambda x: x["source_id"])


def save(result: dict, path: Path) -> Path:
    """Write the result as JSON; gzip-compressed when the name ends in .gz (the whole archive is ~120 MB)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)
    return path


def load(path: Path) -> dict:
    data = Path(path).read_bytes()
    return json.loads(gzip.decompress(data) if Path(path).suffix == ".gz" else data)


# --------------------------------------------------------------------------- report

def _cell(text: str | None, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", text or "").strip().replace("|", "\\|")
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _who(c: dict, limit: int = 3) -> str:
    names = c["attribution"]["names"]
    if not names:
        return "unknown"
    out = []
    for n in names[:limit]:
        kinds = "/".join(sorted(n["kinds"]))
        out.append(f"{n['name']} ({LABELS[n['label']]}: {kinds}; {n['sources']} of {c['records']})")
    return "; ".join(out) + (f"; +{len(names) - limit} more" if len(names) > limit else "")


def _date_text(m: dict) -> str:
    return f"{m['date']} ({m['date_kind']})" if m.get("date") else "no date"


def _table(clusters: list[dict], limit: int) -> list[str]:
    lines = ["| Cluster | Sites | Records | Words | Word for word | Readers skip | Whose words | Earliest | Text |",
             "|---|---:|---:|---:|---|---:|---|---|---|"]
    for c in clusters[:limit]:
        e = c["earliest"]
        lines.append(f"| `{c['id']}` | {c['n_sites']} | {c['records']} | {c['words']} | "
                     f"{'yes' if c['exact'] else 'near (min ' + format(c['similarity_min'], '.2f') + ')'} | "
                     f"{c['set_aside_from_reading']} | {_cell(_who(c), 120)} | "
                     f"{e['site']} {e['date'] or ''} | {_cell(c['text'], 110)} |")
    return lines


def _side_by_side(c: dict) -> list[str]:
    first = c["members"][0]
    other = next((m for m in c["members"][1:] if m["site"] != first["site"]), c["members"][-1])
    a, b = first["copies"][0], other["copies"][0]
    return ["| " + _cell(f"{first['site']} — {_date_text(first)}", 80) + " | "
            + _cell(f"{other['site']} — {_date_text(other)}", 80) + " |", "|---|---|",
            f"| {_cell(a['excerpt'], 420)} | {_cell(b['excerpt'], 420)} |"]


def _route_lines(c: dict, limit: int = 15) -> list[str]:
    lines = []
    for r in route(c)[:limit]:
        lines.append(f"  - {r['date'] or 'no date'} ({r['date_kind']}) — {r['site']}: {_cell(r['title'], 80)}"
                     f" `{r['source_id']}`")
    if len(c["members"]) > limit:
        lines.append(f"  - … {len(c['members']) - limit} more")
    return lines


def _cluster_block(c: dict, heading: str) -> list[str]:
    lines = [f"### {heading}", "",
             f"`{c['id']}`: {c['records']} sources on {c['n_sites']} sites, {c['words']} words, "
             f"{'word for word' if c['exact'] else 'near copies (lowest similarity ' + format(c['similarity_min'], '.2f') + ')'}; "
             f"hint: {HINTS[c['hint']]}; the readers skip it in {c['set_aside_from_reading']} of {c['records']}."
             + (f" Part of {', '.join('`' + p['id'] + '`' for p in c['part_of'][:3])}." if c["part_of"] else "")
             + (f" Holds {c['parts']} shorter shared texts." if c["parts"] else ""), "",
             f"- Whose words: {_who(c, 5)}"]
    for n in c["attribution"]["names"][:4]:
        statements = [a["statement"] for m in c["members"] for x in m["copies"] for a in x["attribution"]
                      if (a["entity_id"] or normalize_label(a["name"])) == (n["entity_id"] or normalize_label(n["name"]))]
        if statements:
            lines.append(f"  - {n['name']}: “{_cell(statements[0], 140)}”")
    if c["attribution"]["named_in_text"]:
        lines.append("- Named in the text (not authorship): " + ", ".join(
            f"{e['label']} ({e['sources']})" for e in c["attribution"]["named_in_text"][:6]))
    lines += ["- Route by date (earliest evidence, not proof of origin):"] + _route_lines(c, 10) + [""]
    lines += _side_by_side(c) + [""]
    return lines


def to_markdown(result: dict, conn: sqlite3.Connection | None = None, *, focus: list[str] = (),
                database: str = "", top: int = 40) -> str:
    counts, ex = result["counts"], result["exact_passages"]
    circ, furn = counts[CIRCULATION], counts[FURNITURE]
    clusters = result["clusters"]
    circulating = [c for c in clusters if c["kind"] == CIRCULATION]
    prose = [c for c in circulating if c["hint"] is None and not c["part_of"]]
    s = result["settings"]
    lines = [f"# Text reuse: quotation circulation ({result['generated'][:10]})", "",
             f"Software only, no model; the database ({database or 'archive'}) opened read-only. "
             f"Method and limits: `docs/REUSE.md`; code `archive/reuse.py`. Settings: runs of {s['shingle']} words, "
             f"one in {s['sample']} kept as an anchor, shared texts of at least {s['min_words']} words, "
             f"near copies sharing at least {s['min_similarity']:.0%} of their anchors.", "",
             "A **cluster** is one stretch of text carried by two or more sources. **Records** are member sources "
             "(copies of one source and sources merged into it count once): forty reproductions are forty records, "
             "and how many independent origins lie behind them stays unresolved. **Furniture**: every member on one "
             "site (the site repeating itself). **Circulation**: two or more sites. A shorter text inside a longer "
             "shared one (a quote from a reprinted report) is a cluster of its own, marked as a part of the longer one. "
             "**Readers skip** counts members whose shared text lies wholly in passages the matcher treats as page "
             "furniture (repeated word for word on 3+ sources), which the readers never see.", "",
             "## In numbers", "",
             f"- Compared: {counts['copies']:,} preserved copies, {counts['words']:,} words, "
             f"{counts['anchors']:,} anchors ({counts['shared_anchors']:,} carried by two or more sources); "
             f"{counts['linked_pairs']:,} linked pairs of copies, {counts['segments']:,} shared segments.",
             f"- **{counts['clusters']:,} clusters**: {circ['clusters']:,} circulation ({circ['records']:,} records), "
             f"{furn['clusters']:,} furniture ({furn['records']:,} records).",
             f"- Circulation: {circ['whole_texts']:,} whole shared texts and {circ['parts_of_longer']:,} parts of longer "
             f"ones; {circ['word_for_word']:,} word for word, the rest near copies. The readers skip "
             f"{circ['set_aside_from_reading']:,} entirely and {circ['partly_set_aside']:,} in some members "
             f"({circ['records_set_aside']:,} of {circ['records']:,} records).",
             "- Records per circulation cluster: " + ", ".join(
                 f"{'10+' if int(k) == 10 else k}: {v:,}" for k, v in circ["records_distribution"].items()) + ".",
             "- What the circulating texts look like (a software guess for reading this report, not a finding): "
             + ", ".join(f"{k} {v:,}" for k, v in sorted(circ["hints"].items(), key=lambda kv: -kv[1])) + ".",
             "- Whose words, circulation clusters: " + ", ".join(
                 f"{LABELS[k]} {v:,}" for k, v in sorted(circ["attribution"].items())) + ".",
             f"- Exact passage repeats (the matcher's rule): {ex['hashes_in_2_or_more_sources']:,} passage texts are "
             f"held by two or more sources ({ex['records']:,} records); {ex['furniture_hashes']:,} by three or more "
             f"(furniture, {ex['furniture_records']:,} records), and **{ex['furniture_hashes_on_2_or_more_sites']:,} of "
             f"those are on two or more sites** ({ex['furniture_records_on_2_or_more_sites']:,} records): circulating "
             f"text that the readers skip as furniture.",
             f"- So whole documents go unread: **{ex['sources_mostly_skipped']:,} sources** have at least half of their "
             f"text in such passages ({ex['characters_mostly_skipped']:,} characters), "
             f"{ex['sources_mostly_skipped_across_sites']:,} of them mostly in passages carried by other sites: a "
             f"report or article posted on three sites is set aside in all three. The largest are listed under "
             f"\"Set aside from reading\" below.", ""]
    lines += ["## Circulation: top clusters by number of sites", "",
              "### Prose (no hint; whole texts, not parts)", ""] + _table(prose, top) + [""]
    for key in ("references", "scripture", "template"):
        group = [c for c in circulating if c["hint"] == key and not c["part_of"]]
        lines += [f"### {HINTS[key].capitalize()} ({len(group):,} clusters; top 10)", ""] + _table(group, 10) + [""]
    stated = [c for c in prose if c["attribution"]["status"] == STATED]
    lines += [f"### Stated in the text ({len(stated):,} prose clusters; top {min(top, len(stated))})", ""]
    lines += _table(stated, top) + [""]
    lines += ["## Examples, side by side", "",
              "The earliest-dated member on the left, a member on another site on the right; the first "
              f"{EXCERPT} characters of each copy's shared text.", ""]
    shown = set()
    long_prose = [c for c in prose if c["words"] >= 60]
    picks = (long_prose[:4] + [c for c in stated if c["words"] >= 60][:4]
             + [c for c in long_prose if c["set_aside_from_reading"]][:2])
    for c in picks:
        if c["id"] in shown:
            continue
        shown.add(c["id"])
        lines += _cluster_block(c, _cell(c["text"], 70))
    for name in focus:
        lines += focus_section(result, conn, name) if conn is not None else []
    lines += ["## Set aside from reading: the largest sources", "",
              "Sources with at least half of their text in passages repeated word for word on three or more sources "
              "(the matcher's furniture rule, which the readers follow). Most are documents, not menus.", "",
              "| Source | Site | Title | Characters | Skipped | Of it on other sites |", "|---|---|---|---:|---:|---:|"]
    lines += [f"| `{m['source_id']}` | {m['site']} | {_cell(m['title'], 70)} | {m['characters']:,} | "
              f"{m['skipped_share']:.0%} | {m['across_sites_share']:.0%} |" for m in ex["mostly_skipped"][:25]]
    lines.append("")
    furniture_sites = Counter(next(iter(c["sites"])) for c in clusters if c["kind"] == FURNITURE)
    lines += ["## Furniture: sites repeating themselves", "",
              f"{furn['clusters']:,} clusters, {furn['records']:,} records; the sites with the most: "
              + ", ".join(f"{site} {n}" for site, n in furniture_sites.most_common(12)) + ". "
              f"Not all of it is menus and footers: {furn['clusters'] - furn['set_aside_from_reading']:,} furniture "
              f"clusters are read by the readers in at least one member (shorter than a passage, or not repeated on "
              f"three sources), and a site can repeat its own testimony or article on several pages.", ""]
    lines += limits_section(result)
    return "\n".join(lines) + "\n"


def focus_section(result: dict, conn: sqlite3.Connection, name: str) -> list[str]:
    found = carrying(result, conn, name)
    lines = [f"## Worked example: {name}", ""]
    if found["entities"]:
        lines.append("Registry: " + ", ".join(f"{e['label']} (`{e['id']}`, {e['kind']})" for e in found["entities"])
                     + ".")
    else:
        lines.append(f"Registry: **no entity** matches “{name}” (labels and variants searched), so the matcher "
                     f"never records it and no cluster can be linked to it by entity id. Below, names are matched "
                     f"as written in bylines and reader usages, and mentions by a full-text search "
                     f"({found['mention_passages']:,} passages hold the name).")
    if found["page_author"]:
        lines.append("Pages whose author (`source.author`, printed on the page) includes the name: "
                     + ", ".join(f"`{p['id']}` ({_cell(p['title'], 50)})" for p in found["page_author"]) + ".")
    lines += ["", f"**Texts attributed to {name}**: {len(found['attributed'])} clusters, {len(found['sources'])} "
              "sources. *In most members* means at least half of the member sources state it (or the readers read "
              "it so); *in a few* is often a page's own footer or byline next to a text it did not write.", ""]
    ordered = sorted(found["attributed"], key=lambda i: (not i["most"], -i["cluster"]["n_sites"],
                                                         -i["cluster"]["records"]))
    for item in ordered:
        c = item["cluster"]
        how = "; ".join(f"{LABELS[n['label']]}: {'/'.join(sorted(n['kinds']))} in {n['sources']} of {c['records']}"
                        for n in item["names"])
        lines.append(f"- {'in most members' if item['most'] else 'in a few'}: `{c['id']}` ({c['kind']}, "
                     f"{c['records']} sources, {c['n_sites']} sites, {c['words']} words; {how}): {_cell(c['text'], 110)}")
    if found["parts"]:
        lines += ["", f"Shorter texts inside them (not attributed themselves): {len(found['parts'])} clusters, "
                  + ", ".join(f"`{c['id']}` ({c['records']} sources)" for c in found["parts"][:10]) + "."]
    lines += ["", f"**Texts that name {name} without being attributed to them** ({len(found['named'])} clusters; "
              "a mention is not authorship):", ""]
    for item in sorted(found["named"], key=lambda i: (-i["cluster"]["n_sites"], -i["sources"]))[:15]:
        c = item["cluster"]
        lines.append(f"- `{c['id']}` ({c['kind']}, {c['records']} sources, {c['n_sites']} sites; named in "
                     f"{item['sources']}, by {item['how']}): {_cell(c['text'], 120)}")
    best = max(found["attributed"], key=lambda i: (i["most"], i["cluster"]["n_sites"], i["cluster"]["words"]),
               default=None)
    if best:
        lines += [""] + _cluster_block(best["cluster"], f"Route of the most widely carried: `{best['cluster']['id']}`")
    lines.append("")
    return lines


def limits_section(result: dict) -> list[str]:
    circ = result["counts"][CIRCULATION]
    unknown = circ["attribution"].get(UNKNOWN, 0)
    return ["## What the archive could not tell", "",
            "- **Origins.** Which copy is the original, and how many independent origins lie behind a cluster, is "
            "unresolved. The earliest member is the earliest *evidence* (a published date from page metadata, mostly "
            "'inferred', or a Wayback capture); many members have only the date they were fetched.",
            f"- **Whose words.** {unknown:,} of {circ['clusters']:,} circulation clusters have no stated author and no "
            "reader usage: most of the archive is not read yet, and the readers skip passages repeated on three or "
            "more sources. Bylines are found only in a few written forms (\"By …\", \"— …\", \"Author: …\", "
            "copyright and \"reprinted from\" lines) and only next to the shared text; a byline elsewhere on the "
            "page is not used. A page's author counts only when the shared text is most of that page.",
            "- **Names.** People and organisations missing from the registry are matched only as written; their "
            "variants and spellings are not joined.",
            f"- **Short and changed text.** Shared texts under {result['settings']['min_words']} words are not "
            "found; nor are translations, paraphrases or text broken by OCR and hyphenation across lines. A text "
            "with a long insertion or replaced paragraph shows as two clusters.",
            "- **Hints** (reference list, scripture, template) are software guesses from the text's shape, used only "
            "to group this report.",
            "- **Same publisher, several sites.** Sites are domains (channels on YouTube and Vimeo). One "
            "organisation's several domains count as several sites; fingerprints (`docs/FINGERPRINTS.md`) may "
            "join them, which this report does not do.", ""]
