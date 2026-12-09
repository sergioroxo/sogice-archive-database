"""Vision transcription (``archive transcribe``): the readers copy hard pages; a new copy of the source.

Sérgio approved the step on 5 Dec 2026 after the vision trial (docs/MODELS.md). Models quote and software
locates, so a model looking at a page image never quotes from it: it copies the page word for word, the copy is
stored as a new version of the source, and that text is read like any other. See docs/TRANSCRIBE.md.

**Which pages** (``candidates``, no model, read-only): image files; PDFs whose OCR copy is poor or empty; and
scans whose sampled pages Tesseract finds hard, by cheap signals (Tesseract's mean word confidence, words per
page, blocks of text side by side or many separate blocks). Clean one-column typeset scans are left out: there
Tesseract is nearly as good and twenty times faster.

**For each chosen version** (a scan PDF or an image file):

1. each page is rendered (``pdftoppm``, the long side about 1,700 pixels) or converted (an image file);
2. the first transcriber (role ``transcription``) copies every page, then the second (``transcription_second``)
   copies them too: one model at a time, as the Mac Studio rule asks;
3. Tesseract reads every page in the text's own language; its word boxes are kept under ``data/boxes/``, so
   located quotes can be highlighted on the page later;
4. software compares the two copies word by word, with Tesseract's words as a third vote;
5. the first copy is stored as a new version: route ``transcription``, mime ``text/plain``, pages joined by form
   feeds (page numbers kept), flags ``vision`` and ``vision_of_<scan>``. One recorded AI decision per copy
   (model, prompt, server version, the second model, its copy and the comparison counts) that can be undone;
6. a page whose copies differ too much holds the copy for review (flag ``vision_review``: not read until a
   reviewer keeps it; a packet goes to ``data/review/transcription/open/``). Otherwise the scan's own text and its
   OCR copies are marked ``superseded_by_vision``: kept and searchable, but read from the vision copy instead,
   so a page is not read twice. Each such mark is a recorded decision too.

The scan and the Tesseract copy are never replaced. A failed page is tried once more; a version with a page
that still fails is not stored and the batch goes on.
"""
from __future__ import annotations

import csv
import dataclasses
import io
import json
import re
import shutil
import sqlite3
import statistics
import subprocess
import time
import unicodedata
import uuid
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

from . import paths
from .db import canonical_json, read_copy_sql, record_decision, utc_now
from .depot import Depot
from .extract import PAGE_BREAK
from .ocr import POOR_LETTERS, is_poor, tesseract_code, tesseract_languages
from .ollama import OllamaError, image_message, server_version
from .urls import short_hash

PROMPT = "transcribe-v2"
RETRY_PROMPT = "transcribe-retry-v1"   # added when a copy was cut off at the output cap: the model looped (5 Dec)
RETRY_CAP = 2                          # a retry may write this many times the output cap (a page that is simply long)
FALLBACK_RULE = "transcribe-fallback/v1"   # Sérgio, 5 Dec: "Yes, use Qwen's page"
FALLBACK_BACKING = 0.9                 # share of the second copy's words that Tesseract read too
PAGE_RULE = "transcribe-pages/v2"      # v1, Sérgio 7 Dec (P1): a reviewer may take a held page from the second copy
PAGE_SOURCES = ("second", "tesseract", "none")   # or Tesseract and keep the rest; v2, 7 Dec (P2): a page no copy
                                       # of which is right is left untranscribed ("none") and goes to the researcher
UNTRANSCRIBED = "[Page {n} not transcribed: no copy of it was reliable. See the scan.]"
CONFIRM_CHOICES = ("first", "second", "tesseract", "typed")   # what the researcher may confirm for such a page
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
FIRST_ROLE, SECOND_ROLE = "transcription", "transcription_second"
JOB = "transcribe"
VISION, HELD, SUPERSEDED = "vision", "vision_review", "superseded_by_vision"

LONG_SIDE = 1700                      # pixels: the trial's page size
MIN_DPI, MAX_DPI = 100, 300
IMAGE_MIMES = ("image/png", "image/jpeg")   # sent as they are; other images are converted to PNG

# Candidates (calibrated on the trial's 18 pages, docs/MODELS.md)
SAMPLE_PAGES = 3                      # pages of a document that Tesseract reads to judge it
POSTER_WORDS = 80                     # fewer words a page: display type, posters, adverts
LOW_CONFIDENCE = 94.0                 # mean word confidence below this: typescripts, old or poor scans
SIDE_BY_SIDE = 2                      # pairs of paragraphs side by side: columns, boxes, pull quotes
MANY_BLOCKS, BLOCK_WORDS = 12, 20     # this many blocks of text on a page, under this many words each: boxes,
                                      # call-outs, infographics (a report's headings and lists have longer blocks)
KINDS = ("image", "poor_ocr", "poster", "layout", "low_confidence")
DEFAULT_SECONDS_PER_PAGE = 16.0

# Review: a page whose two copies differ in this many words (order aside) holds the copy
REVIEW_WORDS = 10
REVIEW_SHARE, REVIEW_SHARE_MIN_WORDS = 0.05, 3
EMPTY_BUT_TESSERACT = 20              # the copy is empty but Tesseract read this many words


