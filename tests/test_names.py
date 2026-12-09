"""names/v1 (Sérgio's W4, 9 Dec 2026): cut and first names joined within one source; a document's authors."""
import json
import uuid
from collections import Counter

import pytest

from archive import db, names, rule_runs
from archive.db import record_decision
from archive.passages import sha256_text
from tests.test_read import NOW, add_source

TEXT = ("Healing the wounded: a study of ministries\nby Jane Example and John Sample\n"
        "Dan Example said the church must change. Dan added that he was hopeful. Dan smiled.\n"
        "Paul Sample wrote one thing. Paul Writer wrote another. Paul said both.\n"
        "Jane Example wrote Healing the wounded. Example Press published it.\n")
URL = "https://example.org/healing"
TITLE = "Healing the wounded: a study of ministries"


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        sid = add_source(connection, URL, [TEXT])
        connection.execute("UPDATE source SET title = ?, author = 'Jane Example; John Sample' WHERE id = ?",
                           (TITLE, sid))
        connection.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome)"
                           " VALUES ('run_r', 'reading', 'reader:1', 'read-v4', ?, ?, 'succeeded')",
                           (json.dumps({"source_id": sid}), NOW))
    yield connection
    connection.close()


def sid(conn):
    return conn.execute("SELECT id FROM source").fetchone()[0]


def usage(conn, quote, speaker, *, state="proposed", nth=0):
    pid, text = conn.execute("SELECT id, text FROM passage").fetchone()
    start = -1
    for _ in range(nth + 1):
        start = text.index(quote, start + 1)
    uid = f"use_{uuid.uuid4().hex[:12]}"
    conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker,"
                 " attribution_mode, stance, found_by, run_id, created_at, evidence_state, review_state)"
                 " VALUES (?,?,?,?,?,?,?, 'direct_quote', 'describes', 'model', 'run_r', ?, 'located', ?)",
                 (uid, pid, start, start + len(quote), quote, sha256_text(quote), speaker, NOW, state))
    record_decision(conn, actor_kind="model", actor_id="reader:1", run_id="run_r", action="propose",
                    target_table="usage", target_id=uid, reason="read-v4: test statement", quote=quote)
    return uid


def relation(conn, quote, subject, obj, *, state="proposed"):
    uid = usage(conn, quote, "Jane Example")
    rid = f"rel_{uuid.uuid4().hex[:12]}"
    conn.execute("INSERT INTO relation(id, subject_label, type, object_label, attributed_source_id, created_at,"
                 " evidence_state, review_state) VALUES (?,?, 'authored_by', ?,?,?, 'located', ?)",
                 (rid, subject, obj, sid(conn), NOW, state))
    conn.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES (?,?)", (rid, uid))
    record_decision(conn, actor_kind="model", actor_id="reader:1", run_id="run_r", action="propose",
                    target_table="relation", target_id=rid, reason="read-v4: test relation", quote=quote)
    return rid


def speaker(conn, uid):
    return conn.execute("SELECT speaker FROM usage WHERE id = ?", (uid,)).fetchone()[0]


def rel(conn, rid):
    return conn.execute("SELECT * FROM relation WHERE id = ?", (rid,)).fetchone()


# --------------------------------------------------------------------------- which names join

def test_a_cut_name_and_a_first_name_join_one_full_name_in_captions():
    joins, ambiguous = names.plan_joins(Counter({"Adam Rodwell": 3, "Adam Rod": 2, "Adam": 1}), timed=True)
    assert joins == {"Adam Rod": ("Adam Rodwell", "cut"), "Adam": ("Adam Rodwell", "first")}
    assert not ambiguous


def test_words_are_cut_only_in_captions():
    joins, ambiguous = names.plan_joins(Counter({"Adam Rodwell": 3, "Adam Rod": 2}), timed=False)
    assert not joins and not ambiguous


