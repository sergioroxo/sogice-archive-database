import json

import pytest

from archive import db, match, notes, rules
from tests.test_read import NOW, add_source

WIKI_BODY = ("Actual woman[edit]\n"
             "Self-description by TERFs, because they think they get to decide who's an actual woman and who isn't.[3]\n"
             "Adult human female[edit]\n"
             "A slogan used by TERFs.[1] It was popularized by Jane Example.[2][note 1]\n"
             "Terfragette[edit]\n"
             "Used as self-identification by TERFs.[3]\n"
             "See also[edit]\n")
WIKI_NOTES = ("Notes[edit]\n"
              "- ↑ Ironically, some dictionaries have begun changing the definition.\n"
              "References[edit]\n"
              "- ↑ https://example.org/adult-human-female\n"
              "- ↑ Billboard removed after complaint, Example News, 26 September 2018\n"
              "- ↑ 3.0 3.1 TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018\n")
WIKI = WIKI_BODY + WIKI_NOTES

# The texts below are made up in the shapes of the sources measured (docs/CREDITS.md); no source text is copied.
BRACKETED = ("In 1972, when I was in a community to change my orientation[1] (one of only two), no label existed. "
             "John Example[2] was converted in 1974.\n"
             "He spoke more about one thing than another.[3]\n"
             "Use on the internet from 1975 to 2020.\n"
             "[1] https://example.org/extracts/\n"
             "[2] https://example.org/testimonies/a_testimony.html\n"
             "https://example.net/2008/11/john-example.html\n"
             "[3] A few boos no problem for the singer, Daily Example (Town, Louisiana), Jun 19, 1977 page 2\n")

SUPERSCRIPTS = ("A preacher called the epidemic a judgment in 1983, a remark he later retracted.1 Another preacher "
                "said, “The two things seem to go together.”2 Examples are found in messages by Ann Example,3 "
                "Bob Example,4 and this author as well.6\nAbout the author.\nNOTES\n"
                "1 Carl Writer and Dana Writer, “The Legacy of a Pulpit,” The Example Post, May 19, 2007.\n"
                "2 Erin Writer, “The Top 10 Quotes,” Example News Network, July 9, 2013.\n"
                "3 “About Ann,” https://example.org/about-ann/.\n"
                "4 Bob Example, “The Man in the Mirror,” Example Alliance.\n"
                "5 Fay Writer, A Bridge (Winnipeg: Example Books, 2010), 174.\n"
                "6 Ibid., 175.\n")

PDF = ("the body, the organs\nand the tissues.1\n\nExample Clin Proc. n October 2020\n"
       "children develop facility with\nlabels, including pronouns.2 There are data.3 More data.2,4\n"
       "conditions create a trait.5 Specifically, small molecules\n\nREFERENCES\n"
       "1. Doe J, Roe R, Poe S, et al. Consensus statement on\n"
       "management of a condition. Pediatrics. 2006;118(2):e488-e500.\n"
       "2. Moe W, Loe J. Discordant identity. N Engl J Med. 2004;350(4):333-341.\n"
       "3. Zoe KM, et al. The acquisition of labels in infancy. Dev Psychol. 2009;45(3):688-701.\n"
       "4. Rowe GN, et al. Health and care utilization\nof young people. Pediatrics. 2018;141(3).\n\n"
       "Example Clin Proc. n October 2020;95(10):2235-2243\nwww.example-proceedings.org\n\n2241\n\f\n"
       "EXAMPLE PROCEEDINGS\n\n"
       "5. Coe J. The concept of a disorder in childhood\n"
       "and adolescence after 39 years. J Example Ther. 1994;20(3):\n163-177.\n")

BULLETS = ("Those who want to change may succeed.1 It is a drive.2 This was noted by others.3\n"
           "To order your book, press here\nFootnotes\nChapter Two—Definitions\n"
           "- Ann Writer, Workbook (Salt Lake City, UT: Example International, 1998), vi.\n"
           "- Bob Writer, “A Difference in Structure,” Science 253 (August 1991): 1036.\n"
           "- Ibid.\n")