class TranscribeError(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------- pages

TOOL_DIRS = "/opt/homebrew/bin:/usr/local/bin"   # Homebrew's tools, for a service started without the shell's PATH


def _tool(name: str) -> str:
    return shutil.which(name) or shutil.which(name, path=TOOL_DIRS) or name


def _run(cmd: list[str], timeout: int = 300) -> str:
    try:
        done = subprocess.run([_tool(cmd[0]), *cmd[1:]], capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TranscribeError(f"{cmd[0]}: {exc}") from exc
    if done.returncode != 0:
        raise TranscribeError(f"{cmd[0]} exit {done.returncode}: {done.stderr.decode('utf-8', 'replace')[-300:]}")
    return done.stdout.decode("utf-8", "replace")


def is_image(version) -> bool:
    return (version["mime_type"] or "").lower().startswith("image/")


def pdf_pages(path: Path) -> list[tuple[float, float]]:
    """Each page's size in points (width, height)."""
    info = _run(["pdfinfo", "-f", "1", "-l", "100000", str(path)], timeout=120)
    sizes = [(float(w), float(h)) for w, h in re.findall(r"^Page\s+\d+\s+size:\s+([\d.]+) x ([\d.]+)", info, re.M)]
    if not sizes:
        raise TranscribeError(f"no pages in {path.name}")
    return sizes


def dpi_for(width_pts: float, height_pts: float) -> int:
    """The resolution that gives the page a long side of about LONG_SIDE pixels."""
    inches = max(width_pts, height_pts) / 72
    return max(MIN_DPI, min(MAX_DPI, round(LONG_SIDE / inches))) if inches else MIN_DPI


def render_page(pdf: Path, page: int, dpi: int, dest: Path) -> Path:
    stem = dest.with_suffix("")
    # -cropbox: the page as shown (some scans carry a whole spread in the media box, the page cropped from it)
    _run(["pdftoppm", "-cropbox", "-r", str(dpi), "-f", str(page), "-l", str(page), "-png", "-singlefile", str(pdf),
          str(stem)])
    return stem.with_suffix(".png")


def image_page(src: Path, mime: str, dest: Path) -> Path:
    """An image file as a page: PNG and JPEG as they are, anything else converted to PNG."""
    if (mime or "").lower() in IMAGE_MIMES:
        dest = dest.with_suffix(".jpg" if "jpeg" in mime else ".png")
        shutil.copyfile(src, dest)
        return dest
    _run(["magick", str(src) + "[0]", str(dest.with_suffix(".png"))])
    return dest.with_suffix(".png")


# ----------------------------------------------------------------------------------- Tesseract's words

def tesseract_tsv(image: Path, language: str = "eng") -> str:
    return _run(["tesseract", str(image), "-", "-l", language, "tsv"], timeout=600)


def norm(word: str) -> str:
    return re.sub(r"[^\w]+|_", "", unicodedata.normalize("NFKC", word).replace("’", "'")).casefold()


def tsv_words(tsv: str) -> list[dict]:
    """Tesseract's words (level 5) with confidence, box and paragraph, in Tesseract's order."""
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        try:
            box = tuple(int(row[k]) for k in ("left", "top", "width", "height"))
            conf = float(row.get("conf") or -1)
        except (TypeError, ValueError):
            continue
        words.append({"text": text, "norm": norm(text), "conf": conf, "box": box,
                      "par": (row.get("block_num"), row.get("par_num")), "block": row.get("block_num")})
    return words


def tsv_text(tsv: str) -> str:
    """Tesseract's words as text, in Tesseract's order: a line per line it read, a blank line between paragraphs."""
    out, words, line_key, par_key = [], [], None, None
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        par = (row.get("block_num"), row.get("par_num"))
        key = par + (row.get("line_num"),)
        if key != line_key:
            if words:
                out.append(" ".join(words))
                words = []
            if par_key is not None and par != par_key:
                out.append("")
            line_key, par_key = key, par
        words.append(text)
    if words:
        out.append(" ".join(words))
    return "\n".join(out).strip()


def split_pages(text: str) -> list[str]:
    """A copy's pages. ``store_copy`` joins them with form feeds and ends the last with one; the second copy's
    blob has no final one. Only that final form feed is dropped, so an empty last page stays a page."""
    body = text[:-1] if text.endswith("\f") else text[:-2] if text.endswith("\f\n") else text
    return [p.strip() for p in body.split("\f")]


def page_signals(words: list[dict]) -> dict:
    """Cheap signs that a page is hard for Tesseract: its confidence, how much it found, and its layout."""
    conf = [w["conf"] for w in words if w["conf"] >= 0]
    pars: dict = {}
    for w in words:
        left, top, width, height = w["box"]
        x0, y0, x1, y1, n = pars.get(w["par"], (left, top, left + width, top + height, 0))
        pars[w["par"]] = (min(x0, left), min(y0, top), max(x1, left + width), max(y1, top + height), n + 1)
    big = [p for p in pars.values() if p[4] >= 5]
    side = 0
    for i, a in enumerate(big):
        for b in big[i + 1:]:
            overlap = min(a[3], b[3]) - max(a[1], b[1])
            if overlap > 0.5 * min(a[3] - a[1], b[3] - b[1]) and (a[2] <= b[0] or b[2] <= a[0]):
                side += 1
    return {"words": len(words), "confidence": round(statistics.mean(conf), 1) if conf else 0.0,
            "side_by_side": side, "blocks": len({w["block"] for w in words})}


# ------------------------------------------------------------------------------------------ candidates

def scan_versions(conn: sqlite3.Connection, source_ids: list[str] | None = None) -> list[sqlite3.Row]:
    """Versions a vision copy can be made of: image files and scanned PDFs (needs_ocr or scanned), of sources not
    merged into another, without a vision copy yet; one per source, the newest. Never an OCR copy or other
    transcription."""
    sql = ("SELECT v.*, s.url AS source_url FROM source_version v JOIN source s ON s.id = v.source_id"
           " WHERE s.merged_into IS NULL AND v.acquisition_route <> 'transcription'"
           " AND (lower(v.mime_type) LIKE 'image/%' OR (lower(v.path) LIKE '%.pdf' AND EXISTS"
           "      (SELECT 1 FROM json_each(v.quality_flags) WHERE value IN ('needs_ocr', 'scanned'))))"
           " AND NOT EXISTS (SELECT 1 FROM source_version o, json_each(o.quality_flags) f"
           "                 WHERE o.source_id = v.source_id AND f.value = 'vision_of_' || v.id)")
    params: list = []
    if source_ids is not None:
        sql += f" AND v.source_id IN ({','.join('?' * len(source_ids))})"
        params += source_ids
    latest: dict = {}                     # one copy of a work is enough: a source's newest scan
    for row in conn.execute(sql + " ORDER BY v.source_id, v.created_at, v.id", params):
        latest[row["source_id"]] = row
    return list(latest.values())


def ocr_copies(conn: sqlite3.Connection, version_id: str) -> list[sqlite3.Row]:
    return conn.execute("SELECT v.* FROM source_version v, json_each(v.quality_flags) f"
                        " WHERE f.value = 'ocr_of_' || ?", (version_id,)).fetchall()


def version_text(conn: sqlite3.Connection, version_id: str) -> str:
    return " ".join(r[0] for r in conn.execute(
        "SELECT text FROM passage WHERE version_id = ? ORDER BY sequence", (version_id,)))


def sample_numbers(pages: int, n: int = SAMPLE_PAGES) -> list[int]:
    """Up to ``n`` pages spread through the document (a cover is skipped when there are more pages)."""
    if pages <= n:
        return list(range(1, pages + 1))
    return sorted({max(1, round(pages * k / (n + 1))) for k in range(1, n + 1)})


def classify(version, flags: set, ocr_text: str | None, own_text: str, signals: list[dict]) -> tuple[str | None, str]:
    """(kind, why) for a version, or (None, why) for a clean scan that Tesseract reads well."""
    if is_image(version):
        return "image", "an image file"
    if "needs_ocr" in flags:
        if ocr_text is None:
            return "poor_ocr", "scanned, no OCR copy yet"
        if is_poor(ocr_text):
            return "poor_ocr", f"the OCR copy has {sum(c.isalpha() for c in ocr_text)} letters"
    elif is_poor(own_text) and sum(c.isalpha() for c in own_text) < POOR_LETTERS:
        return "poor_ocr", "scanned, little text"
    if not signals:
        return None, "no page read"
    words = statistics.mean(s["words"] for s in signals)
    conf_words = sum(s["words"] for s in signals)
    conf = (sum(s["confidence"] * s["words"] for s in signals) / conf_words) if conf_words else 0.0
    side = max(s["side_by_side"] for s in signals)
    fragmented = max((s["blocks"] for s in signals
                      if s["blocks"] >= MANY_BLOCKS and s["words"] / s["blocks"] < BLOCK_WORDS), default=0)
    if words < POSTER_WORDS:
        return "poster", f"{words:.0f} words a page"
    if side >= SIDE_BY_SIDE or fragmented:
        return "layout", (f"{side} pairs of paragraphs side by side" if side >= SIDE_BY_SIDE
                          else f"{fragmented} small blocks of text on a page")
    if conf < LOW_CONFIDENCE:
        return "low_confidence", f"Tesseract's mean confidence {conf:.1f}"
    return None, f"clean: {words:.0f} words a page, confidence {conf:.1f}"


def _sample_signals(depot: Depot, version, pages: list[tuple[float, float]], tmp: Path, language: str) -> list[dict]:
    src = depot.absolute(version["path"])
    out = []
    if is_image(version):
        out.append(page_signals(tsv_words(tesseract_tsv(image_page(src, version["mime_type"], tmp / "img"), language))))
        return out
    for number in sample_numbers(len(pages)):
        png = render_page(src, number, dpi_for(*pages[number - 1]), tmp / f"p{number}")
        out.append(page_signals(tsv_words(tesseract_tsv(png, language))))
    return out


def candidates(conn: sqlite3.Connection, depot: Depot, *, source_ids: list[str] | None = None,
               cache_path: Path | None = None, seconds_per_page: float = 2 * DEFAULT_SECONDS_PER_PAGE,
               log: Callable[[str], None] = lambda _: None) -> dict:
    """Rank the versions that need vision. Read-only on the database; sampled pages' signals are cached
    (``cache_path``) by version id, since the bytes of a version never change."""
    import tempfile
    cache = json.loads(cache_path.read_text()) if cache_path and cache_path.exists() else {}
    rows, left_out, failed = [], [], []
    todo = scan_versions(conn, source_ids)
    for number, v in enumerate(todo, 1):
        flags = set(json.loads(v["quality_flags"] or "[]"))
        try:
            pages = [(0.0, 0.0)] if is_image(v) else pdf_pages(depot.absolute(v["path"]))
            copies = ocr_copies(conn, v["id"])
            ocr_text = max((version_text(conn, c["id"]) for c in copies), key=len) if copies else None
            own = version_text(conn, v["id"])
            language = "eng"
            code = tesseract_code(ocr_text or own) if (ocr_text or own).strip() else None
            if code and code != "eng" and code in _languages():
                language = f"{code}+eng"
            signals = cache.get(v["id"])
            kind, why = classify(v, flags, ocr_text, own, signals or [])
            if kind is None and signals is None:          # judged by its pages: read a few
                with tempfile.TemporaryDirectory(prefix="archive-transcribe-") as tmp:
                    signals = _sample_signals(depot, v, pages, Path(tmp), language)
                cache[v["id"]] = signals
                kind, why = classify(v, flags, ocr_text, own, signals)
        except (TranscribeError, OSError) as exc:
            failed.append({"version_id": v["id"], "source_id": v["source_id"], "error": str(exc)})
            continue
        entry = {"source_id": v["source_id"], "version_id": v["id"], "url": v["source_url"], "kind": kind,
                 "why": why, "pages": len(pages), "language": language, "signals": signals or [],
                 "hours": round(len(pages) * seconds_per_page / 3600, 2)}
        (rows if kind else left_out).append(entry)
        if number % 20 == 0:
            log(f"[{number}/{len(todo)}] {len(rows)} candidates")
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    rows.sort(key=lambda r: (KINDS.index(r["kind"]), r["source_id"]))
    by_kind = {k: {"versions": sum(r["kind"] == k for r in rows), "pages": sum(r["pages"] for r in rows if r["kind"] == k),
                   "hours": round(sum(r["hours"] for r in rows if r["kind"] == k), 2)} for k in KINDS}
    return {"candidates": rows, "left_out": left_out, "failed": failed, "by_kind": by_kind,
            "pages": sum(r["pages"] for r in rows), "hours": round(sum(r["hours"] for r in rows), 1),
            "seconds_per_page": seconds_per_page}


_LANGS: set[str] | None = None


def _languages() -> set[str]:
    global _LANGS
    if _LANGS is None:
        _LANGS = tesseract_languages()
    return _LANGS


# ---------------------------------------------------------------------------------------- comparison

_HYPHENATED = re.compile(r"([^\W_])[-‐‑]\s*([^\W_])")
_MARKUP = re.compile(r"\[(?:unreadable|illegible)[^\]]*\]|\[handwritten:\s*|\]", re.I)
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")


def words(text: str) -> list[str]:
    """Words for comparison: lower case, no punctuation, hyphenated words joined, markup left out."""
    text = unicodedata.normalize("NFKC", text).replace("’", "'").replace("­", "")
    text = _MARKUP.sub(" ", _HYPHENATED.sub(r"\1\2", text))
    return [w.casefold() for w in _WORD.findall(text)]


def _plain(word: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", word) if unicodedata.category(c) != "Mn")


def compare(first: str, second: str, tesseract: list[str] | None) -> dict:
    """The two copies of a page word by word (order aside), with Tesseract's words as a third vote.

    ``differ``: words one copy has and the other has not (the larger side). ``first_backed``: of the first copy's
    own words, those Tesseract read too (the first copy is probably right there); ``second_backed``: the same for
    the second copy (the first is probably wrong there). ``places``: where the copies part, in the first copy's
    order, each with Tesseract's side. ``accent_differences``: the first copy's words that Tesseract read with
    other accents. Both models sometimes "correct" a source's accents the same way (the trial's Spanish page),
    which the two copies cannot show; Tesseract misses accents too, so this is a count to look at, not a vote."""
    a, b = words(first), words(second)
    ca, cb = Counter(a), Counter(b)
    only_a, only_b = ca - cb, cb - ca
    tess = Counter(tesseract or [])
    places = []
    left_a, left_b = only_a.copy(), only_b.copy()     # a word moved elsewhere in the other copy is no difference

    def own(seq: list[str], left: Counter) -> list[str]:
        out = []
        for w in seq:
            if left[w] > 0:
                left[w] -= 1
                out.append(w)
        return out
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        xs, ys = own(a[i1:i2], left_a), own(b[j1:j2], left_b)
        if not (xs or ys):
            continue
        x, y = " ".join(xs), " ".join(ys)
        side = None                       # Tesseract read nothing on the page: no vote
        if tesseract:
            has_x, has_y = all(tess[w] for w in xs), all(tess[w] for w in ys)
            side = "first" if has_x and not has_y else "second" if has_y and not has_x else "neither" if not (has_x or has_y) else "both"
        places.append({"first": x[:200], "second": y[:200], "tesseract": side})
    accents = []                          # the first copy's word and Tesseract's differ only in accents
    if tesseract:
        plain = {}
        for w in tess:
            plain.setdefault(_plain(w), w)
        accents = [(w, plain[_plain(w)]) for w in a if not tess[w] and _plain(w) in plain]
    return {"words": len(a), "second_words": len(b), "differ": max(sum(only_a.values()), sum(only_b.values())),
            "accent_differences": len(accents), "accent_examples": accents[:10],
            "first_backed": sum(min(n, tess[w]) for w, n in only_a.items()) if tesseract is not None else None,
            "second_backed": sum(min(n, tess[w]) for w, n in only_b.items()) if tesseract is not None else None,
            "tesseract_words": len(tesseract) if tesseract is not None else None, "places": places}


def tesseract_backing(copy: str, tesseract: list[str]) -> float:
    """The share of a copy's words that Tesseract read too (each word as often as Tesseract read it)."""
    own, tess = Counter(words(copy)), Counter(tesseract)
    return sum(min(n, tess[w]) for w, n in own.items()) / max(1, sum(own.values()))


def take_second(first_meta: dict, second_meta: dict, second: str, tesseract: list[str]) -> float | None:
    """Rule transcribe-fallback/v1: the page is taken from the second copy when the first is still cut off after
    its retry, the second is whole, and Tesseract (with 20 words or more on the page) read 90% of the second's
    words. Returns the backing when the rule applies, else None."""
    if first_meta.get("done_reason") != "length" or second_meta.get("done_reason") == "length":
        return None
    if len(tesseract) < EMPTY_BUT_TESSERACT or not words(second):
        return None
    backing = tesseract_backing(second, tesseract)
    return round(backing, 3) if backing >= FALLBACK_BACKING else None


def needs_review(counts: dict, *, truncated: bool = False) -> str | None:
    """Why a page holds its copy for review, or None."""
    if truncated:
        return "the copy was cut off at the output cap"
    if counts["words"] == 0 and (counts["tesseract_words"] or 0) >= EMPTY_BUT_TESSERACT:
        return f"the copy is empty but Tesseract read {counts['tesseract_words']} words"
    if counts["differ"] >= REVIEW_WORDS:
        return f"the copies differ in {counts['differ']} words"
    if counts["differ"] >= REVIEW_SHARE_MIN_WORDS and counts["differ"] >= REVIEW_SHARE * max(1, counts["words"]):
        return f"the copies differ in {counts['differ']} of {counts['words']} words"
    return None


# ---------------------------------------------------------------------------------------- the run

def load_prompt(version: str = PROMPT) -> str:
    return (PROMPTS_DIR / f"{version}.md").read_text(encoding="utf-8")


def work_dir(version_id: str) -> Path:
    return paths.data_dir() / "transcribe" / "work" / version_id


def boxes_dir(version_id: str) -> Path:
    """Tesseract's word boxes for a vision copy's pages, with the page size they were measured on."""
    return paths.data_dir() / "boxes" / version_id


def review_dir() -> Path:
    return paths.data_dir() / "review" / "transcription"


@dataclasses.dataclass
class Page:
    number: int
    image: Path
    dpi: int | None


def prepare_pages(depot: Depot, version, folder: Path) -> list[Page]:
    """Render (or convert) every page of a version into ``folder``, once."""
    folder.mkdir(parents=True, exist_ok=True)
    src = depot.absolute(version["path"])
    if is_image(version):
        done = sorted(folder.glob("page-001.*"))
        done = [p for p in done if p.suffix in (".png", ".jpg")]
        image = done[0] if done else image_page(src, version["mime_type"], folder / "page-001")
        return [Page(1, image, None)]
    pages = []
    for number, size in enumerate(pdf_pages(src), 1):
        dpi = dpi_for(*size)
        image = folder / f"page-{number:03d}.png"
        if not image.exists():
            render_page(src, number, dpi, image)
        pages.append(Page(number, image, dpi))
    return pages


def page_meta(copy: Path) -> dict:
    """What was recorded about one page's copy (beside it, as JSON); empty when nothing was."""
    meta = copy.with_suffix(".json")
    return json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}


def _cap(role) -> int:
    return int(role.extra.get("num_predict", 4096))


def _copy_once(client, role, text: str, page: Page, keep_alive, *, cap: int | None = None) -> tuple[object | None, str | None]:
    """One page, one prompt; a failed call is tried once more. Returns (result, None) or (None, error)."""
    extra, error = role.extra, None
    for _attempt in (1, 2):
        try:
            return client.chat_text(role.model, [image_message(text, [page.image.read_bytes()])],
                                    temperature=role.temperature, num_predict=cap or _cap(role),
                                    num_ctx=extra.get("num_ctx"), think=False, keep_alive=keep_alive), None
        except OllamaError as exc:
            error = str(exc)
    return None, error


def copy_pages(client, role, prompt_text: str, jobs: list[tuple[str, Page]], suffix: str, *,
               log: Callable[[str], None] = print) -> dict:
    """One model copies every page not copied yet (``page-NNN.<suffix>.txt`` beside the image); a failed page is
    tried once more. The model stays loaded between pages and is unloaded after the last.

    A copy cut off at the output cap is a loop: the model wrote spaces to place a word at the margin, or
    repeated a sentence, until the cap (5 Dec: 43 of 704 pages, every one a loop). It is copied once more with
    the retry lines (``RETRY_PROMPT``) added to the prompt and ``RETRY_CAP`` times the output cap (a page can
    also be simply long), and the meta records the retry. A page cut off before retries existed, or retried with
    a lower cap, is copied again that way only. Still cut off, it goes to review, unless rule
    transcribe-fallback/v1 takes the second copy's page (``take_second``)."""
    retry_cap = RETRY_CAP * _cap(role)
    retry_text = prompt_text.rstrip() + "\n\n" + load_prompt(RETRY_PROMPT).strip()
    todo = []
    for vid, p in jobs:
        out = p.image.with_name(f"page-{p.number:03d}.{suffix}.txt")
        earlier = page_meta(out) if out.exists() else None
        if earlier is None or (earlier.get("done_reason") == "length"
                               and (earlier.get("retry") or {}).get("num_predict", 0) < retry_cap):
            todo.append((vid, p, earlier))
    stats = {"pages": len(todo), "seconds": 0.0, "failed": [], "truncated": [], "retried": []}
    for number, (vid, page, earlier) in enumerate(todo, 1):
        keep_alive = 0 if number == len(todo) else role.extra.get("keep_alive", "10m")
        out = page.image.with_name(f"page-{page.number:03d}.{suffix}.txt")
        cut = earlier                          # the cut-off copy a retry replaces
        result, error, note = None, None, ""
        if earlier is None:
            result, error = _copy_once(client, role, prompt_text, page, keep_alive)
            if result is not None:
                stats["seconds"] += result.seconds
                if result.truncated:
                    cut = {"seconds": round(result.seconds, 2), "output_tokens": result.output_tokens}
                    note = f"{result.seconds:.1f} s, cut off; "
        if cut is not None:
            retried, error = _copy_once(client, role, retry_text, page, keep_alive, cap=retry_cap)
            if retried is not None:
                stats["seconds"] += retried.seconds
                stats["retried"].append({"version_id": vid, "page": page.number, "done_reason": retried.done_reason})
                result, note = retried, note + "retried: "
            elif result is None:               # a cached cut-off copy and a failed retry: left for the next run
                log(f"  [{number}/{len(todo)}] retry FAILED {vid} page {page.number}: {error}")
                continue
        if result is None:
            stats["failed"].append({"version_id": vid, "page": page.number, "error": error})
            log(f"  [{number}/{len(todo)}] FAILED {vid} page {page.number}: {error}")
            continue
        out.write_text(result.text, encoding="utf-8")
        meta = {"model": result.model, "seconds": round(result.seconds, 2), "output_tokens": result.output_tokens,
                "image_and_prompt_tokens": result.prompt_tokens, "done_reason": result.done_reason}
        if note.endswith("retried: "):
            meta["retry"] = {"prompt": RETRY_PROMPT, "because": "cut off at the output cap", "num_predict": retry_cap,
                             "cut_seconds": cut.get("seconds"), "cut_output_tokens": cut.get("output_tokens")}
        out.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
        if result.truncated:
            stats["truncated"].append({"version_id": vid, "page": page.number})
        log(f"  [{number}/{len(todo)}] {vid} page {page.number}: {note}{result.seconds:.1f} s, {result.done_reason}")
    return stats


def _readable_others(conn: sqlite3.Connection, scan) -> list[sqlite3.Row]:
    """What the reader would read besides a vision copy of ``scan``: the scan's own text and its OCR copies."""
    rows = [scan] if conn.execute("SELECT 1 FROM passage WHERE version_id = ? LIMIT 1", (scan["id"],)).fetchone() else []
    return rows + [c for c in ocr_copies(conn, scan["id"])]


def _set_flags(conn: sqlite3.Connection, version_id: str, add: set = frozenset(), drop: set = frozenset()) -> tuple[list, list]:
    row = conn.execute("SELECT quality_flags FROM source_version WHERE id = ?", (version_id,)).fetchone()
    before = sorted(json.loads(row[0] or "[]"))
    after = sorted((set(before) | set(add)) - set(drop))
    conn.execute("UPDATE source_version SET quality_flags = ? WHERE id = ?", (canonical_json(after), version_id))
    return before, after


def supersede_others(conn: sqlite3.Connection, vision_id: str, scan, *, actor_kind: str, actor_id: str,
                     run_id: str | None) -> list[str]:
    """Mark the scan's text and OCR copies as read from the vision copy instead (one decision each)."""
    marked = []
    for other in _readable_others(conn, scan):
        before, after = _set_flags(conn, other["id"], add={SUPERSEDED})
        if before == after:
            continue
        record_decision(conn, actor_kind=actor_kind, actor_id=actor_id, run_id=run_id, action="supersede",
                        target_table="source_version", target_id=other["id"],
                        reason=f"Read from the vision copy {vision_id} instead; kept and searchable",
                        previous_state={"quality_flags": before},
                        new_state={"quality_flags": after, "vision_copy": vision_id})
        marked.append(other["id"])
    return marked


def store_copy(conn: sqlite3.Connection, depot: Depot, scan, texts: list[str], *, flags: list[str]) -> tuple[str, str]:
    """The first copy's pages as one text file (pages joined by form feeds); returns (version id, path)."""
    data = ("\n\f\n".join(t.strip() for t in texts) + "\n\f").encode("utf-8")   # every page ends with a form feed
    stored = depot.put(data, "txt")
    version_id = "ver_" + short_hash(f"{scan['source_id']}|{stored.sha256}")
    conn.execute(
        "INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
        " quality_flags, captured_at, created_at) VALUES (?,?,?,?,?, 'text/plain', 'transcription', ?, ?, ?)",
        (version_id, scan["source_id"], stored.sha256, stored.relative_path, stored.size,
         canonical_json(sorted(flags)), scan["captured_at"], utc_now()))
    return version_id, stored.relative_path


def _language_for(text: str) -> str:
    code = tesseract_code(text) if text.strip() else None
    return f"{code}+eng" if code and code != "eng" and code in _languages() else "eng"


def _write_packet(conn, scan, version_id: str, pages: list[dict], images: dict[int, Path]) -> Path:
    root = review_dir()
    for sub in ("open", "verdicts", "done", "researcher", "images"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    lines = [f"# Vision copy {version_id} of {scan['source_id']} (scan {scan['id']})", "",
             f"Source: {scan['source_url'] if 'source_url' in scan.keys() else ''}", "",
             "Two models copied each page; software compared the copies. The copy stored is the first one. Look at "
             "each page image below and decide whether the stored copy can be read as the source's text.", "",
             "Write `data/review/transcription/verdicts/" + version_id + ".json`:",
             '`{"verdict": "keep" | "withdraw" | "needs_researcher", "reason": "…", "confidence": "high" | "low"}`.',
             "keep: the copy is read like any other text. withdraw: the copy is taken out (undone). A low confidence "
             "or needs_researcher goes to Sérgio.",
             'A keep may take single pages from the second copy or from Tesseract where the stored page is wrong '
             'and that one is right, or leave a page untranscribed where no copy of it is right (rule '
             f'{PAGE_RULE}): add `"pages": {{"12": "second", "40": "tesseract", "41": "none"}}`. A page is copied '
             'whole from that copy, never retyped; a page left untranscribed goes to Sérgio. Withdraw only when the '
             "pages left untranscribed would be most of the copy.", ""]
    for p in pages:
        image = images.get(p["page"])
        copy = root / "images" / f"{version_id}-p{p['page']:03d}{image.suffix if image else '.png'}"
        if image and image.exists():
            shutil.copyfile(image, copy)
        lines += [f"## Page {p['page']}: {p['review']}", "", f"Image: `{copy}`", "",
                  f"Words: first copy {p['words']}, second {p['second_words']}, Tesseract {p['tesseract_words']}; "
                  f"differ {p['differ']}."
                  + (f" Accents read otherwise by Tesseract: {', '.join(f'{x} / {y}' for x, y in p['accent_examples'])}."
                     if p["accent_examples"] else ""), "",
                  "| First copy (stored) | Second copy | Tesseract has |", "|---|---|---|"]
        for place in p["places"][:60]:
            lines.append(f"| {place['first'] or '—'} | {place['second'] or '—'} | {place['tesseract'] or '—'} |")
        lines += ["", "Stored text of the page:", "", "```", p["text"][:6000], "```", ""]
        if p.get("second_text") is not None:
            lines += ["Second copy of the page (`\"second\"`):", "", "```", p["second_text"][:6000], "```", "",
                      "Tesseract's page (`\"tesseract\"`):", "", "```", p.get("tesseract_text", "")[:6000], "```", ""]
    path = root / "open" / f"{version_id}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run(conn: sqlite3.Connection, depot: Depot, client, first_role, second_role, *,
        source_ids: list[str] | None = None, dry_run: bool = False, prompt: str = PROMPT,
        log: Callable[[str], None] = print) -> dict:
    """Make vision copies of the chosen sources' scans (see the module text)."""
    todo = scan_versions(conn, source_ids)
    pages_of = {}
    for v in todo:
        try:
            pages_of[v["id"]] = 1 if is_image(v) else len(pdf_pages(depot.absolute(v["path"])))
        except TranscribeError as exc:
            pages_of[v["id"]] = 0
            log(f"cannot open {v['id']}: {exc}")
    per_page = float(first_role.extra.get("seconds_per_page", DEFAULT_SECONDS_PER_PAGE)) * 2
    summary: dict = {"versions": len(todo), "pages": sum(pages_of.values()), "dry_run": dry_run, "prompt": prompt,
                     "estimated_hours": round(sum(pages_of.values()) * per_page / 3600, 2), "done": [], "held": [],
                     "failed": [], "models": [first_role.model, second_role.model]}
    if dry_run or not todo:
        summary["plan"] = [{"source_id": v["source_id"], "version_id": v["id"], "pages": pages_of[v["id"]]} for v in todo]
        return summary
    prompt_text = load_prompt(prompt)
    server = server_version(client)
    run_id = f"run_{uuid.uuid4().hex}"
    with conn:
        conn.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at) VALUES (?, 'transcription', ?, ?, ?, ?)",
                     (run_id, first_role.model, prompt, canonical_json(
                         {"job": JOB, "second_model": second_role.model, "ollama_version": server,
                          "versions": [v["id"] for v in todo], "long_side": LONG_SIDE}), utc_now()))
    jobs, pages_by = [], {}
    for v in todo:
        try:
            pages_by[v["id"]] = prepare_pages(depot, v, work_dir(v["id"]))
            jobs += [(v["id"], p) for p in pages_by[v["id"]]]
        except (TranscribeError, OSError) as exc:
            summary["failed"].append({"source_id": v["source_id"], "version_id": v["id"], "error": f"pages: {exc}"})
    log(f"{len(jobs)} pages of {len(pages_by)} versions; first copies ({first_role.model})")
    first = copy_pages(client, first_role, prompt_text, jobs, "first", log=log)
    log(f"second copies ({second_role.model})")
    second = copy_pages(client, second_role, prompt_text, jobs, "second", log=log)
    failed_versions = {f["version_id"] for f in first["failed"] + second["failed"]}
    for v in todo:
        if v["id"] not in pages_by:
            continue
        if v["id"] in failed_versions:
            summary["failed"].append({"source_id": v["source_id"], "version_id": v["id"],
                                      "error": "a page could not be copied twice"})
            continue
        try:
            result = _finish_version(conn, depot, v, pages_by[v["id"]], run_id=run_id, first_role=first_role,
                                     second_role=second_role, prompt=prompt, server=server)
        except (TranscribeError, OSError, sqlite3.Error) as exc:
            summary["failed"].append({"source_id": v["source_id"], "version_id": v["id"], "error": f"{type(exc).__name__}: {exc}"})
            log(f"FAILED {v['source_id']}: {exc}")
            continue
        (summary["held"] if result["held"] else summary["done"]).append(result)
        log(f"{v['source_id']}: {result['version_id']} ({result['pages']} pages"
            + (f"; second copy: pages {', '.join(map(str, result['from_second']))}" if result["from_second"] else "")
            + (f"; held for review: pages {', '.join(map(str, result['review_pages']))}" if result["held"] else "") + ")")
    with conn:
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, seconds = ?, error = ? WHERE id = ?",
                     (utc_now(), round(first["seconds"], 1),
                      canonical_json(summary["failed"]) if summary["failed"] else None, run_id))
    summary.update({"run_id": run_id, "server": server, "seconds_first": round(first["seconds"], 1),
                    "seconds_second": round(second["seconds"], 1)})
    return summary


