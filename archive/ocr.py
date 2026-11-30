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

OCRmyPDF leaves alone a page that already has text. Some files carry a broken text layer (symbols
instead of words) or a small printed header over a scanned page, so the first pass gives little or
garbled text. Then the file is read again with every page re-rendered (``--force-ocr``, flag
``ocr_forced``), and the better of the two is kept. ``--redo-poor`` does this for copies made before
the rule existed: a poor copy is replaced only if nothing refers to its passages, and the run records
what it replaced (the copy is software output, made again from the scan at any time).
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
POOR_LETTERS = 200                 # fewer letters than this, or
POOR_SHARE = 0.5                   # fewer than half of the non-space characters letters: read again, forced
# lingua's ISO 639-3 codes where Tesseract's differ
TESSERACT_CODE = {"nob": "nor", "nno": "nor", "zho": "chi_sim", "msa": "msa", "fas": "fas"}

Runner = Callable[..., None]           # (src, dest, language, force=False)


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


def run_ocrmypdf(src: Path, dest: Path, language: str, force: bool = False) -> None:
    """A text layer on every page that has none; with ``force``, every page re-rendered and read."""
    cmd = ["ocrmypdf", "-q", "--force-ocr" if force else "--skip-text", "--output-type", "pdf", "-l", language,
           "--jobs", "4", str(src), str(dest)]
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


def quality(text: str) -> tuple[int, float]:
    """(letters, share of the non-space characters that are letters)."""
    chars = [c for c in text if not c.isspace()]
    letters = sum(c.isalpha() for c in chars)
    return letters, (letters / len(chars) if chars else 0.0)


def is_poor(text: str) -> bool:
    letters, share = quality(text)
    return letters < POOR_LETTERS or share < POOR_SHARE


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


def _read_file(src: Path, runner: Runner, languages: set[str], *, force: bool) -> tuple[bytes, str, str | None, str]:
    """One file through OCR: English first, then the text's own language. Returns (pdf, language, detected, text)."""
    with tempfile.TemporaryDirectory(prefix="archive-ocr-") as tmp:
        first = Path(tmp) / "first.pdf"
        runner(src, first, FIRST_LANGUAGE, force=force)
        out, language, text = first, FIRST_LANGUAGE, pdf_text(first)
        detected = tesseract_code(text)
        if detected and detected != FIRST_LANGUAGE and detected in languages:
            again = Path(tmp) / "again.pdf"
            language = f"{detected}+{FIRST_LANGUAGE}"
            runner(src, again, language, force=force)
            out, text = again, pdf_text(again)
        return out.read_bytes(), language, detected, text


def _store(conn: sqlite3.Connection, depot: Depot, scan: sqlite3.Row, data: bytes, forced: bool) -> tuple[str, int]:
    if not data.startswith(b"%PDF-"):
        raise OcrError("OCR output is not a PDF")
    stored = depot.put(data, "pdf")
    version_id = "ver_" + short_hash(f"{scan['source_id']}|{stored.sha256}")
    flags = canonical_json(sorted(["ocr", f"ocr_of_{scan['id']}"] + (["ocr_forced"] if forced else [])))
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO source_version(id, source_id, sha256, path, byte_size, mime_type,"
            " acquisition_route, quality_flags, captured_at, created_at)"
            " VALUES (?,?,?,?,?, 'application/pdf', 'transcription', ?, ?, ?)",
            (version_id, scan["source_id"], stored.sha256, stored.relative_path, stored.size, flags,
             scan["captured_at"], utc_now()))
    return version_id, stored.size


def ocr_one(conn: sqlite3.Connection, depot: Depot, version: sqlite3.Row, *, runner: Runner,
            languages: set[str]) -> dict:
    """OCR one scanned version and store the result; returns what was done."""
    src = depot.absolute(version["path"])
    data, language, detected, text = _read_file(src, runner, languages, force=False)
    forced = False
    if is_poor(text):                    # a broken text layer or a header over a scan: re-render every page
        data2, language2, detected2, text2 = _read_file(src, runner, languages, force=True)
        if quality(text2)[0] > quality(text)[0]:
            data, language, detected, forced = data2, language2, detected2, True
    version_id, size = _store(conn, depot, version, data, forced)
    return {"source_id": version["source_id"], "scan": version["id"], "version_id": version_id,
            "language": language, "detected": detected, "forced": forced, "bytes": size}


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


DERIVED = ("passage", "section")          # made by the indexer from a copy (passages first: they may point at sections)


def _refs(conn: sqlite3.Connection, target: str) -> list[tuple[str, str]]:
    """Every (table, column) that refers to ``target``."""
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return [(t, fk[3]) for t in tables for fk in conn.execute(f"PRAGMA foreign_key_list({t})") if fk[2] == target]


