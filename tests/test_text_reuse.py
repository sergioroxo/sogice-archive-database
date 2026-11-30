"""Text reuse (archive/reuse.py): exact and near copies, furniture against circulation, merged copies,
attribution labels and the questions. Synthetic texts only: no real testimony."""
import random
import sys
from pathlib import Path

import pytest

from archive import db, reuse
from archive.passages import sha256_text

ROOT = Path(__file__).resolve().parent.parent
NOW = "2026-11-23T12:00:00Z"
SYLLABLES = ["ka", "lo", "mi", "ne", "ru", "sa", "ti", "vo", "pe", "da", "ge", "hu", "jo", "bi", "fe", "zu", "wa"]


def words(seed: int, n: int) -> str:
    """Distinct made-up prose: n words, a full stop every dozen."""
    r = random.Random(seed)
    out = []
    for i in range(n):
        out.append("".join(r.choice(SYLLABLES) for _ in range(r.randint(2, 3))))
        if i % 12 == 11:
            out[-1] += "."
    return " ".join(out)


def edit(text: str, every: int = 30) -> str:
    """A near copy: one word in every ``every`` changed, and different punctuation and case."""
    parts = text.split(" ")
    for i in range(every // 2, len(parts), every):
        parts[i] = "zzedited"
    return " ".join(parts).upper().replace(".", ";")


NAV = "Menu: " + words(1, 40) + "\n\n"
FOOT = "\n\n" + words(2, 40)
ARTICLE = words(3, 160)
QUOTE = " ".join(ARTICLE.split(" ")[60:100])
TESTIMONY = words(4, 80)


class Archive:
    def __init__(self, conn):
        self.conn = conn
        self.n = 0

    def source(self, sid, url, passages, *, published=None, route="live_fetch", captured="2026-11-01T00:00:00Z",
               merged_into=None, flags="[]", author=None, publisher=None):
        self.n += 1
        self.conn.execute(
            "INSERT INTO source(id, url, publisher, author, published_date, published_date_certainty, merged_into,"
            " created_at) VALUES (?,?,?,?,?,?,?,?)",
            (sid, url, publisher, author, published, "inferred" if published else None, merged_into, NOW))
        vid = f"v_{sid}"
        self.conn.execute("INSERT INTO source_version(id, source_id, sha256, path, acquisition_route, captured_at,"
                          " quality_flags, text_sha256, created_at) VALUES (?,?,?, 'x', ?, ?, ?, ?, ?)",
                          (vid, sid, f"{self.n:064d}", route, captured, flags, sha256_text("".join(passages)), NOW))
        start = 0
        for seq, chunk in enumerate(passages, 1):
            self.conn.execute(
                "INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                " created_at) VALUES (?,?,?,?,?,?,?, 'en', ?)",
                (f"p_{sid}_{seq}", vid, seq, start, start + len(chunk), chunk, sha256_text(chunk), NOW))
            start += len(chunk)
        return vid


