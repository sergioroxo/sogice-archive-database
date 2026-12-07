"""archive/transcribe.py: vision copies of hard pages, compared, stored, held or superseding, undone."""
import base64
import json

import pytest

from archive import db, read, transcribe
from archive.__main__ import main
from archive.config import RoleConfig
from archive.depot import Depot
from archive.index_text import TextIndexer, pending_versions
from archive.ollama import ChatResult, OllamaError

NOW = "2026-12-05T12:00:00Z"
FIRST = RoleConfig(name="transcription", model="vision-a:31b", temperature=0.0,
                   extra={"num_predict": 4096, "num_ctx": 32768, "keep_alive": "10m", "seconds_per_page": 16})
SECOND = RoleConfig(name="transcription_second", model="vision-b:27b", temperature=0.0, extra=FIRST.extra)
PAGE1 = ("The ministry offered counselling to change the sexual orientation of young people in the region. "
         "Its leaders called it healing.")
PAGE2 = "Former members later described the sessions as harmful and asked the government to ban them."
HEADER = "\t".join(["level", "page_num", "block_num", "par_num", "line_num", "word_num", "left", "top", "width",
                    "height", "conf", "text"])


def tsv(*paragraphs):
    """Tesseract TSV: each paragraph (block, left, top, text, conf) in lines of ten 25-pixel words."""
    rows = [HEADER]
    for block, left, top, text, conf in paragraphs:      # ten words a line
        for k, word in enumerate(text.split()):
            rows.append("\t".join(map(str, [5, 1, block, 1, k // 10 + 1, k % 10 + 1, left + 30 * (k % 10),
                                             top + 15 * (k // 10), 25, 12, conf, word])))
    return "\n".join(rows) + "\n"


def add_passage(conn, vid, text, n=1):
    conn.execute("INSERT INTO section(id, version_id, sequence, type, char_start, char_end, created_at)"
                 " VALUES (?, ?, 1, 'body', 0, ?, ?)", (f"sec_{vid}", vid, len(text), NOW))
    conn.execute("INSERT INTO passage(id, version_id, section_id, sequence, char_start, char_end, page_start, page_end,"
                 " text, text_sha256, language, created_at) VALUES (?, ?, ?, 1, 0, ?, 1, 1, ?, ?, 'en', ?)",
                 (f"p_{vid}", vid, f"sec_{vid}", len(text), text, str(n) * 64, NOW))


class FakeClient:
    """Copies by model and page (the fake renders put the page number in the image bytes)."""

    def __init__(self, copies, fail=(), cut=(), loops=()):
        # cut: always cut off at the cap; loops: cut off unless the retry lines are in the prompt
        self.copies, self.fail, self.cut, self.loops, self.calls = copies, list(fail), list(cut), list(loops), []

    def chat_text(self, model, messages, **options):
        page = int(base64.b64decode(messages[0]["images"][0]).decode().split()[-1])
        retry = transcribe.load_prompt(transcribe.RETRY_PROMPT).strip() in messages[0]["content"]
        self.calls.append((model, page, options) + (("retry",) if retry else ()))
        if (model, page) in self.fail:
            raise OllamaError("busy")
        if (model, page) in self.loops and not retry:
            return ChatResult(data=None, text="AIDS" + " " * 5000, model=model, seconds=60.0, prompt_tokens=1400,
                              output_tokens=4096, done_reason="length")
        return ChatResult(data=None, text=self.copies[(model, page)], model=model, seconds=2.0, prompt_tokens=1400,
                          output_tokens=100, done_reason="length" if (model, page) in self.cut else "stop")

    base_url = None


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path / "data"))
    conn = db.connect(tmp_path / "archive.db")
    db.init_db(conn)
    depot = Depot(tmp_path / "data")
    scan = depot.put(b"%PDF-1.4 two scanned pages", "pdf")
    ocr_pdf = depot.put(b"%PDF-1.4 two scanned pages under an OCR text layer", "pdf")
    with conn:
        conn.execute("INSERT INTO source(id, url, created_at) VALUES ('s1', 'https://example.org/s1.pdf', ?)", (NOW,))
        for vid, blob, route, flags in (("vscan", scan, "live_fetch", ["needs_ocr", "no_text"]),
                                        ("vocr", ocr_pdf, "transcription", ["ocr", "ocr_of_vscan", "scanned"])):
            conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
                         " quality_flags, captured_at, created_at) VALUES (?, 's1', ?, ?, ?, 'application/pdf', ?, ?, ?, ?)",
                         (vid, blob.sha256, blob.relative_path, blob.size, route, json.dumps(flags), "2019-06-01", NOW))
        add_passage(conn, "vocr", "The rninistry offered counseIling to change")
    monkeypatch.setattr(transcribe, "pdf_pages", lambda path: [(612.0, 792.0), (612.0, 792.0)])

    def render(pdf, page, dpi, dest):
        out = dest.with_suffix(".png")
        out.write_bytes(f"PNG page {page}".encode())
        return out
    monkeypatch.setattr(transcribe, "render_page", render)
    monkeypatch.setattr(transcribe, "tesseract_tsv", lambda image, language="eng": tsv(
        (1, 100, 100, PAGE1 if b"page 1" in image.read_bytes() else PAGE2, 91)))
    monkeypatch.setattr(transcribe, "_languages", lambda: {"eng", "spa"})
    yield conn, depot, tmp_path / "data"
    conn.close()


def copies(second_page2=PAGE2):
    return {("vision-a:31b", 1): PAGE1, ("vision-a:31b", 2): PAGE2,
            ("vision-b:27b", 1): PAGE1, ("vision-b:27b", 2): second_page2}


def flags(conn, vid):
    return json.loads(conn.execute("SELECT quality_flags FROM source_version WHERE id = ?", (vid,)).fetchone()[0])


def test_dpi_samples_and_words():
    assert transcribe.dpi_for(612, 792) == 155 and transcribe.dpi_for(720, 180) == 170
    assert transcribe.dpi_for(2000, 2000) == transcribe.MIN_DPI and transcribe.dpi_for(100, 50) == transcribe.MAX_DPI
    assert transcribe.sample_numbers(2) == [1, 2] and transcribe.sample_numbers(12) == [3, 6, 9]
    assert transcribe.words("Self-accept-\nance, [unreadable] [handwritten: Dean’s] ____ GOd!") == \
        ["selfacceptance", "dean's", "god"]


def test_signals_and_kinds():
    columns = transcribe.tsv_words(tsv((1, 50, 100, "one two three four five six", 96), (2, 700, 100, "a b c d e f g", 96)))
    signals = transcribe.page_signals(columns)
    assert signals == {"words": 13, "confidence": 96.0, "side_by_side": 1, "blocks": 2}
    image = {"mime_type": "image/webp"}
    pdf = {"mime_type": "application/pdf"}
    clean = {"words": 400, "confidence": 96.0, "side_by_side": 0, "blocks": 4}
    assert transcribe.classify(image, set(), None, "", [])[0] == "image"
    assert transcribe.classify(pdf, {"needs_ocr"}, None, "", [])[0] == "poor_ocr"
    assert transcribe.classify(pdf, {"needs_ocr"}, "x" * 50, "", [])[0] == "poor_ocr"
    assert transcribe.classify(pdf, {"needs_ocr"}, "word " * 300, "", [clean])[0] is None
    assert transcribe.classify(pdf, {"scanned"}, None, "word " * 300, [{**clean, "words": 40}])[0] == "poster"
    assert transcribe.classify(pdf, {"scanned"}, None, "word " * 300, [clean, {**clean, "side_by_side": 3}])[0] == "layout"
    assert transcribe.classify(pdf, {"scanned"}, None, "word " * 300, [{**clean, "blocks": 14}])[0] is None
    assert transcribe.classify(pdf, {"scanned"}, None, "word " * 300, [{**clean, "words": 230, "blocks": 14}])[0] == "layout"
    assert transcribe.classify(pdf, {"scanned"}, None, "word " * 300, [{**clean, "confidence": 91.0}])[0] == "low_confidence"


def test_compare_counts_differences_and_tesseract_sides():
    same = transcribe.compare(PAGE1, PAGE1.upper().replace(".", ""), [])
    assert same["differ"] == 0 and same["places"] == []
    got = transcribe.compare("Me dí cuenta de la verdad", "Me di cuenta de verdad", ["me", "dí", "cuenta", "de", "verdad"])
    assert got["differ"] == 2 and got["first_backed"] == 1 and got["second_backed"] == 0
    assert [(p["first"], p["second"], p["tesseract"]) for p in got["places"]] == [("dí", "di", "first"), ("la", "", "second")]
    assert (got["accent_differences"], got["accent_examples"]) == (0, [])
    spanish = transcribe.compare("La invité a que pasáramos juntos", "La invité a que pasáramos juntos",
                                 ["la", "invite", "a", "que", "pasaramos", "juntos"])
    assert spanish["differ"] == 0 and spanish["accent_examples"] == [("invité", "invite"), ("pasáramos", "pasaramos")]
    moved = transcribe.compare("alpha beta. gamma delta.", "gamma delta. alpha beta.", None)
    assert moved["differ"] == 0 and moved["places"] == [] and moved["first_backed"] is None
    assert transcribe.needs_review({"words": 400, "differ": 9, "tesseract_words": 400}) is None
    assert "10 words" in transcribe.needs_review({"words": 400, "differ": 10, "tesseract_words": 400})
    assert "3 of 17" in transcribe.needs_review({"words": 17, "differ": 3, "tesseract_words": 15})
    assert "empty" in transcribe.needs_review({"words": 0, "differ": 0, "tesseract_words": 25})
    assert "cut off" in transcribe.needs_review({"words": 9, "differ": 0, "tesseract_words": 9}, truncated=True)


def test_a_run_stores_the_first_copy_and_reads_it_instead_of_the_ocr_copy_then_undo(setup):
    conn, depot, data = setup
    client = FakeClient(copies())
    assert transcribe.scan_versions(conn)[0]["id"] == "vscan"            # never the OCR copy
    plan = transcribe.run(conn, depot, client, FIRST, SECOND, dry_run=True, log=lambda _: None)
    assert (plan["versions"], plan["pages"], plan["estimated_hours"]) == (1, 2, round(2 * 32 / 3600, 2))
    assert client.calls == [] and conn.execute("SELECT COUNT(*) FROM run").fetchone()[0] == 0
    summary = transcribe.run(conn, depot, client, FIRST, SECOND, log=lambda _: None)
    assert [(m, p) for m, p, _ in client.calls] == [("vision-a:31b", 1), ("vision-a:31b", 2),
                                                     ("vision-b:27b", 1), ("vision-b:27b", 2)]  # one model at a time
    assert [c[2]["keep_alive"] for c in client.calls] == ["10m", 0, "10m", 0]
    assert client.calls[0][2]["think"] is False and not summary["failed"] and not summary["held"]
    done = summary["done"][0]
    vid = done["version_id"]
    v = conn.execute("SELECT * FROM source_version WHERE id = ?", (vid,)).fetchone()
    assert (v["acquisition_route"], v["mime_type"], v["captured_at"]) == ("transcription", "text/plain", "2019-06-01")
    assert flags(conn, vid) == ["vision", "vision_of_vscan"]
    assert depot.absolute(v["path"]).read_text() == PAGE1 + "\n\f\n" + PAGE2 + "\n\f"
    decision = conn.execute("SELECT * FROM decision WHERE id = ?", (done["decision"],)).fetchone()
    state = json.loads(decision["new_state"])
    assert (decision["actor_id"], decision["action"], state["second_model"], state["prompt"]) == \
        ("vision-a:31b", "propose", "vision-b:27b", "transcribe-v2")
    assert [p["differ"] for p in state["pages"]] == [0, 0] and state["pages"][0]["tesseract_words"] == 20
    assert (data / state["second_copy"]).exists()
    assert sorted(p.name for p in (data / "boxes" / vid).iterdir()) == ["page-001.tsv", "page-002.tsv", "pages.json"]
    assert flags(conn, "vocr") == ["ocr", "ocr_of_vscan", "scanned", "superseded_by_vision"]
    assert done["superseded"] == ["vocr"]
    run = conn.execute("SELECT * FROM run").fetchone()
    assert (run["role"], run["model"], run["outcome"]) == ("transcription", "vision-a:31b", "succeeded")
    # indexed with its page numbers; the reader reads the vision copy, not the OCR copy
    indexer = TextIndexer(conn, depot)
    assert [indexer.index(x).status for x in pending_versions(conn) if x["id"] == vid] == ["indexed"]
    units, skipped = read.source_units(conn, "s1")
    assert {u["version_id"] for u in units} == {vid} and {(u["page_start"], u["page_end"]) for u in units} == {(1, 2)}
    assert {f["version_id"] for f in skipped["flagged_versions"]} == {"vocr"}
    assert transcribe.scan_versions(conn) == []                         # never copied twice
    # undo: the copy goes, the OCR copy is read again, every step recorded
    result = transcribe.undo(conn, done["decision"], reason="test")
    assert result == {"version_id": vid, "removed": True, "read_again": ["vocr"]}
    assert conn.execute("SELECT COUNT(*) FROM source_version WHERE id = ?", (vid,)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM passage WHERE version_id = ?", (vid,)).fetchone()[0] == 0
    assert flags(conn, "vocr") == ["ocr", "ocr_of_vscan", "scanned"]
    assert conn.execute("SELECT COUNT(*) FROM decision WHERE action = 'undo'").fetchone()[0] == 2
    with pytest.raises(transcribe.TranscribeError):
        transcribe.undo(conn, done["decision"], reason="again")


def test_a_copy_in_use_is_not_undone(setup):
    conn, depot, data = setup
    done = transcribe.run(conn, depot, FakeClient(copies()), FIRST, SECOND, log=lambda _: None)["done"][0]
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == done["version_id"]))
    pid = conn.execute("SELECT id FROM passage WHERE version_id = ?", (done["version_id"],)).fetchone()[0]
    assert transcribe.references(conn, done["version_id"]) == {}
    with conn:
        conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, found_by, created_at)"
                     " VALUES ('u1', ?, 0, 3, 'The', ?, 'exact_match', ?)", (pid, "2" * 64, NOW))
    with pytest.raises(transcribe.TranscribeError, match="in use"):
        transcribe.undo(conn, done["decision"], reason="test")
    assert flags(conn, "vocr")[-1] == "superseded_by_vision"


