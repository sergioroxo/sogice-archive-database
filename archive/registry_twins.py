"""Same-name twins in the Entity Registry (rule registry-twins/v1).

The registry holds two kinds of record: curated ones with readable ids (``organization:…``), loaded from the
dated seeds (``archive/seeds.py``), and reader-made ones (``ent_…``), which the two readers create when a
source names something the registry lacks (``read.EntityResolver``). When a seed later adds a curated record
with exactly the reader-made record's normalised name, the name has two records: the readings so far point
at the reader-made one, and ``archive match`` fills the curated one.

``run_twins`` attaches each such reader-made record to its curated twin, as one recorded decision ('merge',
actor ``rule:registry-twins/v1``) per record:

- every row that points at the reader-made record (a usage's entity, speaker, quoted party or intermediary;
  a relation's subject or object; a section's speaker; a claimant; a definition) is moved to the curated id;
  the moved rows are listed in the decision's previous state;
- the reader-made record stays, marked superseded (and internal); nothing is deleted;
- rows that reach a superseded twin later (a reading made with older code) are moved on the next run, as an
  'attach' decision on the same record;
- ``undo_twin`` moves exactly those rows back and restores the record, as researcher 'undo' decisions.
  An undone attachment is not made again by later runs.

Only an exact normalised name of the same kind attaches (CLAUDE.md: exact matches attach). Everything less
exact is listed in the report and left for review: a reader-made record whose name is only a curated record's
variant (an abbreviation, an alternative or former name: the bare "Department of Health and Human Services"
is held because it also names other governments), the same name of another kind, a name two curated records
share. Embedding similarity never attaches anything.

``archive seed`` runs the step after the registry additions load; ``archive registry-twins`` runs it alone.
"""
from __future__ import annotations

import json
import sqlite3
import uuid

from .db import canonical_json, record_decision, utc_now

RULE = "registry-twins/v1"
ACTOR_ID = f"rule:{RULE}"
ACTOR_PREFIX = "rule:registry-twins/"
READER_PREFIX = "ent_"
REASON = "Exact normalised name"
INACTIVE = ("rejected", "superseded")
_READER = r"LIKE 'ent\_%' ESCAPE '\'"


def is_reader_made(entity_id: str) -> bool:
    """A record the readers created (``ent_…``), not one loaded from a seed."""
    return entity_id.startswith(READER_PREFIX)


def reference_columns(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """(table, column, key column) for every column that points at an entity.

    Read from the schema's foreign keys, so a column added later is moved too. Names (``entity_variant``)
    are not references: a reader-made record that has names of its own is held instead (see ``find_twins``).
    """
    out = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                                 " ORDER BY name").fetchall():
        if table in ("entity", "entity_variant"):
            continue
        columns = [fk[3] for fk in conn.execute(f"PRAGMA foreign_key_list({table})").fetchall() if fk[2] == "entity"]
        if not columns:
            continue
        keys = [c[1] for c in conn.execute(f"PRAGMA table_info({table})").fetchall() if c[5]]
        if len(keys) != 1:
            raise RuntimeError(f"{table} points at entities but has no one-column key; teach {RULE} to move it")
        out += [(table, column, keys[0]) for column in columns]
    return sorted(out)


def references_of(conn: sqlite3.Connection, entity_ids, columns: list | None = None) -> dict[str, dict]:
    """entity id -> {'table.column': ids of the rows that point at it} (one query per column)."""
    entity_ids = sorted(set(entity_ids))
    found: dict[str, dict] = {e: {} for e in entity_ids}
    if not entity_ids:
        return found
    marks = ", ".join("?" for _ in entity_ids)
    for table, column, key in columns or reference_columns(conn):
        for target, row_id in conn.execute(f"SELECT {column}, {key} FROM {table} WHERE {column} IN ({marks})"
                                           f" ORDER BY {key}", entity_ids).fetchall():
            found[target].setdefault(f"{table}.{column}", []).append(row_id)
    return found


def references(conn: sqlite3.Connection, entity_id: str, columns: list | None = None) -> dict[str, list]:
    """'table.column' -> ids of the rows whose column is ``entity_id`` (only columns with rows)."""
    return references_of(conn, [entity_id], columns)[entity_id]


def _counts(rows: dict[str, list]) -> dict[str, int]:
    return {k: len(v) for k, v in rows.items()}


