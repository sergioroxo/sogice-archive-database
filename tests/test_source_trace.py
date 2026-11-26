"""scripts/source_trace.py: what the pipeline did to a source and what it found (no model, read-only)."""
import json
import re
import sys
from pathlib import Path

import pytest

from archive import db
from archive.match import run_match
from archive.passages import sha256_text
from archive.seeds import normalize_label

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import source_trace as st  # noqa: E402

NOW = "2026-11-20T12:00:00Z"
LATER = "2026-11-21T12:00:00Z"
READ, MATCHED, FAILED, SCANNED, MERGED = "src_read", "src_matched", "src_failed", "src_scanned", "src_merged"
TEXT = ('Jan Smith, director of Hope Ministries, said: "We offered conversion therapy [sic] to homosexuals." '
        "Critics say it harms people. Мария Иванова said: «Конверсионная терапия — это насилие».")
MATCHED_TEXT = "Hope Ministries ran conversion therapy weekends for years."
MODELS = """ollama:
  base_url: http://127.0.0.1:11434
roles:
  reading:
    model: reader-a
  reading_second:
    model: reader-b
  audit:
    model: reader-a
  embedding:
    model: embed
    dimensions: 8
  stance:
    model: stance-a
  stance_second:
    model: stance-b
  tagging:
    model: tagger-a
  tagging_second:
    model: tagger-b
  definitions:
    model: defs-a
  definitions_second:
    model: defs-b
"""


def _source(c, sid, text=None, *, flags="[]", language="en", merged_into=None):
    c.execute("INSERT INTO source(id, url, title, language, merged_into, created_at) VALUES (?,?,?,?,?,?)",
              (sid, f"https://example.org/{sid}", f"Title of {sid}", language, merged_into, NOW))
    if text is None:
        return
    c.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, extraction_tool,"
              " text_sha256, quality_flags, created_at) VALUES (?,?,?, 'x', 'text/html', 'wayback', 'trafilatura', ?,?,?)",
              (f"v_{sid}", sid, sha256_text(sid), sha256_text(text), flags, NOW))
    if text and flags == "[]":
        c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                  " created_at) VALUES (?,?, 1, 0, ?,?,?,?,?)",
                  (f"p_{sid}", f"v_{sid}", len(text), text, sha256_text(text), language, NOW))


def _usage(c, uid, quote, run, *, speaker=None, stance="describes", state="proposed", entity=None, sid=READ):
    start = TEXT.index(quote)
    c.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, entity_id, speaker, stance,"
              " found_by, run_id, created_at, review_state) VALUES (?,?,?,?,?,?,?,?,?, 'model', ?,?,?)",
              (uid, f"p_{sid}", start, start + len(quote), quote, sha256_text(quote), entity, speaker, stance, run,
               NOW, state))


def _run(c, rid, role, *, model=None, prompt=None, inputs=None, outcome="succeeded", started=NOW, error=None):
    c.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome, finished_at, error)"
              " VALUES (?,?,?,?,?,?,?,?,?)",
              (rid, role, model, prompt, json.dumps(inputs or {}), started, outcome, started, error))


def _assess(c, table, target, confidence, counterpart=None):
    c.execute("INSERT INTO assessment(id, run_id, source_id, target_table, target_id, counterpart_id, confidence,"
              " readers, proposed_by, created_at) VALUES (?, 'run_rec', ?,?,?,?,?, '[]', '[]', ?)",
              (f"as_{table}_{target}", READ, table, target, counterpart, confidence, LATER))


def _answer(c, run, model, usage, position):
    db.record_decision(c, actor_kind="model", actor_id=model, run_id=run, action="audit", target_table="usage",
                       target_id=usage, audit_verdict="pass", reason=f"stance-v1: position {position}, ban none",
                       new_state={"position": position, "ban": "none", "direction": None})


