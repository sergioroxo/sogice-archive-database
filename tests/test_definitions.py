"""Definitions (D32, 24 Nov 2026): the reading pair copies the terms a text defines; software locates and compares."""
import json
import sqlite3

import pytest

from archive import db, definitions, read
from archive.config import RoleConfig
from archive.ollama import ChatResult
from archive.passages import sha256_text
from archive.seeds import normalize_label
from archive.urls import source_id_for

NOW = "2026-11-24T12:00:00Z"
SID = source_id_for("https://example.org/glossary")
VID = "ver_glossary"
TEXT_1 = ("Glossary\nConversion therapy: Any practice that tries to change a person's sexual orientation or "
          "gender identity.\nSSA: Same-sex attraction, a term used by ex-gay ministries.\n")
TEXT_2 = ("Reparative therapy, reorientation therapy and ex-gay therapy all refer to the same harmful practice: "
          "conversion therapy.\nAccording to the APA, Exodus International was a network of ex-gay ministries.\n")
CT = "Any practice that tries to change a person's sexual orientation or gender identity."
SSA = "Same-sex attraction, a term used by ex-gay ministries."
SHARED = "all refer to the same harmful practice: conversion therapy."
EXODUS = "Exodus International was a network of ex-gay ministries."
A = RoleConfig(name="definitions", model="reader-a", temperature=0, extra={"num_predict": 512, "keep_alive": "1m"})
B = RoleConfig(name="definitions", model="reader-b", temperature=0, extra={"num_predict": 512})


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.unloaded = []

    def chat_json(self, model, messages, **kwargs):
        self.calls.append({"model": model, "messages": messages, **kwargs})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if reply == "truncate":
            return ChatResult(None, '{"definitions": [{"terms": ["x"', model, 1.0, 100, 512, "length")
        return ChatResult(reply, json.dumps(reply), model, 2.0, 100, 50, "stop")

    def unload(self, model):
        self.unloaded.append(model)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "a.db")
    db.init_db(c)
    with c:
        c.execute("INSERT INTO source(id, url, title, publisher, created_at) VALUES (?, 'https://example.org/glossary',"
                  " 'A glossary', 'Example Org', ?)", (SID, NOW))
        c.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
                  " created_at) VALUES (?,?,?, 'x', 'text/html', 'live_fetch', 1, ?)", (VID, SID, sha256_text(VID), NOW))
        for n, (pid, text, start) in enumerate((("p1", TEXT_1, 0), ("p2", TEXT_2, len(TEXT_1))), 1):
            c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                      " created_at) VALUES (?,?,?,?,?,?,?, 'en', ?)",
                      (pid, VID, n, start, start + len(text), text, sha256_text(text), NOW))
        for cid, label, state in (("term:conversion-therapy", "conversion therapy", "confirmed"),
                                  ("term:ssa", "SSA", "confirmed"),
                                  ("term:reparative-therapy", "reparative therapy", "confirmed"),
                                  ("term:ex-gay-movement", "ex-gay therapy", "disputed")):   # a held wording
            if not c.execute("SELECT 1 FROM concept WHERE id = ?", (cid,)).fetchone():
                c.execute("INSERT INTO concept(id, scheme, pref_label, created_at) VALUES (?, 'term', ?, ?)",
                          (cid, label, NOW))
            c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at,"
                      " review_state) VALUES (?,?,?,?, 'en', 'alt', ?, ?)",
                      (f"lab_{cid}", cid, label, normalize_label(label), NOW, state))
        c.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES"
                  " ('ent_exodus', 'organization', 'Exodus International', 'exodus international', ?)", (NOW,))
    yield c
    c.close()


def item(terms, definition, unit="P1", attributed_to=""):
    return {"terms": terms, "definition": definition, "unit": unit, "attributed_to": attributed_to}


def reply_a():
    return {"definitions": [
        item(["Conversion therapy"], CT),
        item(["SSA"], SSA),
        item(["Reparative therapy", "reorientation therapy", "ex-gay therapy"], SHARED, "P2"),
        item(["Exodus International"], EXODUS, "P2", "the APA"),
        item(["Healing"], "a paraphrase the text does not contain at all"),
        item(["a heading that is far too long to be a term in any glossary of this or any other kind"], CT),
    ]}


