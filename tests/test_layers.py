"""archive/layers.py: old OCR layers checked against Tesseract (rule ocr-layers/v1), fresh copies, undo."""
import json

import pytest

from archive import db, layers, ocr, read, transcribe
from archive.__main__ import main
from archive.depot import Depot
from archive.index_text import TextIndexer, pending_versions
from tests.test_extract import make_pdf
from tests.test_transcribe import tsv

NOW = "2026-12-09T12:00:00Z"
CLEAN = ("Bem no fundo eu sabia que era verdade e eu tambem renunciei o homossexualismo e a masturbacao "
         "naquela noite com uma oracao simples diante de todos os irmaos da igreja que estavam presentes")
GARBLED = CLEAN.replace("homossexualismo", "hanosse").replace("masturbacao", "rnasturbacao").replace(
    "oracao", "oragao").replace("todos", "tcdos").replace("irmaos", "inmaos").replace("presentes", "prcsentes")
LONG, LONG_GARBLED = " ".join([CLEAN] * 3), " ".join([GARBLED] * 3)     # a page of 93 words: not a poster


def test_page_score_counts_words_tesseract_is_sure_of_that_the_layer_lacks():
    page = tsv((1, 100, 100, CLEAN, 95))
    clean = layers.page_score(CLEAN, page)
    assert clean["confident_missing"] == 0 and clean["difference"] == 0.0 and clean["scored"]
    bad = layers.page_score(GARBLED, page)
    assert bad["confident_missing"] == 6 and bad["confident"] == 23
    assert bad["confident_missing_share"] == round(6 / 23, 3) and "homossexualismo" in bad["missing_examples"]
    unsure = layers.page_score(GARBLED, tsv((1, 100, 100, CLEAN, 60)))     # Tesseract unsure: no vote
    assert unsure["confident_missing"] == 0 and unsure["difference"] > 0


def test_hyphens_at_line_ends_and_accents_are_no_difference():
    layer = "A homossexualidade e a oração foram tema de con-\nversa entre os irmãos da comunidade naquela noite " * 2
    page = tsv((1, 100, 100, "A homossexualidade e a oracao foram tema de con- versa entre os irmaos da "
                             "comunidade naquela noite " * 2, 95))
    assert layers.page_score(layer, page)["confident_missing"] == 0


def test_a_page_with_few_words_is_not_scored():
    score = layers.page_score("Capa", tsv((1, 100, 100, "Capa da revista", 95)))
    assert not score["scored"] and score["difference"] is None
    assert layers.pooled([{"page": 1, **score}])["confident_missing"] is None


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path / "data"))
    conn = db.connect(tmp_path / "archive.db")
    db.init_db(conn)
    depot = Depot(tmp_path / "data")
    pdfs = {"s1": make_pdf([LONG_GARBLED, LONG_GARBLED]), "s2": make_pdf([LONG, LONG]), "s3": make_pdf([LONG_GARBLED]),
            "s4": make_pdf([LONG_GARBLED]), "s5": make_pdf([LONG_GARBLED])}
    with conn:
        for sid, data in pdfs.items():
            blob = depot.put(data, "pdf")
            conn.execute("INSERT INTO source(id, url, created_at, merged_into) VALUES (?, ?, ?, ?)",
                         (sid, f"https://example.org/{sid}.pdf", NOW, "s4" if sid == "s5" else None))
            conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
                         " quality_flags, captured_at, created_at) VALUES (?, ?, ?, ?, ?, 'application/pdf', 'live_fetch',"
                         " ?, '2019-06-01T00:00:00Z', ?)",
                         (f"ver_{sid}", sid, blob.sha256, blob.relative_path, blob.size,
                          json.dumps([] if sid == "s4" else ["scanned"]), NOW))
    indexer = TextIndexer(conn, depot)
    for v in pending_versions(conn):
        indexer.index(v)
    # the indexer keeps the flags; s4 is born digital (no "scanned"), s5 is merged into s4
    monkeypatch.setattr(layers, "render_page", lambda pdf, page, dpi, dest: dest.with_suffix(".png"))
    monkeypatch.setattr(layers, "tesseract_tsv", lambda image, language="eng": tsv((1, 100, 100, LONG, 95)))
    monkeypatch.setattr(transcribe, "_languages", lambda: {"eng", "por"})
    yield conn, depot
    conn.close()


def fake_runner(calls):
    def runner(src, dest, language, force=False):
        calls.append(language + (" forced" if force else ""))
        dest.write_bytes(make_pdf([LONG, LONG]))
    return runner