@pytest.fixture
def setup(tmp_path):
    path = tmp_path / "a.db"
    c = db.connect(path)
    db.init_db(c)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"allowed_short_acronyms": {}, "context_required": {}}))
    models = tmp_path / "models.yaml"
    models.write_text(MODELS)
    with c:
        for cid, scheme, pref in (("term:ct", "term", "Conversion Therapy"), ("term:homosexual", "term", "Homosexual"),
                                  ("cluster:ssa", "cluster", "SSA-Rhetoric")):
            c.execute("INSERT INTO concept(id, scheme, pref_label, created_at) VALUES (?,?,?,?)", (cid, scheme, pref, NOW))
            c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at)"
                      " VALUES (?,?,?,?, 'en', 'pref', ?)", (f"l_{cid}", cid, pref, normalize_label(pref), NOW))
        # a wording held for verification: listed on its concept, never matched
        c.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind, created_at,"
                  " review_state) VALUES ('l_held', 'term:homosexual', 'homosexuals', 'homosexuals', 'en', 'alt', ?,"
                  " 'disputed')", (NOW,))
        for eid, kind, label in (("organization:hope", "organization", "Hope Ministries"),
                                 ("person:jan", "person", "Jan Smith")):
            c.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES (?,?,?,?,?)",
                      (eid, kind, label, normalize_label(label), NOW))
        c.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                  " VALUES ('ev_hope', 'organization:hope', 'Hope Ministries', 'hope ministries', 'pref', ?)", (NOW,))

        _source(c, READ, TEXT)
        _source(c, MATCHED, MATCHED_TEXT)
        _source(c, FAILED)
        _source(c, SCANNED, "", flags='["needs_ocr", "no_text"]')
        _source(c, MERGED, merged_into=MATCHED)
        c.execute("INSERT INTO source_target(id, source_id, route, url, created_at)"
                  " VALUES ('t_failed', ?, 'live_fetch', 'https://example.org/src_failed', ?)", (FAILED, NOW))
        c.execute("INSERT INTO fetch_attempt(id, target_id, attempt, route, requested_url, outcome, created_at)"
                  " VALUES ('fa_1', 't_failed', 1, 'live_fetch', 'https://example.org/src_failed', 'blocked', ?)", (NOW,))

        for rid, model in (("run_a", "reader-a"), ("run_b", "reader-b")):
            _run(c, rid, "reading", model=model, prompt="read-v4", inputs={"source_id": READ})
        _run(c, "run_b_failed", "reading", model="reader-b", prompt="read-v4", inputs={"source_id": MATCHED},
             outcome="failed", error="past three times its time budget")
        quote_1 = '"We offered conversion therapy [sic] to homosexuals."'
        _usage(c, "s1", quote_1, "run_a", speaker="Jan Smith", stance="endorses")
        _usage(c, "s1b", quote_1, "run_b", speaker="Jan Smith", stance="endorses", state="superseded")
        _usage(c, "s2", "Critics say it harms people.", "run_a", speaker="unknown", stance="reports")
        _usage(c, "s3", "«Конверсионная терапия — это насилие»", "run_a", speaker="Мария Иванова",
               stance="criticizes", state="disputed")
        _usage(c, "s3b", "«Конверсионная терапия — это насилие»", "run_b", speaker="Jan Smith", stance="endorses",
               state="disputed")
        _usage(c, "m_a", "Jan Smith", "run_a", entity="person:jan")
        _usage(c, "m_b", "Jan Smith", "run_b", entity="person:jan")
        for rel, subject, rtype, obj, obj_id, evidence, state in (
                ("rel_1", "Jan Smith", "employed_by", "Hope Ministries", "organization:hope", "s1", "proposed"),
                ("rel_2", "Jan Smith", "cites", "Some Book", None, "s2", "confirmed"),
                ("rel_3", "Hope Ministries", "operated_by", "Mystery Org", None, "s2", "proposed")):
            c.execute("INSERT INTO relation(id, subject_entity_id, subject_label, type, object_entity_id, object_label,"
                      " evidence_state, review_state, created_at) VALUES (?,?,?,?,?,?, 'located', ?, ?)",
                      (rel, "person:jan" if subject == "Jan Smith" else "organization:hope", subject, rtype, obj_id,
                       obj, state, NOW))
            c.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES (?,?)", (rel, evidence))

        _run(c, "run_rec", "other", inputs={"job": "reconcile", "rule": "reconcile/v3"}, started=LATER)
        _assess(c, "usage", "s1", "two_readers_agree", "s1b")
        _assess(c, "usage", "s1b", "two_readers_agree", "s1")
        _assess(c, "usage", "s2", "one_reader")
        _assess(c, "usage", "s3", "readers_disagree", "s3b")
        _assess(c, "usage", "s3b", "readers_disagree", "s3")
        _assess(c, "relation", "rel_1", "two_readers_agree")
        _assess(c, "relation", "rel_2", "one_reader")
        _assess(c, "relation", "rel_3", "one_reader")
        _run(c, "run_rules", "other", inputs={"job": "rules"}, started=LATER)
        db.record_decision(c, actor_kind="model", actor_id="rule:relations/v1", run_id="run_rules", action="confirm",
                           target_table="relation", target_id="rel_2", reason="A citation the text states.")

        for rid, model in (("run_st_a", "stance-a"), ("run_st_b", "stance-b")):
            _run(c, rid, "audit", model=model, prompt="stance-v1", inputs={"job": "stance"}, started=LATER)
        for usage, position in (("s1", "for"), ("s2", "neither"), ("s3", "against")):
            _answer(c, "run_st_a", "stance-a", usage, position)
        for usage, position in (("s1", "for"), ("s2", "neither")):   # stance-b has not answered s3 yet
            _answer(c, "run_st_b", "stance-b", usage, position)

        for rid, model in (("run_tag_a", "tagger-a"), ("run_tag_b", "tagger-b")):
            _run(c, rid, "extraction", model=model, prompt="tag-v5", inputs={"job": "tagging", "source_id": READ},
                 started=LATER)
        for tid, usage, run, state in (("t1", "s1", "run_tag_a", "proposed"), ("t1b", "s1", "run_tag_b", "superseded"),
                                       ("t2", "s2", "run_tag_b", "proposed")):
            c.execute("INSERT INTO tag(id, usage_id, concept_id, mode, run_id, created_at, review_state)"
                      " VALUES (?,?, 'cluster:ssa', 'uses', ?,?,?)", (tid, usage, run, LATER, state))
        _assess(c, "tag", "t1", "two_readers_agree", "t1b")
        _assess(c, "tag", "t1b", "two_readers_agree", "t1")
        _assess(c, "tag", "t2", "one_reader")
    run_match(c, rules_path=rules, log=lambda line: None)
    yield {"conn": c, "db": path, "models": models, "tmp": tmp_path}
    c.close()


