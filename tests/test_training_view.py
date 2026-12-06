"""The training-data review pages inside the researcher interface (archive/training_view.py)."""
import json

from archive.training_view import TrainingView, read_ticks, write_ticks
from tests.test_server import _call, app  # noqa: F401
from tests.test_tag import conn  # noqa: F401

SHEET = """# Review sheet

- [ ] <https://example.org/a> a ministry page
- [x] <https://example.org/b> a testimony
Some other line stays as it is.
"""


def _view(tmp_path):
    view_dir = tmp_path / "view"
    view_dir.mkdir()
    (view_dir / "index.html").write_text('<!doctype html><html><body><script>fetch("ticks")</script></body></html>')
    (view_dir / "dolma.html").write_text("<html><body>Dolma</body></html>")
    (view_dir / "pile.html").write_text("<html><body>Pile</body></html>")
    sheet = tmp_path / "review-sheet.md"
    sheet.write_text(SHEET)
    dolma_sheet = tmp_path / "dolma-sheet.md"
    dolma_sheet.write_text("- [ ] <https://example.org/d> d\n")
    (view_dir / "sites.json").write_text(json.dumps({"root_title": "OLMo 3", "root_items": 2, "pages": [
        {"slug": "dolma17", "title": "Dolma", "sheet": str(dolma_sheet), "html": str(view_dir / "dolma.html"),
         "items": 1},
        {"slug": "pile", "title": "The Pile", "sheet": str(dolma_sheet), "html": str(view_dir / "pile.html"),
         "ticks": False}]}))
    return TrainingView(index=view_dir / "index.html", sheet=sheet), sheet, dolma_sheet


def test_ticks_are_written_into_the_sheet_and_nothing_else_changes(tmp_path):
    view, sheet, _ = _view(tmp_path)
    assert read_ticks(sheet) == ["https://example.org/b"]
    result = write_ticks(sheet, {"https://example.org/a", "https://elsewhere.example/x"})
    assert result == {"ticked": 1, "changed": 2, "unknown": ["https://elsewhere.example/x"]}
    assert read_ticks(sheet) == ["https://example.org/a"]
    assert "Some other line stays as it is." in sheet.read_text()


def test_the_pages_are_served_under_one_prefix_with_their_own_policy(app, tmp_path):
    app.training, sheet, dolma_sheet = _view(tmp_path)
    status, body, headers = _call(app, "/training-data")          # redirected to the slash
    assert status == 200 and "← Researcher" in body and 'fetch("ticks")' in body
    assert "'unsafe-inline'" in headers["Content-Security-Policy"]
    status, body, headers = _call(app, "/week/3")
    assert "'unsafe-inline'" not in headers["Content-Security-Policy"]     # the interface keeps its strict one
    status, body, _ = _call(app, "/sites")
    assert [p["url"] for p in json.loads(body)["pages"]] == ["/training-data/", "/training-data/c/dolma17/",
                                                             "/training-data/c/pile/"]
    assert _call(app, "/training-data/c/dolma17/")[1].endswith("Dolma</body></html>")
    assert json.loads(_call(app, "/training-data/ticks")[1]) == {"urls": ["https://example.org/b"]}
    assert _call(app, "/training-data/c/nothing/")[0] == 404
    status, body, _ = _call(app, "/")
    assert "Training data" in body and "/training-data/c/dolma17/" in body and "1 ticked" in body


def test_saving_ticks_passes_the_interface_checks(app, tmp_path):
    app.training, sheet, dolma_sheet = _view(tmp_path)
    status, body, _ = _call(app, "/training-data/ticks", {"urls": ["https://example.org/a"]})
    assert status == 200 and json.loads(body)["ticked"] == 1
    assert read_ticks(sheet) == ["https://example.org/a"]
    assert _call(app, "/training-data/ticks", {"urls": []}, origin="https://evil.example")[0] == 403
    assert _call(app, "/training-data/ticks", {"urls": []}, host="evil.example")[0] == 403
    assert read_ticks(sheet) == ["https://example.org/a"]
    status, body, _ = _call(app, "/training-data/c/dolma17/ticks", {"urls": ["https://example.org/d"]},
                            origin="https://box.tail0.ts.net:8766")
    assert status == 200 and read_ticks(dolma_sheet) == ["https://example.org/d"]
    assert _call(app, "/training-data/c/pile/ticks", {"urls": []})[0] == 403    # read-only
    assert _call(app, "/training-data/ticks", {"urls": "no"})[0] == 400


