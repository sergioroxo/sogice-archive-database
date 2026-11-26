"""scripts/glossary_sources.py: the archive's glossaries and terminology pieces, to read first (no model)."""
import json
import sys
from pathlib import Path

import pytest

from archive import db
from archive.match import run_match
from archive.passages import sha256_text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import glossary_sources as gs  # noqa: E402

NOW = "2026-11-23T12:00:00Z"
DENSE = "Conversion therapy: a practice. Reparative therapy: another name for conversion therapy. " * 12
PLAIN = "Gay: a man attracted to men. Lesbian: a woman attracted to women. " * 20


@pytest.fixture
def archive_db(tmp_path):
    path = tmp_path / "a.db"
    c = db.connect(path)
    db.init_db(c)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"allowed_short_acronyms": {}, "context_required": {}}))
    sources = [  # id, title, url, [(language, text)], merged_into
        ("src_dense", "Understanding conversion therapy: a glossary of terms", "https://a.org/ct.pdf", [("en", DENSE)], None),
        ("src_plain", "Glossary of LGBTQ+ Terms", "https://b.org/glossary/", [("en", PLAIN)], None),
        ("src_url", None, "https://c.org/terminology.html", [("en", PLAIN)], None),
        ("src_entry", "Homophobie | Lexique", "https://d.fr/lexique/?termin=Homophobie", [("fr", "Homophobie : peur.")], None),
        ("src_news", "Church closes ministry", "https://e.org/news", [("en", DENSE)], None),
        ("src_search", "", "https://www.google.com/search?q=glossary+of+terms", [("en", PLAIN)], None),
        ("src_copy", "Glossary of LGBTQ+ Terms", "https://b.org/glossary/?print", [("en", PLAIN)], "src_plain"),
        ("src_empty", "Glossary", "https://f.org/glossary", [], None),
        ("src_off", "We need a new definition of forgiveness", "https://g.org/forgiveness", [("en", PLAIN)], None),
    ]
    with c:
        c.execute("INSERT INTO concept(id, scheme, pref_label, notation, created_at)"
                  " VALUES ('term:ct', 'term', 'Conversion Therapy', 'C1', ?)", (NOW,))
        c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at)"
                  " VALUES ('l1', 'term:ct', 'Conversion Therapy', 'conversion therapy', 'en', 'pref', ?)", (NOW,))
        for n, (sid, title, url, passages, merged) in enumerate(sources):
            c.execute("INSERT INTO source(id, title, url, created_at) VALUES (?,?,?,?)", (sid, title, url, NOW))
            c.execute("INSERT INTO source_version(id, source_id, sha256, path, acquisition_route, created_at)"
                      " VALUES (?,?,?, 'x', 'live_fetch', ?)", (f"v_{sid}", sid, f"{n:x}" * 64, NOW))
            for i, (language, text) in enumerate(passages):
                c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256,"
                          " language, created_at) VALUES (?,?,?, 0, ?,?,?,?,?)",
                          (f"p_{sid}_{i}", f"v_{sid}", i + 1, len(text), text, sha256_text(text), language, NOW))
        for sid, *_, merged in sources:
            if merged:
                c.execute("UPDATE source SET merged_into = ? WHERE id = ?", (merged, sid))
    run_match(c, rules_path=rules, log=lambda line: None)
    c.close()
    return path, tmp_path


def test_terminology_sources_by_title_or_address_densest_first(archive_db):
    path, tmp = archive_db
    exclude = tmp / "excluded.txt"
    exclude.write_text("src_off  # not about the field's terms\n", encoding="utf-8")
    out = tmp / "reports" / "glossaries.txt"
    assert gs.main(["--db", str(path), "--out", str(out), "--exclude", str(exclude)]) == 0
    lines = [line for line in out.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    ids = [line.split()[0] for line in lines]
    # change-effort matches per 1,000 characters first; then by id. Not listed: no terminology word (news),
    # a search page, a merged copy, no text, excluded
    assert ids == ["src_dense", "src_entry", "src_plain", "src_url"]
    assert "short" in lines[1] and lines[1].startswith("src_entry  # fr, 18 chars")
    assert "short" not in lines[0] and ": Understanding conversion therapy" in lines[0]
    assert lines[3].endswith(": https://c.org/terminology.html")             # no title: the address
    header = out.read_text(encoding="utf-8").splitlines()[1]
    assert "4 sources (en 3, fr 1); 1 short; 1 excluded by --exclude" in header


def test_unknown_exclude_file_stops(archive_db):
    path, tmp = archive_db
    with pytest.raises(SystemExit):
        gs.main(["--db", str(path), "--out", str(tmp / "g.txt"), "--exclude", str(tmp / "missing.txt")])