def _finish_version(conn, depot: Depot, scan, pages: list[Page], *, run_id: str, first_role, second_role,
                    prompt: str, server: str | None) -> dict:
    """Compare, store, decide, keep the word boxes, and hold or supersede: one version, one transaction."""
    firsts = [p.image.with_name(f"page-{p.number:03d}.first.txt").read_text(encoding="utf-8") for p in pages]
    seconds = [p.image.with_name(f"page-{p.number:03d}.second.txt").read_text(encoding="utf-8") for p in pages]
    language = _language_for("\n".join(firsts))
    tsvs, rows = [], []
    for i, (page, a, b) in enumerate(zip(pages, firsts, seconds)):
        tsv = tesseract_tsv(page.image, language)
        tsvs.append(tsv)
        tess_words = [w["norm"] for w in tsv_words(tsv) if w["norm"]]
        counts = compare(a, b, tess_words)
        meta = page_meta(page.image.with_name(f"page-{page.number:03d}.first.txt"))
        second_meta = page_meta(page.image.with_name(f"page-{page.number:03d}.second.txt"))
        backing = take_second(meta, second_meta, b, tess_words)
        if backing is not None:              # the first copy still loops: the page is the second copy's
            firsts[i] = a = b
        why = None if backing is not None else needs_review(counts, truncated=meta.get("done_reason") == "length")
        rows.append({"page": page.number, **{k: v for k, v in counts.items() if k != "places"},
                     "retried": "retry" in meta, "second_retried": "retry" in second_meta,
                     "from_second": backing is not None, "second_backing": backing,
                     "review": why, "places": counts["places"], "text": a.strip(), "second_text": b.strip(),
                     "tesseract_text": tsv_text(tsv)})
    from_second = [r["page"] for r in rows if r["from_second"]]
    review_pages = [r["page"] for r in rows if r["review"]]
    flags = [VISION, f"vision_of_{scan['id']}"] + ([HELD] if review_pages else [])
    second_blob = depot.put("\n\f\n".join(s.strip() for s in seconds).encode("utf-8"), "txt")
    with conn:
        version_id, path = store_copy(conn, depot, scan, firsts, flags=flags)
        decision = record_decision(
            conn, actor_kind="model", actor_id=first_role.model, run_id=run_id, action="propose",
            target_table="source_version", target_id=version_id,
            reason=f"Vision copy of {scan['id']}, page by page (prompt {prompt}); compared with a second copy"
                   + (f"; pages {', '.join(map(str, from_second))} taken from the second copy ({FALLBACK_RULE}:"
                      f" the first was cut off after its retry; Tesseract backs the second)" if from_second else "")
                   + (f"; held for review: pages {', '.join(map(str, review_pages))}" if review_pages else ""),
            new_state={"job": JOB, "scan": scan["id"], "model": first_role.model, "second_model": second_role.model,
                       "prompt": prompt, "retry_prompt": RETRY_PROMPT, "ollama_version": server, "language": language,
                       "second_copy_pages": from_second, "fallback_rule": FALLBACK_RULE if from_second else None,
                       "second_copy": second_blob.relative_path, "boxes": str(boxes_dir(version_id).relative_to(paths.data_dir())),
                       "pages": [{k: r[k] for k in ("page", "words", "second_words", "differ", "first_backed",
                                                     "second_backed", "tesseract_words", "accent_differences",
                                                     "accent_examples", "retried", "second_retried", "from_second",
                                                     "second_backing", "review")}
                                 for r in rows]})
        superseded = [] if review_pages else supersede_others(conn, version_id, scan, actor_kind="model",
                                                              actor_id=first_role.model, run_id=run_id)
    folder = boxes_dir(version_id)
    folder.mkdir(parents=True, exist_ok=True)
    for page, tsv in zip(pages, tsvs):
        (folder / f"page-{page.number:03d}.tsv").write_text(tsv, encoding="utf-8")
    (folder / "pages.json").write_text(json.dumps(
        {"scan": scan["id"], "language": language, "long_side": LONG_SIDE, "render": "pdftoppm -cropbox -r <dpi>",
         "pages": [{"page": p.number, "dpi": p.dpi, "image": p.image.name} for p in pages]}, indent=1), encoding="utf-8")
    packet = _write_packet(conn, scan, version_id, [r for r in rows if r["review"]],
                           {p.number: p.image for p in pages}) if review_pages else None
    for p in pages:                                   # the renders can be made again from the scan
        if p.image.exists() and not is_image(scan):
            p.image.unlink()
    return {"source_id": scan["source_id"], "scan": scan["id"], "version_id": version_id, "decision": decision["id"],
            "pages": len(pages), "held": bool(review_pages), "review_pages": review_pages,
            "packet": str(packet) if packet else None, "superseded": superseded, "language": language,
            "from_second": from_second,
            "differ": sum(r["differ"] for r in rows), "words": sum(r["words"] for r in rows)}


