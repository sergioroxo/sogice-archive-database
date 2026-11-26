"""Leads: what the archive holds about one person, organisation or site that is worth exploring next.

    .venv/bin/python scripts/leads.py "Frank Worthen"            # a name: registry entity or free text
    .venv/bin/python scripts/leads.py --entity ent_…             # a registry entity by id
    .venv/bin/python scripts/leads.py --site couragerc.org       # a site (host or URL)

Software only: no model, no network. The database is opened read-only (``?mode=ro``), so a model job
may keep writing to it. The report goes to ``data/reports/leads/<slug>.md`` (git-ignored: it quotes
sources). It brings together signals the archive already has, each from its own module:

1. texts by or about them and their routes (``archive/reuse.py``, the newest ``text-reuse-*.json.gz``);
2. documents named but not held ("adapted from …" lines, relations of type ``cites``);
3. sites that may share an owner or web manager (``archive/fingerprints.py``);
4. people and organisations named alongside them (usages, relations, passages, reuse clusters);
5. their words: lexicon terms in their texts (exact matches) and definitions (``definition`` table);
6. gaps: sources about them not preserved, not read, or skipped as page furniture.

Every lead carries source ids, a short verbatim quote, a date with its certainty, and the words "lead,
not a finding". Contact emails are used for matching and never printed. Method: ``docs/LEADS.md``.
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
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive import definitions, fingerprints, reconcile, reuse  # noqa: E402
from archive.config import ConfigError, load_models_config  # noqa: E402
from archive.match import NOT_COUNTED, furniture_hashes  # noqa: E402
from archive.read import SKIP_FLAGS  # noqa: E402
from archive.seeds import normalize_label  # noqa: E402

REPORTS = ROOT / "data" / "reports"
LEAD = "lead, not a finding"
EARLIEST = "earliest evidence, not proof of origin"
QUOTE_CHARS = 200
CONTEXT = 70                      # characters either side of a name when quoting where it stands
WINDOW = 300                      # characters either side of a name searched for "adapted from" lines
TAKEN_FROM = ("reprinted from", "source line")     # reuse statement kinds that say where a text comes from
DOCUMENT_KINDS = ("publication", "law")             # registry kinds that are documents
WHOLE = 1 << 30                   # a span covering a whole passage
LIMITS = {"texts": 25, "documents": 30, "sites": 20, "alongside": 30, "words": 40, "gaps": 40}
SECTIONS = (("texts", "1. Texts by or about them, and their routes"),
            ("documents", "2. Documents named but not held"),
            ("sites", "3. Sites that may share an owner or web manager"),
            ("alongside", "4. People and organisations named alongside them"),
            ("words", "5. Their words"),
            ("gaps", "6. Gaps: what the archive has not looked at"))
STRENGTH_MEANING = {"strong": "one legal or financial owner", "medium": "one web manager, possibly an agency",
                    "weak": "directories and articles list other groups' addresses"}
# How a source concerns the subject, strongest first (the gaps are listed in this order).
ATTRIBUTED, FEW, PAGE_AUTHOR = ("carries a text attributed to them", "carries a text attributed to them in a few copies",
                                "page author (printed on the page)")
CONCERNS = (ATTRIBUTED, PAGE_AUTHOR, "the readers' speaker", "on the site", "a copy on the site", FEW,
            "the readers' quoted party", "a relation names them", "carries a shared text naming them",
            "names them (registry match or full text)")
BY_THEM = (ATTRIBUTED, PAGE_AUTHOR)      # their own texts: a shared text most copies attribute to them, or their page
VERBATIM_KINDS = ("byline", "author line", "signature", "copyright")   # reuse statements that name an author as written
_NOT_TITLE = re.compile(r"copyright|©|\(c\)|\b(?:written|posted|edited|compiled|translated|published|reprinted|"
                        r"founded|led|started|directed|run|hosted|introduced|interviewed|photo|image)\b", re.I)
_SITE_LIKE = re.compile(r"^(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?$", re.I)
_EMAILISH = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}", re.I)
_TITLE_END = re.compile(r"\n|\.\s|\s\(|,|;|\bP\.?\s?O\.?\s?Box\b|\d{3,}")
_HOLDER = re.compile(r"\b(?:permission\s+of|courtesy\s+of)\b", re.I)


# --------------------------------------------------------------------------- small text helpers

def one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def trim(text, limit: int = QUOTE_CHARS) -> str:
    text = one_line(text)
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def md(text, limit: int | None = None) -> str:
    """Text for one Markdown line: spacing collapsed, trimmed, emails withheld."""
    return _EMAILISH.sub("[email withheld]", trim(text, limit) if limit else one_line(text))


def context(text: str, start: int, end: int, width: int = CONTEXT) -> str:
    """The words around text[start:end], verbatim (spacing collapsed), with … where cut."""
    s, e = max(0, start - width), min(len(text), end + width)
    return ("…" if s else "") + one_line(text[s:e]) + ("…" if e < len(text) else "")


def slug(text: str) -> str:
    folded = unicodedata.normalize("NFKD", normalize_label(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:80] or "leads"


def ids_text(ids, limit: int = 6) -> str:
    ids = sorted(set(ids))
    shown = ", ".join(f"`{i}`" for i in ids[:limit])
    return shown + (f" (+{len(ids) - limit} more)" if len(ids) > limit else "")


def chunks(items, size: int = 500):
    items = sorted(set(items))
    for i in range(0, len(items), size):
        yield items[i:i + size]


def marks(n: int) -> str:
    return ",".join("?" * n)


def parse_taken_from(statement: str, name: str, tail: str) -> dict:
    """What a "reprinted from" or "source" line names. ``statement`` runs from the verb to the end of the
    name reuse found ("adapted from Out of Egypt"); ``tail`` is the text right after it. The title runs on
    to " by ", a bracket, a comma or the end of the sentence ("Out of Egypt: Leaving Lesbianism Behind");
    the author follows " by ". "Used by permission of X" and "courtesy of X" name a holder, not a document."""
    holder = bool(_HOLDER.search(statement))
    by = re.search(r"\s+by\s+", tail[:120])
    cut = _TITLE_END.search(tail)
    ends = [m.start() for m in (by, cut) if m] + [min(len(tail), 100)]
    title = (name + tail[:min(ends)]).strip(" :;,.")
    author = None
    if by and not holder and (cut is None or by.start() <= cut.start()):
        raw = re.split(r"[,;(\n]", tail[by.end():by.end() + 80])[0]
        author = reuse.clean_stated_name(raw)
    end = (tail.find(author, by.end()) + len(author)) if author else min(ends)
    return {"title": name if holder else title, "author": author, "holder": holder,
            "quote": one_line((statement + tail[:end])[:240])}


def line_kind(statement: str) -> str:
    """How a "reprinted from" line is described: “an ‘adapted …’ line”."""
    verb = statement.split()[0].lower().rstrip(":")
    return f"{'an' if verb[0] in 'aeio' else 'a'} “{verb} …” line"


def title_before(text: str, start: int) -> str | None:
    """A title printed right before "by <name>" (the name starting at ``start``): "First Steps Out of
    Homosexuality by Frank Worthen" gives "First Steps Out of Homosexuality". The title runs back to a line
    break, a bullet, a quotation mark or the end of the previous sentence; every word of four letters or
    more must be capitalised, so "Love In Action was founded by …" and copyright lines are not titles."""
    head = text[max(0, start - 200):start]
    m = re.search(r",?\s*\bby\s+$", head, re.I)
    if not m:
        return None
    before = head[:m.start()].rstrip()
    if before.endswith("."):          # "… Marin County, Calif., by …": a sentence or an abbreviation, not a title
        return None
    cut = max(before.rfind(ch) for ch in "\n•|“”\"«»\t")
    sentence = max((x.end() for x in re.finditer(r"[.!?]\s", before[:-1])), default=0)
    title = before[max(cut + 1, sentence):].strip(" :;,.-–—'’")
    title = re.sub(r"^(?:[o*·\-–]|\d{1,3}[.)])\s+", "", title)       # a list bullet or number
    words = re.findall(r"[^\W\d_][\w'’-]*", title)
    long_words = [w for w in words if len(w) >= 4]
    if len(words) < 2 or len(title) > 150 or not long_words or any(not w[0].isupper() for w in long_words) \
            or _NOT_TITLE.search(title) or re.search(r"\sby\s", title, re.I):
        return None
    return title


# --------------------------------------------------------------------------- the lead record

@dataclass
class Lead:
    section: str
    title: str
    why: str
    sources: list
    quote: str | None                 # verbatim; None when there is none to give
    quote_source: str | None
    date: str | None
    date_kind: str
    rank: tuple = ()
    lines: list = field(default_factory=list)
    no_quote: str = "no text held"   # said instead of a quote when there is none
    earliest: bool = False           # the date is the earliest evidence of a shared text

    def date_text(self) -> str:
        if not self.date:
            return "no date" if self.date_kind in ("", "no date") else f"no date ({self.date_kind})"
        return f"{self.date} ({self.date_kind}" + (f"; {EARLIEST})" if self.earliest else ")")


# --------------------------------------------------------------------------- the archive's sources

class Catalogue:
    """Every source with its keeper, site, title and earliest evidence date (as ``reuse.member_date`` gives it)."""

    def __init__(self, conn: sqlite3.Connection):
        self.info: dict[str, reuse.SourceInfo] = {}
        self.merged: dict[str, str | None] = {}
        self.archive_url: dict[str, str | None] = {}
        for r in conn.execute("SELECT id, url, title, publisher, author, published_date, published_date_certainty,"
                              " merged_into, archive_url FROM source"):
            info = reuse.SourceInfo(r["id"], r["url"], r["title"], r["publisher"], r["author"], r["published_date"],
                                    r["published_date_certainty"])
            info.site = reuse.source_site(r["url"], r["publisher"], r["id"])
            self.info[r["id"]] = info
            self.merged[r["id"]] = r["merged_into"]
            self.archive_url[r["id"]] = r["archive_url"]
        self.children: dict[str, list[str]] = defaultdict(list)
        for sid in self.info:
            if self.keeper(sid) != sid:
                self.children[self.keeper(sid)].append(sid)
        with_text = {r[0] for r in conn.execute("SELECT DISTINCT version_id FROM passage")}
        self.copies: dict[str, list[reuse.Copy]] = defaultdict(list)    # keeper -> every copy (for dates)
        self.readable: dict[str, list[str]] = defaultdict(list)         # keeper -> versions with usable text
        self.flags: dict[str, set] = defaultdict(set)
        for r in conn.execute("SELECT id, source_id, acquisition_route, captured_at, quality_flags, text_sha256"
                              " FROM source_version ORDER BY id"):
            if r["source_id"] not in self.info:
                continue
            k = self.keeper(r["source_id"])
            flags = set(json.loads(r["quality_flags"] or "[]"))
            self.copies[k].append(reuse.Copy(0, r["id"], r["source_id"], k, self.info[k].site,
                                             r["acquisition_route"], r["captured_at"], r["text_sha256"]))
            self.flags[k] |= flags
            if r["id"] in with_text and not flags & SKIP_FLAGS:
                self.readable[k].append(r["id"])
        self._dates: dict[str, tuple] = {}

    def keeper(self, sid: str) -> str:
        return reuse._keeper_of(self.merged, sid)

    def site(self, sid: str) -> str:
        return self.info[self.keeper(sid)].site if sid in self.info else "?"

    def title(self, sid: str) -> str:
        info = self.info.get(self.keeper(sid)) if sid in self.info else None
        return (info.title or info.url or sid) if info else sid

    def date(self, sid: str) -> tuple[str | None, str]:
        """The earliest date the archive can show for the source, and what kind of date it is."""
        k = self.keeper(sid) if sid in self.info else sid
        if k not in self._dates:
            self._dates[k] = (reuse.member_date(self.copies.get(k, []), [self.info[k]] +
                                                [self.info[c] for c in self.children[k]])
                              if k in self.info else (None, "no date"))
        return self._dates[k]

    def earliest(self, source_ids) -> tuple[str | None, str]:
        return min((self.date(s) for s in source_ids), key=lambda d: d[0] or "9999", default=(None, "no date"))

    def has_wayback(self, sid: str) -> bool:
        k = self.keeper(sid)
        return bool(self.archive_url.get(k)) or any(c.route == "wayback" for c in self.copies.get(k, []))

    def titles(self) -> list[tuple[str, str]]:
        return [(sid, normalize_label(i.title)) for sid, i in self.info.items()
                if i.title and not self.merged.get(sid)]


def passage_rows(conn: sqlite3.Connection, cat: Catalogue, passage_ids) -> dict[str, dict]:
    """passage id -> its version, keeper source, text hash and text."""
    out = {}
    for chunk in chunks(passage_ids):
        for r in conn.execute(f"""SELECT p.id, p.version_id, v.source_id, p.text_sha256, p.text FROM passage p
                                  JOIN source_version v ON v.id = p.version_id WHERE p.id IN ({marks(len(chunk))})""",
                              chunk):
            if r["source_id"] in cat.info:
                out[r["id"]] = {"version_id": r["version_id"], "source_id": cat.keeper(r["source_id"]),
                                "sha": r["text_sha256"], "text": r["text"]}
    return out


def source_passages(conn: sqlite3.Connection, cat: Catalogue, source_ids) -> list[str]:
    versions = [v for s in source_ids for v in cat.readable.get(s, [])]
    out = []
    for chunk in chunks(versions):
        out += [r[0] for r in conn.execute(f"SELECT id FROM passage WHERE version_id IN ({marks(len(chunk))})", chunk)]
    return out


# --------------------------------------------------------------------------- who or what the leads are about

@dataclass
class Subject:
    query: str
    kind: str                         # "name" or "site"
    label: str
    entity_ids: set = field(default_factory=set)
    variants: set = field(default_factory=set)     # normalised names
    site: str | None = None
    how: str = ""

    def names(self, text: str | None) -> bool:
        """Whether a name as written (a speaker, a relation end, a byline) is one of the subject's names: the
        same name, or a longer one holding a name of two or more words ("Frank Worthen, director of …")."""
        n = normalize_label(text or "")
        return bool(n) and any(v == n or (" " in v and re.search(rf"(?<!\w){re.escape(v)}(?!\w)", n))
                               for v in self.variants)

    def names_in(self, text: str | None) -> bool:
        """Whether a name of two or more words stands anywhere in a longer text (a line, a statement)."""
        n = normalize_label(text or "")
        return any(" " in v and re.search(rf"(?<!\w){re.escape(v)}(?!\w)", n) for v in self.variants)

    def is_me(self, entity_id: str | None, label: str | None) -> bool:
        return bool(entity_id and entity_id in self.entity_ids) or self.names(label)


def resolve(conn: sqlite3.Connection, query: str, *, site: bool = False, entity: str | None = None,
            registry: reuse.Registry | None = None) -> Subject:
    """A registry entity (by id, by exact name or variant, else names containing the query), a free-text
    name, or a site (anything that looks like a host or URL, or ``site=True``)."""
    query = query.strip()
    registry = registry or reuse.Registry(conn)
    if entity:
        if entity not in registry.labels:
            raise SystemExit(f"no registry entity {entity} (or it is rejected or superseded)")
        ids, how, query = {entity}, f"registry entity `{entity}`", registry.labels[entity]
    elif site or (_SITE_LIKE.match(query) and " " not in query):
        host = fingerprints.site_of(query if "://" in query else f"https://{query}")
        return Subject(query, "site", host, site=host,
                       how=f"site `{host}` (registrable domain; a hosting platform's full host name)")
    else:
        exact = registry.by_name.get(normalize_label(query), set())
        ids = set(exact) or set(registry.search(query))
        how = ("registry: exact name or variant" if exact else "registry: names containing the query" if ids
               else "not in the registry: matched as written")
    variants = {normalize_label(query)} | {n for n, e in registry.by_name.items() if e & ids}
    label = registry.labels[min(ids)] if len(ids) == 1 else query
    return Subject(query, "name", label, ids, {v for v in variants if v}, how=how)


def whole(cluster: dict) -> bool:
    """A shared text that is not, in most of its copies, a part of a longer shared text."""
    return not any(p["copies"] * 2 >= cluster["copies"] for p in cluster["part_of"])


def tier(review_state: str | None, confidence: str | None) -> str:
    if review_state == "confirmed":
        return "confirmed"
    if review_state == "disputed" or confidence == "readers_disagree":
        return "disputed"
    if confidence == "two_readers_agree":
        return "both readers"
    return "one reader, held until reviewed"


# --------------------------------------------------------------------------- gathering

class Leads:
    def __init__(self, conn: sqlite3.Connection, subject: Subject, result: dict | None, *,
                 readers: list[str] | None = None, cat: Catalogue | None = None):
        conn.row_factory = sqlite3.Row
        self.conn = conn
        self.s = subject
        self.result = result
        self.readers = list(readers or [])
        self.cat = cat or Catalogue(conn)
        self.registry = reuse.Registry(conn)
        self.furniture = furniture_hashes(conn)
        self.sections: dict[str, list[Lead]] = {k: [] for k, _ in SECTIONS}
        self.notes: dict[str, list[str]] = defaultdict(list)
        self.sources: dict[str, Counter] = defaultdict(Counter)      # source -> how it concerns the subject
        self.mention_spans: dict[str, list[tuple[int, int]]] = {}     # passage -> where the name is written
        self.mention_rows: dict[str, dict] = {}
        self.text_spans: dict[str, list[tuple[int, int, str]]] = defaultdict(list)   # passage -> their texts
        self.statements: list[dict] = []                             # readers' usages: their words or quoting them
        self.carried: dict | None = None
        self.clusters: list[dict] = []                               # reuse clusters about them or on the site
        self.most: set[str] = set()                                  # clusters most copies attribute to them
        self.relations: list[dict] = []
        self.self_names: set[str] = set()                            # what the site calls itself (normalised)
        self.chars: dict[str, int] = {}                              # characters of text per source

    def by_them(self, source_id: str) -> bool:
        return any(k in BY_THEM for k in self.sources.get(source_id, ()))

    def is_own_name(self, label: str | None) -> bool:
        """Whether a name is the site's own (its site name, structured-data name or copyright holder)."""
        n = normalize_label(label or "").rstrip(".")
        return len(n) >= 5 and any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", own) or
                                   re.search(rf"(?<!\w){re.escape(own)}(?!\w)", n) for own in self.self_names)

    # ---- which sources concern the subject
    def gather(self) -> None:
        if self.s.kind == "site":
            self._gather_site()
        else:
            self._gather_name()

    def _gather_site(self) -> None:
        for sid, info in self.cat.info.items():
            k = self.cat.keeper(sid)
            if info.site == self.s.site:
                self.sources[k]["on the site" if k == sid else "a copy on the site"] += 1
        if self.result:
            self.clusters = [c for c in self.result["clusters"]
                             if c["kind"] == reuse.CIRCULATION and self.s.site in c["sites"]]
        for pid in source_passages(self.conn, self.cat, self.sources):
            self.text_spans[pid].append((0, WHOLE, "the site's page"))
        self.relations = self._relations(lambda r: self.cat.keeper(r["attributed_source_id"]) in self.sources)
        self.self_names = {normalize_label(r[0]).rstrip(".") for r in self.conn.execute(
            "SELECT DISTINCT value FROM fingerprint WHERE site = ? AND kind IN ('site_name', 'structured_name', "
            "'copyright')", (self.s.site,))} - {""}

    def _gather_name(self) -> None:
        if self.result:
            self.carried = reuse.carrying(self.result, self.conn, self.s.query)
            for item in self.carried["attributed"]:
                for m in item["cluster"]["members"]:
                    self.sources[m["source_id"]][ATTRIBUTED if item["most"] else FEW] += 1
                    if not item["most"]:     # a few copies only: often a footer next to a text it did not write
                        continue
                    for x in m["copies"]:
                        for p in x["passages"]:
                            self.text_spans[p["passage_id"]].append((p["char_start"], p["char_end"], "text attributed"))
            for item in self.carried["named"]:
                for m in item["cluster"]["members"]:
                    self.sources[m["source_id"]]["carries a shared text naming them"] += 1
            self.clusters = [i["cluster"] for i in self.carried["attributed"] + self.carried["named"]]
            self.most = {i["cluster"]["id"] for i in self.carried["attributed"] if i["most"]}
        for r in self.conn.execute("SELECT id, author FROM source WHERE author IS NOT NULL AND merged_into IS NULL"):
            if any(self.s.names(a) for a in r["author"].split(";")):
                self.sources[r["id"]][PAGE_AUTHOR] += 1
                for pid in source_passages(self.conn, self.cat, [r["id"]]):
                    self.text_spans[pid].append((0, WHOLE, "page author"))
        for r in self.conn.execute("""SELECT id, passage_id, char_start, char_end, quote, speaker, speaker_entity_id,
                                             quoted_party, quoted_party_entity_id, intermediary, intermediary_entity_id,
                                             stance FROM usage
                                      WHERE found_by = 'model' AND passage_id IS NOT NULL
                                        AND review_state NOT IN ('rejected', 'superseded')"""):
            role = ("speaker" if self.s.is_me(r["speaker_entity_id"], r["speaker"]) else
                    "quoted party" if self.s.is_me(r["quoted_party_entity_id"], r["quoted_party"]) else None)
            if role:
                self.statements.append({**dict(r), "role": role})
        rows = passage_rows(self.conn, self.cat, [u["passage_id"] for u in self.statements])
        for u in self.statements:
            p = rows.get(u["passage_id"])
            u["source_id"] = p["source_id"] if p else None
            if p:
                self.sources[p["source_id"]][f"the readers' {u['role']}"] += 1
                if u["role"] == "speaker":
                    self.text_spans[u["passage_id"]].append((u["char_start"], u["char_end"], "their statement"))
        self.mention_spans = {k: list(v) for k, v in reuse.mentions(self.conn, self.s.query).items()}
        for chunk in chunks(self.s.entity_ids):
            for r in self.conn.execute(f"""SELECT passage_id, char_start, char_end FROM usage
                                           WHERE found_by = 'exact_match' AND passage_id IS NOT NULL
                                             AND review_state NOT IN ('rejected', 'superseded')
                                             AND entity_id IN ({marks(len(chunk))})""", chunk):
                spans = self.mention_spans.setdefault(r["passage_id"], [])
                if (r["char_start"], r["char_end"]) not in spans:
                    spans.append((r["char_start"], r["char_end"]))
        self.mention_rows = passage_rows(self.conn, self.cat, self.mention_spans)
        for p in self.mention_rows.values():
            self.sources[p["source_id"]][CONCERNS[-1]] += 1
        self.relations = self._relations(lambda r: self.s.is_me(r["subject_entity_id"], r["subject_label"])
                                         or self.s.is_me(r["object_entity_id"], r["object_label"])
                                         or self.by_them(self.cat.keeper(r["attributed_source_id"])))
        for r in self.relations:
            if r["subject_me"] or r["object_me"]:
                self.sources[r["source_id"]]["a relation names them"] += 1

    def _relations(self, keep) -> list[dict]:
        """Standing relations ``keep`` accepts, each with its source (keeper), tier and evidence quote."""
        tiers = {r[0]: r[1] for r in self.conn.execute(
            "SELECT target_id, confidence FROM assessment WHERE target_table = 'relation' AND current = 1")}
        out = []
        for r in self.conn.execute("SELECT * FROM relation WHERE review_state NOT IN ('rejected', 'superseded')"):
            if r["attributed_source_id"] not in self.cat.info or not keep(r):
                continue
            d = dict(r)
            d["source_id"] = self.cat.keeper(r["attributed_source_id"])
            d["subject_me"] = self.s.kind == "name" and self.s.is_me(r["subject_entity_id"], r["subject_label"])
            d["object_me"] = self.s.kind == "name" and self.s.is_me(r["object_entity_id"], r["object_label"])
            d["tier"] = tier(r["review_state"], tiers.get(r["id"]))
            out.append(d)
        quotes = {}
        for chunk in chunks([r["id"] for r in out]):
            for q in self.conn.execute(f"""SELECT ru.relation_id, u.quote FROM relation_usage ru JOIN usage u
                                           ON u.id = ru.usage_id WHERE ru.relation_id IN ({marks(len(chunk))})
                                           ORDER BY ru.role = 'evidence' DESC""", chunk):
                quotes.setdefault(q["relation_id"], q["quote"])
        for r in out:
            r["quote"] = quotes.get(r["id"])
        return out

    # ---- 1. texts and routes
    def texts(self) -> None:
        if not self.result:
            self.notes["texts"].append("No text-reuse result: run `scripts/text_reuse.py build` first.")
            return
        if self.s.kind == "site":
            self._site_texts()
            return
        for item in self.carried["attributed"]:
            c, hits = item["cluster"], item["names"]
            keys = {n["entity_id"] or normalize_label(n["name"]) for n in hits}
            stated = next(((a["statement"], m["source_id"]) for m in c["members"] for x in m["copies"]
                           for a in x["attribution"] if a["label"] == reuse.STATED and a["kind"] in VERBATIM_KINDS
                           and (a["entity_id"] or normalize_label(a["name"])) in keys), None)
            how = "; ".join(f"{reuse.LABELS[n['label']]}: {'/'.join(sorted(n['kinds']))} in {n['sources']} of "
                            f"{c['records']} sources" for n in hits)
            first = c["members"][0]
            self.sections["texts"].append(Lead(
                "texts", f"{md(first['title'] or first['site'], 70)}: a text attributed to them, on {c['records']} "
                         f"sources and {c['n_sites']} site{'s' if c['n_sites'] != 1 else ''}",
                ("In most copies" if item["most"] else "In a few copies only (often a page footer next to a text "
                                                       "it did not write)")
                + f" ({how}). Hint: {reuse.HINTS[c['hint']]}; {c['words']} words; cluster `{c['id']}`."
                + (f" As written in `{stated[1]}`: “{trim(stated[0], 120)}”." if stated else ""),
                [m["source_id"] for m in c["members"]], first["copies"][0]["excerpt"], first["source_id"],
                first["date"], first["date_kind"], (2 if item["most"] else 1, c["hint"] is None, whole(c),
                                                    c["n_sites"], c["records"]), self._route(c), earliest=True))
        for item in self.carried["named"]:
            c = item["cluster"]
            first = c["members"][0]
            where = self._mention_in(c)
            self.sections["texts"].append(Lead(
                "texts", f"{md(first['title'] or first['site'], 70)}: a shared text that names them (not authorship), "
                         f"on {c['records']} sources and {c['n_sites']} site{'s' if c['n_sites'] != 1 else ''}",
                f"Named in {item['sources']} of its members, by {item['how']}. Whose words: {reuse._who(c, 2)}. "
                f"Hint: {reuse.HINTS[c['hint']]}; cluster `{c['id']}`.",
                [m["source_id"] for m in c["members"]], where[0] if where else first["copies"][0]["excerpt"],
                where[1] if where else first["source_id"], first["date"], first["date_kind"],
                (0, c["hint"] is None, whole(c), c["n_sites"], c["records"]), self._route(c, 6),
                earliest=True))
        if self.carried["parts"]:
            self.notes["texts"].append(f"{len(self.carried['parts'])} shorter shared texts lie inside the attributed "
                                       "ones: " + ", ".join(f"`{c['id']}`" for c in self.carried["parts"][:8]) + ".")

    def _mention_in(self, c: dict) -> tuple[str, str] | None:
        """Where a shared text names the subject, in context, with the member source."""
        for m in c["members"]:
            for x in m["copies"]:
                for p in x["passages"]:
                    row = self.mention_rows.get(p["passage_id"])
                    for s, e in self.mention_spans.get(p["passage_id"], []):
                        if row and p["char_start"] <= s and e <= p["char_end"]:
                            return context(row["text"], s, e), m["source_id"]
        return None

    def _route(self, c: dict, limit: int = 10) -> list[str]:
        lines = [f"Route by date ({EARLIEST}):"]
        for r in reuse.route(c)[:limit]:
            mark = " ← this site" if self.s.kind == "site" and r["site"] == self.s.site else ""
            lines.append(f"  - {r['date'] or 'no date'} ({r['date_kind']}) — {r['site']}: {md(r['title'], 70)} "
                         f"`{r['source_id']}`{mark}")
        if len(c["members"]) > limit:
            lines.append(f"  - … {len(c['members']) - limit} more")
        return lines

    def _site_texts(self) -> None:
        site = self.s.site
        first_here = own_words = 0
        for c in self.clusters:
            here = [m for m in c["members"] if m["site"] == site]
            there = [m for m in c["members"] if m["site"] != site]
            d_here = min((m["date"] for m in here if m["date"]), default=None)
            d_there = min((m["date"] for m in there if m["date"]), default=None)
            earliest_here = bool(d_here and d_there and d_here < d_there)
            if earliest_here:
                order = f"the site's copy is the earliest evidence ({d_here}); other sites follow from {d_there}"
                first_here += 1
            elif d_here and d_there:
                other = next(m for m in there if m["date"] == d_there)
                order = (f"earlier evidence elsewhere: {other['site']} {d_there} ({other['date_kind']}); "
                         f"this site from {d_here}")
            else:
                order = "order unknown: undated members"
            own = any(n["label"] == reuse.STATED and self.is_own_name(n["name"]) for n in c["attribution"]["names"])
            own_words += own
            mine = here[0]
            excerpt = mine["copies"][0]["excerpt"]
            self.sections["texts"].append(Lead(
                "texts", f"“{md(excerpt, 60)}”: shared with {c['n_sites'] - 1} other "
                         f"site{'s' if c['n_sites'] > 2 else ''} ({c['records']} sources)",
                f"{order[0].upper() + order[1:]}. Whose words: {reuse._who(c, 2)}"
                + (" (the site's own name)" if own else "") + f". Hint: {reuse.HINTS[c['hint']]}; {c['words']} words; "
                f"cluster `{c['id']}`" + (f"; part of `{c['part_of'][0]['id']}`" if c["part_of"] else "") + ".",
                [m["source_id"] for m in c["members"]], excerpt, mine["source_id"],
                c["members"][0]["date"], c["members"][0]["date_kind"],
                (c["hint"] is None and whole(c), c["n_sites"] + 5 * (own or earliest_here), c["words"]),
                self._route(c, 8), earliest=True))
        if self.clusters:
            hints = Counter(reuse.HINTS[c["hint"]] for c in self.clusters)
            self.notes["texts"].append(
                f"{len(self.clusters)} texts shared with other sites ({', '.join(f'{k} {n}' for k, n in hints.most_common())}); "
                f"the site's copy is the earliest evidence for {first_here} of them, and {own_words} state the site's "
                f"own name ({', '.join(sorted(self.self_names)) or 'none known'}) as author or rights holder.")

    # ---- 2. documents named but not held
    def documents(self) -> None:
        docs: dict[str, dict] = {}
        holders: dict[str, dict] = {}
        seen: set = set()

        def add(parsed: dict, how: str, sid: str, at) -> None:
            if at in seen:
                return
            seen.add(at)
            name = parsed["title"]
            key = normalize_label(name)
            entity = self.registry.resolve(name)
            kind = self.registry.kinds.get(entity) if entity else None
            if len(key) < 4 or (not parsed["holder"] and kind in ("person", "event")):
                return
            target = holders if parsed["holder"] else docs
            d = target.setdefault(key, {"name": name, "authors": Counter(), "how": Counter(), "sources": set(),
                                        "quote": parsed["quote"], "quote_source": sid, "kind": kind, "by_them": False})
            if parsed["author"]:
                d["authors"][parsed["author"]] += 1
            d["by_them"] = d["by_them"] or bool(parsed.get("by_them"))
            d["how"][how] += 1
            d["sources"].add(sid)

        def from_attribution(a: dict, sid: str, *, only_if_named: bool) -> None:
            text = self._passage_text(a["passage_id"])
            if text is None or a["char_end"] is None:
                return
            parsed = parse_taken_from(a["statement"], a["name"], text[a["char_end"]:a["char_end"] + 200])
            if only_if_named and not self.s.names_in(parsed["quote"]):
                return
            add(parsed, line_kind(a["statement"]), sid, (a["passage_id"], a["char_start"]))

        mine_ids = {c["id"] for c in self.clusters}
        for c in self.result["clusters"] if self.result else []:
            mine = c["id"] in mine_ids
            if self.s.kind == "site" and not mine:
                continue
            for m in c["members"]:
                for x in m["copies"]:
                    # a copy of their own text, a copy naming them, or (for a site) any copy of a text it shares;
                    # elsewhere, only a line that itself names them ("adapted from … by Frank Worthen")
                    relevant = mine and (self.s.kind == "site" or c["id"] in self.most or self._copy_concerns(x))
                    for a in x["attribution"]:
                        if a["kind"] in TAKEN_FROM and a["passage_id"]:
                            from_attribution(a, m["source_id"], only_if_named=not relevant)
        self._scan_taken_from(add)
        if self.s.kind == "name":
            for pid, p in self.mention_rows.items():
                for s, e in self.mention_spans.get(pid, []):
                    title = title_before(p["text"], s)
                    if title:
                        quote = one_line(p["text"][p["text"].rfind(title, max(0, s - 220), s):e])
                        add({"title": title, "author": self.s.label, "holder": False, "quote": quote, "by_them": True},
                            "a “… by them” title", p["source_id"], (pid, s))
        for r in self.relations:
            end = "object" if r["type"] == "cites" else "subject" if r["type"] in ("authored_by", "published_by") \
                else None
            if end is None:
                continue
            kind = self.registry.kinds.get(r[f"{end}_entity_id"]) if r[f"{end}_entity_id"] else None
            if kind and kind not in DOCUMENT_KINDS:
                continue
            theirs = r["object_me"] if end == "subject" else r["subject_me"]
            if self.s.kind == "name" and not theirs and not self.by_them(r["source_id"]):
                continue
            key = normalize_label(r[f"{end}_label"])
            d = docs.setdefault(key, {"name": r[f"{end}_label"], "authors": Counter(), "how": Counter(),
                                      "sources": set(), "quote": r["quote"], "quote_source": r["source_id"],
                                      "kind": kind, "by_them": False})
            if r["type"] != "cites":
                d["authors"][r["object_label"]] += 1
                d["by_them"] = d["by_them"] or bool(r["object_me"])
            d["how"][f"relation: {r['subject_label']} {r['type']} {r['object_label']} ({r['tier']})"] += 1
            d["sources"].add(r["source_id"])
            if not d["quote"]:
                d["quote"], d["quote_source"] = r["quote"], r["source_id"]
        titles = self.cat.titles()
        held = 0
        for key, d in docs.items():
            if any(t == key or (len(key) >= 10 and key in t) for _, t in titles):
                held += 1
                continue
            authors = ", ".join(a for a, _ in d["authors"].most_common(2))
            self.sections["documents"].append(Lead(
                "documents", f"“{md(d['name'], 90)}”" + (f" by {md(authors, 60)}" if authors else "")
                + (f" ({d['kind']})" if d["kind"] else ""),
                "Named in " + "; ".join(f"{h} ×{n}" for h, n in d["how"].most_common(3)) + ". No source in the "
                "archive has this title: a document to find.",
                sorted(d["sources"]), d["quote"], d["quote_source"], *self.cat.earliest(d["sources"]),
                (1, d["by_them"], len(d["sources"]), bool(authors))))
        for key, d in sorted(holders.items(), key=lambda kv: (-len(kv[1]["sources"]), kv[0]))[:12]:
            self.sections["documents"].append(Lead(
                "documents", f"Permission holder named: {md(d['name'], 80)}",
                "Named in " + "; ".join(f"{h} ×{n}" for h, n in d["how"].most_common(2)) + ": a text is used by "
                "their permission, so the original may be found, or asked for, there.",
                sorted(d["sources"]), d["quote"], d["quote_source"], *self.cat.earliest(d["sources"]),
                (0, False, len(d["sources"]), False)))
        if held:
            self.notes["documents"].append(f"{held} more named document{'s are' if held != 1 else ' is'} left out: a "
                                           "source in the archive has that title, or one containing it.")

    def _copy_concerns(self, copy: dict) -> bool:
        """Whether a cluster copy is attributed to the subject, or names them, in its own words."""
        if any(a["label"] == reuse.STATED and self.s.is_me(a["entity_id"], a["name"]) for a in copy["attribution"]):
            return True
        return any(p["char_start"] <= s and e <= p["char_end"] for p in copy["passages"]
                   for s, e in self.mention_spans.get(p["passage_id"], []))

    def _scan_taken_from(self, add) -> None:
        """'Reprinted from', 'adapted from' and 'source:' lines anywhere in the site's pages, or near the name
        (WINDOW characters) where a text names them."""
        kinds = [pattern for kind, _, pattern in reuse._STATEMENTS if kind in TAKEN_FROM]
        rows = passage_rows(self.conn, self.cat, self.text_spans if self.s.kind == "site" else self.mention_spans)
        for pid, p in rows.items():
            text = p["text"]
            windows = ([(0, len(text))] if self.s.kind == "site" else
                       [(max(0, s - WINDOW), min(len(text), e + WINDOW)) for s, e in self.mention_spans.get(pid, [])])
            for lo, hi in windows:
                for pattern in kinds:
                    for m in pattern.finditer(text, lo, hi):
                        name = reuse.clean_stated_name(m.group("name"))
                        if not name:
                            continue
                        end = m.start("name") + len(name)
                        parsed = parse_taken_from(text[m.start():end], name, text[end:end + 200])
                        if self.s.kind == "name" and not (self.s.names_in(parsed["quote"]) or self.by_them(p["source_id"])):
                            continue
                        add(parsed, line_kind(text[m.start():end]), p["source_id"], (pid, m.start("name")))

    def _passage_text(self, pid: str) -> str | None:
        r = self.conn.execute("SELECT text FROM passage WHERE id = ?", (pid,)).fetchone()
        return r[0] if r else None

    # ---- 3. sites that may share an owner or web manager
    def sites(self) -> None:
        if self.s.kind == "site":
            targets = {self.s.site}
        else:
            targets = {self.cat.site(sid) for sid in self.sources if self.by_them(sid)}
        targets = {t for t in targets if not fingerprints.is_platform(t) and not t.startswith("(no address)")}
        if not targets:
            self.notes["sites"].append("No site carries their texts, so there is no page code to compare.")
            return
        found = [c for c in fingerprints.clusters(self.conn) if targets & {e["site"] for e in c["sites"]}]
        emails = defaultdict(list)          # one lead per set of sites: directories list many addresses at once
        for c in found:
            if c["kind"] == "email":
                emails[frozenset(e["site"] for e in c["sites"])].append(c)
            else:
                self._site_lead([c], targets)
        for group in emails.values():
            self._site_lead(group, targets)
        if not found:
            self.notes["sites"].append(f"No identifier in the page code of {', '.join(sorted(targets)[:8])} is "
                                       "shared with another site.")
        if self.s.kind == "site" and self.clusters:
            shared = Counter(site for c in self.clusters for site in c["sites"] if site != self.s.site)
            prose = Counter(site for c in self.clusters if c["hint"] is None for site in c["sites"] if site != self.s.site)
            self.notes["sites"].append(
                "Not a fingerprint, for comparison: the sites sharing the most texts with it (reuse clusters; prose "
                "in brackets): " + ", ".join(f"{s} {n} ({prose[s]})" for s, n in shared.most_common(10))
                + ". An older or sister domain of the same organisation often shows here.")

    def _site_lead(self, group: list[dict], targets: set[str]) -> None:
        """One lead for identifiers of one kind shared by the same sites (one identifier, or a set of emails)."""
        c = group[0]
        email = c["kind"] == "email"
        merged: dict[str, dict] = {}
        for g in group:
            for e in g["sites"]:
                m = merged.setdefault(e["site"], {"site": e["site"], "name": e["name"], "pages": 0, "years": set(),
                                                  "places": set(), "shown_only": True, "source_id": e["source_id"],
                                                  "snippet": e["snippets"][0] if e["snippets"] else ""})
                m["pages"] = max(m["pages"], e["pages"])
                m["years"] |= set(re.findall(r"\d{4}", e["years"] or ""))
                m["places"] |= set(e["places"])
                m["shown_only"] = m["shown_only"] and e["shown_only"]
        entries = sorted(merged.values(), key=lambda e: e["site"])
        mine = [e for e in entries if e["site"] in targets]
        others = [e for e in entries if e["site"] not in targets]
        platform = next((g["platform_reason"] for g in group if g["platform"]), None)
        webmail = sum(1 for g in group if g["webmail"])
        if email:
            what = (f"{len(group)} contact email{'s' if len(group) != 1 else ''} (withheld: personal data, used for "
                    "matching only)" + (f", {webmail} of them webmail, probably a person's" if webmail else ""))
        else:
            what = f"{c['label']} `{c['value']}`"
        carriers = set()
        for g in group:
            carriers |= {self.cat.keeper(r[0]) for r in self.conn.execute(
                "SELECT DISTINCT source_id FROM fingerprint WHERE kind = ? AND value = ?", (g["kind"], g["value"]))}
        lines = []
        for e in entries:
            years = sorted(e["years"])
            flag = " — shown as text: this page may be quoting it" if e["shown_only"] and not email else ""
            mark = (" ← this site" if self.s.kind == "site" else " ← carries their text") if e["site"] in targets else ""
            lines.append(f"  - {e['site']}{' (' + md(e['name'], 50) + ')' if e['name'] else ''}: {e['pages']} page(s), "
                         f"{(years[0] + '–' + years[-1]) if len(years) > 1 else (years[0] if years else 'undated')}, "
                         f"{', '.join(sorted(e['places']))}{flag}{mark}")
        if c["shared_servers"] and not email:
            lines.append("  - all of them load files from: " + "; ".join(
                f"{h} ({k} of the {n} sites in the archive that use it carry this)" for h, k, n in c["shared_servers"][:3]))
        caveat = (f" Probably not the organisations' own: {platform}. A site builder's or provider's identifier says "
                  "who serves the sites, not who runs them.") if platform else ""
        years = sorted({y for e in mine for y in e["years"]})
        rank = {s: n for n, s in enumerate(fingerprints.STRENGTH_ORDER)}
        self.sections["sites"].append(Lead(
            "sites", f"{c['strength'].capitalize()}: {what}, on {len(entries)} sites"
            + (" (platform or provider)" if platform else ""),
            f"The page code of {', '.join(e['site'] for e in mine)} and of "
            f"{', '.join(e['site'] for e in others[:6]) or 'no other site'}{' and more' if len(others) > 6 else ''} "
            f"carries the same {'contact email' + ('s' if len(group) > 1 else '') if email else c['label']}. "
            f"Strength {c['strength']}: {STRENGTH_MEANING[c['strength']]}. A finding about page code, not a relation "
            f"between organisations.{caveat}",
            sorted(carriers), None if email else mine[0]["snippet"][:120], mine[0]["source_id"],
            (f"{years[0]}–{years[-1]}" if len(years) > 1 else years[0]) if years else None,
            "years of the page copies carrying it" if years else "undated copies",
            (not platform, -rank[c["strength"]], len(entries), len(group)), lines,
            no_quote="withheld: personal data" if email else "no text held"))

    # ---- 4. named alongside
    def alongside(self) -> None:
        items: dict[str, dict] = {}

        def add(entity_id, label, how, sid, quote):
            n = normalize_label(label or "")
            if not sid or n in ("unknown", "the author", "author", "") or self.s.is_me(entity_id, label) \
                    or (self.s.kind == "site" and (n == normalize_label(self.s.site) or self.is_own_name(label))):
                return
            key = entity_id or "name:" + n
            it = items.setdefault(key, {"label": self.registry.labels.get(entity_id, label), "entity": entity_id,
                                        "kind": self.registry.kinds.get(entity_id), "sources": set(),
                                        "how": Counter(), "quote": None, "quote_source": None})
            it["sources"].add(sid)
            it["how"][how] += 1
            names_it = lambda q: n in normalize_label(q or "")   # noqa: E731
            if quote and (not it["quote"] or (names_it(quote) and not names_it(it["quote"]))):
                it["quote"], it["quote_source"] = quote, sid     # prefer a quote that holds the name

        for r in self.relations:
            sid = r["source_id"]
            if self.s.kind == "site":
                for end in ("subject", "object"):
                    add(r[f"{end}_entity_id"], r[f"{end}_label"], f"in a relation on its pages ({r['type']})", sid,
                        r["quote"])
                continue
            if r["subject_me"]:
                add(r["object_entity_id"], r["object_label"], f"relation: they {r['type']} it", sid, r["quote"])
            if r["object_me"]:
                add(r["subject_entity_id"], r["subject_label"], f"relation: it {r['type']} them", sid, r["quote"])
        for u in self.statements:
            if u["role"] == "speaker":
                add(u["quoted_party_entity_id"], u["quoted_party"], "they quote it (readers)", u["source_id"], u["quote"])
                add(u["intermediary_entity_id"], u["intermediary"], "relays their words (readers)", u["source_id"],
                    u["quote"])
            else:
                add(u["speaker_entity_id"], u["speaker"], "quotes them (readers)", u["source_id"], u["quote"])
        if self.s.kind == "site":
            rows = self.conn.execute("""SELECT passage_id, quote, speaker, speaker_entity_id FROM usage
                                        WHERE found_by = 'model' AND review_state NOT IN ('rejected', 'superseded')
                                          AND passage_id IN (SELECT value FROM json_each(?))""",
                                     (json.dumps(sorted(self.text_spans)),)).fetchall()
            spoken = passage_rows(self.conn, self.cat, {r["passage_id"] for r in rows})
            for r in rows:
                if r["passage_id"] in spoken:
                    add(r["speaker_entity_id"], r["speaker"], "speaks on its pages (readers)",
                        spoken[r["passage_id"]]["source_id"], r["quote"])
            passages, how = passage_rows(self.conn, self.cat, self.text_spans), "named on its pages"
        else:
            passages, how = self.mention_rows, "named in the same passage"
        passages = {pid: p for pid, p in passages.items() if p["sha"] not in self.furniture}
        for pid, names in reuse.named_entities(self.conn, list(passages)).items():
            p = passages[pid]
            for s, e, entity in names:
                add(entity, self.registry.labels.get(entity, entity), how, p["source_id"], context(p["text"], s, e))
        spans = {p["passage_id"]: (p["char_start"], p["char_end"], m["source_id"])
                 for c in self.clusters if c["id"] in self.most for m in c["members"] for x in m["copies"]
                 for p in x["passages"]}
        rows = passage_rows(self.conn, self.cat, spans)
        for pid, names in reuse.named_entities(self.conn, list(spans)).items():
            lo, hi, sid = spans[pid]
            for s, e, entity in names:
                if lo <= s and e <= hi and pid in rows:
                    add(entity, self.registry.labels.get(entity, entity), "named in a text attributed to them", sid,
                        context(rows[pid]["text"], s, e))
        for c in self.clusters:
            if c["id"] in self.most:
                continue
            for m in c["members"]:
                for x in m["copies"]:
                    for a in x["attribution"]:
                        if a["label"] != reuse.STATED or a["role"] not in ("author", "rights holder") \
                                or self.s.is_me(a["entity_id"], a["name"]):
                            continue
                        verbatim = a["kind"] in VERBATIM_KINDS
                        add(a["entity_id"], a["name"], "stated author of a shared text " +
                            ("the site carries" if self.s.kind == "site" else "that names them")
                            + ("" if verbatim else " (the page's printed author)"), m["source_id"],
                            a["statement"] if verbatim else x["excerpt"][:QUOTE_CHARS])
        ranked = sorted(items.values(), key=lambda it: (-len(it["sources"]), -len(it["how"]), it["label"]))
        for it in ranked[:LIMITS["alongside"]]:
            self.sections["alongside"].append(Lead(
                "alongside", md(it["label"], 80) + (f" ({it['kind']}, `{it['entity']}`)" if it["entity"]
                                                    else " (not in the registry)"),
                f"In {len(it['sources'])} source{'s' if len(it['sources']) != 1 else ''}: "
                + "; ".join(f"{h} ×{n}" for h, n in it["how"].most_common(3)) + ".",
                sorted(it["sources"]), it["quote"], it["quote_source"], *self.cat.earliest(it["sources"]),
                (len(it["sources"]), len(it["how"]))))
        if len(ranked) > LIMITS["alongside"]:
            self.notes["alongside"].append(f"{len(ranked) - LIMITS['alongside']} more names, each in as many sources "
                                           "or fewer.")
        if self.s.kind == "site" and self.self_names:
            self.notes["alongside"].append("Left out as the site's own names: " + ", ".join(sorted(self.self_names)) + ".")

    # ---- 5. their words
    def words(self) -> None:
        rows = passage_rows(self.conn, self.cat, self.text_spans)
        concepts = {r["id"]: r for r in self.conn.execute("SELECT id, pref_label, notation FROM concept")}
        found: dict[str, dict] = {}
        for chunk in chunks(rows):
            for u in self.conn.execute(f"""SELECT passage_id, char_start, char_end, concept_id FROM usage
                                           WHERE found_by = 'exact_match' AND concept_id IS NOT NULL
                                             AND review_state NOT IN ('rejected', 'superseded')
                                             AND passage_id IN ({marks(len(chunk))})""", chunk):
                p = rows[u["passage_id"]]
                if self.s.kind == "site" and p["sha"] in self.furniture:
                    continue
                where = [w for s, e, w in self.text_spans[u["passage_id"]] if s <= u["char_start"] and u["char_end"] <= e]
                if not where:
                    continue
                b = found.setdefault(u["concept_id"], {"sources": set(), "hits": 0, "where": Counter(), "quote": None})
                b["sources"].add(p["source_id"])
                b["hits"] += 1
                b["where"][where[0]] += 1
                if b["quote"] is None:
                    b["quote"] = (context(p["text"], u["char_start"], u["char_end"]), p["source_id"])
        ranked = sorted(found.items(), key=lambda kv: (concepts[kv[0]]["notation"] in NOT_COUNTED,
                                                      -len(kv[1]["sources"]), -kv[1]["hits"], kv[0]))
        limit = LIMITS["words"] // 2
        for cid, b in ranked[:limit]:
            ref = concepts[cid]["notation"] in NOT_COUNTED
            self.sections["words"].append(Lead(
                "words", f"“{md(concepts[cid]['pref_label'], 60)}” (`{cid}`) "
                         + ("on its pages" if self.s.kind == "site" else "in their texts")
                         + (", a reference term" if ref else ""),
                f"An exact lexicon match {b['hits']} time{'s' if b['hits'] != 1 else ''} in {len(b['sources'])} "
                f"source{'s' if len(b['sources']) != 1 else ''} ("
                + ", ".join(f"{w} {n}" for w, n in b["where"].most_common(2)) + "). The date is the earliest dated "
                "source it is found in.", sorted(b["sources"]), b["quote"][0], b["quote"][1],
                *self.cat.earliest(b["sources"]), (1, not ref, len(b["sources"]), b["hits"])))
        if len(ranked) > limit:
            self.notes["words"].append(f"{len(ranked) - limit} more lexicon concepts occur in these texts.")
        spoken = [u["id"] for u in self.statements if u["role"] == "speaker"]
        if spoken:
            uses = self.conn.execute("""SELECT t.use, c.pref_label FROM term_use t JOIN concept c ON c.id = t.concept_id
                                        WHERE t.review_state NOT IN ('rejected', 'superseded')
                                          AND t.usage_id IN (SELECT value FROM json_each(?))""",
                                     (json.dumps(spoken),)).fetchall()
            if uses:
                tally = Counter((r["pref_label"], r["use"]) for r in uses)
                self.notes["words"].append("The taggers on their statements (term use, rule terms/v1): "
                                           + ", ".join(f"{t} {u} ×{n}" for (t, u), n in tally.most_common(12)) + ".")
        self._definitions()

    def _definitions(self) -> None:
        candidates = sorted(self.sources) if self.s.kind == "site" else sorted(s for s in self.sources if self.by_them(s))
        rows = []
        for sid in candidates:
            runs = [r["id"] for r in definitions.current_runs(self.conn, sid)]
            if runs:
                rows += [dict(r) for r in self.conn.execute(f"""
                    SELECT d.id, d.term, d.concept_id, d.entity_id, d.source_id, d.shared, u.quote, u.passage_id,
                           u.char_start, u.char_end, u.speaker, u.quoted_party,
                           (SELECT a.confidence FROM assessment a WHERE a.target_table = 'definition'
                              AND a.target_id = d.id AND a.current = 1 ORDER BY a.created_at DESC LIMIT 1) AS confidence
                    FROM definition d JOIN usage u ON u.id = d.usage_id
                    WHERE d.run_id IN ({marks(len(runs))}) AND d.review_state NOT IN ('rejected', 'superseded')""", runs)]
        if self.s.kind == "name":    # on a page carrying their text: only definitions inside it, or in their voice
            rows = [r for r in rows if self.s.names(r["speaker"]) or self.s.names(r["quoted_party"]) or any(
                s <= r["char_start"] and r["char_end"] <= e for s, e, _ in self.text_spans.get(r["passage_id"], []))]
        labels = {r[0]: r[1] for r in self.conn.execute("SELECT id, pref_label FROM concept")}
        by_term = defaultdict(list)
        for r in rows:
            by_term[normalize_label(r["term"])].append(r)
        ranked = sorted(by_term.values(), key=lambda g: (not any(r["concept_id"] for r in g),
                                                         -len({r["source_id"] for r in g}), normalize_label(g[0]["term"])))
        limit = LIMITS["words"] // 2
        for group in ranked[:limit]:
            group.sort(key=lambda r: (self.cat.date(r["source_id"])[0] or "9999", r["id"]))
            first = group[0]
            link = (f"lexicon `{first['concept_id']}` “{labels.get(first['concept_id'], '')}”" if first["concept_id"]
                    else f"registry `{first['entity_id']}`" if first["entity_id"]
                    else "not in the lexicon: a candidate for Sérgio")
            self.sections["words"].append(Lead(
                "words", f"Defines “{md(first['term'], 60)}” ({link})",
                f"Definitions given in their texts: {len(group)} (readers: "
                + ", ".join(sorted({r['confidence'] or 'not compared' for r in group})) + ")"
                + ("; one explanation shared by a list of terms" if first["shared"] else "")
                + ". The date is the earliest dated source defining it.",
                sorted({r["source_id"] for r in group}), first["quote"], first["source_id"],
                *self.cat.date(first["source_id"]), (0, bool(first["concept_id"]), len(group), 0)))
        if len(ranked) > limit:
            self.notes["words"].append(f"{len(ranked) - limit} more defined terms.")
        if not rows:
            self.notes["words"].append("No definitions from these texts in the `definition` table (current runs); "
                                       "the definitions pass reads glossaries and terminology texts.")

    # ---- 6. gaps
    def gaps(self) -> None:
        mentions = defaultdict(list)
        for pid, p in self.mention_rows.items():
            mentions[p["source_id"]].append(pid)
        share = self._furniture_share(self.sources)
        tally = Counter()
        rows = []
        for sid, how in self.sources.items():
            missing = []
            preserved = bool(self.cat.readable.get(sid))
            if not preserved:
                outcome = self.conn.execute("""SELECT f.outcome FROM fetch_attempt f JOIN source_target t
                                               ON t.id = f.target_id WHERE t.source_id = ? ORDER BY f.created_at DESC
                                               LIMIT 1""", (sid,)).fetchone()
                flags = sorted(self.cat.flags.get(sid, ()))
                missing.append("not preserved" + (f" (copies flagged {', '.join(flags)})" if flags else
                                                  f" (last fetch: {outcome[0]})" if outcome else " (not fetched yet)"))
                tally["not preserved"] += 1
            else:
                done = [r["model"] for r in reconcile.current_readings(self.conn, sid, self.readers)] if self.readers else []
                if self.readers and not done:
                    missing.append("not read yet")
                    tally["not read yet"] += 1
                elif self.readers and len(set(done)) < len(self.readers):
                    missing.append("read by one reader only")
                    tally["read by one reader only"] += 1
                if any(self.mention_rows[pid]["sha"] in self.furniture for pid in mentions.get(sid, [])):
                    missing.append("the passage naming them is page furniture, which the readers skip")
                    tally["the passage naming them is skipped as furniture"] += 1
                if share.get(sid, 0) >= 0.5:
                    missing.append(f"{share[sid]:.0%} of its text is page furniture, which the readers skip")
                    tally["mostly skipped as furniture"] += 1
                if not self.cat.has_wayback(sid):
                    missing.append("no Wayback capture (live copy only)")
                    tally["no Wayback capture"] += 1
            if not missing or (self.s.kind == "name" and missing == ["no Wayback capture (live copy only)"]):
                continue
            if mentions.get(sid):
                pid = mentions[sid][0]
                s, e = self.mention_spans[pid][0]
                quote = context(self.mention_rows[pid]["text"], s, e)
            elif preserved:
                first = self.conn.execute("SELECT text FROM passage WHERE version_id = ? ORDER BY sequence LIMIT 1",
                                          (self.cat.readable[sid][0],)).fetchone()
                quote = trim(first[0], 140) if first else None
            else:
                quote = None
            strongest = min((CONCERNS.index(k) for k in how if k in CONCERNS), default=len(CONCERNS))
            rows.append(Lead(
                "gaps", f"{md(self.cat.title(sid), 80)} ({self.cat.site(sid)})",
                "; ".join(missing)[0].upper() + "; ".join(missing)[1:] + ". How it concerns them: "
                + ", ".join(sorted((k for k in how if not (k == FEW and ATTRIBUTED in how)),
                                   key=lambda k: CONCERNS.index(k) if k in CONCERNS else 99)) + ".",
                [sid], quote, sid if quote else None, *self.cat.date(sid),
                (-strongest, any(m.startswith(("not read", "not preserved")) for m in missing),
                 sum(how.values()), self.chars.get(sid, 0), sid)))
        rows.sort(key=lambda lead: lead.rank, reverse=True)
        self.sections["gaps"] = rows
        self.notes["gaps"].append(f"Of {len(self.sources):,} sources concerning them: " + (
            ", ".join(f"{k} {n:,}" for k, n in tally.most_common()) or "nothing missing") + ".")
        if self.readers:
            n = self.conn.execute("SELECT count(DISTINCT json_extract(inputs, '$.source_id')) FROM run "
                                  "WHERE role = 'reading' AND outcome = 'succeeded'").fetchone()[0]
            self.notes["gaps"].append(f"The two readers have read {n:,} sources of the whole archive so far.")
        else:
            self.notes["gaps"].append("No readers configured (config/models.yaml): reading status not checked.")

    def _furniture_share(self, source_ids) -> dict[str, float]:
        """The share of each source's text in passages the matcher treats as page furniture."""
        versions = {v: s for s in source_ids for v in self.cat.readable.get(s, [])}
        totals, hidden = Counter(), Counter()
        for chunk in chunks(versions):
            for v, sha, n in self.conn.execute(f"SELECT version_id, text_sha256, length(text) FROM passage "
                                               f"WHERE version_id IN ({marks(len(chunk))})", chunk):
                totals[versions[v]] += n
                if sha in self.furniture:
                    hidden[versions[v]] += n
        self.chars = dict(totals)
        return {s: hidden[s] / n for s, n in totals.items() if n}

    # ---- all of it
    def build(self) -> "Leads":
        self.gather()
        self.texts()
        self.documents()
        self.sites()
        self.alongside()
        self.words()
        self.gaps()
        for key in ("texts", "documents", "sites", "alongside", "words"):
            self.sections[key].sort(key=lambda lead: lead.rank, reverse=True)
        return self


