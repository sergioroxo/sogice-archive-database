"""Old OCR layers (W6; Sérgio, 9 Dec 2026): a scanned PDF read from its own text layer, checked against Tesseract.

Many scanned PDFs carry a text layer that another tool made long ago. The indexer reads that layer as it is
(flag ``scanned``) and nothing checked it. On week-2 item 29 the layer had "hanosse" for "homossexualismo" in 14 of
the source's 82 passages, on a clean page: the archive's text was wrong, not the reading. Sérgio accepted the fix
on 9 Dec: compare each old layer with Tesseract's reading of sample pages; where they differ much, make a fresh OCR
copy or a vision copy and read the source again; what no method gets right goes back to him.

**Check** (``check``; no model, the database only read). Every scanned PDF that is read from its own text layer
(``old_layers``: flag ``scanned``, not a transcription, no OCR or vision copy of it) has up to ``SAMPLE_PAGES``
pages read by Tesseract, spread through the document. Each page's layer words are compared with Tesseract's: order
aside, case and punctuation ignored, hyphens at line ends joined, as the vision comparison does
(``transcribe.words``). Per page:

- ``difference``: the share of words the two do not share, over the larger side
  (1 − shared / max(layer words, Tesseract words));
- ``confident_missing``: of the words Tesseract read with confidence 90 or more (letters only, three or more), the
  share the layer lacks. Tesseract is sure of the word and the layer does not have it: the layer is the likelier
  one to be wrong there, so this tells a bad layer from a page Tesseract finds hard.

A page where both sides have fewer than ``MIN_WORDS`` words (a blank or a picture) is not scored. A document's
score is pooled over its scored pages. Tesseract's page signals give the kind the vision candidates list would
give the scan (``transcribe.classify``): no kind means Tesseract reads the scan cleanly.

**Rule ``ocr-layers/v1``.** A layer whose ``confident_missing`` is over ``THRESHOLD`` is replaced for reading:

- where Tesseract reads the scan cleanly, by a fresh OCR copy (``redo``): OCRmyPDF with every page re-rendered
  (``--force-ocr``), stored as any OCR copy (route ``transcription``, flags ``ocr``, ``ocr_of_<scan>``,
  ``ocr_forced``), with one recorded decision (``propose``, actor ``rule:ocr-layers/v1``) holding the scores, the
  tools and the language. The new copy is checked on the same sampled pages; one that is not better is not stored.
  The scan's own layer is then marked ``superseded_by_ocr``: kept and searchable, not read (a ``supersede``
  decision). ``undo`` takes the copy out and reads the layer again;
- otherwise by a vision copy (``archive transcribe``, docs/TRANSCRIBE.md), whose review sends a page no copy gets
  right to the researcher (rule ``transcribe-pages/v2``).
"""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import tempfile
import unicodedata
import uuid
from collections import Counter
from pathlib import Path
from typing import Callable

from . import paths
from .db import canonical_json, read_copy_sql, record_decision, utc_now
from .depot import Depot
from .extract import canonicalize
from .ocr import OcrError, Runner, _read_file, is_poor, run_ocrmypdf, tesseract_languages, tool_versions
from .transcribe import (TranscribeError, _language_for, _set_flags, classify, dpi_for, norm, page_signals,
                         pdf_pages, references, render_page, sample_numbers, tesseract_tsv, tsv_text, tsv_words, version_text,
                         words)
from .urls import short_hash

RULE = "ocr-layers/v1"
ACTOR_ID = f"rule:{RULE}"
JOB = "ocr-layers"
SUPERSEDED = "superseded_by_ocr"
SAMPLE_PAGES = 5                  # pages of a document that Tesseract reads to judge its layer
MIN_WORDS = 20                    # a page with fewer words on both sides is not scored (a blank, a picture)
CONFIDENT = 90.0                  # Tesseract's confidence for a word it is sure of
THRESHOLD = 0.02                  # sure words missing over this: the layer is replaced for reading (9 Dec, W6:
                                  # the break between layers that lose words in running text and the rest)


# ----------------------------------------------------------------------------------------------- which