def test_many_differences_hold_the_copy_for_review_and_a_keep_verdict_releases_it(setup):
    conn, depot, data = setup
    wrong = "Former members praised the meetings and asked churches everywhere to hold many more of them now."
    summary = transcribe.run(conn, depot, FakeClient(copies(second_page2=wrong)), FIRST, SECOND, log=lambda _: None)
    held = summary["held"][0]
    assert not summary["done"] and held["review_pages"] == [2]
    vid = held["version_id"]
    assert flags(conn, vid) == ["vision", "vision_of_vscan", "vision_review"] and "superseded_by_vision" not in flags(conn, "vocr")
    packet = (data / "review" / "transcription" / "open" / f"{vid}.md").read_text()
    assert "## Page 2:" in packet and "## Page 1:" not in packet and "| sessions as harmful | meetings | first |" in packet
    assert (data / "review" / "transcription" / "images" / f"{vid}-p002.png").exists()
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == vid))
    units, _ = read.source_units(conn, "s1")
    assert {u["version_id"] for u in units} == {"vocr"}                  # held: the OCR copy is still what is read
    (data / "review" / "transcription" / "verdicts" / f"{vid}.json").write_text(
        json.dumps({"verdict": "keep", "reason": "The stored copy matches the page image.", "confidence": "high"}))
    result = transcribe.apply_review(conn, reviewer="claude-test")
    assert result["counts"] == {"keep": 1} and not result["problems"]
    assert flags(conn, vid) == ["vision", "vision_of_vscan"] and flags(conn, "vocr")[-1] == "superseded_by_vision"
    confirm = conn.execute("SELECT * FROM decision WHERE action = 'confirm'").fetchone()
    assert (confirm["actor_kind"], confirm["actor_id"], confirm["target_id"]) == ("model", "claude-test", vid)
    assert (data / "review" / "transcription" / "done" / f"{vid}.md").exists()
    units, _ = read.source_units(conn, "s1")
    assert {u["version_id"] for u in units} == {vid}