@pytest.fixture
def archive(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    db.init_db(conn)
    a = Archive(conn)
    with conn:
        # one ministry site repeating its menu and footer on three pages; the article is on the first
        a.source("a1", "https://ministry-a.org/article", [NAV, ARTICLE + " ", FOOT], published="2001-05-01")
        a.source("a2", "https://ministry-a.org/about", [NAV, words(11, 200) + " ", FOOT])
        a.source("a3", "https://www.ministry-a.org/contact", [NAV, words(12, 200) + " ", FOOT])
        # a near copy on another site, with a byline; and a merged copy of the same work elsewhere
        a.source("b1", "https://campaign-b.org/x", [words(13, 50) + "\n\nBy Frank Worthen\n\n", edit(ARTICLE)],
                 route="wayback", captured="2005-03-04T10:00:00Z")
        a.source("m1", "https://mirror-d.org/x", [edit(ARTICLE)], merged_into="b1")
        # a quote on a third site, "reprinted from" an organisation, read by a reader
        a.source("c1", "https://watch-c.net/q",
                 [words(14, 60) + " " + QUOTE + " Reprinted with permission from Love In Action. " + words(15, 40)],
                 published="2010-01-01")
        # a testimony as its own passage on three sites: furniture for the matcher, circulation here
        for i, sid in enumerate(("e1", "f1", "g1")):
            a.source(sid, f"https://site-{sid}.org/t", [words(20 + i, 60) + "\n\n", TESTIMONY + " Exodus International.\n\n",
                                                         words(30 + i, 60)])
        # a bot-check page carrying the article: never compared
        a.source("x1", "https://blocked-h.org/x", [ARTICLE], flags='["challenge_page"]')
        # a page that mentions Frank Worthen in its own words, and shares nothing
        a.source("n1", "https://news-n.org/y", [words(40, 50) + " Frank Worthen founded a ministry. " + words(41, 50)])
        conn.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES"
                     " ('organization:exodus-international', 'organization', 'Exodus International',"
                     " 'exodus international', ?)", (NOW,))
        conn.execute("INSERT INTO run(id, role, model, started_at) VALUES ('run_r', 'reading', 'reader-x', ?)", (NOW,))
        text = conn.execute("SELECT text FROM passage WHERE id = 'p_c1_1'").fetchone()[0]
        qs = text.index(QUOTE)
        q = QUOTE[:60]
        conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker,"
                     " attribution_mode, stance, found_by, run_id, created_at) VALUES"
                     " ('use_r', 'p_c1_1', ?, ?, ?, ?, 'Frank Worthen', 'direct_quote', 'endorses', 'model', 'run_r', ?)",
                     (qs, qs + len(q), q, sha256_text(q), NOW))
        for sid in ("e1", "f1", "g1"):
            p = conn.execute("SELECT text FROM passage WHERE id = ?", (f"p_{sid}_2",)).fetchone()[0]
            s = p.index("Exodus International")
            conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, entity_id,"
                         " found_by, created_at) VALUES (?,?,?,?, 'Exodus International', ?,"
                         " 'organization:exodus-international', 'exact_match', ?)",
                         (f"use_e_{sid}", f"p_{sid}_2", s, s + 20, sha256_text("Exodus International"), NOW))
    yield conn
    conn.close()


@pytest.fixture
def result(archive):
    return reuse.build(archive, log=lambda m: None)


def cluster_with(result, *source_ids):
    found = [c for c in result["clusters"] if set(source_ids) <= {m["source_id"] for m in c["members"]}]
    assert found, f"no cluster holds {source_ids}"
    return min(found, key=lambda c: c["records"])


# --------------------------------------------------------------------------- words and anchors

def test_words_ignore_case_punctuation_spacing_and_ligatures():
    assert reuse.word_ids("Hello,  WORLD!\nﬁne") == reuse.word_ids("hello world fine")
    assert reuse.word_ids("hello world") != reuse.word_ids("hello word")


def test_anchors_are_the_same_runs_in_every_copy():
    text = words(5, 100)
    inner = {h for h, _ in reuse.anchors(reuse.word_ids(text))}
    outer = {h for h, _ in reuse.anchors(reuse.word_ids(words(6, 30) + " " + text + " " + words(7, 30)))}
    assert inner and inner <= outer


def test_chains_keep_two_shared_places_apart():
    points = [(i, i + 5) for i in range(0, 40, 4)] + [(i, i + 300) for i in range(200, 240, 4)]
    assert [len(c) for c in reuse.chains(points)] == [10, 10]


def test_links_stay_linear_on_a_large_site():
    copies = [reuse.Copy(i, f"v{i}", f"s{i}", f"s{i}", "big.org", "live_fetch", None, None) for i in range(300)]
    copies += [reuse.Copy(300 + i, f"w{i}", f"t{i}", f"t{i}", f"site{i}.org", "live_fetch", None, None)
               for i in range(40)]
    links = reuse.link_pairs([(c.idx, 0) for c in copies], copies)
    assert len(links) == 299 + 40       # inside the site a star; between 41 sites a star from one hub
    assert all(copies[a].keeper != copies[b].keeper for a, _, b, _ in links)