def _decisions(conn: sqlite3.Connection, entity_id: str | None = None) -> list[dict]:
    """This rule's attachments (any version), oldest first, each with ``undone``."""
    sql = f"""SELECT d.*, EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id) AS undone
              FROM decision d WHERE d.target_table = 'entity' AND d.action IN ('merge', 'attach')
                AND d.actor_id LIKE '{ACTOR_PREFIX}%'"""
    params: tuple = ()
    if entity_id:
        sql += " AND d.target_id = ?"
        params = (entity_id,)
    cursor = conn.execute(sql + " ORDER BY d.seq", params)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, r)) for r in cursor.fetchall()]


def find_twins(conn: sqlite3.Connection) -> dict:
    """What a run would do: ``pairs`` to attach, ``stragglers`` (rows that reached an attached twin since)
    and ``held`` (a curated record shares the name, but not exactly enough to attach)."""
    columns = reference_columns(conn)
    history: dict[str, list] = {}
    for d in _decisions(conn):
        history.setdefault(d["target_id"], []).append(d)
    candidates = conn.execute(f"""
        SELECT r.id AS reader_id, r.kind AS reader_kind, r.label AS label, r.normalized_label AS name,
               r.review_state AS reader_state, c.id AS curated_id, c.kind AS curated_kind, 'label' AS how
        FROM entity r JOIN entity c ON c.normalized_label = r.normalized_label
        WHERE r.id {_READER} AND c.id NOT {_READER} AND c.review_state NOT IN {INACTIVE}
        UNION
        SELECT r.id, r.kind, r.label, r.normalized_label, r.review_state, c.id, c.kind, 'variant (' || v.kind || ')'
        FROM entity r JOIN entity_variant v ON v.normalized_label = r.normalized_label
        JOIN entity c ON c.id = v.entity_id
        WHERE r.id {_READER} AND c.id NOT {_READER} AND c.normalized_label <> r.normalized_label
          AND c.review_state NOT IN {INACTIVE} AND v.review_state NOT IN {INACTIVE}
        ORDER BY 4, 1, 6""").fetchall()
    by_reader: dict[str, list] = {}
    for row in candidates:
        by_reader.setdefault(row[0], []).append(row)
    pointing = references_of(conn, list(by_reader) + list(history), columns)
    pairs, held = [], []
    for reader_id, rows in by_reader.items():
        first = rows[0]
        rows_of = pointing[reader_id]
        item = {"reader_id": reader_id, "label": first[2], "name": first[3], "kind": first[1], "rows": rows_of,
                "moved": _counts(rows_of)}
        exact = [r for r in rows if r[7] == "label" and r[6] == first[1]]
        past = history.get(reader_id, [])
        if first[4] in INACTIVE:
            if not any(d["action"] == "merge" and not d["undone"] for d in past):
                held.append({**item, "curated_id": rows[0][5], "why": f"reader-made record is {first[4]}"})
            continue                                  # attached already: stragglers are found below
        why = None
        if any(d["action"] == "merge" and d["undone"] for d in past):
            why = "attached once and undone: kept apart"
        elif len(exact) > 1:
            why = "two curated records have this name and kind"
        elif not exact and any(r[7] == "label" for r in rows):
            why = "same name, another kind"
        elif not exact:
            why = "name is only a variant of the curated record"
        elif conn.execute("SELECT 1 FROM entity_variant WHERE entity_id = ?", (reader_id,)).fetchone():
            why = "reader-made record has names of its own"
        if why:
            others = exact or rows
            held.append({**item, "curated_id": ", ".join(sorted({r[5] for r in others})),
                         "curated_kind": ", ".join(sorted({r[6] for r in others})),
                         "how": ", ".join(sorted({r[7] for r in others})), "why": why})
        else:
            pairs.append({**item, "curated_id": exact[0][5]})
    stragglers = []
    for reader_id, past in sorted(history.items()):
        merge = next((d for d in reversed(past) if d["action"] == "merge" and not d["undone"]), None)
        if merge is None:
            continue
        rows_of = pointing[reader_id]
        if rows_of:
            stragglers.append({"reader_id": reader_id, "curated_id": json.loads(merge["new_state"])["merged_into"],
                               "decision_id": merge["id"], "rows": rows_of, "moved": _counts(rows_of)})
    return {"pairs": pairs, "stragglers": stragglers, "held": held}


def _move(conn: sqlite3.Connection, rows: dict[str, list], keys: dict[str, str], *, old: str, new: str) -> dict:
    """Point the listed rows from ``old`` to ``new``; returns 'table.column' -> rows moved."""
    moved = {}
    for name, ids in rows.items():
        table, column = name.split(".")
        n = 0
        for row_id in ids:
            n += conn.execute(f"UPDATE {table} SET {column} = ? WHERE {keys[table]} = ? AND {column} = ?",
                              (new, row_id, old)).rowcount
        moved[name] = n
    return moved


