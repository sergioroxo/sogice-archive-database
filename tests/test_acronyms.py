"""archive/acronyms.py: pairs the sources spell out, and rule acronyms/v1 on every acronym match."""
import sqlite3

import pytest

from archive import acronyms, db, researcher
from archive.passages import sha256_text
from archive.seeds import normalize_label

NOW = "2026-11-24T12:00:00Z"
TEXTS = {
    "src_en": "Same-sex attraction (SSA) is the term. Men with SSA meet weekly.",
    "src_no": "Behandling for skadelig seksuell atferd (SSA) hos barn. SSA kartlegges først.",
    "src_eu": "ILGA-Europe and ILGA both wrote to the Council.",
    "src_alone": "We talk about SSA here, nothing else.",
    "src_topic": "SSA and conversion therapy are discussed.",
    "src_world": "The International Lesbian and Gay Association (ILGA) met. ILGA said so.",
}
MATCHES = [("src_en", "SSA", 0, "term:ssa"), ("src_en", "SSA", 1, "term:ssa"),
           ("src_no", "SSA", 0, "term:ssa"), ("src_no", "SSA", 1, "term:ssa"),
           ("src_eu", "ILGA-Europe", 0, "org:ilga-europe"), ("src_eu", "ILGA", 1, "org:ilga"),
           ("src_alone", "SSA", 0, "term:ssa"),
           ("src_topic", "SSA", 0, "term:ssa"), ("src_topic", "conversion therapy", 0, "term:conversion-therapy"),
           ("src_world", "ILGA", 0, "org:ilga"), ("src_world", "ILGA", 1, "org:ilga")]


def _nth(text, quote, n):
    start = -1
    for _ in range(n + 1):
        start = text.index(quote, start + 1)
    if quote == "ILGA" and text[start:start + 11] == "ILGA-Europe":   # the bare one
        return _nth(text, quote, n + 1)
    return start


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "a.db")
    db.init_db(c)
    with c:
        c.execute("INSERT INTO run(id, role, inputs, started_at) VALUES ('run_m', 'matching', '{}', ?)", (NOW,))
        for sid, text in TEXTS.items():
            c.execute("INSERT INTO source(id, url, title, created_at) VALUES (?, ?, ?, ?)",
                      (sid, f"https://example.org/{sid}", sid.replace("src_", "Title "), NOW))
            c.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
                      " created_at) VALUES (?,?,?, 'x', 'text/html', 'live_fetch', 1, ?)",
                      (f"ver_{sid}", sid, sha256_text(sid), NOW))
            c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                      " created_at) VALUES (?,?,1,0,?,?,?, 'en', ?)",
                      (f"p_{sid}", f"ver_{sid}", len(text), text, sha256_text(text), NOW))
        for cid, labels in (("term:ssa", ["SSA", "Same-Sex Attraction"]), ("term:conversion-therapy", ["conversion therapy"])):
            c.execute("INSERT INTO concept(id, scheme, pref_label, created_at) VALUES (?, 'term', ?, ?)", (cid, labels[0], NOW))
            for label in labels:
                c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at)"
                          " VALUES (?,?,?,?, 'en', 'alt', ?)", (f"lab_{cid}_{label}", cid, label, normalize_label(label), NOW))
        for eid, label, variants in (
                ("org:ilga", "International Lesbian, Gay, Bisexual, Trans and Intersex Association", ["ILGA"]),
                ("org:ilga-europe", "ILGA-Europe", ["ILGA-Europe"])):
            c.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES (?, 'organization', ?, ?, ?)",
                      (eid, label, normalize_label(label), NOW))
            for v in variants:
                c.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                          " VALUES (?,?,?,?, 'abbreviation', ?)", (f"var_{eid}_{v}", eid, v, normalize_label(v), NOW))
        for sid, quote, n, target in MATCHES:
            start = _nth(TEXTS[sid], quote, n)
            c.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, concept_id, entity_id,"
                      " found_by, run_id, created_at, evidence_state) VALUES (?,?,?,?,?,?,?,?, 'exact_match', 'run_m', ?,"
                      " 'located')",
                      (f"use_{sid}_{quote}_{n}", f"p_{sid}", start, start + len(quote), quote, sha256_text(quote),
                       target if target.startswith("term:") else None,
                       target if target.startswith("org:") else None, NOW))
    yield c
    c.close()


def test_pairs_are_found_strictly_in_running_text():
    found = lambda s: [(p[0], p[3]) for p in acronyms.pairs_in(s)]
    assert found("Sexual Orientation Change Efforts (SOCE) are") == [("SOCE", "Sexual Orientation Change Efforts")]
    assert found("unwanted same-sex sexual attractions (SSA) and") == [("SSA", "same-sex sexual attractions")]
    assert found("Trans-Exclusionary Radical Feminists (TERFs) argue") == [("TERF", "Trans-Exclusionary Radical Feminists")]
    assert found("unwanted experiences of SameSex Attraction (SSA)") == [("SSA", "SameSex Attraction")]
    assert found("the ILGA (International Lesbian, Gay, Bisexual, Trans and Intersex Association) said") == [
        ("ILGA", "International Lesbian, Gay, Bisexual, Trans and Intersex Association")]
    assert found("American Psychiatric Association (APA, 2013)") == [("APA", "American Psychiatric Association")]
    assert found("It ends here. Gender Dysphoria (GD) is") == [("GD", "Gender Dysphoria")]
    for none in ("the report (APA, 2013) says", "for people with SSA (see below).",
                 "NARTH (now the Alliance for Therapeutic Choice) said",
                 "Sadly. Attraction (SSA)",                                  # not across a sentence end
                 "sought psychotherapy to reduce unwanted experiences of same attraction (SSA)"):   # too many words
        assert found(none) == [], none