def resolved(text):
    markers, _ = notes.resolve(text)
    return {(mk.start, mk.label): (mk.note.text(text) if mk.note else mk.why) for mk in markers
            if mk.style != "superscript" or mk.note}


def note_after(text, phrase):
    """The note the marker right after ``phrase`` points at (or why it is left out)."""
    markers, _ = notes.resolve(text)
    at = text.index(phrase) + len(phrase)
    held = notes.markers_of_statement(text, text.index(phrase), at, markers)
    assert held, f"no marker after {phrase!r}"
    return held[0].note.text(text) if held[0].note else held[0].why


# --------------------------------------------------------------------------- MediaWiki lists

def test_the_week_1_marker_points_at_its_note():
    assert note_after(WIKI, "who's an actual woman and who isn't.") == (
        "TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018")
    assert note_after(WIKI, "Used as self-identification by TERFs.") == (
        "TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018")   # cited twice: "3.0 3.1"
    assert note_after(WIKI, "A slogan used by TERFs.") == "https://example.org/adult-human-female"
    markers, lists = notes.resolve(WIKI)
    assert [(lst.style, lst.heading, len(lst.notes)) for lst in lists] == [("arrow", "Notes", 1),
                                                                         ("arrow", "References", 3)]
    group = next(mk for mk in markers if mk.style == "group")
    assert group.note is None and group.why.startswith("group marker")
    assert "3 notes = highest marker [3]" in markers[0].check and "1 printed numbers in place" in markers[0].check


def test_a_run_of_markers_after_a_statement_is_taken_whole():
    markers, _ = notes.resolve(WIKI)
    phrase = "It was popularized by Jane Example."
    at = WIKI.index(phrase)
    held = notes.markers_of_statement(WIKI, at, at + len(phrase), markers)
    assert [mk.label for mk in held] == ["[2]", "[note 1]"]      # the group marker is left out later


@pytest.mark.parametrize("change, why", [
    (lambda t: t.replace("- ↑ https://example.org/adult-human-female\n", ""), "no MediaWiki list fits"),  # 2 notes
    (lambda t: t.replace("↑ 3.0 3.1", "↑ 2.0 2.1"), "no MediaWiki list fits"),     # a printed number out of place
    (lambda t: t.replace("References[edit]\n", ""), "no MediaWiki list fits"),     # the two lists run together
])
def test_a_mediawiki_list_in_doubt_is_left_out(change, why):
    assert note_after(change(WIKI), "Used as self-identification by TERFs.").startswith(why)


WIKIPEDIA = ("Example Conference was a conference.[1] It was run by a ministry.[2][3] A group took it over.[1][3]\n"
             "See also\n[edit]\nReferences\n[edit]\n"
             "- 1 2 BP, Group to take over ‘Example Conference’, example-press.com, August 14, 2009\n"
             "  - a remark under the first note\n"
             "- ↑ \"Example Conference\". Example Conference. Archived from the original on 2008-03-27.\n"
             "- 1 2 : 36–37 The Ministry's Example Conference Guide\n"
             "External links\n[edit]\n- Official site\n")


def test_wikipedia_prints_a_note_cited_several_times_without_the_arrow():
    assert note_after(WIKIPEDIA, "A group took it over.").startswith("BP, Group to take over")
    assert note_after(WIKIPEDIA, "It was run by a ministry.") == (
        '"Example Conference". Example Conference. Archived from the original on 2008-03-27.')
    markers, lists = notes.resolve(WIKIPEDIA)
    assert [(lst.heading, len(lst.notes), [n.backlinks for n in lst.notes]) for lst in lists] == [
        ("References", 3, [2, 1, 2])]
    assert lists[0].notes[0].text(WIKIPEDIA).endswith("a remark under the first note")   # a sub-item stays in it
    assert lists[0].notes[2].text(WIKIPEDIA) == "The Ministry's Example Conference Guide"
    assert "2 of 2 notes cited several times" in markers[0].check


