"""Search an open model's training data for the lexicon's terms and the registry's organisations.

    .venv/bin/python scripts/training_data_search.py counts  --dry-run   # what would be sent
    .venv/bin/python scripts/training_data_search.py counts              # exact counts, then the context share
    .venv/bin/python scripts/training_data_search.py sample              # random documents for specific labels
    .venv/bin/python scripts/training_data_search.py sheet               # compare addresses, write the review sheet
    .venv/bin/python scripts/training_data_search.py ticked SHEET.md     # the ticked addresses, for queue-add

Sérgio's question (26 Nov 2026, D35): does OLMo's training data contain SOGICE material, and can we
review it and see what to add to the archive? The data is released but too large to download, so this
uses Ai2's infini-gram API, the service behind OLMoTrace (service and index: ``training_data`` in
``config/models.yaml``). Only public vocabulary is sent: the labels of the lexicon's term concepts (not
``reference`` or ``boundary``) and the names of the registry's curated organisations (the seed and
Sérgio's additions). Never a person's name, never source text.

1. ``counts``: the exact count of each label in several forms (as stored, lower case, first letter
   capital, every word capital; each with and without a leading space, because the tokenizer gives a
   word after a space another token than one at the start of a line).
2. ``sample``: up to 20 random documents for each label found, except slurs and hate speech: the
   page's address and crawl date (Common Crawl), the part of the training mix, and about 60 tokens
   either side of the match. One request per label.
3. ``sheet``: the *context share* of each label: the part of its sampled documents whose text around
   the match (the label itself left out) has a word naming sexual orientation or gender identity, in
   any of the archive's languages. A label that names one itself ("ex-gay") counts as in context. A
   label that is an everyday word or another acronym (SSA: the US Social Security Administration) has
   a low share; a label with a share of at least 0.5 is *specific*. The counts report gets the shares;
   the review sheet lists the documents of the specific labels, each address compared with the
   archive's sources (``archive/urls.py`` identity keys): already held, a new page on a site the
   archive knows, or a new site, with a box to tick. ``ticked`` lists the ticked addresses for
   ``python -m archive queue-add --file``. The archive then fetches and preserves its own copy:
   nothing from the training data becomes evidence.

The API also counts a label near other words (``count_cnf``), but not for this: the anchor words occur
millions of times, the server then searches a subsample and extrapolates, and rare labels came out at
0 (26-27 Nov 2026: "sexual orientation change efforts", 8,287 occurrences, none near "gay" or
"homosexual"; with a larger subsample, 61,057, seven times the label's own count).

Every request waits at least half a second after the last one; a failed request is retried once, then
recorded as failed. Results are cached, so a step can be run again without resending. Everything goes
to ``data/reports/training-data/<index>/``: the snippets quote outside text, so it is never committed.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from archive import paths, urls  # noqa: E402
from archive.config import parse_simple_yaml  # noqa: E402

ROOT = paths.REPO_ROOT

# Words that name sexual orientation or gender identity, in the archive's languages: a sampled
# document with one of them near the match (the label itself left out) is in a SOGICE context.
CONTEXT_WORDS = re.compile(r"(?<!\w)(?:" + "|".join([
    r"gays?", r"lesbi\w*", r"homos+e[xk]s?u\w*", r"omosessu\w*", r"homofil\w*", r"bis+e[xk]s?u\w*",
    r"lgbt\w*", r"lgtb\w*", r"glbt\w*", r"queer\w*",
    r"trans-?(?:gender|gend|sexu|exu|género|genero)\w*",
    r"trans (?:people|persons?|wom[ae]n|m[ae]n|youth|kids|children|identit\w*)",
    r"same[- ]sex", r"sexual (?:orientation|minorit\w*)", r"gender (?:identit\w*|dysphori\w*)",
    r"orientation sexuelle", r"identité de genre", r"orienta[çc][ãa]o sexual",
    r"identidade de g[éê]nero", r"orientación sexual", r"identidad de género",
    r"orientamento sessuale", r"identità di genere", r"sexuelle orientierung", r"geschlechtsidentität",
    r"seksuell orientering", r"kjønnsidentitet", r"seksuele oriëntatie", r"genderidentiteit"]) + r")",
    re.IGNORECASE)
MIN_SHARE = 0.5
DOCS_PER_LABEL = 20
CONTEXT_TOKENS = 60
NO_SAMPLE_NOTATIONS = {"slur", "hate-speech"}
PAUSE = 0.5
USER_AGENT = "sogice-archive-research/1.0 (training-data term counts)"


@dataclass(frozen=True)
class Item:
    """One label or organisation name to look for."""
    kind: str        # 'term' or 'organization'
    owner: str       # concept or entity id
    owner_label: str
    label: str
    language: str
    notation: str    # concept notation; 'organization' for names


def forms(label: str) -> list[str]:
    """The case and spacing forms of a label, most likely first, without repeats."""
    cased = [label, label.lower(), label[:1].upper() + label[1:],
             " ".join(w[:1].upper() + w[1:] for w in label.split(" "))]
    out: list[str] = []
    for prefix in (" ", ""):
        for text in cased:
            if prefix + text not in out:
                out.append(prefix + text)
    return out


def load_items(conn: sqlite3.Connection) -> list[Item]:
    """Term labels (all languages) and curated organisation names, as the method above says."""
    items = [Item("term", cid, pref, label, lang, notation or "")
             for cid, pref, label, lang, notation in conn.execute("""
        SELECT c.id, c.pref_label, l.label, l.language, c.notation
          FROM concept c JOIN concept_label l ON l.concept_id = c.id
         WHERE c.scheme = 'term' AND coalesce(c.notation, '') NOT IN ('reference', 'boundary')
           AND c.review_state NOT IN ('rejected', 'superseded')
           AND l.review_state NOT IN ('rejected', 'superseded')
         ORDER BY c.id, l.label""")]
    # Curated organisations: the Entity Registry seed (the only ones with a description) and
    # Sérgio's later additions (seeds/registry_additions_*.json); not the readers' proposals.
    curated = {e["id"] for f in sorted((ROOT / "seeds").glob("registry_additions_*.json"))
               for e in json.loads(f.read_text(encoding="utf-8")).get("entities", [])
               if isinstance(e, dict) and "id" in e}
    for eid, name, label, created in conn.execute("""
        SELECT e.id, e.label, v.label, e.created_at FROM entity e JOIN entity_variant v ON v.entity_id = e.id
         WHERE e.kind = 'organization' AND e.review_state NOT IN ('rejected', 'superseded')
           AND v.review_state NOT IN ('rejected', 'superseded')
           AND (e.description IS NOT NULL OR e.id IN (SELECT value FROM json_each(?)))
         ORDER BY e.id, v.label""", (json.dumps(sorted(curated)),)):
        items.append(Item("organization", eid, name, label, "", "organization"))
    seen: set[tuple[str, str]] = set()
    unique = []
    for item in items:
        if (item.owner, item.label) not in seen:
            seen.add((item.owner, item.label))
            unique.append(item)
    return unique


class Api:
    """The infini-gram API with a cache, a pause between requests and one retry.

    Two request styles: Ai2's (``ai2``: POST {service}/{index}/{route}, the service behind OLMoTrace) and
    the original infini-gram's (``infini-gram``, also infini-gram mini: POST {service}/ with the index and
    the query type in the body; an ``error`` key in the reply is a failure)."""

    def __init__(self, service: str, index: str, cache: Path, dry_run: bool = False, style: str = "ai2"):
        self.service, self.index, self.cache_path, self.dry_run = service.rstrip("/"), index, cache, dry_run
        self.style = style
        self.cache: dict[str, dict] = {}
        if cache.exists():
            # split on newlines only: splitlines() also splits on U+2028, U+0085 and the like, which
            # documents contain and the cache keeps as they are (ensure_ascii=False)
            for line in cache.read_text(encoding="utf-8").split("\n"):
                if not line:
                    continue
                row = json.loads(line)
                if "failed" not in row["response"]:   # a failure is tried again on the next run
                    self.cache[row["key"]] = row["response"]
        self.sent = 0
        self._last = 0.0

    def post(self, route: str, body: dict) -> dict:
        key = route + " " + json.dumps(body, sort_keys=True, ensure_ascii=False)
        if key in self.cache:
            return self.cache[key]
        self.sent += 1
        if self.dry_run:
            return {"dry_run": True}
        response: dict = {}
        for attempt in (1, 2):
            wait = self._last + PAUSE - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            if self.style == "ai2":
                url, data = f"{self.service}/{self.index}/{route}", body
            else:
                url, data = self.service + "/", {"index": self.index, "query_type": route, **body}
            request = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), method="POST",
                                             headers={"Content-Type": "application/json",
                                                      "User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=300) as reply:
                    response = json.loads(reply.read().decode("utf-8"))
                if isinstance(response, dict) and "error" in response:
                    response = {"failed": f"error: {response['error']}"[:500]}
                    if attempt == 1:
                        time.sleep(5)
                    continue
                break
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                response = {"failed": f"{type(exc).__name__}: {exc}"}
                if attempt == 1:
                    time.sleep(5)
            finally:
                self._last = time.monotonic()
        with self.cache_path.open("a", encoding="utf-8") as out:
            out.write(json.dumps({"key": key, "response": response}, ensure_ascii=False) + "\n")
        self.cache[key] = response
        return response


def count_items(api: Api, items: list[Item], log=print) -> dict[tuple[str, str], dict]:
    """The exact count of every form of every item; the most frequent form is the one sampled."""
    results: dict[tuple[str, str], dict] = {}
    for n, item in enumerate(items, 1):
        counts, failed = {}, []
        for form in forms(item.label):
            reply = api.post("count", {"query": form})
            if "failed" in reply:
                failed.append(form)
                continue
            counts[form] = int(reply.get("count") or 0)
        best = max(counts, key=lambda f: counts[f], default=None)
        results[(item.owner, item.label)] = {
            "forms": counts, "failed": failed, "total": sum(counts.values()),
            "best_form": best, "best_count": counts.get(best, 0)}
        if n % 50 == 0:
            log(f"  {n} of {len(items)} labels, {api.sent} requests sent")
    return results


def to_sample(item: Item, result: dict) -> bool:
    """Every label found, except slurs and hate speech."""
    return item.notation not in NO_SAMPLE_NOTATIONS and result.get("best_count", 0) > 0


def in_context(snippet: str, span: str | None) -> bool:
    """A word naming orientation or gender identity in the snippet, the matched label left out."""
    rest = re.sub(re.escape(span.strip()), " ", snippet, flags=re.IGNORECASE) if span and span.strip() else snippet
    return bool(CONTEXT_WORDS.search(rest))


def context_share(item: Item, docs: list[dict]) -> float | None:
    """The part of the sampled documents in context; 1.0 for a label that names orientation or gender
    identity itself; None when no document with text was sampled."""
    if CONTEXT_WORDS.search(item.label):
        return 1.0
    read = [d for d in docs if "failed" not in d and not d.get("blocked") and d.get("snippet")]
    if not read:
        return None
    return sum(bool(d.get("context")) for d in read) / len(read)


def specific(item: Item, docs: list[dict]) -> bool:
    share = context_share(item, docs)
    return item.notation not in NO_SAMPLE_NOTATIONS and share is not None and share >= MIN_SHARE


def owner_totals(items: list[Item], results: dict) -> dict[str, int]:
    """Occurrences per concept or organisation: the sum over its labels, leaving out a label that
    contains another of its labels (those occurrences are already counted by the shorter one)."""
    by_owner: dict[str, list[Item]] = {}
    for item in items:
        by_owner.setdefault(item.owner, []).append(item)
    totals = {}
    for owner, group in by_owner.items():
        labels = [i.label for i in group]
        total = 0
        for item in group:
            low = item.label.lower()
            if any(other.lower() != low and re.search(r"(?<!\w)" + re.escape(other.lower()) + r"(?!\w)", low)
                   for other in labels):
                continue
            total += results.get((owner, item.label), {}).get("total", 0)
        totals[owner] = total
    return totals


def doc_fields(doc: dict) -> dict:
    """Address, crawl date and part of the training mix of one sampled document."""
    meta = doc.get("metadata") or {}
    inner = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    deepest = inner.get("metadata") if isinstance(inner.get("metadata"), dict) else {}
    url = date = None
    for layer in (deepest, inner, meta):
        url = url or layer.get("WARC-Target-URI") or layer.get("url") or layer.get("source_url")
        date = date or layer.get("WARC-Date") or layer.get("date") or layer.get("created")
    path = str(meta.get("path") or "")
    part = path.split("/sources/", 1)[1].split("/", 1)[0] if "/sources/" in path else path.split("/", 1)[0]
    return {"url": url, "crawled": str(date)[:10] if date else None, "part": part or None,
            "doc": doc.get("documentIndex"), "blocked": bool(doc.get("blocked")),
            "snippet": " ".join(str(doc.get("textSnippet") or "").split())}


def sample_item(api: Api, item: Item, result: dict) -> list[dict]:
    form = result["best_form"]
    reply = api.post("attribution", {
        "response": form, "maximumFrequency": 10 ** 13, "maximumDocumentsPerSpan": DOCS_PER_LABEL,
        "maximumSpanDensity": 1, "minimumSpanLength": 1, "maximumContextLength": CONTEXT_TOKENS,
        "maximumContextLengthLong": CONTEXT_TOKENS, "maximumContextLengthSnippet": CONTEXT_TOKENS})
    if "failed" in reply:
        return [{"failed": reply["failed"]}]
    spans = reply.get("spans") or []
    if not spans:
        return []
    span = max(spans, key=lambda s: s.get("length", 0))
    whole = span.get("text", "").strip() == form.strip()
    docs = []
    for d in span.get("documents") or []:
        fields = doc_fields(d)
        docs.append({**fields, "span": span.get("text"), "whole_label": whole,
                     "context": in_context(fields["snippet"], span.get("text") or form)})
    return docs


def archive_addresses(conn: sqlite3.Connection) -> tuple[set[str], set[str]]:
    """Identity keys and hosts of every address the archive holds or has queued."""
    keys, hosts = set(), set()
    rows = conn.execute("SELECT url FROM source WHERE url IS NOT NULL UNION SELECT url FROM source_target")
    for (url,) in rows:
        ref = urls.parse_wayback(url)
        url = ref.original_url if ref else url
        try:
            keys.add(urls.identity_key(url))
            hosts.add(urls.host_of(url))
        except urls.UrlError:
            continue
    return keys, hosts


def classify(url: str | None, keys: set[str], hosts: set[str]) -> str:
    if not url:
        return "no address"
    try:
        key, host = urls.identity_key(url), urls.host_of(url)
    except urls.UrlError:
        return "no address"
    if key in keys:
        return "held"
    return "known site" if host in hosts else "new site"


def ticked(sheet: str) -> list[str]:
    """Addresses whose box is ticked in a review sheet ("- [x] <url> ...")."""
    out = []
    for line in sheet.splitlines():
        match = re.match(r"\s*- \[[xX]\] <?(https?://[^\s>]+)>?", line)
        if match and match.group(1) not in out:
            out.append(match.group(1))
    return out


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def settings(name: str) -> dict:
    data = parse_simple_yaml((ROOT / "config" / "models.yaml").read_text(encoding="utf-8"))
    section = (data.get("training_data") or {}).get(name)
    if not isinstance(section, dict) or not section.get("service") or not section.get("index"):
        raise SystemExit(f"config/models.yaml: training_data.{name} needs service and index")
    return section


def sample_key(item: Item) -> str:
    return f"{item.owner}\t{item.label}"


def write_counts(out: Path, items: list[Item], results: dict, total_tokens: int | None,
                 samples: dict | None = None) -> Path:
    shares = {}
    if samples is not None:
        shares = {(i.owner, i.label): context_share(i, samples.get(sample_key(i), [])) for i in items}
    is_specific = {(i.owner, i.label) for i in items if samples is not None and specific(i, samples.get(sample_key(i), []))}
    totals = owner_totals(items, results)
    specific_totals = owner_totals([i for i in items if (i.owner, i.label) in is_specific], results)
    per_b = (lambda n: f"{n / total_tokens * 1e9:.3f}") if total_tokens else (lambda n: "")
    lines = [f"# Counts in the training data ({out.name})", "",
             f"Index tokens: {total_tokens or 'unknown'}. Counts are exact token-sequence matches, case-sensitive,",
             "summed over each label's forms (a label inside another label of the same concept is counted once).",
             "Per billion: occurrences per 10^9 tokens.", ""]
    if samples is None:
        lines += ["Context shares come with the review sheet (`sheet`).", ""]
    else:
        lines += [f"In context: of the documents sampled for the label (up to {DOCS_PER_LABEL}, at random), the part",
                  "with a word naming sexual orientation or gender identity near the match. Specific: a share of",
                  f"at least {MIN_SHARE}, slurs and hate speech left out. \"Specific labels\" sums only those, so an",
                  "acronym with another meaning (SSA) or an everyday word does not swell a concept's count.", ""]
    lines += ["## By concept or organisation", "",
              "| Kind | Concept / organisation | Notation | All labels | Per billion | Specific labels |",
              "|---|---|---|---:|---:|---:|"]
    owners: dict[str, Item] = {}
    for item in items:
        owners.setdefault(item.owner, item)
    for owner, item in sorted(owners.items(), key=lambda kv: (-specific_totals.get(kv[0], 0), -totals.get(kv[0], 0))):
        spec = f"{specific_totals.get(owner, 0):,}" if samples is not None else ""
        lines.append(f"| {item.kind} | {item.owner_label} | {item.notation} | {totals[owner]:,} | "
                     f"{per_b(totals[owner])} | {spec} |")
    lines += ["", "## By label", "",
              "| Label | Lang | Concept / organisation | Notation | Occurrences | Most frequent form | Sampled | In context | Specific |",
              "|---|---|---|---|---:|---|---:|---:|---|"]
    for item in sorted(items, key=lambda i: -results.get((i.owner, i.label), {}).get("total", 0)):
        r = results.get((item.owner, item.label), {})
        docs = (samples or {}).get(sample_key(item), [])
        share = shares.get((item.owner, item.label))
        failed = f" (failed: {', '.join(r['failed'])})" if r.get("failed") else ""
        lines.append(f"| {item.label} | {item.language} | {item.owner_label} | {item.notation} | {r.get('total', 0):,}{failed} | "
                     f"`{r.get('best_form') or ''}` | {len([d for d in docs if 'failed' not in d]) or ''} | "
                     f"{'' if share is None else f'{share:.2f}'} | {'yes' if (item.owner, item.label) in is_specific else ''} |")
    path = out / "counts.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_sheet(out: Path, items: list[Item], samples: dict, keys: set[str], hosts: set[str]) -> Path:
    pages: dict[str, dict] = {}
    unaddressed = []
    for item in items:
        docs = samples.get(sample_key(item), [])
        if not specific(item, docs):
            continue
        for d in docs:
            if "failed" in d or d.get("blocked"):
                continue
            if not d.get("url"):
                unaddressed.append((item.label, d))
                continue
            page = pages.setdefault(d["url"], {**d, "labels": []})
            if item.label not in page["labels"]:
                page["labels"].append(item.label)
    groups: dict[str, dict[str, list[dict]]] = {"new site": {}, "known site": {}, "held": {}}
    for url, page in pages.items():
        status = classify(url, keys, hosts)
        if status == "no address":
            unaddressed.append((", ".join(page["labels"]), page))
            continue
        groups[status].setdefault(urls.host_of(url), []).append(page)
    lines = [f"# Review sheet: training data ({out.name})", "",
             "Pages from the training data that use the lexicon's specific terms or name a curated organisation",
             f"(up to {DOCS_PER_LABEL} random documents per specific label). Tick a box (`- [x]`) to add the page to the",
             "archive's queue; the archive then fetches and preserves its own copy (`training_data_search.py ticked`",
             "and `archive queue-add`). Snippets quote the training data as crawled: a lead, not a finding. This",
             "file is never committed.", "",
             f"Pages: {sum(len(v) for g in groups.values() for v in g.values())} with an address "
             f"({sum(len(v) for v in groups['new site'].values())} on new sites, "
             f"{sum(len(v) for v in groups['known site'].values())} new pages on known sites, "
             f"{sum(len(v) for v in groups['held'].values())} already held); {len(unaddressed)} without one.", ""]
    titles = {"new site": "New sites", "known site": "New pages on sites the archive knows", "held": "Already held"}
    for status in ("new site", "known site", "held"):
        sites = groups[status]
        lines += [f"## {titles[status]}", ""]
        for host, site_pages in sorted(sites.items(), key=lambda kv: (-len({l for p in kv[1] for l in p["labels"]}), kv[0])):
            labels = sorted({l for p in site_pages for l in p["labels"]})
            lines += [f"### {host} ({len(site_pages)} pages; {', '.join(labels)})", ""]
            for p in sorted(site_pages, key=lambda p: p["url"]):
                box = "- [ ]" if status != "held" else "-"
                lines.append(f"{box} <{p['url']}> crawled {p.get('crawled') or '?'}, {p.get('part') or '?'}; "
                             f"terms: {', '.join(p['labels'])}")
                lines.append(f"  > {p['snippet'][:800]}")
            lines.append("")
    if unaddressed:
        lines += ["## Without an address", ""]
        for label, d in unaddressed:
            lines.append(f"- {d.get('part') or '?'} document {d.get('doc')}; term: {label}")
            lines.append(f"  > {d['snippet'][:800]}")
    path = out / "review-sheet.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("step", choices=["counts", "sample", "sheet", "ticked"])
    parser.add_argument("sheet_file", nargs="?", type=Path, help="for 'ticked': the review sheet")
    parser.add_argument("--corpus", default="olmo31_32b", help="a training_data entry in config/models.yaml")
    parser.add_argument("--db", type=Path, default=paths.database_path())
    parser.add_argument("--dry-run", action="store_true", help="count the requests that would be sent; send none")
    parser.add_argument("--limit", type=int, help="only the first N labels (a trial)")
    args = parser.parse_args(argv)

    if args.step == "ticked":
        if not args.sheet_file:
            parser.error("ticked needs the review sheet")
        print("\n".join(ticked(args.sheet_file.read_text(encoding="utf-8"))))
        return 0

    cfg = settings(args.corpus)
    out = paths.reports_dir() / "training-data" / cfg["index"]
    out.mkdir(parents=True, exist_ok=True)
    api = Api(cfg["service"], cfg["index"], out / "cache.jsonl", dry_run=args.dry_run)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    items = load_items(conn)[: args.limit] if args.limit else load_items(conn)
    log = lambda line: print(line, file=sys.stderr, flush=True)  # noqa: E731

    log(f"{len(items)} labels ({sum(i.kind == 'term' for i in items)} term labels, "
        f"{sum(i.kind == 'organization' for i in items)} organisation names); index {cfg['index']}")
    results = count_items(api, items, log)
    total = api.post("count", {"query": ""}).get("count")
    if args.step == "counts":
        if args.dry_run:
            log(f"dry run: {api.sent} count requests would be sent")
            return 0
        (out / "counts.json").write_text(json.dumps(
            {f"{o}\t{l}": r for (o, l), r in results.items()}, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"report: {write_counts(out, items, results, total)}; {api.sent} requests sent")
        return 0

    if args.step == "sample":
        chosen = [i for i in items if to_sample(i, results[(i.owner, i.label)])]
        log(f"{len(chosen)} labels to sample (found, no slurs or hate speech)")
        samples = {}
        for n, item in enumerate(chosen, 1):
            samples[sample_key(item)] = sample_item(api, item, results[(item.owner, item.label)])
            if n % 25 == 0:
                log(f"  {n} of {len(chosen)} sampled, {api.sent} requests sent")
        if args.dry_run:
            log(f"dry run: {api.sent} requests would be sent")
            return 0
        (out / "samples.json").write_text(json.dumps(samples, ensure_ascii=False, indent=1), encoding="utf-8")
        failed = sum(1 for docs in samples.values() if any("failed" in d for d in docs))
        log(f"samples: {out / 'samples.json'}; {api.sent} requests sent; {failed} labels failed (run again to retry)")
        return 0

    samples = json.loads((out / "samples.json").read_text(encoding="utf-8"))
    keys, hosts = archive_addresses(conn)
    log(f"report: {write_counts(out, items, results, total, samples)}")
    log(f"review sheet: {write_sheet(out, items, samples, keys, hosts)}; "
        f"{sum(specific(i, samples[sample_key(i)]) for i in items if sample_key(i) in samples)} specific labels "
        f"of {len(samples)} sampled")   # a label never found is not counted, even one naming orientation
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
