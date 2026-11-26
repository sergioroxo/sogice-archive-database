import json

import pytest

from archive import db, ocr
from archive.__main__ import main
from archive.depot import Depot
from tests.test_extract import make_pdf

NOW = "2026-11-26T12:00:00Z"
ENGLISH = ("The ministry offered counselling to change the sexual orientation of young people in the region. "
           "Its leaders called it healing and said that prayer and discipline would free them from same-sex attraction. "
           "Former members later described the sessions as harmful and asked the government to ban them.")
SPANISH = ("La Sección 1 de la Carta de Derechos de la Constitución establece que la dignidad del ser humano es "
           "inviolable. Esta Administración se comprometió con el Pueblo a impulsar la equidad y la igualdad humana. "
           "Por tanto, se prohíben las terapias de conversión dirigidas a menores de edad en todo el país.")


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
    """Writes a PDF whose text depends on the language asked for (key "force" when every page is re-rendered);
    fails the first ``fail`` calls."""
    def runner(src, dest, language, force=False):
        calls.append(language + (" forced" if force else ""))
        if len(calls) <= fail:
            raise ocr.OcrError("ocrmypdf exit 2: broken")
        dest.write_bytes(make_pdf([texts.get("force" if force else language, texts["*"])]))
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


GARBLED = '# * " F+? && " $? ## # # + ) " # " # # # % 6 "" + % # &"+ #! (&#& / 6 # &! (& * & ' * 8


def test_a_garbled_first_reading_is_read_again_with_every_page_rendered(setup):
    conn, depot = setup
    calls = []
    summary = ocr.run(conn, depot, runner=fake_runner({"*": GARBLED, "force": ENGLISH}, calls), languages={"eng"},
                      log=lambda _: None)
    assert calls == ["eng", "eng forced"] and summary["done"][0]["forced"] is True
    flags = conn.execute("SELECT quality_flags FROM source_version WHERE acquisition_route = 'transcription'").fetchone()[0]
    assert json.loads(flags) == ["ocr", "ocr_forced", "ocr_of_vs1"]


def test_redo_poor_replaces_a_poor_copy_nothing_refers_to(setup, tmp_path):
    conn, depot = setup
    from archive.index_text import TextIndexer, pending_versions
    ocr.run(conn, depot, runner=fake_runner({"*": GARBLED}, []), languages={"eng"}, log=lambda _: None)
    for v in pending_versions(conn):
        TextIndexer(conn, depot).index(v)
    old = conn.execute("SELECT id FROM source_version WHERE acquisition_route = 'transcription'").fetchone()[0]
    assert [c["id"] for c in ocr.poor_copies(conn)] == [old]
    summary = ocr.redo_poor(conn, depot, runner=fake_runner({"*": GARBLED, "force": ENGLISH}, []), languages={"eng"},
                            log=lambda _: None)
    assert [r["old"] for r in summary["replaced"]] == [old] and not summary["kept"]
    assert not conn.execute("SELECT 1 FROM source_version WHERE id = ?", (old,)).fetchone()
    assert not conn.execute("SELECT 1 FROM passage WHERE version_id = ?", (old,)).fetchone()
    inputs = json.loads(conn.execute("SELECT inputs FROM run WHERE json_extract(inputs, '$.job') = 'ocr redo poor'").fetchone()[0])
    assert inputs["replaced"][0]["old"] == old                               # the run says what it replaced
    assert ocr.poor_copies(conn) == []


def test_redo_poor_keeps_a_copy_whose_passages_are_used(setup):
    conn, depot = setup
    from archive.index_text import TextIndexer, pending_versions
    ocr.run(conn, depot, runner=fake_runner({"*": "Too short."}, []), languages={"eng"}, log=lambda _: None)
    for v in pending_versions(conn):
        TextIndexer(conn, depot).index(v)
    passage = conn.execute("SELECT p.id FROM passage p JOIN source_version v ON v.id = p.version_id"
                           " WHERE v.acquisition_route = 'transcription'").fetchone()[0]
    with conn:
        conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, found_by, created_at)"
                     " VALUES ('u1', ?, 0, 3, 'Too', ?, 'exact_match', ?)", (passage, "0" * 64, NOW))
    summary = ocr.redo_poor(conn, depot, runner=fake_runner({"*": ENGLISH}, []), languages={"eng"}, log=lambda _: None)
    assert summary["kept"][0]["why"] == "referred to" and not summary["replaced"]