def old_layers(conn: sqlite3.Connection, source_ids: list[str] | None = None) -> list[sqlite3.Row]:
    """Scanned PDFs read from their own text layer: flag ``scanned``, not a transcription, not superseded or held,
    of sources not merged into another, with no OCR or vision copy of the version."""
    sql = ("SELECT v.*, s.url AS source_url, s.title AS source_title FROM source_version v"
           " JOIN source s ON s.id = v.source_id"
           " WHERE s.merged_into IS NULL AND v.acquisition_route <> 'transcription' AND lower(v.path) LIKE '%.pdf'"
           " AND EXISTS (SELECT 1 FROM json_each(v.quality_flags) WHERE value = 'scanned')"
           f" AND {read_copy_sql('v')}"
           " AND NOT EXISTS (SELECT 1 FROM source_version o, json_each(o.quality_flags) f"
           "                 WHERE o.source_id = v.source_id AND f.value IN ('ocr_of_' || v.id, 'vision_of_' || v.id))")
    params: list = []
    if source_ids is not None:
        sql += f" AND v.source_id IN ({','.join('?' * len(source_ids))})"
        params += source_ids
    return conn.execute(sql + " ORDER BY v.source_id, v.created_at, v.id", params).fetchall()


# ----------------------------------------------------------------------------------------------- scores

