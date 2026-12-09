"""scripts/weekly_sample.py: Sérgio's blind weekly sample and its key (D9, S6 step 5)."""
import json
import re
import sys
from pathlib import Path

from archive import db, definitions
from archive.passages import sha256_text
from tests.test_definitions import A, B, FakeClient, NOW, SID, conn, reply_a, reply_b  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import weekly_sample as ws  # noqa: E402


def _statement(c, uid, run, quote, speaker, stance, confidence, *, counterpart=None, state="proposed"):
    text = c.execute("SELECT text FROM passage WHERE id = 'p1'").fetchone()[0]
    start = text.index(quote)
    c.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker, attribution_mode,"
              " stance, found_by, run_id, created_at, evidence_state, review_state)"
              " VALUES (?, 'p1', ?, ?, ?, ?, ?, 'direct_quote', ?, 'model', ?, ?, 'located', ?)",
              (uid, start, start + len(quote), quote, sha256_text(quote), speaker, stance, run, NOW, state))
    c.execute("INSERT INTO assessment(id, run_id, source_id, target_table, target_id, counterpart_id, confidence,"
              " readers, proposed_by, created_at) VALUES (?, 'run_rec', ?, 'usage', ?, ?, ?, '[]', '[]', ?)",
              (f"asm_{uid}", SID, uid, counterpart, confidence, NOW))


def _setup(c, tmp_path):
    with c:
        for rid, model in (("run_ra", "gemma-x"), ("run_rb", "qwen-y")):
            c.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome) VALUES"
                      " (?, 'reading', ?, 'read-v4', ?, ?, 'succeeded')", (rid, model, json.dumps({"source_id": SID}), NOW))
        c.execute("INSERT INTO run(id, role, inputs, started_at) VALUES ('run_rec', 'other', '{}', ?)", (NOW,))
        _statement(c, "use_agree", "run_ra", "Conversion therapy: Any practice", "Example Org", "criticizes",
                   "two_readers_agree")
        _statement(c, "use_one", "run_rb", "SSA: Same-sex attraction", "Example Org", "describes", "one_reader")
        _statement(c, "use_da", "run_ra", "a term used by ex-gay ministries", "Example Org", "criticizes",
                   "readers_disagree", counterpart="use_db", state="disputed")
        _statement(c, "use_db", "run_rb", "a term used by ex-gay ministries", "Exodus", "endorses",
                   "readers_disagree", counterpart="use_da", state="disputed")
        c.execute("INSERT INTO relation(id, subject_label, type, object_label, created_at, evidence_state, review_state)"
                  " VALUES ('rel_x', 'Exodus', 'employed_by', 'Example Org', ?, 'located', 'rejected')", (NOW,))
        c.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES ('rel_x', 'use_agree')")
        c.execute("INSERT INTO assessment(id, run_id, source_id, target_table, target_id, confidence, readers,"
                  " proposed_by, created_at) VALUES ('asm_rel', 'run_rec', ?, 'relation', 'rel_x', 'one_reader',"
                  " '[]', '[]', ?)", (SID, NOW))
        db.record_decision(c, actor_kind="model", actor_id="rule:relations/v1", run_id="run_rec", action="reject",
                           target_table="relation", target_id="rel_x", reason="A bare profession states nothing.")
    definitions.define_sources(c, FakeClient([reply_a()]), A, [SID])
    definitions.define_sources(c, FakeClient([reply_b()]), B, [SID])
    definitions.compare(c, [SID], primary_model="reader-a", second_model="reader-b")


def test_each_stratum_is_drawn_and_the_file_is_blind(conn, tmp_path):
    _setup(conn, tmp_path)
    items = ws.draw(conn, seed=1)
    got = {(i["kind"], i["stratum"]) for i in items}
    assert {("statement", "agreed"), ("statement", "one_reader"), ("statement", "disputed"),
            ("relation", "rule_rejected"), ("definition", "agreed"), ("definition", "one_reader")} <= got
    pair = next(i for i in items if i["stratum"] == "disputed")
    assert {r["id"] for r in pair["records"]} == {"use_da", "use_db"}
    text = ws.render(conn, items, 1, "2026-11-24")
    for hidden in ("gemma", "qwen", "reader-a", "reader-b", "two_readers_agree", "one_reader", "rule:", "relations/v1"):
        assert hidden not in text
    assert "⟦Conversion therapy: Any practice⟧" in text and "- Verdict (A / B / both / neither): " in text
    assert "**Exodus** — employed by → **Example Org**" in text
    key = ws.keys(items, 1, "2026-11-24", 1)
    statement = next(k for k in key["items"] if k["stratum"] == "disputed")
    assert set(statement["readings"].values()) == {"gemma-x", "qwen-y"} and statement["table"] == "usage"


