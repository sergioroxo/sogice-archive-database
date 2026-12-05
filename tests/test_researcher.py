"""archive/researcher.py: the researcher's rulings, each a decision in his name, a batch undone in one step."""
import json

import pytest

from archive import reconcile, researcher, review
from tests.test_tag import NOW, SID, VID, conn  # noqa: F401


def _state(conn, uid):
    return dict(conn.execute("SELECT speaker, review_state, evidence_state FROM usage WHERE id = ?", (uid,)).fetchone())


def _usage(conn, uid):
    return dict(conn.execute("SELECT * FROM usage WHERE id = ?", (uid,)).fetchone())


def _decision(conn, did):
    row = dict(conn.execute("SELECT * FROM decision WHERE id = ?", (did,)).fetchone())
    for k in ("previous_state", "new_state"):
        row[k] = json.loads(row[k]) if row[k] else None
    return row


def _relation(conn, rid="rel_1", state="proposed"):
    with conn:
        conn.execute("INSERT INTO relation(id, subject_label, type, object_label, created_at, evidence_state, review_state)"
                     " VALUES (?, 'Alan Chambers', 'leads', 'Exodus', ?, 'located', ?)", (rid, NOW, state))
        conn.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES (?, 'use_s1')", (rid,))
    return rid


def test_rulings_set_states_and_fields_and_one_undo_reverses_the_batch(conn):
    before = _state(conn, "use_s1")
    with conn:
        run = researcher.start_run(conn, "weekly sample", week=1)
        researcher.rule(conn, run, "usage", "use_s1", "edit", reason="The speaker is Alan Chambers.",
                        fields={"speaker": "Alan Chambers"})
        researcher.rule(conn, run, "usage", "use_s2", "dispute", reason="Not right as it stands.",
                        note={"correction": "a field the archive does not have"})
    assert _state(conn, "use_s1") == {"speaker": "Alan Chambers", "review_state": "confirmed",
                                      "evidence_state": "researcher_verified"}
    assert _state(conn, "use_s2")["review_state"] == "disputed"
    d = conn.execute("SELECT * FROM decision WHERE target_id = 'use_s1' AND action = 'edit'").fetchone()
    assert d["actor_kind"] == "researcher" and d["actor_id"] == "sergio" and d["run_id"] == run
    assert reconcile.settled(conn, "usage", "use_s1")          # the software leaves it alone from now on
    assert researcher.undo_run(conn, run, reason="trial") == 2
    assert _state(conn, "use_s1") == before
    assert researcher.undo_run(conn, run, reason="again") == 0  # nothing left to undo


def test_a_ruling_refuses_fields_a_table_does_not_have_and_an_edit_without_fields(conn):
    with conn:
        run = researcher.start_run(conn, "weekly sample", week=1)
    with pytest.raises(researcher.ResearcherError):
        researcher.rule(conn, run, "usage", "use_s1", "edit", reason="x", fields={"quote": "other words"})
    with pytest.raises(researcher.ResearcherError):
        researcher.rule(conn, run, "usage", "use_s1", "edit", reason="x")


# --------------------------------------------------------------------------- one action, one transaction

def test_confirm_is_one_committed_decision_and_undo_restores_the_previous_state(conn):
    before = _usage(conn, "use_s1")
    did = researcher.confirm(conn, "usage", "use_s1", reason="Right as recorded.")
    assert not conn.in_transaction                               # committed by the action itself
    after = _usage(conn, "use_s1")
    assert (after["review_state"], after["evidence_state"]) == ("confirmed", "researcher_verified")
    d = _decision(conn, did)
    assert (d["actor_kind"], d["actor_id"], d["action"], d["target_table"]) == ("researcher", "sergio", "confirm", "usage")
    assert d["previous_state"] == {"review_state": before["review_state"], "evidence_state": before["evidence_state"]}
    assert d["new_state"] == {"review_state": "confirmed", "evidence_state": "researcher_verified"}

    undo = researcher.undo_decision(conn, did, reason="Pressed by mistake.")
    assert _usage(conn, "use_s1") == before                      # every column as it was
    u = _decision(conn, undo)
    assert (u["action"], u["actor_kind"], u["reverts_decision_id"]) == ("undo", "researcher", did)
    assert u["previous_state"] == d["new_state"] and u["new_state"] == d["previous_state"]
    assert researcher.undone(conn, did)
    with pytest.raises(researcher.ResearcherError, match="already undone"):
        researcher.undo_decision(conn, did, reason="twice")
    with pytest.raises(researcher.ResearcherError, match="decide again"):
        researcher.undo_decision(conn, undo, reason="an undo is not undone")