def reply_b():
    return {"definitions": [
        item(["conversion therapy:"], "Any practice that tries to change a person's sexual orientation"),
        item(["Same-sex attraction"], SSA),                       # the same words, another term: disputed
        item(["Reparative therapy", "reorientation therapy"], SHARED, "P2"),
        item(["Exodus International"], EXODUS, "P2", "the WHO"),  # a body the text does not name: dropped
    ]}


def rows(conn, model=None):
    sql = ("SELECT d.*, u.quote, u.speaker, u.quoted_party, u.attribution_mode, u.review_state AS usage_state, r.model"
           " FROM definition d JOIN usage u ON u.id = d.usage_id JOIN run r ON r.id = d.run_id")
    out = [dict(r) for r in conn.execute(sql + (" WHERE r.model = ?" if model else ""), (model,) if model else ())]
    return {r["term"].casefold(): r for r in out}


def test_terms_are_cleaned_and_looked_up_by_their_forms():
    assert definitions.clean_term(" * Conversion therapy: ") == "Conversion therapy"
    assert definitions.term_forms("Gender Identity Change Efforts (GICE)") == [
        "gender identity change efforts (gice)", "gender identity change efforts", "gice"]
    assert definitions.term_key("Gender Identity Change Efforts (GICE)") == "gender identity change efforts"
    assert definitions.term_key("Ex-gay") == "ex gay"


def test_terms_link_to_the_lexicon_by_their_parts_and_only_to_registry_entities(conn):
    with conn:
        conn.execute("INSERT INTO run(id, role, model, started_at) VALUES ('run_r', 'reading', 'reader-a', ?)", (NOW,))
        conn.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES"
                     " ('ent_butch', 'event', 'Butch', 'butch', ?)", (NOW,))
        db.record_decision(conn, actor_kind="model", actor_id="reader-a", run_id="run_r", action="propose",
                           target_table="entity", target_id="ent_butch", reason="New event named in the source.")
    names = definitions.Names(conn)
    assert names.resolve("SSA or Same-sex attraction") == ("term:ssa", None)
    assert names.resolve("SSA / conversion therapy") == (None, None)      # two concepts: no link
    assert names.resolve("Exodus International") == (None, "ent_exodus")  # a registry entity
    assert names.resolve("Butch") == (None, None)                         # a reader's own entity: never


def test_definitions_are_located_attributed_and_linked_by_software(conn):
    client = FakeClient([reply_a()])
    result = definitions.define_sources(conn, client, A, [SID])
    counts = result["counts"]
    assert counts["definitions"] == 6 and counts["usages"] == 4 and counts["shared_usages"] == 1
    assert counts["definitions_unlocated"] == 1 and counts["terms_too_long"] == 1
    assert client.unloaded == ["reader-a"] and len(client.calls) == 1
    assert "Publisher: Example Org" in client.calls[0]["messages"][1]["content"]
    got = rows(conn)
    assert got["conversion therapy"]["quote"] == CT and got["conversion therapy"]["concept_id"] == "term:conversion-therapy"
    assert got["ssa"]["concept_id"] == "term:ssa" and got["ssa"]["speaker"] == "Example Org"
    assert got["ssa"]["attribution_mode"] == "editorial_narration" and got["ssa"]["shared"] == 0
    shared = [got[t] for t in ("reparative therapy", "reorientation therapy", "ex-gay therapy")]
    assert len({r["usage_id"] for r in shared}) == 1 and all(r["shared"] == 1 for r in shared)
    assert shared[0]["concept_id"] == "term:reparative-therapy" and shared[1]["concept_id"] is None
    assert shared[2]["concept_id"] == "term:ex-gay-movement"        # a held wording still names its concept
    exodus = got["exodus international"]
    assert exodus["entity_id"] == "ent_exodus" and exodus["concept_id"] is None
    assert exodus["quoted_party"] == "the APA" and exodus["attribution_mode"] == "reported_speech"
    # the term is the exact slice where it is printed: the headword before its explanation
    ct = got["conversion therapy"]
    passage = conn.execute("SELECT text FROM passage WHERE id = ?", (ct["term_passage_id"],)).fetchone()[0]
    assert passage[ct["term_start"]:ct["term_end"]] == "Conversion therapy" and ct["term_start"] == TEXT_1.index("Conversion")
    run = conn.execute("SELECT * FROM run WHERE model = 'reader-a'").fetchone()
    assert run["role"] == "extraction" and run["outcome"] == "succeeded" and run["prompt_version"] == "definitions-v1"
    assert json.loads(run["inputs"])["unlocated_examples"][0]["terms"] == ["Healing"]
    assert conn.execute("SELECT COUNT(*) FROM decision WHERE action = 'propose' AND target_table = 'definition'"
                        ).fetchone()[0] == 6
    with pytest.raises(sqlite3.IntegrityError):   # a term that is not the passage's own slice is refused
        conn.execute("INSERT INTO definition(id, usage_id, source_id, term, normalized_term, term_passage_id, term_start,"
                     " term_end, run_id, created_at) VALUES ('def_x', ?, ?, 'Glossarx', 'glossarx', 'p1', 0, 8, ?, ?)",
                     (ct["usage_id"], SID, ct["run_id"], NOW))


