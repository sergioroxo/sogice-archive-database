"""OCR for scanned PDFs: a text layer by OCRmyPDF and Tesseract, stored as a new copy of the same source.

The indexer marks a PDF ``needs_ocr`` when most of its pages have almost no text. ``archive ocr`` runs
such a file through OCRmyPDF, first in English. When the text it gives is in another language that
Tesseract has, it runs again in that language (with English). The result is a new version of the same
source:

- route ``transcription``: text made from an image by a tool;
- flags ``ocr`` and ``ocr_of_<version id>``;
- the scan's capture date.

The scan itself is kept as it is. The indexer then extracts the new text layer, marks the file
``scanned`` (expect OCR errors) and cuts passages, so reading and matching use it with no other change.
A version is never run twice. A file that fails is tried once more, then recorded as failed; the batch
goes on. Each run records the tools' versions and the language used for each file.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Callable

from .db import canonical_json, utc_now
from .depot import Depot
from .index_text import detect_language
from .urls import short_hash

TIMEOUT = 1800                     # seconds for one file
FIRST_LANGUAGE = "eng"
# lingua's ISO 639-3 codes where Tesseract's differ
TESSERACT_CODE = {"nob": "nor", "nno": "nor", "zho": "chi_sim", "msa": "msa", "fas": "fas"}

Runner = Callable[[Path, Path, str], None]


class OcrError(RuntimeError):
    pass


def _tool_output(cmd: list[str]) -> str:
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return (done.stdout or done.stderr).decode("utf-8", "replace")


def tool_versions() -> dict:
    return {"ocrmypdf": _tool_output(["ocrmypdf", "--version"]).strip() or None,
            "tesseract": (_tool_output(["tesseract", "--version"]).splitlines() or [None])[0]}


def tesseract_languages() -> set[str]:
    lines = _tool_output(["tesseract", "--list-langs"]).splitlines()
    return {line.strip() for line in lines[1:] if line.strip()}


def run_ocrmypdf(src: Path, dest: Path, language: str) -> None:
    """A text layer on every page that has none (pages with text are left as they are)."""
    cmd = ["ocrmypdf", "-q", "--skip-text", "--output-type", "pdf", "-l", language, "--jobs", "4",
           str(src), str(dest)]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OcrError(f"{type(exc).__name__}: {exc}") from exc
    if done.returncode != 0 or not dest.exists():
        raise OcrError(f"ocrmypdf exit {done.returncode}: {done.stderr.decode('utf-8', 'replace')[-400:]}")


def pdf_text(path: Path) -> str:
    try:
        done = subprocess.run(["pdftotext", "-enc", "UTF-8", str(path), "-"], capture_output=True,
                              timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", "replace")


def tesseract_code(text: str) -> str | None:
    """Tesseract's code for the language of ``text``, or None when too short to tell."""
    code, _ = detect_language(text)
    if code == "und":
        return None
    from lingua import IsoCode639_1, Language
    try:
        language = Language.from_iso_code_639_1(getattr(IsoCode639_1, code.upper()))
    except (AttributeError, ValueError):
        return None
    three = language.iso_code_639_3.name.lower()
    return TESSERACT_CODE.get(three, three)


def pending(conn: sqlite3.Connection, *, source_ids: list[str] | None = None,
            limit: int | None = None) -> list[sqlite3.Row]:
    """PDF versions marked needs_ocr that have no OCR copy yet, of sources not merged into another."""
    sql = ("SELECT v.* FROM source_version v JOIN source s ON s.id = v.source_id"
           " WHERE s.merged_into IS NULL AND lower(v.path) LIKE '%.pdf'"
           " AND EXISTS (SELECT 1 FROM json_each(v.quality_flags) WHERE value = 'needs_ocr')"
           " AND NOT EXISTS (SELECT 1 FROM source_version o, json_each(o.quality_flags) f"
           "                 WHERE o.source_id = v.source_id AND f.value = 'ocr_of_' || v.id)")
    params: list = []
    if source_ids:
        sql += f" AND v.source_id IN ({','.join('?' * len(source_ids))})"
        params += source_ids
    sql += " ORDER BY v.source_id, v.created_at, v.id"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, params).fetchall()


