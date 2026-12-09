"""citations/v1 (Sérgio's W2, 9 Dec 2026): a statement carrying a citation is spoken by the cited work and relayed
by the citing author; entries of a reference list become cites records. The texts are made up in the shapes of
the sources measured; no source text is copied."""
import json
import uuid

import pytest

from archive import citations, db, notes, rule_runs
from archive.db import record_decision
from archive.passages import sha256_text
from tests.test_read import NOW, add_source

BODY = ("Change efforts raise the risk of depression (Example, Writer, & Sample, 2016). "
        "Doe (2003) claimed that change was possible (Doe, 2003). "
        "The ministry began its outreach (Fall 2016). "
        "A preacher called the epidemic a judgment, a remark he later retracted.1 "
        "Another said the two things go together.2 Examples are found in many sermons.3\n"
        "About the author.\nNOTES\n"
        "1 Carl Writer and Dana Writer, “The Legacy of a Pulpit,” The Example Post, May 19, 2007.\n"
        "2 Erin Writer, “The Top 10 Quotes,” Example News Network, July 9, 2013.\n"
        "3 “About Ann,” https://example.org/about-ann/.\n")
REFERENCES = ("Resources\n"
              "Torn: Rescuing the Example from a Debate (2012)\n"
              "Book by Jay Example\n"
              "References\n"
              "Wolpe, J. (1958). The practice of behavior therapy. New York: Example Press.\n"
              "Herrick, A. L., Stall, R., & Egan, J. (2013). Pathways towards risk. Journal of Example Prevention, "
              "34(1), 1-2.\n"
              "Many people were hurt (Writer, 2019), she said in 2019.\n")
URL = "https://example.org/report"


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        sid = add_source(connection, URL, [BODY, REFERENCES])
        connection.execute("UPDATE source SET title = 'An example report', author = 'Ann Author' WHERE id = ?", (sid,))
        connection.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome)"
                           " VALUES ('run_r', 'reading', 'reader:1', 'read-v4', ?, ?, 'succeeded')",
                           (json.dumps({"source_id": sid}), NOW))
    yield connection
    connection.close()


def sid(conn):
    return conn.execute("SELECT id FROM source").fetchone()[0]


def statement(conn, n, quote, *, speaker="Ann Author", mode="editorial_narration", state="proposed"):
    pid, text = conn.execute("SELECT id, text FROM passage WHERE sequence = ?", (n,)).fetchone()
    start = text.index(quote)
    uid = f"use_{uuid.uuid4().hex[:12]}"
    conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker,"
                 " attribution_mode, stance, language, found_by, run_id, created_at, evidence_state, review_state)"
                 " VALUES (?,?,?,?,?,?,?,?, 'criticizes', 'en', 'model', 'run_r', ?, 'located', ?)",
                 (uid, pid, start, start + len(quote), quote, sha256_text(quote), speaker, mode, NOW, state))
    record_decision(conn, actor_kind="model", actor_id="reader:1", run_id="run_r", action="propose",
                    target_table="usage", target_id=uid, reason="read-v4: test statement", quote=quote)
    return uid


def get(conn, uid):
    return conn.execute("SELECT * FROM usage WHERE id = ?", (uid,)).fetchone()


# --------------------------------------------------------------------------- shapes

@pytest.mark.parametrize("text, cited", [
    ("Stigma harms (Meyer, 2003).", "(Meyer, 2003)"),
    ("Linked to suicide (Kim and Kim, 2021; Power et al., 2014).", "(Kim and Kim, 2021; Power et al., 2014)"),
    ("Stigma harms (Example Institute, 2016).", "(Example Institute, 2016)"),
    ("Stigma harms (Herek & Garnets, 2007, pp. 353-375).", "(Herek & Garnets, 2007, pp. 353-375)"),
    ("He moved (Grand Rapids: Zondervan, 2015).", None),          # a publisher, not a citation
    ("It began (Fall 2016).", None),                               # a date
    ("He wrote it (Example Publishing, London, 1997).", None),
    ("It was updated (Updated 2020).", None),
])
def test_author_year_citations(text, cited):
    found = citations.author_year(text, 0, text.index(" ("))
    assert (found[0] if found else None) == cited


