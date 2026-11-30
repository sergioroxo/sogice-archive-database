"""The stance pass (D1, 19 Nov 2026): two models answer position and ban; rule stance/v1 sets what both turn."""
import json

from archive import review, stance
from archive.config import RoleConfig
from tests.test_tag import NOW, SID, FakeClient, conn  # noqa: F401

A = RoleConfig(name="stance", model="stance-a", temperature=0, extra={"num_predict": 512, "keep_alive": "1m"})
B = RoleConfig(name="stance", model="stance-b", temperature=0, extra={"num_predict": 512})
REVIEWER = "reviewer-model:x"


def _reply(**answers):
    return {"statements": {sid: {"position": p, "ban": b} for sid, (p, b) in answers.items()}}


def _stances(conn):
    return dict(conn.execute("SELECT id, stance FROM usage WHERE id IN ('use_s1', 'use_s2', 'use_s3', 'use_s4')"))


def _setup(conn):
    """s1 criticizes, s2 not_applicable, s3 reports (never replaced), s4 endorses; each with an assessment."""
    with conn:
        conn.execute("UPDATE usage SET stance = 'not_applicable' WHERE id = 'use_s2'")
        conn.execute("UPDATE usage SET stance = 'endorses' WHERE id = 'use_s4'")
        for uid in ("use_s1", "use_s2", "use_s3", "use_s4"):
            conn.execute("INSERT INTO assessment(id, run_id, source_id, target_table, target_id, confidence, readers,"
                         " proposed_by, current, created_at) VALUES (?, 'run_read_a', ?, 'usage', ?,"
                         " 'two_readers_agree', '[]', '[]', 1, ?)", (f"asm_{uid}", SID, uid, NOW))


def _answer_both(conn):
    # S1: both turn criticizes to endorses (A: for; B: opposes a ban) -> the rule sets it
    # S2: only A turns not_applicable to criticizes -> kept, not queued (the readers gave no side)
    # S3: reports is never replaced
    # S4: A contradicts itself (for, supports: no direction); B turns endorses to criticizes -> stance check
    a = _reply(S1=("for", "none"), S2=("against", "none"), S3=("for", "none"), S4=("for", "supports"))
    b = _reply(S1=("neither", "opposes"), S2=("neither", "none"), S3=("for", "none"), S4=("against", "none"))
    first = stance.answer_sources(conn, FakeClient([a]), A, [SID], primary_model="reader-a")
    second = stance.answer_sources(conn, FakeClient([b]), B, [SID], primary_model="reader-a")
    return first, second


def test_direction_reads_the_two_answers_and_only_some_stances_are_replaced():
    assert stance.direction("for", "none") == "endorses" and stance.direction("against", "none") == "criticizes"
    assert stance.direction("neither", "supports") == "criticizes" and stance.direction("neither", "opposes") == "endorses"
    assert stance.direction("for", "supports") is None and stance.direction("against", "opposes") is None
    assert stance.direction("neither", "none") is None and stance.direction(None, "none") is None
    assert stance.turns("endorses", "criticizes") and stance.turns("criticizes", "not_applicable")
    assert not stance.turns("endorses", "describes") and not stance.turns("endorses", "mixed")
    assert not stance.turns(None, "criticizes") and not stance.turns("endorses", "endorses")


def test_each_answer_is_an_audit_and_the_model_never_sees_the_readers_stance(conn):
    _setup(conn)
    client = FakeClient([_reply(S1=("for", "none"), S2=("neither", "none"), S3=("for", "none"), S4=("for", "supports"))])
    result = stance.answer_sources(conn, client, A, [SID], primary_model="reader-a")
    assert result["counts"] == {"answer:fail": 1, "answer:pass": 2, "answer:uncertain": 1, "sources": 1}
    sent = client.calls[0]["messages"][1]["content"]
    assert "speaker: Alan Chambers" in sent and "stance" not in sent and "criticizes" not in sent
    assert client.calls[0]["messages"][0]["content"].startswith("You answer two questions")   # prompts/stance-v1.md
    assert client.unloaded == ["stance-a"]
    rows = {r[0]: (r[1], json.loads(r[2])) for r in conn.execute(
        "SELECT target_id, audit_verdict, new_state FROM decision WHERE action = 'audit' AND target_table = 'usage'")}
    assert rows["use_s1"] == ("fail", {"position": "for", "ban": "none", "direction": "endorses"})
    assert rows["use_s3"][0] == "pass" and rows["use_s4"] == ("uncertain", {"position": "for", "ban": "supports",
                                                                            "direction": None})
    assert _stances(conn)["use_s1"] == "criticizes"                     # an answer alone changes nothing
    again = stance.answer_sources(conn, FakeClient([]), A, [SID], primary_model="reader-a")
    assert again["counts"] == {"already_answered": 4} and again["calls"] == 0


def test_the_rule_sets_only_what_both_models_turn_the_same_way_and_can_be_undone(conn):
    _setup(conn)
    _answer_both(conn)
    result = stance.apply_rule(conn, [SID], models=["stance-a", "stance-b"], primary_model="reader-a")
    assert result["counts"] == {"kept": 1, "kept_one_model_on_neutral": 1, "set": 1, "to_review": 1}
    assert _stances(conn) == {"use_s1": "endorses", "use_s2": "not_applicable", "use_s3": "reports",
                              "use_s4": "endorses"}
    edit = conn.execute("SELECT actor_id, previous_state, new_state FROM decision WHERE action = 'edit'").fetchone()
    assert edit[0] == "rule:stance/v1" and json.loads(edit[1]) == {"stance": "criticizes"}
    assert stance.apply_rule(conn, [SID], models=["stance-a", "stance-b"],
                             primary_model="reader-a")["counts"].get("set", 0) == 0     # idempotent
    assert review.undo(conn, result["run_id"], reason="test") == 1
    assert _stances(conn)["use_s1"] == "criticizes"


def test_what_only_one_model_turns_goes_to_review_as_a_stance_check(conn, tmp_path):
    _setup(conn)
    _answer_both(conn)
    stance.apply_rule(conn, [SID], models=["stance-a", "stance-b"], primary_model="reader-a")
    assert stance.to_review(["criticizes", None], "endorses") and not stance.to_review(["criticizes", None], "not_applicable")
    assert stance.to_review(["criticizes", "endorses"], "not_applicable")       # opposite ways: reviewed
    queue = tmp_path / "review"
    written = review.prepare(conn, base=queue)["written"]
    assert written == {"stance_check": 1}
    key = json.loads(next((queue / "keys").glob("*.json")).read_text())
    assert key["labels"]["A"]["id"] == "use_s4"
    text = next((queue / "open").glob("*.md")).read_text()
    assert "## What the stance pass says" in text and "stance model 1:" in text and "stance model 2:" in text
    assert "stance-a" not in text and "stance-b" not in text            # blind
    assert "recorded stance is in doubt" in text
    (queue / "verdicts" / f"{key['issue']}.json").write_text(json.dumps(
        {"issue": key["issue"], "verdict": "neither", "correct": {"stance": "criticizes"},
         "quote": "The group used SSA coaching.", "confidence": "high", "reason": "The site reports it critically."}))
    assert review.apply(conn, reviewer=REVIEWER, base=queue)["problems"] == []
    assert _stances(conn)["use_s4"] == "criticizes"
    assert review.prepare(conn, base=queue)["written"] == {}
    assert list((queue / "open").glob("*.md")) == []