def layer_page(pdf: Path, number: int) -> str:
    """One page of a PDF's own text layer, as the indexer reads it (pdftotext, canonical text)."""
    try:
        done = subprocess.run(["pdftotext", "-enc", "UTF-8", "-eol", "unix", "-f", str(number), "-l", str(number),
                               str(pdf), "-"], capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TranscribeError(f"pdftotext: {exc}") from exc
    return canonicalize(done.stdout.decode("utf-8", "replace").replace("\f", ""))


_TOKEN = re.compile(r"[^\W\d_]+")


def _plain(word: str) -> str:
    """A word without accents, lower case: Tesseract and old layers both drop or change accents."""
    return "".join(c for c in unicodedata.normalize("NFD", word) if unicodedata.category(c) != "Mn").casefold()


def _layer_tokens(layer: str) -> Counter:
    """Every word of the layer, as the comparison has it and also split at hyphens and apostrophes, without
    accents, each as often as the layer has it."""
    text = unicodedata.normalize("NFKC", layer)
    return Counter(_plain(w) for w in words(layer)) | Counter(_plain(t) for t in _TOKEN.findall(text))


_HYPHENS = "-‐‑­"
_TRAILING = ".,;:!?)]»”\"'’"


def sure_words(tsv: str) -> list[str]:
    """The words Tesseract is sure of (confidence 90 or more, letters only, three or more), as they stand in running
    text: a word cut at a line end ("homo-", then "sexuals") is taken whole ("homosexuals"), since a layer often
    holds it whole and its second half alone is no word."""
    ws, out, i = tsv_words(tsv), [], 0
    while i < len(ws):
        text, conf = ws[i]["text"], ws[i]["conf"]
        core = text.rstrip(_TRAILING)
        if len(core) > 1 and core[-1] in _HYPHENS and i + 1 < len(ws):
            text, conf = core.rstrip(_HYPHENS) + ws[i + 1]["text"], min(conf, ws[i + 1]["conf"])
            i += 2
        else:
            i += 1
        bare = norm(text)
        if conf >= CONFIDENT and bare.isalpha() and len(bare) >= 3:
            out.append(text)
    return out


def page_score(layer: str, tsv: str) -> dict:
    """A page's layer words against Tesseract's (see the module text)."""
    a = Counter(words(layer))
    b = Counter(words(tsv_text(tsv)))
    n_a, n_b = sum(a.values()), sum(b.values())
    shared = sum((a & b).values())
    tokens = _layer_tokens(layer)
    confident, missing = sure_words(tsv), []
    for w in confident:                  # each occurrence takes one of the layer's: a word garbled in one place and
        parts = [_plain(x) for x in _TOKEN.findall(w)]       # right in another counts once
        if all(tokens[x] > 0 for x in parts):
            tokens.subtract(parts)
        else:
            missing.append(w)
    scored = max(n_a, n_b) >= MIN_WORDS
    return {"layer_words": n_a, "tesseract_words": n_b, "shared": shared,
            "difference": round(1 - shared / max(1, n_a, n_b), 3) if scored else None,
            "confident": len(confident), "confident_missing": len(missing),
            "confident_missing_share": round(len(missing) / len(confident), 3) if scored and confident else None,
            "missing_examples": missing[:12],
            "layer_only_examples": list((a - b).keys())[:12], "scored": scored}


def pooled(pages: list[dict]) -> dict:
    """A document's scores over its scored pages."""
    scored = [p for p in pages if p["scored"]]
    if not scored:
        return {"pages_scored": 0, "difference": None, "confident_missing": None, "worst_page": None}
    shared = sum(p["shared"] for p in scored)
    larger = sum(max(p["layer_words"], p["tesseract_words"]) for p in scored)
    confident = sum(p["confident"] for p in scored)
    worst = max(scored, key=lambda p: (p["confident_missing_share"] or 0))
    return {"pages_scored": len(scored), "difference": round(1 - shared / max(1, larger), 3),
            "confident_missing": round(sum(p["confident_missing"] for p in scored) / confident, 3) if confident else None,
            "worst_page": worst["page"], "worst_page_share": worst["confident_missing_share"]}


def over(score: dict, threshold: float = THRESHOLD) -> bool:
    return score.get("confident_missing") is not None and score["confident_missing"] > threshold


def cache_dir(version_id: str) -> Path:
    """Tesseract's sampled pages of a scan (TSV), kept so the check can be scored again without Tesseract."""
    return paths.data_dir() / "transcribe" / "layers" / version_id


def _tsv_for(pdf: Path, version_id: str, number: int, size: tuple[float, float], language: str, tmp: Path) -> str:
    folder = cache_dir(version_id)
    cached = folder / f"page-{number:03d}.{language}.tsv"
    if cached.exists():
        return cached.read_text(encoding="utf-8")
    png = render_page(pdf, number, dpi_for(*size), tmp / f"p{number}")
    tsv = tesseract_tsv(png, language)
    folder.mkdir(parents=True, exist_ok=True)
    cached.write_text(tsv, encoding="utf-8")
    png.unlink(missing_ok=True)
    return tsv


def check_version(conn: sqlite3.Connection, depot: Depot, v, *, sample: int = SAMPLE_PAGES,
                  threshold: float = THRESHOLD) -> dict:
    """One scan: its sampled pages scored, the kind Tesseract's signals give, and what the rule would do."""
    pdf = depot.absolute(v["path"])
    sizes = pdf_pages(pdf)
    own = version_text(conn, v["id"])
    language = _language_for(own)
    pages, signals = [], []
    with tempfile.TemporaryDirectory(prefix="archive-layers-") as tmp:
        for number in sample_numbers(len(sizes), sample):
            tsv = _tsv_for(pdf, v["id"], number, sizes[number - 1], language, Path(tmp))
            pages.append({"page": number, **page_score(layer_page(pdf, number), tsv)})
            signals.append(page_signals(tsv_words(tsv)))
    flags = set(json.loads(v["quality_flags"] or "[]"))
    kind, why = classify(v, flags, None, own, signals)
    score = pooled(pages)
    action = None
    if over(score, threshold):
        action = "ocr" if kind is None else "vision"
    return {"source_id": v["source_id"], "version_id": v["id"], "url": v["source_url"],
            "title": v["source_title"], "pages": len(sizes), "language": language, "sampled": pages,
            "signals": signals, "kind": kind, "why": why, "score": score, "action": action}


def check(conn: sqlite3.Connection, depot: Depot, *, source_ids: list[str] | None = None, sample: int = SAMPLE_PAGES,
          threshold: float = THRESHOLD, log: Callable[[str], None] = lambda _: None) -> dict:
    """Score every old layer (or the chosen sources'); read-only on the database."""
    rows, failed = [], []
    todo = old_layers(conn, source_ids)
    for number, v in enumerate(todo, 1):
        try:
            rows.append(check_version(conn, depot, v, sample=sample, threshold=threshold))
        except (TranscribeError, OSError) as exc:
            failed.append({"source_id": v["source_id"], "version_id": v["id"], "error": str(exc)})
            continue
        r = rows[-1]
        log(f"[{number}/{len(todo)}] {v['source_id']} confident_missing {r['score']['confident_missing']}"
            f" difference {r['score']['difference']} {r['kind'] or 'clean'}")
    rows.sort(key=lambda r: -(r["score"]["confident_missing"] or 0))
    return {"rule": RULE, "threshold": threshold, "sample_pages": sample, "versions": rows, "failed": failed,
            "over": [r["source_id"] for r in rows if r["action"]],
            "ocr": [r["source_id"] for r in rows if r["action"] == "ocr"],
            "vision": [r["source_id"] for r in rows if r["action"] == "vision"]}


# ------------------------------------------------------------------------------------------- fresh copy

def _pages_of(text: str) -> list[str]:
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return [canonicalize(p) for p in pages]


def redo(conn: sqlite3.Connection, depot: Depot, *, source_ids: list[str], threshold: float = THRESHOLD,
         dry_run: bool = False, runner: Runner | None = None, languages: set[str] | None = None,
         sample: int = SAMPLE_PAGES, log: Callable[[str], None] = print) -> dict:
    """A fresh OCR copy (every page re-rendered) of each chosen source's old layer that the rule sends to OCR
    (``check_version``: over the threshold, and Tesseract reads the scan cleanly). The copy is stored only if it is
    better than the layer on the sampled pages; the layer is then read from the copy instead (see the module
    text). A failed file is tried once more, then left; the batch goes on. New copies are under ``done``."""
    summary: dict = {"rule": RULE, "threshold": threshold, "dry_run": dry_run, "done": [], "skipped": [],
                     "failed": []}
    todo = old_layers(conn, source_ids)
    found = {v["source_id"] for v in todo}
    summary["skipped"] += [{"source_id": s, "why": "no old layer to replace"} for s in source_ids if s not in found]
    checked = []
    for v in todo:
        try:
            result = check_version(conn, depot, v, sample=sample, threshold=threshold)
        except (TranscribeError, OSError) as exc:
            summary["failed"].append({"source_id": v["source_id"], "scan": v["id"], "error": f"check: {exc}"})
            continue
        if result["action"] != "ocr":
            summary["skipped"].append({"source_id": v["source_id"], "scan": v["id"],
                                       "why": "under the threshold" if result["action"] is None
                                       else f"a vision copy ({result['kind']}: {result['why']})"})
            continue
        checked.append((v, result))
    summary["plan"] = [{"source_id": v["source_id"], "scan": v["id"], "score": r["score"]} for v, r in checked]
    if dry_run or not checked:
        return summary
    runner = runner or run_ocrmypdf
    languages = tesseract_languages() if languages is None else languages
    tools = tool_versions() if runner is run_ocrmypdf else {"runner": getattr(runner, "__name__", "custom")}
    run_id = f"run_{uuid.uuid4().hex}"
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'extraction', ?, ?)",
                     (run_id, canonical_json({"job": JOB, "rule": RULE, "threshold": threshold, "tools": tools,
                                              "versions": [v["id"] for v, _ in checked]}), utc_now()))
    for number, (v, result) in enumerate(checked, 1):
        error = None
        for _attempt in (1, 2):
            try:
                summary["done"].append(_redo_one(conn, depot, v, result, runner=runner, languages=languages,
                                                 run_id=run_id, tools=tools, threshold=threshold))
                d = summary["done"][-1]
                log(f"[{number}/{len(checked)}] {v['source_id']}: {d['version_id'] or 'not stored'}"
                    f" (confident_missing {result['score']['confident_missing']} -> {d['after']['confident_missing']})")
                break
            except (OcrError, OSError, ValueError, sqlite3.Error) as exc:
                error = f"{type(exc).__name__}: {exc}"
        else:
            summary["failed"].append({"source_id": v["source_id"], "scan": v["id"], "error": error})
            log(f"[{number}/{len(checked)}] FAILED {v['source_id']}: {error}")
    stored = [d for d in summary["done"] if d["version_id"]]
    summary["not_better"] = [d for d in summary["done"] if not d["version_id"]]
    summary["done"] = stored
    with conn:
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, error = ? WHERE id = ?",
                     (utc_now(), canonical_json(summary["failed"]) if summary["failed"] else None, run_id))
    summary["run_id"] = run_id
    return summary