def test_withdraw_and_low_confidence_verdicts(setup):
    conn, depot, data = setup
    wrong = "Nothing like the page at all, a different text from start to end with many words."
    vid = transcribe.run(conn, depot, FakeClient(copies(wrong)), FIRST, SECOND, log=lambda _: None)["held"][0]["version_id"]
    verdicts = data / "review" / "transcription" / "verdicts"
    (verdicts / f"{vid}.json").write_text(json.dumps({"verdict": "keep", "reason": "unsure", "confidence": "low"}))
    assert transcribe.apply_review(conn, reviewer="sergio", actor_kind="researcher")["counts"] == {"to_researcher": 1}
    assert "vision_review" in flags(conn, vid)
    (verdicts / f"{vid}.json").write_text(json.dumps({"verdict": "withdraw", "reason": "Page 2 is not the page."}))
    assert transcribe.apply_review(conn, reviewer="sergio", actor_kind="researcher")["counts"] == {"withdraw": 1}
    assert conn.execute("SELECT COUNT(*) FROM source_version WHERE id = ?", (vid,)).fetchone()[0] == 0
    undo = conn.execute("SELECT * FROM decision WHERE action = 'undo'").fetchone()
    assert (undo["actor_kind"], undo["actor_id"], undo["reason"]) == ("researcher", "sergio", "Review: Page 2 is not the page.")