def test_without_the_pages_the_prefix_is_not_there(app):
    assert _call(app, "/training-data/")[0] == 404
    assert _call(app, "/training-data/compare")[0] == 404
    assert "Training data" not in _call(app, "/")[1]


def _built(path, items, counts):
    """A page as the builder writes it: its data in a JSON script, "</" and "<!--" escaped."""
    data = json.dumps({"summary": {}, "items": items, "counts": counts, "pending": []})
    data = data.replace("</", "<\\/").replace("<!--", "<\\!--")
    path.write_text(f'<html><body><script type="application/json" id="data">{data}</script></body></html>')


def _item(url, site, sec="new", tier="low"):
    return {"sec": sec, "site": site, "url": url, "terms": [], "ticked": False, "snippet": "<!-- a comment -->",
            "rel": {"tier": tier}}


def _compared(tmp_path):
    view, sheet, dolma_sheet = _view(tmp_path)
    folder = tmp_path / "view"
    _built(folder / "index.html", [_item("https://example.org/a", "example.org", tier="high"),
                                   _item("https://example.org/b", "example.org"),
                                   _item("", "Documents without an address", "noaddr", "high")],
           [["Conversion Therapy", "term", 300], ["Exodus International", "organization", 50], ["Gay Cure", "term", 0]])
    _built(folder / "dolma.html", [_item("https://example.org/b", "example.org", tier="medium"),
                                   _item("https://other.example/c", "other.example", "held")],
           [["Conversion Therapy", "term", 100], ["Gay Cure", "term", 7]])
    _built(folder / "pile.html", [_item("", "Documents without an address", "noaddr")], [["Gay Cure", "term", 0]])
    return view


def test_the_sources_are_compared_each_on_its_own_and_together(tmp_path):
    view = _compared(tmp_path)
    data = view.compare([])                                      # a first visit: every source
    root, dolma, pile = data["sources"]
    assert (root["entries"], root["addressed"], root["noaddr"], root["high"], root["ticked"]) == (3, 2, 1, 2, 1)
    assert (dolma["held"], dolma["new_sites"], pile["ticked"], pile["counted"]) == (1, 1, None, False)
    together = data["together"]
    assert (together["addressed"], together["noaddr"], together["shared"], together["high"]) == (3, 2, 1, 2)
    assert [(r["label"], r["total"], r["values"]) for r in data["concepts"]] == [
        ("Conversion Therapy", 400, {"root": 300, "dolma17": 100}), ("Exodus International", 50, {"root": 50}),
        ("Gay Cure", 7, {"dolma17": 7})]
    assert [(r["site"], r["total"]) for r in data["sites"]] == [("example.org", 2), ("other.example", 1)]
    assert data["sites"][0]["values"] == {"root": 2, "dolma17": 1}
    only = view.compare(["dolma17"], kind="organization")
    assert [s["key"] for s in only["sources"]] == ["dolma17"] and only["concepts"] == []
    assert view.compare([], none_means_all=False)["sources"] == []     # the form sent with nothing ticked
    assert [c["colour"] for c in data["all"]] == [0, 1, 2]


def test_the_comparison_page_keeps_the_interface_policy(app, tmp_path):
    app.training = _compared(tmp_path)
    status, body, headers = _call(app, "/training-data/compare")
    assert status == 200 and "'unsafe-inline'" not in headers["Content-Security-Policy"]
    assert 'style="' not in body                                 # widths come from data-w, set by app.js
    assert 'data-w="100.00"' in body and "Conversion Therapy" in body and "No concept counts yet" in body
    assert 'href="/training-data/compare"' in body                # the nav's Training data
    status, body, _ = _call(app, "/training-data/compare?f=1&s=dolma17&view=each&kind=term&top=30")
    assert status == 200 and 'value="dolma17" checked' in body and 'value="root" checked' not in body
    assert 'value="each" checked' in body and "Top 30" in body and "Each graph has its own scale" in body
    status, body, _ = _call(app, "/training-data/compare?f=1")
    assert "Choose at least one source" in body
    status, body, _ = _call(app, "/training-data/compare?view=<x>&top=9999&kind=nope")
    assert status == 200 and 'value="together" checked' in body
    assert "Compare the sources" in _call(app, "/training-data/")[1]
