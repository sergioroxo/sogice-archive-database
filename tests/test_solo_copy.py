"""scripts/solo_copy.py: one reader alone, or a pair reconciled with every other reader hidden."""
import dataclasses
import json
import sqlite3
import sys
from pathlib import Path

from archive import db, read, reconcile
from tests.test_read import ROLE, SID, FakeClient, add_source
from tests.test_reconcile import SECOND, TEXT_A, TEXT_B, first_reply, second_reply

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import solo_copy  # noqa: E402

TRIAL = dataclasses.replace(ROLE, name="trial_x", model="trial-model:3b")


def three_readers(tmp_path):
    path = tmp_path / "base.db"
    conn = db.connect(path)
    db.init_db(conn)
    with conn:
        add_source(conn, "https://example.org/exodus", [TEXT_A, TEXT_B])
    read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID])
    read.read_sources(conn, FakeClient([second_reply()]), SECOND, [SID])
    reconcile.reconcile(conn, [SID], primary_model=ROLE.model, models=[ROLE.model, SECOND.model])
    read.read_sources(conn, FakeClient([first_reply()]), TRIAL, [SID])
    conn.commit()
    conn.close()
    return path


def states(path, model):
    conn = sqlite3.connect(path)
    rows = conn.execute("SELECT u.review_state FROM usage u JOIN run r ON r.id = u.run_id WHERE r.model = ?", (model,))
    out = {r[0] for r in rows}
    conn.close()
    return out


def test_solo_keeps_one_reader(tmp_path):
    base = three_readers(tmp_path)
    out = tmp_path / "solo.db"
    assert solo_copy.main(["--db", str(base), "--model", TRIAL.model, "--prompt", read.DEFAULT_PROMPT,
                           "--out", str(out)]) == 0
    assert states(out, TRIAL.model) == {"proposed"}
    assert states(out, ROLE.model) == states(out, SECOND.model) == {"rejected"}


def test_pair_reconciles_the_two_and_hides_the_rest(tmp_path):
    base = three_readers(tmp_path)
    out = tmp_path / "pair.db"
    assert solo_copy.main(["--db", str(base), "--model", TRIAL.model, "--with", SECOND.model,
                           "--prompt", read.DEFAULT_PROMPT, "--rules", "--out", str(out)]) == 0
    assert states(out, ROLE.model) == {"rejected"}
    assert "rejected" not in states(out, TRIAL.model) | states(out, SECOND.model)
    conn = sqlite3.connect(out)
    conn.row_factory = sqlite3.Row
    readers = [json.loads(r["readers"]) for r in conn.execute(
        "SELECT a.readers FROM assessment a JOIN usage u ON u.id = a.target_id JOIN run r ON r.id = u.run_id"
        " WHERE a.current = 1 AND a.target_table = 'usage' AND r.model = ? AND u.quote LIKE 'We are closing%'",
        (TRIAL.model,))]
    assert readers and {m["model"] for m in readers[0]} == {TRIAL.model, SECOND.model}
    assert db.verify_decision_chain(conn).ok
    conn.close()
    assert states(base, TRIAL.model) == {"proposed"}   # the base copy is untouched


def test_refuses_to_overwrite_the_source(tmp_path):
    base = three_readers(tmp_path)
    assert solo_copy.main(["--db", str(base), "--model", ROLE.model, "--prompt", "p", "--out", str(base)]) == 2
