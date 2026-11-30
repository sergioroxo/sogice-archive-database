"""How much of an open training corpus is SOGICE material: an estimate from the lexicon's terms.

    .venv/bin/python scripts/training_data_prevalence.py run pile c4      # count, sample, estimate
    .venv/bin/python scripts/training_data_prevalence.py run --all        # every corpus in config/models.yaml
    .venv/bin/python scripts/training_data_prevalence.py report           # the table across corpora, again

Sérgio's question (27 Nov 2026, D35): how much of the data open models are trained on can be taken to be
about SOGICE? The corpora are searched through the infini-gram APIs (``training_data`` in
``config/models.yaml``); nothing is downloaded, and only the lexicon's labels and the curated
organisations' names are sent (as in ``training_data_search.py``).

For each corpus:

1. Count each label in its case forms (the occurrences, not the documents).
2. For each label found (not slurs or hate speech), up to 10 random documents that contain its most
   frequent form, each up to 10,000 tokens (``search_docs``; one request per label). Random occurrences,
   so a document with many occurrences is drawn more often; the estimate corrects for that.
3. A label is *specific* when at least half of its sampled occurrences have a word naming sexual
   orientation or gender identity within 400 characters (the label itself left out; any of the
   archive's languages), or when it names one itself.
4. A sampled document is *SOGICE-related* when any specific label in it has such a word nearby. Each
   document counts once however many specific labels and occurrences it holds: an occurrence weighs
   1/M, M being the specific-label occurrences in its document. The estimate of SOGICE-related documents
   is the sum over specific labels of occurrences x the mean of (related / M) over the label's sample;
   a bootstrap over the sampled documents gives a 95% range.

What it cannot see: SOGICE material that uses none of the lexicon's labels (so the estimate is a lower
bound, and grows with the lexicon), occurrences in forms other than the case forms counted (all
capitals, inflections not in the lexicon), and the rest of a document longer than 10,000 tokens.
Labels that are not specific (SSA, everyday words) are left out of the estimate altogether.

Two measures. *The field*: every specific label, so organisations on every side (Stonewall, ILGA) and
words of the wider debate (gender dysphoria, sexual preference) count: documents in the field the
archive covers. *Change efforts*: only the concepts with a label naming a change effort, a ban on one,
or someone who left homosexuality (``CHANGE_EFFORT``, a rule on the labels that Sérgio can amend);
organisations are left out of it, because a name does not say which side an organisation is on.

Output under ``data/reports/training-data/prevalence/``: per corpus the sampled documents
(``<corpus>/samples.json``, the texts: never committed), each document once with its weak labels
(``<corpus>/documents.jsonl``: a pool to annotate if a classifier is trained later) and the estimate
(``<corpus>/estimate.json``);
``prevalence.md`` compares the corpora. Pages with an address are compared with the archive's sources.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import training_data_search as tds  # noqa: E402
from archive import paths  # noqa: E402
from archive.config import parse_simple_yaml  # noqa: E402

DOCS_PER_LABEL = 10
DISPLAY_TOKENS = 10_000
WINDOW_CHARS = 400
BOOTSTRAP = 1000
SEED = 20261127

# A concept counts toward "change efforts" when one of its term labels matches (any language the lexicon
# holds). A rule on the labels, so it is open to inspection; Sérgio can amend it.
CHANGE_EFFORT = re.compile(
    r"conver(sion|ted)|reparativ|reorient|reintegrat|ex-?gay|ex-?trans|ex-?homosex|ex-?lesb|change efforts?"
    r"|sogice|\bsoce\b|\bgice\b|gay cures?|cure (for )?homosex|pray(ing)? (the|away)|heal(ing|ed)? (from |of )?homosex"
    r"|deliverance from homosex|unwanted (same|homo)|overcom(e|ing|er)|leaving homosex|out of homosex"
    r"|aversi(on|ve) therap|terapi[ae] (di |de |da )?(conver|repar)|thérapies? de conver|konverter|umpol",
    re.IGNORECASE)


def change_effort_items(items: list[tds.Item]) -> list[tds.Item]:
    """Every label of each term concept that has a label naming a change effort (organisations left out)."""
    owners = {i.owner for i in items if i.kind == "term" and CHANGE_EFFORT.search(i.label)}
    return [i for i in items if i.kind == "term" and i.owner in owners]


def corpora() -> dict[str, dict]:
    data = parse_simple_yaml((tds.ROOT / "config" / "models.yaml").read_text(encoding="utf-8"))
    return {k: v for k, v in (data.get("training_data") or {}).items()
            if isinstance(v, dict) and v.get("style") == "infini-gram"}


def case_forms(label: str, spaced: bool) -> list[str]:
    """The label's case forms; with a leading-space copy of each for a BPE tokenizer."""
    if spaced:
        return tds.forms(label)
    out: list[str] = []
    for text in (label, label.lower(), label[:1].upper() + label[1:],
                 " ".join(w[:1].upper() + w[1:] for w in label.split(" "))):
        if text not in out:
            out.append(text)
    return out


