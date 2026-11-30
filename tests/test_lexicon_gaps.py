"""scripts/lexicon_gaps.py: from the archive's text to the lexicon (no model, read-only)."""
import json
import sys
from pathlib import Path

import pytest

from archive import db
from archive.match import run_match
from archive.passages import sha256_text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import lexicon_gaps as gaps  # noqa: E402

NOW = "2026-11-20T12:00:00Z"
TEXT = ("Conversion therapy and other conversion therapies were offered. Desert Stream Ministries {verb} inner "
        "healing weekends. Gay affirmative therapy is different, a gay man said. Exodus International closed.")
VERBS = ("ran", "held", "offered", "hosted", "led", "sold")


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "a.db")
    db.init_db(c)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"allowed_short_acronyms": {}, "context_required": {"gay": "identity word"}}))
    with c:
        for cid, pref, notation in [("term:ct", "Conversion Therapy", "C1"),
                                    ("term:coined", "Exploratory-Therapy-Rebranding", "C4"),
                                    ("term:gat", "Gay Affermative Therapy", "reference"),
                                    ("term:gay", "Gay", "reference")]:
            c.execute("INSERT INTO concept(id, scheme, pref_label, notation, created_at) VALUES (?, 'term', ?, ?, ?)",
                      (cid, pref, notation, NOW))
            c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at)"
                      " VALUES (?,?,?,?, 'en', 'pref', ?)", (f"l_{cid}", cid, pref, gaps.normalize_label(pref), NOW))
        c.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at)"
                  " VALUES ('organization:exodus', 'organization', 'Exodus International', 'exodus international', ?)", (NOW,))
        c.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                  " VALUES ('v1', 'organization:exodus', 'Exodus International', 'exodus international', 'pref', ?)", (NOW,))
        for n in range(6):
            sid, text = f"src_{n}", TEXT.format(verb=VERBS[n]) + f" Source number {n}."
            c.execute("INSERT INTO source(id, url, created_at) VALUES (?,?,?)", (sid, f"https://e{n}.org/", NOW))
            c.execute("INSERT INTO source_version(id, source_id, sha256, path, acquisition_route, created_at)"
                      " VALUES (?,?,?, 'x', 'live_fetch', ?)", (f"v{n}", sid, f"{n}" * 64, NOW))
            c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                      " created_at) VALUES (?,?, 1, 0, ?,?,?, 'en', ?)",
                      (f"p{n}", f"v{n}", len(text), text, sha256_text(text), NOW))
    run_match(c, rules_path=rules, log=lambda line: None)
    c.row_factory = __import__("sqlite3").Row
    yield c, rules
    c.close()


def test_plural():
    assert gaps.plural("conversion therapy") == "conversion therapies"
    assert gaps.plural("ex gay ministry") == "ex gay ministries"
    assert gaps.plural("catholic church") == "catholic churches" and gaps.plural("sex") == "sexes"
    assert gaps.plural("gay") == "gays" and gaps.plural("homosexual") == "homosexuals"
    assert gaps.plural("inner healing") is None and gaps.plural("conversion practices") is None


def test_concepts_the_matcher_cannot_find_and_why(conn, monkeypatch):
    c, rules = conn
    monkeypatch.setattr(gaps, "_vocabulary", lambda conn, minimum_docs=20: _small_vocabulary(conn))
    found = {r["concept"]: r for r in gaps.unlocated(c, rules)}
    assert "term:ct" not in found                                         # matched
    assert found["term:coined"]["reason"].startswith("coined name")
    assert found["term:gay"]["reason"].startswith("left for context reading")
    assert found["term:gat"]["reason"] == "no occurrence yet"
    assert found["term:gat"]["near"] == [{"label": "Gay Affermative Therapy", "occurs_as": "gay affirmative therapy",
                                          "sources": 6}]


def _small_vocabulary(conn):
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.gaps_vocab USING fts5vocab(main, passage_fts, row)")
    docs = dict(conn.execute("SELECT term, doc FROM temp.gaps_vocab"))
    return docs, sorted(w for w, n in docs.items() if n >= 3 and w.isalpha() and len(w) > 3)


def test_plurals_in_use(conn):
    c, rules = conn
    rows = {r["plural"]: r for r in gaps.plurals(c, rules_path=rules)}
    assert rows["conversion therapies"]["sources"] == 6 and rows["conversion therapies"]["concept"] == "term:ct"
    assert "gays" not in rows                                             # does not occur


def test_practice_phrases_and_names(conn):
    c, _ = conn
    practice, names = gaps.phrases(c)
    assert {"inner healing", "conversion therapies"} <= {r["phrase"] for r in practice}
    assert "gay affirmative therapy" in {r["phrase"] for r in practice}   # the near spelling of a label
    assert "conversion therapy" not in {r["phrase"] for r in practice}    # a label
    assert [r["phrase"] for r in names] == ["desert stream ministries"]   # "stream ministries" folds into it
    report = gaps.render({"date": "2026-11-20", "unlocated": gaps.unlocated(c), "plurals": [], "phrases": practice,
                          "names": names})
    assert "## 4. Names not in the registry" in report and "| desert stream ministries | 6 | 6 |" in report


def test_held_wordings_are_listed_with_their_sources(conn):
    c, rules = conn
    with c:
        c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at,"
                  " review_state) VALUES ('l_held', 'term:gat', 'gay affirmative therapy', 'gay affirmative therapy',"
                  " 'en', 'alt', ?, 'disputed')", (NOW,))
    held = gaps.held_wordings(c)
    assert held == [{"label": "gay affirmative therapy", "concept": "term:gat", "notation": "reference", "sources": 6}]
    found = {r["concept"]: r for r in gaps.unlocated(c, rules)}
    assert found["term:gat"]["reason"] == "held for verification: gay affirmative therapy (held)"
    assert "gay affirmative therapy" not in {p["plural"] for p in gaps.plurals(c, 1, rules)}
    text = gaps.render({"date": "d", "unlocated": [], "plurals": [], "phrases": [], "names": [], "held": held})
    assert "## 5. Held wordings" in text and "| gay affirmative therapy | term:gat | reference | 6 |" in text
