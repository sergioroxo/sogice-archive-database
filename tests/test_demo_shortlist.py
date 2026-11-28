"""scripts/demo_shortlist.py: the demo-set shortlist (D2 b) and its ticked-sheet helper. No model."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

from archive import config, db, read
from archive.__main__ import sources_from_file
from archive.passages import sha256_text
from archive.urls import source_id_for

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import demo_shortlist as shortlist  # noqa: E402

NOW = "2026-11-28T12:00:00Z"
FIRST_READER, SECOND_READER = "reader-one:1b", "reader-two:1b"
FILLER = "The meeting heard a long account of the programme and its claims about change. "   # 80 characters

REGISTRY = """# Entity Registry

## PART 1 — ORGANIZATIONS

### Pro-SOGICE Organizations

**Example Ministries USA**
- Country: USA
- Status: seeded

**Example Trust (UK)**
- Country: UK
- Status: seeded

### European Pro-SOGICE Organizations

**Ordo Exemplum**
- Country: Poland
- Status: seeded

**Wüstenweg / Desertway**
- Country: Germany / Switzerland
- Status: seeded

**Example Alliance Australia**
- Country: Australia
- Status: seeded

**Countryless Group**
- Type: ministry
- Status: seeded

## PART 2 — PERSONS

**Norwegian Person**
- Country: Norway
- Status: seeded
"""


@pytest.fixture
def models(tmp_path, monkeypatch):
    path = tmp_path / "models.yaml"
    path.write_text("ollama:\n  base_url: http://localhost:9999\nroles:\n"
                    f"  reading:\n    model: {FIRST_READER}\n"
                    f"  reading_second:\n    model: {SECOND_READER}\n"
                    "  audit:\n    model: a:1\n  embedding:\n    model: e:1\n    dimensions: 8\n", encoding="utf-8")
    monkeypatch.setenv(config.ENV_VAR, str(path))


def add_source(c, url, size, *, language="en", publisher=None, times=False, merged_into=None, title=None):
    """A source with one version, cut into passages of about 1,000 characters (unique text)."""
    sid = source_id_for(url)
    c.execute("INSERT INTO source(id, url, title, publisher, merged_into, created_at) VALUES (?,?,?,?,?,?)",
              (sid, url, title or f"Title of {url}", publisher, merged_into, NOW))
    vid = f"v_{sid}"
    c.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
              " created_at) VALUES (?,?,?, 'x', 'text/html', 'live_fetch', 1, ?)", (vid, sid, sha256_text(vid), NOW))
    offset, n = 0, 0
    while offset < size:
        n += 1
        text = (f"{sid}-{n} " + FILLER * 13)[:min(1000, size - offset)]
        c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                  " time_start, time_end, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (f"p{n}_{vid}", vid, n, offset, offset + len(text), text, sha256_text(text), language,
                   (n - 1) * 60.0 if times else None, n * 60.0 if times else None, NOW))
        offset += len(text)
    return sid


def add_matches(c, sid, k, *, entity=None, n=1):
    """k exact matches in passage n (the word 'programme'), naming ``entity`` if given."""
    pid = f"p{n}_v_{sid}"
    text = c.execute("SELECT text FROM passage WHERE id = ?", (pid,)).fetchone()[0]
    start = text.index("programme")
    for _ in range(k):
        count = c.execute("SELECT COUNT(*) FROM usage").fetchone()[0]
        c.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, entity_id,"
                  " found_by, created_at) VALUES (?,?,?,?, 'programme', ?, ?, 'exact_match', ?)",
                  (f"use_{count}", pid, start, start + 9, sha256_text("programme"), entity, NOW))


def add_org(c, eid, *labels, country=None):
    c.execute("INSERT INTO entity(id, kind, label, normalized_label, country, created_at)"
              " VALUES (?, 'organization', ?, ?, ?, ?)", (eid, labels[0], shortlist.normalize_label(labels[0]),
                                                           country, NOW))
    for i, label in enumerate(labels):
        c.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                  " VALUES (?,?,?,?,?,?)", (f"var_{eid}_{i}", eid, label, shortlist.normalize_label(label),
                                             "pref" if i == 0 else "alt", NOW))


def add_reading(c, sid, model, outcome="succeeded"):
    prompt = read.load_prompt(read.DEFAULT_PROMPT)
    count = c.execute("SELECT COUNT(*) FROM run").fetchone()[0]
    c.execute("INSERT INTO run(id, role, model, prompt_version, inputs, outcome, started_at)"
              " VALUES (?, 'reading', ?, ?, ?, ?, ?)",
              (f"run_{count}", model, prompt.version,
               json.dumps({"source_id": sid, "prompt_sha256": prompt.sha256}), outcome, NOW))


@pytest.fixture
def corpus(tmp_path, models):
    path = tmp_path / "a.db"
    c = db.connect(path)
    db.init_db(c)
    ids = {}
    with c:
        add_org(c, "organization:example-ministries-usa", "Example Ministries USA")
        add_org(c, "organization:example-trust", "Example Trust")
        add_org(c, "organization:ordo-exemplum", "Ordo Exemplum")
        add_org(c, "organization:wustenweg", "Wüstenweg", "Desertway")
        add_org(c, "organization:ilga-exampleland", "ILGA Portugal")        # a registry addition, no country
        add_org(c, "organization:hidden-dk", "Hidden Danish Org", country="DK")
        add_org(c, "organization:example-alliance-australia", "Example Alliance Australia")
        add_org(c, "organization:countryless-group", "Countryless Group")
        ids["pilot"] = add_source(c, "https://pilot.org/a", 4000)
        add_matches(c, ids["pilot"], 40)
        ids["holdout"] = add_source(c, "https://holdout.org/a", 4000)
        add_matches(c, ids["holdout"], 40)
        ids["dev"] = add_source(c, "https://dev.fr/rapport", 4000, language="fr")
        for model in (FIRST_READER, SECOND_READER):
            add_reading(c, ids["dev"], model)
        ids["own_site"] = add_source(c, "https://www.ordoexemplum.pl/report", 4000)
        add_matches(c, ids["own_site"], 3)
        ids["umlaut_site"] = add_source(c, "https://wuestenweg.de/about", 4000)
        add_matches(c, ids["umlaut_site"], 3)
        ids["mentions"] = add_source(c, "https://news.example/story", 4000)
        add_matches(c, ids["mentions"], 3, entity="organization:example-trust")
        ids["us_mentions"] = add_source(c, "https://news.example/us-story", 4000)
        add_matches(c, ids["us_mentions"], 5, entity="organization:example-ministries-usa")
        ids["parliament"] = add_source(c, "https://hansard.parliament.uk/debate", 4000)
        add_matches(c, ids["parliament"], 3)
        ids["recording"] = add_source(c, "https://www.youtube.com/watch?v=abc", 4000, publisher="Some Channel",
                                      times=True)
        add_matches(c, ids["recording"], 3)
        ids["two_matches"] = add_source(c, "https://few.org/a", 4000)
        add_matches(c, ids["two_matches"], 2)
        ids["same_site"] = [add_source(c, f"https://samesite.org/p{n}", 4000) for n in range(4)]
        for sid in ids["same_site"]:
            add_matches(c, sid, 30)
        ids["glossary"] = add_source(c, "https://glossary.org/terms", 3000)
        add_matches(c, ids["glossary"], 25)
        for model in (FIRST_READER, SECOND_READER):
            add_reading(c, ids["glossary"], model)
        ids["half_read"] = add_source(c, "https://half.org/a", 3000)
        add_matches(c, ids["half_read"], 20)
        add_reading(c, ids["half_read"], FIRST_READER)
        ids["long"] = add_source(c, "https://long.org/book", 25000)
        add_matches(c, ids["long"], 100)
        ids["merged"] = add_source(c, "https://copy.org/a", 4000, merged_into=ids["long"])
        ids["french"] = add_source(c, "https://fr.example/a", 4000, language="fr")
        add_matches(c, ids["french"], 30)
        ids["short"] = add_source(c, "https://short.org/a", 500)
        add_matches(c, ids["short"], 5)
        ids["failed"] = add_source(c, "https://failed.org/a", 4000)
        add_matches(c, ids["failed"], 30)
        for model in (FIRST_READER, SECOND_READER):
            add_reading(c, ids["failed"], model, outcome="failed")
            add_reading(c, ids["failed"], model, outcome="failed")
        ids["no_matches"] = add_source(c, "https://quiet.org/a", 4000)
    c.close()
    (tmp_path / "registry.md").write_text(REGISTRY, encoding="utf-8")
    (tmp_path / "registry_additions_2026-11-26.json").write_text(json.dumps(
        {"entities": [{"kind": "organization", "labels": ["ILGA Portugal"], "country": None}]}), encoding="utf-8")
    (tmp_path / "pilot.json").write_text(json.dumps({"sources": [{"id": ids["pilot"], "part": "sealed"}]}))
    (tmp_path / "testset.json").write_text(json.dumps({"entries": [
        {"key": "dev-one", "split": "dev", "urls": ["https://dev.fr/rapport"], "expect": []},
        {"key": "hold-one", "split": "holdout", "urls": ["https://holdout.org/a"], "expect": []}]}))
    (tmp_path / "glossaries.txt").write_text(f"{ids['glossary']}  # en, a glossary\n")
    return path, ids


def build_args(tmp_path, path, *extra):
    return ["build", "--db", str(path), "--out", str(tmp_path / "sheet.md"),
            "--pilot", str(tmp_path / "pilot.json"), "--testset", str(tmp_path / "testset.json"),
            "--glossaries", str(tmp_path / "glossaries.txt"), "--registry", str(tmp_path / "registry.md"),
            "--size", "8", "--reserve", "4", "--per-site", "2", "--max-chars", "20000", *extra]


def sheet_ids(text, section):
    part = text.split(f"## {section}", 1)[1].split("\n## ", 1)[0]
    return [shortlist.TICK.match(line).group(2) for line in part.splitlines() if line.startswith("- [")]


def test_european_organisations_come_from_the_registry_sections_and_countries(corpus, tmp_path):
    path, _ = corpus
    conn = shortlist.connect_read_only(path)
    found = shortlist.european_organisations(conn, tmp_path / "registry.md",
                                             [tmp_path / "registry_additions_2026-11-26.json"])
    # by the Country line; the European section only for an entry without one (it also lists an Australian group)
    assert set(found) == {"organization:example-trust", "organization:ordo-exemplum", "organization:wustenweg",
                          "organization:ilga-exampleland", "organization:hidden-dk",
                          "organization:countryless-group"}


def test_own_site_matches_the_organisation_name_in_the_address():
    forms = {"Ordo Exemplum": shortlist.compact("Ordo Exemplum"),
             "Wüstenweg": shortlist.compact("Wüstenweg"),
             "Stonewall": shortlist.compact("Stonewall")}
    assert shortlist.own_site("ordoexemplum.pl", forms) == "Ordo Exemplum"
    assert shortlist.own_site("en.ordoexemplum.org", forms) == "Ordo Exemplum"
    assert shortlist.own_site("wuestenweg.de", forms) == "Wüstenweg"
    assert shortlist.own_site("youtube.com/@ordoexemplum", forms) == "Ordo Exemplum"
    assert shortlist.own_site("stonewall.org.uk", forms) == "Stonewall"
    assert shortlist.own_site("stonewallinn.com", forms) is None


def test_parliaments_are_their_own_websites():
    for host in ("hansard.parliament.uk", "parliament.scot", "europarl.europa.eu", "pace.coe.int",
                 "lieu.house.gov", "apps.legislature.ky.gov", "ndlegis.gov", "stortinget.no"):
        assert shortlist.is_parliament(host), host
    for host in ("theparliamentmagazine.eu", "legislation.gov.uk", "digitalcommons.liberty.edu", "coe.int",
                 "youtube.com/UK Parliament"):
        assert not shortlist.is_parliament(host), host


def test_a_platform_item_is_balanced_by_its_channel():
    assert shortlist.site_key("https://www.youtube.com/watch?v=abc", "Some  Channel") == "youtube.com/Some Channel"
    assert shortlist.site_key("https://www.youtube.com/watch?v=abc", None).startswith("youtube.com/watch?")
    assert shortlist.site_key("https://youtu.be/AbC123", "Some Channel") == "youtube.com/Some Channel"
    assert shortlist.site_key("https://www.example.org/page", "Publisher") == "example.org"


def test_hours_count_only_the_reading_still_to_do():
    source = {"chars": 1_000_000, "readers_done": 0}
    reading, tagging = shortlist.hours(source)
    assert reading == pytest.approx(19.4 * 1000 / 3600)
    assert tagging == pytest.approx(19.0 * 1000 / 3600)
    assert shortlist.hours({**source, "readers_done": 1})[0] == pytest.approx(reading / 2)
    assert shortlist.hours({**source, "readers_done": 2}) == (0, tagging)


def test_selection_takes_turns_and_caps_each_website():
    found = {f"s{n}": {"id": f"s{n}", "chars": 1000, "site": "a.org" if n < 5 else f"site{n}.org"}
             for n in range(10)}
    lists = {shortlist.TEST: ["s9"], shortlist.PARLIAMENT: ["s0", "s1", "s2"], shortlist.RECORDING: ["s5"],
             shortlist.EUROPE: ["s3", "s6"], shortlist.DENSE: ["s4", "s7"], shortlist.MOST: ["s8", "s0"]}
    chosen, why, copies = shortlist.select(found, lists, size=6, reserve=2, per_site=2)
    assert chosen[0] == "s9" and why["s9"] == shortlist.TEST
    assert chosen[1:6] == ["s0", "s5", "s3", "s7", "s8"]   # a.org's two places taken by s0 and s3
    assert sum(1 for sid in chosen if found[sid]["site"] == "a.org") == 2
    assert chosen[6:] == ["s6"] and not copies            # nothing else fits: the lists ran out


def test_one_document_at_two_addresses_is_proposed_once():
    text = frozenset(f"p{n}" for n in range(10))
    found = {"a": {"id": "a", "chars": 1000, "site": "one.org", "passages": text},
             "b": {"id": "b", "chars": 1000, "site": "two.org", "passages": text - {"p0"} | {"x"}},
             "c": {"id": "c", "chars": 1000, "site": "three.org", "passages": frozenset({"p1", "p2", "y", "z"})}}
    lists = {shortlist.TEST: [], shortlist.PARLIAMENT: ["a", "b"], shortlist.RECORDING: [],
             shortlist.EUROPE: [], shortlist.DENSE: ["c"], shortlist.MOST: ["b"]}
    chosen, _, copies = shortlist.select(found, lists, size=3, reserve=0, per_site=5)
    assert chosen == ["a", "c"] and copies == {"b": "a"}   # 9 of b's 10 passages are a's; c shares 2 of 4


def test_the_same_report_cut_a_few_characters_apart_is_a_copy():
    found = {"a": {"id": "a", "chars": 532_122, "site": "one.org", "title": "Report 1", "passages": frozenset({"x"})},
             "b": {"id": "b", "chars": 532_152, "site": "two.org", "title": "REPORT  1", "passages": frozenset({"y"})},
             "c": {"id": "c", "chars": 90_000, "site": "two.org", "title": "Report 1", "passages": frozenset({"z"})}}
    lists = {shortlist.TEST: [], shortlist.PARLIAMENT: ["a", "b", "c"], shortlist.RECORDING: [],
             shortlist.EUROPE: [], shortlist.DENSE: [], shortlist.MOST: []}
    chosen, _, copies = shortlist.select(found, lists, size=3, reserve=0, per_site=5, max_chars=10**6)
    assert chosen == ["a", "c"] and copies == {"b": "a"}   # c: same title, another length (a generic title)
    assert shortlist.long_sources(found, lists, [], max_chars=100_000) == ["a"]


def test_build_writes_the_sheet_and_ticked_writes_the_sources_file(corpus, tmp_path, capsys):
    path, ids = corpus
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    assert shortlist.main(build_args(tmp_path, path)) == 0
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before     # read-only
    text = (tmp_path / "sheet.md").read_text()
    # never listed: pilot-v1, the holdout, merged copies, other languages, short pages, failed twice, no match
    for key in ("pilot", "holdout", "merged", "french", "short", "failed", "no_matches", "two_matches"):
        assert ids[key] not in text, key
    assert "pilot-v1 1" in text and "test set, holdout (counted, never listed) 1" in text
    proposed, reserve = sheet_ids(text, "Proposed"), sheet_ids(text, "Reserve")
    long_ones = sheet_ids(text, "Long sources")
    assert len(proposed) == 8 and proposed[0] == ids["dev"]
    assert long_ones == [ids["long"]] and ids["long"] not in proposed + reserve
    assert sum(1 for sid in proposed + reserve if sid in ids["same_site"]) == 2
    lines = {shortlist.TICK.match(line).group(2): line for line in text.splitlines() if line.startswith("- [")}
    assert all(lines[sid].startswith("- [x]") for sid in proposed)
    assert all(lines[sid].startswith("- [ ]") for sid in reserve + long_ones)
    assert "test set" in lines[ids["dev"]] and "already read" in lines[ids["dev"]] and " · fr · " in lines[ids["dev"]]
    assert "European org (site of Ordo Exemplum)" in lines[ids["own_site"]]
    assert "European org (site of Wüstenweg)" in lines[ids["umlaut_site"]]
    assert "European org (3 mentions)" in lines[ids["mentions"]]
    assert "European org" not in lines[ids["us_mentions"]]                # an American organisation
    assert "parliament" in lines[ids["parliament"]]
    assert "recording (4 min)" in lines[ids["recording"]] and "youtube.com/Some Channel" in lines[ids["recording"]]
    assert "glossary, already read" not in lines[ids["glossary"]]   # marks in order: read state, then glossary
    assert "already read, glossary" in lines[ids["glossary"]]
    assert "read by one reader" in lines[ids["half_read"]]
    out = capsys.readouterr().out
    assert "proposed 8, reserve 3" in out   # the lists ran out before 12

    # Sérgio unticks one and ticks one from the reserve
    edited = text.replace(lines[ids["parliament"]], lines[ids["parliament"]].replace("- [x]", "- [ ]"))
    edited = edited.replace(lines[reserve[0]], lines[reserve[0]].replace("- [ ]", "- [X]"))
    (tmp_path / "sheet.md").write_text(edited)
    assert shortlist.main(["ticked", str(tmp_path / "sheet.md"), "--out", str(tmp_path / "demo-set.txt")]) == 0
    picked = sources_from_file(tmp_path / "demo-set.txt")
    assert picked == [sid for sid in proposed if sid != ids["parliament"]] + [reserve[0]]

    # a second build never overwrites a sheet that may carry ticks
    assert shortlist.main(build_args(tmp_path, path)) == 2
    assert (tmp_path / "sheet.md").read_text() == edited


def test_ticked_reads_only_ticked_boxes_once(tmp_path):
    sheet = tmp_path / "s.md"
    sheet.write_text("- [x] src_aa — one · 1,000 chars\n- [ ] src_bb — two\n* [X] `src_cc` — three\n"
                     "- [x] src_aa — again\nsrc_dd not a box\n")
    assert [sid for sid, _ in shortlist.ticked_ids(sheet.read_text())] == ["src_aa", "src_cc"]
    assert shortlist.main(["ticked", str(sheet), "--out", str(tmp_path / "o.txt")]) == 0
    assert sources_from_file(tmp_path / "o.txt") == ["src_aa", "src_cc"]
    sheet.write_text("- [ ] src_aa\n")
    assert shortlist.main(["ticked", str(sheet), "--out", str(tmp_path / "o2.txt")]) == 2
    assert not (tmp_path / "o2.txt").exists()