# --------------------------------------------------------------------------- exact and near copies

def test_exact_copy_is_word_for_word(result):
    c = cluster_with(result, "e1", "f1", "g1")
    assert c["kind"] == reuse.CIRCULATION and c["exact"] and c["records"] == 3 and c["n_sites"] == 3
    assert c["words"] >= 80


def test_near_copy_is_found_and_marked(result, archive):
    c = cluster_with(result, "a1", "b1")
    assert not c["exact"] and 0.25 <= c["similarity_min"] < 1
    a1 = next(m for m in c["members"] if m["source_id"] == "a1")["copies"][0]
    text = "".join(r[0] for r in archive.execute(
        "SELECT text FROM passage WHERE version_id = 'v_a1' ORDER BY sequence"))
    assert text[a1["char_start"]:a1["char_end"]] == ARTICLE          # offsets in the copy's text
    p = a1["passages"][0]
    passage = archive.execute("SELECT text FROM passage WHERE id = ?", (p["passage_id"],)).fetchone()[0]
    assert passage[p["char_start"]:p["char_end"]] == ARTICLE          # and in its passage


def test_a_quote_inside_a_longer_text_is_a_part_of_it(result):
    quote = cluster_with(result, "a1", "c1")
    article = cluster_with(result, "a1", "b1")
    assert quote["id"] != article["id"] and quote["words"] < article["words"]
    assert article["id"] in {p["id"] for p in quote["part_of"]} and article["parts"] >= 1


def test_short_shared_runs_are_not_clusters(archive):
    with archive:
        Archive(archive).source("s9", "https://short-s.org/", [words(50, 30) + " " + " ".join(ARTICLE.split()[:15])
                                                               + " " + words(51, 30)])
    found = reuse.build(archive, log=lambda m: None)
    assert not any("s9" in {m["source_id"] for m in c["members"]} for c in found["clusters"])


# --------------------------------------------------------------------------- furniture against circulation

def test_a_site_repeating_itself_is_furniture(result):
    nav = cluster_with(result, "a2", "a3")
    assert nav["kind"] == reuse.FURNITURE and nav["n_sites"] == 1 and nav["records"] == 3
    assert {m["site"] for m in nav["members"]} == {"ministry-a.org"}     # www. is the same site


def test_furniture_passages_are_marked_as_skipped_by_the_readers(result):
    testimony = cluster_with(result, "e1", "f1", "g1")
    assert testimony["set_aside_from_reading"] == 3      # same passage on 3 sources: furniture for the matcher
    article = cluster_with(result, "a1", "b1")
    assert article["set_aside_from_reading"] == 0
    assert result["exact_passages"]["furniture_hashes_on_2_or_more_sites"] == 1


def test_a_document_posted_on_three_sites_is_counted_as_unread(archive):
    report = words(80, 150)
    with archive:
        a = Archive(archive)
        for sid in ("r1", "r2", "r3"):
            a.source(sid, f"https://host-{sid}.org/report.pdf", [report])
    ex = reuse.build(archive, log=lambda m: None)["exact_passages"]
    assert ex["sources_mostly_skipped"] == 3 and ex["sources_mostly_skipped_across_sites"] == 3
    assert {m["source_id"] for m in ex["mostly_skipped"]} == {"r1", "r2", "r3"}


def test_flagged_copies_are_not_compared(result):
    assert not any("x1" in {m["source_id"] for m in c["members"]} for c in result["clusters"])


# --------------------------------------------------------------------------- merged copies

