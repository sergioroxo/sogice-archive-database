import dataclasses
import json

import pytest

from archive import db, read, reconcile
from tests.test_read import ROLE, SID, TEXT_A, TEXT_B, FakeClient, add_source, reply, statement

SECOND = dataclasses.replace(ROLE, model="second-model:2b")
NOW = "2026-11-10T12:00:00Z"


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        add_source(connection, "https://example.org/exodus", [TEXT_A, TEXT_B])
    yield connection
    connection.close()


def first_reply():
    return reply(
        statements=[statement("P1", "We are closing the ministry today.", "Alan Chambers", claim=True),
                    statement("P1", "local affiliated ministries will continue their work", "Exodus",
                              attribution="reported_speech"),
                    statement("P2", "a new generation is looking for change", "Tony Moore", stance="endorses")],
        relations=[{"subject": "Alan Chambers", "type": "employed_by", "object": "Exodus", "stated_by": "x",
                    "unit": "P1", "quote": "Alan Chambers, president of Exodus"}])


def second_reply():
    return reply(
        statements=[statement("P1", "We are closing the ministry", "Chambers, Exodus president", claim=True),
                    statement("P2", "a new generation is looking for change", "Exodus", stance="criticizes"),
                    statement("P2", "Exodus was founded in 1976.", "Exodus", stance="reports")],
        relations=[{"subject": "Alan Chambers", "type": "funded_by", "object": "Exodus", "stated_by": "x",
                    "unit": "P1", "quote": "Alan Chambers, president of Exodus"}])   # a real disagreement


def read_both(conn):
    read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID])
    read.read_sources(conn, FakeClient([second_reply()]), SECOND, [SID])
    return reconcile.reconcile(conn, [SID], primary_model=ROLE.model)


def assessment(conn, usage_quote, model):
    row = conn.execute("SELECT a.* FROM assessment a JOIN usage u ON u.id = a.target_id JOIN run r ON r.id = u.run_id"
                       " WHERE a.current = 1 AND a.target_table = 'usage' AND u.quote LIKE ? AND r.model = ?",
                       (usage_quote + "%", model)).fetchone()
    return dict(row) if row else None


def test_second_reading_is_a_layer_not_a_replacement(conn):
    read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID])
    results = read.read_sources(conn, FakeClient([second_reply()]), SECOND, [SID])
    assert results[0]["superseded_runs"] == 0                      # another model: nothing replaced
    again = read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID], again=True)
    assert again[0]["superseded_runs"] == 1                        # the same model reading again replaces itself
    assert len(reconcile.current_readings(conn, SID)) == 2


def test_agreement_disagreement_and_single_reader(conn):
    result = read_both(conn)
    # agree: same statement, the second reader names Chambers differently
    agree = assessment(conn, "We are closing", ROLE.model)
    assert agree["confidence"] == "two_readers_agree"
    assert json.loads(agree["proposed_by"]) == sorted([ROLE.model, SECOND.model])
    assert {r["model"] for r in json.loads(agree["readers"])} == {ROLE.model, SECOND.model}
    assert all(r["read_at"] and r["prompt"] for r in json.loads(agree["readers"]))
    folded = conn.execute("SELECT review_state FROM usage WHERE id = ?", (agree["counterpart_id"],)).fetchone()[0]
    assert folded == "superseded"                                  # counted once
    assert conn.execute("SELECT review_state FROM usage WHERE id = ?", (agree["target_id"],)).fetchone()[0] == "proposed"
    # the claim of the folded copy follows it; the primary's claim stands
    claims = dict(conn.execute("SELECT u.id, c.review_state FROM claim c JOIN claim_usage cu ON cu.claim_id = c.id"
                               " JOIN usage u ON u.id = cu.usage_id").fetchall())
    assert claims[agree["target_id"]] == "proposed" and claims[agree["counterpart_id"]] == "superseded"
    # disagree: different speakers and opposite stances -> both disputed, nobody asserted
    clash = assessment(conn, "a new generation", ROLE.model)
    assert clash["confidence"] == "readers_disagree"
    assert set(json.loads(clash["differences"])) >= {"speaker", "stance"}
    states = {r[0] for r in conn.execute("SELECT review_state FROM usage WHERE quote LIKE 'a new generation%'")}
    assert states == {"disputed"}
    # one reader: found only by the first or only by the second
    assert assessment(conn, "local affiliated", ROLE.model)["confidence"] == "one_reader"
    only_second = assessment(conn, "Exodus was founded", SECOND.model)
    assert only_second["confidence"] == "one_reader" and json.loads(only_second["proposed_by"]) == [SECOND.model]
    # relations: same names, different types -> disputed
    rel = {r[0] for r in conn.execute("SELECT review_state FROM relation")}
    assert rel == {"disputed"}
    assert result["counts"]["usage:readers_disagree"] == 2
    actions = {r[0] for r in conn.execute("SELECT action FROM decision WHERE actor_id = ?", (reconcile.ACTOR_ID,))}
    assert actions == {"merge", "dispute", "audit"}
    assert db.verify_decision_chain(conn).ok