def test_test_set_sources_and_earlier_weeks_are_left_out_and_a_week_is_drawn_once(conn, tmp_path, monkeypatch):
    _setup(conn, tmp_path)
    assert ws.draw(conn, seed=1, exclude_sources={SID}) == []
    first = ws.draw(conn, seed=1)
    again = ws.draw(conn, seed=1, exclude_ids={i for it in first for r in it["records"] for i in [r["id"]]})
    assert again == []
    folder = tmp_path / "review"
    path = tmp_path / "a.db"
    conn.commit()
    assert ws.main(["--week", "1", "--db", str(path), "--folder", str(folder), "--testset", str(tmp_path / "none.json")]) == 0
    assert (folder / "keys" / "researcher-week-01.json").exists()
    assert ws.main(["--week", "1", "--db", str(path), "--folder", str(folder), "--testset", str(tmp_path / "none.json")]) == 2


def test_his_verdicts_become_rulings_in_one_run_with_results(conn, tmp_path):
    _setup(conn, tmp_path)
    conn.commit()
    folder = tmp_path / "review"
    args = ["--week", "1", "--db", str(tmp_path / "a.db"), "--folder", str(folder), "--testset", str(tmp_path / "x.json")]
    assert ws.main(args) == 0
    key = json.loads((folder / "keys" / "researcher-week-01.json").read_text())
    sample = next((folder / "researcher").glob("week-01-*.md"))
    text = sample.read_text()
    assert "**Links:** [page](https://example.org/glossary)" in text
    answers = {}
    for item in key["items"]:
        if len(item["ids"]) == 2:
            answers[item["n"]] = "both"
        elif item["kind"] == "relation":
            answers[item["n"]] = "disagree"
        elif item["kind"] == "definition":
            answers[item["n"]] = "correct"
        else:
            answers[item["n"]] = "agree"
    for n, verdict in answers.items():
        text = re.sub(rf"(## {n} · .*?- Verdict[^:]*:)", rf"\g<1> {verdict}", text, count=1, flags=re.S)
    sample.write_text(text)
    definitions_n = [i["n"] for i in key["items"] if i["kind"] == "definition"]
    (folder / "researcher" / "week-01-corrections.json").write_text(json.dumps(
        {str(definitions_n[0]): {"hold": "asked Sérgio"}}
        | {str(n): {"note": {"defines": False}} for n in definitions_n[1:]}))
    assert ws.main(args + ["--record"]) == 0
    states = dict(conn.execute("SELECT id, review_state FROM usage WHERE id IN ('use_da', 'use_db', 'use_agree')"))
    assert states["use_agree"] == "confirmed"   # both readings right: one copy kept, the other folded into it
    assert sorted((states["use_da"], states["use_db"])) == ["confirmed", "superseded"]
    assert conn.execute("SELECT review_state FROM relation WHERE id = 'rel_x'").fetchone()[0] == "rejected"
    results = (folder / "researcher" / "week-01-results.md").read_text()
    assert "| statement | disputed | 1 | 100% (1 of 1" in results and f"item {definitions_n[0]}: asked Sérgio" in results
    run = conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'weekly sample'").fetchone()[0]
    assert ws.main(args + ["--undo", run]) == 0
    assert conn.execute("SELECT review_state FROM usage WHERE id = 'use_da'").fetchone()[0] == "disputed"


def test_an_item_he_ruled_on_comes_back_unannounced_and_his_consistency_is_measured(conn, tmp_path):
    _setup(conn, tmp_path)
    conn.commit()
    folder = tmp_path / "review"
    base = ["--db", str(tmp_path / "a.db"), "--folder", str(folder), "--testset", str(tmp_path / "x.json")]
    assert ws.main(["--week", "1"] + base) == 0
    sample1 = next((folder / "researcher").glob("week-01-*.md"))
    filled = re.sub(r"(- Verdict \(agree / disagree / correct\):)", r"\1 agree", sample1.read_text())
    filled = re.sub(r"(- Verdict \(A / B / both / neither\):)", r"\1 both", filled)
    filled = filled.replace("- Note: \n", "- Note: my first answer\n", 1)
    sample1.write_text(filled)
    assert ws.main(["--week", "2", "--seed", "7"] + base) == 0
    key2 = json.loads((folder / "keys" / "researcher-week-02.json").read_text())
    repeat = [i for i in key2["items"] if i["part"] == "repeat"]
    assert len(repeat) == 1 and repeat[0]["repeat_of"]["week"] == 1
    sample2 = next((folder / "researcher").glob("week-02-*.md"))
    text2 = sample2.read_text()
    n = repeat[0]["n"]
    block = re.search(rf"## {n} · .*?(?=\n## |\Z)", text2, re.S).group(0)
    assert "my first answer" not in text2 and re.search(r"^- Verdict[^:]*: $", block, re.M)   # his answers removed
    assert "nobody has ruled on" not in text2   # unannounced
    pair = len(repeat[0]["ids"]) == 2
    now = "neither" if pair else "disagree"   # he changes his mind
    sample2.write_text(re.sub(rf"(## {n} · .*?- Verdict[^:]*:)", rf"\g<1> {now}", text2, count=1, flags=re.S))
    before = conn.execute("SELECT COUNT(*) FROM decision WHERE actor_kind = 'researcher'").fetchone()[0]
    assert ws.main(["--week", "2", "--record"] + base) == 0
    assert conn.execute("SELECT COUNT(*) FROM decision WHERE actor_kind = 'researcher'").fetchone()[0] == before
    results = (folder / "researcher" / "week-02-results.md").read_text()
    assert f"- Item {n} was week 1 item {repeat[0]['repeat_of']['n']}" in results and ", now **" in results
    assert "different." in results and "So far: 0% (0 of 1" in results


