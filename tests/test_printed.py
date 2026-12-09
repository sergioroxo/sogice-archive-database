"""archive/printed.py: dates, authors and publishers a source prints (rule printed/v1; W5, 9 Dec 2026)."""
import json
from datetime import date

import pytest

from archive import db, printed, researcher, review
from archive.passages import sha256_text

NOW = "2026-12-09T10:00:00Z"
LIMIT = date(2026, 12, 9)


# --------------------------------------------------------------------------- dates on a line

@pytest.mark.parametrize("line, kind, value, weak", [
    ("October 2022", "published", "2022-10", False),
    ("Septiembre 2021", "published", "2021-09", False),
    ("septiembre de 2021", "published", "2021-09", False),
    ("December 21, 2019", "published", "2019-12-21", False),
    ("22 February 2024", "published", "2024-02-22", False),
    ("3 de mayo de 2021", "published", "2021-05-03", False),
    ("1er mars 2020", "published", "2020-03-01", False),
    ("Monday, 3 May 2020", "published", "2020-05-03", False),
    ("Geneva, 3 May 2020", "published", "2020-05-03", False),
    ("Newsweek, December 1, 2008", "published", "2008-12-01", False),
    ("25/12/2020", "published", "2020-12-25", False),
    ("25.12.2020", "published", "2020-12-25", False),
    ("2020-05-03", "published", "2020-05-03", False),
    ("Published: Dec 10, 2018", "published", "2018-12-10", False),
    ("Publication Date: Jun 2006", "published", "2006-06", False),
    ("Published 2021", "published", "2021", False),
    ("Fecha: 12 de abril de 2019", "published", "2019-04-12", False),
    ("Updated December 2017", "updated", "2017-12", False),
    ("Last updated: 4 Aug 2026", "updated", "2026-08-04", False),
    ("Translated March 2023", "translated", "2023-03", False),
    ("Received: 2 May 2020", "submitted", "2020-05-02", False),
    ("Adopted on 12 July 2018", "adopted", "2018-07-12", False),
    ("© 2019", "copyright", "2019", False),
    ("2021", "published", "2021", True),                 # a year alone on a line: not clear
    ("Spring 2020", "published", "2020", True),
    ("(October 2022)", "published", "2022-10", False),
])
def test_a_date_alone_on_a_line(line, kind, value, weak):
    got = printed.parse_segment(line, limit=LIMIT)
    assert (got["kind"], got["value"], bool(got["weak"])) == (kind, value, weak)


@pytest.mark.parametrize("line", [
    "(Dreger, 2012)",                    # a citation, not a dateline
    "Meeting of 3 May 2020 in Geneva",   # not alone on its line
    "October 2022 Report",
    "12 May 2031",                       # after the copy was made
    "30 February 2020",                  # no such day
    "1850",                              # before 1900
    "Page 12 of 40",
])
def test_not_a_date_line(line):
    assert printed.parse_segment(line, limit=LIMIT) is None


def test_a_numeric_date_reads_as_the_page_writes_its_dates():
    page = "Review began 08/19/2024\nReview ended 09/02/2024\nPublished 09/07/2024\n"
    assert printed.numeric_order(page) == "mdy"
    assert printed.parse_segment("Published 09/07/2024", order="mdy", limit=LIMIT)["value"] == "2024-09-07"
    both = printed.parse_segment("Published 09/07/2024", limit=LIMIT)     # no evidence: both readings kept, year only
    assert both["value"] == "2024" and both["readings"] == ["2024-09-07", "2024-07-09"]
    assert printed.numeric_order("25/12/2020 and 12/25/2020") is None


def test_lines_of_a_first_page():
    page = "Expert Advisory Group\nReport and Recommendations\n\nOctober 2022\nPublished:\n3 November 2022\n"
    found = printed.dates_in_lines(printed.lines_with_offsets(page), limit=LIMIT)
    assert [(f.kind, f.value, f.label) for f in found] == [("published", "2022-10", None),
                                                          ("published", "2022-11-03", "Published")]
    first = found[0]
    assert page[first.char_start:first.char_end] == "October 2022"
    found = printed.dates_in_lines([("Received: 2 May 2020; Accepted: 3 Jun 2020; Published: 5 Jul 2020", 0)],
                                   limit=LIMIT)
    assert [(f.kind, f.value) for f in found] == [("submitted", "2020-05-02"), ("accepted", "2020-06-03"),
                                                 ("published", "2020-07-05")]


