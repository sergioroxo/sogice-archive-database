"""Undoing a run of a software rule that both changes records and makes new ones (rules citations/v1, names/v1).

``review undo --run`` puts back what each decision's previous state names, which covers edits, merges, splits and
superseded records; a record the run made has no previous state, so it would stay. ``undo`` here does both: newest
first, every decision of the run is reverted with an 'undo' decision (``reverts_decision_id``), records the run made
('propose') are rejected, the rest get their previous values back. A decision already undone is skipped, and so is
a record a person has ruled on since (their ruling stands).
"""
from __future__ import annotations

import json
import sqlite3

from .db import record_decision


def _ruled_by_people_since(conn: sqlite3.Connection, table: str, record_id: str, seq: int) -> bool:
    """A researcher's or reviewer's decision on the record after this one (not undone)."""
    rows = conn.execute("SELECT * FROM decision WHERE target_table = ? AND target_id = ? AND seq > ? ORDER BY seq",
                        (table, record_id, seq)).fetchall()
    reverted = {r["reverts_decision_id"] for r in rows if r["action"] == "undo"}
    return any(r["action"] not in ("undo", "audit") and r["id"] not in reverted and not r["actor_id"].startswith("rule:")
               for r in rows)


def undo(conn: sqlite3.Connection, run_id: str, *, reason: str, actor_id: str = "sergio",
         actor_kind: str = "researcher") -> dict:
    """Reverse every decision of one rule run (newest first). Returns counts. The undo is Sérgio's ruling by
    default; anyone else's (a Claude session's) is a model decision, recorded in the run it reverses."""
    from .review import _set
    conn.row_factory = sqlite3.Row
    counts = {"undone": 0, "kept_ruled": 0}
    with conn:
        rows = conn.execute("SELECT * FROM decision WHERE run_id = ? AND action <> 'undo' ORDER BY seq DESC",
                            (run_id,)).fetchall()
        for d in rows:
            if conn.execute("SELECT 1 FROM decision WHERE reverts_decision_id = ?", (d["id"],)).fetchone():
                continue
            table, record_id = d["target_table"], d["target_id"]
            if _ruled_by_people_since(conn, table, record_id, d["seq"]):
                counts["kept_ruled"] += 1
                continue
            if d["action"] == "propose":
                state = conn.execute(f"SELECT review_state FROM {table} WHERE id = ?", (record_id,)).fetchone()[0]
                current, previous = {"review_state": state}, {"review_state": "rejected"}
                _set(conn, table, record_id, previous)
            else:
                previous = json.loads(d["previous_state"] or "null")
                if not previous:
                    continue
                current = _set(conn, table, record_id, previous)
            record_decision(conn, actor_kind=actor_kind, actor_id=actor_id,
                            run_id=None if actor_kind == "researcher" else run_id, action="undo", target_table=table,
                            target_id=record_id, reason=reason, reverts_decision_id=d["id"], previous_state=current,
                            new_state=previous)
            counts["undone"] += 1
    return counts