def test_reconciling_again_gives_the_same_result(conn):
    first = read_both(conn)["counts"]
    second = reconcile.reconcile(conn, [SID], primary_model=ROLE.model)["counts"]
    assert first == second
    current = conn.execute("SELECT COUNT(*) FROM assessment WHERE current = 1").fetchone()[0]
    assert current == sum(n for k, n in first.items() if k.startswith(("usage:", "relation:")))
    assert conn.execute("SELECT COUNT(*) FROM assessment WHERE current = 0").fetchone()[0] == current


def test_researcher_decision_is_not_undone(conn):
    read_both(conn)
    target = assessment(conn, "local affiliated", ROLE.model)["target_id"]
    with conn:
        conn.execute("UPDATE usage SET review_state = 'rejected' WHERE id = ?", (target,))
        db.record_decision(conn, actor_kind="researcher", actor_id="sergio", action="reject", target_table="usage",
                           target_id=target, reason="not a statement")
    reconcile.reconcile(conn, [SID], primary_model=ROLE.model)
    assert conn.execute("SELECT review_state FROM usage WHERE id = ?", (target,)).fetchone()[0] == "rejected"


def test_single_reading_is_labelled(conn):
    read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID])
    counts = reconcile.reconcile(conn, [SID], primary_model=ROLE.model)["counts"]
    assert counts == {"relation:single_reading": 1, "usage:single_reading": 4}   # 3 statements + the relation's quote


def test_scorer_ignores_disputed_and_reports_confidence(conn):
    from archive import testset
    read_both(conn)
    view = testset.entry_view(conn, {"urls": ["https://example.org/exodus"]})
    assert not any(u["quote"].startswith("a new generation") for u in view.usages)
    assert view.disputed == 2 and len(view.runs) == 2
    data = {"version": "t", "gate": {"seconds_per_1000_chars": 15},
            "entries": [{"key": "e", "split": "dev", "urls": ["https://example.org/exodus"], "expect": []}]}
    m = testset.score(conn, data)["metrics"]
    assert m["disputed_statements"] == 2
    assert m["confidence"]["two_readers_agree"] > 0 and m["confidence"]["one_reader"] > 0


def test_difficulties_report_names_the_disagreements(conn):
    read_both(conn)
    report = reconcile.difficulties(conn)
    assert report["disagreements_by_field"]["speaker"] == 1
    assert report["disagreements_by_field"]["type"] == 1
    text = reconcile.difficulties_markdown(report)
    assert "a new generation is looking for change" in text and "Found by one reader only" in text


@pytest.mark.parametrize("a, b, same", [
    ("Alan Chambers", "Chambers, Exodus president", True),
    ("Mme Laurence Vanceunebrock, rapporteure", "Mme la rapporteure", False),   # v3: only with the source's aliases
    ("Mme Laurence Vanceunebrock, rapporteure", "M. Xavier Breton, rapporteur", False),  # a shared role is not a name
    ("Jack Sterling", "Christian Concern", False),
    ("unknown", "unknown", True),
    ("unknown", "Exodus", False),
])
def test_same_speaker(a, b, same):
    assert reconcile.same_speaker(a, b) is same


OLD = dataclasses.replace(ROLE, model="old-model:1b")


