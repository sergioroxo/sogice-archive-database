"""A shortlist for the demo set: about 300 English sources for Sérgio to pick from (no model, read-only).

docs/ORCHESTRATION.md: decision D2 (b), section 5 ("The demo-first route", item 1), S3 step 3.

    export SOGICE_DATA_DIR=/Users/cdn-ai/sogice-archive/data
    .venv/bin/python scripts/demo_shortlist.py build      # the sheet: data/reports/demo-shortlist-<date>.md
    # Sérgio ticks the sheet; then:
    .venv/bin/python scripts/demo_shortlist.py ticked data/reports/demo-shortlist-2026-11-28.md   # demo-set.txt
    .venv/bin/python scripts/reading_order.py --db data/archive.db --language en \\
        --first data/reports/glossaries.txt --first data/reports/demo-set.txt --out data/reports/order-en.txt
    scripts/ms_job.sh .venv/bin/python -m archive read --both --sources-file data/reports/demo-set.txt

The criteria are the runbook's. Each is a ranked list, and a source carries every criterion it meets:

- **test set**: the test-set sources of the dev split (already read). Holdout entries are counted, never
  listed, and kept out of every other list too (docs/TESTSET.md).
- **European org**: the website (or platform channel) of an organisation the Entity Registry places in
  Europe, or at least ``ORG_MENTIONS`` exact matches of such organisations' names. In Europe: a European
  place in the entry's Country line (the section "European Pro-SOGICE Organizations" when the entry has
  none; it also holds Australian and Indonesian groups), or a registry addition or database entry with a
  European country. Densest first.
- **parliament**: a page or document on a parliament's own website (``PARLIAMENTS``). Most matches first.
- **recording**: a recording whose passages carry timecodes (captions, transcripts), so a documentary clip
  can be cut from it. Densest first.
- **dense**: the ``RICH_TOP`` sources with the most exact matches per 1,000 characters, among sources of
  at least ``DENSE_MIN`` characters.
- **most matches**: the ``RICH_TOP`` sources with the most exact matches in all.

Exact matches are counted as ``reading_order.py`` counts them: ``usage.found_by = 'exact_match'``, not
rejected or superseded, in the passages ``read`` would send. Every source but the test set needs
``MIN_MATCHES`` of them.

Selection: the test set first; then the other lists take turns, one source each per round, each its best
source not yet chosen. At most ``PER_SITE`` sources per website (on a platform, per channel or account), so
that no website dominates; a copy of a chosen source (one document at two addresses: ``Copies``) is passed
over. The first ``--size`` are proposed (ticked on the sheet), the next
``--reserve`` are the reserve (not ticked). Sources over ``--max-chars`` are not proposed, to keep the
proposal near the runbook's budget (about 35 h of reading and 21 of tagging): the best of them by each
criterion in turn are listed apart, not ticked, with their hours, for Sérgio to add by hand.

Left out: every pilot-v1 source (the Mac Studio reads pilot-v1 now, and no session that reviews or tunes may
look at its sealed quarter), merged copies (read with their keeper), sources with no text to read, mostly in
another language or under ``MIN_CHARS`` characters, and sources failed twice by a reader still to read them.
Marked: "already read" (read by both readers in ``config/models.yaml`` with the prompt as it is now; a
source one reader has read is "read by one reader"), and "glossary" (in the glossaries file, read first).

Mac Studio hours: both readers about ``READ_SECONDS`` s per 1,000 characters (none when already read, half
when one reader is done), and tagging with the stance pass about ``TAG_STANCE_SECONDS`` s more, counted for
every source.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from archive import paths, read, testset  # noqa: E402
from archive.__main__ import SelectionError, sources_from_file  # noqa: E402
from archive.config import load_models_config  # noqa: E402
from archive.match import furniture_hashes  # noqa: E402
from archive.seeds import normalize_label, split_labels  # noqa: E402
from pilot_selection import site  # noqa: E402
from reading_order import MAX_ATTEMPTS, READERS, connect_read_only, failed_readings, match_counts  # noqa: E402

SIZE, RESERVE = 300, 100
PER_SITE = 6              # at most 2% of the proposal from one website
MIN_CHARS = 1_000         # shorter: a single entry or a landing page
DENSE_MIN = 3_000         # density means little on a short page
RICH_TOP = 300            # how far down the two match rankings count as "richest"
ORG_MENTIONS = 3          # exact matches of European registry organisations that make a source theirs
MIN_MATCHES = 3           # every criterion but the test set needs this many exact matches
MAX_CHARS = 60_000        # longer sources are listed apart, not proposed (keeps the proposal near the
                          # runbook's demo-set budget of about 56 Mac Studio hours)
COPY_SHARE = 0.8          # a source sharing this much of its passages with a chosen one is a copy
COPY_LENGTH = 0.01        # or one with the same title and a length this close
LONG_LISTED = 40
READ_SECONDS = 19.4       # both readers, read-v4, per 1,000 characters (docs/ORCHESTRATION.md, section 5)
TAG_STANCE_SECONDS = 19.0  # both taggers and both stance models, per 1,000 characters

TEST, EUROPE, PARLIAMENT, RECORDING, DENSE, MOST = (
    "test set", "European org", "parliament", "recording", "dense", "most matches")
CRITERIA = (TEST, EUROPE, PARLIAMENT, RECORDING, DENSE, MOST)
TURNS = (PARLIAMENT, RECORDING, EUROPE, DENSE, MOST)   # after the test set, one each per round

# A parliament's own website (host or a parent domain). Members' and committees' sites under house.gov and
# senate.gov count; legislation databases (laws as passed) do not.
PARLIAMENTS = (
    "parliament.uk", "parliament.scot", "senedd.wales", "assembly.wales", "niassembly.gov.uk", "oireachtas.ie",
    "theyworkforyou.com", "europarl.europa.eu", "pace.coe.int", "assembly.coe.int",
    "parlamento.pt", "stortinget.no", "tweedekamer.nl", "eerstekamer.nl", "parlament.mt", "parlament.ch",
    "althingi.is", "bundestag.de", "bundesrat.de", "assemblee-nationale.fr", "senat.fr", "riksdagen.se",
    "ft.dk", "eduskunta.fi", "sejm.gov.pl", "senat.gov.pl", "congreso.es", "senado.es", "camera.it", "senato.it",
    "parlament.gv.at", "parlament.hu", "dekamer.be", "senate.be", "chd.lu", "parliament.bg", "parlament.gov.rs",
    "ourcommons.ca", "parl.ca", "sencanada.ca", "aph.gov.au", "parliament.vic.gov.au", "parliament.nsw.gov.au",
    "parliament.qld.gov.au", "parliament.wa.gov.au", "parliament.sa.gov.au", "parliament.tas.gov.au",
    "parliament.nz", "congress.gov", "house.gov", "senate.gov",
)
LEGISLATURE = re.compile(r"(?:^|\.)(?:legislature|[a-z]{2}legis)\.")   # US state legislatures

EUROPEAN_PLACE = re.compile(
    r"\b(?:Europe|European|EU|UK|U\.K\.|United Kingdom|Britain|England|Scotland|Wales|Ireland|Norway|Sweden|"
    r"Denmark|Finland|Iceland|Germany|France|Belgium|Netherlands|Holland|Luxembourg|Spain|Portugal|Italy|Malta|"
    r"Cyprus|Greece|Poland|Czechia|Czech Republic|Slovakia|Hungary|Romania|Bulgaria|Croatia|Slovenia|Serbia|"
    r"Bosnia|Montenegro|Albania|North Macedonia|Kosovo|Moldova|Ukraine|Belarus|Russia|Lithuania|Latvia|Estonia|"
    r"Switzerland|Austria|Liechtenstein|Monaco|Andorra|San Marino|Vatican|Holy See)\b")
EUROPEAN_CODES = frozenset(
    "AD AL AT BA BE BG BY CH CY CZ DE DK EE ES EU FI FR GB GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO "
    "PL PT RO RS RU SE SI SK SM UA VA XK".split())


# --------------------------------------------------------------------------- the registry's European organisations

def registry_organisations(text: str) -> list[dict]:
    """The organisations of the Entity Registry (its PART 1): labels, the section they sit in, the Country line."""
    lines = text.splitlines()
    out, part, section = [], False, ""
    for i, line in enumerate(lines):
        if line.startswith("## "):
            part, section = line.startswith("## PART 1"), ""
            continue
        if line.startswith("### "):
            section = line[4:].strip()
            continue
        bold = re.match(r"^\*\*(.+?)\*\*\s*(.*)$", line)
        if not (part and bold and i + 1 < len(lines) and lines[i + 1].startswith("- ")):
            continue
        fields, j = {}, i + 1
        while j < len(lines) and lines[j].startswith("- "):
            key, _, value = lines[j][2:].partition(":")
            fields[key.strip().lower()] = value.strip()
            j += 1
        labels = [re.sub(r"\s*\((?:\d{4}|legacy/dissolved|UK)\)\s*$", "", label).strip()
                  for label in split_labels(f"{bold.group(1)} {bold.group(2)}".strip())[0]]
        out.append({"labels": [label for label in labels if label], "section": section,
                    "country": fields.get("country", "")})
    return out


def is_european_code(code: str | None) -> bool:
    return bool(code) and code.split("-")[0].upper() in EUROPEAN_CODES


def european_organisations(conn: sqlite3.Connection, registry: Path, additions: list[Path]) -> dict[str, str]:
    """Entity id -> name, for the registry's organisations in Europe, as the database holds them."""
    wanted = [org["labels"] for org in registry_organisations(registry.read_text(encoding="utf-8"))
              if EUROPEAN_PLACE.search(org["country"])
              or (not org["country"] and "europe" in org["section"].lower())]
    for path in additions:
        for item in json.loads(path.read_text(encoding="utf-8")).get("entities", []):
            if item.get("kind") == "organization" and (
                    is_european_code(item.get("country"))
                    or any(EUROPEAN_PLACE.search(label) for label in item.get("labels", []))):
                wanted.append(item["labels"])
    found = {}
    for labels in wanted:
        for label in labels:
            for eid, name in conn.execute(
                    "SELECT e.id, e.label FROM entity_variant v JOIN entity e ON e.id = v.entity_id"
                    " WHERE v.normalized_label = ? AND e.kind = 'organization' AND e.id NOT LIKE 'ent\\_%' ESCAPE '\\'",
                    (normalize_label(label),)):
                found[eid] = name
    for eid, name, country in conn.execute(
            "SELECT id, label, country FROM entity WHERE kind = 'organization' AND country IS NOT NULL"
            " AND id NOT LIKE 'ent\\_%' ESCAPE '\\'"):
        if is_european_code(country):
            found[eid] = name
    return found


