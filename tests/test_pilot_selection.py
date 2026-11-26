"""pilot-v1: a random, stratified draw that is reproducible, capped per website and partly sealed (S17)."""
import json
import sys
from pathlib import Path

import pytest

from archive import db

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pilot_selection as pilot  # noqa: E402

NOW = "2026-11-19T12:00:00Z"


def _source(c, sid, url, *, mime="text/html", kind="webpage", route="live_fetch", date=None):
    c.execute("INSERT INTO source(id, url, published_date, published_date_certainty, created_at) VALUES (?,?,?,?,?)",
              (sid, url, date, "exact" if date else None, NOW))
    c.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size, created_at)"
              " VALUES (?,?,?, 'x', ?, ?, 1, ?)", (f"ver_{sid}", sid, (sid * 64)[:64], mime, route, NOW))
    c.execute("INSERT INTO source_target(id, source_id, route, url, kind_hint, created_at) VALUES (?,?, 'live_fetch', ?, ?, ?)",
              (f"tgt_{sid}", sid, url, kind, NOW))


@pytest.fixture
def setup(tmp_path):
    c = db.connect(tmp_path / "a.db")
    db.init_db(c)
    order = []
    with c:
        for n in range(60):            # web pages on 30 sites, two decades
            sid = f"src_w{n:02d}"
            _source(c, sid, f"https://site{n % 30}.org/p{n}", date="2015" if n % 2 else "2022")
            order.append((sid, 2000))
        for n in range(12):            # PDFs, undated
            sid = f"src_d{n:02d}"
            _source(c, sid, f"https://docs{n}.org/a.pdf", mime="application/pdf", kind="pdf")
            order.append((sid, 5000))
        for n in range(6):             # long sources
            sid = f"src_l{n}"
            _source(c, sid, f"https://books{n}.org/b", mime="application/pdf", kind="pdf")
            order.append((sid, 300_000))
        for n in range(10):            # Portuguese
            sid = f"src_p{n}"
            _source(c, sid, f"https://pt{n}.pt/x")
    orders = {"en": order, "pt": [(f"src_p{n}", 1000) for n in range(10)]}
    yield c, orders, tmp_path
    c.close()


def test_allocate_is_proportional_with_a_minimum():
    assert pilot.allocate({"a": 100, "b": 10, "c": 3}, 30, 8) == {"a": 19, "b": 8, "c": 3}
    assert sum(pilot.allocate({"a": 7, "b": 50}, 20, 8).values()) == 20


def test_the_draw_is_reproducible_capped_per_site_and_partly_sealed(setup):
    c, orders, _ = setup
    plan = {"en": 40, "pt": 4}
    one = pilot.draw(c, orders, {"src_w00"}, seed=7, plan=plan)
    two = pilot.draw(c, orders, {"src_w00"}, seed=7, plan=plan)
    assert one["sources"] == two["sources"]
    assert pilot.draw(c, orders, {"src_w00"}, seed=8, plan=plan)["sources"] != one["sources"]
    ids = [s["id"] for s in one["sources"]]
    assert "src_w00" not in ids and len(ids) == len(set(ids)) == 44
    sites = {}
    for s in one["sources"]:
        sites[s["site"]] = sites.get(s["site"], 0) + 1
    assert max(sites.values()) <= pilot.PER_SITE
    strata = {s["stratum"] for s in one["sources"]}
    assert {"en / long", "en / document / undated", "en / web page / 2010s", "en / web page / 2020s", "pt"} == strata
    assert sum(1 for s in one["sources"] if s["stratum"] == "en / long") == pilot.LONG_TAKE
    sealed = sum(1 for s in one["sources"] if s["part"] == "sealed")
    assert 9 <= sealed <= 13                                          # a quarter, rounded per stratum
    assert one["population"]["en / long"] == 6 and one["excluded_test_set"] == 1


def test_formats_and_periods_are_read_from_what_is_known_before_reading(setup):
    c, _, _ = setup
    c.row_factory = __import__("sqlite3").Row
    assert pilot.describe(c, "src_w01") == {"format": "web page", "period": "2010s", "site": "site1.org"}
    assert pilot.describe(c, "src_d00")["format"] == "document"
    assert pilot.site("https://web.archive.org/web/2004/http://www.exodus.to/x") == "exodus.to"
    assert pilot.site("https://www.youtube.com/watch?v=abc") != pilot.site("https://www.youtube.com/watch?v=xyz")
    assert pilot.site("https://www.youtube.com/@CoreIssues/videos") == "youtube.com/@coreissues"
    assert pilot.site("https://www.facebook.com/SomeMinistry/posts/1") == "facebook.com/someministry"
    assert pilot.site("https://instagram.com/p/XYZ/") != pilot.site("https://instagram.com/p/ABC/")


def test_a_frozen_draw_is_never_overwritten(setup, monkeypatch):
    c, orders, tmp = setup
    folder = tmp / "orders"
    folder.mkdir()
    for lang, rows in orders.items():
        (folder / f"order-{lang}.txt").write_text("# order\n" + "".join(f"{s}  # {n} chars, 0.00 matches per 1,000\n"
                                                                        for s, n in rows))
    testset = tmp / "testset.json"
    testset.write_text(json.dumps({"entries": []}))
    out = tmp / "pilot.json"
    monkeypatch.setattr(pilot, "PLAN", {"en": 30, "pt": 4})
    args = ["--db", str(tmp / "a.db"), "--orders", str(folder), "--testset", str(testset), "--out", str(out)]
    assert pilot.main(args) == 0 and not out.exists()                 # a dry run writes nothing
    assert pilot.main(args + ["--write"]) == 0
    frozen = json.loads(out.read_text())
    assert frozen["name"] == "pilot-v1" and len(frozen["sources"]) == 34
    assert not any("site" in s for s in frozen["sources"])          # no website or account names in the repo
    assert pilot.main(args + ["--write"]) == 2 and json.loads(out.read_text()) == frozen