def test_a_keep_verdict_can_take_a_held_page_from_the_second_copy_or_tesseract(setup):
    conn, depot, data = setup
    invented = "Former members praised the meetings and asked churches everywhere to hold many more of them now."
    first = {**copies(), ("vision-a:31b", 2): invented}          # the first copy's page 2 is wrong, the second's right
    held = transcribe.run(conn, depot, FakeClient(first), FIRST, SECOND, log=lambda _: None)["held"][0]
    vid = held["version_id"]
    packet = (data / "review" / "transcription" / "open" / f"{vid}.md").read_text()
    assert "Second copy of the page" in packet and PAGE2 in packet and '"pages"' in packet
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == vid))
    verdicts = data / "review" / "transcription" / "verdicts"
    (verdicts / f"{vid}.json").write_text(json.dumps({"verdict": "keep", "pages": {"2": "mine"},
                                                      "reason": "Page 2 invents its words.", "confidence": "high"}))
    result = transcribe.apply_review(conn, reviewer="claude-test")
    assert result["problems"] and "vision_review" in flags(conn, vid)      # an unknown copy: nothing changes
    (verdicts / f"{vid}.json").write_text(json.dumps({"verdict": "keep", "pages": {"2": "second"},
                                                      "reason": "Page 2 invents its words.", "confidence": "high"}))
    result = transcribe.apply_review(conn, reviewer="claude-test")
    assert not result["problems"] and result["counts"] == {"keep": 1, "keep_with_pages": 1, "pages_taken": 1}
    new = result["new_versions"][0]
    assert new != vid and conn.execute("SELECT COUNT(*) FROM source_version WHERE id = ?", (vid,)).fetchone()[0] == 0
    row = conn.execute("SELECT * FROM source_version WHERE id = ?", (new,)).fetchone()
    assert transcribe.split_pages(depot.absolute(row["path"]).read_text()) == [PAGE1, PAGE2]
    assert flags(conn, new) == ["vision", "vision_of_vscan"] and flags(conn, "vocr")[-1] == "superseded_by_vision"
    made = conn.execute("SELECT * FROM decision WHERE target_id = ? AND action = 'propose'", (new,)).fetchone()
    state = json.loads(made["new_state"])
    assert (made["actor_id"], state["page_rule"], state["pages_taken"], state["replaces"]) == \
        ("claude-test", transcribe.PAGE_RULE, {"2": "second"}, vid)
    assert "page 2 from the second copy" in made["reason"]
    assert (data / state["boxes"] / "page-002.tsv").exists()
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == new))
    units, _ = read.source_units(conn, "s1")
    assert {u["version_id"] for u in units} == {new}
    transcribe.undo(conn, made["id"], reason="test")                  # undone like any vision copy
    assert "superseded_by_vision" not in flags(conn, "vocr")