def test_back_links_that_do_not_match_the_markers_leave_the_list_out():
    text = WIKIPEDIA.replace("- 1 2 BP", "- 1 2 3 4 BP")      # cited 4 times, says the list; twice in the text
    assert note_after(text, "A group took it over.").startswith("no MediaWiki list fits")


# --------------------------------------------------------------------------- numbered lists

def test_a_bracketed_numbered_list():
    assert note_after(BRACKETED, "He spoke more about one thing than another.") == (
        "A few boos no problem for the singer, Daily Example (Town, Louisiana), Jun 19, 1977 page 2")
    assert note_after(BRACKETED, "John Example") == ("https://example.org/testimonies/a_testimony.html"
                                                     "\nhttps://example.net/2008/11/john-example.html")


def test_superscripts_and_a_bare_numbered_list_under_notes():
    assert note_after(SUPERSCRIPTS, "a remark he later retracted.") == (
        "Carl Writer and Dana Writer, “The Legacy of a Pulpit,” The Example Post, May 19, 2007.")
    assert note_after(SUPERSCRIPTS, "“The two things seem to go together.”") == (
        "Erin Writer, “The Top 10 Quotes,” Example News Network, July 9, 2013.")
    assert note_after(SUPERSCRIPTS, "and this author as well.") == "Ibid., 175."   # marker 5 was lost: 6 still counts
    markers, lists = notes.resolve(SUPERSCRIPTS)
    assert lists[0].form == "bare" and lists[0].heading == "NOTES"
    assert "6 notes = highest superscript 6, 5 cited" in next(mk for mk in markers if mk.note).check


def test_pdf_endnotes_over_a_page_break():
    assert note_after(PDF, "and the tissues.") == (
        "Doe J, Roe R, Poe S, et al. Consensus statement on\n"
        "management of a condition. Pediatrics. 2006;118(2):e488-e500.")
    assert note_after(PDF, "More data.") == "Moe W, Loe J. Discordant identity. N Engl J Med. 2004;350(4):333-341."
    markers, _ = notes.resolve(PDF)
    four = next(mk for mk in markers if mk.numbers == (2, 4))
    assert [n.number for n in four.notes] == [2, 4]
    assert four.notes[1].text(PDF) == "Rowe GN, et al. Health and care utilization\nof young people. Pediatrics. 2018;141(3)."
    assert note_after(PDF, "a trait.").startswith("Coe J. The concept") and note_after(PDF, "a trait.").endswith("163-177.")


def test_a_bullet_list_numbered_by_order_under_footnotes():
    assert note_after(BULLETS, "It is a drive.").startswith("Bob Writer")
    assert note_after(BULLETS, "This was noted by others.") == "Ibid."


def test_chapter_notes_each_under_their_own_list():
    text = ("Chapter 1\nFirst claim.1 Second claim.2 Third claim.3\nNotes\n"
            "1. Alpha, Book One (London: Press, 1990).\n2. Beta, Book Two (London: Press, 1991).\n"
            "3. Gamma, Book Three (London: Press, 1992).\nChapter 2\nFourth claim.1 Fifth claim.2 Sixth claim.3\nNotes\n"
            "1. Delta, Book Four (London: Press, 1993).\n2. Epsilon, Book Five (London: Press, 1994).\n"
            "3. Zeta, Book Six (London: Press, 1995).\n")
    assert note_after(text, "Second claim.") == "Beta, Book Two (London: Press, 1991)."
    assert note_after(text, "Fifth claim.") == "Epsilon, Book Five (London: Press, 1994)."