def ocr_one(conn: sqlite3.Connection, depot: Depot, version: sqlite3.Row, *, runner: Runner,
            languages: set[str]) -> dict:
    """OCR one scanned version and store the result; returns what was done."""
    src = depot.absolute(version["path"])
    with tempfile.TemporaryDirectory(prefix="archive-ocr-") as tmp:
        first = Path(tmp) / "first.pdf"
        runner(src, first, FIRST_LANGUAGE)
        out, language = first, FIRST_LANGUAGE
        detected = tesseract_code(pdf_text(first))
        if detected and detected != FIRST_LANGUAGE and detected in languages:
            again = Path(tmp) / "again.pdf"
            language = f"{detected}+{FIRST_LANGUAGE}"
            runner(src, again, language)
            out = again
        data = out.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise OcrError("OCR output is not a PDF")
    stored = depot.put(data, "pdf")
    version_id = "ver_" + short_hash(f"{version['source_id']}|{stored.sha256}")
    flags = canonical_json(sorted(["ocr", f"ocr_of_{version['id']}"]))
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO source_version(id, source_id, sha256, path, byte_size, mime_type,"
            " acquisition_route, quality_flags, captured_at, created_at)"
            " VALUES (?,?,?,?,?, 'application/pdf', 'transcription', ?, ?, ?)",
            (version_id, version["source_id"], stored.sha256, stored.relative_path, stored.size, flags,
             version["captured_at"], utc_now()))
    return {"source_id": version["source_id"], "scan": version["id"], "version_id": version_id,
            "language": language, "detected": detected, "bytes": stored.size}


def run(conn: sqlite3.Connection, depot: Depot, *, source_ids: list[str] | None = None,
        limit: int | None = None, dry_run: bool = False, runner: Runner | None = None,
        languages: set[str] | None = None, log=print) -> dict:
    """OCR every pending scan (or the given sources'); a failed file is tried once more, then left."""
    todo = pending(conn, source_ids=source_ids, limit=limit)
    summary: dict = {"pending": len(todo), "dry_run": dry_run, "done": [], "failed": []}
    if dry_run or not todo:
        summary["sources"] = sorted({v["source_id"] for v in todo})
        return summary
    runner = runner or run_ocrmypdf
    languages = tesseract_languages() if languages is None else languages
    run_id = f"run_{uuid.uuid4().hex}"
    tools = tool_versions() if runner is run_ocrmypdf else {"runner": getattr(runner, "__name__", "custom")}
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'extraction', ?, ?)",
                     (run_id, canonical_json({"job": "ocr", "tools": tools, "first_language": FIRST_LANGUAGE,
                                              "versions": [v["id"] for v in todo]}), utc_now()))
    for number, version in enumerate(todo, 1):
        error = None
        for _attempt in (1, 2):
            try:
                result = ocr_one(conn, depot, version, runner=runner, languages=languages)
                summary["done"].append(result)
                log(f"[{number}/{len(todo)}] ocr {version['source_id']} {result['language']}")
                break
            except (OcrError, OSError, ValueError, sqlite3.Error) as exc:
                error = f"{type(exc).__name__}: {exc}"
        else:
            summary["failed"].append({"source_id": version["source_id"], "scan": version["id"], "error": error})
            log(f"[{number}/{len(todo)}] FAILED {version['source_id']}: {error}")
    with conn:
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, error = ? WHERE id = ?",
                     (utc_now(), json.dumps(summary["failed"], ensure_ascii=False) if summary["failed"] else None,
                      run_id))
    summary["run_id"] = run_id
    return summary


def have_tools() -> bool:
    return all(shutil.which(tool) for tool in ("ocrmypdf", "tesseract", "pdftotext"))