def _redo_one(conn: sqlite3.Connection, depot: Depot, scan, result: dict, *, runner: Runner, languages: set[str],
              run_id: str, tools: dict, threshold: float) -> dict:
    data, language, detected, text = _read_file(depot.absolute(scan["path"]), runner, languages, force=True)
    if not data.startswith(b"%PDF-"):
        raise OcrError("OCR output is not a PDF")
    pages = _pages_of(text)
    after_pages = []
    for p in result["sampled"]:
        tsv_path = cache_dir(scan["id"]) / f"page-{p['page']:03d}.{result['language']}.tsv"
        new_page = pages[p["page"] - 1] if p["page"] <= len(pages) else ""
        after_pages.append({"page": p["page"], **page_score(new_page, tsv_path.read_text(encoding="utf-8"))})
    after = pooled(after_pages)
    entry = {"source_id": scan["source_id"], "scan": scan["id"], "language": language, "detected": detected,
             "before": result["score"], "after": after, "version_id": None}
    if is_poor(text) or after["confident_missing"] is None or after["confident_missing"] >= result["score"]["confident_missing"]:
        entry["why"] = "the fresh copy is not better on the sampled pages"
        return entry
    stored = depot.put(data, "pdf")
    version_id = "ver_" + short_hash(f"{scan['source_id']}|{stored.sha256}")
    flags = canonical_json(sorted(["ocr", f"ocr_of_{scan['id']}", "ocr_forced"]))
    before_score, after_score = result["score"], after
    with conn:
        conn.execute(
            "INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
            " quality_flags, captured_at, created_at) VALUES (?,?,?,?,?, 'application/pdf', 'transcription', ?, ?, ?)",
            (version_id, scan["source_id"], stored.sha256, stored.relative_path, stored.size, flags,
             scan["captured_at"], utc_now()))
        decision = record_decision(
            conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="propose",
            target_table="source_version", target_id=version_id,
            reason=(f"Fresh OCR copy of {scan['id']} ({RULE}): the scan's own text layer lacks"
                    f" {before_score['confident_missing']:.1%} of the words Tesseract read with confidence on"
                    f" {before_score['pages_scored']} sampled pages (threshold {threshold:.0%}); the fresh copy lacks"
                    f" {after_score['confident_missing']:.1%}. Every page re-rendered and read ({language})"),
            new_state={"job": JOB, "rule": RULE, "scan": scan["id"], "language": language, "detected": detected,
                       "tools": tools, "threshold": threshold, "before": before_score, "after": after_score,
                       "sampled": [{k: p[k] for k in ("page", "layer_words", "tesseract_words", "difference",
                                                      "confident_missing_share", "missing_examples")}
                                   for p in result["sampled"]],
                       "kind": result["kind"], "why": result["why"]})
        before, now = _set_flags(conn, scan["id"], add={SUPERSEDED})
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="supersede",
                        target_table="source_version", target_id=scan["id"],
                        reason=f"Read from the fresh OCR copy {version_id} instead ({RULE}); kept and searchable",
                        previous_state={"quality_flags": before},
                        new_state={"quality_flags": now, "ocr_copy": version_id})
    entry.update({"version_id": version_id, "decision": decision["id"]})
    return entry