def _tracer(setup):
    conn = st.connect_ro(setup["db"])
    models = st.configured_models(st.load_models_config(setup["models"]))
    return conn, st.Tracer(conn, models)


def _pages(setup, ids, **kw):
    out = setup["tmp"] / "data" / "reports" / "trace"
    st.run(setup["db"], ids, out, models_config=setup["models"], log=lambda line: None, **kw)
    return out


# --------------------------------------------------------------------------- step status

def test_step_status_for_each_kind_of_source(setup):
    conn, tracer = _tracer(setup)
    got = {sid: tracer.trace(sid) for sid in (READ, MATCHED, FAILED, SCANNED, MERGED)}
    #                         preserved text lang passages match read1 read2 reconcile stance tagging review
    assert got[READ].statuses == "✓✓✓✓✓✓✓✓·✓–·"   # no definitions pass: not a glossary
    assert got[MATCHED].statuses == "✓✓✓✓✓·✗···–·"
    assert got[FAILED].statuses == "✗·········–·"
    assert got[SCANNED].statuses == "✓✗········–·"
    assert got[MERGED].statuses == "––––––––––––"
    assert got[READ].next_step == "Stance pass" and got[FAILED].next_step == "Fetched and preserved (failed)"
    steps = {s.key: s for s in got[READ].steps}
    assert "stance-b: 2/3 answered" in steps["stance"].facts and "stance-a: 3/3 answered" in steps["stance"].facts
    assert "statements: agree 1, one reader 1, disagree 1" in steps["reconcile"].facts
    assert any(f.startswith("waiting:") and "statement dispute 1" in f and "relation held 1" in f
               for f in steps["review"].facts)
    assert "rulings: rule 1" in steps["review"].facts
    assert "compared: agree 1, one tagger 1" in steps["tagging"].facts
    second = {s.key: s for s in got[MATCHED].steps}["reading_second"]
    assert any("time budget" in f for f in second.facts)
    assert {s.key: s for s in got[FAILED].steps}["preserved"].facts[0] == "attempts: blocked 1"
    assert any("Merged into" in n for n in got[MERGED].notes)
    conn.close()