# --------------------------------------------------------------------------- the report

def lead_lines(lead: Lead) -> list[str]:
    quote = f"> “{md(lead.quote, QUOTE_CHARS)}” (`{lead.quote_source}`)" if lead.quote else f"> ({lead.no_quote})"
    return [f"- **{lead.title}** — *{LEAD}*.",
            f"  {md(lead.why)}",
            f"  Sources: {ids_text(lead.sources)}. Date: {lead.date_text()}.",
            f"  {quote}"] + [f"  {line}" for line in lead.lines]


def start_here(leads: Leads) -> list[Lead]:
    """The first lead of each section: the strongest of its kind."""
    return [leads.sections[key][0] for key, _ in SECTIONS if leads.sections[key]]


SECTION_INTRO = {
    "texts": {"name": "Shared texts (reuse clusters) the archive attributes to them (a byline, signature, copyright or "
                      "'reprinted from' line next to the text, the page's printed author, or the readers), then shared "
                      "texts that only name them. Each with its route: where the text was carried, by date.",
              "site": "Texts this site shares with other sites (circulation clusters), whole prose texts first; "
                      "whether the site's copy or another site's is the earliest evidence, and the route by date."},
    "documents": {"name": "Books, reports and articles that their texts, or texts naming them, say they are adapted, "
                          "reprinted or excerpted from; and documents their texts cite or are recorded as authoring "
                          "(relations). Only those no source in the archive holds by title.",
                  "site": "Books, reports and articles the site's pages say they are adapted, reprinted or excerpted "
                          "from, and documents the readers recorded the pages citing, that no source in the archive "
                          "holds by title."},
    "sites": {"name": "Identifiers that the page code of the sites carrying their texts shares with other sites "
                      "(`archive/fingerprints.py`), strongest first. Platform and provider identifiers are marked: they "
                      "say who serves a site, not who runs it.",
              "site": "Identifiers the site's page code shares with other sites (`archive/fingerprints.py`), strongest "
                      "first. Platform and provider identifiers are marked: they say who serves a site, not who runs "
                      "it."},
    "alongside": {"name": "Other people and organisations in their statements and relations, in the passages that "
                          "name them, in their texts, and as authors of shared texts that name them; ranked by how "
                          "many sources. Passages repeated on three or more sources (page furniture) are left out.",
                  "site": "People and organisations named on the site's pages (registry matches outside page "
                          "furniture), speaking there (readers), in relations the readers recorded there, or stated "
                          "as authors of the texts it shares; ranked by how many sources."},
    "words": {"name": "Lexicon terms matched exactly inside their texts (texts attributed to them, pages printing them "
                      "as author, statements the readers give them): change-effort vocabulary before reference terms. "
                      "Then the definitions their texts give (`definition` table, current runs).",
              "site": "Lexicon terms matched exactly on the site's pages (outside page furniture): change-effort "
                      "vocabulary before reference terms. Then the definitions its pages give (`definition` table, "
                      "current runs)."},
    "gaps": {"name": "Sources concerning them that the archive has not preserved, not read, or skips as page furniture; "
                     "the strongest connection first.",
             "site": "The site's sources that the archive has not preserved, not read, or skips as page furniture, and "
                     "those with no Wayback capture."},
}


