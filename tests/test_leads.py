"""scripts/leads.py: leads for a name or a site, gathered from reuse, fingerprints, usages, relations,
definitions and the pipeline's gaps (no model, read-only). Synthetic texts only; the names are public
figures and organisations."""
import json
import random
import sqlite3
import sys
from pathlib import Path

import pytest

from archive import db, reuse
from archive.passages import sha256_text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import leads  # noqa: E402

NOW = "2026-11-24T12:00:00Z"
SYLLABLES = ["ka", "lo", "mi", "ne", "ru", "sa", "ti", "vo", "pe", "da", "ge", "hu", "jo", "bi", "fe", "zu", "wa"]
READERS = ["reader-a", "reader-b"]
EMAIL = "office@ministry-a.org"


def words(seed: int, n: int) -> str:
    r = random.Random(seed)
    out = []
    for i in range(n):
        out.append("".join(r.choice(SYLLABLES) for _ in range(r.randint(2, 3))))
        if i % 12 == 11:
            out[-1] += "."
    return " ".join(out)


ARTICLE = words(3, 80) + " the ex-gay label " + words(5, 80)
ADAPTED = " This article is adapted from Steps Out of Homosexuality by Frank Worthen (Example Press). "
NAMING = "Frank Worthen helped found Exodus International in 1976."
FURNITURE = "In memory: Frank Worthen spoke here with Exodus International.\n\n"
BOOKS = "\n• Destiny Bridge by Frank Worthen\n• Help For The Single Man by Frank Worthen\n"


