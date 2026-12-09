"""archive/printed_view.py and its routes: the dates screen of the researcher interface (/dates, W5)."""
import json

import pytest

from archive import pages, printed, server
from tests.test_printed import _state, archive, filled  # noqa: F401
from tests.test_server import _call, _free_port


@pytest.fixture
def app(filled, tmp_path, monkeypatch):
    import threading
    conn, base = filled
    monkeypatch.setenv("SOGICE_DATA_DIR", str(base))
    printed.run(conn, data_dir=base)
    folder = tmp_path / "review"
    (folder / "keys").mkdir(parents=True)
    (folder / "researcher").mkdir()
    a = server.App(db_path=tmp_path / "a.db", folder=folder, port=_free_port())
    httpd = server.make_server(a)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield a, conn
    httpd.shutdown()
    httpd.server_close()


def test_the_lists_and_a_source_render(app):
    a, conn = app
    code, body, _ = _call(a, "/dates")
    assert code == 200 and "To confirm" in body and "src_0000000000000004" in body and "several dates" in body
    code, body, _ = _call(a, "/dates?list=missing")
    assert code == 200 and "src_0000000000000006" in body and "no date and no author" in body
    code, body, _ = _call(a, "/dates?list=drafts&page=9")
    assert code == 200 and "src_0000000000000003" in body
    code, body, _ = _call(a, "/dates/src_0000000000000003?list=drafts")
    assert code == 200
    assert "Joe Dallas" in body and "18 December" not in body and "10 December 2018" in body and "4 August 2026" in body
    assert 'data-group="date"' in body and "Draft from the line" in body
    code, body, _ = _call(a, "/dates/src_0000000000000002?list=drafts")
    assert body.count('name="value" value="2025-07-07"') == 1      # given twice in the code, one row in the form
    code, body, _ = _call(a, "/dates/src_0000000000000004?list=confirm")
    assert "Not clear: several dates printed" in body and 'value="2019-03"' in body
    code, body, _ = _call(a, "/")
    assert "Dates and authors" in body and "1 to confirm" in body
    assert _call(a, "/dates/src_ffffffffffffffff")[0] == 404


def test_an_answer_saved_from_the_screen(app):
    a, conn = app
    body = {"source": "src_0000000000000004", "reason": "the cover says April",
            "date": {"value": "2019-04", "certainty": "exact", "none": False,
                     "dates": [{"kind": "updated", "value": "2020"}]}}
    code, text, _ = _call(a, "/api/dates", body)
    assert code == 200, text
    assert _state(conn, "src_0000000000000004")["published_date"] == "2019-04"
    assert printed.source_dates(conn, "src_0000000000000004") == [{"kind": "updated", "value": "2020",
                                                                   "precision": "year"}]
    decided = json.loads(text)["decisions"]
    d = conn.execute("SELECT actor_kind, run_id FROM decision WHERE id = ?", (decided[0],)).fetchone()
    assert d["actor_kind"] == "researcher" and d["run_id"]
    code, text, _ = _call(a, "/api/dates", {"source": "src_0000000000000004", "reason": "x", "date": {"value": "2019-14"}})
    assert code == 400 and "not a possible date" in text
    code, text, _ = _call(a, "/api/dates", body, origin="https://evil.example")
    assert code == 403
    # the history on the source page shows it as his
    code, page, _ = _call(a, "/source/src_0000000000000004")
    assert '<span class="actor you">You</span>' in page


def test_the_nav_and_the_overview_panel():
    assert any(href == "/dates" for _, href, _ in pages.NAV)