def test_chapter_notes_gathered_at_the_end_are_left_out():
    text = ("Chapter 1\nFirst claim.1 Second claim.2 Third claim.3\nChapter 2\nFourth claim.1 Fifth claim.2 Sixth claim.3\n"
            "Notes\nChapter 1\n1. Alpha, Book One (London: Press, 1990).\n2. Beta, Book Two (London: Press, 1991).\n"
            "3. Gamma, Book Three (London: Press, 1992).\nChapter 2\n1. Delta, Book Four (London: Press, 1993).\n"
            "2. Epsilon, Book Five (London: Press, 1994).\n3. Zeta, Book Six (London: Press, 1995).\n")
    markers, _ = notes.resolve(text)
    assert not any(mk.note for mk in markers)


@pytest.mark.parametrize("text", [
    "Pray daily.1 Confess.2 Repent.3\nSteps\n1. Pray\n2. Confess\n3. Repent\n",     # a numbered list, no notes heading
    "As John 3:16 says, and in 2018.3 million people, see p.12 and No.5 here.\nNotes\n1. A, B (C: D, 1990).\n",
    "A claim.[1] Another.[2] A third.[3]\n",                                          # no list at all
])
def test_no_note_is_taken_without_a_list_that_fits(text):
    markers, _ = notes.resolve(text)
    assert not any(mk.note for mk in markers)


def test_bare_numbers_that_are_not_superscripts():
    found = [(mk.numbers, mk.style) for mk in notes.find_markers(
        "John 3:16 and 2.5 percent, p.12, No.5, in 2018.3 million; retracted.1 Next, “quote.”2 Example,10 Sy")]
    assert found == [((1,), "superscript"), ((2,), "superscript"), ((10,), "superscript")]


# --------------------------------------------------------------------------- what a note names

@pytest.mark.parametrize("note, references, works", [
    ("Ibid., 64-65.", False, False),
    ("Ibid.", True, False),
    ("[1]", True, False),
    ("TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018", False, True),
    ("Awesome Merch Statement", False, True),                       # link text: a title
    ("These sessions could simply be a confession by the participant and then a short prayer, or a far louder "
     "affair with a great deal of shouting by everyone present.", False, False),
    ("‘Gender critical’ campaigner wants guards at the doors of public toilets, and a great deal more of that",
     True, True),                                                   # under References every note is a citation
    ("Quoted in A. Author, Answers to Questions (Dallas, TX: Example Media, 1994), 24.", False, True),
    ("2 Corinthians 5:17 King James Version (KJV) Therefore if any man be in Christ, he is a new creature: old things "
     "are passed away; behold, all things are become new.", False, True),             # a scripture reference
    ("The authors could have cited the case of a researcher who was expelled from a professional association on "
     "December 2, 1983 for misrepresenting data. He made a number of incorrect statements in a court, saying that "
     "research proved what it did not, and was not believed.", False, False),           # a date in prose
    ("“A former performer, he uses his own background to show that if they want out, then they need to turn to "
     "faith, and that it worked for him.” Evangelist Calls Himself ‘A Servant’ THE EXAMPLE BEE — Saturday, June 3d, "
     "1979", False, True),                                                               # the source at the end
])
def test_what_a_note_names(note, references, works):
    assert notes.names_a_work(note, references=references)[0] is works


def test_a_quoted_title():
    assert notes.title_of("Carl Writer, “The Legacy of a Pulpit,” The Example Post") == "The Legacy of a Pulpit"
    assert notes.title_of("Tweet by TERF") is None


# --------------------------------------------------------------------------- recording

