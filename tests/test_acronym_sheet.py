"""scripts/acronym_sheet.py: the acronym check's findings as items Sérgio answers once; his yes -> seed files."""
import json
import re
import sys
from pathlib import Path

from archive import acronyms
from archive.passages import sha256_text
from tests.test_acronyms import NOW, conn  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import acronym_sheet as sheet  # noqa: E402


def _source(c, sid, text, usages=()):
    with c:
        c.execute("INSERT INTO source(id, url, title, created_at) VALUES (?, ?, ?, ?)",
                  (sid, f"https://example.org/{sid}", f"Title {sid}", NOW))
        c.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route, byte_size,"
                  " created_at) VALUES (?,?,?, 'x', 'text/html', 'live_fetch', 1, ?)", (f"ver_{sid}", sid, sha256_text(sid), NOW))
        c.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                  " created_at) VALUES (?,?,1,0,?,?,?, 'en', ?)", (f"p_{sid}", f"ver_{sid}", len(text), text,
                                                                  sha256_text(text), NOW))
        for quote, target in usages:
            start = text.index(quote)
            c.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, concept_id, entity_id,"
                      " found_by, run_id, created_at, evidence_state) VALUES (?,?,?,?,?,?,?,?, 'exact_match', 'run_m', ?,"
                      " 'located')", (f"use_{sid}_{quote}", f"p_{sid}", start, start + len(quote), quote, sha256_text(quote),
                                      target if target.startswith("term:") else None,
                                      target if target.startswith("org:") else None, NOW))


def _answer(path, answers):
    text = path.read_text()
    for n, said in answers.items():
        text = re.sub(rf"(## {n} · .*?- Answer[^:]*:)", rf"\g<1> {said}", text, count=1, flags=re.S)
    path.write_text(text)


def test_a_sheet_asks_once_applies_yes_to_seed_files_and_asks_again_only_when_it_spreads(conn, tmp_path):
    for n in (1, 2):
        _source(conn, f"src_pt{n}", "A Associação ILGA Portugal disse.", [("ILGA", "org:ilga")])
    for n in (1, 2, 3):
        _source(conn, f"src_adf{n}", "The Alliance Defending Freedom (ADF) argued.")
    acronyms.find_pairs(conn, log=lambda m: None)
    acronyms.check(conn)
    conn.commit()
    folder, seeds = tmp_path / "review", tmp_path / "seeds"
    seeds.mkdir()
    args = ["--db", str(tmp_path / "a.db"), "--folder", str(folder), "--seeds", str(seeds)]
    assert sheet.main(args) == 0
    key = json.loads((folder / "keys" / "acronyms-sheet-01.json").read_text())
    by = {(i["part"], i["label"]): i["n"] for i in key["items"]}
    a = by[("A", "International Lesbian and Gay Association")]
    b = by[("B", "skadelig seksuell atferd")]
    c = by[("C", "ILGA Portugal")]
    d = by[("D", "Alliance Defending Freedom")]
    path = folder / "researcher" / key["file"]
    text = path.read_text()
    assert "## 1 · " in text and "- Answer (yes / held / no): " in text and "Name (edit if needed): ILGA Portugal" in text
    _answer(path, {a: "yes former_name", b: "other", c: "branch", d: "organisation"})
    assert sheet.main(args + ["--apply", "1"]) == 0
    registry = json.loads(next(seeds.glob("registry_additions_*.json")).read_text())
    assert {"entity": "org:ilga", "label": "International Lesbian and Gay Association", "kind": "former_name"}.items() \
        <= registry["variants"][0].items()
    assert [e["labels"] for e in registry["entities"]] == [["ILGA Portugal"], ["Alliance Defending Freedom", "ADF"]]
    assert registry["decided_by"].startswith("Sérgio") and "D34" in registry["evidence"]
    assert not list(seeds.glob("lexicon_additions_*.json"))   # "other" adds nothing

    assert sheet.main(args) == 0                                # answered items are not asked again
    second = json.loads((folder / "keys" / "acronyms-sheet-02.json").read_text())
    assert not {(i["part"], i["label"]) for i in second["items"]} & {("A", "International Lesbian and Gay Association"),
                                                                      ("B", "skadelig seksuell atferd"),
                                                                      ("C", "ILGA Portugal")}
    for n in (2, 3):                                            # the declined meaning spreads to two more sources
        _source(conn, f"src_no{n}", "Om skadelig seksuell atferd (SSA) hos unge.", [("SSA", "term:ssa")])
    acronyms.find_pairs(conn, log=lambda m: None)
    conn.commit()
    assert sheet.main(args) == 0
    third = json.loads((folder / "keys" / "acronyms-sheet-03.json").read_text())
    again = [i for i in third["items"] if i["label"] == "skadelig seksuell atferd"]
    assert again and again[0]["before"]["answer"] == "other"
    assert "You answered **other** on sheet 1" in (folder / "researcher" / third["file"]).read_text()


