import json

import pytest

from archive import db
from archive.match import LabelSpec, build_match_report, eligible_labels, label_pattern, load_rules, run_match

NOW = "2026-11-09T12:00:00Z"
RULES = {"allowed_short_acronyms": {"SSA": "core"}, "context_required": {"gay": "identity word"}}


def spec(label, acronym=False):
    return LabelSpec(label, "term:x", None, acronym)


@pytest.mark.parametrize("label, text, hit", [
    ("ex-gay", "an Ex Gay ministry", "Ex Gay"),
    ("ex-gay", "the ex‑gay movement", "ex‑gay"),
    ("Same-Sex Attraction", "his same-sex\nattraction was", "same-sex\nattraction"),
    ("you're broken", "You’re broken, they said", "You’re broken"),
    ("pray the gay away", "They prayed the gay away", None),          # word changed: no match
    ("SSA", "struggling with SSA daily", "SSA"),
    ("SSA", "the ssa office", None),                                  # acronyms keep capitals
    ("SSA", "USSA is different", None),                               # not inside a word
    ("conversão", "terapia de conversao", None),                      # no accent folding
    ("métodos, programas y terapias", "los métodos, programas y terapias de", "métodos, programas y terapias"),
    ("métodos, programas", "métodos programas", "métodos programas"),  # the label's comma may be left out
    ("Adam and Eve, not Adam and Steve", "Adam and Eve – not Adam and Steve", "Adam and Eve – not Adam and Steve"),
    ("conversion therapy", "conversion, therapy", None),              # no comma where the label has none
    ("prattiċi ta' konverżjoni", "il-prattiċi ta’ konverżjoni", "prattiċi ta’ konverżjoni"),
    ("you're broken", "you' re broken", None),                        # an apostrophe inside a word stays tight
    ("Christian Counseling & Educational Foundation", "the Christian Counseling & Educational Foundation (CCEF)",
     "Christian Counseling & Educational Foundation"),                  # the label's "&" in the text
    ("Christian Counseling & Educational Foundation", "Christian Counseling\n& Educational Foundation",
     "Christian Counseling\n& Educational Foundation"),
    ("Christian Counseling & Educational Foundation", "Christian Counseling and Educational Foundation", None),
    ("Christian Counseling and Educational Foundation", "Christian Counseling & Educational Foundation", None),
    ("conversion therapy", "conversion & therapy", None),               # no "&" where the label has none
    ("U.S. Department of Health and Human Services", "the U.S. Department of Health and Human Services said",
     "U.S. Department of Health and Human Services"),                   # full stops as the label has them
    ("U.S. Department of Health and Human Services", "the U. S. Department of Health and Human Services",
     "U. S. Department of Health and Human Services"),
    ("U.S. Department of Health and Human Services", "the US Department of Health and Human Services", None),
    ("Dr. Sybrand de Vaal", "said Dr. Sybrand de Vaal.", "Dr. Sybrand de Vaal"),
    ("Dr. Sybrand de Vaal", "said Dr Sybrand de Vaal", "Dr Sybrand de Vaal"),  # the full stop may be left out
    ("P.A.T.H", "the P.A.T.H. network", "P.A.T.H"),
    ("P.A.T.H", "the p.a.t.h network", None),                           # still an acronym: capitals kept
    ("ILGA-Europe Intersections 2.0", "ILGA-Europe Intersections 2.0 (2023)", "ILGA-Europe Intersections 2.0"),
    ("conversion therapy", "about conversion. Therapy was", None),      # no full stop where the label has none
])
def test_label_pattern(label, text, hit):
    found = label_pattern(spec(label, label.isupper())).search(text)
    assert (found.group(0) if found else None) == hit


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps(RULES))
    texts = {
        "s1": "They spoke of unwanted same-sex attraction and of SSA. Footer: Donate to Example Ministry today.",
        "s2": "Critics call SSA a euphemism. Footer: Donate to Example Ministry today.",
        "s3": "A gay man left the IFTCC conference. Footer: Donate to Example Ministry today.",
    }
    with connection:
        connection.execute("INSERT INTO concept(id, scheme, pref_label, created_at) VALUES"
                           " ('term:ssa','term','SSA',?), ('term:ussa','term','USSA',?),"
                           " ('term:gay','term','Gay',?), ('term:donate','term','Example Ministry',?)",
                           (NOW, NOW, NOW, NOW))
        for i, (cid, label, kind) in enumerate([("term:ssa", "SSA", "pref"), ("term:ssa", "Same-Sex Attraction", "alt"),
                                               ("term:ussa", "Unwanted Same-Sex Attraction", "alt"),
                                               ("term:gay", "Gay", "pref"), ("term:donate", "Example Ministry", "pref")]):
            connection.execute("INSERT INTO concept_label(id, concept_id, label, normalized_label, language, kind,"
                               " created_at) VALUES (?,?,?,?, 'en', ?, ?)", (f"l{i}", cid, label, label.lower(), kind, NOW))
        connection.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at)"
                           " VALUES ('organization:iftcc', 'organization', 'IFTCC', 'iftcc', ?)", (NOW,))
        connection.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                           " VALUES ('v1', 'organization:iftcc', 'IFTCC', 'iftcc', 'pref', ?)", (NOW,))
        for n, (sid, text) in enumerate(texts.items(), 1):
            connection.execute("INSERT INTO source(id, url, published_date, published_date_certainty, created_at)"
                               " VALUES (?,?, '2019', 'exact', ?)", (sid, f"https://e{n}.org/", NOW))
            connection.execute("INSERT INTO source_version(id, source_id, sha256, path, acquisition_route, created_at)"
                               " VALUES (?,?,?, 'x', 'live_fetch', ?)", (f"v{n}", sid, f"{n}" * 64, NOW))
            body, footer = text.split(" Footer: ")
            body += " "
            footer = "Footer: " + footer
            for seq, (start, chunk) in enumerate([(0, body), (len(body), footer)], 1):
                from archive.passages import sha256_text
                connection.execute(
                    "INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256, language,"
                    " created_at) VALUES (?,?,?,?,?,?,?, 'en', ?)",
                    (f"p{n}{seq}", f"v{n}", seq, start, start + len(chunk), chunk, sha256_text(chunk), NOW))
    yield connection, rules
    connection.close()