def test_only_the_named_readers_are_compared_and_old_changes_are_undone(conn):
    # an earlier reconciliation compared the primary with an old model
    read.read_sources(conn, FakeClient([second_reply()]), OLD, [SID])
    read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID])
    reconcile.reconcile(conn, [SID], primary_model=ROLE.model, models=[ROLE.model, OLD.model])
    old_run = reconcile.current_readings(conn, SID, [OLD.model])[0]["id"]
    changed = {r[0] for r in conn.execute("SELECT review_state FROM usage WHERE run_id = ?", (old_run,))}
    assert changed & {"disputed", "superseded"}
    # the second reader arrives; three models have read the source
    read.read_sources(conn, FakeClient([second_reply()]), SECOND, [SID])
    with pytest.raises(ValueError):
        reconcile.reconcile(conn, [SID], primary_model=ROLE.model)
    result = reconcile.reconcile(conn, [SID], primary_model=ROLE.model, models=[ROLE.model, SECOND.model])
    assert result["counts"]["undone"] > 0
    assert {r[0] for r in conn.execute("SELECT review_state FROM usage WHERE run_id = ?", (old_run,))} == {"proposed"}
    assert {r[0] for r in conn.execute("SELECT c.review_state FROM claim c JOIN claim_usage cu ON cu.claim_id = c.id"
                                       " JOIN usage u ON u.id = cu.usage_id WHERE u.run_id = ?", (old_run,))} == {"proposed"}
    readers = {r["model"] for r in json.loads(assessment(conn, "We are closing", ROLE.model)["readers"])}
    assert readers == {ROLE.model, SECOND.model}
    assert result["counts"]["usage:readers_disagree"] == 2
    assert db.verify_decision_chain(conn).ok
    report = reconcile.difficulties(conn)
    assert sum(c["n"] for c in report["corrections"]) == result["counts"]["undone"]
    assert "Corrections to earlier reconciliations" in reconcile.difficulties_markdown(report)


def test_a_superseded_run_takes_no_part_and_keeps_its_state(conn):
    read.read_sources(conn, FakeClient([second_reply()]), OLD, [SID])
    old_run = reconcile.current_readings(conn, SID)[0]["id"]
    with conn:  # another model's reading replaced it (as the reader did before readings became layers)
        conn.execute("UPDATE usage SET review_state = 'superseded' WHERE run_id = ?", (old_run,))
        db.record_decision(conn, actor_kind="model", actor_id=ROLE.model, run_id=old_run, action="supersede",
                           target_table="run", target_id=old_run, reason="read again")
    read_both(conn)
    assert old_run not in {r["id"] for r in reconcile.current_readings(conn, SID)}
    assert {r[0] for r in conn.execute("SELECT review_state FROM usage WHERE run_id = ?", (old_run,))} == {"superseded"}


def test_restore_returns_to_the_recorded_earlier_state(conn):
    read_both(conn)
    folded = assessment(conn, "We are closing", ROLE.model)["counterpart_id"]
    last = conn.execute("SELECT previous_state FROM decision WHERE target_id = ? AND action = 'merge'",
                        (folded,)).fetchone()[0]
    assert json.loads(last) == {"review_state": "proposed"}


def test_v3_resolves_a_role_only_label_to_the_one_person_with_that_role():
    labels = ["Mme Laurence Vanceunebrock, rapporteure", "Mme Naïma Moutchou, présidente", "M. Xavier Breton"]
    aliases = reconcile.speaker_aliases(labels)
    assert aliases == {"rapporteure": "Mme Laurence Vanceunebrock", "presidente": "Mme Naïma Moutchou"}
    a = {"speaker": "Mme la rapporteure", "stance": "criticizes", "intermediary": ""}
    b = {"speaker": "Mme Laurence Vanceunebrock, rapporteure", "stance": "criticizes",
         "intermediary": "assemblee-nationale.fr"}
    clash, differences = reconcile.compare(a, b, aliases=aliases, site=["assemblee-nationale.fr"])
    assert not clash and "intermediary" not in differences            # the hosting site says nothing
    assert reconcile.compare(a, b)[0]                                  # without the source's aliases: two labels
    two = reconcile.speaker_aliases(labels + ["M. Raphaël Gérard, rapporteure"])
    assert "rapporteure" not in two                                    # two people with the role: no alias