@pytest.mark.parametrize("line, after, shape", [
    ("Wolpe, J. (1958). The practice of behavior therapy. New York: Example Press.", "", "author_year"),
    ("Herrick, A. L., & Egan, J. (2013). Pathways. Journal of Example Prevention, 34(1), 1-2.", "", "author_year"),
    ("Ann Writer, A Life of Example (Sydney: Example Books, 2007).", "", "name_title_publisher"),
    ("Writer, Ann. “A Difference in Structure.” Science, 1991.", "", "surname_first_title"),
    ("Torn: Rescuing the Example from a Debate (2012)", "Book by Jay Example", "title_year_by"),
    ("Torn: Rescuing the Example from a Debate (2012)", "A paragraph follows here.", None),
    ("Many people, J. said, were hurt in 1999.", "", None),
])
def test_reference_entry_shapes(line, after, shape):
    assert citations.entry_shape(line, after) == shape


# --------------------------------------------------------------------------- a source

def test_cited_claims_speak_with_the_cited_work_and_entries_become_cites_records(conn):
    with conn:
        apa = statement(conn, 1, "Change efforts raise the risk of depression")
        named = statement(conn, 1, "Doe (2003) claimed that change was possible")
        dated = statement(conn, 1, "The ministry began its outreach")
        already = statement(conn, 1, "claimed that change was possible", speaker="Doe")
        noted = statement(conn, 1, "A preacher called the epidemic a judgment, a remark he later retracted.")
        quoted = statement(conn, 1, "Another said the two things go together.", speaker="Another",
                           mode="direct_quote")
        disputed = statement(conn, 2, "Many people were hurt", state="disputed")
        wolpe = statement(conn, 2, "Wolpe, J. (1958). The practice of behavior therapy.")
        herrick = statement(conn, 2, "Herrick, A. L., Stall, R., & Egan, J. (2013). Pathways towards risk.")
        torn = statement(conn, 2, "Torn: Rescuing the Example from a Debate (2012)")
        in_notes = statement(conn, 1, "Erin Writer, “The Top 10 Quotes,” Example News Network, July 9, 2013.")
    notes_run = notes.run(conn, [sid(conn)])
    assert notes_run["counts"]["relations"] == 2           # notes 1 and 2 (no statement carries note 3)
    dry = citations.run(conn, [sid(conn)], dry_run=True)
    assert dry["run_id"] is None and get(conn, apa)["speaker"] == "Ann Author"
    result = citations.run(conn, [sid(conn)])
    c = result["counts"]
    assert c["cited"] == 2 and c["cited:author_year"] == 1 and c["cited:note"] == 1
    assert c["cited_left:names_the_cited_author"] == 1 and c["cited_left:speaker_is_the_cited"] == 1
    assert get(conn, already)["speaker"] == "Doe"
    a = get(conn, apa)
    assert (a["speaker"], a["intermediary"], a["attribution_mode"], a["stance"]) == (
        "(Example, Writer, & Sample, 2016)", "Ann Author", "paraphrase_attributed", "criticizes")
    n = get(conn, noted)
    assert n["speaker"].startswith("Carl Writer and Dana Writer, “The Legacy of a Pulpit,”")
    assert n["intermediary"] == "Ann Author"
    decision = conn.execute("SELECT new_state FROM decision WHERE target_id = ? AND actor_id = ?",
                            (noted, citations.ACTOR_ID)).fetchone()
    assert json.loads(decision[0])["cites"]                 # the notes/v1 relation for its note
    for left in (named, dated, quoted):
        assert get(conn, left)["speaker"] in ("Ann Author", "Another") and get(conn, left)["intermediary"] is None
    assert get(conn, disputed)["review_state"] == "disputed"
    # reference entries
    assert c["entries"] == 4 and c["statements_to_cites"] == 4 and c["entries_linked"] == 1
    for uid in (wolpe, herrick, torn, in_notes):
        assert get(conn, uid)["review_state"] == "superseded"
    cites = {r["object_label"]: r for r in conn.execute(
        "SELECT * FROM relation WHERE type = 'cites' AND review_state = 'proposed'")}
    assert "Wolpe, J. (1958). The practice of behavior therapy. New York: Example Press." in cites
    assert "Torn: Rescuing the Example from a Debate (2012) Book by Jay Example" in cites
    assert all(r["subject_label"] == "An example report" for r in cites.values())
    # run again: nothing new
    again = citations.run(conn, [sid(conn)])
    assert again["counts"].get("cited", 0) == 0 and again["counts"].get("entries", 0) == 0
    # undo
    undone = rule_runs.undo(conn, result["run_id"], reason="test")
    assert undone["undone"] >= 2 + 4 + 2 * 3
    a = get(conn, apa)
    assert (a["speaker"], a["intermediary"], a["attribution_mode"]) == ("Ann Author", None, "editorial_narration")
    assert get(conn, wolpe)["review_state"] == "proposed"
    made = [r for r in conn.execute("SELECT r.review_state FROM relation r JOIN relation_usage ru ON ru.relation_id"
                                    " = r.id JOIN usage u ON u.id = ru.usage_id WHERE u.run_id = ?",
                                    (result["run_id"],))]
    assert made and all(r[0] == "rejected" for r in made)


