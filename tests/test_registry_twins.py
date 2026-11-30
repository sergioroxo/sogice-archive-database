import hashlib
import json

import pytest

from archive import db
from archive.passages import sha256_text
from archive.read import EntityResolver
from archive.registry_twins import (ACTOR_ID, find_twins, reference_columns, references, run_twins, to_markdown,
                                    undo_twin)
from archive.seeds import load_all, normalize_label
from tests.test_seeds import seeds_dir  # noqa: F401  (fixture)

NOW = "2026-11-30T12:00:00Z"
PAHO = "organization:pan-american-health-organization"
ECHR = "publication:european-convention-on-human-rights"


def reader_id(name, kind="organization"):
    return "ent_" + hashlib.sha256(f"model|{kind}|{normalize_label(name)}".encode()).hexdigest()[:16]


TWIN = reader_id("Pan American Health Organization")
ACRONYM = reader_id("PAHO")
LAW = reader_id("European Convention on Human Rights", "law")


def entity(conn, entity_id, kind, label):
    conn.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES (?,?,?,?,?)",
                 (entity_id, kind, label, normalize_label(label), NOW))


def variant(conn, entity_id, label, kind="alt"):
    conn.execute("INSERT INTO entity_variant(id, entity_id, label, normalized_label, kind, created_at)"
                 " VALUES (?,?,?,?,?,?)", (f"var_{entity_id}_{label}", entity_id, label, normalize_label(label),
                                          kind, NOW))


def reader_record(conn, name, kind="organization"):
    """A record the readers made, as ``read.write_reading`` makes it."""
    decide = lambda *a: None   # noqa: E731
    entity_id, created = EntityResolver(conn).find_or_create(name, kind, decide=decide)
    assert created and entity_id == reader_id(name, kind)
    return entity_id


def usage(conn, usage_id, **refs):
    quote = f"words of {usage_id}"
    conn.execute("INSERT INTO usage(id, quote, quote_sha256, found_by, run_id, created_at, evidence_state,"
                 f" {', '.join(refs)}) VALUES (?,?,?, 'model', 'run_read', ?, 'unlocated', {', '.join('?' for _ in refs)})",
                 (usage_id, quote, sha256_text(quote), NOW, *refs.values()))


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "t.db")
    db.init_db(connection)
    with connection:
        connection.execute("INSERT INTO run(id, role, model, started_at) VALUES ('run_read', 'reading', 'm', ?)",
                           (NOW,))
        connection.execute("INSERT INTO source(id, url, created_at) VALUES ('src_1', 'https://example.org/a', ?)",
                           (NOW,))
        connection.execute("INSERT INTO source_version(id, source_id, sha256, path, mime_type, acquisition_route,"
                           " byte_size, created_at) VALUES ('ver_1', 'src_1', ?, 'x', 'text/html', 'live_fetch',"
                           " 1, ?)", (sha256_text("ver_1"), NOW))
        # The readers met these names before the registry had them ...
        twin = reader_record(connection, "Pan American Health Organization")
        acronym = reader_record(connection, "PAHO")
        law = reader_record(connection, "European Convention on Human Rights", "law")
        # ... then a seed added the curated records.
        entity(connection, PAHO, "organization", "Pan American Health Organization")
        variant(connection, PAHO, "Pan American Health Organization", "pref")
        variant(connection, PAHO, "PAHO", "abbreviation")
        entity(connection, ECHR, "publication", "European Convention on Human Rights")
        usage(connection, "use_mention", entity_id=twin)
        usage(connection, "use_voice", speaker_entity_id=twin, quoted_party_entity_id=twin,
              intermediary_entity_id=twin)
        usage(connection, "use_curated", entity_id=PAHO)
        usage(connection, "use_acronym", entity_id=acronym)
        usage(connection, "use_law", entity_id=law)
        connection.execute("INSERT INTO relation(id, subject_entity_id, subject_label, type, object_entity_id,"
                           " object_label, created_at) VALUES ('rel_1', ?, 'PAHO', 'funded_by', ?, 'PAHO', ?)",
                           (twin, twin, NOW))
        connection.execute("INSERT INTO relation(id, subject_entity_id, subject_label, type, object_entity_id,"
                           " object_label, created_at) VALUES ('rel_law', ?, 'ECHR', 'cites', ?, 'PAHO', ?)",
                           (law, acronym, NOW))
        connection.execute("INSERT INTO claim(id, claimant_entity_id, claimant_label, text, created_at)"
                           " VALUES ('clm_1', ?, 'PAHO', 'a claim', ?)", (twin, NOW))
        connection.execute("INSERT INTO section(id, version_id, sequence, type, speaker_entity_id, created_at)"
                           " VALUES ('sec_1', 'ver_1', 1, 'debate_turn', ?, ?)", (twin, NOW))
        connection.execute("INSERT INTO definition(id, usage_id, source_id, term, normalized_term, entity_id, run_id,"
                           " created_at) VALUES ('def_1', 'use_mention', 'src_1', 'PAHO', 'paho', ?, 'run_read', ?)",
                           (twin, NOW))
    yield connection
    connection.close()


