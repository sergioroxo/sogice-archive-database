"""Vision transcription trial (5 Dec 2026): can the readers' own vision make better text from hard pages
than Tesseract, the OCR of ``archive ocr``? Results: docs/MODELS.md.

    .venv/bin/python scripts/transcribe_trial.py baseline --manifest DIR/pages.json --out DIR/out
    scripts/ms_job.sh .venv/bin/python scripts/transcribe_trial.py run --pages DIR/pages --out DIR/out --role reading
    scripts/ms_job.sh .venv/bin/python scripts/transcribe_trial.py run --pages DIR/pages --out DIR/out --role reading_second
    .venv/bin/python scripts/transcribe_trial.py score --reference DIR/reference --out DIR/out

Pages are images rendered beforehand (``pdftoppm -r 150 -png``), listed in a manifest with the PDF each
came from. Nothing here opens the database: the trial works on copies under ``data/scratch``.

* ``baseline`` writes, for each page, the text the archive has now: the page of the stored OCR copy
  (OCRmyPDF and Tesseract), else the page of a born-digital PDF's own text (pdftotext), else Tesseract
  run on the image. It also times Tesseract on every image.
* ``run`` has one model role transcribe each page (prompt transcribe-v1, thinking off, temperature 0,
  output capped). A page already done is skipped; a failed page is tried once more, then left. Per page
  it records seconds, load time, image and output tokens and whether the cap was hit.
* ``score`` counts each version's word errors against a reference transcription (made by a Claude agent
  from the page image): wrong, missing and invented words, words out of reading order, and jumps (places
  where the text goes to another part of the page).

The models are the roles' models in config/models.yaml; this script names none.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archive.config import load_models_config  # noqa: E402
from archive.ollama import OllamaClient, OllamaError, image_message, server_version  # noqa: E402

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
DEFAULT_PROMPT = "transcribe-v1"
NUM_PREDICT = 4096          # a dense page is about 1,500 tokens; a looping reply stops here
NUM_CTX = 32768             # room for a large image (a 2,000-pixel page is several thousand tokens)
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")


# -- pages and the archive's own text -------------------------------------------------------------

def page_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)


def pdf_page_text(pdf: Path, page: int) -> str:
    done = subprocess.run(["pdftotext", "-enc", "UTF-8", "-f", str(page), "-l", str(page), str(pdf), "-"],
                          capture_output=True, timeout=120, check=False)
    return done.stdout.decode("utf-8", "replace").replace("\f", "")


def tesseract_image(image: Path, language: str = "eng") -> tuple[str, float]:
    started = time.monotonic()
    done = subprocess.run(["tesseract", str(image), "-", "-l", language], capture_output=True, timeout=600,
                          check=False)
    return done.stdout.decode("utf-8", "replace"), time.monotonic() - started


def baseline(manifest: dict, pages: Path, out: Path, base: Path = Path("."), log=print) -> list[dict]:
    """The archive's current text for each page, and Tesseract's time on each image.

    PDF paths in the manifest are relative to ``base`` (the manifest's folder)."""
    (out / "baseline").mkdir(parents=True, exist_ok=True)
    (out / "tesseract").mkdir(parents=True, exist_ok=True)
    records = []
    for image in page_files(pages):
        entry = manifest.get(image.stem, {})
        fresh, seconds = tesseract_image(image)
        (out / "tesseract" / f"{image.stem}.txt").write_text(fresh, encoding="utf-8")
        if entry.get("ocr_pdf"):
            text, kind = pdf_page_text(base / entry["ocr_pdf"], entry["page"]), "stored OCR copy (Tesseract)"
        elif entry.get("text_pdf"):
            text, kind = pdf_page_text(base / entry["text_pdf"], entry["page"]), "pdftotext (born digital)"
        else:
            text, kind = fresh, "Tesseract on the image"
        (out / "baseline" / f"{image.stem}.txt").write_text(text, encoding="utf-8")
        records.append({"page": image.stem, "baseline": kind, "tesseract_seconds": round(seconds, 2),
                        "chars": len(text)})
        log(f"{image.stem}: {kind}, {len(text)} chars; tesseract {seconds:.1f} s")
    (out / "baseline" / "records.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
    return records


# -- transcription by a vision model ---------------------------------------------------------------

def load_prompt(version: str = DEFAULT_PROMPT) -> str:
    return (PROMPTS / f"{version}.md").read_text(encoding="utf-8")


def transcribe_pages(client, model: str, prompt: str, pages: list[Path], out: Path, *,
                     num_predict: int = NUM_PREDICT, num_ctx: int = NUM_CTX, log=print) -> dict:
    """Each page once, in order; the model stays loaded between pages and is unloaded after the last."""
    out.mkdir(parents=True, exist_ok=True)
    todo = [p for p in pages if not (out / f"{p.stem}.txt").exists()]
    summary = {"model": model, "pages": len(pages), "skipped": len(pages) - len(todo), "done": [], "failed": []}
    for number, page in enumerate(todo, 1):
        last = number == len(todo)
        message = image_message(prompt, [page.read_bytes()])
        error = None
        for _attempt in (1, 2):
            try:
                result = client.chat_text(model, [message], temperature=0, num_predict=num_predict,
                                          num_ctx=num_ctx, think=False, keep_alive=0 if last else "10m")
                break
            except OllamaError as exc:
                error = str(exc)
        else:
            summary["failed"].append({"page": page.stem, "error": error})
            log(f"[{number}/{len(todo)}] FAILED {page.stem}: {error}")
            continue
        (out / f"{page.stem}.txt").write_text(result.text, encoding="utf-8")
        raw = result.raw or {}
        record = {"page": page.stem, "model": result.model, "seconds": round(result.seconds, 2),
                  "load_seconds": round(raw.get("load_duration", 0) / 1e9, 2),
                  "image_and_prompt_tokens": result.prompt_tokens,
                  "prompt_seconds": round(raw.get("prompt_eval_duration", 0) / 1e9, 2),
                  "output_tokens": result.output_tokens,
                  "output_seconds": round(raw.get("eval_duration", 0) / 1e9, 2),
                  "done_reason": result.done_reason, "chars": len(result.text)}
        with (out / "timings.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        summary["done"].append(record)
        log(f"[{number}/{len(todo)}] {page.stem}: {record['seconds']} s, {record['output_tokens']} tokens,"
            f" {result.done_reason}")
    return summary


# -- scoring ---------------------------------------------------------------------------------------

MARKUP = re.compile(r"\[(?:unreadable|illegible)[^\]]*\]|\[handwritten:\s*|\]", re.I)
WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")     # letters and digits: a blank to fill in (____) is no word


def tokens(text: str) -> list[str]:
    """Words, lower case, with hyphenated words joined (so a line-end hyphen kept or dropped is not an
    error) and the transcription markup dropped."""
    text = unicodedata.normalize("NFKC", text).replace("’", "'").replace("\u00ad", "")
    text = re.sub(r"([^\W_])[-\u2010\u2011]\s*([^\W_])", r"\1\2", text)
    text = MARKUP.sub(" ", text)
    return [w.lower() for w in WORD.findall(text)]


def _trigrams(words: list[str]) -> set[tuple]:
    return {tuple(words[k:k + 3]) for k in range(len(words) - 2)}


def _mostly_in(stretch: list[str], trigrams: set[tuple]) -> bool:
    own = [tuple(stretch[k:k + 3]) for k in range(len(stretch) - 2)]
    return bool(own) and sum(t in trigrams for t in own) >= len(own) / 2


def compare(reference: list[str], version: list[str]) -> dict:
    """Word errors of ``version`` against ``reference``.

    wrong: words read as another word; missing: reference words with nothing in their place;
    invented: words that are not on the page; out_of_order: words present but in another place
    (sequence edits beyond what the words alone explain, halved: a moved word is one deletion and one
    insertion); jumps: places where the version's text goes to another part of the page or comes back
    (a stretch of three words or more, most of it found on the other side elsewhere). Two jumps (there and
    back) on a poster or a spread can be another fair order of its blocks; many mean that lines of
    different columns or boxes were interleaved.
    """
    want, got = Counter(reference), Counter(version)
    missing_all = sum((want - got).values())
    extra_all = sum((got - want).values())
    wrong = min(missing_all, extra_all)
    word_errors = max(missing_all, extra_all)
    edits = jumps = 0
    in_version, in_reference = _trigrams(version), _trigrams(reference)
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, reference, version, autojunk=False).get_opcodes():
        if tag != "equal":
            edits += max(i2 - i1, j2 - j1)
            # text the other side has too, but in another place: the reading jumped there or back
            if _mostly_in(reference[i1:i2], in_version) or _mostly_in(version[j1:j2], in_reference):
                jumps += 1
    return {"reference_words": len(reference), "words": len(version), "wrong": wrong,
            "missing": missing_all - wrong, "invented": extra_all - wrong,
            "out_of_order": max(0, round((edits - word_errors) / 2)), "jumps": jumps,
            "error_rate": round((word_errors + max(0, round((edits - word_errors) / 2))) / len(reference), 3)
            if reference else None}


def score(reference_dir: Path, out: Path, versions: list[str]) -> list[dict]:
    rows = []
    for ref in sorted(reference_dir.glob("*.txt")):
        reference = tokens(ref.read_text(encoding="utf-8"))
        for name in versions:
            path = out / name / ref.name
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            rows.append({"page": ref.stem, "version": name, **compare(reference, tokens(text))})
    return rows


# -- command line ----------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("baseline")
    b.add_argument("--manifest", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("run")
    r.add_argument("--pages", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--role", required=True, help="model role in config/models.yaml (reading, reading_second)")
    r.add_argument("--prompt", default=DEFAULT_PROMPT)
    r.add_argument("--name", help="folder name for this version (default: the role)")
    s = sub.add_parser("score")
    s.add_argument("--reference", type=Path, required=True)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--versions", nargs="+", default=["baseline", "reading", "reading_second"])
    args = ap.parse_args(argv)

    if args.cmd == "baseline":
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        baseline(manifest, args.manifest.parent / "pages", args.out, base=args.manifest.parent)
    elif args.cmd == "run":
        config = load_models_config()
        client = OllamaClient(config.base_url, config.timeout_seconds)
        model = config.model_for(args.role)
        folder = args.out / (args.name or args.role)
        summary = transcribe_pages(client, model, load_prompt(args.prompt), page_files(args.pages), folder)
        summary.update({"role": args.role, "prompt": args.prompt, "server": server_version(client),
                        "base_url": config.base_url})
        (folder / f"run-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(summary, indent=1),
                                                                            encoding="utf-8")
        return 1 if summary["failed"] else 0
    else:
        print(json.dumps(score(args.reference, args.out, args.versions), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