def test_reject_a_relation_and_undo_it(conn):
    rid = _relation(conn)
    did = researcher.reject(conn, "relation", rid, reason="The text does not say he leads it.")
    row = conn.execute("SELECT review_state, evidence_state FROM relation WHERE id = ?", (rid,)).fetchone()
    assert tuple(row) == ("rejected", "researcher_verified")
    researcher.undo_decision(conn, did, reason="He does lead it.")
    row = conn.execute("SELECT review_state, evidence_state FROM relation WHERE id = ?", (rid,)).fetchone()
    assert tuple(row) == ("proposed", "located")


def test_edit_sets_the_fields_checks_their_values_and_undo_restores_them(conn):
    before = _usage(conn, "use_s2")
    did = researcher.edit(conn, "usage", "use_s2", {"speaker": " Alan Chambers ", "stance": "endorses"},
                          reason="He prays to be healed: in favour.")
    after = _usage(conn, "use_s2")
    assert (after["speaker"], after["stance"], after["review_state"]) == ("Alan Chambers", "endorses", "confirmed")
    assert _decision(conn, did)["previous_state"]["stance"] == before["stance"]
    researcher.undo_decision(conn, did, reason="trial")
    assert _usage(conn, "use_s2") == before
    with pytest.raises(researcher.ResearcherError, match="stance"):
        researcher.edit(conn, "usage", "use_s2", {"stance": "in favour"}, reason="x")
    with pytest.raises(researcher.ResearcherError, match="quote"):
        researcher.edit(conn, "usage", "use_s2", {"quote": "other words"}, reason="x")
    with pytest.raises(researcher.ResearcherError, match="no usage"):
        researcher.edit(conn, "usage", "use_nothing", {"speaker": "x"}, reason="x")
    with pytest.raises(researcher.ResearcherError, match="reason"):
        researcher.confirm(conn, "usage", "use_s2", reason="  ")
    assert _usage(conn, "use_s2") == before                      # a refused action changes nothing
    assert not conn.in_transaction


def test_edit_without_a_ruling_and_source_fields(conn):
    did = researcher.edit(conn, "usage", "use_s3", {"speaker": "Example Org"}, reason="The site speaks.",
                          rule_on_record=False)
    assert _state(conn, "use_s3") == {"speaker": "Example Org", "review_state": "proposed", "evidence_state": "located"}
    title = conn.execute("SELECT title FROM source WHERE id = ?", (SID,)).fetchone()[0]
    sdid = researcher.edit(conn, "source", SID, {"title": "The real title"}, reason="Title from the PDF.")
    assert conn.execute("SELECT title FROM source WHERE id = ?", (SID,)).fetchone()[0] == "The real title"
    with pytest.raises(researcher.ResearcherError):
        researcher.confirm(conn, "source", SID, reason="a source has no review state")
    researcher.undo_decision(conn, sdid, reason="trial")
    researcher.undo_decision(conn, did, reason="trial")
    assert conn.execute("SELECT title FROM source WHERE id = ?", (SID,)).fetchone()[0] == title
    assert _state(conn, "use_s3")["speaker"] == "example.org"


def test_the_researcher_can_set_every_column_a_reviewer_can():
    for table, columns in review._SETTABLE.items():
        assert columns <= researcher.EDITABLE[table], table


def test_undo_refuses_when_a_later_decision_changed_the_record_until_that_one_is_undone(conn):
    first = researcher.confirm(conn, "usage", "use_s1", reason="Right.")
    later = researcher.edit(conn, "usage", "use_s1", {"stance": "reports"}, reason="Second thoughts.")
    first_reject = researcher.reject(conn, "usage", "use_s4", reason="Not a statement.")
    with pytest.raises(researcher.ResearcherError, match="changed since"):
        researcher.undo_decision(conn, first, reason="x")       # would wipe out the later edit
    researcher.undo_decision(conn, later, reason="back")
    researcher.undo_decision(conn, first, reason="back")
    researcher.undo_decision(conn, first_reject, reason="back")
    assert _state(conn, "use_s1")["review_state"] == "proposed"


def test_a_model_ruling_can_be_undone_by_the_researcher_and_a_proposal_cannot(conn):
    from archive.db import record_decision
    with conn:
        conn.execute("INSERT INTO run(id, role, model, inputs, started_at) VALUES ('run_rev', 'audit', 'claude', '{}', ?)",
                     (NOW,))
        conn.execute("UPDATE usage SET review_state = 'rejected' WHERE id = 'use_s3'")
        ruling = record_decision(conn, actor_kind="model", actor_id="claude-reviewer", run_id="run_rev", action="reject",
                                 target_table="usage", target_id="use_s3", reason="Not a statement.",
                                 previous_state={"review_state": "proposed"}, new_state={"review_state": "rejected"})["id"]
        proposal = record_decision(conn, actor_kind="model", actor_id="reader-a", run_id="run_rev", action="propose",
                                   target_table="usage", target_id="use_s4", reason="Read.")["id"]
    researcher.undo_decision(conn, ruling, reason="The reviewer was wrong.")
    assert _state(conn, "use_s3")["review_state"] == "proposed"
    with pytest.raises(researcher.ResearcherError, match="nothing to set back"):
        researcher.undo_decision(conn, proposal, reason="x")
    with pytest.raises(researcher.ResearcherError, match="no decision"):
        researcher.undo_decision(conn, "dec_nothing", reason="x")