def _passage_refs(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    return _refs(conn, "passage")


def poor_copies(conn: sqlite3.Connection) -> list[dict]:
    """OCR copies made without the forced reading whose text is little or garbled, with their scans."""
    out = []
    for v in conn.execute(
            """SELECT o.*, (SELECT group_concat(p.text, ' ') FROM passage p WHERE p.version_id = o.id) AS text,
                      (SELECT substr(f.value, 8) FROM json_each(o.quality_flags) f WHERE f.value LIKE 'ocr_of_%') AS scan_id
               FROM source_version o JOIN source s ON s.id = o.source_id
               WHERE s.merged_into IS NULL AND o.acquisition_route = 'transcription'
                 AND EXISTS (SELECT 1 FROM json_each(o.quality_flags) WHERE value = 'ocr')
                 AND NOT EXISTS (SELECT 1 FROM json_each(o.quality_flags) WHERE value = 'ocr_forced')
               ORDER BY o.source_id"""):
        if is_poor(v["text"] or "") and v["scan_id"]:
            out.append(dict(v))
    return out


def redo_poor(conn: sqlite3.Connection, depot: Depot, *, dry_run: bool = False, runner: Runner | None = None,
              languages: set[str] | None = None, log=print) -> dict:
    """Read the scans behind poor OCR copies again, every page re-rendered; a better result replaces the copy
    when nothing refers to its passages (otherwise both stay and the copy is listed)."""
    todo = poor_copies(conn)
    summary: dict = {"poor": len(todo), "dry_run": dry_run, "replaced": [], "kept": [], "failed": []}
    if dry_run or not todo:
        summary["sources"] = [v["source_id"] for v in todo]
        return summary
    runner = runner or run_ocrmypdf
    languages = tesseract_languages() if languages is None else languages
    refs = _passage_refs(conn)
    run_id = f"run_{uuid.uuid4().hex}"
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'extraction', ?, ?)",
                     (run_id, canonical_json({"job": "ocr redo poor", "tools": tool_versions() if runner is run_ocrmypdf
                                              else {"runner": getattr(runner, "__name__", "custom")},
                                              "copies": [v["id"] for v in todo]}), utc_now()))
    version_refs = [(t, c) for t, c in _refs(conn, "source_version") if t not in DERIVED]
    for number, old in enumerate(todo, 1):
        scan = conn.execute("SELECT * FROM source_version WHERE id = ?", (old["scan_id"],)).fetchone()
        done = conn.execute(           # a forced copy of this scan stored by an earlier, interrupted redo
            "SELECT v.* FROM source_version v, json_each(v.quality_flags) a, json_each(v.quality_flags) b"
            " WHERE v.source_id = ? AND a.value = 'ocr_forced' AND b.value = 'ocr_of_' || ?",
            (scan["source_id"], scan["id"])).fetchone()
        try:
            if done:
                data, language, text = None, "(earlier forced copy)", pdf_text(depot.absolute(done["path"]))
            else:
                data, language, detected, text = _read_file(depot.absolute(scan["path"]), runner, languages, force=True)
        except (OcrError, OSError, ValueError) as exc:
            summary["failed"].append({"source_id": old["source_id"], "error": f"{type(exc).__name__}: {exc}"})
            continue
        before, after = quality(old["text"] or "")[0], quality(text)[0]
        used = sum(conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {c} IN (SELECT id FROM passage WHERE version_id = ?)",
                                (old["id"],)).fetchone()[0] for t, c in refs)
        used += sum(conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {c} = ?", (old["id"],)).fetchone()[0]
                    for t, c in version_refs)
        entry = {"source_id": old["source_id"], "old": old["id"], "old_sha256": old["sha256"], "letters_before": before,
                 "letters_after": after, "language": language}
        if after <= before or used:
            entry["why"] = "referred to" if used else "no better"
            summary["kept"].append(entry)
            log(f"[{number}/{len(todo)}] kept {old['source_id']} ({entry['why']}: {before} -> {after} letters)")
            continue
        new_id = done["id"] if done else _store(conn, depot, scan, data, forced=True)[0]
        with conn:
            for table in DERIVED:                    # what the indexer made from the copy
                conn.execute(f"DELETE FROM {table} WHERE version_id = ?", (old["id"],))
            conn.execute("DELETE FROM source_version WHERE id = ?", (old["id"],))
        summary["replaced"].append({**entry, "new": new_id})
        log(f"[{number}/{len(todo)}] replaced {old['source_id']}: {before} -> {after} letters ({language})")
    with conn:
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = json_set(inputs, '$.replaced', json(?))"
                     " WHERE id = ?", (utc_now(), canonical_json(summary["replaced"]), run_id))
    summary["run_id"] = run_id
    return summary


def have_tools() -> bool:
    return all(shutil.which(tool) for tool in ("ocrmypdf", "tesseract", "pdftotext"))