def to_markdown(leads: Leads, *, database: str = "", result_name: str = "") -> str:
    s = leads.s
    if s.kind == "site":
        about = f"the site **{s.site}**"
    else:
        ents = ", ".join(f"{leads.registry.labels[e]} (`{e}`, {leads.registry.kinds[e]})" for e in sorted(s.entity_ids))
        about = f"**{s.label}**" + (f": {ents}" if ents else "")
    concerns = Counter(k for how in leads.sources.values() for k in how)
    lines = [f"# Leads: {s.label} ({date.today().isoformat()})", "",
             f"What the archive holds about {about} that is worth exploring next. Resolved as: {s.how}."
             + (f" Names matched: {', '.join(sorted(s.variants))}." if s.kind == "name" else ""), "",
             f"Every item is a **{LEAD}**: a pointer to look at, with its evidence (source ids, a short verbatim "
             "quote, a date and what kind of date it is). Nothing here is published or asserted as fact. Dates of "
             f"shared texts are the {EARLIEST}. Contact emails are used for matching and never printed.", "",
             f"Software only, no model. Database {database or 'archive'}, opened read-only; text reuse from "
             f"{result_name or 'no result'}. Method: `docs/LEADS.md`.", "",
             f"Sources concerning them: {len(leads.sources):,} ("
             + ", ".join(f"{k} {n:,}" for k, n in concerns.most_common()) + ").", "",
             "## Start here", "", "The strongest lead of each kind; the full lists follow.", ""]
    for lead in start_here(leads):
        lines += lead_lines(lead)
    for key, title in SECTIONS:
        group = leads.sections[key]
        lines += ["", f"## {title}", "", SECTION_INTRO[key][s.kind], ""]
        if not group:
            lines.append("None found.")
        for lead in group[:LIMITS[key]]:
            lines += lead_lines(lead)
        if len(group) > LIMITS[key]:
            lines.append(f"- … {len(group) - LIMITS[key]} more, each with as much evidence or less.")
        if leads.notes.get(key):
            lines += [""] + [f"*{md(n)}*" for n in leads.notes[key]]
    lines += ["", "## What this report cannot tell", "",
              "- A lead is where to look, not what is true: a shared text, a shared identifier or a name in the same "
              "passage says nothing yet about who did what.",
              "- Dates are the earliest evidence the archive holds (a published date from page metadata, mostly "
              "inferred; a Wayback capture; or the day a live page was fetched), never proof of origin.",
              "- Names outside the registry are matched as written: their spellings and variants are not joined.",
              "- Text reuse comes from a saved result; sources preserved after it was built are not in it.",
              "- 'Not held' means no source has that title; the archive may hold the document under another title.",
              "- Most of the archive is not read yet, so statements, relations and definitions are few.", ""]
    return _EMAILISH.sub("[email withheld]", "\n".join(lines)) + "\n"


