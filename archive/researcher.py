"""The researcher's actions on records (S7 step 1): each one transaction with a decision in his name.

Sérgio's rulings are researcher decisions (``actor_kind = 'researcher'``): they set the record's states
(and, for a correction, its fields), carry the previous values, and are never changed by the software
afterwards (``reconcile``, the rules and the comparisons skip a record a person has ruled on). A batch of
rulings (a weekly sample) is one run, so ``undo_run`` reverses it in one step.

Rulings (``rule``, inside the caller's transaction):

- ``confirm``: the record is right: ``confirmed`` and, where the table has it, ``researcher_verified``;
- ``edit``: the record is right once corrected: the corrected fields, then as ``confirm``;
- ``reject``: the record is wrong (``rejected``; checked by him, so ``researcher_verified`` too);
- ``dispute``: the record is not right as it stands and waits (``disputed``; not published), for example
  when the correction needs a field the archive does not have yet;
- ``merge``: the record says the same as another he confirmed (two readers' copies of one statement): it is
  folded into it (``superseded``), so nothing is counted twice.

Actions (each its own short transaction, ``BEGIN IMMEDIATE`` … commit, so a model job writing at the same
time waits a moment rather than interleaving; the interface, ``python -m archive serve``, calls these):

- ``confirm``, ``reject``, ``dispute``, ``edit`` (a field: ``EDITABLE`` lists what can be set; with
  ``rule_on_record=False`` a correction that does not rule on the record, and a source's title, publisher,
  author or published date; his answers on the dates screen are ``printed.settle``);
- ``undo_decision``: one decision set back, his own or a model's, as a new ``undo`` decision. Refused when
  the record has changed since (a later decision, or a value that is no longer the one it set): undo the
  later one first. A decision that recorded no earlier state (a reader's proposal) has nothing to set back;
- ``attach_file``: a PDF or Word copy of his stored as a version of a source (``manual_upload``, flagged
  ``researcher_copy``); undone while no text has been cut from it;
- ``set_speakers``: who speaks in a recording without speaker labels (``data/speakers/<source>.json``, read
  by the readers' header; ``archive speakers`` writes the same file);
- ``answer`` / ``clear_answer``: his answer to a weekly-sample item or a "for the researcher" packet, the
  rulings it makes (``rulings_for``) each carrying the answer; answering again undoes the earlier answer;
- ``confirm_page``: a page of a vision copy left untranscribed (rule transcribe-pages/v2) settled from one of
  its copies or typed from the scan; the copy is stored again and indexed, and the source waits to be read
  again (``archive transcribe --read-again``). Undone with ``undo_decision`` like any vision copy.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

from . import paths
from .atomic_io import atomic_write_json
from .db import canonical_json, record_decision, utc_now
from .read import ATTRIBUTIONS, STANCES, keeper, speaker_map_path
from .relationship_vocabulary import RELATIONSHIP_TYPES
from .tag import EXCERPT_KINDS

ACTOR = "sergio"
EDITABLE = {
    "usage": {"speaker", "quoted_party", "intermediary", "attribution_mode", "stance", "ban_position"},
    "relation": {"type", "subject_label", "object_label", "subject_entity_id", "object_entity_id",
                 "subject_concept_id", "object_concept_id", "attribution", "resolution_status"},
    "definition": {"term", "concept_id", "entity_id", "kind", "refers_to", "referent_concept_id"},
    "tag": {"mode", "concept_id"},
    "asset": {"kind", "label", "speaker"},
    "source": {"title", "publisher", "author", "published_date", "published_date_certainty"},
}
STATES = {"usage": ("review_state", "evidence_state"), "relation": ("review_state", "evidence_state"),
          "definition": ("review_state",), "tag": ("review_state",), "asset": ("review_state",), "source": ()}
ACTIONS = {"confirm": "confirmed", "edit": "confirmed", "reject": "rejected", "dispute": "disputed",
           "merge": "superseded"}
CHOICES = {   # fields with a closed list of values (None: the field may be emptied)
    ("usage", "stance"): STANCES,
    ("usage", "attribution_mode"): ATTRIBUTIONS,
    ("usage", "ban_position"): ("supports", "opposes", "none", None),
    ("relation", "type"): RELATIONSHIP_TYPES,
    ("relation", "resolution_status"): ("unresolved", "subject_resolved", "object_resolved", "resolved", "ambiguous"),
    ("definition", "kind"): ("defines", "names", None),
    ("tag", "mode"): ("is", "uses", "describes"),
    ("asset", "kind"): (*EXCERPT_KINDS, "new_term"),
    ("source", "published_date_certainty"): ("exact", "approximate", "inferred", "unknown", None),
}
REQUIRED = {("relation", "subject_label"), ("relation", "object_label"), ("definition", "term"),
            ("tag", "concept_id")}
SPEAKERS = "speaker_list"         # the state key of a speaker list (a file, not a column)
ATTACHED = "attached"             # the state key of an attached file (a version row)
PAIR_VERDICTS = ("a", "b", "both", "neither")
ONE_VERDICTS = ("agree", "disagree", "correct")


class ResearcherError(ValueError):
    pass


@contextmanager
def transaction(conn: sqlite3.Connection):
    """One short write transaction, taken at once (``BEGIN IMMEDIATE``), committed at the end or rolled back
    on any error; inside a transaction the caller already holds, it joins it and the caller commits."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if own:
            conn.rollback()
        raise
    if own:
        conn.commit()