def test_a_statement_a_person_ruled_on_is_left_alone(conn):
    with conn:
        apa = statement(conn, 1, "Change efforts raise the risk of depression")
        record_decision(conn, actor_kind="researcher", actor_id="sergio", action="confirm", target_table="usage",
                        target_id=apa, reason="Weekly sample: agree")
    assert citations.run(conn, [sid(conn)])["counts"].get("cited", 0) == 0
    assert get(conn, apa)["speaker"] == "Ann Author"


@pytest.mark.parametrize("quote, why", [
    ("The findings in this study are in marked contrast to the conclusions of another study", "own_work"),
    ("We used Question 9 of the questionnaire", "own_work"),
    ("The paper looked at the offending rates in one country", "about_a_work"),
    ("practices came into discussion after an article entitled “Motivational”", "about_a_work"),
    ("much higher than 3.5% reported from Canada (Writer et al., 2020) and 7% from the USA", "several_works"),
    ("theories introduced by leaders like Ann Example[11], Bea Example", "several_works"),
    ("He has published a number of books on therapy", "about_a_work"),
    ("The findings of the task force are often mis-cited as concluding", "about_a_work"),
    ("The lower-age cutoff was applied to be consistent with common definitions", "own_work"),
    ("Common forms of change efforts include aversion therapies", None),
    ("Prior research has shown that there are significant differences in attitudes", None),
    ("As early as 2 years of age, children develop facility with labels", None),
])
def test_words_about_a_work_or_the_authors_own_study_stay_the_summarisers(quote, why):
    assert citations.about_the_work(quote) == why


def test_an_undo_by_a_claude_session_is_a_model_decision_not_his(conn):
    with conn:
        apa = statement(conn, 1, "Change efforts raise the risk of depression")
    run_id = citations.run(conn, [sid(conn)])["run_id"]
    rule_runs.undo(conn, run_id, reason="test", actor_id="claude-session", actor_kind="model")
    undo = conn.execute("SELECT * FROM decision WHERE action = 'undo' AND target_id = ?", (apa,)).fetchone()
    assert (undo["actor_kind"], undo["actor_id"], undo["run_id"]) == ("model", "claude-session", run_id)
    assert get(conn, apa)["speaker"] == "Ann Author"