def test_tesseract_pages_and_page_splitting():
    text = transcribe.tsv_text(tsv((1, 100, 100, PAGE1, 90), (2, 100, 300, "A second paragraph.", 90)))
    assert text.split("\n")[0] == " ".join(PAGE1.split()[:10]) and text.endswith("\n\nA second paragraph.")
    assert " ".join(text.split()) == PAGE1 + " A second paragraph."
    assert transcribe.split_pages("one\n\f\n\n\f") == ["one", ""]                 # an empty last page stays
    assert transcribe.split_pages("one\n\f\ntwo") == ["one", "two"]


def test_a_page_that_fails_twice_stores_nothing(setup):
    conn, depot, data = setup
    client = FakeClient(copies(), fail=[("vision-b:27b", 2)])
    summary = transcribe.run(conn, depot, client, FIRST, SECOND, log=lambda _: None)
    assert summary["done"] == [] and summary["failed"][0]["version_id"] == "vscan"
    assert [c[1] for c in client.calls if c[0] == "vision-b:27b"] == [1, 2, 2]    # tried once more
    assert conn.execute("SELECT COUNT(*) FROM source_version").fetchone()[0] == 2
    client = FakeClient(copies())                                      # the next run copies only what is missing
    summary = transcribe.run(conn, depot, client, FIRST, SECOND, log=lambda _: None)
    assert [(m, p) for m, p, _ in client.calls] == [("vision-b:27b", 2)] and len(summary["done"]) == 1


def test_candidates_rank_kinds_and_leave_clean_scans_out(setup, monkeypatch):
    conn, depot, data = setup
    image = depot.put(b"\x89PNG an infographic", "png")
    clean = depot.put(b"%PDF-1.4 a clean journal scan", "pdf")
    with conn:
        for sid, blob, mime, fl in (("s2", image, "image/png", []), ("s3", clean, "application/pdf", ["scanned"]),
                                    ("s4", clean, "application/pdf", ["scanned"])):
            conn.execute("INSERT INTO source(id, url, created_at) VALUES (?, ?, ?)", (sid, f"https://example.org/{sid}", NOW))
            conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
                         " quality_flags, created_at) VALUES (?, ?, ?, ?, ?, ?, 'live_fetch', ?, ?)",
                         (f"v{sid}", sid, blob.sha256, blob.relative_path, blob.size, mime, json.dumps(fl), NOW))
            add_passage(conn, f"v{sid}", "Words of a scanned page. " * 20, n=int(sid[1]))
    monkeypatch.setattr(transcribe, "pdf_pages", lambda path: [(612.0, 792.0)] * 4)
    monkeypatch.setattr(transcribe, "image_page", lambda src, mime, dest: src)
    columns = tsv((1, 50, 100, "word " * 100, 96), (2, 700, 100, "word " * 100, 96),
                  (3, 50, 400, "word " * 100, 96), (4, 700, 400, "word " * 100, 96))
    one = tsv((1, 50, 100, "word " * 300, 96))
    monkeypatch.setattr(transcribe, "_sample_signals", lambda depot, v, pages, tmp, language: [
        transcribe.page_signals(transcribe.tsv_words(columns if v["id"] == "vs4" else one))])
    before = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0], conn.execute("SELECT total_changes()").fetchone()[0]
    cache = data / "transcribe" / "candidates-cache.json"
    result = transcribe.candidates(conn, depot, cache_path=cache)
    assert [(r["source_id"], r["kind"]) for r in result["candidates"]] == [("s2", "image"), ("s1", "poor_ocr"), ("s4", "layout")]
    assert [r["source_id"] for r in result["left_out"]] == ["s3"]
    assert result["by_kind"]["layout"] == {"versions": 1, "pages": 4, "hours": round(4 * 32 / 3600, 2)}
    assert result["pages"] == 1 + 4 + 4
    assert conn.execute("SELECT total_changes()").fetchone()[0] == before[1]       # read-only
    assert set(json.loads(cache.read_text())) == {"vs3", "vs4"}
    md = transcribe.candidates_markdown(result)
    assert "| layout | 1 | 4 |" in md and "## Left out (clean)" in md