def start_run(conn: sqlite3.Connection, job: str, **inputs) -> str:
    """A run that groups a batch of rulings (the caller commits)."""
    run_id = f"run_{uuid.uuid4().hex}"
    conn.execute("INSERT INTO run(id, role, inputs, started_at, outcome, finished_at) VALUES (?, 'other', ?, ?, 'succeeded', ?)",
                 (run_id, canonical_json({"job": job, "actor": ACTOR, **inputs}), utc_now(), utc_now()))
    return run_id


def _clean(table: str, values: dict) -> dict:
    """The values checked against the table's settable fields and closed lists (text trimmed, '' → NULL)."""
    if table not in EDITABLE:
        raise ResearcherError(f"cannot set fields of {table}")
    allowed = EDITABLE[table] | set(STATES[table])
    unknown = set(values) - allowed
    if unknown:
        raise ResearcherError(f"{table} has no settable field {', '.join(sorted(unknown))}")
    out = {}
    for name, value in values.items():
        if isinstance(value, str):
            value = value.strip() or None
        choices = CHOICES.get((table, name))
        if choices is not None and value not in choices:
            raise ResearcherError(f"{name} must be one of {', '.join(c for c in choices if c)}, not {value!r}")
        if value is None and (table, name) in REQUIRED:
            raise ResearcherError(f"{name} cannot be empty")
        out[name] = value
    return out


def _set(conn: sqlite3.Connection, table: str, record_id: str, values: dict) -> dict:
    allowed = EDITABLE.get(table, set()) | set(STATES.get(table, ()))
    unknown = set(values) - allowed
    if table not in EDITABLE or unknown:
        raise ResearcherError(f"{table} has no settable field {', '.join(sorted(unknown or values))}")
    row = conn.execute(f"SELECT {', '.join(values)} FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise ResearcherError(f"no {table} {record_id}")
    before = dict(zip(values, row))
    conn.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?", [*values.values(), record_id])
    if table == "usage" and "review_state" in values:   # claims follow their statement
        conn.execute("UPDATE claim SET review_state = ? WHERE id IN (SELECT claim_id FROM claim_usage WHERE usage_id = ?)",
                     (values["review_state"], record_id))
    return before


def _reason(reason: str) -> str:
    if not (reason or "").strip():
        raise ResearcherError("a reason is required")
    return reason.strip()


def rule(conn: sqlite3.Connection, run_id: str | None, table: str, record_id: str, action: str, *, reason: str,
         fields: dict | None = None, note=None, answer: dict | None = None, actor_id: str = ACTOR) -> str:
    """One ruling (the caller commits): sets the states for ``action``, and ``fields`` for an edit or a
    dispute; ``note`` goes into the decision only (a correction the archive cannot hold yet), and so does
    ``answer`` (the answer in the interface that made this ruling)."""
    reason = _reason(reason)
    if action not in ACTIONS:
        raise ResearcherError(f"unknown action {action!r}")
    if not STATES.get(table):
        raise ResearcherError(f"cannot rule on {table}")
    fields = _clean(table, dict(fields or {}))
    if action == "edit" and not fields:
        raise ResearcherError("an edit needs the corrected fields")
    values = {**fields, "review_state": ACTIONS[action]}
    if "evidence_state" in STATES[table] and action in ("confirm", "edit", "reject"):
        values["evidence_state"] = "researcher_verified"
    before = _set(conn, table, record_id, values)
    extra = {**({"note": note} if note else {}), **({"answer": answer} if answer else {})}
    return record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action=action,
                           target_table=table, target_id=record_id, reason=reason, previous_state=before,
                           new_state={**values, **extra})["id"]


