"""relations/v2 (Sérgio's W7, 9 Dec 2026): web addresses, acronyms and titles in references are names, and the
relations v1 rejected as "not a name" are looked at again (``rules.relook``)."""
import json
import uuid

import pytest

from archive import db, review, rule_runs, rules
from archive.db import record_decision
from archive.passages import sha256_text
from tests.test_read import NOW, add_source

TEXT = ("References\n"
        "Wolpe, J. (1958). The practice of behavior therapy. New York: Pergamon.\n"
        "Example Charity links to transgenderni.org.uk for help.\n"
        "One by One is affiliated with the Presbyterian church.\n"
        "Example Club hires a faux queen every week.\n"
        "Example Charity reported to the UN last year.\n")
URL = "https://example.org/relook"


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        sid = add_source(connection, URL, [TEXT])
        connection.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome)"
                           " VALUES ('run_r', 'reading', 'reader:1', 'read-v4', ?, ?, 'succeeded')",
                           (json.dumps({"source_id": sid}), NOW))
        connection.execute("INSERT INTO run(id, role, inputs, started_at, outcome) VALUES ('run_v1', 'other',"
                           " '{\"job\": \"rules\"}', ?, 'succeeded')", (NOW,))
    yield connection
    connection.close()


def rejected_by_v1(conn, quote, subject, rtype, obj, side):
    """A reader's relation rejected by relations/v1 as "not a name", as the live ones were."""
    pid, text = conn.execute("SELECT id, text FROM passage").fetchone()
    start = text.index(quote)
    uid, rid = f"use_{uuid.uuid4().hex[:12]}", f"rel_{uuid.uuid4().hex[:12]}"
    sid = conn.execute("SELECT id FROM source").fetchone()[0]
    conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker,"
                 " attribution_mode, stance, found_by, run_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 (uid, pid, start, start + len(quote), quote, sha256_text(quote), "Example Charity", "unknown",
                  "not_applicable", "model", "run_r", NOW))
    conn.execute("INSERT INTO relation(id, subject_label, type, object_label, attributed_source_id, created_at,"
                 " evidence_state, review_state) VALUES (?,?,?,?,?,?, 'located', 'rejected')",
                 (rid, subject, rtype, obj, sid, NOW))
    conn.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES (?,?)", (rid, uid))
    record_decision(conn, actor_kind="model", actor_id="reader:1", run_id="run_r", action="propose",
                    target_table="relation", target_id=rid, reason="read-v4: test relation", quote=quote)
    label = subject if side == "subject" else obj
    record_decision(conn, actor_kind="model", actor_id=rules.V1_ACTOR, run_id="run_v1", action="reject",
                    target_table="relation", target_id=rid, quote=quote,
                    reason=f"[end_not_a_name] The {side} '{label}' is a description, not a name (no capital letter); "
                           "a relation links two named entities.",
                    previous_state={"review_state": "proposed"}, new_state={"review_state": "rejected"})
    return rid


def state(conn, rid):
    return conn.execute("SELECT review_state FROM relation WHERE id = ?", (rid,)).fetchone()[0]


@pytest.mark.parametrize("label, work, why", [
    ("transgenderni.org.uk", False, False), ("www.example.org/help", False, False), ("UN", False, False),
    ("ILGA-EUROPE", False, False), ("Presbyterian church", False, False), ("Lancet", False, False),
    ("Prof. Drescher", False, False), ("Labour", False, False),
    ("The practice of behavior therapy", True, False), ("The practice of behavior therapy", False, True),
    ("a short phrase here", True, True),     # no capital at all: not a title either
    ("faux queen", False, True), ("faux queen", True, True), ("Psychotherapist", False, True),
    ("Mme la rapporteure", False, True), ("un homme", False, True),
])
def test_v2_names(label, work, why):
    assert bool(rules.not_a_name(label, work=work)) is why


def test_relook_reopens_what_v2_calls_a_name_and_upholds_the_rest(conn):
    with conn:
        title = rejected_by_v1(conn, "Wolpe, J. (1958). The practice of behavior therapy.",
                               "The practice of behavior therapy", "authored_by", "Wolpe, J.", "subject")
        site = rejected_by_v1(conn, "Example Charity links to transgenderni.org.uk", "Example Charity", "cites",
                              "transgenderni.org.uk", "object")
        church = rejected_by_v1(conn, "One by One is affiliated with the Presbyterian church", "One by One",
                                "affiliated_with", "Presbyterian church", "object")
        un = rejected_by_v1(conn, "Example Charity reported to the UN", "Example Charity", "affiliated_with", "UN",
                            "object")
        queen = rejected_by_v1(conn, "Example Club hires a faux queen", "Example Club", "employed_by", "faux queen",
                               "object")
    dry = rules.relook(conn, dry_run=True)
    assert dry["run_id"] is None and all(state(conn, r) == "rejected" for r in (title, site, church, un, queen))
    result = rules.relook(conn)
    c = result["counts"]
    assert c["looked_at"] == 5 and c["upheld"] == 1
    assert c["reopened:title in sentence case"] == 1 and c["reopened:web address"] == 1
    assert c["reopened:acronym"] == 1 and c["reopened:capital inside the name"] == 1
    assert state(conn, queen) == "rejected"
    for rid in (title, site, church, un):
        assert state(conn, rid) != "rejected" or rules.V1_ACTOR not in [
            d[0] for d in conn.execute("SELECT actor_id FROM decision WHERE target_id = ? ORDER BY seq DESC LIMIT 1",
                                       (rid,))]
    reopen = conn.execute("SELECT * FROM decision WHERE target_id = ? AND actor_id = ? AND action = 'edit'",
                          (title, rules.ACTOR_ID)).fetchone()
    assert reopen["reason"].startswith("[relook]") and json.loads(reopen["new_state"])["review_state"] == "proposed"
    assert rules.relook(conn)["counts"].get("looked_at", 0) == 1      # run again: only the upheld one is looked at
    undone = rule_runs.undo(conn, result["run_id"], reason="test")
    assert undone["undone"] >= 4 and all(state(conn, r) == "rejected" for r in (title, site, church, un, queen))


def test_relook_leaves_a_relation_someone_ruled_on_since(conn):
    with conn:
        site = rejected_by_v1(conn, "Example Charity links to transgenderni.org.uk", "Example Charity", "cites",
                              "transgenderni.org.uk", "object")
        record_decision(conn, actor_kind="researcher", actor_id="sergio", action="reject", target_table="relation",
                        target_id=site, reason="Weekly sample: disagree")
    assert rules.relook(conn)["counts"].get("looked_at", 0) == 0
    assert state(conn, site) == "rejected"


def test_review_undo_reverses_a_relook_run_too(conn):
    with conn:
        church = rejected_by_v1(conn, "One by One is affiliated with the Presbyterian church", "One by One",
                                "affiliated_with", "Presbyterian church", "object")
    run_id = rules.relook(conn)["run_id"]
    assert state(conn, church) != "rejected"
    assert review.undo(conn, run_id, reason="test") >= 1
    assert state(conn, church) == "rejected"