def test_command_line_candidates_are_read_only_and_a_run_needs_a_selection(setup, monkeypatch, capsys):
    conn, depot, data = setup
    conn.close()
    monkeypatch.setattr(transcribe, "have_tools", lambda: True)
    db_path = data.parent / "archive.db"
    assert main(["transcribe", "--candidates", "--db", str(db_path)]) == 0
    out = capsys.readouterr().out
    assert '"poor_ocr"' in out and "sources file for a run" in out
    listing = next((data / "reports").glob("transcribe-candidates-*.txt")).read_text()
    assert listing.startswith("s1  # poor_ocr, 2 pages")
    assert main(["transcribe", "--db", str(db_path)]) == 2
    assert main(["transcribe", "--db", str(db_path), "--undo", "dec_nothing", "--reason", "test"]) == 1
    assert "not undone" in capsys.readouterr().err
    assert main(["transcribe", "--db", str(db_path), "--source", "s1", "--dry-run"]) == 0
    assert '"estimated_hours"' in capsys.readouterr().out


def test_a_page_still_cut_off_after_its_retry_is_taken_from_the_second_copy_when_tesseract_backs_it(setup):
    conn, depot, data = setup
    looped = {**copies(), ("vision-a:31b", 1): "AIDS" + " " * 3000}
    client = FakeClient(looped, cut=[("vision-a:31b", 1)])
    summary = transcribe.run(conn, depot, client, FIRST, SECOND, log=lambda _: None)
    assert not summary["held"] and summary["done"][0]["from_second"] == [1]
    state = json.loads(conn.execute("SELECT new_state FROM decision WHERE id = ?",
                                    (summary["done"][0]["decision"],)).fetchone()[0])
    assert state["second_copy_pages"] == [1] and state["fallback_rule"] == transcribe.FALLBACK_RULE
    assert state["pages"][0]["from_second"] is True and state["pages"][0]["second_backing"] == 1.0
    assert state["pages"][0]["retried"] is True and state["pages"][0]["review"] is None
    assert state["pages"][1]["from_second"] is False
    reason = conn.execute("SELECT reason FROM decision WHERE id = ?", (summary["done"][0]["decision"],)).fetchone()[0]
    assert "pages 1 taken from the second copy" in reason
    stored = depot.absolute(conn.execute("SELECT path FROM source_version WHERE id = ?",
                                         (summary["done"][0]["version_id"],)).fetchone()[0]).read_text()
    assert stored.startswith(PAGE1) and "AIDS" not in stored


def test_a_page_cut_off_holds_the_copy_when_the_second_copy_is_not_backed_or_also_cut_off(setup):
    conn, depot, data = setup
    unbacked = {**copies(), ("vision-b:27b", 1): PAGE2}          # Tesseract read page 1's words, not these
    summary = transcribe.run(conn, depot, FakeClient(unbacked, cut=[("vision-a:31b", 1)]), FIRST, SECOND,
                             log=lambda _: None)
    held = summary["held"][0]
    assert held["review_pages"] == [1] and held["from_second"] == []
    state = json.loads(conn.execute("SELECT new_state FROM decision WHERE id = ?", (held["decision"],)).fetchone()[0])
    assert state["pages"][0]["review"] == "the copy was cut off at the output cap"
    assert state["pages"][0]["retried"] is True     # tried once more with the retry lines, cut off again
    assert transcribe.take_second({"done_reason": "length"}, {"done_reason": "length"}, PAGE1,
                                  transcribe.words(PAGE1)) is None                    # both cut off
    assert transcribe.take_second({"done_reason": "length"}, {"done_reason": "stop"}, PAGE1,
                                  transcribe.words(PAGE1)[:10]) is None               # Tesseract read too little


