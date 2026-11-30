"""scripts/training_data_prevalence.py: forms, documents, specificity and the estimate. No network."""
import io
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import training_data_prevalence as tdp  # noqa: E402
import training_data_search as tds  # noqa: E402

A, B = "reparative therapy", "Restored Hope Network"
DOC1 = ("He said he was gay and tried reparative therapy for years. Later reparative therapy groups "
        "joined the Restored Hope Network.")
DOC2 = "After the surgery the knee needed reparative therapy and rest."


def item(label, owner, notation="C1"):
    return tds.Item("term", owner, owner.upper(), label, "en", notation)


def sampled(text, label, nth=0):
    start = -1
    for _ in range(nth + 1):
        start = text.find(label, start + 1)
    return {"doc": hash(text) % 1000, "url": "https://example.org/" + str(len(text)), "text": text,
            "start": start, "end": start + len(label), "whole": True, "blocked": False}


def test_case_forms_plain_and_spaced():
    assert tdp.case_forms("conversion therapy", spaced=False) == [
        "conversion therapy", "Conversion therapy", "Conversion Therapy"]
    assert tdp.case_forms("SOCE", spaced=False) == ["SOCE", "soce"]
    assert tdp.case_forms("SOCE", spaced=True)[0] == " SOCE"


def test_document_reads_search_docs_output():
    doc = {"doc_ix": "7", "doc_len": "20", "disp_len": "20", "blocked": "False",
           "metadata": json.dumps({"path": "dclm-1.json.zst", "metadata": {"id": "http://ex.org/p", "metadata": {}}}),
           "spans": [["before ", None], ["Restored Hope Network", "0"], [" after", None]]}
    d = tdp.document(doc)
    assert d["url"] == "http://ex.org/p" and d["whole"] and not d["blocked"]
    assert d["text"][d["start"]:d["end"]] == "Restored Hope Network"


def test_share_uses_the_window_around_the_match():
    docs = [sampled(DOC1, A), sampled(DOC2, A), {"failed": "x"}]
    assert tdp.share(item(A, "a"), docs) == 0.5
    assert tdp.share(item("Ex-Gay", "e"), []) == 1.0


def test_estimate_counts_each_document_once():
    """Two documents: DOC1 (A twice, B once, in context) and DOC2 (A once, not in context). A sample
    proportional to occurrences must give one SOGICE document and two with a specific label."""
    items = [item(A, "a"), item(B, "b")]
    counts = {tds.sample_key(items[0]): {"total": 3, "forms": {A: 3}},
              tds.sample_key(items[1]): {"total": 1, "forms": {B: 1}}}
    samples = {tds.sample_key(items[0]): [sampled(DOC1, A), sampled(DOC1, A, 1), sampled(DOC2, A)],
               tds.sample_key(items[1]): [sampled(DOC1, B)]}
    notes = {}
    r = tdp.estimate(items, counts, samples, rng=random.Random(1), annotations=notes)
    assert r["specific_labels"] == 2
    assert abs(r["related_documents"] - 1.0) < 1e-9
    assert abs(r["any_specific_documents"] - 2.0) < 1e-9
    assert r["range"][0] <= 1.0 <= r["range"][1]
    assert notes[(tds.sample_key(items[0]), 2)] == {"related": False, "m": 1, "labels": [A]}


def test_a_label_that_is_not_specific_is_left_out():
    items = [item("SSA", "s")]
    counts = {tds.sample_key(items[0]): {"total": 1000, "forms": {"SSA": 1000}}}
    text = "Apply at the SSA office for benefits."
    samples = {tds.sample_key(items[0]): [sampled(text, "SSA")]}
    r = tdp.estimate(items, counts, samples, rng=random.Random(1))
    assert r["specific_labels"] == 0 and r["related_documents"] == 0


def test_label_pattern_starts_at_a_word():
    pattern = tdp.label_pattern(["SSA", "ssa"])
    assert len(pattern.findall("SSA and ssa but not MISSAL")) == 2
    assert tdp.label_pattern(["Affirmation-Only Approach"]).search("affirmation-only Approaches") is None
    assert tdp.label_pattern(["affirmation-only approach"]).search("an affirmation-only approaches")