def test_the_rule_agrees_holds_and_disputes_term_by_term_and_runs_again_safely(conn):
    definitions.define_sources(conn, FakeClient([reply_a()]), A, [SID])
    second = definitions.define_sources(conn, FakeClient([reply_b()]), B, [SID])
    assert second["counts"]["attribution_not_in_text"] == 1
    assert rows(conn, "reader-b")["exodus international"]["quoted_party"] is None
    first = definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    counts = first["counts"]
    # agreed: conversion therapy (the shorter copy lies inside the longer), the two shared terms, Exodus
    assert counts["two_readers_agree"] == 8 and counts["usages_merged"] == 3
    assert counts["readers_disagree"] == 2 and counts["one_reader"] == 1
    a, b = rows(conn, "reader-a"), rows(conn, "reader-b")
    assert b["conversion therapy"]["review_state"] == "superseded" and b["conversion therapy"]["usage_state"] == "superseded"
    assert a["conversion therapy"]["review_state"] == "proposed"
    assert a["ssa"]["review_state"] == b["same-sex attraction"]["review_state"] == "disputed"
    assert b["reparative therapy"]["usage_state"] == "superseded"      # all of its rows were merged
    held = conn.execute("SELECT confidence FROM assessment WHERE target_id = ? AND current = 1",
                        (a["ex-gay therapy"]["id"],)).fetchone()[0]
    assert held == "one_reader"
    again = definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    assert again["counts"] == counts
    assert conn.execute("SELECT COUNT(*) FROM assessment WHERE current = 1 AND target_table = 'definition'"
                        ).fetchone()[0] == 11
    assert rows(conn, "reader-b")["same-sex attraction"]["review_state"] == "disputed"


def test_a_ruling_is_never_undone_by_comparing_again(conn):
    definitions.define_sources(conn, FakeClient([reply_a()]), A, [SID])
    definitions.define_sources(conn, FakeClient([reply_b()]), B, [SID])
    definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    ssa = rows(conn, "reader-a")["ssa"]
    with conn:
        conn.execute("UPDATE definition SET review_state = 'confirmed' WHERE id = ?", (ssa["id"],))
        db.record_decision(conn, actor_kind="researcher", actor_id="sergio", action="confirm",
                           target_table="definition", target_id=ssa["id"], reason="SSA is the headword.",
                           previous_state={"review_state": "disputed"}, new_state={"review_state": "confirmed"})
    result = definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    assert result["counts"]["kept_reviewed"] == 1
    assert rows(conn, "reader-a")["ssa"]["review_state"] == "confirmed"


def test_reading_again_supersedes_the_earlier_run_and_read_sources_are_skipped(conn):
    definitions.define_sources(conn, FakeClient([reply_a()]), A, [SID])
    skipped = definitions.define_sources(conn, FakeClient([]), A, [SID])
    assert skipped["counts"] == {"already_read": 1}
    definitions.define_sources(conn, FakeClient([{"definitions": [item(["SSA"], SSA)]}]), A, [SID], again=True)
    states = dict(conn.execute("SELECT d.term, d.review_state FROM definition d JOIN run r ON r.id = d.run_id"
                               " ORDER BY r.started_at"))
    assert conn.execute("SELECT COUNT(*) FROM definition WHERE review_state = 'superseded'").fetchone()[0] == 6
    assert states["SSA"] == "proposed"
    runs = definitions.current_runs(conn, SID, ["reader-a"])
    assert len(runs) == 1 and json.loads(runs[0]["inputs"])["counts"]["definitions"] == 1