def test_a_full_form_is_the_same_another_wording_or_something_else():
    ssa = ["SSA", "Same-Sex Attraction"]
    assert acronyms.sameness("same-sex attractions", ssa) == "same"
    assert acronyms.sameness("unwanted same-sex sexual attractions", ssa) == "same"   # the label inside, in order
    assert acronyms.sameness("same-sex attracted", ssa) == "variant"
    assert acronyms.sameness("International Foundation for Therapeutic and Counselling Choice",
                             ["International Federation for Therapeutic and Counselling Choice"]) == "variant"
    assert acronyms.sameness("skadelig seksuell atferd", ssa) is None
    assert acronyms.sameness("Gender Diversity", ["Gender Dysphoria"]) is None      # half is not enough
    assert acronyms.sameness("Parents and Friends of Ex-Gays", ["PFOX"]) == "unknown"   # nothing to compare


def test_the_check_holds_another_meaning_and_lifts_the_hold_when_the_lexicon_learns(conn):
    assert acronyms.find_pairs(conn, log=lambda m: None)["pairs"] == 3
    with pytest.raises(sqlite3.IntegrityError):
        with conn:
            conn.execute("INSERT INTO abbreviation(id, passage_id, source_id, short_form, short_start, short_end, full_form,"
                         " full_start, full_end, run_id, created_at) VALUES ('x', 'p_src_en', 'src_en', 'SSB', 21, 24,"
                         " 'Same-sex attraction', 0, 19, 'run_m', ?)", (NOW,))
    result = acronyms.check(conn)
    status = {m["id"]: result["verdicts"][m["id"]]["status"] for m in result["matches_list"]}
    assert status["use_src_en_SSA_0"] == status["use_src_en_SSA_1"] == "spelled_out"
    assert status["use_src_no_SSA_0"] == status["use_src_no_SSA_1"] == "other_meaning"
    assert status["use_src_eu_ILGA_1"] == "other_meaning"          # ILGA-Europe is named beside it
    assert status["use_src_world_ILGA_0"] == "spelled_differently"   # its former name
    assert status["use_src_alone_SSA_0"] == "unexplained_alone" and status["use_src_topic_SSA_0"] == "unexplained"
    assert "use_src_eu_ILGA-Europe_0" not in status                  # not an acronym
    state = lambda uid: conn.execute("SELECT review_state FROM usage WHERE id = ?", (uid,)).fetchone()[0]
    assert state("use_src_no_SSA_0") == state("use_src_eu_ILGA_1") == "disputed"
    assert state("use_src_en_SSA_0") == state("use_src_alone_SSA_0") == "proposed"
    held = conn.execute("SELECT reason, quote FROM decision WHERE target_id = 'use_src_no_SSA_0'").fetchone()
    assert "skadelig seksuell atferd" in held["reason"] and held["quote"] == "skadelig seksuell atferd (SSA)"
    report = acronyms.report_markdown(conn, result)
    assert "| SSA | `term:ssa` | skadelig seksuell atferd | 1 | 2 |" in report and "ILGA-Europe" in report

    again = acronyms.check(conn)
    assert again["counts"].get("held", 0) == 0 and again["counts"]["still_held"] == 3

    run = researcher.start_run(conn, "test")                        # Sérgio rules on one held match
    researcher.rule(conn, run, "usage", "use_src_eu_ILGA_1", "confirm", reason="ILGA World here")
    with conn:                                                       # and accepts a wording, through a seed
        conn.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at)"
                     " VALUES ('lab_x', 'term:ssa', 'skadelig seksuell atferd', 'skadelig seksuell atferd', 'no', 'alt', ?)",
                     (NOW,))
    third = acronyms.check(conn)
    assert third["counts"]["released"] == 2 and third["counts"]["kept_ruled_on"] == 1
    assert state("use_src_no_SSA_0") == "proposed" and state("use_src_eu_ILGA_1") == "confirmed"
    undo = conn.execute("SELECT action, reverts_decision_id FROM decision WHERE target_id = 'use_src_no_SSA_0'"
                        " ORDER BY seq DESC").fetchone()
    assert undo["action"] == "undo" and undo["reverts_decision_id"]


def test_each_check_says_what_changed_since_the_last(conn, tmp_path):
    acronyms.find_pairs(conn, log=lambda m: None)
    first = acronyms.write_report(conn, acronyms.check(conn), tmp_path)
    assert "The first check: nothing to compare with." in first.read_text()
    for n in (1, 2):                                   # a pair spreads to two sources: a new connection
        sid = f"src_new{n}"
        text = "The Positive Alternatives to Homosexuality (PATH) coalition."
        with conn:
            conn.execute("INSERT INTO source(id, url, title, created_at) VALUES (?, ?, 'x', ?)", (sid, f"https://e.org/{n}", NOW))
            conn.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
                         " created_at) VALUES (?,?,?, 'x', 'text/html', 'live_fetch', 1, ?)", (f"v_{sid}", sid, sha256_text(sid), NOW))
            conn.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, created_at)"
                         " VALUES (?,?,1,0,?,?,?,?)", (f"p_{sid}", f"v_{sid}", len(text), text, sha256_text(text), NOW))
    acronyms.find_pairs(conn, log=lambda m: None)
    import time
    time.sleep(1.1)                                    # a new report name
    second = acronyms.write_report(conn, acronyms.check(conn), tmp_path).read_text()
    assert "Compared with the check of" in second
    assert "PATH = Positive Alternatives to Homosexuality (2)" in second
    assert len(list(tmp_path.glob("acronyms-*.json"))) == 2