# ---------------------------------------------------------------------------------------------- undo

def undo(conn: sqlite3.Connection, decision_id: str, *, reason: str, actor_id: str = "sergio",
         actor_kind: str = "researcher", run_id: str | None = None) -> dict:
    """Take a fresh OCR copy out, by the id of the decision that stored it: the scan's own layer is read again,
    the copy and what the indexer made from it are removed (software output, made again from the scan at any
    time). A copy that readings or other records point at is not removed: the references are listed."""
    if not reason or not reason.strip():
        raise TranscribeError("undo needs a reason")
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (decision_id,)).fetchone()
    if not d or d["action"] != "propose" or d["target_table"] != "source_version" \
            or json.loads(d["new_state"] or "{}").get("job") != JOB:
        raise TranscribeError(f"{decision_id} is not the decision that stored a fresh OCR copy")
    if conn.execute("SELECT 1 FROM decision WHERE reverts_decision_id = ?", (decision_id,)).fetchone():
        raise TranscribeError(f"{decision_id} was undone already")
    version_id = d["target_id"]
    version = conn.execute("SELECT * FROM source_version WHERE id = ?", (version_id,)).fetchone()
    if version is None:
        raise TranscribeError(f"the OCR copy {version_id} is gone already")
    used = references(conn, version_id)
    if used:
        raise TranscribeError(f"the OCR copy {version_id} is in use ({used}); undo or supersede its readings first")
    marks = conn.execute(
        "SELECT * FROM decision d WHERE action = 'supersede' AND target_table = 'source_version'"
        " AND json_extract(new_state, '$.ocr_copy') = ?"
        " AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id)", (version_id,)).fetchall()
    restored = []
    with conn:
        for mark in marks:
            before, after = _set_flags(conn, mark["target_id"], drop={SUPERSEDED})
            record_decision(conn, actor_kind=actor_kind, actor_id=actor_id, run_id=run_id, action="undo",
                            target_table="source_version", target_id=mark["target_id"], reason=reason,
                            reverts_decision_id=mark["id"], previous_state={"quality_flags": before},
                            new_state={"quality_flags": after})
            restored.append(mark["target_id"])
        for table in ("passage", "section"):
            conn.execute(f"DELETE FROM {table} WHERE version_id = ?", (version_id,))
        conn.execute("DELETE FROM source_version WHERE id = ?", (version_id,))
        record_decision(conn, actor_kind=actor_kind, actor_id=actor_id, run_id=run_id, action="undo",
                        target_table="source_version", target_id=version_id, reason=reason,
                        reverts_decision_id=decision_id, previous_state=dict(version), new_state=None)
    return {"version_id": version_id, "removed": True, "read_again": restored}


