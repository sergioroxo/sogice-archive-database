"""Every step that picks a source's text takes a page once: from the vision copy, not the copies it stands in for.

archive/transcribe.py marks a scan's text and OCR copies ``superseded_by_vision`` once a vision copy stands, and
holds a vision copy under review with ``vision_review`` (its scan's text is read meanwhile). Reading (and so
definitions, credits and notes, which take read.source_units), matching, the acronym scan, the rules' first page and
the titles step skip both kinds; stance, tagging and the check follow the statements, so they follow the reading.
Both kinds stay stored and searchable (passage_fts).
"""
import json

import pytest

from archive import acronyms, db, read, rules, titles
from archive.match import run_match
from archive.passages import sha256_text

NOW = "2026-12-05T12:00:00Z"
OCR = "Sexual Orientation Change Efforts (SOCE) and conversion therapy, as the rninistry says."
VISION = "Sexual Orientation Change Efforts (SOCE) and conversion therapy, as the ministry says."
HELD = "Sexual Orientation Change Effort (SOCE) and conversion therapy, as the ministry said."


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        connection.execute("INSERT INTO concept(id, scheme, pref_label, created_at) VALUES ('term:ct', 'term',"
                           " 'conversion therapy', ?)", (NOW,))
        connection.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind,"
                           " created_at) VALUES ('l1', 'term:ct', 'conversion therapy', 'conversion therapy', 'en',"
                           " 'pref', ?)", (NOW,))
        for sid in ("s1", "s2"):
            connection.execute("INSERT INTO source(id, url, title, created_at) VALUES (?, ?, 'Untitled', ?)",
                               (sid, f"https://example.org/{sid}.pdf", NOW))
        for n, (vid, sid, flags, text, mime, created) in enumerate([
                ("vocr", "s1", ["ocr", "superseded_by_vision"], OCR, "application/pdf", "2026-11-26T00:00:00Z"),
                ("vvis", "s1", ["vision", "vision_of_vscan"], VISION, "text/plain", "2026-12-05T00:00:00Z"),
                ("vocr2", "s2", ["ocr"], OCR, "application/pdf", "2026-11-26T00:00:00Z"),
                ("vheld", "s2", ["vision", "vision_review"], HELD, "text/plain", "2026-12-05T00:00:00Z")], 1):
            connection.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route,"
                               " quality_flags, created_at) VALUES (?, ?, ?, ?, ?, 'transcription', ?, ?)",
                               (vid, sid, str(n) * 64, f"objects/{vid}", mime, json.dumps(flags), created))
            connection.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, page_start, page_end,"
                               " text, text_sha256, language, created_at) VALUES (?, ?, 1, 0, ?, 1, 1, ?, ?, 'en', ?)",
                               (f"p_{vid}", vid, len(text), text, sha256_text(text), NOW))
    yield connection
    connection.close()


def passages_of(rows):
    return sorted({r["passage_id"] for r in rows})


def test_read_copy_sql_and_the_reader(conn):
    readable = [r[0] for r in conn.execute(f"SELECT id FROM source_version v WHERE {db.read_copy_sql('v')} ORDER BY id")]
    assert readable == ["vocr2", "vvis"]
    assert {u["version_id"] for u in read.source_units(conn, "s1")[0]} == {"vvis"}
    assert {u["version_id"] for u in read.source_units(conn, "s2")[0]} == {"vocr2"}     # held: the OCR copy for now


def test_match_takes_each_page_once(conn, tmp_path):
    rules_path = tmp_path / "rules.json"
    rules_path.write_text("{}")
    run_match(conn, rules_path=rules_path, log=lambda _: None)
    assert passages_of(conn.execute("SELECT passage_id FROM usage")) == ["p_vocr2", "p_vvis"]
    # both kinds stay searchable
    found = {r[0] for r in conn.execute("SELECT p.id FROM passage_fts f JOIN passage p ON p.pk = f.rowid"
                                        " WHERE passage_fts MATCH '\"conversion therapy\"'")}
    assert found == {"p_vocr", "p_vvis", "p_vocr2", "p_vheld"}


def test_the_acronym_scan_takes_each_page_once(conn):
    acronyms.find_pairs(conn, log=lambda _: None)
    rows = conn.execute("SELECT passage_id, full_form FROM abbreviation ORDER BY passage_id").fetchall()
    assert [(r["passage_id"], r["full_form"]) for r in rows] == [
        ("p_vocr2", "Sexual Orientation Change Efforts"), ("p_vvis", "Sexual Orientation Change Efforts")]


def test_the_rules_first_page_and_titles_skip_what_a_vision_copy_stands_in_for(conn):
    assert rules._first_page(conn, "s1") == VISION           # the OCR copy is older, but stood in for
    assert rules._first_page(conn, "s2") == OCR              # the vision copy is held
    source = titles.poor_sources(conn, ["s1"])[0]
    version, text = titles._text_version(conn, source)
    assert (version["id"], text) == ("vvis", VISION)


def test_transcribe_uses_the_same_flags():
    from archive import layers, transcribe
    assert {transcribe.HELD, transcribe.SUPERSEDED, layers.SUPERSEDED} == set(db.NOT_READ_FLAGS)
    assert set(db.NOT_READ_FLAGS) <= read.SKIP_FLAGS