def flags(conn, vid):
    return json.loads(conn.execute("SELECT quality_flags FROM source_version WHERE id = ?", (vid,)).fetchone()[0])


def test_old_layers_are_scanned_pdfs_read_from_their_own_text(setup):
    conn, _ = setup
    assert [v["id"] for v in layers.old_layers(conn)] == ["ver_s1", "ver_s2", "ver_s3"]
    with conn:
        conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
                     " quality_flags, created_at) VALUES ('vvis', 's3', '' || printf('%064d', 1), 'x.txt', 1, 'text/plain', 'transcription',"
                     " '[\"vision\",\"vision_of_ver_s3\"]', ?)", (NOW,))
    assert [v["id"] for v in layers.old_layers(conn)] == ["ver_s1", "ver_s2"]     # a vision copy stands for s3


def test_check_scores_the_sampled_pages_and_says_what_the_rule_would_do(setup, monkeypatch):
    conn, depot = setup
    result = layers.check(conn, depot)
    by = {r["source_id"]: r for r in result["versions"]}
    assert by["s1"]["score"]["confident_missing"] == round(6 / 23, 3) and by["s1"]["action"] == "ocr"
    assert by["s2"]["score"]["confident_missing"] == 0 and by["s2"]["action"] is None
    assert [p["page"] for p in by["s1"]["sampled"]] == [1, 2] and by["s1"]["kind"] is None
    assert result["over"] == ["s1", "s3"] and result["ocr"] == ["s1", "s3"] and result["vision"] == []
    assert (layers.cache_dir("ver_s1") / "page-001.por+eng.tsv").exists()          # scored again without Tesseract
    monkeypatch.setattr(layers, "tesseract_tsv", lambda *a, **k: pytest.fail("Tesseract read a cached page"))
    assert layers.check(conn, depot, source_ids=["s1"])["over"] == ["s1"]
    hard = lambda v, flags, ocr_text, own, signals: ("low_confidence", "Tesseract's mean confidence 80.0")  # noqa: E731
    monkeypatch.setattr(layers, "classify", hard)
    assert layers.check(conn, depot, source_ids=["s1"])["vision"] == ["s1"]
    assert "| [s1](https://example.org/s1.pdf) | ver_s1 |" in layers.check_markdown(result)


def test_a_fresh_copy_is_read_instead_of_the_layer_and_can_be_undone(setup):
    conn, depot = setup
    calls = []
    summary = layers.redo(conn, depot, source_ids=["s1", "s2"], runner=fake_runner(calls), languages={"eng"},
                          log=lambda _: None)
    assert calls == ["eng forced"] and [d["source_id"] for d in summary["done"]] == ["s1"]
    assert summary["skipped"] == [{"source_id": "s2", "scan": "ver_s2", "why": "under the threshold"}]
    done = summary["done"][0]
    new = done["version_id"]
    assert done["after"]["confident_missing"] == 0
    assert flags(conn, new) == ["ocr", "ocr_forced", "ocr_of_ver_s1"] and flags(conn, "ver_s1") == ["scanned", layers.SUPERSEDED]
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (done["decision"],)).fetchone()
    assert (d["action"], d["actor_kind"], d["actor_id"]) == ("propose", "model", "rule:ocr-layers/v1")
    state = json.loads(d["new_state"])
    assert state["rule"] == layers.RULE and state["before"]["confident_missing"] == round(6 / 23, 3)
    mark = conn.execute("SELECT * FROM decision WHERE action = 'supersede' AND target_id = 'ver_s1'").fetchone()
    assert json.loads(mark["new_state"])["ocr_copy"] == new
    assert layers.old_layers(conn, ["s1"]) == []                                 # never twice

    indexer = TextIndexer(conn, depot)
    for v in pending_versions(conn):
        indexer.index(v)
    units, skipped = read.source_units(conn, "s1")
    assert {u["version_id"] for u in units} == {new}                          # the layer is not read
    assert skipped["flagged_versions"] == [{"version_id": "ver_s1", "flags": [layers.SUPERSEDED]}]
    found = {r[0] for r in conn.execute("SELECT p.version_id FROM passage_fts f JOIN passage p ON p.pk = f.rowid"
                                        " WHERE passage_fts MATCH 'hanosse' AND p.version_id IN ('ver_s1', ?)", (new,))}
    assert found == {"ver_s1"}                                                   # kept and searchable

    with pytest.raises(transcribe.TranscribeError, match="reason"):
        layers.undo(conn, done["decision"], reason=" ")
    undone = layers.undo(conn, done["decision"], reason="the old layer was right after all")
    assert undone == {"version_id": new, "removed": True, "read_again": ["ver_s1"]}
    assert flags(conn, "ver_s1") == ["scanned"]
    assert conn.execute("SELECT COUNT(*) FROM passage WHERE version_id = ?", (new,)).fetchone()[0] == 0
    with pytest.raises(transcribe.TranscribeError, match="undone already"):
        layers.undo(conn, done["decision"], reason="again")