def test_one_letter_less_is_an_ending_and_two_full_names_that_fit_leave_it_alone():
    labels = Counter({"Ella Rose": 5, "Ella Roses": 2, "Ella Ros": 1, "Ella": 1})
    joins, ambiguous = names.plan_joins(labels, timed=True)
    assert not joins
    assert set(ambiguous) == {"Ella Ros", "Ella"}


def test_a_first_name_two_people_share_is_left_alone():
    joins, ambiguous = names.plan_joins(Counter({"Paul Sample": 1, "Paul Writer": 1, "Paul": 2}), timed=False)
    assert not joins and ambiguous == {"Paul": ["Paul Sample", "Paul Writer"]}


@pytest.mark.parametrize("labels", [
    {"Magistrate Example": 1, "Magistrate": 1},          # a title, not a first name
    {"Revoice Conference": 1, "Revoice": 1},              # an event
    {"Changed Movement": 1, "Changed": 1},
    {"JURY VERDICT SHEET": 1, "Jury": 1},
    {"Pastor Smith": 1, "Pastor": 1},
    {"Gary Example's father": 1, "Gary": 1},
    {"Catholic Strength Now": 1, "Catholic": 3},           # a body
])
def test_titles_bodies_and_documents_are_not_full_names(labels):
    joins, _ = names.plan_joins(Counter(labels), timed=True)
    assert not joins


def test_a_role_after_a_comma_is_not_part_of_the_name():
    joins, _ = names.plan_joins(Counter({"Dan Example, pastor": 2, "Dan": 1}), timed=False)
    assert joins == {"Dan": ("Dan Example", "first")}


# --------------------------------------------------------------------------- speakers in the database

def test_speakers_are_joined_with_the_name_as_written_kept_and_can_be_undone(conn):
    with conn:
        full = usage(conn, "Dan Example said the church must change.", "Dan Example")
        first = usage(conn, "Dan added that he was hopeful.", "Dan")
        disputed = usage(conn, "Dan smiled.", "Dan", state="disputed")
        ruled = usage(conn, "Dan added", "Dan")
        record_decision(conn, actor_kind="researcher", actor_id="sergio", action="confirm", target_table="usage",
                        target_id=ruled, reason="Weekly sample: agree")
        usage(conn, "Paul Sample wrote one thing.", "Paul Sample")
        usage(conn, "Paul Writer wrote another.", "Paul Writer")
        paul = usage(conn, "Paul said both.", "Paul")
    dry = names.run(conn, [sid(conn)], dry_run=True, parts=("speakers",))
    assert dry["counts"]["speakers_joined"] == 1 and speaker(conn, first) == "Dan"
    result = names.run(conn, [sid(conn)], parts=("speakers",))
    c = result["counts"]
    assert c["speakers_joined"] == 1 and c["speakers_kept_disputed"] == 1 and c["speakers_kept_ruled"] == 1
    assert c["names_left_ambiguous"] == 1 and result["ambiguous"][0]["fits"] == ["Paul Sample", "Paul Writer"]
    assert speaker(conn, first) == "Dan Example" and speaker(conn, full) == "Dan Example"
    assert speaker(conn, disputed) == "Dan" and speaker(conn, ruled) == "Dan" and speaker(conn, paul) == "Paul"
    written = names.as_written(conn)
    assert [(w["usage_id"], w["as_written"], w["joined_to"]) for w in written] == [(first, "Dan", "Dan Example")]
    again = names.run(conn, [sid(conn)], parts=("speakers",))
    assert again["counts"].get("speakers_joined", 0) == 0                      # safe to run again
    assert rule_runs.undo(conn, result["run_id"], reason="test")["undone"] == 1
    assert speaker(conn, first) == "Dan" and names.as_written(conn) == []


# --------------------------------------------------------------------------- authorship

