"""scripts/transcribe_trial.py: page transcription by a vision model, and word-error counts."""
import json
import sys
from pathlib import Path

from archive.ollama import ChatResult, OllamaError

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import transcribe_trial as trial  # noqa: E402


class FakeClient:
    """Replays replies; an exception in the list is raised for that call."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat_text(self, model, messages, **options):
        self.calls.append((model, messages, options))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(data=None, text=reply, model=model, seconds=2.5, prompt_tokens=900,
                          output_tokens=40, done_reason="stop",
                          raw={"load_duration": 3e9, "prompt_eval_duration": 1e9, "eval_duration": 1.4e9})


def pages(tmp_path, names):
    folder = tmp_path / "pages"
    folder.mkdir()
    for name in names:
        (folder / name).write_bytes(b"\x89PNG" + name.encode())
    (folder / "notes.txt").write_text("not a page")
    return trial.page_files(folder)


def test_transcribe_pages_keeps_the_model_loaded_until_the_last_page(tmp_path):
    files = pages(tmp_path, ["b.png", "a.png", "c.jpg"])
    assert [p.name for p in files] == ["a.png", "b.png", "c.jpg"]
    out = tmp_path / "out"
    client = FakeClient(["page a", "page b", "page c"])
    summary = trial.transcribe_pages(client, "vision:1", "Copy.", files, out, log=lambda *_: None)
    assert [r["page"] for r in summary["done"]] == ["a", "b", "c"] and not summary["failed"]
    assert [c[2]["keep_alive"] for c in client.calls] == ["10m", "10m", 0]
    assert all(c[2]["think"] is False and c[2]["temperature"] == 0 and c[2]["num_predict"] == trial.NUM_PREDICT
               for c in client.calls)
    assert client.calls[0][1][0]["content"] == "Copy." and len(client.calls[0][1][0]["images"]) == 1
    assert (out / "b.txt").read_text() == "page b"
    record = json.loads((out / "timings.jsonl").read_text().splitlines()[0])
    assert record == {"page": "a", "model": "vision:1", "seconds": 2.5, "load_seconds": 3.0,
                      "image_and_prompt_tokens": 900, "prompt_seconds": 1.0, "output_tokens": 40,
                      "output_seconds": 1.4, "done_reason": "stop", "chars": 6}


def test_transcribe_pages_skips_done_pages_and_retries_once(tmp_path):
    files = pages(tmp_path, ["a.png", "b.png", "c.png"])
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.txt").write_text("done before")
    client = FakeClient([OllamaError("busy"), "page b", OllamaError("x"), OllamaError("y")])
    summary = trial.transcribe_pages(client, "m", "Copy.", files, out, log=lambda *_: None)
    assert summary["skipped"] == 1
    assert [r["page"] for r in summary["done"]] == ["b"]
    assert summary["failed"] == [{"page": "c", "error": "y"}]
    assert (out / "a.txt").read_text() == "done before" and not (out / "c.txt").exists()


def test_tokens_join_line_end_hyphens_and_drop_markup():
    text = "The conver-\nsion  of [handwritten: Frank’s] notes; [unreadable] END."
    assert trial.tokens(text) == ["the", "conversion", "of", "frank's", "notes", "end"]
    assert trial.tokens("cross-\nhormone, cross-hormone") == trial.tokens("crosshormone crosshormone")
    assert trial.tokens("desire for ______. Help") == ["desire", "for", "help"]


def test_compare_counts_wrong_missing_invented_and_order():
    ref = "one two three four five six".split()
    assert trial.compare(ref, ref)["error_rate"] == 0
    wrong = trial.compare(ref, "one two tree four five six".split())
    assert (wrong["wrong"], wrong["missing"], wrong["invented"], wrong["out_of_order"]) == (1, 0, 0, 0)
    missing = trial.compare(ref, "one two five six".split())
    assert (missing["wrong"], missing["missing"], missing["invented"]) == (0, 2, 0)
    invented = trial.compare(ref, "one two three four five six seven".split())
    assert (invented["invented"], invented["error_rate"]) == (1, round(1 / 6, 3))
    moved = trial.compare(ref, "four five six one two three".split())
    assert (moved["wrong"], moved["missing"], moved["invented"], moved["out_of_order"]) == (0, 0, 0, 3)
    assert moved["jumps"] == 2 and wrong["jumps"] == 0
    # two columns of three lines (a, b, c | d, e, f), read across: a d b e c f
    columns = [f"{line}{k}" for line in "abcdef" for k in range(4)]
    across = [f"{line}{k}" for line in "adbecf" for k in range(4)]
    assert trial.compare(columns, across)["jumps"] >= 3
    lost = trial.compare(columns, columns[:4] + ["x1", "x2", "x3", "x4"] + columns[8:])
    assert lost["jumps"] == 0 and lost["wrong"] == 4
    assert trial.compare([], [])["error_rate"] is None


def test_score_reads_each_version_and_counts_an_absent_one_as_empty(tmp_path):
    ref = tmp_path / "reference"
    ref.mkdir()
    (ref / "p1.txt").write_text("alpha beta gamma")
    (tmp_path / "out" / "baseline").mkdir(parents=True)
    (tmp_path / "out" / "baseline" / "p1.txt").write_text("alpha beta")
    rows = trial.score(ref, tmp_path / "out", ["baseline", "reading"])
    assert [(r["version"], r["missing"]) for r in rows] == [("baseline", 1), ("reading", 3)]


def test_baseline_prefers_the_stored_ocr_copy(tmp_path, monkeypatch):
    folder = tmp_path / "pages"
    folder.mkdir()
    for name in ("scan-1.png", "img.png"):
        (folder / name).write_bytes(b"\x89PNG")
    monkeypatch.setattr(trial, "tesseract_image", lambda image, language="eng": (f"fresh {image.stem}", 0.5))
    monkeypatch.setattr(trial, "pdf_page_text", lambda pdf, page: f"stored {pdf.name} p{page}")
    manifest = {"scan-1": {"ocr_pdf": "ocr.pdf", "page": 3}}
    records = trial.baseline(manifest, folder, tmp_path / "out", base=tmp_path, log=lambda *_: None)
    assert [(r["page"], r["baseline"]) for r in records] == [
        ("img", "Tesseract on the image"), ("scan-1", "stored OCR copy (Tesseract)")]
    assert (tmp_path / "out" / "baseline" / "scan-1.txt").read_text() == "stored ocr.pdf p3"
    assert (tmp_path / "out" / "tesseract" / "scan-1.txt").read_text() == "fresh scan-1"


def test_the_prompt_exists():
    assert "[unreadable]" in trial.load_prompt()