def test_a_looping_page_is_copied_once_more_with_the_retry_lines(setup):
    conn, depot, data = setup
    client = FakeClient(copies(), loops=[("vision-a:31b", 1)])
    summary = transcribe.run(conn, depot, client, FIRST, SECOND, log=lambda _: None)
    assert not summary["held"] and len(summary["done"]) == 1
    page1 = [c for c in client.calls if c[:2] == ("vision-a:31b", 1)]
    assert len(page1) == 2 and "retry" not in page1[0] and "retry" in page1[1]
    assert page1[0][2]["num_predict"] == 4096 and page1[1][2]["num_predict"] == 8192   # the retry may write more
    assert sum(1 for c in client.calls if "retry" in c) == 1          # no other page is retried
    meta = transcribe.page_meta(transcribe.work_dir("vscan") / "page-001.first.txt")
    assert meta["done_reason"] == "stop" and meta["retry"]["prompt"] == transcribe.RETRY_PROMPT
    assert meta["retry"]["cut_output_tokens"] == 4096
    state = json.loads(conn.execute("SELECT new_state FROM decision WHERE id = ?",
                                    (summary["done"][0]["decision"],)).fetchone()[0])
    assert [p["retried"] for p in state["pages"]] == [True, False]
    assert state["retry_prompt"] == transcribe.RETRY_PROMPT
    assert (transcribe.work_dir("vscan") / "page-001.first.txt").read_text() == PAGE1   # the retry's copy is kept


def test_a_page_cut_off_before_the_doubled_cap_is_copied_again_with_the_retry_lines_only(setup):
    conn, depot, data = setup
    folder = transcribe.work_dir("vscan")
    folder.mkdir(parents=True)
    out = folder / "page-001.first.txt"                                 # as a page copied on 5 Dec was left
    out.write_text("AIDS" + " " * 5000)
    out.with_suffix(".json").write_text(json.dumps({"model": "vision-a:31b", "done_reason": "length",
                                                    "retry": {"prompt": "transcribe-retry-v1"}}))   # no cap: 4096
    client = FakeClient(copies())
    summary = transcribe.run(conn, depot, client, FIRST, SECOND, log=lambda _: None)
    page1 = [c for c in client.calls if c[:2] == ("vision-a:31b", 1)]
    assert len(page1) == 1 and "retry" in page1[0]
    assert transcribe.page_meta(out)["retry"]["because"] == "cut off at the output cap"
    assert not summary["held"] and out.read_text() == PAGE1


def test_one_scan_per_source_the_newest(setup):
    conn, depot, data = setup
    blob = depot.put(b"%PDF-1.4 a later capture of the same scan", "pdf")
    with conn:
        conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
                     " quality_flags, created_at) VALUES ('vlater', 's1', ?, ?, ?, 'application/pdf', 'wayback',"
                     " '[\"needs_ocr\"]', '2026-12-06T00:00:00Z')", (blob.sha256, blob.relative_path, blob.size))
    assert [v["id"] for v in transcribe.scan_versions(conn)] == ["vlater"]


def test_a_one_page_copy_keeps_its_page_number(setup, monkeypatch):
    conn, depot, data = setup
    monkeypatch.setattr(transcribe, "pdf_pages", lambda path: [(720.0, 180.0)])
    done = transcribe.run(conn, depot, FakeClient(copies()), FIRST, SECOND, log=lambda _: None)["done"][0]
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == done["version_id"]))
    assert [tuple(r) for r in conn.execute("SELECT page_start, page_end FROM passage WHERE version_id = ?",
                                           (done["version_id"],))] == [(1, 1)]


def _held_with_a_wrong_page(setup):
    """A held copy whose page 2 no copy gets right, kept with page 2 left untranscribed (rule transcribe-pages/v2)."""
    conn, depot, data = setup
    wrong = "Former members praised the meetings and asked churches everywhere to hold many more of them now."
    other = "Former members described the meetings as joyful and urged churches across the country to hold them."
    held = transcribe.run(conn, depot, FakeClient({**copies(wrong), ("vision-a:31b", 2): other}), FIRST,
                          SECOND, log=lambda _: None)["held"][0]
    vid = held["version_id"]
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == vid))
    with conn:   # the source was read before, from the scan's OCR copy
        conn.execute("INSERT INTO run(id, role, model, inputs, started_at, outcome, finished_at) VALUES"
                     " ('run_read', 'reading', 'reader-a', ?, '2026-01-01T00:00:00Z', 'succeeded', '2026-01-01T00:00:00Z')",
                     (json.dumps({"source_id": "s1"}),))
    (data / "review" / "transcription" / "verdicts" / f"{vid}.json").write_text(json.dumps(
        {"verdict": "keep", "pages": {"2": "none"}, "reason": "Page 2: every copy misreads it.", "confidence": "high"}))
    result = transcribe.apply_review(conn, reviewer="claude-test")
    assert not result["problems"] and result["counts"] == {"keep": 1, "keep_with_pages": 1, "pages_untranscribed": 1}
    TextIndexer(conn, depot).index(next(x for x in pending_versions(conn) if x["id"] == result["new_versions"][0]))
    return conn, depot, data, vid, result["new_versions"][0]