def test_a_finished_stance_pass_and_a_passage_with_nothing_to_match(setup):
    c = setup["conn"]
    with c:
        _answer(c, "run_st_b", "stance-b", "s3", "against")
    conn, tracer = _tracer(setup)
    assert tracer.trace(READ).statuses[8] == "✓"
    conn.close()
    with c:   # a passage cut after the last matching run is still to match; matched again, it found nothing
        _source(c, "src_plain", "Nothing of interest here at all.")
        c.execute("UPDATE passage SET created_at = '2999-01-01T00:00:00Z' WHERE id = 'p_src_plain'")
    conn, tracer = _tracer(setup)
    matching = {s.key: s for s in tracer.trace("src_plain").steps}["matching"]
    assert matching.status == st.TODO and "not matched since the passages were cut" in matching.facts
    conn.close()
    with c:
        c.execute("UPDATE passage SET created_at = ? WHERE id = 'p_src_plain'", (NOW,))
    conn, tracer = _tracer(setup)
    matching = {s.key: s for s in tracer.trace("src_plain").steps}["matching"]
    assert matching.status == st.DONE and "nothing found" in matching.facts
    conn.close()


# --------------------------------------------------------------------------- tiers

def test_tiers_on_every_node_and_relation(setup):
    conn, tracer = _tracer(setup)
    trace = tracer.trace(READ)
    items = trace.items
    assert items["term:ct"].tier == st.HIGH and items["term:ct"].exact == 1            # exact match, wording not held
    assert items["organization:hope"].tier == st.HIGH                                  # exact match of a name
    assert items["person:jan"].tier == st.HIGH and items["person:jan"].readers == {"reader-a", "reader-b"}
    speakers = {it.label: it for it in items.values() if it.kind == "speaker"}
    assert speakers["Jan Smith"].tier == st.HIGH                                       # two readers agree
    assert speakers["unknown"].tier == st.ONE                                          # one reader only
    assert speakers["Мария Иванова"].tier == st.DISPUTED                               # readers disagree
    assert sum(it.count for it in speakers.values()) == 3                              # each statement once
    links = {lk.id: lk for lk in trace.links}
    assert links["rel_1"].tier == st.HIGH
    assert links["rel_2"].tier == st.HIGH and links["rel_2"].ruled.startswith("rule")  # confirmed by a rule
    assert links["rel_3"].tier == st.ONE and not links["rel_3"].ruled                  # held until reviewed
    tag_item = items["tag:cluster:ssa:uses"]
    assert tag_item.tiers[st.HIGH] == 1 and tag_item.tiers[st.ONE] == 1 and tag_item.count == 2   # t1b superseded
    # held wordings: never found, but said to exist
    assert "term:homosexual" not in items
    assert [(h["label"], h["count"]) for h in trace.held] == [("homosexuals", 1)] and trace.held_total == 1
    conn.close()