def add_statement(conn, passage_id, text, quote, *, run="run_r", state="proposed", entity=None):
    start = text.index(quote)
    uid = f"use_{abs(hash((passage_id, quote, state, entity))) % 10**12}"
    conn.execute("INSERT INTO usage(id, passage_id, char_start, char_end, quote, quote_sha256, speaker, entity_id,"
                 " found_by, run_id, created_at, review_state, language) VALUES (?,?,?,?,?,?, 'RationalWiki', ?,"
                 " 'model', ?, ?, ?, 'en')",
                 (uid, passage_id, start, start + len(quote), quote, notes.sha256_text(quote), entity, run, NOW, state))
    return uid


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "a.db")
    db.init_db(connection)
    with connection:
        add_source(connection, "https://rationalwiki.org/wiki/TERF_glossary", [WIKI_BODY, WIKI_NOTES])
        connection.execute("UPDATE source SET publisher = 'RationalWiki', title = 'TERF glossary'")
        connection.execute("INSERT INTO run(id, role, model, started_at, outcome) VALUES ('run_r', 'reading', 'reader-a',"
                           " ?, 'succeeded')", (NOW,))
        connection.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES ('ent_k', 'person',"
                           " 'Jane Example', 'jane example', ?)", (NOW,))
        p1 = connection.execute("SELECT id FROM passage WHERE sequence = 1").fetchone()[0]
        add_statement(connection, p1, WIKI_BODY, "Self-description by TERFs, because they think they get to decide "
                                                 "who's an actual woman and who isn't.")
        add_statement(connection, p1, WIKI_BODY, "Self-description by TERFs, because they think they get to decide "
                                                 "who's an actual woman and who isn't", state="superseded")
        add_statement(connection, p1, WIKI_BODY, "Used as self-identification by TERFs")   # the full stop left out
        add_statement(connection, p1, WIKI_BODY, "Jane Example", entity="ent_k")   # a mention
        add_statement(connection, p1, WIKI_BODY, "A slogan used by TERFs.", state="rejected")
    yield connection
    connection.close()


def sid(conn):
    return conn.execute("SELECT id FROM source").fetchone()[0]


def test_a_note_is_a_located_usage_and_a_cites_relation_linked_to_its_statements(conn):
    result = notes.run(conn, [sid(conn)])
    counts = result["counts"]
    assert counts["notes"] == 1 and counts["statements_with_markers"] == 2 and counts["candidates"] == 1
    usage = conn.execute("SELECT u.*, p.text FROM usage u JOIN passage p ON p.id = u.passage_id"
                         " WHERE u.run_id = ?", (result["run_id"],)).fetchone()
    assert usage["quote"] == "TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018"
    assert usage["text"][usage["char_start"]:usage["char_end"]] == usage["quote"]       # located by software
    assert (usage["speaker"], usage["attribution_mode"], usage["found_by"]) == (
        "RationalWiki", "editorial_narration", "exact_match")
    rel = conn.execute("SELECT * FROM relation").fetchone()
    assert (rel["subject_label"], rel["type"], rel["object_label"], rel["object_entity_id"]) == (
        "TERF glossary", "cites", usage["quote"], None)
    links = conn.execute("SELECT usage_id, role FROM relation_usage").fetchall()
    assert [tuple(r) for r in links] == [(usage["id"], "evidence")]   # the readers' runs keep their own relations
    decisions = conn.execute("SELECT * FROM decision WHERE run_id = ?", (result["run_id"],)).fetchall()
    assert {(d["target_table"], d["action"]) for d in decisions} == {("usage", "propose"), ("relation", "propose")}
    assert all(d["actor_id"] == notes.ACTOR_ID and d["quote"] == usage["quote"] for d in decisions)
    state = json.loads(decisions[0]["new_state"])
    assert state["note"] == 3 and state["markers"] == ["[3]"] and state["list"] == "arrow"
    quotes = [conn.execute("SELECT quote FROM usage WHERE id = ?", (u,)).fetchone()[0] for u in state["statements"]]
    assert [q[:20] for q in quotes] == ["Self-description by ", "Used as self-identif"]   # not the superseded copy,
    assert json.loads(decisions[1]["new_state"])["statements"] == state["statements"]   # not the name mention
    assert db.verify_decision_chain(conn).ok