class Archive:
    def __init__(self, conn):
        self.conn = conn
        self.n = 0

    def source(self, sid, url, passages, *, published=None, route="live_fetch", captured="2026-11-01T00:00:00Z",
               title=None, author=None, merged_into=None):
        self.n += 1
        self.conn.execute(
            "INSERT INTO source(id, url, title, author, published_date, published_date_certainty, merged_into,"
            " created_at) VALUES (?,?,?,?,?,?,?,?)",
            (sid, url, title, author, published, "inferred" if published else None, merged_into, NOW))
        if passages is None:
            return None
        vid = f"v_{sid}"
        self.conn.execute("INSERT INTO source_version(id, source_id, sha256, path, acquisition_route, captured_at,"
                          " text_sha256, created_at) VALUES (?,?,?, 'x', ?, ?, ?, ?)",
                          (vid, sid, f"{self.n:064d}", route, captured, sha256_text("".join(passages)), NOW))
        start = 0
        for seq, chunk in enumerate(passages, 1):
            self.conn.execute(
                "INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                " created_at) VALUES (?,?,?,?,?,?,?, 'en', ?)",
                (f"p_{sid}_{seq}", vid, seq, start, start + len(chunk), chunk, sha256_text(chunk), NOW))
            start += len(chunk)
        return vid

    def usage(self, uid, pid, needle, **cols):
        text = self.conn.execute("SELECT text FROM passage WHERE id = ?", (pid,)).fetchone()[0]
        s = text.index(needle)
        names = ["id", "passage_id", "char_start", "char_end", "quote", "quote_sha256", "created_at", *cols]
        self.conn.execute(f"INSERT INTO usage({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                          (uid, pid, s, s + len(needle), needle, sha256_text(needle), NOW, *cols.values()))

    def fingerprint(self, fid, sid, site, kind, value, snippet, place="script"):
        self.conn.execute("INSERT INTO fingerprint(id, version_id, source_id, site, kind, value, char_start, char_end,"
                          " snippet, place, created_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
                          (fid, f"v_{sid}", sid, site, kind, value, len(snippet), snippet, place, NOW))

    def run(self, rid, role, model, inputs, started=NOW):
        self.conn.execute("INSERT INTO run(id, role, model, inputs, outcome, started_at) VALUES (?,?,?,?,?,?)",
                          (rid, role, model, json.dumps(inputs), "succeeded", started))


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "a.db"
    conn = db.connect(path)
    db.init_db(conn)
    a = Archive(conn)
    with conn:
        # their article: bylined on a ministry site (1999) and a campaign site (Wayback, 2005), and carried by a
        # watchdog page that says where it is adapted from
        a.source("a1", "https://ministry-a.org/article", ["By Frank Worthen\n\n" + ARTICLE + " ", words(6, 30)],
                 published="1999-05-04", title="Ex-Gay Article")
        a.source("b1", "https://campaign-b.org/x", [words(13, 50) + "\n\nBy Frank Worthen\n\n", ARTICLE],
                 route="wayback", captured="2005-03-04T10:00:00Z")
        a.source("c1", "https://watch-c.net/q", [words(14, 30) + " " + ARTICLE + ADAPTED + words(15, 40)],
                 published="2010-01-01")
        # a book list naming two of his titles, one of which the archive holds; and the held one
        a.source("n1", "https://books-n.org/list", [words(40, 30) + BOOKS + words(41, 30) + " " + NAMING + " "
                                                    + words(42, 20) + " the ex-gay label."])
        a.source("h1", "https://library-h.org/single", None, title="Help For The Single Man")
        # a passage naming him repeated word for word on three sites: page furniture, which the readers skip
        for i, sid in enumerate(("f1", "g1", "k1")):
            a.source(sid, f"https://site-{sid}.org/t", [words(20 + i, 40) + "\n\n", FURNITURE, words(30 + i, 40)])
        # a page printed as his, never fetched
        a.source("p1", "https://ministry-a.org/missing", None, author="Frank Worthen", title="Missing Page")
        # sites for the fingerprints
        a.source("pp1", "https://partner-p.org/", [words(50, 30)])
        a.source("dd1", "https://dir-d.org/", [words(51, 30)])
        a.source("wp1", "https://someone.wordpress.com/", [words(52, 30)])
        for eid, kind, label in (("ent_fw", "person", "Frank Worthen"),
                                 ("organization:exodus-international", "organization", "Exodus International"),
                                 ("ent_lia", "organization", "Love In Action"),
                                 ("ent_doc", "publication", "Kamelo Report")):
            conn.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES (?,?,?,?,?)",
                         (eid, kind, label, label.casefold(), NOW))
        conn.execute("INSERT INTO concept(id, scheme, pref_label, notation, created_at) VALUES"
                     " ('term:ex-gay', 'term', 'Ex-Gay', 'C1', ?)", (NOW,))
        # exact matches: the term in his article and on the book list; Exodus International where he is named
        a.usage("m_term_a1", "p_a1_1", "ex-gay", concept_id="term:ex-gay", found_by="exact_match")
        a.usage("m_term_n1", "p_n1_1", "ex-gay", concept_id="term:ex-gay", found_by="exact_match")
        a.usage("m_exo_n1", "p_n1_1", "Exodus International", entity_id="organization:exodus-international",
                found_by="exact_match")
        for sid in ("f1", "g1", "k1"):
            a.usage(f"m_exo_{sid}", f"p_{sid}_2", "Exodus International",
                    entity_id="organization:exodus-international", found_by="exact_match")
        # the readers: his statement in a1, a relation citing a document and one naming his employer
        for model in READERS:
            a.run(f"run_read_{model}", "reading", model, {"source_id": "a1"})
        quote = ARTICLE.split(" the ex-gay")[0][-40:]
        a.usage("u_fw", "p_a1_1", quote, speaker="Frank Worthen", speaker_entity_id="ent_fw", stance="endorses",
                found_by="model", run_id="run_read_reader-a")
        for rid, rtype, obj, obj_id in (("rel_cites", "cites", "Kamelo Report", "ent_doc"),
                                        ("rel_job", "employed_by", "Love In Action", "ent_lia")):
            conn.execute("INSERT INTO relation(id, subject_entity_id, subject_label, type, object_entity_id,"
                         " object_label, attributed_source_id, created_at) VALUES (?, 'ent_fw', 'Frank Worthen',"
                         " ?, ?, ?, 'a1', ?)", (rid, rtype, obj_id, obj, NOW))
            conn.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES (?, 'u_fw')", (rid,))
        # definitions in his page: the current run's, and an older run's that it replaced
        definition = ARTICLE.split(" the ex-gay")[1][:30].strip()
        for rid, started, term in (("run_def_old", "2026-11-20T00:00:00Z", "Old Term"), ("run_def", NOW, "Ex-Gay")):
            a.run(rid, "extraction", "reader-a", {"job": "definitions", "source_id": "a1"}, started)
            a.usage(f"u_{rid}", "p_a1_1", definition, speaker="Frank Worthen", found_by="model", run_id=rid)
            conn.execute("INSERT INTO definition(id, usage_id, source_id, term, normalized_term, concept_id, run_id,"
                         " created_at) VALUES (?, ?, 'a1', ?, ?, ?, ?, ?)",
                         (f"d_{rid}", f"u_{rid}", term, term.casefold(),
                          "term:ex-gay" if term == "Ex-Gay" else None, rid, NOW))
        # page code: one analytics account (medium), one contact email (weak, never printed), one platform's
        a.fingerprint("f_ga_a", "a1", "ministry-a.org", "google_analytics_account", "UA-1234567", "UA-1234567-1")
        a.fingerprint("f_ga_p", "pp1", "partner-p.org", "google_analytics_account", "UA-1234567", "UA-1234567-3")
        a.fingerprint("f_em_a", "a1", "ministry-a.org", "email", EMAIL, EMAIL, "text")
        a.fingerprint("f_em_d", "dd1", "dir-d.org", "email", EMAIL, EMAIL, "text")
        a.fingerprint("f_pl_b", "b1", "campaign-b.org", "google_analytics_account", "UA-7654321", "UA-7654321-1")
        a.fingerprint("f_pl_w", "wp1", "someone.wordpress.com", "google_analytics_account", "UA-7654321",
                      "UA-7654321-9")
    conn.close()
    return path