pointing_at = references   # 'table.column' -> ids of the rows that point at an entity


def test_every_column_that_points_at_an_entity_is_moved(conn):
    names = {f"{t}.{c}" for t, c, _ in reference_columns(conn)}
    assert names == {"usage.entity_id", "usage.speaker_entity_id", "usage.quoted_party_entity_id",
                     "usage.intermediary_entity_id", "relation.subject_entity_id", "relation.object_entity_id",
                     "claim.claimant_entity_id", "section.speaker_entity_id", "definition.entity_id"}


def test_two_records_with_one_name_become_one(conn):
    before = pointing_at(conn, TWIN)
    report = run_twins(conn)
    assert [p["reader_id"] for p in report["pairs"]] == [TWIN] and len(report["decisions"]) == 1
    assert pointing_at(conn, TWIN) == {}                                   # nothing points at the twin now
    after = pointing_at(conn, PAHO)
    for name, ids in before.items():
        assert set(ids) <= set(after[name])
    assert set(after["usage.entity_id"]) == {"use_mention", "use_curated"}
    row = conn.execute("SELECT review_state, visibility FROM entity WHERE id = ?", (TWIN,)).fetchone()
    assert tuple(row) == ("superseded", "internal")                              # kept, never deleted
    d = conn.execute("SELECT * FROM decision WHERE id = ?", (report["decisions"][0],)).fetchone()
    assert (d["actor_kind"], d["actor_id"], d["action"], d["target_id"]) == ("model", ACTOR_ID, "merge", TWIN)
    assert d["reason"].startswith("Exact normalised name") and d["run_id"] == report["run_id"]
    previous, new = json.loads(d["previous_state"]), json.loads(d["new_state"])
    assert previous["review_state"] == "proposed" and previous["rows"] == before
    assert new["merged_into"] == PAHO and new["moved"]["usage.entity_id"] == 1
    assert report["totals"]["attach"]["rows"] == {"claim": 1, "definition": 1, "relation": 1, "section": 1,
                                                  "usage": 2}
    assert db.verify_decision_chain(conn).ok
    # New readings of the name attach to the curated record.
    assert EntityResolver(conn).find("Pan American Health Organization") == PAHO


def test_a_variant_name_is_held_not_attached(conn):
    report = run_twins(conn)
    held = {h["reader_id"]: h for h in report["held"]}
    assert held[ACRONYM]["why"] == "name is only a variant of the curated record"
    assert held[ACRONYM]["curated_id"] == PAHO and held[ACRONYM]["moved"] == {
        "relation.object_entity_id": 1, "usage.entity_id": 1}
    assert pointing_at(conn, ACRONYM)["usage.entity_id"] == ["use_acronym"]
    assert conn.execute("SELECT review_state FROM entity WHERE id = ?", (ACRONYM,)).fetchone()[0] == "proposed"
    assert "PAHO" in to_markdown(report)


def test_a_kind_mismatch_is_untouched(conn):
    report = run_twins(conn)
    held = {h["reader_id"]: h for h in report["held"]}
    assert held[LAW]["why"] == "same name, another kind" and held[LAW]["curated_id"] == ECHR
    assert pointing_at(conn, LAW) == {"relation.subject_entity_id": ["rel_law"], "usage.entity_id": ["use_law"]}
    assert conn.execute("SELECT review_state FROM entity WHERE id = ?", (LAW,)).fetchone()[0] == "proposed"
    assert conn.execute("SELECT COUNT(*) FROM decision WHERE target_id = ?", (LAW,)).fetchone()[0] == 0


def test_dry_run_changes_nothing(conn):
    head = db.chain_head(conn)
    report = run_twins(conn, dry_run=True)
    assert report["run_id"] is None and report["decisions"] == [] and len(report["pairs"]) == 1
    assert report["totals"]["attach"]["by_column"]["usage.entity_id"] == 1
    assert db.chain_head(conn) == head and pointing_at(conn, TWIN)


def test_idempotent(conn):
    run_twins(conn)
    decisions = conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0]
    runs = conn.execute("SELECT COUNT(*) FROM run").fetchone()[0]
    again = run_twins(conn)
    assert again["pairs"] == [] and again["stragglers"] == [] and again["decisions"] == []
    assert conn.execute("SELECT COUNT(*) FROM decision").fetchone()[0] == decisions
    assert conn.execute("SELECT COUNT(*) FROM run").fetchone()[0] == runs


def test_rows_that_reach_an_attached_twin_later_follow_it(conn):
    first = run_twins(conn)
    with conn:   # a reading made with the old resolver, after the attachment
        usage(conn, "use_late", entity_id=TWIN)
    second = run_twins(conn)
    assert [s["reader_id"] for s in second["stragglers"]] == [TWIN] and len(second["decisions"]) == 1
    d = conn.execute("SELECT action, new_state FROM decision WHERE id = ?", (second["decisions"][0],)).fetchone()
    assert d["action"] == "attach" and json.loads(d["new_state"])["after"] == first["decisions"][0]
    assert pointing_at(conn, TWIN) == {}
    assert run_twins(conn)["decisions"] == []