def test_document_puts_back_the_space_around_the_match():
    d = tdp.document({"doc_len": "5", "disp_len": "5", "spans": [["believe in an", None],
                      ["affirmation-only approach", "0"], ["are filing.", None], [".", None]]})
    assert d["text"] == "believe in an affirmation-only approach are filing.."
    assert d["text"][d["start"]:d["end"]] == "affirmation-only approach"


def test_write_documents_once_each_with_weak_labels(tmp_path):
    items = [item(A, "a")]
    key = tds.sample_key(items[0])
    samples = {key: [sampled(DOC1, A), sampled(DOC1, A, 1)]}
    notes = {(key, 0): {"related": True, "m": 2, "labels": [A]}}
    path = tmp_path / "documents.jsonl"
    tdp.write_documents(path, "pile", samples, notes)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["related"] is True and rows[0]["drawn_for"] == A


def test_corpora_come_from_the_config():
    found = tdp.corpora()
    assert "pile" in found and found["pile"]["style"] == "infini-gram"
    assert "olmo31_32b" not in found        # Ai2's style, searched by training_data_search.py


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_infini_gram_style_sends_index_and_query_type_and_an_error_fails(tmp_path, monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=0):
        sent.append((request.full_url, json.loads(request.data)))
        return Reply(json.dumps({"error": "index down"}).encode())

    monkeypatch.setattr(tds.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(tds.time, "sleep", lambda _: None)
    api = tds.Api("https://api.example.org", "v4_x", tmp_path / "c.jsonl", style="infini-gram")
    reply = api.post("count", {"query": "x"})
    assert "failed" in reply and len(sent) == 2
    assert sent[0] == ("https://api.example.org/", {"index": "v4_x", "query_type": "count", "query": "x"})


def test_change_effort_items_take_every_label_of_a_matching_concept():
    items = [item("Conversion Therapy", "ct"), item("Konversionstherapie", "ct"), item("Stonewall", "sw"),
             item("Sexual Preference", "sp"), tds.Item("organization", "ex", "Exodus", "Exodus International", "", "organization")]
    assert [i.label for i in tdp.change_effort_items(items)] == ["Conversion Therapy", "Konversionstherapie"]
    assert tdp.CHANGE_EFFORT.search("pray the gay away") and tdp.CHANGE_EFFORT.search("SOCE")
    assert not tdp.CHANGE_EFFORT.search("socket") and not tdp.CHANGE_EFFORT.search("Gender Dysphoria")


def test_report_shows_an_unavailable_corpus_and_one_without_addresses(tmp_path):
    from archive import db
    conn = db.connect(tmp_path / "a.db")
    db.init_db(conn)
    conn.close()
    for name, row in {
            "down": {"corpus": "down", "label": "Down", "tokens": 5, "unavailable": "HTTPError: HTTP Error 500"},
            "pile": {"corpus": "pile", "label": "Pile", "tokens": 10, "documents": 1000, "labels_found": 3,
                     "labels": 4, "specific_labels": 2, "related_documents": 10.0, "range": [5.0, 15.0],
                     "related_urls": [], "by_owner": {"Stonewall": 8.0, "Ex-Gay": 2.0},
                     "change_efforts": {"specific_labels": 1, "related_documents": 2.0, "range": [1.0, 3.0],
                                        "by_owner": {"Ex-Gay": 2.0}}}}.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "estimate.json").write_text(json.dumps(row), encoding="utf-8")
    text = tdp.report(tmp_path, tmp_path / "a.db").read_text(encoding="utf-8")
    assert "| Down | 5 | ? | unavailable: HTTPError: HTTP Error 500 |" in text
    assert "| Pile | 10 | 1,000 | 3 of 4 | 2 | 10 (5-15) | 10,000 | 2 (1-3) | 2,000 | no addresses |" in text
    assert "- **Pile**: Ex-Gay 2" in text