def test_a_registry_work_is_linked_by_its_exact_label(conn):
    with conn:
        conn.execute("INSERT INTO entity(id, kind, label, normalized_label, created_at) VALUES ('pub_t', 'publication',"
                     " 'TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018',"
                     " 'terf warning signs to look out for, medium.com, aug 10, 2018', ?)", (NOW,))
    from archive.seeds import normalize_label
    with conn:
        conn.execute("UPDATE entity SET normalized_label = ? WHERE id = 'pub_t'",
                     (normalize_label("TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018"),))
    result = notes.run(conn, [sid(conn)])
    assert result["counts"]["registry"] == 1
    assert conn.execute("SELECT object_entity_id FROM relation").fetchone()[0] == "pub_t"


def test_a_note_split_over_two_passages_is_quoted_to_the_passage_end(tmp_path):
    connection = db.connect(tmp_path / "b.db")
    db.init_db(connection)
    cut = WIKI.index("Medium.com")
    with connection:
        add_source(connection, "https://example.org/w", [WIKI[:cut], WIKI[cut:]])
        connection.execute("INSERT INTO run(id, role, model, started_at) VALUES ('run_r', 'reading', 'm', ?)", (NOW,))
        p1 = connection.execute("SELECT id FROM passage WHERE sequence = 1").fetchone()[0]
        add_statement(connection, p1, WIKI[:cut], "Used as self-identification by TERFs.")
    result = notes.run(connection, [sid(connection)])
    usage = connection.execute("SELECT quote FROM usage WHERE run_id = ?", (result["run_id"],)).fetchone()
    assert usage[0] == "TERF Warning Signs to Look Out For,"
    rel = connection.execute("SELECT object_label FROM relation").fetchone()[0]
    assert rel == "TERF Warning Signs to Look Out For, Medium.com, Aug 10, 2018"   # the whole note
    connection.close()


def test_running_again_supersedes_and_undo_rejects(conn):
    first = notes.run(conn, [sid(conn)])
    second = notes.run(conn, [sid(conn)])
    assert second["counts"]["superseded_usages"] == 1 and second["counts"]["superseded_relations"] == 1
    states = sorted(r[0] for r in conn.execute("SELECT review_state FROM usage WHERE run_id IN (?, ?)",
                                               (first["run_id"], second["run_id"])))
    assert states == ["proposed", "superseded"]
    assert notes.undo(conn, second["run_id"], reason="test") == 2
    assert {r[0] for r in conn.execute("SELECT review_state FROM relation")} == {"superseded", "rejected"}
    assert db.verify_decision_chain(conn).ok


def test_the_relation_rules_leave_a_note_relation_alone(conn):
    with conn:   # a work named by its web address: "not a name" to the rules written for the readers
        add_statement(conn, conn.execute("SELECT id FROM passage WHERE sequence = 1").fetchone()[0], WIKI_BODY,
                      "A slogan used by TERFs.")
    notes.run(conn, [sid(conn)])
    assert conn.execute("SELECT COUNT(*) FROM relation WHERE object_label LIKE 'https://%'").fetchone()[0] == 1
    result = rules.apply_rules(conn, [sid(conn)])
    assert result["counts"] == {"kept_software": 2}
    assert {r[0] for r in conn.execute("SELECT review_state FROM relation")} == {"proposed"}


def test_notes_are_not_counted_as_vocabulary_matches(conn):
    notes.run(conn, [sid(conn)])
    report = match.build_match_report(conn, furniture=set())
    assert report["usages"] == 0


def test_the_report_counts_what_is_left_out(conn):
    p1 = conn.execute("SELECT id FROM passage WHERE sequence = 1").fetchone()[0]
    with conn:
        add_statement(conn, p1, WIKI_BODY, "It was popularized by Jane Example.")   # [2][note 1]
    result = notes.run(conn, [sid(conn)])
    assert result["counts"]["notes"] == 2 and result["counts"]["left_out:group marker"] == 1
    text = notes.report_markdown(conn, result)
    assert "TERF Warning Signs" in text and "| group marker | 1 |" in text