def test_authorship_is_turned_round_confirmed_folded_and_split_by_the_recorded_authors(conn):
    with conn:
        reversed_ = relation(conn, "Jane Example wrote Healing the wounded.", "Jane Example", "Healing the wounded")
        copy = relation(conn, "by Jane Example and John Sample", TITLE, "Jane Example")
        bundle = relation(conn, "by Jane Example and John Sample", TITLE, "Jane Example; John Sample")
        press = relation(conn, "Example Press published it.", TITLE, "Example Press")
        other = relation(conn, "Paul Sample wrote one thing.", "One thing", "Paul Sample")
    result = names.run(conn, [sid(conn)], parts=("authorship",))
    c = result["counts"]
    assert c["authorship_turned"] == 1 and c["authorship_confirmed"] == 1 and c["authorship_folded"] == 1
    assert c["authorship_split"] == 1 and c["authorship_made"] == 1 and c["authorship_not_a_person"] == 1
    assert c["authors_recorded"] == 2 and c["authors_with_a_relation"] == 2
    r = rel(conn, reversed_)
    assert (r["subject_label"], r["object_label"]) == ("Healing the wounded", "Jane Example")
    states = sorted([rel(conn, reversed_)["review_state"], rel(conn, copy)["review_state"]])
    assert states == ["confirmed", "superseded"]                           # one relation per recorded author
    assert rel(conn, bundle)["review_state"] == "superseded"
    made = conn.execute("SELECT * FROM relation WHERE object_label = 'John Sample'").fetchone()
    assert made["review_state"] == "confirmed" and made["subject_label"] == TITLE
    assert conn.execute("SELECT COUNT(*) FROM relation_usage WHERE relation_id = ?", (made["id"],)).fetchone()[0] == 1
    assert rel(conn, press)["review_state"] == "proposed" and rel(conn, other)["review_state"] == "proposed"
    before = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
    again = names.run(conn, [sid(conn)], parts=("authorship",))
    assert conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0] == before   # nothing new the second time
    assert again["counts"]["authors_with_a_relation"] == 2
    undone = rule_runs.undo(conn, result["run_id"], reason="test")
    assert undone["undone"] >= 6
    r = rel(conn, reversed_)
    assert (r["subject_label"], r["review_state"]) == ("Jane Example", "proposed")
    assert rel(conn, bundle)["review_state"] == "proposed" and rel(conn, made["id"])["review_state"] == "rejected"


def test_when_the_recorded_authors_change_the_earlier_decisions_are_withdrawn_and_done_again(conn):
    with conn:
        bundle = relation(conn, "by Jane Example and John Sample", TITLE, "Jane Example; John Sample")
    names.run(conn, [sid(conn)], parts=("authorship",))
    assert rel(conn, bundle)["review_state"] == "superseded"
    with conn:
        conn.execute("UPDATE source SET author = 'Jane Example; John Sample; Ann Third'")
    result = names.run(conn, [sid(conn)], parts=("authorship",))
    assert result["counts"]["authorship_withdrawn"] >= 3
    assert result["counts"]["authors_recorded"] == 3 and result["counts"]["authors_never_named"] == 1
    assert rel(conn, bundle)["review_state"] == "superseded"                 # split again, on the new authors
    made = conn.execute("SELECT review_state, COUNT(*) FROM relation WHERE object_label IN ('Jane Example', 'John Sample')"
                        " AND review_state = 'confirmed' GROUP BY review_state").fetchall()
    assert made and made[0][1] == 2                                         # one each, the earlier ones rejected


def test_a_bundle_a_person_confirmed_stays_as_they_left_it(conn):
    with conn:
        bundle = relation(conn, "by Jane Example and John Sample", TITLE, "Jane Example; John Sample")
        conn.execute("UPDATE relation SET review_state = 'confirmed' WHERE id = ?", (bundle,))
        record_decision(conn, actor_kind="researcher", actor_id="sergio", action="confirm", target_table="relation",
                        target_id=bundle, reason="Weekly sample: agree")
    result = names.run(conn, [sid(conn)], parts=("authorship",))
    assert rel(conn, bundle)["review_state"] == "confirmed"
    assert result["counts"].get("authorship_split", 0) == 0