def test_the_page_shows_tiers_and_keeps_held_wordings_out_of_the_found(setup):
    out = _pages(setup, [READ])
    page = (out / f"{READ}.md").read_text(encoding="utf-8")
    found = re.findall(r"```mermaid\n(.*?)```", page, re.S)[1]
    assert ":::high" in found and ":::one" in found and ":::disputed" in found
    assert "employed_by, high" in found and "operated_by, one reader" in found
    assert "homosexuals" not in found and "held wordings: 1 in the text" in found and ":::held" in found
    assert "not counted as found" in page and "| homosexuals | Homosexual | 1 |" in page


def test_the_node_cap_lists_the_rest_under_the_diagram(setup):
    out = _pages(setup, [READ], max_nodes=2)
    page = (out / f"{READ}.md").read_text(encoding="utf-8")
    found = re.findall(r"```mermaid\n(.*?)```", page, re.S)[1]
    assert len(re.findall(r"^  n\d+[\[(\{/]", found, re.M)) == 2
    assert "Not drawn (" in page and "the diagram shows the 2 largest" in page
    assert "### Relations" in page and "Some Book" in page   # the table keeps every fact


# --------------------------------------------------------------------------- escaping

HOSTILE = ['He said "cure" [sic] {x} (y) <script>alert(1)</script>', "C# & #35; `code` %% --> end; |pipe| ::: ]]",
           "Конверсионная терапия", "العلاج ‏ التحويلي", "转化治疗", "emoji 🙏 and\nnew line\ttab"]


def _decode(text):
    return re.sub(r"#(\d+);", lambda m: chr(int(m.group(1))), text)


@pytest.mark.parametrize("value", HOSTILE)
def test_mermaid_labels_are_ascii_and_decode_back(value):
    out = st.mermaid_text(value, limit=500)
    assert out.isascii()
    assert not set(out) & set('"[]{}()<>|`%&\n\t')
    assert re.sub(r"#\d+;", "", out).count("#") == 0          # '#' only starts an entity code
    expected = " ".join("".join(ch for ch in value if ch != "‏").split())
    assert _decode(out) == expected


def test_labels_are_trimmed_and_markdown_cells_escaped():
    assert _decode(st.mermaid_text("x" * 100, limit=10)) == "x" * 9 + "…"
    cell = st.md('a | b <script> `c` *d* [e](f)')
    assert "|" not in cell.replace("\\|", "") and "<" not in cell.replace("\\<", "")
    assert cell.startswith("a \\| b") and "\\`c\\`" in cell
    assert len(st.trim("y" * 300)) == st.QUOTE_CHARS


def test_the_page_escapes_names_and_quotes(setup):
    out = _pages(setup, [READ])
    page = (out / f"{READ}.md").read_text(encoding="utf-8")
    for block in re.findall(r"```mermaid\n(.*?)```", page, re.S):
        assert block.isascii()
        for line in block.splitlines():   # a quoted label never holds a raw quote
            assert line.count('"') % 2 == 0
    assert st.mermaid_text("Мария Иванова") in page   # the speaker, as entity codes
    assert "Мария Иванова" in page                     # and readable in the table


def test_the_marker_survives_a_title_that_ends_a_comment(setup):
    c = setup["conn"]
    with c:
        c.execute("UPDATE source SET title = 'A --> B -- C' WHERE id = ?", (READ,))
    out = _pages(setup, [READ])
    first = (out / f"{READ}.md").read_text(encoding="utf-8").splitlines()[0]
    assert first.count("-->") == 1 and first.endswith("-->")
    assert st.read_marker(out / f"{READ}.md")["title"] == "A --> B -- C"


# --------------------------------------------------------------------------- writing

def _files(root):
    return {p for p in root.rglob("*") if p.is_file()}


def test_nothing_is_written_outside_the_output_folder(setup):
    before = _files(setup["tmp"])
    db_bytes = setup["db"].read_bytes()
    decisions = setup["conn"].execute("SELECT count(*) FROM decision").fetchone()[0]
    out = _pages(setup, [READ, MATCHED, FAILED])
    new = _files(setup["tmp"]) - before
    assert new == {out / f"{READ}.md", out / f"{MATCHED}.md", out / f"{FAILED}.md", out / "index.md"}
    assert setup["db"].read_bytes() == db_bytes
    assert setup["conn"].execute("SELECT count(*) FROM decision").fetchone()[0] == decisions