# --------------------------------------------------------------------------- files and speaker lists

PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def test_attach_a_file_to_a_source_and_undo_it(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path / "data"))
    with conn:
        conn.execute("INSERT INTO source_target(id, source_id, route, url, created_at) VALUES ('tgt_1', ?, 'live_fetch',"
                     " 'https://example.org/a', ?)", (SID, NOW))
    copy = tmp_path / "my copy.pdf"
    copy.write_bytes(PDF)
    did = researcher.attach_file(conn, SID, copy, reason="My copy of the report.")
    d = _decision(conn, did)
    assert (d["actor_kind"], d["action"], d["target_table"]) == ("researcher", "attach", "source_version")
    version = dict(conn.execute("SELECT * FROM source_version WHERE id = ?", (d["target_id"],)).fetchone())
    assert version["source_id"] == SID and version["acquisition_route"] == "manual_upload"
    assert "researcher_copy" in json.loads(version["quality_flags"])
    assert (tmp_path / "data" / version["path"]).read_bytes() == PDF
    attempt = conn.execute("SELECT route, outcome, version_id FROM fetch_attempt WHERE target_id = 'tgt_1'").fetchone()
    assert tuple(attempt) == ("local_file", "stored", version["id"])
    with pytest.raises(researcher.ResearcherError, match="already"):
        researcher.attach_file(conn, SID, copy, reason="twice")
    text = tmp_path / "notes.txt"
    text.write_text("not a pdf")
    with pytest.raises(researcher.ResearcherError, match="PDF or Word"):
        researcher.attach_file(conn, SID, text, reason="x")

    researcher.undo_decision(conn, did, reason="Wrong source.")
    assert conn.execute("SELECT COUNT(*) FROM source_version WHERE id = ?", (version["id"],)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM fetch_attempt WHERE target_id = 'tgt_1'").fetchone()[0] == 0
    assert (tmp_path / "data" / version["path"]).exists()      # content-addressed files are kept


def test_an_attached_file_with_text_cut_from_it_is_not_detached(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path / "data"))
    copy = tmp_path / "copy.pdf"
    copy.write_bytes(PDF)
    did = researcher.attach_file(conn, SID, copy, reason="My copy.")   # no target: no fetch attempt
    vid = _decision(conn, did)["target_id"]
    with conn:
        conn.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, created_at)"
                     " VALUES ('p_pdf', ?, 1, 0, 4, 'Text', ?, ?)", (vid, "0" * 64, NOW))
    with pytest.raises(researcher.ResearcherError, match="passages"):
        researcher.undo_decision(conn, did, reason="x")


def test_set_a_speaker_list_and_undo_it(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path / "data"))
    from archive import read
    first = researcher.set_speakers(conn, SID, [{"name": "Anna Host", "role": "host"}, "Ben Guest"],
                                    note="Ben speaks from 12:00.", reason="Named from the video.")
    assert read.speaker_map(SID)["speakers"] == [{"name": "Anna Host", "role": "host"}, {"name": "Ben Guest", "role": ""}]
    d = _decision(conn, first)
    assert (d["actor_kind"], d["action"], d["target_table"], d["target_id"]) == ("researcher", "edit", "source", SID)
    assert d["previous_state"] == {"speaker_list": None}
    second = researcher.set_speakers(conn, SID, [{"name": "Anna Host", "role": "host"}], reason="Ben is not in it.")
    assert [s["name"] for s in read.speaker_map(SID)["speakers"]] == ["Anna Host"]
    with pytest.raises(researcher.ResearcherError, match="changed since"):
        researcher.undo_decision(conn, first, reason="x")
    researcher.undo_decision(conn, second, reason="He is.")
    assert [s["name"] for s in read.speaker_map(SID)["speakers"]] == ["Anna Host", "Ben Guest"]
    assert read.speaker_map(SID)["note"] == "Ben speaks from 12:00."
    researcher.undo_decision(conn, first, reason="No list after all.")
    assert read.speaker_map(SID) is None
    with pytest.raises(researcher.ResearcherError, match="name"):
        researcher.set_speakers(conn, SID, [{"name": " ", "role": "host"}], reason="x")