# --------------------------------------------------------------------------- running it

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


def newest_result(folder: Path = REPORTS) -> Path | None:
    found = sorted(folder.glob("text-reuse-*.json*"))
    return found[-1] if found else None


def configured_readers() -> list[str]:
    try:
        cfg = load_models_config()
        return [cfg.model_for("reading"), cfg.model_for("reading_second")]
    except (ConfigError, OSError):
        return []


def run(db_path: Path, query: str, out_dir: Path, *, site: bool = False, entity: str | None = None,
        result_path: Path | None = None, readers: list[str] | None = None) -> Path:
    out_dir = safe_folder(out_dir)
    conn = open_read_only(db_path)
    try:
        subject = resolve(conn, query, site=site, entity=entity)
        result_path = result_path or newest_result()
        result = reuse.load(result_path) if result_path else None
        leads = Leads(conn, subject, result, readers=configured_readers() if readers is None else readers).build()
        text = to_markdown(leads, database=db_path.name, result_name=result_path.name if result_path else "")
    finally:
        conn.close()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{slug(subject.label)}.md"
    path.write_text(text, encoding="utf-8")
    return path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("query", nargs="?", help="a person's or organisation's name, or a site")
    parser.add_argument("--site", default=None, help="a site: host or URL (couragerc.org)")
    parser.add_argument("--entity", default=None, help="a registry entity id")
    parser.add_argument("--db", default=str(ROOT / "data" / "archive.db"))
    parser.add_argument("--result", default=None, help="a text-reuse-*.json.gz (default: the newest in data/reports)")
    parser.add_argument("--out", default=str(REPORTS / "leads"), help="folder; inside the repository only under data/")
    args = parser.parse_args(argv)
    if not (args.site or args.query or args.entity):
        parser.error("give a name, --site or --entity")
    path = run(Path(args.db), args.site or args.query or "", Path(args.out), site=bool(args.site),
               entity=args.entity, result_path=Path(args.result) if args.result else None)
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