def test_a_merged_copy_counts_under_its_keeper(result):
    c = cluster_with(result, "a1", "b1")
    assert "m1" not in {m["source_id"] for m in c["members"]}
    b1 = next(m for m in c["members"] if m["source_id"] == "b1")
    assert {x["source_id"] for x in b1["copies"]} == {"b1", "m1"}        # both copies listed under the keeper
    assert b1["site"] == "campaign-b.org"
    assert c["records"] == len(c["members"]) == 2


# --------------------------------------------------------------------------- attribution

def test_byline_next_to_the_text_is_stated(result):
    c = cluster_with(result, "a1", "b1")
    assert c["attribution"]["status"] == reuse.STATED
    worthen = next(n for n in c["attribution"]["names"] if n["name"] == "Frank Worthen")
    assert worthen["label"] == reuse.STATED and worthen["kinds"] == {"byline": 1} and worthen["sources"] == 1
    b1 = next(m for m in c["members"] if m["source_id"] == "b1")
    statement = next(a for x in b1["copies"] for a in x["attribution"] if a["name"] == "Frank Worthen")
    assert statement["where"] == "before" and statement["passage_id"] == "p_b1_1"


def test_reader_usage_inside_the_text_is_from_the_reading(result):
    c = cluster_with(result, "a1", "c1")
    names = {(n["name"], n["label"]) for n in c["attribution"]["names"]}
    assert ("Frank Worthen", reuse.READING) in names
    assert ("Love In Action", reuse.STATED) in names                      # "reprinted with permission from"


def test_a_name_in_the_text_is_not_its_author(result):
    c = cluster_with(result, "e1", "f1", "g1")
    assert c["attribution"]["status"] == reuse.UNKNOWN and c["attribution"]["names"] == []
    assert c["attribution"]["named_in_text"][0]["entity_id"] == "organization:exodus-international"


def test_page_author_counts_only_when_the_text_is_most_of_the_page(archive):
    with archive:
        a = Archive(archive)
        a.source("p1", "https://own-p.org/", [TESTIMONY], author="Jane Example")
        a.source("p2", "https://long-q.org/", [words(60, 400) + " " + TESTIMONY + " " + words(61, 400)],
                 author="John Example")
    c = cluster_with(reuse.build(archive, log=lambda m: None), "p1", "p2")
    names = {n["name"]: n for n in c["attribution"]["names"]}
    assert names["Jane Example"]["kinds"] == {"page author": 1}
    assert "John Example" not in names


@pytest.mark.parametrize("raw, name", [
    ("Frank Worthen writes", "Frank Worthen"),
    ("Tim Example February 7", "Tim Example"),
    ("Lisa Example. This is an open access article", "Lisa Example"),
    ("R. L. Example", "R. L. Example"),
    ("Love In Action", "Love In Action"),
    ("Focus on the Family", "Focus on the Family"),
    ("God's Grace", None),
    ("Jane", None),
    ("All Rights Reserved", None),
    ("the Lord", None),
])
def test_clean_stated_name(raw, name):
    assert reuse.clean_stated_name(raw) == name


def test_stated_names_forms():
    text = "Intro.\nBy Anna Example\nBody text here.\n— Carl Example\n© 2004 Example Ministries\nSource: Example News"
    found = {(s["name"], s["kind"]) for s in reuse.stated_names(text, 7, 40, window=200)}
    assert found == {("Anna Example", "byline"), ("Carl Example", "signature"),
                     ("Example Ministries", "copyright"), ("Example News", "source line")}
    assert reuse.stated_names("inspired by Anna Example and others", 0, 30) == []   # not a byline
    titled = "Why I Will Not Go By Tim Example February 7, 2006 (Example Press) With eight"
    assert [s["name"] for s in reuse.stated_names(titled, 0, len(titled))] == ["Tim Example"]


