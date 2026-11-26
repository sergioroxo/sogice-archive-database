"""The stance pass: two models answer only the speaker's position, after reading (D1, decided 19 November 2026).

The readers record each statement's stance with everything else, and they get it wrong in two known ways:
deputies backing a ban marked "endorses" (they endorse the bill), and defenders of change efforts who attack
critics, "ideology" or a ban marked "criticizes" (docs/MODELS.md, "A narrow stance pass with Gemma 4 12B").
So after reading, two models (roles ``stance`` and ``stance_second``) each answer two questions about every
statement the readers recorded, section by section as in tagging, without seeing the readers' stance:

- position: the speaker's position toward change efforts in this quote: for, against or neither;
- ban: the speaker's position on a ban or law against change efforts: supports, opposes or none.

Software reads a *direction* from the two answers: a ban supported is "criticizes", a ban opposed "endorses",
otherwise for is "endorses" and against "criticizes"; neither gives none. Two answers that contradict each
other (for and supports, against and opposes) give none either: a speaker backing a law that funds change
efforts is "for" and "supports" a law, not a ban.

Each answer is recorded as an ``audit`` decision on the statement by the model (run job ``stance``), with the
answers and the direction in ``new_state``. The verdict is ``fail`` when the direction would turn the
statement's stance, ``uncertain`` when the answers contradict, ``pass`` otherwise. The statement is not
changed by the answers themselves.

``apply_rule`` (rule ``stance/v1``) then compares the two models' latest answers:

- both give the same direction and it turns the stance: software sets the stance, an ``edit`` decision by the
  rule with the previous stance, undone with ``review undo --run``;
- only one turns it, or the two point opposite ways against it: left as it is; ``review.find_issues`` sends
  the statement to review as a stance check (``to_review``). Where the readers gave no side (not_applicable,
  unclear, unknown) and only one model gives one, nothing is queued: the answer stays on record;
- a statement a reviewer or the researcher has ruled on is never changed.

Only the stances a direction can replace are touched (``REPLACEABLE``): endorses, criticizes, not_applicable,
unclear and unknown. The finer ones (mixed, denies, minimizes, acknowledges) and the neutral reports and
describes say more than a direction does and stay as the readers gave them.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections import Counter
from typing import Callable

from . import read, tag
from .ollama import server_version
from .db import canonical_json, record_decision, utc_now

DEFAULT_PROMPT = "stance-v1"
JOB = "stance"
RULE = "stance/v1"
RULE_ID = f"rule:{RULE}"
POSITIONS = ("for", "against", "neither")
BANS = ("supports", "opposes", "none")
REPLACEABLE = ("endorses", "criticizes", "not_applicable", "unclear", "unknown")
CONTRADICTORY = {("for", "supports"), ("against", "opposes")}


class StanceError(RuntimeError):
    pass


def direction(position: str | None, ban: str | None) -> str | None:
    """The stance two answers point to, or None (neither, contradictory or missing answers)."""
    if position not in POSITIONS or ban not in BANS or (position, ban) in CONTRADICTORY:
        return None
    if ban == "supports":
        return "criticizes"
    if ban == "opposes":
        return "endorses"
    return {"for": "endorses", "against": "criticizes"}.get(position)


def turns(towards: str | None, stance: str | None) -> bool:
    """Would this direction change the stance? Only stances in REPLACEABLE are ever changed."""
    return bool(towards) and stance in REPLACEABLE and stance != towards


def to_review(towards: list, stance: str | None) -> bool:
    """Does this statement need a stance check? When a model would turn the stance and the rule does not
    settle it (both models the same way), except when the readers gave no side (not_applicable, unclear,
    unknown) and only one model gives one: that changes nothing published and would fill the queue
    (on dev, 112 such checks, nearly all one model on signature lines and procedural remarks)."""
    turning = [t for t in towards if turns(t, stance)]
    if not turning or (len(towards) == 2 and len(turning) == 2 and towards[0] == towards[1]):
        return False
    return stance in ("endorses", "criticizes") or len(turning) == 2


def verdict(answer: dict, stance: str | None) -> str:
    if (answer.get("position"), answer.get("ban")) in CONTRADICTORY:
        return "uncertain"
    return "fail" if turns(direction(answer.get("position"), answer.get("ban")), stance) else "pass"


def response_schema(statement_ids: list[str]) -> dict:
    item = {"type": "object", "additionalProperties": False, "required": ["position", "ban"],
            "properties": {"position": {"type": "string", "enum": list(POSITIONS)},
                           "ban": {"type": "string", "enum": list(BANS)}}}
    return {"type": "object", "additionalProperties": False, "required": ["statements"],
            "properties": {"statements": {"type": "object", "additionalProperties": False,
                                          "required": list(statement_ids),
                                          "properties": {sid: item for sid in statement_ids}}}}


def build_messages(prompt: read.Prompt, header: str, section: tag.Section, where: tuple[int, int]) -> list[dict]:
    """The section's units and its statements with speaker and quote only: never the readers' stance."""
    parts = [header, f"Section {where[0]} of {where[1]}.", "Units:"]
    for r in section.records:
        place = read._where(r)
        parts.append(f"[{r['unit_id']}]{' (' + place + ')' if place else ''}\n{r['text']}")
    parts.append("\n".join(["Statements:"] + [f"[{s['sid']}] ({s['unit_id']}) speaker: {s['speaker']}\n\"{s['quote']}\""
                                              for s in section.statements]))
    return [{"role": "system", "content": prompt.text}, {"role": "user", "content": "\n\n".join(parts)}]


class StanceReader:
    def __init__(self, client, role, prompt: read.Prompt):
        self.client, self.role, self.prompt = client, role, prompt
        self.seconds, self.tokens_in, self.tokens_out, self.calls = 0.0, 0, 0, 0

    def ask(self, header: str, section: tag.Section, where: tuple[int, int], *, retried: bool = False) -> dict:
        """Answers for the section's statements, by statement id (usage id). Retried once; a reply cut off at
        the token cap is asked again in two halves."""
        sids = [s["sid"] for s in section.statements]
        try:
            result = self.client.chat_json(
                self.role.model, build_messages(self.prompt, header, section, where), schema=response_schema(sids),
                temperature=0 if self.role.temperature is None else self.role.temperature,
                num_predict=int(self.role.extra.get("num_predict", 4096)), num_ctx=self.role.extra.get("num_ctx"),
                think=self.role.extra.get("think", False), keep_alive=self.role.extra.get("keep_alive", "10m"))
        except Exception as exc:   # OllamaError, timeouts
            if retried:
                raise StanceError(f"section {where[0]}: {exc}") from None
            return self.ask(header, section, where, retried=True)
        self.calls += 1
        self.seconds += result.seconds or 0
        self.tokens_in += result.prompt_tokens or 0
        self.tokens_out += result.output_tokens or 0
        if result.truncated or not isinstance(result.data, dict):
            if len(section.statements) > 1:
                half = len(section.statements) // 2
                out = {}
                for group in (section.statements[:half], section.statements[half:]):
                    renumbered = [{**s, "sid": f"S{i}"} for i, s in enumerate(group, 1)]
                    out.update(self.ask(header, tag.Section(section.records, renumbered, {}), where, retried=True))
                return out
            if retried:
                raise StanceError(f"section {where[0]}: " + ("reply cut off at the token cap" if result.truncated
                                                              else "reply was not JSON"))
            return self.ask(header, section, where, retried=True)
        answers = result.data.get("statements") or {}
        return {s["id"]: answers[s["sid"]] for s in section.statements
                if isinstance(answers.get(s["sid"]), dict)
                and answers[s["sid"]].get("position") in POSITIONS and answers[s["sid"]].get("ban") in BANS}


def answered(conn: sqlite3.Connection, usage_ids: list[str], model: str, prompt_version: str) -> set[str]:
    """Statements this model has already answered with this prompt, in a run that finished."""
    done: set = set()
    for i in range(0, len(usage_ids), 500):
        chunk = usage_ids[i:i + 500]
        done |= {r[0] for r in conn.execute(
            f"""SELECT DISTINCT d.target_id FROM decision d JOIN run r ON r.id = d.run_id
                WHERE d.target_table = 'usage' AND d.action = 'audit' AND json_extract(r.inputs, '$.job') = ?
                  AND r.model = ? AND r.prompt_version = ? AND r.outcome = 'succeeded'
                  AND d.target_id IN ({','.join('?' for _ in chunk)})""", (JOB, model, prompt_version, *chunk))}
    return done


def answer_sources(conn: sqlite3.Connection, client, role, source_ids: list[str], *, primary_model: str,
                   prompt: read.Prompt | None = None, again: bool = False,
                   log: Callable[[str], None] = lambda _: None) -> dict:
    """One stance model answers for every current statement of these sources (one run). A source that fails
    twice is counted and skipped; the batch continues. Returns the run id and counts."""
    conn.row_factory = sqlite3.Row
    prompt = prompt or read.load_prompt(DEFAULT_PROMPT)
    run_id = f"run_{uuid.uuid4().hex}"
    inputs = {"job": JOB, "sources": len(source_ids), "prompt_sha256": prompt.sha256, "again": again}
    inputs["ollama_version"] = server_version(client)
    with conn:
        conn.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at) VALUES (?, 'audit', ?, ?, ?, ?)",
                     (run_id, role.model, prompt.version, canonical_json(inputs), utc_now()))
    reader = StanceReader(client, role, prompt)
    counts: Counter = Counter()
    failed: list[dict] = []
    started = time.monotonic()
    try:
        for n, source_id in enumerate(source_ids, 1):
            statements, _ = tag.statements_for(conn, source_id, primary_model=primary_model)
            if not again and statements:
                done = answered(conn, [s["id"] for s in statements], role.model, prompt.version)
                if done:
                    counts["already_answered"] += len(done)
                statements = [s for s in statements if s["id"] not in done]
            if not statements:
                continue
            sections, unplaced = tag.sections_for(conn, source_id, statements, {})
            if unplaced:
                counts["not_in_a_section"] += unplaced
            header = read.source_header(conn, source_id)
            try:
                answers: dict = {}
                for k, section in enumerate(sections, 1):
                    answers.update(reader.ask(header, section, (k, len(sections))))
            except StanceError as exc:
                counts["failed_sources"] += 1
                failed.append({"source_id": source_id, "error": str(exc)[:300]})
                log(f"{source_id}: failed: {exc}")
                continue
            with conn:
                for s in (s for section in sections for s in section.statements):
                    a = answers.get(s["id"])
                    if not a:
                        counts["no_answer"] += 1
                        continue
                    towards = direction(a["position"], a["ban"])
                    v = verdict(a, s["stance"])
                    record_decision(conn, actor_kind="model", actor_id=role.model, run_id=run_id, action="audit",
                                    target_table="usage", target_id=s["id"], audit_verdict=v,
                                    reason=f"{prompt.version}: position {a['position']}, ban {a['ban']}"
                                           + (f"; points to {towards}" if towards else "; no direction")
                                           + f" (the readers: {s['stance']})",
                                    new_state={"position": a["position"], "ban": a["ban"], "direction": towards})
                    counts[f"answer:{v}"] += 1
            counts["sources"] += 1
            log(f"[{n}/{len(source_ids)}] {source_id}: {len(answers)} answers, {reader.seconds:.0f} s")
    except Exception as exc:   # what was answered stays recorded; the run is marked failed
        with conn:
            conn.execute("UPDATE run SET outcome = 'failed', error = ?, seconds = ?, finished_at = ? WHERE id = ?",
                         (str(exc)[:1000], round(reader.seconds, 1), utc_now(), run_id))
        raise
    finally:   # one resident model at a time
        try:
            client.unload(role.model)
        except Exception:
            pass
    with conn:
        conn.execute("UPDATE run SET outcome = 'succeeded', seconds = ?, input_tokens = ?, output_tokens = ?,"
                     " inputs = ?, finished_at = ? WHERE id = ?",
                     (round(reader.seconds, 1), reader.tokens_in, reader.tokens_out,
                      canonical_json({**inputs, "calls": reader.calls, "counts": dict(counts), "failed": failed,
                                      "wall_seconds": round(time.monotonic() - started, 1)}), utc_now(), run_id))
    return {"run_id": run_id, "model": role.model, "prompt": prompt.version, "seconds": round(reader.seconds, 1),
            "calls": reader.calls, "counts": dict(sorted(counts.items())), "failed": failed}


def latest_answers(conn: sqlite3.Connection, usage_ids: list[str], models: list[str]) -> dict:
    """{(usage id, model): {"position", "ban", "direction"}}: each model's latest stance answer."""
    out: dict = {}
    marks = ",".join("?" for _ in models)
    for i in range(0, len(usage_ids), 500):
        chunk = usage_ids[i:i + 500]
        for target, model, state in conn.execute(
                f"""SELECT d.target_id, r.model, d.new_state FROM decision d JOIN run r ON r.id = d.run_id
                    WHERE d.target_table = 'usage' AND d.action = 'audit' AND json_extract(r.inputs, '$.job') = ?
                      AND r.outcome = 'succeeded' AND r.model IN ({marks})
                      AND d.target_id IN ({','.join('?' for _ in chunk)}) ORDER BY d.seq""",
                (JOB, *models, *chunk)):
            out[(target, model)] = json.loads(state or "{}")
    return out