# --------------------------------------------------------------------------- answers (weekly sample, packets)

def test_what_each_answer_rules(conn):
    one, pair = ["use_s1"], ["use_s1", "use_dup"]
    assert researcher.rulings_for("usage", one, "agree") == [{"id": "use_s1", "action": "confirm"}]
    assert researcher.rulings_for("usage", one, "disagree") == [{"id": "use_s1", "action": "dispute"}]
    assert researcher.rulings_for("relation", ["rel_1"], "disagree") == [{"id": "rel_1", "action": "reject"}]
    assert researcher.rulings_for("usage", one, "correct", fields={"speaker": "X"}) == \
        [{"id": "use_s1", "action": "edit", "fields": {"speaker": "X"}}]
    assert researcher.rulings_for("usage", one, "correct", note="the date is wrong") == \
        [{"id": "use_s1", "action": "dispute", "note": "the date is wrong"}]
    with pytest.raises(researcher.ResearcherError, match="correction"):
        researcher.rulings_for("usage", one, "correct")
    assert [r["action"] for r in researcher.rulings_for("relation", ["r1", "r2"], "b")] == ["reject", "confirm"]
    both = researcher.rulings_for("usage", pair, "both", readings={"A": "m1", "B": "m2"}, primary_model="m2")
    assert both == [{"id": "use_dup", "action": "confirm"},
                    {"id": "use_s1", "action": "merge", "note": {"merged_into": "use_dup"}}]
    with pytest.raises(researcher.ResearcherError, match="A, B, both or neither"):
        researcher.rulings_for("usage", pair, "agree")
    group = researcher.rulings_for("tag", ["t1", "t2", "t3"], "agree", pair=False, except_ids=["t2"])
    assert group == [{"id": "t1", "action": "confirm"}, {"id": "t2", "action": "reject"}, {"id": "t3", "action": "confirm"}]


def test_an_answer_is_recorded_with_the_answer_and_a_changed_answer_undoes_the_first(conn):
    rid = _relation(conn)
    run = researcher.weekly_run(conn, 2)
    assert researcher.weekly_run(conn, 2) == run                 # one run per week
    first = researcher.answer(conn, run, "relation", [rid], "agree", key="week-02#5",
                              reason="Weekly sample, week 2, item 5: agree", note_text="clear")
    assert conn.execute("SELECT review_state FROM relation WHERE id = ?", (rid,)).fetchone()[0] == "confirmed"
    got = researcher.answers(conn, "week-02#")
    assert got["week-02#5"]["verdict"] == "agree" and got["week-02#5"]["note"] == "clear"
    assert got["week-02#5"]["decisions"] == first
    second = researcher.answer(conn, run, "relation", [rid], "disagree", key="week-02#5",
                               reason="Weekly sample, week 2, item 5: disagree")
    assert conn.execute("SELECT review_state FROM relation WHERE id = ?", (rid,)).fetchone()[0] == "rejected"
    assert all(researcher.undone(conn, d) for d in first)
    assert researcher.answers(conn, "week-02#")["week-02#5"]["decisions"] == second
    researcher.clear_answer(conn, "week-02#5", reason="Not sure yet.")
    assert conn.execute("SELECT review_state FROM relation WHERE id = ?", (rid,)).fetchone()[0] == "proposed"
    assert "week-02#5" not in researcher.answers(conn, "week-02#")
    assert researcher.undo_run(conn, run, reason="nothing left") == 0


def test_a_repeated_item_is_answered_without_changing_the_record(conn):
    before = _usage(conn, "use_s1")
    run = researcher.weekly_run(conn, 3)
    ids = researcher.answer(conn, run, "usage", ["use_s1"], "disagree", key="week-03#1", repeat=True,
                            reason="Weekly sample, week 3, item 1 (shown again): disagree")
    assert _usage(conn, "use_s1") == before
    d = _decision(conn, ids[0])
    assert (d["action"], d["actor_kind"], d["previous_state"]) == ("audit", "researcher", None)
    assert d["new_state"]["answer"]["verdict"] == "disagree"
    researcher.clear_answer(conn, "week-03#1", reason="x")      # an answer that changed nothing is undone too
    assert researcher.answers(conn, "week-03#") == {}


def test_a_failed_answer_leaves_no_trace(conn):
    run = researcher.weekly_run(conn, 4)
    count = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
    with pytest.raises(researcher.ResearcherError):
        researcher.answer(conn, run, "usage", ["use_s1", "use_nothing"], "a", key="week-04#2", reason="x")
    assert conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0] == count
    assert _state(conn, "use_s1")["review_state"] == "proposed"