def attach_twin(conn: sqlite3.Connection, reader_id: str, curated_id: str, *, run_id: str,
                columns: list | None = None, rows: dict | None = None) -> dict:
    """Attach one reader-made record to its curated twin (caller commits). Returns the decision.

    ``rows`` ('table.column' -> ids pointing at the record), when the caller has just read them in this
    transaction; otherwise they are read here."""
    columns = columns or reference_columns(conn)
    keys = {table: key for table, _, key in columns}
    entities = {r[0]: dict(zip(("id", "kind", "label", "name", "review_state", "visibility"), r))
                for r in conn.execute("SELECT id, kind, label, normalized_label, review_state, visibility"
                                      " FROM entity WHERE id IN (?, ?)", (reader_id, curated_id)).fetchall()}
    reader, curated = entities.get(reader_id), entities.get(curated_id)
    if reader is None or curated is None:
        raise ValueError(f"unknown entity: {reader_id if reader is None else curated_id}")
    if not is_reader_made(reader_id) or is_reader_made(curated_id):
        raise ValueError("attach a reader-made record (ent_…) to a curated one")
    if (reader["kind"], reader["name"]) != (curated["kind"], curated["name"]):
        raise ValueError(f"{reader_id} and {curated_id} differ in kind or name; {RULE} attaches exact names only")
    if reader["review_state"] in INACTIVE:
        raise ValueError(f"{reader_id} is {reader['review_state']}")
    rows = references(conn, reader_id, columns) if rows is None else rows
    moved = _move(conn, rows, keys, old=reader_id, new=curated_id)
    conn.execute("UPDATE entity SET review_state = 'superseded', visibility = 'internal' WHERE id = ?", (reader_id,))
    return record_decision(
        conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="merge", target_table="entity",
        target_id=reader_id,
        reason=(f"{REASON}: '{reader['label']}' ({reader['kind']}) is the name of the curated record {curated_id};"
                f" the reader-made record is attached to it, and the rows that pointed at it now point there."),
        previous_state={"review_state": reader["review_state"], "visibility": reader["visibility"], "rows": rows},
        new_state={"review_state": "superseded", "visibility": "internal", "merged_into": curated_id,
                   "kind": reader["kind"], "name": reader["label"], "moved": moved})


def _attach_stragglers(conn: sqlite3.Connection, item: dict, *, run_id: str, keys: dict) -> dict:
    moved = _move(conn, item["rows"], keys, old=item["reader_id"], new=item["curated_id"])
    return record_decision(
        conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="attach", target_table="entity",
        target_id=item["reader_id"],
        reason=(f"{REASON}: rows that reached the reader-made record after it was attached to {item['curated_id']}"
                f" (decision {item['decision_id']}) now point there too."),
        previous_state={"rows": item["rows"]},
        new_state={"merged_into": item["curated_id"], "moved": moved, "after": item["decision_id"]})


def run_twins(conn: sqlite3.Connection, *, dry_run: bool = False) -> dict:
    """Attach every same-name twin (idempotent: a second run finds nothing to do)."""
    plan = find_twins(conn)
    run_id = f"run_{uuid.uuid4().hex}"
    work = plan["pairs"] or plan["stragglers"]
    decisions = []
    if not dry_run and work:
        columns = reference_columns(conn)
        keys = {table: key for table, _, key in columns}
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                         (run_id, canonical_json({"job": "registry_twins", "rule": RULE,
                                                  "pairs": len(plan["pairs"]),
                                                  "stragglers": len(plan["stragglers"])}), utc_now()))
            # Read again inside the transaction: a reading may have added rows since the plan was made.
            current = references_of(conn, [i["reader_id"] for i in plan["pairs"] + plan["stragglers"]], columns)
            for item in plan["pairs"]:
                item["rows"] = current[item["reader_id"]]
                item["moved"] = _counts(item["rows"])
                decisions.append(attach_twin(conn, item["reader_id"], item["curated_id"], run_id=run_id,
                                             columns=columns, rows=item["rows"])["id"])
            for item in plan["stragglers"]:
                item["rows"] = current[item["reader_id"]]
                item["moved"] = _counts(item["rows"])
                if item["rows"]:
                    decisions.append(_attach_stragglers(conn, item, run_id=run_id, keys=keys)["id"])
            conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ? WHERE id = ?", (utc_now(), run_id))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return {"rule": RULE, "dry_run": dry_run, "run_id": run_id if decisions else None, "decisions": decisions,
            **plan, "totals": totals(plan)}