def count_labels(api: tds.Api, items: list[tds.Item], spaced: bool, log=print) -> dict[str, dict]:
    results = {}
    for n, item in enumerate(items, 1):
        counts, failed = {}, []
        for form in case_forms(item.label, spaced):
            reply = api.post("count", {"query": form})
            if "failed" in reply:
                failed.append(form)
            else:
                counts[form] = int(reply.get("count") or 0)
        best = max(counts, key=lambda f: counts[f], default=None)
        results[tds.sample_key(item)] = {"forms": counts, "failed": failed, "total": sum(counts.values()),
                                         "best_form": best, "best_count": counts.get(best, 0)}
        if n % 100 == 0:
            log(f"  counted {n} of {len(items)} labels, {api.sent} requests sent")
    return results


def document(doc: dict) -> dict:
    """Text, needle and address of one search_docs document (spans: [text, '0' for the match or None])."""
    spans = doc.get("spans") or []
    text, start, end = "", None, None
    for piece, mark in spans:
        # The pieces are decoded apart and lose the space between two words (Llama-2's tokens carry
        # it): "an" + "affirmation-only approach" + "are". Put it back between two word characters.
        if text and piece and (text[-1].isalnum() and piece[0].isalnum()):
            text += " "
        if mark is not None and start is None:
            start, end = len(text), len(text) + len(piece)
        text += piece
    meta = doc.get("metadata")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError:
            meta = {}
    meta = meta if isinstance(meta, dict) else {}
    inner = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    deepest = inner.get("metadata") if isinstance(inner.get("metadata"), dict) else {}
    url = None
    for layer in (deepest, inner, meta):
        for key in ("WARC-Target-URI", "url", "id"):
            value = layer.get(key)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                url = url or value
    doc_len, disp_len = int(doc.get("doc_len") or 0), int(doc.get("disp_len") or 0)
    return {"doc": doc.get("doc_ix"), "url": url, "part": str(meta.get("path") or "").split("/")[0] or None,
            "blocked": str(doc.get("blocked")) == "True", "whole": disp_len >= doc_len,
            "start": start, "end": end, "text": text}


def sample_label(api: tds.Api, form: str) -> list[dict]:
    reply = api.post("search_docs", {"query": form.strip() if not form.startswith(" ") else form,
                                     "maxnum": DOCS_PER_LABEL, "max_disp_len": DISPLAY_TOKENS})
    if "failed" in reply:
        return [{"failed": reply["failed"]}]
    return [document(d) for d in reply.get("documents") or []]


def window(text: str, start: int, end: int) -> str:
    return text[max(0, start - WINDOW_CHARS): end + WINDOW_CHARS]


def occurrence_in_context(d: dict) -> bool | None:
    if d.get("failed") or d.get("blocked") or d.get("start") is None:
        return None
    return tds.in_context(window(d["text"], d["start"], d["end"]), d["text"][d["start"]:d["end"]])


def share(item: tds.Item, docs: list[dict]) -> float | None:
    if tds.CONTEXT_WORDS.search(item.label):
        return 1.0
    seen = [c for c in (occurrence_in_context(d) for d in docs) if c is not None]
    return sum(seen) / len(seen) if seen else None


