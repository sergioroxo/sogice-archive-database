"""Vision trial, parts A and B (5 Dec 2026; Sérgio: "Yes, add it"). Results: docs/MODELS.md.

A. Reading with the page image. Each reader reads a page's transcription with prompt read-v4 twice: on the
   text alone, and on the same text with the page image attached (and one paragraph saying what the image
   is for). Software locates every quote in that one transcription, so both readers' quotes, with or without
   the image, point into the same text and can still be reconciled. Nothing is written to the database.

    scripts/ms_job.sh .venv/bin/python scripts/vision_read_trial.py read --manifest M --out DIR --role reading
    scripts/ms_job.sh .venv/bin/python scripts/vision_read_trial.py read --manifest M --out DIR --role reading_second
    .venv/bin/python scripts/vision_read_trial.py compare --manifest M --out DIR

B. Located quotes boxed on the page. Tesseract's word boxes for the page (TSV, kept); the words of each
   located quote's span in the transcription are matched to Tesseract's words by text alignment (each quote
   on its own, so a different reading order does not matter) and drawn on the page image.

    .venv/bin/python scripts/vision_read_trial.py boxes --manifest M --out DIR

The manifest is a JSON list of pages: {"page", "image", "text" (the transcription), "header"}; paths are
relative to the manifest's folder. Model and settings are the reading role's (config/models.yaml); the
second reader is the same role with the reading_second model, as in ``archive read --both``.
"""
from __future__ import annotations

import argparse
import base64
import csv
import dataclasses
import io
import json
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from archive import read  # noqa: E402
from archive.config import load_models_config  # noqa: E402
from archive.ollama import OllamaClient, server_version  # noqa: E402
from archive.quote_locator import locate_quote  # noqa: E402

PROMPT = "read-v4"
UNIT_CHARS = 1500          # about one archive passage
IMAGE_NOTE = ("The image of this page is attached. Use it to see the layout: which words are a heading, a "
              "caption, a pull quote, a logo, a name under a photo, and who is pictured. Quote only from the "
              "units' text: software looks for your quotes there, and a quote that is not in the units is lost.")
CONDITIONS = ("text", "image")


# -- A: reading ------------------------------------------------------------------------------------

def units_from_text(text: str, target: int = UNIT_CHARS) -> list[dict]:
    """Consecutive slices of ``text`` (whole paragraphs, about ``target`` characters), with their offsets."""
    paragraphs = [m.span() for m in re.finditer(r"\S(?:.*?\S)?(?=\n\s*\n|\s*\Z)", text, re.S)]
    units: list[list[int]] = []
    for start, end in paragraphs:
        if units and end - units[-1][0] <= target:
            units[-1][1] = end
        else:
            units.append([start, end])
    return [{"start": s, "text": text[s:e], "page_start": None, "time_start": None, "version_id": "page"}
            for s, e in units]


def read_page(client, role, prompt, header: str, text: str, image: bytes | None = None) -> dict:
    """One read-v4 call on a page's transcription, with or without its image; quotes located in the text."""
    units = units_from_text(text)
    messages, records = read.build_messages(prompt, header, units, None, (1, 1))
    if image is not None:
        messages[1] = {**messages[1], "content": IMAGE_NOTE + "\n\n" + messages[1]["content"],
                       "images": [base64.b64encode(image).decode("ascii")]}
    extra = role.extra
    result = client.chat_json(
        role.model, messages, schema=read.response_schema([r["unit_id"] for r in records], prompt.features),
        temperature=role.temperature, num_predict=int(extra.get("num_predict", 4096)),
        num_ctx=extra.get("num_ctx"), think=extra.get("think", False), keep_alive=extra.get("keep_alive", 0))
    data = result.data if isinstance(result.data, dict) else {}
    starts = {r["unit_id"]: r["start"] for r in records}
    statements = []
    for s in read.statements_of(data):
        found = locate_quote(s.get("quote") or "", records, preferred_unit_id=s.get("unit"))
        statements.append({**s, "located": bool(found),
                           "start": starts[found["unit_id"]] + found["start"] if found else None,
                           "end": starts[found["unit_id"]] + found["end"] if found else None})
    return {"model": result.model, "seconds": round(result.seconds, 2), "input_tokens": result.prompt_tokens,
            "output_tokens": result.output_tokens, "done_reason": result.done_reason, "units": len(records),
            "statements": statements, "entities": data.get("entities") or [],
            "relations": data.get("relations") or []}