def test_a_page_no_copy_gets_right_is_left_untranscribed_and_waits_for_the_researcher(setup):
    conn, depot, data, held, new = _held_with_a_wrong_page(setup)
    row = conn.execute("SELECT * FROM source_version WHERE id = ?", (new,)).fetchone()
    assert transcribe.split_pages(depot.absolute(row["path"]).read_text()) == [PAGE1, transcribe.UNTRANSCRIBED.format(n=2)]
    made = conn.execute("SELECT * FROM decision WHERE target_id = ? AND action = 'propose'", (new,)).fetchone()
    state = json.loads(made["new_state"])
    assert state["pages_untranscribed"] == [2] and state["pages_taken"] == {"2": "none"}
    assert "page 2 not transcribed" in made["reason"]
    assert [(c["version_id"], c["pages"]) for c in transcribe.untranscribed_copies(conn)] == [(new, [2])]
    assert [q["source_id"] for q in transcribe.read_again_queue(conn)] == ["s1"]     # read before the copy changed
    copies_ = transcribe.page_copies(conn, depot, new, 2)
    assert copies_["untranscribed"] and copies_["second"].startswith("Former members praised")
    assert copies_["first"].startswith("Former members described") and " ".join(copies_["tesseract"].split()) == PAGE2
    with pytest.raises(transcribe.TranscribeError):
        transcribe.confirm_page(conn, depot, new, 1, "second", reason="checked")    # page 1 was not left open


def test_the_researcher_settles_the_page_and_can_undo_it(setup):
    from archive import researcher
    conn, depot, data, held, old = _held_with_a_wrong_page(setup)
    with pytest.raises(researcher.ResearcherError):
        researcher.confirm_page(conn, old, 2, "typed", reason="checked", text="  ")          # nothing typed
    with pytest.raises(researcher.ResearcherError):
        researcher.confirm_page(conn, old, 2, "mine", reason="checked")
    with pytest.raises(researcher.ResearcherError):
        researcher.confirm_page(conn, old, 2, "tesseract", reason=" ")
    made = researcher.confirm_page(conn, old, 2, "typed", reason="Typed from the scan.", text=PAGE2 + "\n")
    new = made["version_id"]
    assert made["left"] == [] and made["indexed"] == "indexed"
    row = conn.execute("SELECT * FROM source_version WHERE id = ?", (new,)).fetchone()
    assert transcribe.split_pages(depot.absolute(row["path"]).read_text()) == [PAGE1, PAGE2]
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (made["decision"],)).fetchone()
    assert (d["actor_kind"], d["actor_id"]) == ("researcher", "sergio") and "typed from the scan" in d["reason"]
    assert "superseded_by_vision" in flags(conn, old) and transcribe.untranscribed_copies(conn) == []
    units, _ = read.source_units(conn, "s1")
    assert {u["version_id"] for u in units} == {new}
    assert [q["version_id"] for q in transcribe.read_again_queue(conn)] == [new]
    researcher.undo_decision(conn, made["decision"], reason="Wrong page typed.")          # the copy before is read again
    assert "superseded_by_vision" not in flags(conn, old)
    assert conn.execute("SELECT COUNT(*) FROM source_version WHERE id = ?", (new,)).fetchone()[0] == 0
    assert [c["version_id"] for c in transcribe.untranscribed_copies(conn)] == [old]


def test_the_pages_to_settle_screens(setup, tmp_path):
    import socket
    import threading
    import urllib.request
    from archive import server
    conn, depot, data, held, old = _held_with_a_wrong_page(setup)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (data / "review" / "keys").mkdir(parents=True, exist_ok=True)
    app = server.App(db_path=tmp_path / "archive.db", folder=data / "review", port=port)
    httpd = server.make_server(app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body else "GET",
                                     data=json.dumps(body).encode() if body else None,
                                     headers={"Host": f"127.0.0.1:{port}", "Origin": f"http://127.0.0.1:{port}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()
    try:
        status, page = call("/transcription")
        assert status == 200 and f"/transcription/{old}/2".encode() in page and b"Waiting to be read again" in page
        status, page = call(f"/transcription/{old}/2")
        assert status == 200 and b"Former members praised" in page and b'value="typed"' in page
        status, image = call(f"/transcription/{old}/2.png")
        assert status == 200 and image == b"PNG page 2"
        assert call(f"/transcription/{old}/9")[0] == 404 and call("/transcription/ver_00/2.png")[0] == 404
        status, body = call("/api/page", {"version": old, "page": 2, "choice": "tesseract", "reason": "Matches the scan."})
        assert status == 200 and json.loads(body)["left"] == []
        assert call("/api/page", {"version": old, "page": 2, "choice": "second", "reason": "again"})[0] == 400
        status, page = call(f"/transcription/{old}/2")
        assert status == 404                                              # the copy is no longer the one read
    finally:
        httpd.shutdown()
        httpd.server_close()