@pytest.fixture
def ro(archive):
    conn = leads.open_read_only(archive)
    yield conn
    conn.close()


@pytest.fixture
def result(archive):
    conn = db.connect(archive)
    out = reuse.build(conn, log=lambda m: None)
    conn.close()
    return out


def build(ro, result, query, **kw):
    return leads.Leads(ro, leads.resolve(ro, query, **kw), result, readers=READERS).build()


def every_lead(report):
    return [lead for group in report.sections.values() for lead in group]


# --------------------------------------------------------------------------- helpers

def test_resolve_name_entity_free_text_and_site(ro):
    s = leads.resolve(ro, "Frank Worthen")
    assert (s.kind, s.entity_ids, s.label) == ("name", {"ent_fw"}, "Frank Worthen")
    assert leads.resolve(ro, "Someone Unknown").how.startswith("not in the registry")
    assert leads.resolve(ro, "https://www.ministry-a.org/article").site == "ministry-a.org"
    assert leads.resolve(ro, "ministry-a.org").kind == "site"
    assert leads.resolve(ro, "x", entity="ent_lia").label == "Love In Action"


def test_parse_taken_from_and_title_before():
    p = leads.parse_taken_from("adapted from Out of Egypt", "Out of Egypt",
                               ": Leaving Lesbianism Behind by Jeanette Howard (Monarch Publications). Copyright")
    assert (p["title"], p["author"], p["holder"]) == ("Out of Egypt: Leaving Lesbianism Behind", "Jeanette Howard", False)
    assert p["quote"] == "adapted from Out of Egypt: Leaving Lesbianism Behind by Jeanette Howard"
    h = leads.parse_taken_from("Used by permission of First Stone Ministries", "First Stone Ministries", ", 1330 N.")
    assert h["holder"] and h["title"] == "First Stone Ministries" and h["author"] is None
    text = "Books\n• Steps Out of Homosexuality by Frank Worthen\nLove In Action was founded by Frank Worthen"
    assert leads.title_before(text, text.index("Frank")) == "Steps Out of Homosexuality"
    assert leads.title_before(text, text.rindex("Frank")) is None          # a sentence, not a title
    line = "Copyright © 1999 by Frank Worthen"
    assert leads.title_before(line, line.index("Frank")) is None


def test_read_only_and_reports_only_under_data(archive, tmp_path):
    conn = leads.open_read_only(archive)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("CREATE TABLE x(a)")
    conn.close()
    with pytest.raises(SystemExit):
        leads.safe_folder(leads.ROOT / "docs")
    assert leads.safe_folder(tmp_path) == tmp_path.resolve()


# --------------------------------------------------------------------------- a name

def test_texts_attributed_with_route_by_date(ro, result):
    report = build(ro, result, "Frank Worthen")
    texts = report.sections["texts"]
    top = texts[0]
    assert "a text attributed to them" in top.title and top.rank[0] == 2          # in most copies
    assert top.date == "1999-05-04" and top.earliest
    assert "earliest evidence, not proof of origin" in top.date_text()
    assert {"a1", "b1", "c1"} <= set(top.sources)
    assert top.quote and top.quote in ro.execute("SELECT text FROM passage WHERE version_id = 'v_' || ?",
                                                 (top.quote_source,)).fetchone()[0]
    route = "\n".join(top.lines)
    assert route.index("ministry-a.org") < route.index("campaign-b.org") < route.index("watch-c.net")