# -------------------------------------------------------------------------------------------- report

def _pct(x) -> str:
    return "—" if x is None else f"{x:.1%}"


def check_markdown(result: dict) -> str:
    rows = result["versions"]
    lines = [f"# Old OCR layers against Tesseract ({RULE})", "",
             f"{len(rows)} scanned PDFs read from their own text layer (no OCR or vision copy); up to"
             f" {result['sample_pages']} pages each read by Tesseract. Could not be checked: {len(result['failed'])}.",
             "", "**Sure words missing** is the share of the words Tesseract read with confidence 90 or more (letters"
             " only, three or more) that the layer lacks. **Difference** is the share of words the layer and"
             " Tesseract do not share, over the larger side. **Kind** is what the vision candidates list would make of"
             " Tesseract's reading (none: Tesseract reads the scan cleanly).", "",
             f"Threshold: sure words missing over {result['threshold']:.0%}. Over it: {len(result['over'])}"
             f" ({len(result['ocr'])} to a fresh OCR copy, {len(result['vision'])} to a vision copy).", "",
             "| Source | Version | Pages | Language | Sure words missing | Difference | Worst page | Kind | Action |",
             "|---|---|---:|---|---:|---:|---|---|---|"]
    for r in rows:
        s = r["score"]
        worst = f"p{s['worst_page']} {_pct(s.get('worst_page_share'))}" if s["worst_page"] else "—"
        lines.append(f"| [{r['source_id']}]({r['url']}) | {r['version_id']} | {r['pages']} | {r['language']} |"
                     f" {_pct(s['confident_missing'])} | {_pct(s['difference'])} | {worst} | {r['kind'] or '—'} |"
                     f" {r['action'] or '—'} |")
    lines += ["", "## Each sampled page", ""]
    for r in rows:
        lines += [f"### {r['source_id']} {(r['title'] or '')[:80]}", "",
                  "| Page | Layer words | Tesseract words | Difference | Sure words missing | Examples Tesseract read |",
                  "|---:|---:|---:|---:|---:|---|"]
        for p in r["sampled"]:
            lines.append(f"| {p['page']} | {p['layer_words']} | {p['tesseract_words']} | {_pct(p['difference'])} |"
                         f" {_pct(p['confident_missing_share'])} | {', '.join(p['missing_examples'][:8])} |")
        lines.append("")
    if result["failed"]:
        lines += ["## Could not be checked", ""] + [f"- {f['source_id']} {f['version_id']}: {f['error']}"
                                                    for f in result["failed"]]
    return "\n".join(lines) + "\n"
