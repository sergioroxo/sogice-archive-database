import json

import pytest

from archive import credits, db, match
from tests.test_read import NOW, add_source

SAFE_ZONE = ("Transgender (2) A person who lives as a member of a gender other than that expected based on\n"
             "anatomical sex.\nAdapted with permission from the Safe Zone Project.")
TRANSHUB = ("Tucking: hiding the appearance of a bulge in the crotch. Read more on TransHub | Gender\n"
            "Many of these definitions were developed using the work of our wonderful colleagues at TransHub.")


def credit(text):
    return [(c.kind, c.quote(text), c.names, c.following) for c in credits.find_credits(text)]


def test_the_week_1_credit_lines_are_found():
    assert credit(SAFE_ZONE) == [("adapted", "Adapted with permission from the Safe Zone Project.",
                                  ["Safe Zone Project"], False)]
    assert credit(TRANSHUB) == [("developed_using", "Many of these definitions were developed using the work of "
                                 "our wonderful colleagues at TransHub.", ["TransHub"], False)]


@pytest.mark.parametrize("text, names", [
    ("online. Definitions adapted from Human Rights Campaign, TransHub, Métis Nation of Ontario, UC Davis.",
     ["Human Rights Campaign", "TransHub", "Métis Nation of Ontario", "UC Davis"]),
    ("Jesus. This article originally appeared at www.BreakPoint.org. It is reprinted here.", ["www.BreakPoint.org"]),
    ("This post was originally published on The Advocate on May 2, 2013.", ["The Advocate"]),
    ("[This article is excerpted from A New Kind of Apologist, edited by Sean McDowell.]", ["A New Kind of Apologist"]),
    ("x\nSource: Mike Haley, 101 Frequently Asked Questions About Homosexuality, 101–102.\n",
     ["Mike Haley", "101 Frequently Asked Questions About Homosexuality"]),
    ("Sources: The Lambda Report/ Honolulu Star-Bulletin/ Hawaii Supreme Court\n",
     ["The Lambda Report", "Honolulu Star-Bulletin", "Hawaii Supreme Court"]),
    ("This article is reprinted by permission from: Outpost, Inc., P.O. Box 15263, Minneapolis, MN 55415.", ["Outpost"]),
    ("The following viewpoint is excerpted from a speech given by Warren C. Lathe III, a molecular biologist.",
     ["Warren C. Lathe III"]),
    ("xvii Adapted from Rainbow Catholics interAgency for Ministry, https://rainbowcatholicsin.wixsite.com 17",
     ["Rainbow Catholics interAgency for Ministry", "https://rainbowcatholicsin.wixsite.com"]),
    ("Reprinted by permission of Creators Syndicate, Inc.\n", ["Creators Syndicate"]),
    ("Used by permission of Tyndale House Publishers, Inc., Carol Stream, Illinois 60188.", ["Tyndale House Publishers"]),
    ("Provided Courtesy of: Eternal Word Television Network 5817 Old Leeds Road Irondale, AL 35210 www.ewtn.com\n",
     ["Eternal Word Television Network"]),
    ("This article was originally printed in the Durham Herald-Sun (Durham, North Carolina) on December 4th, 1999.",
     ["Durham Herald-Sun"]),
    ("Excerpted from: Christopher H. Rosik, Ph.D - Thursday May 31, 2012 - [Retrieved 1/23/2017\n", ["Christopher H. Rosik"]),
    ("What does the Bible say? (reprinted from Moody magazine, 5/94) Religious trends", ["Moody magazine"]),
    ("Sources: The Guardian, the Safezone Project (2015), 2016 LGBTQ Equality VCP\n",
     ["The Guardian", "Safezone Project", "2016 LGBTQ Equality VCP"]),
])
def test_names_credited_as_written(text, names):
    found = credits.find_credits(text)
    assert len(found) == 1 and found[0].names == names


def test_a_list_that_follows_is_noted_without_names():
    text = "References\nThe definitions in this QIC-LGBTQ2S Glossary are adapted from the following sources:\nA Trans"
    assert credit(text) == [("adapted", "The definitions in this QIC-LGBTQ2S Glossary are adapted from the following "
                                        "sources:", [], True)]