# --------------------------------------------------------------------------- single actions

def confirm(conn: sqlite3.Connection, table: str, record_id: str, *, reason: str, note=None,
            run_id: str | None = None, actor_id: str = ACTOR) -> str:
    """The record is right (one transaction); returns the decision id."""
    with transaction(conn):
        return rule(conn, run_id, table, record_id, "confirm", reason=reason, note=note, actor_id=actor_id)


def reject(conn: sqlite3.Connection, table: str, record_id: str, *, reason: str, note=None,
           run_id: str | None = None, actor_id: str = ACTOR) -> str:
    """The record is wrong (one transaction); returns the decision id."""
    with transaction(conn):
        return rule(conn, run_id, table, record_id, "reject", reason=reason, note=note, actor_id=actor_id)


def dispute(conn: sqlite3.Connection, table: str, record_id: str, *, reason: str, note=None,
            fields: dict | None = None, run_id: str | None = None, actor_id: str = ACTOR) -> str:
    """Not right as it stands; it waits, unpublished (one transaction)."""
    with transaction(conn):
        return rule(conn, run_id, table, record_id, "dispute", reason=reason, fields=fields, note=note,
                    actor_id=actor_id)


def edit(conn: sqlite3.Connection, table: str, record_id: str, fields: dict, *, reason: str, note=None,
         rule_on_record: bool = True, run_id: str | None = None, actor_id: str = ACTOR) -> str:
    """Correct fields (one transaction). On a record with a review state the correction is also a ruling
    (right once corrected: ``confirmed``); with ``rule_on_record=False``, or on a source, only the fields
    change."""
    with transaction(conn):
        if STATES.get(table) and rule_on_record:
            return rule(conn, run_id, table, record_id, "edit", reason=reason, fields=fields, note=note,
                        actor_id=actor_id)
        values = _clean(table, dict(fields or {}))
        if not values or set(values) & set(STATES[table]):
            raise ResearcherError("an edit needs the corrected fields (states are set by a ruling)")
        before = _set(conn, table, record_id, values)
        return record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action="edit",
                               target_table=table, target_id=record_id, reason=_reason(reason),
                               previous_state=before, new_state={**values, **({"note": note} if note else {})})["id"]


# --------------------------------------------------------------------------- undo

def undone(conn: sqlite3.Connection, decision_id: str) -> bool:
    return conn.execute("SELECT 1 FROM decision WHERE reverts_decision_id = ? LIMIT 1", (decision_id,)).fetchone() is not None


def _loads(text: str | None):
    return json.loads(text) if text else None


def _later(conn: sqlite3.Connection, d: sqlite3.Row, keys: set) -> list[str]:
    """Later decisions on the same record, still standing, that set any of these keys."""
    out = []
    for later in conn.execute("SELECT id, new_state FROM decision WHERE target_table = ? AND target_id = ? AND seq > ?"
                              " AND action <> 'undo' ORDER BY seq", (d["target_table"], d["target_id"], d["seq"])):
        if keys & set(_loads(later["new_state"]) or {}) and not undone(conn, later["id"]):
            out.append(later["id"])
    return out