def test_choosing_a_documents_date():
    f = lambda value, **kw: printed.Found(kind=kw.pop("kind", "published"), value=value, line=value, **kw)  # noqa: E731
    assert printed.choose_document_date([f("2022-10")])["confidence"] == "clear"
    got = printed.choose_document_date([f("2022-10"), f("2021-03")])
    assert got["confidence"] == "low" and "several dates" in got["why"]
    got = printed.choose_document_date([f("2022-10"), f("2022-10-03", label="Published")])   # a labelled date wins
    assert (got["value"], got["confidence"]) == ("2022-10-03", "clear")
    got = printed.choose_document_date([f("2021", weak="a year alone on a line")])
    assert (got["value"], got["confidence"]) == ("2021", "low")
    got = printed.choose_document_date([f("2017-12", kind="updated", label="Updated")])
    assert (got["value"], got["confidence"], got["why"]) == (None, "low", "only an updated date is printed")


# --------------------------------------------------------------------------- web pages

EQUIP = """<html><head><title>Identity</title>
<script type="application/ld+json">{"@type": "WebSite", "datePublished": "2001-01-01"}</script></head><body>
<nav><a>By Topic</a></nav><h1>Identity, Terminology, and the Revoice Conference</h1>
<div class="et_pb_text_inner"><p><strong>Author:</strong></p></div><div class="et_pb_text_inner">Joe Dallas</div>
<div><p>&bull;</p></div><div><p><strong>Updated:&nbsp;</strong></p></div><div class="postData__modifiedDate">Aug 4, 2026</div>
<div><p><strong>Published:</strong></p></div><div class="et_pb_text_inner">Dec 10, 2018</div>
<p>The article text, by its author, which names nobody else in a byline.</p></body></html>"""
SPLC = """<html><head><meta property="article:modified_time" content="2025-07-07T19:50:44+00:00" />
<script type="application/ld+json">{"@graph": [{"@type": "WebPage", "datePublished": "2023-12-12T22:00:00+00:00",
"dateModified": "2025-07-07T19:50:44+00:00"}]}</script></head><body><h1>Foundations</h1><p>December 12, 2023</p></body></html>"""


def test_the_printed_frame_of_a_web_page():
    lines = [t for t, _, _ in printed.page_lines(EQUIP)]
    assert "Author:" in lines and "Joe Dallas" in lines and "By Topic" not in lines     # menus left out
    found = printed.web_printed_dates(EQUIP, LIMIT)
    assert [(f.kind, f.value) for f in found] == [("updated", "2026-08-04"), ("published", "2018-12-10")]
    for f in found:
        assert printed.html.unescape(EQUIP[f.char_start:f.char_end]).strip() in (f.line, f"{f.line}")
    names = printed.bylines(printed.page_lines(EQUIP), set())
    assert [b.names for b in names] == [["Joe Dallas"]]
    assert EQUIP[names[0].char_start:names[0].char_end] == "Joe Dallas"


def test_the_page_code_and_published_over_updated():
    found = printed.code_dates(SPLC, LIMIT)
    assert {(f.kind, f.value) for f in found} == {("updated", "2025-07-07"), ("published", "2023-12-12")}
    assert printed.choose_web_date(found)["value"] == "2023-12-12"
    assert printed.code_dates(EQUIP, LIMIT) == []          # a WebSite's date is not the page's


def test_one_moment_in_utc_and_in_the_sites_time_is_one_date():
    page = """<html><head><meta property="article:published_time" content="2013-10-03T02:17:07+00:00" />
    </head><body><time class="entry-date published" datetime="2013-10-02T21:17:07-05:00">October 2, 2013</time>
    </body></html>"""
    found = printed.code_dates(page, LIMIT)
    assert {f.value for f in found} == {"2013-10-02"}
    assert "in the site's time: 2013-10-02T21:17:07-05:00" in found[0].method
    assert printed.choose_web_date(found)["value"] == "2013-10-02"
    # a UTC value alone keeps its own date
    alone = printed.code_dates(page.split("<body>")[0], LIMIT)
    assert [f.value for f in alone] == ["2013-10-03"]


