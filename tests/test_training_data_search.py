"""scripts/training_data_search.py: forms, totals, the sampling rule, document fields, address
comparison and ticked boxes. No network: the API is replaced by a stub."""
import json
import sqlite3
import sys
from pathlib import Path

from archive import db

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import training_data_search as tds  # noqa: E402

NOW = "2026-11-26T12:00:00Z"


def test_forms_cover_case_and_leading_space_without_repeats():
    assert tds.forms("conversion therapy") == [
        " conversion therapy", " Conversion therapy", " Conversion Therapy",
        "conversion therapy", "Conversion therapy", "Conversion Therapy"]
    assert tds.forms("SOCE") == [" SOCE", " soce", "SOCE", "soce"]


def item(label, owner="c1", notation="C1", kind="term"):
    return tds.Item(kind, owner, "Owner", label, "en", notation)


def test_owner_totals_skip_a_label_that_contains_another():
    items = [item("Same-Sex Attraction"), item("Unwanted Same-Sex Attraction"), item("SSA")]
    results = {("c1", "Same-Sex Attraction"): {"total": 100},
               ("c1", "Unwanted Same-Sex Attraction"): {"total": 30},
               ("c1", "SSA"): {"total": 7}}
    assert tds.owner_totals(items, results) == {"c1": 107}


def test_every_label_found_is_sampled_except_slurs():
    assert tds.to_sample(item("reparative therapy"), {"best_count": 10})
    assert not tds.to_sample(item("x", notation="slur"), {"best_count": 10})
    assert not tds.to_sample(item("y"), {"best_count": 0})


def test_context_words_around_the_match_with_the_label_left_out():
    assert tds.in_context("he left the gay scene and joined reparative therapy groups", "reparative therapy")
    assert tds.in_context("terapia para la orientación sexual no deseada", " terapia")
    assert tds.in_context("ein Angebot gegen Homosexualität", "Angebot")
    assert not tds.in_context("SSA disability benefits and the SSA office", " SSA")
    assert not tds.in_context("a transport hub and a transfer desk", "hub")
    # the label itself does not count: a document that only repeats it is not in context
    assert not tds.in_context("Same-Sex Attraction ministries", "Same-Sex Attraction")


def test_context_share_and_specific_labels():
    docs = [{"snippet": "a", "context": True}, {"snippet": "b", "context": False},
            {"snippet": "c", "context": True}, {"failed": "HTTPError"}, {"snippet": "", "blocked": True}]
    assert tds.context_share(item("Living Waters"), docs) == 2 / 3
    assert tds.specific(item("Living Waters"), docs)
    assert not tds.specific(item("SSA"), docs[1:2])
    assert tds.context_share(item("Ex-Gay"), []) == 1.0       # names orientation itself
    assert tds.context_share(item("Courage"), [{"failed": "x"}]) is None
    assert not tds.specific(item("x", notation="slur"), docs)


def test_doc_fields_read_common_crawl_metadata():
    doc = {"documentIndex": 5, "blocked": False, "textSnippet": " a  b\nc ",
           "metadata": {"path": "ai2-llm/pretraining-data/sources/cc_all_dressed/x/shard.jsonl.zst",
                        "metadata": {"id": "u", "metadata": {"WARC-Target-URI": "http://example.org/p",
                                                             "WARC-Date": "2018-10-19T15:27:39Z"}}}}
    assert tds.doc_fields(doc) == {"url": "http://example.org/p", "crawled": "2018-10-19",
                                   "part": "cc_all_dressed", "doc": 5, "blocked": False, "snippet": "a b c"}