def test_a_week_answered_in_the_interface_has_its_results_without_recording(conn, tmp_path):
    from archive import researcher
    _setup(conn, tmp_path)
    conn.commit()
    folder = tmp_path / "review"
    base = ["--db", str(tmp_path / "a.db"), "--folder", str(folder), "--testset", str(tmp_path / "x.json")]
    assert ws.main(["--week", "1"] + base) == 0
    key = json.loads((folder / "keys" / "researcher-week-01.json").read_text())
    run = researcher.weekly_run(conn, 1)
    answered = [i for i in key["items"] if len(i["ids"]) == 1][:2]
    for item in answered:
        researcher.answer(conn, run, item["table"], item["ids"], "agree", key=f"week-01#{item['n']}",
                          reason=f"Weekly sample, week 1, item {item['n']}: agree", note_text="fine")
    assert ws.main(["--week", "1", "--results"] + base) == 0
    results = (folder / "researcher" / "week-01-results.md").read_text()
    assert f"run `{run}`" in results and "not answered yet" in results
    assert f"| {answered[0]['n']} |" in results          # his note is listed
    rows = [line for line in results.splitlines() if line.startswith("| ") and "100% (" in line]
    assert rows                                         # agreed items count as right as recorded


def test_agree_on_a_rule_rejection_overturns_the_rule_and_the_verdict_covers_stated_by(conn, tmp_path):
    """W7 and W8 (Sérgio, 9 Dec 2026)."""
    _setup(conn, tmp_path)
    conn.commit()
    folder = tmp_path / "review"
    args = ["--week", "1", "--db", str(tmp_path / "a.db"), "--folder", str(folder), "--testset", str(tmp_path / "x.json")]
    assert ws.main(args) == 0
    key = json.loads((folder / "keys" / "researcher-week-01.json").read_text())
    sample = next((folder / "researcher").glob("week-01-*.md"))
    text = sample.read_text()
    assert "(stated by not recorded)" in text                   # always shown, even when the readers gave none
    assert "Your verdict covers the *stated by* too" in text
    rule_item = next(i for i in key["items"] if i["stratum"] == "rule_rejected")
    for item in key["items"]:
        verdict = "both" if len(item["ids"]) == 2 else "agree"
        text = re.sub(rf"(## {item['n']} · .*?- Verdict[^:]*:)", rf"\g<1> {verdict}", text, count=1, flags=re.S)
    sample.write_text(text)
    assert ws.main(args + ["--record", "--dry-run"]) == 0
    results = (folder / "researcher" / "week-01-results.md").read_text()
    assert "| relation | rule rejected | 1 | 0% (0 of 1" in results           # agree on a rejection: wrong as recorded
    assert "## The software rules" in results
    assert f"item {rule_item['n']} agree → rule overturned" in results
    assert ws.outcome(rule_item, "disagree") == ws.RIGHT and ws.outcome(rule_item, "correct") == ws.WRONG


def test_a_rejection_a_later_rule_reopened_is_no_longer_a_rule_ruling(conn, tmp_path):
    _setup(conn, tmp_path)
    with conn:
        conn.execute("UPDATE relation SET review_state = 'proposed' WHERE id = 'rel_x'")
        db.record_decision(conn, actor_kind="model", actor_id="rule:relations/v2", run_id="run_rec", action="edit",
                           target_table="relation", target_id="rel_x", reason="[relook] reopened",
                           previous_state={"review_state": "rejected"}, new_state={"review_state": "proposed"})
    rel = next(r for r in ws.relations(conn) if r["id"] == "rel_x")
    assert rel["rule"] is None