@pytest.mark.parametrize("text, names", [
    ("Jane Doe and John Smith, Staff Writer", ["Jane Doe", "John Smith"]),
    ("Peter Bearman (Sociology) and Hannah Brückner (Yale)", ["Peter Bearman", "Hannah Brückner"]),
    ("Jane A. Doe | March 3, 2020", ["Jane A. Doe"]),
    ("Sitting Date Plenary", []),
    ("the Council of Europe", []),
    ("Grace Alone", []),
    ("NARTH Editors", []),
    ("2020, the committee", []),
    ("Kris Olsen (Author) Format: Paperback", ["Kris Olsen"]),            # a shop's next field
    ("N. E. Whitehead, Ph.D., Lower Hutt, New Zealand", ["N. E. Whitehead"]),   # a place after the degree
])
def test_person_names_in_a_byline(text, names):
    assert printed.person_names(text, set()) == names


def test_bylines():
    lines = [("by David Wilkerson", 0), ("by the time we met in 2019 and later", 30), ("Author:", 70),
             ("Jane Roe", 80), ("By Sitting Date Plenary", 90)]
    assert [b.names for b in printed.bylines(lines, set())] == [["David Wilkerson"], ["Jane Roe"]]


def test_published_by():
    got = printed.publisher_lines([("Published by The Scottish Government, October 2022", 0),
                                   ("which was published by the press", 60)], limit=LIMIT)
    assert len(got) == 1
    assert got[0]["publisher"] == "The Scottish Government" and got[0]["date"]["value"] == "2022-10"


# --------------------------------------------------------------------------- the run on an archive

PDF_PAGE_1 = "Expert Advisory Group on\nEnding Conversion Practices\n\nOctober 2022\n\fThe report.\n"
PDF_END = "More text.\nPublished by The Scottish Government, October 2022\n"


@pytest.fixture
def archive(tmp_path):
    base = tmp_path / "data"
    (base / "objects").mkdir(parents=True)
    conn = db.connect(tmp_path / "a.db")
    db.init_db(conn)
    yield conn, base
    conn.close()


def add_source(conn, sid, url, *, title="A title", publisher=None, author=None, published=None, certainty=None):
    conn.execute("INSERT INTO source(id, url, title, publisher, author, published_date, published_date_certainty,"
                 " created_at) VALUES (?,?,?,?,?,?,?,?)", (sid, url, title, publisher, author, published, certainty, NOW))


def add_pdf(conn, sid, texts, mime="application/pdf"):
    vid = f"ver_{sid[4:]}"
    conn.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
                 " captured_at, created_at) VALUES (?,?,?, 'x', ?, 'live_fetch', 1, ?, ?)",
                 (vid, sid, sha256_text(vid), mime, NOW, NOW))
    start = 0
    for n, text in enumerate(texts, 1):
        conn.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                     " created_at) VALUES (?,?,?,?,?,?,?, 'en', ?)",
                     (f"psg_{sid[4:]}_{n:05d}", vid, n, start, start + len(text), text, sha256_text(text), NOW))
        start += len(text)
    return vid


def add_web(conn, base, sid, page):
    vid = f"ver_{sid[4:]}"
    (base / f"objects/{vid}.html").write_text(page, encoding="utf-8")
    conn.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
                 " captured_at, created_at) VALUES (?,?,?,?, 'text/html', 'live_fetch', 1, ?, ?)",
                 (vid, sid, sha256_text(vid), f"objects/{vid}.html", NOW, NOW))
    return vid


def read_by_a_model(conn, sid):
    conn.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at, outcome, finished_at)"
                 " VALUES (?, 'reading', 'reader-a', 'read-v4', ?, ?, 'succeeded', ?)",
                 (f"run_read_{sid}", json.dumps({"source_id": sid}), NOW, NOW))