# ---------------------------------------------------------------------------------------------- undo

def _refs(conn: sqlite3.Connection, target: str) -> list[tuple[str, str]]:
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return [(t, fk[3]) for t in tables for fk in conn.execute(f"PRAGMA foreign_key_list({t})") if fk[2] == target]


def references(conn: sqlite3.Connection, version_id: str) -> dict:
    """What refers to a version or its passages, beyond the sections and passages the indexer made from it."""
    found = {}
    for table, column in _refs(conn, "passage"):
        if table in ("passage", "section"):
            continue
        n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} IN (SELECT id FROM passage WHERE version_id = ?)",
                         (version_id,)).fetchone()[0]
        if n:
            found[f"{table}.{column}"] = n
    for table, column in _refs(conn, "source_version"):
        if table in ("passage", "section"):
            continue
        n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (version_id,)).fetchone()[0]
        if n:
            found[f"{table}.{column}"] = n
    return found


def undo(conn: sqlite3.Connection, decision_id: str, *, reason: str, actor_id: str = "sergio",
         actor_kind: str = "researcher", run_id: str | None = None) -> dict:
    """Take a vision copy out: by the id of the decision that stored it. The scan's text and OCR copies are read
    again; the copy, its sections and passages are removed (it is software output, made again from the scan at any
    time) when nothing else refers to them; otherwise nothing changes and the references are listed."""
    if not reason or not reason.strip():
        raise TranscribeError("undo needs a reason")
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (decision_id,)).fetchone()
    if not d or d["action"] != "propose" or d["target_table"] != "source_version" \
            or json.loads(d["new_state"] or "{}").get("job") != JOB:
        raise TranscribeError(f"{decision_id} is not the decision that stored a vision copy")
    version_id = d["target_id"]
    version = conn.execute("SELECT * FROM source_version WHERE id = ?", (version_id,)).fetchone()
    if version is None:
        raise TranscribeError(f"the vision copy {version_id} is gone already")
    if conn.execute("SELECT 1 FROM decision WHERE reverts_decision_id = ?", (decision_id,)).fetchone():
        raise TranscribeError(f"{decision_id} was undone already")
    used = references(conn, version_id)
    if used:
        raise TranscribeError(f"the vision copy {version_id} is in use ({used}); undo or supersede its readings first")
    marks = conn.execute(
        "SELECT * FROM decision d WHERE action = 'supersede' AND target_table = 'source_version'"
        " AND json_extract(new_state, '$.vision_copy') = ?"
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


# -------------------------------------------------------------------------------------------- review

def _page_words(taken: dict) -> str:
    """'pages 5, 9 from the second copy; page 70 not transcribed' for a decision's reason."""
    parts = []
    for src in PAGE_SOURCES:
        ns = [n for n, s in sorted(taken.items()) if s == src]
        if ns:
            what = "not transcribed" if src == "none" else ("from Tesseract" if src == "tesseract" else f"from the {src} copy")
            parts.append(f"page{'s' if len(ns) > 1 else ''} {', '.join(map(str, ns))} {what}")
    return "; ".join(parts)


def _tesseract_page(state: dict, number: int) -> str:
    return tsv_text((paths.data_dir() / state["boxes"] / f"page-{number:03d}.tsv").read_text(encoding="utf-8"))


def replace_pages(conn: sqlite3.Connection, depot: Depot, held, stored, choices: dict, *, reason: str,
                  actor_id: str, actor_kind: str, run_id: str | None) -> dict:
    """Rule transcribe-pages (Sérgio, 7 Dec: v1, P1; v2, P2): a held copy kept with some pages taken from the
    second copy or from Tesseract, or left untranscribed where no copy of the page is right (``"none"``: the page
    holds only the ``UNTRANSCRIBED`` line, nothing in it can be quoted, and it waits for the researcher,
    ``confirm_page``). The result is stored as a new vision copy (a ``propose`` decision by the reviewer that names
    each page and what it holds, undone like any vision copy), it is read instead of the scan's text and OCR
    copies, and the held copy is undone. Pages are copied whole from what the second model or Tesseract wrote,
    never retyped."""
    state = json.loads(stored["new_state"])
    first = split_pages(depot.absolute(held["path"]).read_text(encoding="utf-8"))
    second = split_pages(depot.absolute(state["second_copy"]).read_text(encoding="utf-8"))
    if len(first) != len(state.get("pages") or first) or len(second) != len(first):
        raise TranscribeError(f"{held['id']}: the copies do not have the same pages ({len(first)}, {len(second)})")
    texts, taken = list(first), {}
    for key, source in sorted(choices.items(), key=lambda kv: int(kv[0])):
        number = int(key)
        if not 1 <= number <= len(first) or source not in PAGE_SOURCES:
            raise TranscribeError(f"page {key}: {source!r}; pages are 1 to {len(first)}, each "
                                  + " or ".join(repr(s) for s in PAGE_SOURCES))
        if source == "second":
            texts[number - 1] = second[number - 1]
        elif source == "tesseract":
            texts[number - 1] = _tesseract_page(state, number)
        else:
            texts[number - 1] = UNTRANSCRIBED.format(n=number)
        taken[number] = source
    if not taken:
        raise TranscribeError("pages names no page to take")
    scan = conn.execute("SELECT * FROM source_version WHERE id = ?", (state["scan"],)).fetchone()
    said = _page_words(taken)
    with conn:
        version_id, _ = store_copy(conn, depot, scan, texts, flags=[VISION, f"vision_of_{scan['id']}"])
        new_state = {**state, "page_rule": PAGE_RULE, "pages_taken": {str(n): s for n, s in taken.items()},
                     "pages_untranscribed": [n for n, s in taken.items() if s == "none"],
                     "replaces": held["id"], "reviewed_decision": stored["id"],
                     "boxes": str(boxes_dir(version_id).relative_to(paths.data_dir()))}
        decision = record_decision(
            conn, actor_kind=actor_kind, actor_id=actor_id, run_id=run_id, action="propose",
            target_table="source_version", target_id=version_id,
            reason=f"Review ({PAGE_RULE}): the held copy {held['id']} kept with {said}; the other pages are the first "
                   f"copy's. {reason}", new_state=new_state)
        superseded = supersede_others(conn, version_id, scan, actor_kind=actor_kind, actor_id=actor_id, run_id=run_id)
    old_boxes = paths.data_dir() / state["boxes"]
    if old_boxes.is_dir():
        shutil.copytree(old_boxes, boxes_dir(version_id), dirs_exist_ok=True)
    undo(conn, stored["id"], reason=f"Review: replaced by {version_id} ({PAGE_RULE}: {said})", actor_id=actor_id,
         actor_kind=actor_kind, run_id=run_id)
    return {"version_id": version_id, "decision": decision["id"], "replaces": held["id"], "pages_taken": taken,
            "superseded": superseded}


# -------------------------------------------------------------------------------- the researcher's pages

def _standing_copy(conn: sqlite3.Connection, version_id: str):
    """A vision copy that is read (not held, not superseded) and the decision that stored it, or (None, None)."""
    v = conn.execute("SELECT * FROM source_version WHERE id = ?", (version_id,)).fetchone()
    if v is None:
        return None, None
    flags = set(json.loads(v["quality_flags"] or "[]"))
    if VISION not in flags or flags & {HELD, SUPERSEDED}:
        return None, None
    d = conn.execute("SELECT * FROM decision d WHERE target_table = 'source_version' AND target_id = ?"
                     " AND action = 'propose' AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id)"
                     " ORDER BY seq DESC LIMIT 1", (version_id,)).fetchone()
    return (v, d) if d is not None else (None, None)


def untranscribed_copies(conn: sqlite3.Connection) -> list[dict]:
    """The vision copies read now with pages left untranscribed (rule transcribe-pages/v2), for the researcher."""
    out = []
    for d in conn.execute(
            "SELECT d.target_id, d.created_at, json_extract(d.new_state, '$.pages_untranscribed') AS pages"
            " FROM decision d WHERE d.action = 'propose' AND d.target_table = 'source_version'"
            " AND json_array_length(json_extract(d.new_state, '$.pages_untranscribed')) > 0"
            " AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id) ORDER BY d.seq"):
        v, stored = _standing_copy(conn, d["target_id"])
        if v is None or stored["target_id"] != d["target_id"]:
            continue
        state = json.loads(stored["new_state"])
        out.append({"version_id": v["id"], "source_id": v["source_id"], "scan": state["scan"],
                    "pages": state.get("pages_untranscribed") or [], "page_count": len(state.get("pages") or []),
                    "stored_at": stored["created_at"]})
    return out


def page_copies(conn: sqlite3.Connection, depot: Depot, version_id: str, number: int) -> dict:
    """What the archive has of one page of a vision copy: the text it holds now, the first and second models'
    copies and Tesseract's reading (each None where it is not kept)."""
    v, stored = _standing_copy(conn, version_id)
    if v is None:
        raise TranscribeError(f"{version_id} is not a vision copy that is read now")
    state = json.loads(stored["new_state"])
    held = split_pages(depot.absolute(v["path"]).read_text(encoding="utf-8"))
    if not 1 <= number <= len(held):
        raise TranscribeError(f"{version_id} has pages 1 to {len(held)}")

    def read(path: Path) -> str | None:
        return path.read_text(encoding="utf-8").strip() if path.is_file() else None
    second = None
    if state.get("second_copy") and depot.absolute(state["second_copy"]).is_file():
        pages = split_pages(depot.absolute(state["second_copy"]).read_text(encoding="utf-8"))
        second = pages[number - 1] if len(pages) == len(held) else None
    boxes = paths.data_dir() / state.get("boxes", "") / f"page-{number:03d}.tsv"
    return {"version_id": v["id"], "source_id": v["source_id"], "scan": state["scan"], "page": number,
            "page_count": len(held), "untranscribed": number in (state.get("pages_untranscribed") or []),
            "held": held[number - 1],
            "first": read(work_dir(state["scan"]) / f"page-{number:03d}.first.txt"),
            "second": second, "tesseract": tsv_text(boxes.read_text(encoding="utf-8")) if boxes.is_file() else None}


def confirm_page(conn: sqlite3.Connection, depot: Depot, version_id: str, number: int, choice: str, *,
                 reason: str, text: str | None = None, actor_id: str = "sergio",
                 actor_kind: str = "researcher") -> dict:
    """The researcher settles a page left untranscribed (rule transcribe-pages/v2): he takes the first or second
    model's copy or Tesseract's reading as it stands, or types the page from the scan (``typed``). The copy is
    stored again with that page, as a new vision copy in his name (a ``propose`` decision that names the page and
    where its words came from; undone like any vision copy). The copy it replaces is kept and searchable but no
    longer read (``superseded_by_vision``), so the readings already made from it stay until the source is read
    again: it joins ``read_again_queue``."""
    if not reason or not reason.strip():
        raise TranscribeError("a page is confirmed with a reason")
    if choice not in CONFIRM_CHOICES:
        raise TranscribeError(f"choice {choice!r}: one of {', '.join(CONFIRM_CHOICES)}")
    copies = page_copies(conn, depot, version_id, number)
    if not copies["untranscribed"]:
        raise TranscribeError(f"page {number} of {version_id} is not a page left untranscribed")
    page = (text or "").strip() if choice == "typed" else copies[choice]
    if not page:
        raise TranscribeError(f"there is no {choice} text for page {number}" if choice != "typed"
                              else "type the page's text first")
    if "\f" in page:
        raise TranscribeError("one page at a time: the text holds a page break")
    v, stored = _standing_copy(conn, version_id)
    state = json.loads(stored["new_state"])
    scan = conn.execute("SELECT * FROM source_version WHERE id = ?", (state["scan"],)).fetchone()
    texts = split_pages(depot.absolute(v["path"]).read_text(encoding="utf-8"))
    texts[number - 1] = page
    words_from = {"first": "the first model's copy", "second": "the second model's copy",
                  "tesseract": "Tesseract's reading", "typed": "typed from the scan"}[choice]
    with conn:
        new_id, _ = store_copy(conn, depot, scan, texts, flags=[VISION, f"vision_of_{scan['id']}"])
        new_state = {**state, "page_rule": PAGE_RULE,
                     "pages_taken": {**(state.get("pages_taken") or {}), str(number): choice},
                     "pages_untranscribed": [n for n in state.get("pages_untranscribed") or [] if n != number],
                     "replaces": version_id, "confirmed_page": number, "reviewed_decision": stored["id"],
                     "boxes": str(boxes_dir(new_id).relative_to(paths.data_dir()))}
        decision = record_decision(
            conn, actor_kind=actor_kind, actor_id=actor_id, run_id=None, action="propose",
            target_table="source_version", target_id=new_id,
            reason=f"Page {number} of {version_id} confirmed ({PAGE_RULE}): {words_from}. {reason.strip()}",
            new_state=new_state)
        before, after = _set_flags(conn, version_id, add={SUPERSEDED})
        record_decision(conn, actor_kind=actor_kind, actor_id=actor_id, run_id=None, action="supersede",
                        target_table="source_version", target_id=version_id,
                        reason=f"Read from {new_id} instead, with page {number} confirmed; kept and searchable",
                        previous_state={"quality_flags": before},
                        new_state={"quality_flags": after, "vision_copy": new_id})
        supersede_others(conn, new_id, scan, actor_kind=actor_kind, actor_id=actor_id, run_id=None)
    old_boxes = paths.data_dir() / state["boxes"]
    if old_boxes.is_dir():
        shutil.copytree(old_boxes, boxes_dir(new_id), dirs_exist_ok=True)
    return {"version_id": new_id, "decision": decision["id"], "replaces": version_id, "page": number,
            "choice": choice, "left": new_state["pages_untranscribed"]}


def read_again_queue(conn: sqlite3.Connection) -> list[dict]:
    """Sources read before whose copy was stored since their last reading: to be read again. A vision copy (a page
    taken from another copy, a page confirmed by the researcher, a copy stored again) or a fresh OCR copy that
    replaced an old text layer (rule ocr-layers/v1, archive/layers.py): a copy stored by a recorded decision, read
    now (``db.read_copy_sql``)."""
    out = []
    for v in conn.execute(
            "SELECT v.id, v.source_id, d.created_at FROM source_version v JOIN decision d"
            " ON d.target_table = 'source_version' AND d.target_id = v.id AND d.action = 'propose'"
            " WHERE EXISTS (SELECT 1 FROM json_each(v.quality_flags) WHERE value IN (?, 'ocr'))"
            f" AND {read_copy_sql('v')}"
            " AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id)"
            " ORDER BY d.seq", (VISION,)):
        last = conn.execute("SELECT MAX(finished_at) FROM run WHERE role = 'reading' AND outcome = 'succeeded'"
                            " AND json_extract(inputs, '$.source_id') = ?", (v["source_id"],)).fetchone()[0]
        if last and last < v["created_at"]:
            out.append({"source_id": v["source_id"], "version_id": v["id"], "stored_at": v["created_at"],
                        "last_read": last})
    return out


def page_image(conn: sqlite3.Connection, depot: Depot, version_id: str, number: int) -> Path:
    """One page of the scan a vision copy was made from, as an image (rendered once, kept under
    ``data/transcribe/pages/<scan>/``)."""
    d = conn.execute("SELECT new_state FROM decision WHERE target_table = 'source_version' AND target_id = ?"
                     " AND action = 'propose' ORDER BY seq DESC LIMIT 1", (version_id,)).fetchone()
    scan_id = json.loads(d["new_state"] or "{}").get("scan") if d else None
    scan = conn.execute("SELECT * FROM source_version WHERE id = ?", (scan_id,)).fetchone() if scan_id else None
    if scan is None:
        raise TranscribeError(f"{version_id} is not a vision copy")
    folder = paths.data_dir() / "transcribe" / "pages" / scan["id"]
    folder.mkdir(parents=True, exist_ok=True)
    done = [p for p in folder.glob(f"page-{number:03d}.*") if p.suffix in (".png", ".jpg")]
    if done:
        return done[0]
    src = depot.absolute(scan["path"])
    if is_image(scan):
        if number != 1:
            raise TranscribeError("an image file has one page")
        return image_page(src, scan["mime_type"], folder / "page-001")
    sizes = pdf_pages(src)
    if not 1 <= number <= len(sizes):
        raise TranscribeError(f"the scan has pages 1 to {len(sizes)}")
    return render_page(src, number, dpi_for(*sizes[number - 1]), folder / f"page-{number:03d}.png")


def apply_review(conn: sqlite3.Connection, *, reviewer: str, actor_kind: str = "model",
                 depot: Depot | None = None) -> dict:
    """Record the verdicts in ``data/review/transcription/verdicts/``: keep (the copy is read, the scan's text and
    OCR copies are read from it instead), withdraw (undone), needs_researcher or low confidence (to Sérgio, nothing
    changes). A keep may name pages to take from the second copy or from Tesseract, or to leave untranscribed
    where no copy is right (``"pages": {"12": "second", "40": "tesseract", "41": "none"}``, rule transcribe-pages):
    the copy is stored again with those pages (``replace_pages``); the new copies are listed under
    ``new_versions`` for indexing."""
    depot = depot or Depot(paths.data_dir())
    new_versions: list[str] = []
    root = review_dir()
    for sub in ("open", "verdicts", "done", "researcher"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    run_id = None
    if actor_kind == "model":
        run_id = f"run_{uuid.uuid4().hex}"
        with conn:
            conn.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome, finished_at)"
                         " VALUES (?, 'audit', ?, NULL, ?, ?, 'succeeded', ?)",
                         (run_id, reviewer, canonical_json({"job": "transcribe review"}), utc_now(), utc_now()))
    counts, problems = Counter(), []
    for path in sorted((root / "verdicts").glob("*.json")):
        version_id = path.stem
        packet = root / "open" / f"{version_id}.md"
        try:
            verdict = json.loads(path.read_text(encoding="utf-8"))
            choice, why = verdict.get("verdict"), (verdict.get("reason") or "").strip()
            if choice not in ("keep", "withdraw", "needs_researcher") or not why:
                raise TranscribeError("a verdict needs verdict keep|withdraw|needs_researcher and a reason")
            v = conn.execute("SELECT * FROM source_version WHERE id = ?", (version_id,)).fetchone()
            if v is None or HELD not in json.loads(v["quality_flags"] or "[]"):
                raise TranscribeError(f"{version_id} is not a vision copy held for review")
            stored = conn.execute("SELECT * FROM decision WHERE target_id = ? AND action = 'propose'"
                                  " AND target_table = 'source_version' ORDER BY seq DESC LIMIT 1", (version_id,)).fetchone()
            if choice == "needs_researcher" or verdict.get("confidence") == "low":
                shutil.move(str(path), root / "researcher" / path.name)
                if packet.exists():
                    shutil.copyfile(packet, root / "researcher" / packet.name)
                counts["to_researcher"] += 1
                continue
            pages = verdict.get("pages") or {}
            if pages and (choice != "keep" or not isinstance(pages, dict)):
                raise TranscribeError("pages go with a keep verdict, as {\"page number\": \"second\" | \"tesseract\""
                                      " | \"none\"}")
            if choice == "withdraw":
                undo(conn, stored["id"], reason=f"Review: {why}", actor_id=reviewer, actor_kind=actor_kind, run_id=run_id)
            elif pages:
                made = replace_pages(conn, depot, v, stored, pages, reason=why, actor_id=reviewer,
                                     actor_kind=actor_kind, run_id=run_id)
                new_versions.append(made["version_id"])
                counts["keep_with_pages"] += 1
                counts.update("pages_untranscribed" if s == "none" else "pages_taken"
                              for s in made["pages_taken"].values())
            else:
                scan = conn.execute("SELECT * FROM source_version WHERE id = ?",
                                    (json.loads(stored["new_state"])["scan"],)).fetchone()
                with conn:
                    before, after = _set_flags(conn, version_id, drop={HELD})
                    record_decision(conn, actor_kind=actor_kind, actor_id=reviewer, run_id=run_id, action="confirm",
                                    target_table="source_version", target_id=version_id, reason=f"Review: {why}",
                                    previous_state={"quality_flags": before}, new_state={"quality_flags": after})
                    supersede_others(conn, version_id, scan, actor_kind=actor_kind, actor_id=reviewer, run_id=run_id)
            shutil.move(str(path), root / "done" / path.name)
            if packet.exists():
                shutil.move(str(packet), root / "done" / packet.name)
            counts[choice] += 1
        except (TranscribeError, ValueError, KeyError, TypeError) as exc:
            problems.append({"verdict": path.name, "problem": str(exc)})
    return {"run_id": run_id, "counts": dict(counts), "problems": problems, "new_versions": new_versions}