def test_v3_two_names_of_one_registry_entity_are_one_speaker():
    registry = {"american psychological association": "org:apa", "apa": "org:apa"}
    a = {"speaker": "APA", "stance": "criticizes", "intermediary": ""}
    b = {"speaker": "American Psychological Association", "stance": "criticizes", "intermediary": ""}
    assert not reconcile.compare(a, b, registry=registry)[0]
    assert reconcile.compare(a, b)[0]


def test_v3_one_person_spelt_two_ways_is_still_one_alias():
    aliases = reconcile.speaker_aliases(["Mme Laurence Vanceunebrock, rapporteure", "Laurence Vanceunebrock, rapporteure"])
    assert aliases == {"rapporteure": "Mme Laurence Vanceunebrock"}


# --------------------------------------------------------------------------- v4 (week-1 false alarms)

@pytest.mark.parametrize("a, b, kept", [
    ("Julia Serano", "Juliaserano", "Julia Serano"),                       # week 1: the site's run-together name
    ("Juliaserano", "Julia Serano", "Julia Serano"),
    ("Forgiven Much Ministries", "forgivenmuchministries.org", "Forgiven Much Ministries"),
    ("Anna Bel", "Ann Abel", None),                                        # two names that only share letters
    ("ewm.org", "Eagles' Wings Ministry", None),                           # initials are not a spelling
    ("Jann", "Ja Nn", None),                                               # too short to tell
    ("Mike Davidson", "Strong Support", None),
])
def test_v4_one_name_spelt_two_ways(a, b, kept):
    assert reconcile.spelled_alike(a, b) == kept


VOICE = reconcile.Voice(authors=["David RICH"], documents=["France 24", "france24.com", "france24"])


def reading(speaker, mode="editorial_narration", stance="reports", quoted=""):
    return {"speaker": speaker, "attribution_mode": mode, "stance": stance, "quoted_party": quoted, "intermediary": ""}


def test_v4_own_voice_author_against_publisher():
    clash, differences, settled = reconcile.compare_readings(reading("France 24"), reading("David RICH", stance="describes"),
                                                             voice=VOICE)
    assert not clash and settled == ("own_voice", "David RICH") and "speaker" in differences
    assert not reconcile.compare_readings(reading("france24.com"), reading("Rich"), voice=VOICE)[0]   # site; surname


@pytest.mark.parametrize("a, b, why", [
    (reading("France 24"), reading("David RICH"), "no author recorded"),
    (reading("France 24", mode="direct_quote"), reading("David RICH"), "a quote is someone's words"),
    (reading("France 24"), reading("David RICH", quoted="Ludovic Zahed"), "a quoted party"),
    (reading("France 24"), reading("Ludovic Mohamed Zahed"), "a person who is not the author"),
    (reading("France 24", stance="endorses"), reading("David RICH", stance="criticizes"), "opposite stances"),
    (reading("Le Monde"), reading("David RICH"), "another outlet"),
    ({**reading("France 24"), "quote": "Dr. David Rich founded Evangelicals Concerned"}, reading("David RICH"),
     "words about the author: a bio line"),
])
def test_v4_own_voice_never_settles_a_real_disagreement(a, b, why):
    voice = reconcile.Voice(documents=VOICE.documents) if why == "no author recorded" else VOICE
    clash, _, settled = reconcile.compare_readings(a, b, voice=voice)
    assert clash and settled is None, why


def test_v4_same_person_with_degrees_initials_and_surnames():
    assert reconcile.same_person("Biff F. Palmer MD", "Biff F. Palmer")
    assert reconcile.same_person("B. Palmer", "Biff Palmer") and reconcile.same_person("Palmer", "Biff F. Palmer")
    assert not reconcile.same_person("Deborah J. Clegg", "Biff F. Palmer") and not reconcile.same_person("Ann Palmer", "Bob Palmer")
    voice = reconcile.Voice(authors=["Biff F. Palmer MD"], documents=["Mayo Clinic Proceedings"])
    assert voice.names_author("Biff F. Palmer and Deborah J. Clegg") and not voice.names_author("Mayo Clinic Proceedings")


