import json

import pytest

from archive import db, ocr
from archive.__main__ import main
from archive.depot import Depot
from tests.test_extract import make_pdf

NOW = "2026-11-26T12:00:00Z"
ENGLISH = "The ministry offered counselling to change the sexual orientation of young people in the region."
SPANISH = "La Sección 1 de la Carta de Derechos de la Constitución establece que la dignidad del ser humano es inviolable."


@pytest.fixture
def setup(tmp_path):
    conn = db.connect(tmp_path / "archive.db")
    db.init_db(conn)
    depot = Depot(tmp_path / "data")
    scan = depot.put(b"%PDF-1.4 scanned pages, no text layer", "pdf")
    with conn:
        for sid, merged in (("s1", None), ("s2", None), ("s3", "s1")):
            conn.execute("INSERT INTO source(id, url, created_at, merged_into) VALUES (?,?,?,?)",
                         (sid, f"https://example.org/{sid}.pdf", NOW, merged))
            conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type,"
                         " acquisition_route, quality_flags, captured_at, created_at, text_sha256)"
                         " VALUES (?,?,?,?,?, 'application/pdf', 'live_fetch', ?, '2019-06-01T00:00:00Z', ?, ?)",
                         (f"v{sid}", sid, scan.sha256, scan.relative_path, scan.size,
                          json.dumps(["needs_ocr", "no_text"] if sid != "s2" else []), NOW, "0" * 64))
    yield conn, depot
    conn.close()


def fake_runner(texts, calls, fail=0):
    """Writes a PDF whose text depends on the language asked for; fails the first ``fail`` calls."""
    def runner(src, dest, language):
        calls.append(language)
        if len(calls) <= fail:
            raise ocr.OcrError("ocrmypdf exit 2: broken")
        dest.write_bytes(make_pdf([texts.get(language, texts["*"])]))
    return runner


def test_pending_takes_scans_once_and_skips_merged_sources(setup):
    conn, depot = setup
    assert [v["id"] for v in ocr.pending(conn)] == ["vs1"]
    calls = []
    summary = ocr.run(conn, depot, runner=fake_runner({"*": ENGLISH}, calls), languages={"eng"}, log=lambda _: None)
    assert calls == ["eng"] and len(summary["done"]) == 1 and not summary["failed"]
    new = conn.execute("SELECT * FROM source_version WHERE acquisition_route = 'transcription'").fetchone()
    assert new["source_id"] == "s1" and new["captured_at"] == "2019-06-01T00:00:00Z"
    assert json.loads(new["quality_flags"]) == ["ocr", "ocr_of_vs1"]
    assert depot.absolute(new["path"]).read_bytes().startswith(b"%PDF-")
    assert ocr.pending(conn) == []                                   # never run twice
    run = conn.execute("SELECT role, outcome, inputs FROM run").fetchone()
    assert (run["role"], run["outcome"]) == ("extraction", "succeeded")
    assert json.loads(run["inputs"])["versions"] == ["vs1"]


def test_text_in_another_language_is_read_again_in_it(setup):
    conn, depot = setup
    calls = []
    summary = ocr.run(conn, depot, runner=fake_runner({"*": SPANISH}, calls), languages={"eng", "spa"},
                      log=lambda _: None)
    assert calls == ["eng", "spa+eng"] and summary["done"][0]["language"] == "spa+eng"


def test_a_language_tesseract_lacks_keeps_the_english_reading(setup):
    conn, depot = setup
    calls = []
    summary = ocr.run(conn, depot, runner=fake_runner({"*": SPANISH}, calls), languages={"eng"}, log=lambda _: None)
    assert calls == ["eng"] and summary["done"][0]["language"] == "eng"


def test_a_failure_is_tried_once_more_then_recorded(setup):
    conn, depot = setup
    calls = []
    summary = ocr.run(conn, depot, runner=fake_runner({"*": ENGLISH}, calls, fail=1), languages={"eng"},
                      log=lambda _: None)
    assert len(calls) == 2 and len(summary["done"]) == 1
    with conn:
        conn.execute("DELETE FROM source_version WHERE acquisition_route = 'transcription'")
    calls.clear()
    summary = ocr.run(conn, depot, runner=fake_runner({"*": ENGLISH}, calls, fail=5), languages={"eng"},
                      log=lambda _: None)
    assert len(calls) == 2 and summary["failed"][0]["source_id"] == "s1" and not summary["done"]
    assert "broken" in conn.execute("SELECT error FROM run ORDER BY started_at DESC, rowid DESC").fetchone()[0]
    assert conn.execute("SELECT COUNT(*) FROM source_version WHERE acquisition_route = 'transcription'").fetchone()[0] == 0


def test_cli_ocrs_and_indexes(setup, tmp_path, monkeypatch, capsys):
    conn, _ = setup
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(ocr, "run_ocrmypdf", fake_runner({"*": ENGLISH}, []))
    monkeypatch.setattr(ocr, "tesseract_languages", lambda: {"eng"})
    monkeypatch.setattr(ocr, "have_tools", lambda: True)
    db_path = str(tmp_path / "archive.db")
    assert main(["ocr", "--dry-run", "--db", db_path]) == 0
    assert '"pending": 1' in capsys.readouterr().out
    assert main(["ocr", "--db", db_path]) == 0
    out = capsys.readouterr().out
    assert '"done": 1' in out and '"indexed": 1' in out
    passage = conn.execute("SELECT p.text FROM passage p JOIN source_version v ON v.id = p.version_id"
                           " WHERE v.acquisition_route = 'transcription'").fetchone()
    assert "sexual orientation" in passage["text"]