def _revert(conn: sqlite3.Connection, d: sqlite3.Row, *, reason: str, actor_id: str, run_id: str | None) -> str:
    """Set one decision back (inside the caller's transaction); returns the undo decision's id."""
    if d["action"] == "undo":
        raise ResearcherError("an undo is not undone: decide again instead")
    if undone(conn, d["id"]):
        raise ResearcherError(f"decision {d['id']} is already undone")
    previous, new = _loads(d["previous_state"]), _loads(d["new_state"]) or {}
    table, target = d["target_table"], d["target_id"]
    if d["action"] == "attach" and table == "source_version":
        current, restored = _detach(conn, target, new), {ATTACHED: False}
    elif previous and SPEAKERS in previous:
        if _later(conn, d, {SPEAKERS}) or _speaker_state(target) != new.get(SPEAKERS):
            raise ResearcherError("the speaker list has changed since this decision: undo the later decision first")
        current, restored = {SPEAKERS: new.get(SPEAKERS)}, previous
        _write_speakers(target, previous[SPEAKERS])
    elif previous:
        if table not in EDITABLE:
            raise ResearcherError(f"cannot set {table} back from here")
        later = _later(conn, d, set(previous))
        row = conn.execute(f"SELECT {', '.join(previous)} FROM {table} WHERE id = ?", (target,)).fetchone() \
            if set(previous) <= EDITABLE[table] | set(STATES[table]) else None
        if row is None:
            raise ResearcherError(f"cannot set {', '.join(sorted(previous))} of {table} {target} back from here")
        moved = [k for k in previous if k in new and row[k] != new[k]]
        if later or moved:
            raise ResearcherError(f"{table} {target} has changed since this decision"
                                  + (f" ({', '.join(moved)})" if moved else "") + ": undo the later decision first")
        current, restored = _set(conn, table, target, previous), previous
    elif d["action"] == "audit" and d["actor_kind"] == "researcher":   # an answer that changed nothing
        current, restored = None, None
    else:
        raise ResearcherError("this decision recorded no earlier state, so there is nothing to set back")
    return record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action="undo",
                           target_table=table, target_id=target, reason=_reason(reason),
                           reverts_decision_id=d["id"], previous_state=current, new_state=restored)["id"]


def undo_decision(conn: sqlite3.Connection, decision_id: str, *, reason: str, actor_id: str = ACTOR,
                  run_id: str | None = None) -> str:
    """Set one decision back (one transaction): the record gets the decision's previous state again, and an
    ``undo`` decision in his name records it. Returns the undo decision's id. A vision copy (a ``propose`` of
    the transcription job) is taken out by ``transcribe.undo``: the copy it replaced is read again."""
    from . import transcribe
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (decision_id,)).fetchone()
    if d is not None and d["action"] == "propose" and d["target_table"] == "source_version" \
            and (_loads(d["new_state"]) or {}).get("job") == transcribe.JOB:
        try:
            transcribe.undo(conn, decision_id, reason=_reason(reason), actor_id=actor_id, run_id=run_id)
        except transcribe.TranscribeError as exc:
            raise ResearcherError(str(exc)) from exc
        return conn.execute("SELECT id FROM decision WHERE reverts_decision_id = ? AND target_id = ?",
                            (decision_id, d["target_id"])).fetchone()["id"]
    with transaction(conn):
        d = conn.execute("SELECT * FROM decision WHERE id = ?", (decision_id,)).fetchone()
        if d is None:
            raise ResearcherError(f"no decision {decision_id}")
        return _revert(conn, d, reason=reason, actor_id=actor_id, run_id=run_id)


def undo_run(conn: sqlite3.Connection, run_id: str, *, reason: str, actor_id: str = ACTOR) -> int:
    """Reverse every ruling of one run, newest first (the function commits); returns how many."""
    undone_count = 0
    with conn:
        for d in conn.execute("SELECT * FROM decision WHERE run_id = ? AND action <> 'undo' ORDER BY seq DESC",
                              (run_id,)).fetchall():
            if undone(conn, d["id"]):
                continue
            previous = json.loads(d["previous_state"] or "{}")
            current = _set(conn, d["target_table"], d["target_id"], previous) if previous else None
            record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action="undo",
                            target_table=d["target_table"], target_id=d["target_id"], reason=reason,
                            reverts_decision_id=d["id"], previous_state=current, new_state=previous)
            undone_count += 1
    return undone_count


# --------------------------------------------------------------------------- files