def label_pattern(forms: list[str]) -> re.Pattern:
    """A label's forms at the start of a word; the end may run on ("approaches"), as a token match does."""
    alternatives = sorted({f.strip() for f in forms if f.strip()}, key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(re.escape(a) for a in alternatives) + r")")


def doc_weight(text: str, patterns: list[tuple[str, re.Pattern]]) -> tuple[int, bool, list[str]]:
    """M, the specific-label occurrences in the text; whether any of them is in context; the labels."""
    low = text.lower()
    m, related, matched = 0, False, []
    for low_label, pattern in patterns:
        if low_label not in low:
            continue
        for match in pattern.finditer(text):
            m += 1
            if low_label not in matched:
                matched.append(low_label)
            if not related and tds.in_context(window(text, match.start(), match.end()), match.group(0)):
                related = True
    return m, related, matched


def estimate(items: list[tds.Item], counts: dict, samples: dict, rng: random.Random | None = None,
             annotations: dict | None = None) -> dict:
    """The estimate (see the module's docstring). ``annotations``, if given, receives each sampled
    document's weak labels, keyed (label key, position in the sample)."""
    shares = {tds.sample_key(i): share(i, samples.get(tds.sample_key(i), [])) for i in items}
    specific = [i for i in items if i.notation not in tds.NO_SAMPLE_NOTATIONS
                and (shares[tds.sample_key(i)] or 0) >= tds.MIN_SHARE and counts[tds.sample_key(i)]["total"] > 0]
    patterns = [(i.label.lower(), label_pattern(list(counts[tds.sample_key(i)]["forms"]) or [i.label]))
                for i in specific]
    per_label = {}
    for item in specific:
        key = tds.sample_key(item)
        rows = []
        for n, d in enumerate(samples.get(key, [])):
            if d.get("failed") or d.get("blocked") or not d.get("text"):
                continue
            m, related, matched = doc_weight(d["text"], patterns)
            if m == 0:   # the drawn match not found again in the text: judge it by its own window
                related = bool(occurrence_in_context(d))
            rows.append({"m": max(m, 1), "related": related, "url": d.get("url"), "whole": d.get("whole")})
            if annotations is not None:
                annotations[(key, n)] = {"related": related, "m": max(m, 1), "labels": matched}
        if rows:
            per_label[key] = {"occurrences": counts[key]["total"], "rows": rows}
    point = lambda pick: sum(v["occurrences"] * sum(pick(r) / r["m"] for r in v["rows"]) / len(v["rows"])  # noqa: E731
                             for v in per_label.values())
    related_docs, any_docs = point(lambda r: r["related"]), point(lambda _: 1)
    rng = rng or random.Random(SEED)
    boots = []
    for _ in range(BOOTSTRAP):
        total = 0.0
        for v in per_label.values():
            draw = [rng.choice(v["rows"]) for _ in v["rows"]]
            total += v["occurrences"] * sum(r["related"] / r["m"] for r in draw) / len(draw)
        boots.append(total)
    boots.sort()
    by_owner: dict[str, float] = {}
    for item in specific:
        v = per_label.get(tds.sample_key(item))
        if v:
            by_owner[item.owner_label] = by_owner.get(item.owner_label, 0) + \
                v["occurrences"] * sum(r["related"] / r["m"] for r in v["rows"]) / len(v["rows"])
    return {"specific_labels": len(specific), "labels_in_estimate": len(per_label),
            "related_documents": related_docs, "any_specific_documents": any_docs,
            "range": [boots[int(0.025 * len(boots))], boots[int(0.975 * len(boots)) - 1]] if boots else [0, 0],
            "sampled": sum(len(v["rows"]) for v in per_label.values()),
            "sampled_whole": sum(r["whole"] for v in per_label.values() for r in v["rows"]),
            "by_owner": dict(sorted(by_owner.items(), key=lambda kv: -kv[1])),
            "shares": {k: v for k, v in shares.items() if v is not None},
            "related_urls": sorted({r["url"] for v in per_label.values() for r in v["rows"]
                                    if r["related"] and r["url"]})}