@pytest.fixture
def filled(archive):
    conn, base = archive
    with conn:
        add_source(conn, "src_0000000000000001", "https://gov.example/report.pdf")
        add_pdf(conn, "src_0000000000000001", [PDF_PAGE_1, PDF_END])
        add_source(conn, "src_0000000000000002", "https://splc.example/foundations", publisher="SPLC",
                   published="2025-07-07", certainty="inferred")
        add_web(conn, base, "src_0000000000000002", SPLC)
        add_source(conn, "src_0000000000000003", "https://equip.example/revoice", publisher="CRI",
                   published="2026-08-04", certainty="inferred")
        add_web(conn, base, "src_0000000000000003", EQUIP)
        read_by_a_model(conn, "src_0000000000000003")
        add_source(conn, "src_0000000000000004", "https://ex.example/two.pdf", publisher="Ex")
        add_pdf(conn, "src_0000000000000004", ["A newsletter\n\nMarch 2019\n\nApril 2019\n"])
        add_source(conn, "src_0000000000000005", "https://doi.example/a", published="2020-01-02", certainty="exact")
        add_pdf(conn, "src_0000000000000005", ["A paper\n\nMarch 2019\n"])
        add_source(conn, "src_0000000000000006", "https://ex.example/undated.pdf", publisher="Ex")
        add_pdf(conn, "src_0000000000000006", ["A leaflet with no date at all.\n"])
        read_by_a_model(conn, "src_0000000000000006")
    return conn, base


def _state(conn, sid):
    return dict(conn.execute("SELECT published_date, published_date_certainty, author, publisher FROM source WHERE id = ?",
                             (sid,)).fetchone())


def test_the_run_stores_clear_values_as_drafts_and_proposes_the_rest(filled):
    conn, base = filled
    result = printed.run(conn, data_dir=base)
    assert _state(conn, "src_0000000000000001") == {"published_date": "2022-10", "published_date_certainty": "inferred",
                                                    "author": None, "publisher": "The Scottish Government"}
    assert _state(conn, "src_0000000000000002")["published_date"] == "2023-12-12"     # not the modified date
    equip = _state(conn, "src_0000000000000003")
    assert (equip["published_date"], equip["author"]) == ("2018-12-10", "Joe Dallas")
    assert _state(conn, "src_0000000000000004")["published_date"] is None              # two dates: proposed only
    assert _state(conn, "src_0000000000000005")["published_date"] == "2020-01-02"      # an exact date is kept
    assert result["read_again"] == ["src_0000000000000003"]                            # its author changed, it was read
    d = conn.execute("SELECT * FROM decision WHERE target_id = 'src_0000000000000001' AND action = 'edit'"
                     " AND json_extract(new_state, '$.field') = 'date'").fetchone()
    state = json.loads(d["new_state"])
    assert d["actor_id"] == "rule:printed/v1" and d["quote"] == "October 2022" and state["precision"] == "month"
    assert json.loads(d["previous_state"]) == {"published_date": None, "published_date_certainty": None}
    text = "".join(r[0] for r in conn.execute("SELECT text FROM passage WHERE version_id = ? ORDER BY sequence",
                                              (state["version_id"],)))
    assert text[state["char_start"]:state["char_end"]] == "October 2022"
    proposal = conn.execute("SELECT * FROM decision WHERE target_id = 'src_0000000000000004'").fetchone()
    assert proposal["action"] == "propose" and "several dates" in proposal["reason"]
    kept = printed.source_dates(conn, "src_0000000000000003")
    assert {(x["kind"], x["value"], x["precision"]) for x in kept} >= {("published", "2018-12-10", "day"),
                                                                        ("updated", "2026-08-04", "day")}
    # the same run again changes nothing and records nothing new
    before = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
    again = printed.run(conn, data_dir=base)
    assert conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0] == before
    assert not again["made"]


def test_a_date_held_in_utc_takes_the_sites_date(archive):
    conn, base = archive
    page = """<html><head><meta property="article:published_time" content="2014-07-19T22:00:00Z" />
    <script type="application/ld+json">{"@type": "NewsArticle", "datePublished": "2014-07-20T00:00:00+02:00"}</script>
    </head><body><p>A story</p></body></html>"""
    with conn:
        add_source(conn, "src_0000000000000007", "https://news.example/story", published="2014-07-19",
                   certainty="inferred")
        add_web(conn, base, "src_0000000000000007", page)
    printed.run(conn, data_dir=base)
    assert _state(conn, "src_0000000000000007")["published_date"] == "2014-07-20"
    reason = conn.execute("SELECT reason FROM decision WHERE target_id = 'src_0000000000000007'").fetchone()[0]
    assert "the same moment in UTC" in reason