def test_documents_named_but_not_held(ro, result):
    report = build(ro, result, "Frank Worthen")
    docs = {lead.title: lead for lead in report.sections["documents"]}
    steps = next(lead for t, lead in docs.items() if "Steps Out of Homosexuality" in t)
    assert "by Frank Worthen" in steps.title and steps.sources == ["c1"]
    assert steps.quote == "adapted from Steps Out of Homosexuality by Frank Worthen"
    assert any("Destiny Bridge" in t for t in docs)
    assert not any("Help For The Single Man" in t for t in docs)             # source h1 has that title
    kamelo = next(lead for t, lead in docs.items() if "Kamelo Report" in t)
    assert "cites" in kamelo.why and "one reader" in kamelo.why and kamelo.sources == ["a1"]
    assert any("left out" in n for n in report.notes["documents"])


def test_sites_with_strength_platform_caveat_and_no_email(ro, result):
    report = build(ro, result, "Frank Worthen")
    sites = report.sections["sites"]
    ga = next(lead for lead in sites if "UA-1234567" in lead.title)
    assert ga.title.startswith("Medium") and "partner-p.org" in ga.why and ga.quote == "UA-1234567-1"
    platform = next(lead for lead in sites if "UA-7654321" in lead.title)
    assert "platform or provider" in platform.title and "who serves the sites, not who runs them" in platform.why
    assert sites.index(ga) < sites.index(platform)
    email = next(lead for lead in sites if "contact email" in lead.title)
    assert email.title.startswith("Weak") and email.quote is None
    text = leads.to_markdown(report)
    assert EMAIL not in text and "withheld" in text


def test_named_alongside_skips_furniture(ro, result):
    report = build(ro, result, "Frank Worthen")
    by_label = {lead.title.split(" (")[0]: lead for lead in report.sections["alongside"]}
    assert by_label["Exodus International"].sources == ["n1"]                # f1, g1, k1: furniture passage
    assert "Exodus International" in by_label["Exodus International"].quote
    assert "employed_by" in by_label["Love In Action"].why


def test_their_words_exact_matches_and_current_definitions(ro, result):
    report = build(ro, result, "Frank Worthen")
    words_ = report.sections["words"]
    term = next(lead for lead in words_ if lead.title.startswith("“Ex-Gay”"))
    assert "n1" not in term.sources and "a1" in term.sources                 # only inside their texts
    defs = [lead for lead in words_ if lead.title.startswith("Defines")]
    assert [d.title for d in defs] == ["Defines “Ex-Gay” (lexicon `term:ex-gay` “Ex-Gay”)"]   # not the old run's


def test_gaps(ro, result):
    report = build(ro, result, "Frank Worthen")
    gaps = {lead.sources[0]: lead for lead in report.sections["gaps"]}
    assert "not preserved (not fetched yet)" in gaps["p1"].why.lower() and gaps["p1"].quote is None
    assert "a1" not in gaps or "not read yet" not in gaps["a1"].why.lower()      # both readers read it
    assert "page furniture" in gaps["f1"].why
    assert "not read yet" in gaps["n1"].why.lower()


def test_every_lead_is_marked_and_quoted_with_a_date(ro, result):
    report = build(ro, result, "Frank Worthen")
    text = leads.to_markdown(report)
    heads = [line for line in text.splitlines() if line.startswith("- **")]
    assert heads and all(line.endswith(f"*{leads.LEAD}*.") for line in heads)
    for lead in every_lead(report):
        assert lead.sources and lead.date_kind
        assert lead.quote or lead.no_quote


# --------------------------------------------------------------------------- a site

def test_site_leads(ro, result):
    report = build(ro, result, "ministry-a.org")
    assert set(report.sources) == {"a1", "p1"}
    text = report.sections["texts"][0]
    assert "earliest evidence (1999-05-04)" in text.why and text.quote_source == "a1"
    assert any("UA-1234567" in lead.title for lead in report.sections["sites"])
    assert any(lead.sources == ["p1"] and "not preserved" in lead.why.lower() for lead in report.sections["gaps"])
    assert EMAIL not in leads.to_markdown(report)


def test_main_writes_the_report(archive, tmp_path, result):
    saved = reuse.save(result, tmp_path / "text-reuse-test.json.gz")
    out = tmp_path / "leads"
    assert leads.main([str("Frank Worthen"), "--db", str(archive), "--result", str(saved), "--out", str(out)]) == 0
    page = (out / "frank-worthen.md").read_text(encoding="utf-8")
    assert page.startswith("# Leads: Frank Worthen") and "## Start here" in page and EMAIL not in page
    assert leads.main(["--site", "ministry-a.org", "--db", str(archive), "--result", str(saved), "--out", str(out)]) == 0
    assert (out / "ministry-a-org.md").is_file()