def test_v4_broader_relation_types():
    from archive.relationship_vocabulary import broader_type
    assert broader_type("employed_by", "affiliated_with") == broader_type("affiliated_with", "employed_by") == "affiliated_with"
    assert broader_type("authored_by", "other_stated") == broader_type("other_stated", "funded_by") == "other_stated"
    assert broader_type("co_mentioned", "authored_by") is None           # "no relation stated" is a real difference
    assert broader_type("links_to", "other_stated") is None
    assert broader_type("employed_by", "operated_by") is None and broader_type("cites", "cites") is None


def v4_replies():
    first = reply(
        statements=[statement("P1", "We are closing the ministry today.", "France 24", attribution="editorial_narration"),
                    statement("P2", "a new generation is looking for change", "Tonymoore"),
                    statement("P2", "Exodus was founded in 1976.", "France 24", attribution="editorial_narration")],
        relations=[{"subject": "Alan Chambers", "type": "employed_by", "object": "Exodus", "stated_by": "x",
                    "unit": "P1", "quote": "Alan Chambers, president of Exodus"},
                   {"subject": "Tony Moore", "type": "authored_by", "object": "Exodus", "stated_by": "x",
                    "unit": "P2", "quote": "Board member Tony Moore"}])
    second = reply(
        statements=[statement("P1", "We are closing the ministry today.", "David Rich", attribution="editorial_narration"),
                    statement("P2", "a new generation is looking for change", "Tony Moore"),
                    statement("P2", "Exodus was founded in 1976.", "Alan Chambers", attribution="editorial_narration")],
        relations=[{"subject": "Alan Chambers", "type": "affiliated_with", "object": "Exodus", "stated_by": "x",
                    "unit": "P1", "quote": "Alan Chambers, president of Exodus"},
                   {"subject": "Tony Moore", "type": "co_mentioned", "object": "Exodus", "stated_by": "x",
                    "unit": "P2", "quote": "Board member Tony Moore"}])
    return first, second


def primary(conn, quote):
    return conn.execute("SELECT u.* FROM usage u JOIN run r ON r.id = u.run_id WHERE u.quote LIKE ? AND r.model = ?",
                        (quote + "%", ROLE.model)).fetchone()