def test_a_wrong_answer_stops_the_apply(conn, tmp_path):
    acronyms.find_pairs(conn, log=lambda m: None)
    acronyms.check(conn)
    conn.commit()
    folder, seeds = tmp_path / "review", tmp_path / "seeds"
    seeds.mkdir()
    args = ["--db", str(tmp_path / "a.db"), "--folder", str(folder), "--seeds", str(seeds)]
    sheet.main(args)
    key = json.loads((folder / "keys" / "acronyms-sheet-01.json").read_text())
    _answer(folder / "researcher" / key["file"], {key["items"][0]["n"]: "perhaps"})
    assert sheet.main(args + ["--apply", "1"]) == 2 and not list(seeds.iterdir())


def test_claudes_rulings_file_beside_the_keys_is_not_a_sheet(conn, tmp_path):
    for n in (1, 2, 3):
        _source(conn, f"src_adf{n}", "The Alliance Defending Freedom (ADF) argued.")
    acronyms.find_pairs(conn, log=lambda m: None)
    acronyms.check(conn)
    conn.commit()
    folder, seeds = tmp_path / "review", tmp_path / "seeds"
    seeds.mkdir()
    args = ["--db", str(tmp_path / "a.db"), "--folder", str(folder), "--seeds", str(seeds)]
    assert sheet.main(args) == 0
    key = json.loads((folder / "keys" / "acronyms-sheet-01.json").read_text())
    _answer(folder / "researcher" / key["file"], {key["items"][0]["n"]: "organisation"})
    # Claude's rulings, kept beside the key as on 26 Nov: no "file", and not a sheet
    (folder / "keys" / "acronyms-sheet-01-claude.json").write_text(json.dumps(
        {"by": "Claude (test)", "on": "2026-11-26", "rulings": [{"n": 1, "answer": "organisation"}]}))
    assert [p.name for p in sheet.sheet_keys(folder)] == ["acronyms-sheet-01.json"]
    assert sheet.earlier(folder)                                # sheet 1's answer is still remembered
    assert sheet.main(args) == 0                                # no KeyError: 'file'
    assert (folder / "keys" / "acronyms-sheet-02.json").exists()
    assert not (folder / "keys" / "acronyms-sheet-03.json").exists()   # numbered 2, not 3
    assert json.loads((folder / "keys" / "acronyms-sheet-02.json").read_text())["sheet"] == 2