def attach_file(conn: sqlite3.Connection, source_id: str, path: str | Path, *, reason: str,
                actor_id: str = ACTOR) -> str:
    """Store a PDF or Word copy as a version of a source (one transaction); returns the decision id.

    Like ``attach-pdfs``: a ``manual_upload`` version flagged ``researcher_copy``, and a ``local_file``
    attempt on the source's own target (so ``preserve`` does not fetch it again). The file goes into the
    content-addressed store first (it stays there if the transaction fails: same bytes, same name)."""
    from .attach import MIME
    from .depot import Depot, sniff_extension
    from .urls import short_hash
    path = Path(path).expanduser().resolve()
    data = path.read_bytes()
    extension = sniff_extension(data)
    if extension not in MIME:
        raise ResearcherError(f"not a PDF or Word file: {path.name}")
    try:
        source_id = keeper(conn, source_id)
    except Exception as exc:
        raise ResearcherError(f"no source {source_id}") from exc
    stored = Depot(paths.data_dir()).put(data, extension)
    with transaction(conn):
        existing = conn.execute("SELECT id FROM source_version WHERE source_id = ? AND sha256 = ?",
                                (source_id, stored.sha256)).fetchone()
        if existing:
            raise ResearcherError(f"this file is already attached to the source (version {existing[0]})")
        version_id = "ver_" + short_hash(f"{source_id}|{stored.sha256}")
        now = utc_now()
        conn.execute("INSERT INTO source_version(id, source_id, sha256, path, byte_size, mime_type, acquisition_route,"
                     " quality_flags, captured_at, created_at) VALUES (?,?,?,?,?,?, 'manual_upload', ?, ?, ?)",
                     (version_id, source_id, stored.sha256, stored.relative_path, stored.size, MIME[extension],
                      canonical_json(["matched_by_researcher", "researcher_copy"]), now, now))
        target = conn.execute("SELECT t.id FROM source_target t JOIN source s ON s.id = t.source_id WHERE t.source_id = ?"
                              " ORDER BY (t.url = s.url) DESC, t.id LIMIT 1", (source_id,)).fetchone()
        attempt_id = None
        if target:
            attempt_id = f"fat_{uuid.uuid4().hex}"
            conn.execute("INSERT INTO fetch_attempt(id, target_id, attempt, route, requested_url, final_url, content_type,"
                         " outcome, detail, version_id, created_at) VALUES (?,?, 1, 'local_file', ?, ?, ?, 'stored', ?, ?, ?)",
                         (attempt_id, target[0], path.as_uri(), path.as_uri(), MIME[extension],
                          canonical_json({"matched_by": "researcher", "file_name": path.name, "bytes": stored.size}),
                          version_id, now))
        return record_decision(conn, actor_kind="researcher", actor_id=actor_id, action="attach",
                               target_table="source_version", target_id=version_id, reason=_reason(reason),
                               previous_state={ATTACHED: False},
                               new_state={ATTACHED: True, "source_id": source_id, "file_name": path.name,
                                          "sha256": stored.sha256, "path": stored.relative_path,
                                          "fetch_attempt_id": attempt_id})["id"]


def _detach(conn: sqlite3.Connection, version_id: str, attached: dict) -> dict:
    """Remove an attached version again, if nothing has been built on it yet; returns what was there."""
    if conn.execute("SELECT 1 FROM source_version WHERE id = ?", (version_id,)).fetchone() is None:
        raise ResearcherError(f"version {version_id} is no longer there")
    for table, column in (("section", "version_id"), ("passage", "version_id"), ("asset", "version_id")):
        if conn.execute(f"SELECT 1 FROM {table} WHERE {column} = ? LIMIT 1", (version_id,)).fetchone():
            raise ResearcherError(f"text has been cut from this file (its {table} rows; passages and readings may rest on"
                                  " them), so it is not detached here")
    others = conn.execute("SELECT COUNT(*) FROM fetch_attempt WHERE version_id = ? AND id IS NOT ?",
                          (version_id, attached.get("fetch_attempt_id"))).fetchone()[0]
    if others:
        raise ResearcherError("another fetch stored the same bytes: it is not detached here")
    conn.execute("DELETE FROM fetch_attempt WHERE id = ?", (attached.get("fetch_attempt_id"),))
    conn.execute("DELETE FROM source_version WHERE id = ?", (version_id,))
    return dict(attached)


# --------------------------------------------------------------------------- speaker lists

def _speaker_state(source_id: str) -> dict | None:
    path = speaker_map_path(source_id)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"speakers": data.get("speakers") or [], "note": data.get("note")}


def _write_speakers(source_id: str, state: dict | None) -> None:
    path = speaker_map_path(source_id)
    if state is None:
        path.unlink(missing_ok=True)
        return
    atomic_write_json(path, {"speakers": state["speakers"], "note": state.get("note"), "source_id": source_id,
                             "updated_at": utc_now()}, indent=1)