def compact(text: str) -> set[str]:
    """Forms of a name to compare with a web address: letters and digits only, accents dropped (ü also as ue)."""
    folded = (text or "").casefold()
    forms = set()
    for variant in (folded, folded.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")):
        plain = "".join(c for c in unicodedata.normalize("NFKD", variant) if not unicodedata.combining(c))
        forms.add(re.sub(r"[^a-z0-9]", "", plain))
    return {form for form in forms if len(form) >= 5}


def site_names(key: str) -> set[str]:
    """What a website calls itself in its address: each run of host labels, and a platform channel's name."""
    host, _, rest = key.partition("/")
    labels = host.split(".")
    names = {re.sub(r"[^a-z0-9]", "", "".join(labels[i:j]))
             for i in range(len(labels)) for j in range(i + 1, len(labels) + 1)}
    if rest:
        names |= compact(rest.rstrip("/").split("/")[-1])
    return names


def own_site(key: str, organisations: dict[str, set[str]]) -> str | None:
    """The European organisation whose own website (or channel) ``key`` is, if any."""
    names = site_names(key)
    for name, forms in sorted(organisations.items()):
        if forms & names:
            return name
    return None


# --------------------------------------------------------------------------- sources

def site_key(url: str | None, publisher: str | None) -> str:
    """The website for balance: ``pilot_selection.site``; on a platform item without a named channel, the
    channel is the publisher the page gives (YouTube's channel name)."""
    key = site(url)
    host = key.split("/")[0]
    item = "?" in key or host == "youtu.be"    # youtu.be/<id> names the video, not a channel
    if item and publisher and publisher.strip():
        channel = re.sub(r"\s+", " ", publisher.strip())
        return f"{'youtube.com' if host == 'youtu.be' else host}/{channel}"
    return key


def is_parliament(key: str) -> bool:
    host = key.split("/")[0]
    return any(host == d or host.endswith("." + d) for d in PARLIAMENTS) or bool(LEGISLATURE.search(host))


def keepers_of(conn: sqlite3.Connection, ids) -> set[str]:
    out = set()
    for sid in ids:
        try:
            out.add(read.keeper(conn, sid))
        except read.ReadError:
            pass
    return out


def hidden_sources(conn: sqlite3.Connection, pilot: Path, testset_path: Path) -> tuple[set, set, set]:
    """(pilot-v1, test set dev, test set holdout) as keepers. Taken in code, never printed."""
    pilot_ids = keepers_of(conn, (s["id"] for s in json.loads(pilot.read_text(encoding="utf-8"))["sources"]))
    data = testset.load_testset(testset_path)
    dev = keepers_of(conn, (sid for e in data["entries"] if e["split"] == "dev" for sid in testset.entry_sources(e)))
    holdout = keepers_of(conn, (sid for e in data["entries"] if e["split"] == "holdout"
                                for sid in testset.entry_sources(e)))
    return pilot_ids, dev, holdout - dev


def gather(conn: sqlite3.Connection, *, language: str, prompt: read.Prompt, models: list[str],
           pilot: set, dev: set, holdout: set, glossaries: set, organisations: dict[str, str],
           log=lambda _: None) -> tuple[dict[str, dict], Counter]:
    """What the shortlist needs to know of every source it may list; and why the others are left out."""
    furniture = furniture_hashes(conn)
    matches = match_counts(conn)
    failures = failed_readings(conn, prompt)
    org_ids = sorted(organisations)
    mentions = Counter()
    if org_ids:
        mentions = Counter({row[0]: row[1] for row in conn.execute(
            "SELECT passage_id, COUNT(*) FROM usage WHERE found_by = 'exact_match' AND passage_id IS NOT NULL"
            " AND review_state NOT IN ('rejected', 'superseded') AND entity_id IN (%s) GROUP BY passage_id"
            % ",".join("?" * len(org_ids)), org_ids)})
    org_forms = {name: compact(name) for name in organisations.values()}
    for eid, label in conn.execute("SELECT entity_id, label FROM entity_variant"):
        if eid in organisations:
            org_forms[organisations[eid]] |= compact(label)
    found, left_out = {}, Counter()
    rows = conn.execute("SELECT id, title, url, archive_url, publisher, merged_into FROM source ORDER BY id").fetchall()
    for number, row in enumerate(rows, 1):
        if number % 1000 == 0:
            log(f"  {number}/{len(rows)} sources looked at")
        sid = row["id"]
        if row["merged_into"]:
            left_out["merged (read with its keeper)"] += 1
            continue
        if sid in pilot:
            left_out["pilot-v1"] += 1
            continue
        if sid in holdout:
            left_out["test set, holdout (counted, never listed)"] += 1
            continue
        units, _ = read.source_units(conn, sid, furniture)
        chars = sum(len(u["text"]) for u in units)
        if not chars:
            left_out["no text to read"] += 1
            continue
        by_language = Counter()
        for u in units:
            by_language[u["language"] or "?"] += len(u["text"])
        test = sid in dev
        if not test and by_language[language] * 2 <= chars:
            left_out["mostly another language"] += 1
            continue
        if not test and chars < MIN_CHARS:
            left_out[f"under {MIN_CHARS:,} characters"] += 1
            continue
        done = [read.already_read(conn, sid, prompt, model) for model in models]
        if not test and all(ok or failures[(sid, model)] >= MAX_ATTEMPTS for ok, model in zip(done, models)) \
                and not all(done):
            left_out["failed twice"] += 1
            continue
        hits = sum(matches[u["passage_id"]] for u in units)
        key = site_key(row["url"] or row["archive_url"], row["publisher"])
        timed = [u for u in units if u["time_start"] is not None]
        minutes = None
        if timed:
            versions = sorted({u["version_id"] for u in timed})
            end = conn.execute("SELECT MAX(COALESCE(time_end, time_start)) FROM passage WHERE version_id IN (%s)"
                               % ",".join("?" * len(versions)), versions).fetchone()[0]
            minutes = round((end or 0) / 60)
        found[sid] = {
            "id": sid, "title": re.sub(r"\s+", " ", row["title"] or row["url"] or row["archive_url"] or sid).strip(),
            "site": key, "language": by_language.most_common(1)[0][0], "chars": chars, "matches": hits,
            "density": hits * 1000 / chars, "org_mentions": sum(mentions[u["passage_id"]] for u in units),
            "own_site": own_site(key, org_forms), "parliament": is_parliament(key),
            "timecoded": len(timed), "minutes": minutes, "readers_done": sum(done),
            "test": test, "glossary": sid in glossaries,
            "passages": frozenset(hashlib.sha1(u["text"].encode()).hexdigest()[:16] for u in units),
        }
    return found, left_out


# --------------------------------------------------------------------------- criteria and selection

def criteria_lists(found: dict[str, dict]) -> dict[str, list[str]]:
    """Each criterion's sources, best first. Long sources are in the lists; ``select`` passes them over.

    Parliamentary records and "most matches" rank by matches in all (the key debate is the one that says
    most); European organisations, recordings and "dense" by matches per 1,000 characters (a short,
    focused page or recording gives as much to cite, and a clip, for less reading).
    """
    rich = [s for s in found.values() if s["matches"] >= MIN_MATCHES and not s["test"]]
    by_matches = sorted(rich, key=lambda s: (-s["matches"], s["id"]))
    by_density = sorted(rich, key=lambda s: (-s["density"], s["id"]))
    return {
        TEST: sorted(sid for sid, s in found.items() if s["test"]),
        EUROPE: [s["id"] for s in by_density if s["own_site"] or s["org_mentions"] >= ORG_MENTIONS],
        PARLIAMENT: [s["id"] for s in by_matches if s["parliament"]],
        RECORDING: [s["id"] for s in by_density if s["timecoded"]],
        DENSE: [s["id"] for s in by_density if s["chars"] >= DENSE_MIN][:RICH_TOP],
        MOST: [s["id"] for s in by_matches][:RICH_TOP],
    }


class Copies:
    """The sources taken so far, to tell when another is the same document at a second address: it shares
    ``COPY_SHARE`` of the smaller one's passages, or it has the same title and a length within
    ``COPY_LENGTH`` (the same report cut into passages a few characters apart)."""

    def __init__(self) -> None:
        self.index: dict[str, set] = {}
        self.sizes: dict[str, int] = {}
        self.titles: dict[str, list[tuple[str, int]]] = {}

    @staticmethod
    def _title(s: dict) -> str:
        return re.sub(r"\W+", " ", s.get("title", "")).strip().casefold()

    def add(self, s: dict) -> None:
        passages = s.get("passages", frozenset())
        self.sizes[s["id"]] = len(passages)
        for p in passages:
            self.index.setdefault(p, set()).add(s["id"])
        if self._title(s):
            self.titles.setdefault(self._title(s), []).append((s["id"], s["chars"]))

    def of(self, s: dict) -> str | None:
        """The source taken so far that ``s`` is a copy of, if any."""
        passages = s.get("passages", frozenset())
        shared = Counter(other for p in passages for other in self.index.get(p, ()) if other != s["id"])
        for other, n in sorted(shared.items(), key=lambda kv: (-kv[1], kv[0])):
            if n >= COPY_SHARE * min(len(passages), self.sizes[other]):
                return other
        for other, chars in self.titles.get(self._title(s), []):
            if other != s["id"] and abs(chars - s["chars"]) <= COPY_LENGTH * max(chars, s["chars"]):
                return other
        return None


def select(found: dict[str, dict], lists: dict[str, list[str]], *, size: int = SIZE, reserve: int = RESERVE,
           per_site: int = PER_SITE, max_chars: int = MAX_CHARS) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """The proposal and reserve in order, the criterion whose turn chose each source, and the copies passed
    over (a source whose text is mostly a chosen source's: the same document at two addresses)."""
    chosen, why, sites, copies = [], {}, Counter(), {}
    taken = Copies()
    want = size + reserve

    def fits(sid: str) -> bool:
        s = found[sid]
        if sid in why or sid in copies or s["chars"] > max_chars or sites[s["site"]] >= per_site:
            return False
        other = taken.of(s)
        if other:
            copies[sid] = other
            return False
        return True

    def take(sid: str, criterion: str) -> None:
        chosen.append(sid)
        why[sid] = criterion
        sites[found[sid]["site"]] += 1
        taken.add(found[sid])

    for sid in lists[TEST]:   # the test set is in the demo set by the runbook; already read
        if sid not in why and len(chosen) < want:
            take(sid, TEST)
    cursor = {c: 0 for c in TURNS}
    while len(chosen) < want:
        progress = False
        for criterion in TURNS:
            items = lists[criterion]
            while cursor[criterion] < len(items) and not fits(items[cursor[criterion]]):
                cursor[criterion] += 1
            if cursor[criterion] < len(items) and len(chosen) < want:
                take(items[cursor[criterion]], criterion)
                progress = True
        if not progress:
            break
    return chosen, why, copies


def membership(lists: dict[str, list[str]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for criterion in CRITERIA:
        for sid in lists[criterion]:
            out.setdefault(sid, []).append(criterion)
    return out


def hours(s: dict) -> tuple[float, float]:
    """(reading, tagging and stance) Mac Studio hours for one source."""
    left = max(0, len(READERS) - s["readers_done"])
    reading = s["chars"] / 1000 * READ_SECONDS * left / len(READERS) / 3600
    return reading, s["chars"] / 1000 * TAG_STANCE_SECONDS / 3600


def overlap(ids: list[str], member: dict[str, list[str]]) -> dict[tuple[str, str], int]:
    pairs = Counter()
    for sid in ids:
        crits = member.get(sid, [])
        for a in crits:
            for b in crits:
                pairs[(a, b)] += 1
    return pairs


# --------------------------------------------------------------------------- the sheet

def _line(s: dict, criteria: list[str], organisations_note: str, ticked: bool) -> str:
    reading, tagging = hours(s)
    marks = []
    if s["readers_done"] == len(READERS):
        marks.append("already read")
    elif s["readers_done"]:
        marks.append("read by one reader")
    if s["glossary"]:
        marks.append("glossary")
    labels = []
    for c in criteria:
        if c == EUROPE and organisations_note:
            labels.append(f"{c} ({organisations_note})")
        elif c == RECORDING and s["minutes"] is not None:
            labels.append(f"{c} ({s['minutes']} min)")
        else:
            labels.append(c)
    title = s["title"].replace("[", "(").replace("]", ")").replace("|", "/")
    title = title if len(title) <= 110 else title[:107] + "…"
    return (f"- [{'x' if ticked else ' '}] {s['id']} — {title} · {s['site']} · {s['language']} · "
            f"{s['chars']:,} chars · {s['matches']} matches ({s['density']:.1f} per 1,000) · "
            f"{reading + tagging:.2f} h · {', '.join(labels) or 'no criterion'}"
            + (f" · {', '.join(marks)}" if marks else ""))


def org_note(s: dict) -> str:
    parts = []
    if s["own_site"]:
        parts.append(f"site of {s['own_site']}")
    if s["org_mentions"]:
        parts.append(f"{s['org_mentions']} mentions")
    return ", ".join(parts)


def long_sources(found: dict[str, dict], lists: dict[str, list[str]], chosen: list[str], max_chars: int,
                 limit: int = LONG_LISTED) -> list[str]:
    """Sources over ``max_chars``, the criteria taking turns as in ``select`` (so that the longest books do
    not push out the long parliamentary debates); copies of each other or of a chosen source left out."""
    taken = Copies()
    for sid in chosen:
        taken.add(found[sid])
    longs = {c: [sid for sid in lists[c] if found[sid]["chars"] > max_chars and not found[sid].get("test")]
             for c in TURNS}
    out, seen, cursor = [], set(chosen), {c: 0 for c in TURNS}
    while len(out) < limit and any(cursor[c] < len(longs[c]) for c in TURNS):
        for c in TURNS:
            while cursor[c] < len(longs[c]) and len(out) < limit:
                sid = longs[c][cursor[c]]
                cursor[c] += 1
                if sid in seen or taken.of(found[sid]):
                    continue
                seen.add(sid)
                out.append(sid)
                taken.add(found[sid])
                break
    return out


def render(found: dict[str, dict], lists: dict[str, list[str]], chosen: list[str], why: dict[str, str], *,
           copies: dict[str, str], size: int, per_site: int, max_chars: int, left_out: Counter,
           header: dict) -> str:
    member = membership(lists)
    proposed, kept = chosen[:size], chosen[size:]
    long_ones = long_sources(found, lists, chosen, max_chars)

    def total(ids):
        r = sum(hours(found[sid])[0] for sid in ids)
        t = sum(hours(found[sid])[1] for sid in ids)
        return r, t

    pr, pt = total(proposed)
    rr, rt = total(kept)
    already = sum(1 for sid in proposed if found[sid]["readers_done"] == len(READERS))
    lines = [
        f"# Demo set shortlist, {header['date']}",
        "",
        "From `scripts/demo_shortlist.py` (no model; the database opened read-only). Decision D2 (b): the demo",
        "set is read, tagged, checked and reviewed in full before the rest of English (docs/ORCHESTRATION.md,",
        "section 5 and S3 step 3).",
        "",
        "**How to use.** The proposal is ticked, the reserve is not. Untick what should not be in the demo set,",
        "tick what should (from the reserve or the long sources). Keep each line's id as it is. Then:",
        "",
        "```bash",
        f".venv/bin/python scripts/demo_shortlist.py ticked {header['sheet']}",
        "```",
        "",
        "which writes `data/reports/demo-set.txt` for `python -m archive read --both --sources-file …` and",
        "`scripts/reading_order.py --first …`. Sources already read cost no reading; `read --both` skips them.",
        "",
        "Each line: id — title · website · main language · characters · exact matches (per 1,000 characters) ·",
        "Mac Studio hours (reading still to do, tagging and the stance pass) · the criteria it meets · marks.",
        "",
        "## Summary",
        "",
        f"- Language {header['language']}, prompt {header['prompt']}, readers {', '.join(header['readers'])}.",
        f"- Proposed: {len(proposed)} sources, {sum(found[s]['chars'] for s in proposed):,} characters, "
        f"{already} already read by both readers. Mac Studio about **{pr + pt:.0f} h**: reading {pr:.0f} h "
        f"({READ_SECONDS} s per 1,000 characters for both readers), tagging and stance {pt:.0f} h "
        f"({TAG_STANCE_SECONDS} s).",
        f"- Reserve: {len(kept)} sources, {sum(found[s]['chars'] for s in kept):,} characters, about "
        f"{rr + rt:.0f} h (reading {rr:.0f} h, tagging and stance {rt:.0f} h).",
        f"- Balance: at most {per_site} sources per website (on a platform, per channel or account); sources "
        f"over {max_chars:,} characters are not proposed ({len(long_ones)} of them listed at the end, the "
        "criteria taking turns); "
        f"{len(copies)} copies passed over (most of their text is a chosen source's: one document at two "
        "addresses).",
        f"- Holdout test-set sources: {header['holdout']} (in the demo set by the runbook, never listed here; "
        "already read). pilot-v1 sources: all left out.",
        "",
        "| Criterion | Sources that meet it | In the proposal | Chosen on its turn | In the reserve |",
        "|---|---:|---:|---:|---:|",
    ]
    for c in CRITERIA:
        lines.append(f"| {c} | {len(lists[c])} | {sum(1 for s in proposed if c in member.get(s, []))} | "
                     f"{sum(1 for s in proposed if why[s] == c)} | {sum(1 for s in kept if c in member.get(s, []))} |")
    pairs = overlap(proposed, member)
    lines += ["", "Overlap in the proposal (sources meeting both criteria; the diagonal: meeting the row's):", "",
              "| | " + " | ".join(CRITERIA) + " |", "|---|" + "---:|" * len(CRITERIA)]
    for a in CRITERIA:
        lines.append(f"| {a} | " + " | ".join(str(pairs[(a, b)]) for b in CRITERIA) + " |")
    by_count = Counter(len(member.get(s, [])) for s in proposed)
    lines += ["", "Criteria per proposed source: " + ", ".join(f"{n} criteria: {by_count[n]}" for n in sorted(by_count)),
              "", "Left out before ranking: " + "; ".join(f"{k} {v}" for k, v in sorted(left_out.items())), ""]
    sections = ((f"Proposed ({len(proposed)})", proposed, True),
                (f"Reserve ({len(kept)})", kept, False),
                (f"Long sources, not proposed ({len(long_ones)}; over {max_chars:,} characters)", long_ones, False))
    for title, ids, ticked in sections:
        lines += [f"## {title}", ""]
        for sid in ids:
            s = found[sid]
            lines.append(_line(s, member.get(sid, []), org_note(s), ticked))
        lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- the ticked sheet

TICK = re.compile(r"^\s*[-*]\s*\[([ xX])\]\s*`?(src_[0-9A-Za-z]+)`?(.*)$")


def ticked_ids(text: str) -> list[tuple[str, str]]:
    """(id, rest of the line) for each ticked box, in sheet order, each id once."""
    out, seen = [], set()
    for line in text.splitlines():
        m = TICK.match(line)
        if m and m.group(1) in "xX" and m.group(2) not in seen:
            seen.add(m.group(2))
            out.append((m.group(2), m.group(3).strip(" —-")))
    return out


def sources_file_text(sheet: Path, picked: list[tuple[str, str]]) -> str:
    lines = [f"# demo set: {len(picked)} sources ticked in {sheet.name} ({time.strftime('%Y-%m-%d %H:%M')})",
             "# for: python -m archive read --both --sources-file THIS; reading_order.py --first THIS"]
    for sid, rest in picked:
        note = re.sub(r"\s+", " ", rest)[:160]
        lines.append(f"{sid}  # {note}" if note else sid)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- command line

def build(args: argparse.Namespace) -> int:
    out = args.out or paths.reports_dir() / f"demo-shortlist-{time.strftime('%Y-%m-%d')}.md"
    if out.exists() and not args.force:
        print(f"{out} exists and may carry Sérgio's ticks: not overwritten (--force to replace it)", file=sys.stderr)
        return 2
    cfg = load_models_config()
    models = list(dict.fromkeys(cfg.model_for(role) for role in READERS))
    prompt = read.load_prompt(args.prompt)
    conn = connect_read_only(args.db or paths.database_path())
    started = time.monotonic()
    try:
        pilot, dev, holdout = hidden_sources(conn, args.pilot, args.testset)
        glossaries = set()
        if args.glossaries and args.glossaries.exists():
            try:
                glossaries = keepers_of(conn, sources_from_file(args.glossaries))
            except SelectionError as exc:
                raise SystemExit(str(exc))
        additions = sorted(args.registry.parent.glob("registry_additions_*.json"))
        organisations = european_organisations(conn, args.registry, additions)
        found, left_out = gather(conn, language=args.language, prompt=prompt, models=models, pilot=pilot,
                                 dev=dev, holdout=holdout, glossaries=glossaries, organisations=organisations,
                                 log=lambda line: print(line, file=sys.stderr, flush=True))
    finally:
        conn.close()
    lists = criteria_lists(found)
    chosen, why, copies = select(found, lists, size=args.size, reserve=args.reserve, per_site=args.per_site,
                                 max_chars=args.max_chars)
    header = {"date": time.strftime("%d %B %Y").lstrip("0"), "sheet": str(out), "language": args.language,
              "prompt": prompt.version, "readers": models, "holdout": len(holdout)}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(render(found, lists, chosen, why, copies=copies, size=args.size, per_site=args.per_site,
                          max_chars=args.max_chars, left_out=left_out, header=header), encoding="utf-8")
    tmp.replace(out)
    member = membership(lists)
    proposed = chosen[:args.size]
    reading = sum(hours(found[s])[0] for s in proposed)
    tagging = sum(hours(found[s])[1] for s in proposed)
    print(f"European registry organisations in the database: {len(organisations)}")
    print(f"listed: {len(found)} sources; left out: {dict(sorted(left_out.items()))}")
    for c in CRITERIA:
        print(f"{c}: {len(lists[c])} meet it, {sum(1 for s in proposed if c in member.get(s, []))} in the proposal")
    print(f"proposed {len(proposed)}, reserve {len(chosen) - len(proposed)}; proposal "
          f"{sum(found[s]['chars'] for s in proposed):,} characters, about {reading + tagging:.0f} MS h "
          f"(reading {reading:.0f}, tagging and stance {tagging:.0f}); {time.monotonic() - started:.0f} s")
    print(f"sheet: {out}")
    return 0


def ticked(args: argparse.Namespace) -> int:
    picked = ticked_ids(args.sheet.read_text(encoding="utf-8"))
    if not picked:
        print(f"nothing ticked in {args.sheet}: no sources file written", file=sys.stderr)
        return 2
    out = args.out or paths.reports_dir() / "demo-set.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(sources_file_text(args.sheet, picked), encoding="utf-8")
    tmp.replace(out)
    print(f"{len(picked)} sources: {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="write the shortlist sheet")
    b.add_argument("--db", type=Path, help="the archive database, opened read-only (default: $SOGICE_DATA_DIR/archive.db)")
    b.add_argument("--language", default="en")
    b.add_argument("--prompt", default=read.DEFAULT_PROMPT, help="reading prompt version (default: %(default)s)")
    b.add_argument("--size", type=int, default=SIZE)
    b.add_argument("--reserve", type=int, default=RESERVE)
    b.add_argument("--per-site", type=int, default=PER_SITE)
    b.add_argument("--max-chars", type=int, default=MAX_CHARS)
    b.add_argument("--pilot", type=Path, default=ROOT / "evaluation" / "pilot-v1.json")
    b.add_argument("--testset", type=Path, default=ROOT / "evaluation" / "testset_2026-11-10.json")
    b.add_argument("--glossaries", type=Path, default=paths.reports_dir() / "glossaries.txt")
    b.add_argument("--registry", type=Path, default=ROOT / "seeds" / "Entity_Registry_v1.1.md")
    b.add_argument("--out", type=Path, help="the sheet (default: data/reports/demo-shortlist-<date>.md)")
    b.add_argument("--force", action="store_true", help="replace an existing sheet (its ticks are lost)")
    t = sub.add_parser("ticked", help="turn a ticked sheet into a sources file")
    t.add_argument("sheet", type=Path)
    t.add_argument("--out", type=Path, help="the sources file (default: data/reports/demo-set.txt)")
    args = parser.parse_args(argv)
    return build(args) if args.command == "build" else ticked(args)


if __name__ == "__main__":
    sys.exit(main())