def test_a_cut_off_reply_is_asked_again_in_halves_and_a_failing_source_does_not_stop_the_batch(conn):
    halves = [{"definitions": [item(["SSA"], SSA)]}, {"definitions": [item(["Exodus International"], EXODUS, "P2")]}]
    result = definitions.define_sources(conn, FakeClient(["truncate"] + halves), A, [SID])
    assert result["counts"]["definitions"] == 2 and result["calls"] == 3
    other = source_id_for("https://example.org/other")
    with conn:
        conn.execute("INSERT INTO source(id, url, created_at) VALUES (?, 'https://example.org/other', ?)", (other, NOW))
    failing = definitions.define_sources(conn, FakeClient([RuntimeError("down"), RuntimeError("down again")]), B,
                                         [SID, other])
    assert failing["counts"]["failed_sources"] == 1 and failing["counts"]["no_text"] == 1
    assert conn.execute("SELECT outcome FROM run WHERE model = 'reader-b'").fetchone()[0] == "failed"


def test_the_report_puts_each_concept_s_definitions_side_by_side_and_lists_candidates(conn):
    definitions.define_sources(conn, FakeClient([reply_a()]), A, [SID])
    definitions.define_sources(conn, FakeClient([reply_b()]), B, [SID])
    definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    text = definitions.report_markdown(conn, [SID], ["reader-a", "reader-b"])
    assert "### conversion therapy (`term:conversion-therapy`): 1" in text
    assert "(held wording)" in text
    assert "| reorientation therapy | 1 |" in text           # agreed, in no lexicon label: a candidate
    assert "## Disputed" in text and "Same-sex attraction" in text
    assert "## Registry names" in text and "Exodus International" in text


def test_v2_a_term_written_as_a_list_agrees_with_the_names_the_other_reader_gave_one_by_one(conn):
    assert definitions.same_term("Intersexuality", "Intersexuality or Disorders of Sexual Development")
    assert definitions.same_term("post-op", "Gender-bender, gender blender, pre-op, post-op, and more")
    assert definitions.same_term("+", "the + in LGBTQ+")
    assert not definitions.same_term("SSA", "Same-sex attraction")
    definitions.define_sources(conn, FakeClient([reply_a()]), A, [SID])
    listed = {"definitions": [item(["Reparative therapy, reorientation therapy and ex-gay therapy"], SHARED, "P2")]}
    definitions.define_sources(conn, FakeClient([listed]), B, [SID])
    result = definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    a = rows(conn, "reader-a")
    agreed = {t for t in ("reparative therapy", "reorientation therapy", "ex-gay therapy")
              if conn.execute("SELECT confidence FROM assessment WHERE target_id = ? AND current = 1",
                              (a[t]["id"],)).fetchone()[0] == "two_readers_agree"}
    assert len(agreed) == 3 and result["counts"]["usages_merged"] == 1 and "readers_disagree" not in result["counts"]
    assert rows(conn, "reader-b")["reparative therapy, reorientation therapy and ex-gay therapy"]["review_state"] == "superseded"


def test_v2_two_names_in_a_list_are_not_one_term():
    assert not definitions.same_term("Gender and Sexuality Alignment Therapy",
                                     "Gender and Sexual Orientation Adjustment Therapy")
    assert not definitions.same_term("Conversion Counseling", "Same-Sex Attraction Conversion Counseling", inside=False)
    assert definitions.term_parts("Reparative therapy, reorientation therapy and ex-gay therapy") >= {
        "reparative therapy", "reorientation therapy", "ex gay therapy"}


def _kinds(**answers):
    return {"items": {k: {"kind": kind, "refers_to": refers} for k, (kind, refers) in answers.items()}}