def test_eligible_labels(conn):
    connection, rules = conn
    specs, excluded = eligible_labels(connection, load_rules(rules))
    assert {s.label for s in specs} == {"SSA", "Same-Sex Attraction", "Unwanted Same-Sex Attraction",
                                        "Example Ministry", "IFTCC"}
    assert excluded == [{"label": "Gay", "target": "term:gay", "reason": "context_required"}]


def test_run_match(conn):
    connection, rules = conn
    report = run_match(connection, rules_path=rules, log=lambda line: None)
    usages = {(r["passage_id"], r["quote"], r["concept_id"] or r["entity_id"]) for r in
              connection.execute("SELECT * FROM usage")}
    assert ("p11", "unwanted same-sex attraction", "term:ussa") in usages
    assert not any(q == "same-sex attraction" for _, q, _ in usages)         # inside the longer match
    assert ("p11", "SSA", "term:ssa") in usages and ("p21", "SSA", "term:ssa") in usages
    assert ("p31", "IFTCC", "organization:iftcc") in usages
    row = connection.execute("SELECT * FROM usage WHERE passage_id = 'p11' AND concept_id = 'term:ssa'").fetchone()
    passage = connection.execute("SELECT text FROM passage WHERE id = 'p11'").fetchone()[0]
    assert passage[row["char_start"]:row["char_end"]] == row["quote"] == "SSA"
    assert (row["date"], row["found_by"], row["stance"], row["language"]) == ("2019", "exact_match", "unknown", "en")
    # the footer repeats in 3 sources: furniture, counted apart, no evidence
    assert report["usages_in_furniture"] == 3
    states = dict(connection.execute("SELECT id, evidence_state FROM concept").fetchall())
    assert states == {"term:ssa": "recurrent", "term:ussa": "located", "term:gay": "unlocated",
                      "term:donate": "unlocated"}
    assert connection.execute("SELECT evidence_state FROM entity").fetchone()[0] == "located"
    first = connection.execute("SELECT COUNT(*) FROM usage").fetchone()[0]
    again = run_match(connection, rules_path=rules, log=lambda line: None)
    assert connection.execute("SELECT COUNT(*) FROM usage").fetchone()[0] == first
    assert again["usages_replaced"] == first
    top = {r["id"]: r for r in build_match_report(connection)["top_concepts"]}
    assert top["term:ssa"]["sources"] == 2 and top["term:donate"]["furniture_usages"] == 3