@pytest.mark.parametrize("bad", ["../escape", "src/../../x", ".hidden", "a b", ""])
def test_unsafe_or_unknown_ids_stop_before_anything_is_written(setup, bad):
    before = _files(setup["tmp"])
    with pytest.raises(st.TraceError):
        _pages(setup, [READ, bad])
    with pytest.raises(st.TraceError):
        _pages(setup, [READ, "src_unknown"])
    assert _files(setup["tmp"]) == before


def test_traces_inside_the_repository_go_under_data():
    with pytest.raises(st.TraceError):
        st.check_out_dir(st.ROOT / "docs" / "trace")
    assert st.check_out_dir(st.ROOT / "data" / "reports" / "trace") == (st.ROOT / "data" / "reports" / "trace").resolve()


def test_the_database_is_opened_read_only(setup):
    conn = st.connect_ro(setup["db"])
    with pytest.raises(Exception, match="readonly"):
        conn.execute("INSERT INTO run(id, role, started_at) VALUES ('x', 'other', 'now')")
    conn.close()


def test_the_index_lists_every_page_with_one_character_per_step(setup):
    out = _pages(setup, [READ, FAILED])
    _pages(setup, [MATCHED])   # a later run adds to the index
    index = (out / "index.md").read_text(encoding="utf-8")
    assert "3 sources traced: 2 with a failed step, 3 with steps to do" in index
    assert f"| [{READ}]({READ}.md) |" in index and "`✓✓✓✓✓✓✓✓·✓–·`" in index
    assert "`✗·········–·`" in index and "`✓✓✓✓✓·✗···–·`" in index
    assert "Second reader (failed)" in index


def test_main_reads_a_sources_file_and_reports_errors(setup, capsys):
    out = setup["tmp"] / "data" / "trace"
    listing = setup["tmp"] / "sources.txt"
    listing.write_text(f"# traced\n{READ}  # read by both\n{FAILED}\n")
    args = ["--db", str(setup["db"]), "--out", str(out), "--models", str(setup["models"])]
    assert st.main(args + ["--sources-file", str(listing)]) == 0
    assert {p.name for p in out.iterdir()} == {f"{READ}.md", f"{FAILED}.md", "index.md"}
    assert st.main(args + ["--source", "src_nope"]) == 2
    assert "unknown source ids: src_nope" in capsys.readouterr().err


def test_a_glossary_read_for_definitions_shows_both_readers_and_their_comparison(setup):
    from archive import definitions
    from archive.config import RoleConfig
    from tests.test_definitions import FakeClient
    c = setup["conn"]
    with c:
        _source(c, "src_gloss", "Conversion Therapy: any attempt to change a person's sexual orientation.")
    reply = {"definitions": [{"terms": ["Conversion Therapy"], "definition": "any attempt to change a person's sexual "
                              "orientation.", "unit": "P1", "attributed_to": ""}]}
    for model in ("defs-a", "defs-b"):
        definitions.define_sources(c, FakeClient([reply]), RoleConfig(name="definitions", model=model, extra={}),
                                   ["src_gloss"])
    conn, tracer = _tracer(setup)
    step = {s.key: s for s in tracer.trace("src_gloss").steps}["definitions"]
    assert step.status == st.TODO and "not compared yet" in step.facts
    assert "defs-a: 1 definition, 1 of lexicon terms" in step.facts
    conn.close()
    definitions.compare(c, ["src_gloss"], primary_model="defs-a", second_model="defs-b")
    conn, tracer = _tracer(setup)
    step = {s.key: s for s in tracer.trace("src_gloss").steps}["definitions"]
    assert step.status == st.DONE and "compared: agree 1" in step.facts
    conn.close()