def set_speakers(conn: sqlite3.Connection, source_id: str, speakers: list, *, reason: str, note: str | None = None,
                 actor_id: str = ACTOR) -> str:
    """Name who speaks in a recording (one transaction): ``speakers`` is a list of names or of
    {"name", "role"}; an empty list with no note removes the list. Returns the decision id."""
    clean, seen = [], set()
    for s in speakers:
        name, role = (s, "") if isinstance(s, str) else (s.get("name"), s.get("role") or "")
        name, role = (name or "").strip(), (role or "").strip()
        if not name:
            raise ResearcherError("every speaker needs a name")
        if name.casefold() not in seen:
            seen.add(name.casefold())
            clean.append({"name": name, "role": role})
    note = (note or "").strip() or None
    try:
        source_id = keeper(conn, source_id)
    except Exception as exc:
        raise ResearcherError(f"no source {source_id}") from exc
    before = _speaker_state(source_id)
    after = {"speakers": clean, "note": note} if clean or note else None
    with transaction(conn):
        did = record_decision(conn, actor_kind="researcher", actor_id=actor_id, action="edit", target_table="source",
                              target_id=source_id, reason=_reason(reason), previous_state={SPEAKERS: before},
                              new_state={SPEAKERS: after})["id"]
        try:
            _write_speakers(source_id, after)
        except OSError as exc:
            raise ResearcherError(f"the speaker list could not be written: {exc}") from exc
    return did


# --------------------------------------------------------------------------- answers

def rulings_for(table: str, ids: list[str], verdict: str, *, fields: dict | None = None, note=None,
                readings: dict | None = None, primary_model: str | None = None, pair: bool | None = None,
                except_ids=()) -> list[dict]:
    """The rulings one answer makes ({"id", "action"[, "fields"][, "note"]}), for the weekly sample and the
    packets alike:

    - one record: agree → confirm; correct → edit with the fields, or dispute with the note; disagree → a
      statement is disputed (its words are there; the reading is wrong), anything else rejected;
    - two readings (A, B): the one he picks confirmed, the other rejected; both → both confirmed (two copies of
      one statement: the first reader's kept, the other folded into it); neither → both rejected;
    - a group (one label on several statements): as one record for each; ``except_ids`` are rejected.
    """
    verdict = (verdict or "").strip().lower()
    pair = len(ids) == 2 if pair is None else pair
    extra = {**({"fields": dict(fields)} if fields else {}), **({"note": note} if note else {})}
    if pair:
        picks = {"a": ("confirm", "reject"), "b": ("reject", "confirm"), "both": ("confirm", "confirm"),
                 "neither": ("reject", "reject")}.get(verdict)
        if picks is None:
            raise ResearcherError(f"two readings need A, B, both or neither, not {verdict!r}")
        if table == "usage" and verdict == "both":
            models = [(readings or {}).get(label) for label in "AB"]
            keep = models.index(primary_model) if primary_model and primary_model in models else 0
            return [{"id": ids[keep], "action": "confirm"},
                    {"id": ids[1 - keep], "action": "merge", "note": {"merged_into": ids[keep]}}]
        return [{"id": i, "action": a} for i, a in zip(ids, picks)]
    if verdict == "agree":
        action = "confirm"
    elif verdict == "correct":
        if not (fields or note):
            raise ResearcherError("a correction needs the corrected fields or a note")
        action = "edit" if fields else "dispute"
    elif verdict == "disagree":
        action = "dispute" if table == "usage" else "reject"
    else:
        raise ResearcherError(f"one record needs agree, disagree or correct, not {verdict!r}")
    out = []
    for i in ids:
        if i in except_ids:
            out.append({"id": i, "action": "reject"})
        else:
            out.append({"id": i, "action": action, **extra})
    return out


def weekly_run(conn: sqlite3.Connection, week: int) -> str:
    """The run that holds the answers given in the interface for one week (made on first use)."""
    with transaction(conn):
        row = conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'weekly sample'"
                           " AND json_extract(inputs, '$.week') = ? AND json_extract(inputs, '$.via') = 'interface'"
                           " ORDER BY started_at LIMIT 1", (week,)).fetchone()
        return row[0] if row else start_run(conn, "weekly sample", week=week, via="interface")


def packets_run(conn: sqlite3.Connection, day: str | None = None) -> str:
    """The run that holds the answers to "for the researcher" packets given on one day."""
    day = day or utc_now()[:10]
    with transaction(conn):
        row = conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'for the researcher'"
                           " AND json_extract(inputs, '$.day') = ? ORDER BY started_at LIMIT 1", (day,)).fetchone()
        return row[0] if row else start_run(conn, "for the researcher", day=day, via="interface")