def read_all(client, role, prompt, manifest: list[dict], base: Path, out: Path, log=print) -> list[dict]:
    """Every page in both conditions; done ones are skipped; the model is unloaded after the last call."""
    folder = out / role.model.replace(":", "_").replace("/", "_")
    folder.mkdir(parents=True, exist_ok=True)
    todo = [(p, c) for p in manifest for c in CONDITIONS
            if not (folder / f"{p['page']}.{c}.json").exists()]
    done = []
    for number, (page, condition) in enumerate(todo, 1):
        keep = 0 if number == len(todo) else "10m"
        r = dataclasses.replace(role, extra={**role.extra, "keep_alive": keep})
        text = (base / page["text"]).read_text(encoding="utf-8")
        image = (base / page["image"]).read_bytes() if condition == "image" else None
        result = read_page(client, r, prompt, page["header"], text, image)
        result.update({"page": page["page"], "condition": condition, "prompt": prompt.version})
        (folder / f"{page['page']}.{condition}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False),
                                                                encoding="utf-8")
        done.append(result)
        located = sum(s["located"] for s in result["statements"])
        log(f"[{number}/{len(todo)}] {page['page']} {condition}: {located}/{len(result['statements'])} located,"
            f" {result['seconds']} s, {result['done_reason']}")
    return done