def test_claude_pre_answers_the_sure_items_and_apply_records_which_answers_were_its(conn, tmp_path):
    for n in (1, 2):
        _source(conn, f"src_pt{n}", "A Associação ILGA Portugal disse.", [("ILGA", "org:ilga")])
    for n in (1, 2, 3):
        _source(conn, f"src_adf{n}", "The Alliance Defending Freedom (ADF) argued.")
    acronyms.find_pairs(conn, log=lambda m: None)
    acronyms.check(conn)
    conn.commit()
    folder, seeds = tmp_path / "review", tmp_path / "seeds"
    seeds.mkdir()
    args = ["--db", str(tmp_path / "a.db"), "--folder", str(folder), "--seeds", str(seeds)]
    sheet.main(args)
    key = json.loads((folder / "keys" / "acronyms-sheet-01.json").read_text())
    by = {(i["part"], i["label"]): i["n"] for i in key["items"]}
    a, b = by[("A", "International Lesbian and Gay Association")], by[("B", "skadelig seksuell atferd")]
    c, d = by[("C", "ILGA Portugal")], by[("D", "Alliance Defending Freedom")]
    rulings = tmp_path / "rulings.json"
    rulings.write_text(json.dumps({"by": "Claude (test)", "on": "2026-11-25", "rulings": [
        {"n": a, "answer": "yes former_name", "confidence": "high", "reason": "its earlier name"},
        {"n": b, "answer": "other", "confidence": "high", "reason": "harmful sexual behaviour"},
        {"n": c, "answer": "branch", "confidence": "low", "reason": "a member organisation"},
        {"n": d, "answer": "organisation", "confidence": "medium", "reason": "formerly the Alliance Defense Fund",
         "name": "Alliance Defending Freedom / Alliance Defense Fund"}]}))
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"by": "x", "on": "x", "rulings": [{"n": a, "answer": "maybe", "confidence": "high",
                                                                    "reason": "?"}]}))
    assert sheet.main(args + ["--pre-answer", "1", "--rulings", str(bad)]) == 2
    assert sheet.main(args + ["--pre-answer", "1", "--rulings", str(rulings)]) == 0
    path = folder / "researcher" / key["file"]
    answers = sheet.read_answers(path.read_text())
    assert answers[a]["answer"] == "yes" and answers[a]["extra"] == "former_name"
    assert answers[c]["answer"] is None                         # low: left for Sérgio, with the leaning shown
    assert "- Claude (low): leaning **branch**. a member organisation" in path.read_text()
    assert answers[d]["name"] == "Alliance Defending Freedom / Alliance Defense Fund"
    assert "Pre-answered by Claude (test) on 2026-11-25" in path.read_text()
    assert sheet.main(args + ["--pre-answer", "1", "--rulings", str(rulings)]) == 2   # never over answers

    _answer(path, {c: "branch"})                                # he answers the open one as it leaned
    text = path.read_text().replace("- Answer (same / other): other", "- Answer (same / other): same")
    path.write_text(text)                                       # and changes one of Claude's
    assert sheet.main(args + ["--apply", "1"]) == 0
    registry = json.loads(next(seeds.glob("registry_additions_*.json")).read_text())
    adf = next(e for e in registry["entities"] if e["labels"][0] == "Alliance Defending Freedom")
    assert adf["labels"] == ["Alliance Defending Freedom", "Alliance Defense Fund", "ADF"]
    assert adf["claude"] == {"answer": "organisation (Alliance Defending Freedom / Alliance Defense Fund)",
                             "confidence": "medium", "filled_in": True, "same": True}
    assert registry["variants"][0]["claude"]["same"] and "Pre-answered by Claude (test)" in registry["evidence"]
    lexicon = json.loads(next(seeds.glob("lexicon_additions_*.json")).read_text())
    assert lexicon["variants"][0]["claude"] == {"answer": "other", "confidence": "high", "filled_in": True,
                                                "same": False}


def test_part_d_takes_a_publication_a_reference_term_and_a_related_term(conn):
    item = lambda n: {"n": n, "part": "D", "acronym": f"X{n}", "label": f"name {n}", "sources": 3, "memory": f"D|{n}"}
    key = {"items": [item(1), item(2), item(3), {**item(4), "claude": {"answer": "term", "confidence": "low"}}]}
    answers = {1: {"answer": "publication", "extra": "", "name": "International Classification of Diseases"},
               2: {"answer": "term", "extra": "reference term:ssa", "name": "congenital adrenal hyperplasia"},
               3: {"answer": "term", "extra": "reference term:nothing", "name": "x"},
               4: {"answer": "term", "extra": "reference", "name": "name 4"}}
    lexicon, registry, problems = sheet.seeds_from(conn, key, answers)
    assert registry["entities"] == [{"kind": "publication", "labels": ["International Classification of Diseases", "X1"],
                                     "decision": "D34", "sources": 3}]
    assert lexicon["concepts"][0]["notation"] == "reference" and lexicon["concepts"][0]["related"] == ["term:ssa"]
    assert problems == ["item 3: after term, only 'reference' and term ids (term:nothing)"]
    assert lexicon["concepts"][1]["claude"]["same"]             # 'term reference' is the leaning 'term'


def test_a_filled_in_reference_answered_as_a_counted_term_is_a_change(conn):
    # Sheet 2, 30 Nov: Claude filled in 'term reference' for EMDR (medium); Sérgio answered 'term' (a practice,
    # so it counts for the gate). That is a change of Claude's ruling, and the tally must say so.
    item = {"n": 44, "part": "D", "acronym": "EMDR", "label": "eye movement desensitization and reprocessing",
            "sources": 21, "memory": "D|EMDR",
            "claude": {"answer": "term reference", "confidence": "medium",
                       "name": "eye movement desensitization and reprocessing"}}
    name = "eye movement desensitization and reprocessing"
    counted = sheet.seeds_from(conn, {"items": [item]}, {44: {"answer": "term", "extra": "", "name": name}})[0]
    kept = sheet.seeds_from(conn, {"items": [item]}, {44: {"answer": "term", "extra": "reference", "name": name}})[0]
    assert "notation" not in counted["concepts"][0] and counted["concepts"][0]["claude"]["same"] is False
    assert kept["concepts"][0]["notation"] == "reference" and kept["concepts"][0]["claude"]["same"] is True