def _answer_decisions(conn: sqlite3.Connection, key: str) -> list[sqlite3.Row]:
    return [d for d in conn.execute(
        "SELECT * FROM decision WHERE actor_kind = 'researcher' AND action <> 'undo'"
        " AND json_extract(new_state, '$.answer.key') = ? ORDER BY seq", (key,)) if not undone(conn, d["id"])]


def answers(conn: sqlite3.Connection, prefix: str) -> dict:
    """The standing answers whose key starts with ``prefix``: {key: answer + "decisions", "at"}."""
    out: dict = {}
    for d in conn.execute(
            "SELECT id, created_at, new_state FROM decision WHERE actor_kind = 'researcher' AND action <> 'undo'"
            " AND json_extract(new_state, '$.answer.key') LIKE ? ESCAPE '\\' ORDER BY seq",
            (prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",)):
        if undone(conn, d["id"]):
            continue
        a = json.loads(d["new_state"])["answer"]
        entry = out.setdefault(a["key"], {**a, "decisions": [], "at": d["created_at"]})
        entry["decisions"].append(d["id"])
    return out


def answer(conn: sqlite3.Connection, run_id: str | None, table: str, ids: list[str], verdict: str, *, key: str,
           reason: str, note_text: str | None = None, fields: dict | None = None, readings: dict | None = None,
           primary_model: str | None = None, pair: bool | None = None, except_ids=(), repeat: bool = False,
           actor_id: str = ACTOR) -> list[str]:
    """His answer to one item, in one transaction: an earlier answer to the same item (``key``) is undone
    first, then the rulings it makes are recorded, each decision carrying the answer. A repeated item (shown
    again to measure his consistency) changes no record: its answer is an ``audit`` decision per record.
    Returns the decision ids."""
    note_text = (note_text or "").strip() or None
    record = {"key": key, "verdict": (verdict or "").strip().lower(), "note": note_text,
              **({"fields": fields} if fields else {}), **({"except": list(except_ids)} if except_ids else {})}
    with transaction(conn):
        for d in reversed(_answer_decisions(conn, key)):
            _revert(conn, d, reason=f"Answer changed ({key}).", actor_id=actor_id, run_id=run_id)
        if repeat:
            if record["verdict"] not in (PAIR_VERDICTS if (pair if pair is not None else len(ids) == 2) else ONE_VERDICTS):
                raise ResearcherError(f"not an answer: {verdict!r}")
            return [record_decision(conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id, action="audit",
                                    target_table=table, target_id=i, reason=_reason(reason),
                                    new_state={"answer": {**record, "repeat": True}})["id"] for i in ids]
        made = rulings_for(table, ids, verdict, fields=fields, note=note_text, readings=readings,
                           primary_model=primary_model, pair=pair, except_ids=except_ids)
        return [rule(conn, run_id, table, r["id"], r["action"], reason=reason, fields=r.get("fields"),
                     note=r.get("note") if isinstance(r.get("note"), dict) else None, answer=record, actor_id=actor_id)
                for r in made]


def clear_answer(conn: sqlite3.Connection, key: str, *, reason: str, actor_id: str = ACTOR) -> int:
    """Undo his answer to one item (one transaction); returns how many decisions were set back."""
    with transaction(conn):
        standing = _answer_decisions(conn, key)
        for d in reversed(standing):
            _revert(conn, d, reason=reason, actor_id=actor_id, run_id=d["run_id"])
    return len(standing)


# --------------------------------------------------------------------------- transcribed pages

def confirm_page(conn: sqlite3.Connection, version_id: str, page: int, choice: str, *, reason: str,
                 text: str | None = None, actor_id: str = ACTOR) -> dict:
    """A page left untranscribed, settled (``transcribe.confirm_page``); the new copy is indexed at once, so it
    can be searched and quoted, and it waits to be read again."""
    from . import transcribe
    from .depot import Depot
    from .index_text import TextIndexer, pending_versions
    depot = Depot(paths.data_dir())
    try:
        made = transcribe.confirm_page(conn, depot, version_id, int(page), choice, reason=_reason(reason), text=text,
                                       actor_id=actor_id)
    except transcribe.TranscribeError as exc:
        raise ResearcherError(str(exc)) from exc
    indexer = TextIndexer(conn, depot)
    for v in pending_versions(conn):
        if v["id"] == made["version_id"]:
            made["indexed"] = indexer.index(v).status
    return made