def test_a_run_is_undone_in_one_step(filled):
    conn, base = filled
    result = printed.run(conn, data_dir=base)
    review.undo(conn, result["runs"][0], reason="trial")
    assert _state(conn, "src_0000000000000002")["published_date"] == "2025-07-07"
    assert _state(conn, "src_0000000000000001") == {"published_date": None, "published_date_certainty": None,
                                                    "author": None, "publisher": None}
    assert _state(conn, "src_0000000000000003")["author"] is None


def test_the_lists_for_the_researcher(filled):
    conn, base = filled
    printed.run(conn, data_dir=base)
    q = printed.queue(conn)
    assert [x["source_id"] for x in q["confirm"]] == ["src_0000000000000004"]
    # read sources first; the report has drafts but no author, so it waits under "not found" (one list each)
    assert [x["source_id"] for x in q["missing"]] == ["src_0000000000000006", "src_0000000000000001",
                                                      "src_0000000000000005"]
    assert [x["lacking"] for x in q["missing"]] == [["date", "author"], ["author"], ["author"]]
    assert {x["source_id"] for x in q["drafts"]} == {"src_0000000000000002", "src_0000000000000003"}


def test_his_answers_are_researcher_decisions_and_can_be_undone(filled):
    conn, base = filled
    printed.run(conn, data_dir=base)
    # a proposal taken, corrected to the day he reads on the page
    ids = printed.settle(conn, "src_0000000000000004", reason="the cover says April",
                         date={"value": "2019-04", "certainty": "exact"})
    assert _state(conn, "src_0000000000000004")["published_date"] == "2019-04"
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (ids[0],)).fetchone()
    assert (d["actor_kind"], d["action"]) == ("researcher", "edit")
    # a draft confirmed as it is: only its certainty changes
    printed.settle(conn, "src_0000000000000001", reason="checked", date={"value": "2022-10"})
    assert _state(conn, "src_0000000000000001")["published_date_certainty"] == "exact"
    # an author confirmed as it is: a confirm decision, nothing changed
    ids = printed.settle(conn, "src_0000000000000003", reason="checked", author={"value": "Joe Dallas"})
    assert conn.execute("SELECT action FROM decision WHERE id = ?", (ids[0],)).fetchone()[0] == "confirm"
    # nothing printed: he says so, and the source leaves the list
    printed.settle(conn, "src_0000000000000006", reason="no date on it", date={"none": True},
                   author={"none": True})
    assert _state(conn, "src_0000000000000006")["published_date_certainty"] == "unknown"
    q = printed.queue(conn)
    assert "src_0000000000000006" not in {x["source_id"] for k in q for x in q[k]}
    assert not q["confirm"]                       # the date is answered; the newsletter still lacks an author
    assert next(x["lacking"] for x in q["missing"] if x["source_id"] == "src_0000000000000004") == ["author"]
    # other dates he gives are kept with the date, each with its precision
    printed.settle(conn, "src_0000000000000002", reason="checked", date={
        "value": "2023-12-12", "dates": [{"kind": "updated", "value": "2025-07"}, {"kind": "translated", "value": ""}]})
    assert printed.source_dates(conn, "src_0000000000000002") == [{"kind": "updated", "value": "2025-07",
                                                                   "precision": "month"}]
    # a later rule run leaves what he settled alone
    printed.run(conn, data_dir=base)
    assert _state(conn, "src_0000000000000004")["published_date"] == "2019-04"
    # his decision undone in the app: the proposal's state comes back
    researcher.undo_decision(conn, d["id"], reason="wrong source")
    assert _state(conn, "src_0000000000000004")["published_date"] is None


@pytest.mark.parametrize("answer, error", [
    ({"date": {"value": "2022-13"}}, "not a possible date"),
    ({"date": {"value": "next spring"}}, "not a date"),
    ({"date": {"value": "2022", "none": True}}, "not both"),
    ({"date": {"value": "2022", "certainty": "inferred"}}, "certainty"),
    ({"author": {"value": "Jane Doe", "none": True}}, "not both"),
    ({}, "nothing answered"),
])
def test_answers_that_are_refused(filled, answer, error):
    conn, _ = filled
    with pytest.raises(printed.PrintedError, match=error):
        printed.settle(conn, "src_0000000000000004", reason="x", **answer)
    with pytest.raises(printed.PrintedError, match="reason"):
        printed.settle(conn, "src_0000000000000004", reason=" ", date={"value": "2022"})