@pytest.mark.parametrize("text", [
    "Prayers for Bobby is adapted from a book by the late journalist Leroy Aarons, and most",      # about a film
    "In this study, measures were adapted from the Army Study to Assess Risk.",                   # about a method
    "Based on the work of Troiden (1989) and Rodriguez (2000), Pitt detailed four common strategies.",
    "showers and toilets are developed with a dyadic framework. Cisnormativity",
    "Photo courtesy of John Smith.",                                                              # a media credit
    "COURTESY OF MICHAEL BUSSEE (COUPLE); LINKEDIN (BUSSEE)\n",                                   # a picture caption
    "Not even extending us the courtesy of a reply.",
    "This blog was originally published on January 25, 2021 ‘Because we are",                     # a date, no one
    "Adapted from Ref. 62.\n",                                                                    # a reference number
    "unity (courtesy of the Mormons) neither does it include",                                    # a remark in prose
    "These reasons are based on the work of Bible scholars who study the languages they were written in.",
])
def test_what_is_not_a_credit_line_for_the_text(text):
    assert credits.find_credits(text) == []


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        add_source(connection, "https://example.org/glossary", ["Intro text about terms.", SAFE_ZONE + " More text."])
        connection.execute("UPDATE source SET publisher = 'Example Glossary Org', title = 'LGBTQIA+ Terminology'")
        connection.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at)"
                           " VALUES ('org:safe-zone', 'organization', 'The Safe Zone Project', 'the safe zone project', ?)",
                           (NOW,))
        connection.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, language, kind, created_at)"
                           " VALUES ('var_sz', 'org:safe-zone', 'Safe Zone Project', 'safe zone project', 'en', 'alt', ?)",
                           (NOW,))
    yield connection
    connection.close()


def sid(conn):
    return conn.execute("SELECT id FROM source").fetchone()[0]


def test_a_credit_line_is_a_located_usage_and_a_cites_relation(conn):
    result = credits.run(conn, [sid(conn)])
    assert result["counts"]["credit_lines"] == 1 and result["counts"]["registry"] == 1
    usage = conn.execute("SELECT u.*, p.text FROM usage u JOIN passage p ON p.id = u.passage_id"
                         " WHERE u.run_id = ?", (result["run_id"],)).fetchone()
    assert usage["quote"] == "Adapted with permission from the Safe Zone Project."
    assert usage["text"][usage["char_start"]:usage["char_end"]] == usage["quote"]   # located by software
    assert (usage["speaker"], usage["attribution_mode"], usage["found_by"]) == (
        "Example Glossary Org", "editorial_narration", "exact_match")
    assert usage["concept_id"] is None and usage["entity_id"] is None
    rel = conn.execute("SELECT * FROM relation").fetchone()
    assert (rel["subject_label"], rel["type"], rel["object_label"], rel["object_entity_id"]) == (
        "LGBTQIA+ Terminology", "cites", "Safe Zone Project", "org:safe-zone")    # a registry variant: linked
    assert rel["attributed_source_id"] == sid(conn) and rel["resolution_status"] == "object_resolved"
    decisions = conn.execute("SELECT * FROM decision WHERE run_id = ?", (result["run_id"],)).fetchall()
    assert {(d["target_table"], d["action"]) for d in decisions} == {("usage", "propose"), ("relation", "propose")}
    assert all(d["actor_id"] == credits.ACTOR_ID and d["quote"] == usage["quote"] for d in decisions)
    assert json.loads(decisions[0]["new_state"])["credit"] == "adapted"
    assert db.verify_decision_chain(conn).ok


def test_a_new_name_is_a_candidate_never_added(conn):
    with conn:
        other = add_source(conn, "https://example.org/acon", [TRANSHUB], version="w")
    entities = conn.execute("SELECT COUNT(*) FROM entity").fetchone()[0]
    result = credits.run(conn, [other])
    assert result["counts"]["candidates"] == 1 and "registry" not in result["counts"]
    assert conn.execute("SELECT object_entity_id, resolution_status FROM relation").fetchone()[:] == (None, "unresolved")
    assert conn.execute("SELECT COUNT(*) FROM entity").fetchone()[0] == entities
    report = credits.report_markdown(conn, result)
    assert "TransHub" in report and "Candidates" in report


def test_running_again_supersedes_and_undo_rejects(conn):
    first = credits.run(conn, [sid(conn)])
    second = credits.run(conn, [sid(conn)])
    assert second["counts"]["superseded_usages"] == 1 and second["counts"]["superseded_relations"] == 1
    states = sorted(r[0] for r in conn.execute("SELECT review_state FROM usage WHERE run_id IN (?, ?)",
                                               (first["run_id"], second["run_id"])))
    assert states == ["proposed", "superseded"]
    assert credits.undo(conn, second["run_id"], reason="test") == 2
    assert {r[0] for r in conn.execute("SELECT review_state FROM relation")} == {"superseded", "rejected"}
    assert conn.execute("SELECT COUNT(*) FROM decision WHERE action = 'undo'").fetchone()[0] == 2
    assert db.verify_decision_chain(conn).ok


def test_credit_lines_are_not_counted_as_vocabulary_matches(conn):
    credits.run(conn, [sid(conn)])
    report = match.build_match_report(conn, furniture=set())   # a usage naming nothing would crash it (None target)
    assert report["usages"] == 0 and report["entities_with_usages"] == 0