def test_names_with_ampersands_and_full_stops_are_found_through_the_index(conn):
    from archive.passages import sha256_text
    connection, rules = conn
    names = [("organization:hhs", "U.S. Department of Health and Human Services", "pref"),
             ("organization:ccef", "Christian Counseling & Educational Foundation", "pref"),
             ("organization:ccef", "Christian Counseling and Educational Foundation", "alt"),
             ("organization:path", "P.A.T.H", "abbreviation"),
             ("person:vaal", "Dr. Sybrand de Vaal", "alt"), ("person:vaal", "Dr Sybrand de Vaal", "alt")]
    text = ("The U.S. Department of Health and Human Services wrote to the Christian Counseling & Educational "
            "Foundation, also called the Christian Counseling and Educational Foundation, and to P.A.T.H. "
            "Dr. Sybrand de Vaal and Dr Sybrand de Vaal answered.")
    with connection:
        for i, (eid, label, kind) in enumerate(names):
            connection.execute("INSERT OR IGNORE INTO entity(id, kind, label, normalized_label, created_at)"
                               " VALUES (?, ?, ?, ?, ?)", (eid, eid.split(":")[0], label, label.lower(), NOW))
            connection.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                               " VALUES (?,?,?,?,?,?)", (f"n{i}", eid, label, label.lower(), kind, NOW))
        connection.execute("INSERT INTO source(id, url, created_at) VALUES ('s9', 'https://e9.org/', ?)", (NOW,))
        connection.execute("INSERT INTO source_version(id, source_id, sha256, path, acquisition_route, created_at)"
                           " VALUES ('v9', 's9', ?, 'x', 'live_fetch', ?)", ("9" * 64, NOW))
        connection.execute("INSERT INTO passage(id, version_id, sequence, char_start, char_end, text, text_sha256,"
                           " language, created_at) VALUES ('p91', 'v9', 1, 0, ?, ?, ?, 'en', ?)",
                           (len(text), text, sha256_text(text), NOW))
    specs, _ = eligible_labels(connection, load_rules(rules))
    assert {"Dr. Sybrand de Vaal", "Dr Sybrand de Vaal"} <= {s.label for s in specs}   # different patterns
    run_match(connection, rules_path=rules, log=lambda line: None)
    found = sorted((r["quote"], r["entity_id"]) for r in connection.execute(
        "SELECT quote, entity_id FROM usage WHERE passage_id = 'p91'"))
    assert found == [("Christian Counseling & Educational Foundation", "organization:ccef"),
                     ("Christian Counseling and Educational Foundation", "organization:ccef"),
                     ("Dr Sybrand de Vaal", "person:vaal"), ("Dr. Sybrand de Vaal", "person:vaal"),
                     ("P.A.T.H", "organization:path"),
                     ("U.S. Department of Health and Human Services", "organization:hhs")]


def test_inside_url():
    from archive.match import inside_url
    text = "See jonahweb.org/library/model-for-healing-homosexuality.html (visited). Healing homosexuality is"
    first = text.index("healing-homosexuality")
    second = text.index("Healing homosexuality")
    assert inside_url(text, first, first + 21)
    assert not inside_url(text, second, second + 21)
    assert inside_url("at https://x.org/ssa-page now", 18, 21)


def test_boundary_concepts_are_matched_but_not_counted_as_change_effort_vocabulary(conn):
    from archive.match import to_markdown
    connection, rules = conn
    with connection:
        connection.execute("UPDATE concept SET notation = 'boundary' WHERE id = 'term:ussa'")
    report = run_match(connection, rules_path=rules, log=lambda line: None)
    assert "term:ussa" not in {r["id"] for r in report["top_concepts"]}
    assert {r["id"]: r["notation"] for r in report["reference_terms"]}["term:ussa"] == "boundary"
    assert "| USSA | boundary | 1 | 1 |" in to_markdown(report)


def test_held_wordings_are_listed_not_matched(conn):
    from archive.match import to_markdown
    connection, rules = conn
    with connection:
        connection.execute("UPDATE concept_label SET review_state = 'disputed'"
                           " WHERE label = 'Unwanted Same-Sex Attraction'")
    report = run_match(connection, rules_path=rules, log=lambda line: None)
    assert report["excluded"]["held"] == 1
    assert not connection.execute("SELECT 1 FROM usage WHERE concept_id = 'term:ussa'").fetchone()
    text = to_markdown(report)
    assert "## Held wordings (potential, need verification; not matched)" in text and "| Unwanted Same-Sex Attraction | term:ussa |" in text