def test_classify_against_the_archive(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    db.init_db(conn)
    conn.execute("INSERT INTO source (id, url, created_at) VALUES ('s1', 'https://www.ministry-a.org/about/', ?)", (NOW,))
    conn.execute("INSERT INTO source (id, url, created_at) VALUES ('s2', "
                 "'https://web.archive.org/web/2008/http://old-site.org/page', ?)", (NOW,))
    conn.commit()
    keys, hosts = tds.archive_addresses(conn)
    assert tds.classify("http://ministry-a.org/about", keys, hosts) == "held"
    assert tds.classify("https://ministry-a.org/news?utm_source=x", keys, hosts) == "known site"
    assert tds.classify("http://old-site.org/page", keys, hosts) == "held"
    assert tds.classify("https://elsewhere.net/", keys, hosts) == "new site"
    assert tds.classify(None, keys, hosts) == "no address"


def test_ticked_boxes():
    sheet = "- [x] <https://a.org/1> crawled\n- [ ] <https://b.org/2>\n  - [X] https://c.org/3 x\n- [x] <https://a.org/1>"
    assert tds.ticked(sheet) == ["https://a.org/1", "https://c.org/3"]


class StubApi:
    def __init__(self, counts, documents=()):
        self.counts, self.documents, self.sent, self.bodies = counts, list(documents), 0, []

    def post(self, route, body):
        self.sent += 1
        self.bodies.append((route, body))
        if route == "count":
            n = self.counts.get(body["query"], 0)
            return {"count": n, "tokenIds": [len(body["query"])] if n else []}
        if route == "attribution":
            return {"spans": [{"text": body["response"], "length": 2, "documents": self.documents}]}
        return {}


def test_count_items_finds_the_most_frequent_form():
    api = StubApi({" reparative therapy": 40, "Reparative Therapy": 3})
    results = tds.count_items(api, [item("reparative therapy")], log=lambda _: None)
    r = results[("c1", "reparative therapy")]
    assert r["total"] == 43 and r["best_form"] == " reparative therapy" and r["best_count"] == 40
    assert {route for route, _ in api.bodies} == {"count"}


def test_sample_item_marks_documents_in_context():
    docs = [{"documentIndex": 1, "textSnippet": "a gay man tried reparative therapy", "metadata": {}},
            {"documentIndex": 2, "textSnippet": "reparative therapy for the knee", "metadata": {}}]
    api = StubApi({}, docs)
    out = tds.sample_item(api, item("reparative therapy"), {"best_form": " reparative therapy"})
    assert [d["context"] for d in out] == [True, False] and all(d["whole_label"] for d in out)
    assert api.bodies[0][1]["maximumDocumentsPerSpan"] == tds.DOCS_PER_LABEL


def test_api_cache_is_reused_and_a_dry_run_sends_nothing(tmp_path):
    cache = tmp_path / "cache.jsonl"
    key = "count " + json.dumps({"query": " x"}, sort_keys=True)
    cache.write_text(json.dumps({"key": key, "response": {"count": 2}}) + "\n")
    api = tds.Api("https://example.invalid", "idx", cache, dry_run=True)
    assert api.post("count", {"query": " x"}) == {"count": 2}
    assert api.post("count", {"query": " y"}) == {"dry_run": True}
    assert api.sent == 1


def test_load_items_takes_terms_and_curated_organisations(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    db.init_db(conn)
    rows = [("c1", "term", "Reparative Therapy", "C3"), ("c2", "term", "Ref", "reference"),
            ("c3", "term", "Bound", "boundary")]
    for cid, scheme, label, notation in rows:
        conn.execute("INSERT INTO concept (id, scheme, pref_label, notation, created_at) VALUES (?,?,?,?,?)",
                     (cid, scheme, label, notation, NOW))
        conn.execute("INSERT INTO concept_label (id, concept_id, label, normalized_label, language, kind, created_at)"
                     " VALUES (?,?,?,?,?,?,?)", ("l" + cid, cid, label, label.lower(), "en", "pref", NOW))
    for eid, desc in (("ent_seed", "A ministry"), ("ent_reader", None)):
        conn.execute("INSERT INTO entity (id, kind, label, normalized_label, description, created_at)"
                     " VALUES (?, 'organization', ?, ?, ?, ?)", (eid, eid.upper(), eid, desc, NOW))
        conn.execute("INSERT INTO entity_variant (id, entity_id, label, normalized_label, kind, created_at)"
                     " VALUES (?,?,?,?, 'pref', ?)", ("v" + eid, eid, eid.upper(), eid, NOW))
    conn.commit()
    labels = [(i.kind, i.label) for i in tds.load_items(conn)]
    assert ("term", "Reparative Therapy") in labels and ("organization", "ENT_SEED") in labels
    assert all(label not in ("Ref", "Bound", "ENT_READER") for _, label in labels)


def test_cache_keeps_documents_with_unicode_line_separators(tmp_path):
    """A document text holding U+2028 or U+0085 is written raw to the cache and must load as one row."""
    cache = tmp_path / "cache.jsonl"
    text = "first line second line\x85third"
    rows = [{"key": "count {\"query\": \"a\"}", "response": {"text": text}},
            {"key": "count {\"query\": \"b\"}", "response": {"failed": "x"}}]
    cache.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    api = tds.Api("https://api.example.org", "x", cache)
    assert api.cache == {rows[0]["key"]: {"text": text}}


def test_write_counts_with_a_concept_that_has_no_specific_label(tmp_path):
    items = [item("Living Waters", owner="lw"), item("SSA", owner="ssa")]
    results = {("lw", "Living Waters"): {"total": 5, "best_form": "Living Waters"},
               ("ssa", "SSA"): {"total": 900, "best_form": "SSA"}}
    samples = {"lw\tLiving Waters": [{"snippet": "a", "context": True}],
               "ssa\tSSA": [{"snippet": "b", "context": False}]}
    text = tds.write_counts(tmp_path, items, results, 10 ** 9, samples).read_text(encoding="utf-8")
    assert "| term | Owner | C1 | 900 | 900.000 | 0 |" in text
    assert "| Living Waters | en | Owner | C1 | 5 | `Living Waters` | 1 | 1.00 | yes |" in text