def test_a_byline_speaks_only_for_the_text_it_heads():
    body = words(70, 200)
    text = "Menu items here\n" + body + "\n\nBy Anna Example\n" + words(71, 50)
    start = len("Menu items here\n")
    assert reuse.stated_names(text, start, start + len(body)) == []      # after the text: it heads the next one
    long = words(72, 100) + "\nBy Carl Example\n" + words(73, 100)
    assert reuse.stated_names(long, 0, len(long)) == []                  # deep inside: it heads a part
    top = "By Carl Example\n" + words(74, 100)
    assert [(s["name"], s["where"]) for s in reuse.stated_names(top, 16, len(top))] == [("Carl Example", "before")]
    signed = words(75, 100) + "\n— Carl Example"
    assert [s["where"] for s in reuse.stated_names(signed, 0, len(signed))] == ["at the end"]


def test_hints_are_guesses_from_the_shape():
    refs = "Spitzer, R. L. (2003). Can some change? Archives of Sexual Behavior, 32(5), 403–417. Jones, S. (2007)."
    assert reuse.hint(reuse.text_signals(refs, 0, len(refs)), 20, False) == "references"
    verse = "If a man also lie with mankind (Leviticus 20:13)"
    assert reuse.hint(reuse.text_signals(verse, 0, 30), 30, True) == "scripture"
    assert reuse.hint(reuse.text_signals(ARTICLE, 0, len(ARTICLE)), 160, False) is None
    book = "Example, John. A History of Something. Chicago: University of Example Press, 1980."
    assert reuse.hint(reuse.text_signals(book, 0, len(book)), 14, False) == "references"
    banner = "Can You Chip In? The Internet Archive is a nonprofit, powered by online donations."
    assert reuse.hint(reuse.text_signals(banner, 0, len(banner)), 15, False) == "template"


# --------------------------------------------------------------------------- questions

def test_who_lists_sources_carrying_attributed_text(result, archive):
    found = reuse.carrying(result, archive, "Frank Worthen")
    assert found["entities"] == []                                       # not in the registry
    assert {"a1", "b1", "c1"} <= set(found["sources"])
    assert "n1" not in found["sources"]                                  # mentioned, nothing shared
    assert found["mention_passages"] >= 2


def test_who_uses_the_registry_for_named_texts(result, archive):
    found = reuse.carrying(result, archive, "Exodus International")
    assert found["entities"][0]["id"] == "organization:exodus-international"
    assert found["attributed"] == []
    assert [i["how"] for i in found["named"]] == ["registry match"]


def test_route_is_in_date_order(result):
    c = cluster_with(result, "a1", "b1")
    stops = reuse.route(c)
    assert [s["source_id"] for s in stops] == ["a1", "b1"]
    assert stops[0]["date_kind"] == "published (inferred)" and stops[1]["date_kind"] == "Wayback capture"
    assert c["earliest"]["source_id"] == "a1" and c["independent_origins"] == "unresolved"


def test_quote_sources_finds_every_holder(archive):
    found = reuse.quote_sources(archive, QUOTE.upper().replace(".", ","))
    assert {f["source_id"] for f in found} == {"a1", "c1"}               # b1 and m1 have edited words in it


def test_build_reads_only(archive):
    before = archive.total_changes
    reuse.build(archive, log=lambda m: None)
    assert archive.total_changes == before


def test_report_and_saved_result(result, archive, tmp_path):
    text = reuse.to_markdown(result, archive, focus=["Frank Worthen"])
    for heading in ("## In numbers", "## Circulation: top clusters", "## Examples, side by side",
                    "## Worked example: Frank Worthen", "## Furniture", "## What the archive could not tell"):
        assert heading in text
    assert "no entity" in text
    for name in ("r.json", "r.json.gz"):
        path = reuse.save(result, tmp_path / name)
        assert reuse.load(path)["counts"] == result["counts"]


def test_script_refuses_reports_in_the_public_repository():
    sys.path.insert(0, str(ROOT / "scripts"))
    import text_reuse
    with pytest.raises(SystemExit):
        text_reuse.safe_folder(ROOT / "docs")
    assert text_reuse.safe_folder(ROOT / "data" / "reports") == (ROOT / "data" / "reports").resolve()