def test_undo_restores_and_is_not_redone(conn):
    before = pointing_at(conn, TWIN)
    first = run_twins(conn)
    with conn:
        usage(conn, "use_late", entity_id=TWIN)
    run_twins(conn)
    with conn:
        undone = undo_twin(conn, first["decisions"][0], reason="two bodies of one name", actor_id="sergio")
    assert len(undone) == 2 and all(u["action"] == "undo" and u["actor_kind"] == "researcher" for u in undone)
    restored = pointing_at(conn, TWIN)
    assert restored == {**before, "usage.entity_id": sorted(before["usage.entity_id"] + ["use_late"])}
    assert pointing_at(conn, PAHO)["usage.entity_id"] == ["use_curated"]
    assert tuple(conn.execute("SELECT review_state, visibility FROM entity WHERE id = ?", (TWIN,)).fetchone()) \
        == ("proposed", "internal")
    assert db.verify_decision_chain(conn).ok
    again = run_twins(conn)                                                       # an undone attachment stays undone
    assert again["decisions"] == [] and {h["reader_id"]: h["why"] for h in again["held"]}[TWIN] \
        == "attached once and undone: kept apart"
    with pytest.raises(ValueError, match="already undone"):
        undo_twin(conn, first["decisions"][0], reason="again", actor_id="sergio")
    with pytest.raises(ValueError, match="not a registry-twins"):
        undo_twin(conn, undone[0]["id"], reason="x", actor_id="sergio")


def test_undo_leaves_rows_that_moved_on(conn):
    first = run_twins(conn)
    other = "organization:another-body"
    with conn:
        entity(conn, other, "organization", "Another Body")
        conn.execute("UPDATE usage SET entity_id = ? WHERE id = 'use_mention'", (other,))  # a later ruling
        undone = undo_twin(conn, first["decisions"][0], reason="x", actor_id="sergio")
    assert json.loads(undone[0]["new_state"])["left_in_place"] == {"usage.entity_id": 1}
    assert conn.execute("SELECT entity_id FROM usage WHERE id = 'use_mention'").fetchone()[0] == other


def test_two_curated_records_of_one_name_hold(conn):
    with conn:
        entity(conn, "organization:pan-american-health-organization-2", "organization",
               "Pan American Health Organization")
    report = run_twins(conn)
    assert report["pairs"] == []
    assert {h["reader_id"]: h["why"] for h in report["held"]}[TWIN] \
        == "two curated records have this name and kind"


def test_resolver_prefers_the_curated_record_by_label_only(conn):
    resolver = EntityResolver(conn)
    assert resolver.find("Pan American Health Organization") == PAHO           # the reader-made twin is older
    found, created = resolver.find_or_create("Pan American Health Organization", "organization",
                                             decide=lambda *a: None)
    assert (found, created) == (PAHO, False)
    assert resolver.find("PAHO") == ACRONYM                                 # labels before variants, as before
    assert resolver.find("European Convention on Human Rights") == ECHR         # the curated record, whatever kind
    with conn:
        entity(conn, "organization:only-a-name", "organization", "Only A Name")
        variant(conn, "organization:only-a-name", "OAN", "abbreviation")
    assert EntityResolver(conn).find("OAN") == "organization:only-a-name"        # a variant alone still attaches


def test_resolver_passes_over_superseded_records(conn):
    with conn:
        conn.execute("UPDATE entity SET review_state = 'superseded' WHERE id = ?", (PAHO,))
    assert EntityResolver(conn).find("Pan American Health Organization") == TWIN


def test_seed_load_attaches_twins(tmp_path, seeds_dir):  # noqa: F811
    conn = db.connect(tmp_path / "s.db")
    db.init_db(conn)
    with conn:
        conn.execute("INSERT INTO run(id, role, model, started_at) VALUES ('run_read', 'reading', 'm', ?)", (NOW,))
        twin = reader_record(conn, "ILGA Portugal")
        usage(conn, "use_ilga", entity_id=twin)
    (seeds_dir / "registry_additions_2026-11-30.json").write_text(json.dumps({
        "entities": [{"kind": "organization", "labels": ["ILGA Portugal"], "country": "PT"}]}))
    result = load_all(conn, seeds_dir)
    assert len(result["registry_twins"]["decisions"]) == 1
    assert conn.execute("SELECT entity_id FROM usage WHERE id = 'use_ilga'").fetchone()[0] \
        == "organization:ilga-portugal"
    assert load_all(conn, seeds_dir)["registry_twins"]["decisions"] == []       # loading again: nothing to do
    assert find_twins(conn)["pairs"] == []
    conn.close()
