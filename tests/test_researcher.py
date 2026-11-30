"""archive/researcher.py: the researcher's rulings, each a decision in his name, a batch undone in one step."""
import pytest

from archive import reconcile, researcher
from tests.test_tag import conn  # noqa: F401


def _state(conn, uid):
    return dict(conn.execute("SELECT speaker, review_state, evidence_state FROM usage WHERE id = ?", (uid,)).fetchone())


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