def apply_rule(conn: sqlite3.Connection, source_ids: list[str], *, models: list[str], primary_model: str) -> dict:
    """Rule stance/v1: set the stance where both stance models turn it the same way (the function commits)."""
    conn.row_factory = sqlite3.Row
    if len(models) != 2 or models[0] == models[1]:
        raise ValueError("the stance rule compares two different models")
    run_id = f"run_{uuid.uuid4().hex}"
    counts: Counter = Counter()
    inputs = {"job": "stance rule", "rule": RULE, "models": models, "sources": len(source_ids)}
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                     (run_id, canonical_json(inputs), utc_now()))
        for source_id in source_ids:
            statements, _ = tag.statements_for(conn, source_id, primary_model=primary_model)
            answers = latest_answers(conn, [s["id"] for s in statements], models)
            for s in statements:
                found = [answers.get((s["id"], m)) for m in models]
                if not all(found):
                    counts["not_answered_by_both"] += 1
                    continue
                stance = conn.execute("SELECT stance FROM usage WHERE id = ?", (s["id"],)).fetchone()[0]
                towards = [f.get("direction") for f in found]
                if tag._settled(conn, "usage", s["id"]):
                    counts["kept_ruled_on"] += 1
                elif towards[0] == towards[1] and turns(towards[0], stance):
                    conn.execute("UPDATE usage SET stance = ? WHERE id = ?", (towards[0], s["id"]))
                    record_decision(conn, actor_kind="model", actor_id=RULE_ID, run_id=run_id, action="edit",
                                    target_table="usage", target_id=s["id"], previous_state={"stance": stance},
                                    new_state={"stance": towards[0], "rule": RULE},
                                    reason=f"Both stance models ({', '.join(models)}) point to {towards[0]}; "
                                           f"the readers had {stance}.")
                    counts["set"] += 1
                elif to_review(towards, stance):
                    counts["to_review"] += 1
                elif any(turns(t, stance) for t in towards):
                    counts["kept_one_model_on_neutral"] += 1
                else:
                    counts["kept"] += 1
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({**inputs, "counts": dict(counts)}), run_id))
    return {"run_id": run_id, "rule": RULE, "counts": dict(sorted(counts.items()))}
