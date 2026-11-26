"""The researcher's actions on records (S7 step 1): each one transaction with a decision in his name.

Sérgio's rulings are researcher decisions (``actor_kind = 'researcher'``): they set the record's states
(and, for a correction, its fields), carry the previous values, and are never changed by the software
afterwards (``reconcile``, the rules and the comparisons skip a record a person has ruled on). A batch of
rulings (a weekly sample) is one run, so ``undo_run`` reverses it in one step.

- ``confirm``: the record is right: ``confirmed`` and, where the table has it, ``researcher_verified``;
- ``edit``: the record is right once corrected: the corrected fields, then as ``confirm``;
- ``reject``: the record is wrong (``rejected``; checked by him, so ``researcher_verified`` too);
- ``dispute``: the record is not right as it stands and waits (``disputed``; not published), for example
  when the correction needs a field the archive does not have yet;
- ``merge``: the record says the same as another he confirmed (two readers' copies of one statement): it is
  folded into it (``superseded``), so nothing is counted twice.

The interface (``python -m archive serve``, S7 step 2) will call these same functions.
"""
from __future__ import annotations

import json
import sqlite3
import uuid

from .db import canonical_json, record_decision, utc_now

ACTOR = "sergio"
EDITABLE = {
    "usage": {"speaker", "quoted_party", "intermediary", "attribution_mode", "stance", "ban_position"},
    "relation": {"type", "subject_label", "object_label", "subject_entity_id", "object_entity_id", "attribution",
                 "resolution_status"},
    "definition": {"term", "concept_id", "entity_id", "kind", "refers_to", "referent_concept_id"},
}
STATES = {"usage": ("review_state", "evidence_state"), "relation": ("review_state", "evidence_state"),
          "definition": ("review_state",)}
ACTIONS = {"confirm": "confirmed", "edit": "confirmed", "reject": "rejected", "dispute": "disputed",
           "merge": "superseded"}


class ResearcherError(ValueError):
    pass


def start_run(conn: sqlite3.Connection, job: str, **inputs) -> str:
    """A run that groups a batch of rulings (the caller commits)."""
    run_id = f"run_{uuid.uuid4().hex}"
    conn.execute("INSERT INTO run(id, role, inputs, started_at, outcome, finished_at) VALUES (?, 'other', ?, ?, 'succeeded', ?)",
                 (run_id, canonical_json({"job": job, "actor": ACTOR, **inputs}), utc_now(), utc_now()))
    return run_id


def _set(conn: sqlite3.Connection, table: str, record_id: str, values: dict) -> dict:
    allowed = EDITABLE[table] | set(STATES[table])
    unknown = set(values) - allowed
    if unknown:
        raise ResearcherError(f"{table} has no settable field {', '.join(sorted(unknown))}")
    row = conn.execute(f"SELECT {', '.join(values)} FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise ResearcherError(f"no {table} {record_id}")
    before = dict(zip(values, row))
    conn.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", [*values.values(), record_id])
    if table == "usage" and "review_state" in values:   # claims follow their statement
        conn.execute("UPDATE claim SET review_state = ? WHERE id IN (SELECT claim_id FROM claim_usage WHERE usage_id = ?)",
                     (values["review_state"], record_id))
    return before


def rule(conn: sqlite3.Connection, run_id: str, table: str, record_id: str, action: str, *, reason: str,
         fields: dict | None = None, note: dict | None = None, actor_id: str = ACTOR) -> str:
    """One ruling (the caller commits): sets the states for ``action``, and ``fields`` for an edit or a
    dispute; ``note`` goes into the decision only (a correction the archive cannot hold yet)."""
    if action not in ACTIONS:
        raise ResearcherError(f"unknown action {action!r}")
    if table not in STATES:
        raise ResearcherError(f"cannot rule on {table}")
    fields = dict(fields or {})
    if action == "edit" and not fields:
        raise ResearcherError("an edit needs the corrected fields")
    values = {**fields, "review_state": ACTIONS[action]}
    if "evidence_state" in STATES[table] and action in ("confirm", "edit", "reject"):
        values["evidence_state"] = "researcher_verified"
    before = _set(conn, table, record_id, values)
    return record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action=action,
                           target_table=table, target_id=record_id, reason=reason, previous_state=before,
                           new_state={**values, **({"note": note} if note else {})})["id"]


def undo_run(conn: sqlite3.Connection, run_id: str, *, reason: str, actor_id: str = ACTOR) -> int:
    """Reverse every ruling of one run, newest first (the function commits); returns how many."""
    undone = 0
    with conn:
        for d in conn.execute("SELECT * FROM decision WHERE run_id = ? AND action <> 'undo' ORDER BY seq DESC",
                              (run_id,)).fetchall():
            if conn.execute("SELECT 1 FROM decision WHERE reverts_decision_id = ?", (d["id"],)).fetchone():
                continue
            previous = json.loads(d["previous_state"] or "{}")
            current = _set(conn, d["target_table"], d["target_id"], previous) if previous else None
            record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action="undo",
                            target_table=d["target_table"], target_id=d["target_id"], reason=reason,
                            reverts_decision_id=d["id"], previous_state=current, new_state=previous)
            undone += 1
    return undone