def test_kind_pass_names_list_sentences_and_sets_only_what_both_readers_give(conn):
    from archive import researcher
    definitions.define_sources(conn, FakeClient([reply_a()]), A, [SID])
    definitions.define_sources(conn, FakeClient([reply_b()]), B, [SID])
    definitions.compare(conn, [SID], primary_model="reader-a", second_model="reader-b")
    items = definitions.kind_items(conn, SID, ["reader-a", "reader-b"])
    assert [len(it["rows"]) for it in items] == [1, 1, 3, 1, 1]   # the shared explanation is asked about once
    with conn:   # a ruling the rule must keep
        run = researcher.start_run(conn, "test")
        ssa = rows(conn, "reader-a")["ssa"]["id"]
        researcher.rule(conn, run, "definition", ssa, "edit", reason="He said so.", fields={"kind": "defines"})
    client_a = FakeClient([_kinds(D1=("defines", ""), D2=("names", "x"), D3=("names", "conversion therapy"),
                                  D4=("defines", ""), D5=("defines", ""))])
    first = definitions.answer_kinds(conn, client_a, A, [SID], models=["reader-a", "reader-b"])
    assert "Items:" in client_a.calls[0]["messages"][1]["content"] and "⟦" in client_a.calls[0]["messages"][1]["content"]
    second = definitions.answer_kinds(conn, FakeClient([_kinds(D1=("names", "gay cure"), D2=("names", ""),
                                                               D3=("names", "conversion therapy"), D4=("defines", ""),
                                                               D5=("defines", ""))]), B, [SID], models=["reader-a", "reader-b"])
    assert first["counts"]["refers_to_not_in_text"] == 1 and second["counts"]["refers_to_not_in_text"] == 1
    result = definitions.apply_kind_rule(conn, [SID], models=["reader-a", "reader-b"])
    assert result["counts"]["readers_differ"] == 1 and result["counts"]["kept_ruled_on"] == 1
    got = rows(conn, "reader-a")
    assert got["conversion therapy"]["kind"] is None                       # the readers differ: not settled
    for term in ("reparative therapy", "reorientation therapy", "ex-gay therapy"):
        assert got[term]["kind"] == "names" and got[term]["refers_to"] == "conversion therapy"
        assert got[term]["referent_concept_id"] == "term:conversion-therapy"
    assert got["exodus international"]["kind"] == "defines" and got["ssa"]["kind"] == "defines"
    again = definitions.apply_kind_rule(conn, [SID], models=["reader-a", "reader-b"])
    assert again["counts"].get("set:names", 0) == 0 and again["counts"]["unchanged"] >= 4
    text = definitions.report_markdown(conn, [SID], ["reader-a", "reader-b"])
    assert "### Named as a form of: conversion therapy (3)" in text
    assert "### conversion therapy (`term:conversion-therapy`): 1" in text   # its own definition, not the names


def test_an_abbreviation_is_found_strictly_and_listed_apart_from_the_names():
    row = lambda term, quote, kind="defines", refers_to=None: {"term": term, "quote": quote, "kind": kind,
                                                               "refers_to": refers_to}
    found = lambda *a, **k: (lambda x: x and (x["short"], x["full"], x["how"]))(definitions.abbreviation(row(*a, **k)))
    assert found("Sex Reassignment Surgery (SRS)", "Surgery to …") == ("SRS", "Sex Reassignment Surgery", "printed")
    assert found("Disorders of sex development (DSDs)", "…") == ("DSD", "Disorders of sex development", "printed")
    assert found("SOGI", "Sexual Orientation and Gender Identity. Refers to the two …") == (
        "SOGI", "Sexual Orientation and Gender Identity", "opens")
    assert found("AHF", '"AHF" refers to "adult human female"') == ("AHF", "adult human female", "opens")
    assert found("HOW", "Husbands Out to\nWives, a group for …") == ("HOW", "Husbands Out to Wives", "opens")
    assert found("SRS", "an acronym for sex reassignment surgery.", "names", "sex reassignment surgery") == (
        "SRS", "sex reassignment surgery", "named")
    assert found("ace", "abbreviation for the asexual spectrum.", "names", "asexual spectrum") == (
        "ace", "asexual spectrum", "named")   # not an acronym: counted because the text says so
    assert found("FAAB", "an acronym that stands for “female-assigned at birth.”", "names",
                 "an acronym that stands for “female-assigned at birth.”") == ("FAAB", "female-assigned at birth", "named")
    # not abbreviations: a list named as forms of something; an acronym said to *refer to* a community;
    # a definition that does not open with the full form
    assert found("pray the gay away", "all refer to the same harmful practice: conversion therapy", "names",
                 "conversion therapy") is None
    assert found("LGBTIQ+", "the most frequently used acronym to refer to the diverse SOGIESC community.", "names",
                 "diverse SOGIESC community") is None
    assert found("SSA", "Same-sex attraction, the term ex-gay ministries use for …") == (
        "SSA", "Same-sex attraction", "opens")
    assert found("GD", "Gender identity that differs from …") is None   # the full form must end there
    assert found("LARP", "LARPing (Live Action Role Playing) is …") == ("LARP", "Live Action Role Playing", "opens")