def test_a_copy_that_is_no_better_is_not_stored(setup):
    conn, depot = setup

    def same(src, dest, language, force=False):
        dest.write_bytes(make_pdf([LONG_GARBLED, LONG_GARBLED]))
    summary = layers.redo(conn, depot, source_ids=["s1"], runner=same, languages={"eng"}, log=lambda _: None)
    assert summary["done"] == [] and summary["not_better"][0]["source_id"] == "s1"
    assert flags(conn, "ver_s1") == ["scanned"]
    assert conn.execute("SELECT COUNT(*) FROM source_version WHERE acquisition_route = 'transcription'").fetchone()[0] == 0


def test_a_dry_run_and_a_source_for_vision_change_nothing(setup, monkeypatch):
    conn, depot = setup
    summary = layers.redo(conn, depot, source_ids=["s1"], dry_run=True, runner=fake_runner([]), log=lambda _: None)
    assert [p["source_id"] for p in summary["plan"]] == ["s1"] and summary["done"] == []
    monkeypatch.setattr(layers, "classify", lambda *a: ("layout", "2 pairs of paragraphs side by side"))
    summary = layers.redo(conn, depot, source_ids=["s1"], runner=fake_runner([]), log=lambda _: None)
    assert summary["skipped"][0]["why"].startswith("a vision copy (layout")
    assert flags(conn, "ver_s1") == ["scanned"]


def test_a_copy_in_use_is_not_undone(setup):
    conn, depot = setup
    done = layers.redo(conn, depot, source_ids=["s1"], runner=fake_runner([]), languages={"eng"},
                       log=lambda _: None)["done"][0]
    indexer = TextIndexer(conn, depot)
    for v in pending_versions(conn):
        indexer.index(v)
    passage = conn.execute("SELECT id FROM passage WHERE version_id = ?", (done["version_id"],)).fetchone()[0]
    with conn:
        conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, found_by, created_at)"
                     " VALUES ('u1', ?, 0, 3, 'Bem', ?, 'exact_match', ?)", (passage, "2" * 64, NOW))
    with pytest.raises(transcribe.TranscribeError, match="in use"):
        layers.undo(conn, done["decision"], reason="test")


def test_the_read_again_list_takes_fresh_ocr_copies(setup):
    conn, depot = setup
    with conn:
        conn.execute("INSERT INTO run(id, role, model, inputs, started_at, finished_at, outcome) VALUES"
                     " ('run_r', 'reading', 'reader-a', '{\"source_id\": \"s1\"}', '2026-12-01T00:00:00Z', '2026-12-01T01:00:00Z',"
                     " 'succeeded')")
    assert transcribe.read_again_queue(conn) == []
    new = layers.redo(conn, depot, source_ids=["s1"], runner=fake_runner([]), languages={"eng"},
                      log=lambda _: None)["done"][0]["version_id"]
    assert [(q["source_id"], q["version_id"]) for q in transcribe.read_again_queue(conn)] == [("s1", new)]


def test_command_line_check_is_read_only_and_redo_needs_a_selection(setup, monkeypatch, tmp_path, capsys):
    conn, depot = setup
    monkeypatch.setattr(ocr, "have_tools", lambda: True)
    monkeypatch.setattr(transcribe, "have_tools", lambda: True)
    before = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
    assert main(["ocr", "--check-layers", "--db", str(tmp_path / "archive.db")]) == 0
    out = capsys.readouterr().out
    assert '"over": 2' in out and '"ocr": 2' in out
    reports = tmp_path / "data" / "reports"
    assert len(list(reports.glob("ocr-layers-*.md"))) == 1
    listing = next(reports.glob("ocr-layers-*-ocr.txt")).read_text()
    assert "s1  # sure words missing" in listing and "s3  #" in listing
    assert conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0] == before
    assert main(["ocr", "--redo-layers", "--db", str(tmp_path / "archive.db")]) == 2
    assert main(["ocr", "--undo", "dec_x", "--db", str(tmp_path / "archive.db")]) == 2