def totals(plan: dict) -> dict:
    """Records and rows: attached (pairs and stragglers) and held."""
    def tally(items):
        rows: dict[str, set] = {}
        for item in items:
            for name, ids in item["rows"].items():
                rows.setdefault(name.split(".")[0], set()).update(ids)
        by_column: dict[str, int] = {}
        for item in items:
            for name, n in item["moved"].items():
                by_column[name] = by_column.get(name, 0) + n
        return {"records": len({i["reader_id"] for i in items}), "rows": {t: len(v) for t, v in sorted(rows.items())},
                "by_column": dict(sorted(by_column.items()))}
    return {"attach": tally(plan["pairs"] + plan["stragglers"]), "held": tally(plan["held"])}


def undo_twin(conn: sqlite3.Connection, decision_id: str, *, reason: str, actor_id: str,
              actor_kind: str = "researcher") -> list[dict]:
    """Undo an attachment (caller commits): every decision of this rule on the record, newest first.

    ``decision_id`` is one of them (the 'merge' or a later 'attach'). Rows listed in each decision go back to
    the reader-made record when they still point at the curated one; the record gets its state back.
    """
    row = conn.execute("SELECT target_id FROM decision WHERE id = ? AND target_table = 'entity'"
                       f" AND action IN ('merge', 'attach') AND actor_id LIKE '{ACTOR_PREFIX}%'",
                       (decision_id,)).fetchone()
    if row is None:
        raise ValueError(f"{decision_id} is not a {RULE} attachment")
    reader_id = row[0]
    todo = [d for d in _decisions(conn, reader_id) if not d["undone"]]
    if not todo:
        raise ValueError(f"{decision_id} was already undone")
    keys = {table: key for table, _, key in reference_columns(conn)}
    undone = []
    for d in reversed(todo):
        before, after = json.loads(d["previous_state"]), json.loads(d["new_state"])
        rows = before.get("rows", {})
        back = _move(conn, rows, keys, old=after["merged_into"], new=reader_id)
        left = {name: len(ids) - back[name] for name, ids in rows.items() if len(ids) != back[name]}
        state = None
        if d["action"] == "merge":
            state = {"review_state": before["review_state"], "visibility": before["visibility"]}
            conn.execute("UPDATE entity SET review_state = ?, visibility = ? WHERE id = ?",
                         (state["review_state"], state["visibility"], reader_id))
        undone.append(record_decision(
            conn, actor_kind=actor_kind, actor_id=actor_id, action="undo", target_table="entity",
            target_id=reader_id, reason=reason, reverts_decision_id=d["id"], previous_state=after,
            new_state={**(state or {}), "moved_back": back, "left_in_place": left}))
    return undone


def to_markdown(report: dict) -> str:
    t = report["totals"]
    rows = ", ".join(f"{n} {table}" for table, n in t["attach"]["rows"].items()) or "no rows"
    lines = [f"# Registry twins ({report['rule']}{', dry run' if report['dry_run'] else ''})", "",
             f"{len(report['pairs'])} reader-made records {'to attach' if report['dry_run'] else 'attached'} to the"
             f" curated record of the same name and kind; {len(report['stragglers'])} attached earlier with rows"
             f" that reached them since. Rows {'to move' if report['dry_run'] else 'moved'}: {rows}"
             f" (by column: {', '.join(f'{k} {v}' for k, v in t['attach']['by_column'].items()) or 'none'}).",
             "", "| Name | Kind | Reader-made record | Curated record | Rows |", "|---|---|---|---|---|"]
    for item in report["pairs"]:
        lines.append(f"| {item['label']} | {item['kind']} | {item['reader_id']} | {item['curated_id']} | "
                     f"{', '.join(f'{k} {v}' for k, v in item['moved'].items()) or '0'} |")
    for item in report["stragglers"]:
        lines.append(f"| (rows since) | | {item['reader_id']} | {item['curated_id']} | "
                     f"{', '.join(f'{k} {v}' for k, v in item['moved'].items())} |")
    lines += ["", f"Held, not attached ({len(report['held'])}): a curated record shares the name, but not exactly"
              " enough for this rule. These wait for a ruling.", "",
              "| Name | Kind | Reader-made record | Curated record | Why | Rows |", "|---|---|---|---|---|---|"]
    for item in report["held"]:
        lines.append(f"| {item['label']} | {item['kind']} | {item['reader_id']} | {item['curated_id']}"
                     f" ({item.get('how', '')}) | {item['why']} | "
                     f"{', '.join(f'{k} {v}' for k, v in item['moved'].items()) or '0'} |")
    return "\n".join(lines) + "\n"