def _key(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def compare(text_run: dict, image_run: dict) -> dict:
    """Pair the located statements of the two conditions by overlapping spans; list what changed."""
    a = [s for s in text_run["statements"] if s["located"]]
    b = [s for s in image_run["statements"] if s["located"]]
    used: set[int] = set()
    pairs, only_text = [], []
    for s in a:
        best, overlap = None, 0
        for k, t in enumerate(b):
            o = min(s["end"], t["end"]) - max(s["start"], t["start"])
            if k not in used and o > overlap:
                best, overlap = k, o
        if best is None:
            only_text.append(s)
            continue
        used.add(best)
        t = b[best]
        pairs.append({"text": s, "image": t,
                      "speaker_changed": _key(s.get("speaker")) != _key(t.get("speaker")),
                      "stance_changed": s.get("stance") != t.get("stance"),
                      "attribution_changed": s.get("attribution") != t.get("attribution")})
    return {"pairs": pairs, "only_text": only_text, "only_image": [t for k, t in enumerate(b) if k not in used],
            "unlocated_text": [s for s in text_run["statements"] if not s["located"]],
            "unlocated_image": [s for s in image_run["statements"] if not s["located"]],
            "seconds": (text_run["seconds"], image_run["seconds"]),
            "input_tokens": (text_run["input_tokens"], image_run["input_tokens"])}


# -- B: quotes boxed on the page --------------------------------------------------------------------

NORM = re.compile(r"[^\w]+")


def _norm(word: str) -> str:
    return NORM.sub("", word.replace("’", "'")).casefold()


def tesseract_tsv(image: Path, language: str = "eng") -> str:
    done = subprocess.run(["tesseract", str(image), "-", "-l", language, "tsv"], capture_output=True,
                          timeout=600, check=False)
    return done.stdout.decode("utf-8", "replace")


def tsv_words(tsv: str) -> list[dict]:
    """Tesseract's words (level 5) with their boxes and line keys, in Tesseract's order."""
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") == "5" and _norm(row.get("text") or ""):
            words.append({"text": row["text"], "norm": _norm(row["text"]),
                          "box": tuple(int(row[k]) for k in ("left", "top", "width", "height")),
                          "line": (row["block_num"], row["par_num"], row["line_num"])})
    return words


def span_words(text: str, start: int, end: int) -> list[str]:
    return [n for m in re.finditer(r"\S+", text[start:end]) if (n := _norm(m.group()))]


MIN_SHARE = 0.5           # fewer of the quote's words found together on the page: no box at all


def _best_stretch(quote: list[str], norms: list[str]) -> list[tuple[int, int]]:
    """(quote word, page word) pairs from the stretch of the page that matches the most of ``quote``."""
    best: list[tuple[int, int]] = []
    width = len(quote) + max(3, len(quote) // 4)
    for i in range(len(norms)):
        if norms[i] not in quote:
            continue
        matcher = SequenceMatcher(None, quote, norms[i:i + width], autojunk=False)
        pairs = [(b.a + k, i + b.b + k) for b in matcher.get_matching_blocks() for k in range(b.size)]
        if len(pairs) > len(best):
            best = pairs
    return best


def match_quote(quote: list[str], words: list[dict]) -> list[int]:
    """Indexes of Tesseract words matched to the quote's words. Each quote is aligned on its own, so
    Tesseract's reading order does not matter: first the stretch of the page that matches the most of the
    quote, then, once, each run of three or more quote words left over (Tesseract may have put a line's
    first words in another block). When less than half of the quote is found, the quote is not on
    Tesseract's page (display type, text on a picture) and gets no box rather than a box on a stray word."""
    if not quote:
        return []
    norms = [w["norm"] for w in words]
    pairs = _best_stretch(quote, norms)
    matched = {q for q, _ in pairs}
    used = {w for _, w in pairs}
    run: list[int] = []
    for q in range(len(quote) + 1):
        if q < len(quote) and q not in matched:
            run.append(q)
            continue
        if len(run) >= 3:
            extra = [(run[a], w) for a, w in _best_stretch([quote[k] for k in run], norms) if w not in used]
            if len(extra) >= MIN_SHARE * len(run):
                pairs += extra
                used |= {w for _, w in extra}
        run = []
    hits = sorted(used)
    return hits if len(hits) >= max(1, MIN_SHARE * len(quote)) else []


def line_rects(words: list[dict], hits: list[int]) -> list[tuple[int, int, int, int]]:
    """One rectangle (x0, y0, x1, y1) per Tesseract line covering the matched words on it."""
    by_line: dict = {}
    for k in hits:
        left, top, width, height = words[k]["box"]
        x0, y0, x1, y1 = by_line.get(words[k]["line"], (left, top, left + width, top + height))
        by_line[words[k]["line"]] = (min(x0, left), min(y0, top), max(x1, left + width), max(y1, top + height))
    return list(by_line.values())


def draw(image: Path, rects: list[tuple[int, int, int, int]], dest: Path) -> None:
    cmd = ["magick", str(image), "-fill", "rgba(255,200,0,0.4)", "-stroke", "none"]   # a highlighter
    for x0, y0, x1, y1 in sorted(set(rects)):
        cmd += ["-draw", f"rectangle {x0 - 2},{y0 - 2} {x1 + 2},{y1 + 2}"]
    subprocess.run(cmd + [str(dest)], check=True, timeout=120)


SENTENCE = re.compile(r"\S[^.!?]*[.!?]+[\"'’”)]*(?=\s|$)")


def sentence_spans(text: str, every: int) -> list[tuple[int, int]]:
    """Every ``every``-th sentence of ``text`` (of three words or more), as stand-in quotes."""
    spans = [m.span() for m in SENTENCE.finditer(text) if len(m.group().split()) >= 3]
    return spans[::every]


def boxes(manifest: list[dict], base: Path, out: Path, log=print) -> list[dict]:
    """Box every located quote of every reading (both readers, both conditions, each span once). A page
    with ``"sample_every": N`` and no readings gets every N-th sentence of its transcription instead."""
    (out / "tsv").mkdir(parents=True, exist_ok=True)
    (out / "boxed").mkdir(parents=True, exist_ok=True)
    report = []
    for page in manifest:
        image = base / page["image"]
        tsv = tesseract_tsv(image, page.get("language", "eng"))   # as archive ocr: the text's own language too
        (out / "tsv" / f"{page['page']}.tsv").write_text(tsv, encoding="utf-8")
        words = tsv_words(tsv)
        text = (base / page["text"]).read_text(encoding="utf-8")
        spans = sorted({(s["start"], s["end"]) for f in sorted(out.glob(f"*/{page['page']}.*.json"))
                        for s in json.loads(f.read_text(encoding="utf-8"))["statements"] if s["located"]})
        if not spans and page.get("sample_every"):
            spans = sentence_spans(text, int(page["sample_every"]))
        rects = []
        for start, end in spans:
            quote = span_words(text, start, end)
            hits = match_quote(quote, words)
            rects += line_rects(words, hits)
            report.append({"page": page["page"], "start": start, "end": end, "quote": text[start:end],
                           "words": len(quote), "boxed": len(hits), "rects": line_rects(words, hits)})
        none = sum(1 for r in report if r["page"] == page["page"] and not r["boxed"])
        draw(image, rects, out / "boxed" / f"{page['page']}.png")
        got = [r for r in report if r["page"] == page["page"]]
        log(f"{page['page']}: {len(words)} Tesseract words; {len(got)} quotes, "
            f"{sum(r['boxed'] for r in got)}/{sum(r['words'] for r in got)} quote words boxed, {none} quotes without a box")
    (out / "boxes.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return report


# -- command line ----------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("read", "compare", "boxes"):
        p = sub.add_parser(name)
        p.add_argument("--manifest", type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
        if name == "read":
            p.add_argument("--role", choices=("reading", "reading_second"), required=True)
    args = ap.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    base = args.manifest.parent
    if args.cmd == "read":
        config = load_models_config()
        role = config.role("reading")
        if args.role == "reading_second":
            role = dataclasses.replace(role, model=config.model_for("reading_second"))
        client = OllamaClient(config.base_url, config.timeout_seconds)
        print(f"server {server_version(client)}, model {role.model}, prompt {PROMPT}")
        read_all(client, role, read.load_prompt(PROMPT), manifest, base, args.out)
    elif args.cmd == "compare":
        result = {}
        for folder in sorted(p for p in args.out.iterdir() if p.is_dir() and p.name not in ("tsv", "boxed")):
            for page in manifest:
                runs = [folder / f"{page['page']}.{c}.json" for c in CONDITIONS]
                if all(r.exists() for r in runs):
                    a, b = (json.loads(r.read_text(encoding="utf-8")) for r in runs)
                    result[f"{folder.name}/{page['page']}"] = compare(a, b)
        (args.out / "compare.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
        for key, c in result.items():
            print(f"{key}: {len(c['pairs'])} pairs, speaker changed {sum(p['speaker_changed'] for p in c['pairs'])},"
                  f" stance changed {sum(p['stance_changed'] for p in c['pairs'])}; only text {len(c['only_text'])},"
                  f" only image {len(c['only_image'])}; unlocated {len(c['unlocated_text'])}/"
                  f"{len(c['unlocated_image'])}; seconds {c['seconds']}; input tokens {c['input_tokens']}")
    else:
        boxes(manifest, base, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