# -------------------------------------------------------------------------------------------- report

def candidates_markdown(result: dict) -> str:
    lines = ["# Vision transcription: candidates", "",
             f"{len(result['candidates'])} versions, {result['pages']} pages, about {result['hours']} hours for both "
             f"copies ({result['seconds_per_page']:.0f} s a page). Left out as clean: {len(result['left_out'])}; "
             f"could not be judged: {len(result['failed'])}.", "",
             "| Kind | Versions | Pages | Hours |", "|---|---:|---:|---:|"]
    lines += [f"| {k} | {v['versions']} | {v['pages']} | {v['hours']} |" for k, v in result["by_kind"].items()]
    lines += ["", "| Source | Version | Kind | Why | Pages | Hours |", "|---|---|---|---|---:|---:|"]
    lines += [f"| [{r['source_id']}]({r['url']}) | {r['version_id']} | {r['kind']} | {r['why']} | {r['pages']} | {r['hours']} |"
              for r in result["candidates"]]
    lines += ["", "## Left out (clean)", "", "| Source | Why | Pages |", "|---|---|---:|"]
    lines += [f"| [{r['source_id']}]({r['url']}) | {r['why']} | {r['pages']} |" for r in result["left_out"]]
    return "\n".join(lines) + "\n"


def have_tools() -> bool:
    return all(_tool(t) != t for t in ("pdftoppm", "pdfinfo", "tesseract", "magick"))