def write_documents(path: Path, corpus: str, samples: dict, notes: dict) -> None:
    """Every sampled document once, with its weak labels: a pool to annotate for a classifier later.
    Weak labels come from the lexicon, so a classifier trained on them alone learns the lexicon."""
    seen = set()
    with path.open("w", encoding="utf-8") as out:
        for key, docs in samples.items():
            for n, d in enumerate(docs):
                if d.get("failed") or d.get("blocked") or not d.get("text") or (d.get("doc") in seen):
                    continue
                seen.add(d.get("doc"))
                note = notes.get((key, n), {})
                out.write(json.dumps({"corpus": corpus, "doc": d.get("doc"), "url": d.get("url"),
                                      "part": d.get("part"), "whole": d.get("whole"), "drawn_for": key.split("\t", 1)[1],
                                      "specific_labels": note.get("labels", []), "related": note.get("related"),
                                      "text": d["text"]}, ensure_ascii=False) + "\n")


def run_corpus(name: str, cfg: dict, items: list[tds.Item], out: Path, log) -> dict:
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    api = tds.Api(cfg["service"], cfg["index"], folder / "cache.jsonl", style="infini-gram")
    spaced = cfg.get("forms") == "spaced"
    log(f"{name}: {cfg.get('label') or cfg['index']}")
    first = api.post("count", {"query": ""})
    if "failed" in first:   # the service is down: skip the corpus rather than fail every request
        log(f"{name}: unavailable ({first['failed']}); run it again later")
        return {"corpus": name, "unavailable": first["failed"]}
    total_tokens = first.get("count")
    probe = api.post("count", {"query": " the" if spaced else "the"})
    if "failed" in probe:   # the index answers the empty query but no real one (OLMo 3 Think, 28 Nov: HTTP 500)
        log(f"{name}: unavailable (a one-word query: {probe['failed']}); run it again later")
        result = {"corpus": name, "label": cfg.get("label"), "index": cfg["index"], "tokens": total_tokens,
                  "documents": cfg.get("documents"), "unavailable": probe["failed"]}
        (folder / "estimate.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return result
    counts = count_labels(api, items, spaced, log)
    found = [i for i in items if counts[tds.sample_key(i)]["total"] > 0]
    result = {"corpus": name, "label": cfg.get("label"), "index": cfg["index"], "tokens": total_tokens,
              "documents": cfg.get("documents"), "labels": len(items), "labels_found": len(found),
              "count_failures": sum(1 for v in counts.values() if v["failed"])}
    if cfg.get("sample") is False:
        result["occurrences_by_label"] = {k: v["total"] for k, v in counts.items() if v["total"]}
    else:
        samples = {}
        for n, item in enumerate([i for i in found if tds.to_sample(i, counts[tds.sample_key(i)])], 1):
            samples[tds.sample_key(item)] = sample_label(api, counts[tds.sample_key(item)]["best_form"])
            if n % 50 == 0:
                log(f"  sampled {n} labels, {api.sent} requests sent")
        (folder / "samples.json").write_text(json.dumps(samples, ensure_ascii=False), encoding="utf-8")
        result["sample_failures"] = sum(1 for docs in samples.values() if any(d.get("failed") for d in docs))
        notes: dict = {}
        result.update(estimate(items, counts, samples, annotations=notes))
        narrow = estimate(change_effort_items(items), counts, samples)
        result["change_efforts"] = {k: narrow[k] for k in ("specific_labels", "related_documents", "range", "by_owner")}
        write_documents(folder / "documents.jsonl", name, samples, notes)
        result["occurrences_by_label"] = {k: v["total"] for k, v in counts.items() if v["total"]}
    result["requests_sent"] = api.sent
    (folder / "estimate.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"{name}: done, {api.sent} requests sent")
    return result


def report(out: Path, db: Path) -> Path:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    keys, hosts = tds.archive_addresses(conn)
    rows = []
    for path in sorted(out.glob("*/estimate.json")):
        rows.append(json.loads(path.read_text(encoding="utf-8")))
    fmt = lambda n: f"{n:,.0f}"  # noqa: E731
    lines = ["# SOGICE material in open training corpora (estimate)", "",
             "Documents using at least one of the lexicon's specific labels near a word naming sexual",
             "orientation or gender identity: a lower bound (method: scripts/training_data_prevalence.py).",
             "*The field* counts every specific label, organisations on every side and words of the wider",
             "debate included; *change efforts* only the concepts with a label naming a change effort, a ban",
             "on one, or someone who left homosexuality (no organisations).", "",
             "| Corpus | Tokens | Documents | Labels found | Specific | The field (95% range) | Per million | "
             "Change efforts (95% range) | Per million | Sampled pages held / known site / new site |",
             "|---|---:|---:|---:|---:|---|---:|---|---:|---|"]

    def estimate_cells(e: dict, docs) -> tuple[str, str]:
        low, high = e["range"]
        return (f"{fmt(e['related_documents'])} ({fmt(low)}-{fmt(high)})",
                f"{e['related_documents'] / docs * 1e6:,.0f}" if docs else "")

    for r in rows:
        docs = r.get("documents")
        name, tokens = r.get("label") or r["corpus"], fmt(r.get("tokens") or 0)
        if "unavailable" in r:
            lines.append(f"| {name} | {tokens} | {fmt(docs) if docs else '?'} | unavailable: "
                         f"{r['unavailable'][:60]} | | | | | | |")
            continue
        if "related_documents" in r:
            field, field_m = estimate_cells(r, docs)
            narrow, narrow_m = estimate_cells(r["change_efforts"], docs) if r.get("change_efforts") else ("", "")
            status = [tds.classify(u, keys, hosts) for u in r.get("related_urls", [])]
            held = (f"{status.count('held')} / {status.count('known site')} / {status.count('new site')}"
                    if status else "no addresses")
        else:
            field, field_m, narrow, narrow_m, held = "counts only", "", "", "", ""
        lines.append(f"| {name} | {tokens} | {fmt(docs) if docs else '?'} | {r['labels_found']} of {r['labels']} | "
                     f"{r.get('specific_labels', '')} | {field} | {field_m} | {narrow} | {narrow_m} | {held} |")
    lines += ["", "## Concepts and organisations with the most SOGICE documents, per corpus", ""]
    for r in rows:
        if r.get("by_owner"):
            top = list(r["by_owner"].items())[:12]
            lines.append(f"- **{r.get('label') or r['corpus']}**: " + "; ".join(f"{k} {fmt(v)}" for k, v in top))
    lines += ["", "## Change efforts: the concepts with the most documents, per corpus", ""]
    for r in rows:
        if (r.get("change_efforts") or {}).get("by_owner"):
            top = list(r["change_efforts"]["by_owner"].items())[:10]
            lines.append(f"- **{r.get('label') or r['corpus']}**: " + "; ".join(f"{k} {fmt(v)}" for k, v in top))
    path = out / "prevalence.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("step", choices=["run", "report"])
    parser.add_argument("corpus", nargs="*", help="names under training_data in config/models.yaml")
    parser.add_argument("--all", action="store_true", help="every infini-gram corpus in the config")
    parser.add_argument("--db", type=Path, default=paths.database_path())
    parser.add_argument("--limit", type=int, help="only the first N labels (a trial)")
    args = parser.parse_args(argv)
    out = paths.reports_dir() / "training-data" / "prevalence"
    out.mkdir(parents=True, exist_ok=True)
    log = lambda line: print(line, file=sys.stderr, flush=True)  # noqa: E731
    if args.step == "run":
        known = corpora()
        names = list(known) if args.all else args.corpus
        unknown = [n for n in names if n not in known]
        if not names or unknown:
            parser.error(f"name corpora from config/models.yaml ({', '.join(known)}); unknown: {unknown}")
        conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
        items = tds.load_items(conn)
        items = items[: args.limit] if args.limit else items
        for name in names:
            try:
                run_corpus(name, known[name], items, out, log)
            except Exception as exc:   # one corpus failing does not stop the others
                log(f"{name}: failed ({type(exc).__name__}: {exc})")
    log(f"report: {report(out, args.db)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