def test_v4_agrees_where_week_1_found_false_alarms_and_can_be_undone(conn):
    from archive import review
    with conn:
        conn.execute("UPDATE source SET author = 'David Rich', publisher = 'France 24' WHERE id = ?", (SID,))
    first, second = v4_replies()
    read.read_sources(conn, FakeClient([first]), ROLE, [SID])
    read.read_sources(conn, FakeClient([second]), SECOND, [SID])
    result = reconcile.reconcile(conn, [SID], primary_model=ROLE.model)
    counts = result["counts"]
    assert counts["v4:usage:agree:own_voice"] == 1 and counts["v4:usage:agree:spelling"] == 1
    assert counts["v4:relation:agree:broader_type"] == 1
    # the author's name and the name written with spaces are kept, on the primary's record
    closing, generation = primary(conn, "We are closing"), primary(conn, "a new generation")
    assert (closing["speaker"], closing["review_state"]) == ("David Rich", "proposed")
    assert (generation["speaker"], generation["review_state"]) == ("Tony Moore", "proposed")
    edits = conn.execute("SELECT previous_state, new_state FROM decision WHERE action = 'edit' AND target_id = ?",
                         (closing["id"],)).fetchall()
    assert [json.loads(e[0]) for e in edits] == [{"speaker": "France 24"}]
    assert json.loads(edits[0][1])["rule"] == "own_voice"
    merged = conn.execute("SELECT new_state FROM decision WHERE action = 'merge' AND json_extract(new_state, '$.merged_into') = ?",
                          (closing["id"],)).fetchone()[0]
    assert json.loads(merged)["rule"] == "own_voice"
    # a person who is not the author against the publisher stays a dispute
    assert primary(conn, "Exodus was founded")["review_state"] == "disputed"
    # employed_by against affiliated_with: the agreed record says affiliated_with, the claim both make
    rels = {r["review_state"]: r for r in conn.execute("SELECT * FROM relation WHERE subject_label = 'Alan Chambers'")}
    assert set(rels) == {"proposed", "superseded"} and rels["proposed"]["type"] == "affiliated_with"
    assert rels["proposed"]["id"] in {   # the primary's record, its type edited
        r[0] for r in conn.execute("SELECT DISTINCT ru.relation_id FROM relation_usage ru JOIN usage u ON u.id = ru.usage_id"
                                   " JOIN run ON run.id = u.run_id WHERE run.model = ?", (ROLE.model,))}
    asm = conn.execute("SELECT confidence, differences FROM assessment WHERE current = 1 AND target_id = ?",
                       (rels["proposed"]["id"],)).fetchone()
    assert asm[0] == "two_readers_agree" and json.loads(asm[1]) == {"type": ["employed_by", "affiliated_with"]}
    quotes = {r[0] for r in conn.execute("SELECT quote FROM decision WHERE json_extract(new_state, '$.rule') = 'broader_type'")}
    assert quotes == {"Alan Chambers, president of Exodus"}                # every rule decision carries its quote
    # authored_by against co_mentioned ("no relation stated") is a real disagreement
    assert {r[0] for r in conn.execute("SELECT review_state FROM relation WHERE subject_label = 'Tony Moore'")} == {"disputed"}
    # reconciling again changes nothing and edits nothing
    edits_before = conn.execute("SELECT COUNT(*) FROM decision WHERE action = 'edit'").fetchone()[0]
    again = reconcile.reconcile(conn, [SID], primary_model=ROLE.model)["counts"]
    assert {k: v for k, v in again.items() if not k.startswith("v4:")} == {k: v for k, v in counts.items() if not k.startswith("v4:")}
    assert conn.execute("SELECT COUNT(*) FROM decision WHERE action = 'edit'").fetchone()[0] == edits_before
    assert primary(conn, "We are closing")["speaker"] == "David Rich"
    # the register says what the rule decided
    report = reconcile.difficulties(conn)
    assert {(r["rule"], r["target_table"]) for r in report["agreed_by_rule"]} >= {
        ("own_voice", "usage"), ("spelling", "usage"), ("broader_type", "relation")}
    assert "agree by rule (reconcile v4)" in reconcile.difficulties_markdown(report)
    # undo: every v4 change of the first run is reversed, labels and types included
    review.undo(conn, result["run_id"], reason="test")
    assert primary(conn, "We are closing")["speaker"] == "France 24"
    assert {r[0] for r in conn.execute("SELECT type FROM relation WHERE subject_label = 'Alan Chambers'")} == {
        "employed_by", "affiliated_with"}
    assert db.verify_decision_chain(conn).ok


def test_cli_roles_pair_a_trial_reader_on_a_copy_only(conn, tmp_path, monkeypatch):
    from archive import config, paths
    from archive.__main__ import main
    trial = dataclasses.replace(ROLE, name="trial_x", model="trial-model:3b")
    read.read_sources(conn, FakeClient([first_reply()]), ROLE, [SID])
    read.read_sources(conn, FakeClient([second_reply()]), SECOND, [SID])
    read.read_sources(conn, FakeClient([first_reply()]), trial, [SID])
    conn.commit()
    cfg = tmp_path / "models.yaml"
    cfg.write_text("ollama:\n  base_url: http://localhost:9999/\nroles:\n"
                   f"  reading:\n    model: {ROLE.model}\n  reading_second:\n    model: {SECOND.model}\n"
                   f"  trial_x:\n    model: {trial.model}\n  audit:\n    model: b:2\n"
                   "  embedding:\n    model: c\n    dimensions: 256\n", encoding="utf-8")
    monkeypatch.setenv(config.ENV_VAR, str(cfg))
    monkeypatch.setenv("SOGICE_DATA_DIR", str(tmp_path))
    real = paths.database_path()
    real.write_bytes(b"")
    assert main(["reconcile", "--db", str(real), "--source", SID, "--roles", "trial_x", "reading_second"]) == 2
    copy = str(tmp_path / "a.db")
    assert main(["reconcile", "--db", copy, "--source", SID, "--roles", "trial_x", "reading_second", "--no-rules"]) == 0
    readers = {r["model"] for r in json.loads(assessment(conn, "We are closing", trial.model)["readers"])}
    assert readers == {trial.model, SECOND.model}
