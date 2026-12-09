# Credit lines (rule credits/v1) and note markers (rule notes/v1)

Built 26 November 2026, from Sérgio's week-1 sample. Code: `archive/credits.py`.
Command: `python -m archive credits`. Adopted 28 Nov 2026 with reconcile v4 and
the note markers (`docs/ORCHESTRATION.md`, S6); first run on every read source
in wave 1.

## Why

Sérgio found three things the readers missed in week 1: "Adapted with
permission from the Safe Zone Project" at the end of a glossary, "Many of these
definitions were developed using the work of our wonderful colleagues at
TransHub" at the end of a web page, and a note marker "[3]" pointing at the
article a statement came from. A reader works section by section and asks who
says what; a line that credits the whole text to someone else is easy to pass
over. Who a text is adapted from is exactly what the archive needs to trace how
definitions and testimonies travel (`docs/REUSE.md`).

## What the pass does

Software only, no model, English first. Every passage of a source is searched
(`read.source_units`: the copies merged into it too).

1. **Phrases**: adapted (with permission) from, reprinted, reproduced,
   republished or excerpted from, based on the work (materials, glossary…) of,
   developed using the work of, used with permission of, courtesy of,
   originally published (appeared, posted) in, on or by, and "Source(s):"
   opening a line.
2. **Only where it credits the text itself**: after a few words naming this
   text ("This article was…", "Many of these definitions were…",
   "Definitions…"), or opening a sentence or line ("Adapted with permission from
   the Safe Zone Project."). "Based on" and "developed using" must name the
   text: "Based on the work of Troiden (1989), Pitt detailed…" credits a model,
   not the text. Left out: a credit in brackets inside running prose ("family
   unity (courtesy of the Mormons)"), picture credits (photo, image, video, an
   all-capitals "COURTESY OF" caption), a reference number ("Adapted from Ref.
   62"), a credit naming no one ("originally published on January 25, 2021").
3. **The record**, as the core rule requires:
   - a **usage**: the credit line, its words located by software in the
     passage, attributed to the source's author, else its publisher, as the
     source's own narration (`found_by` 'exact_match': a fixed phrase list, like
     the seed vocabularies; it names no concept or entity, so matching reports
     and the reading order do not count it);
   - a **relation** for each name it credits: `<this source> cites <name>`,
     with the usage as evidence. The relation type is the vocabulary's `cites`
     ("the subject text cites, quotes or references the object"). A type of its
     own (`adapted_from`) was not added: the type list is written into what the
     readers are asked, so a new type would change the frozen reading prompt.
     The kind of credit (adapted, reprinted, based on, courtesy…) is in each
     decision and in the quote;
   - the name links to a registry entity only by its exact label or a variant
     (`definitions.Names`: seed entities, not the readers' proposals). Any other
     name is a **candidate** in the report, never added.
4. **Decisions**: a `propose` decision under `rule:credits/v1` for every usage
   and relation, with the quote, the phrase and the kind. Running a source again
   supersedes its earlier credit records (not those a person has ruled on).
   `python -m archive credits --undo RUN_ID --reason "…"` rejects a run's
   records, an `undo` decision each. The relation rules (`relations/v1`) check
   credit relations like any open relation when `reconcile` runs; on the
   trial they touched none. Credit records have no reader assessment, so they
   are not held and do not enter the review queue. The weekly sample
   (`scripts/weekly_sample.py`) does not draw them yet; adding a stratum for
   them is a small change, due now that the pass is adopted (28 Nov).

The names are cut from what follows the phrase: from its first capitalised word
or web address to the end of the sentence, split at commas, semicolons and
slashes (not before an initial: "Hines, M."), each cut before a bracket, a
date, a page or an address. A list announced as following ("adapted from the
following sources:") is recorded as a credit line with no names.

```bash
python -m archive credits --read --dry-run          # what it would record, every read source
python -m archive credits --read                    # record; report in data/reports/credits-*.md
python -m archive credits --undo RUN_ID --reason "why"
```

## Measured (26 November 2026, on a copy)

**Dev split** (19 sources): 1 credit line ("Used by permission of Zondervan
Publishing House.", a Bible translation's permission line). Right. The dev
test set has no credit expectation, and no dev expectation changed.

**The 74 read glossaries** (not in the test set): 5 credit lines in 5 sources,
12 names, all 5 right:

| Source | Line | Names |
|---|---|---|
| ACC terminology (PDF) | Adapted with permission from the Safe Zone Project. | Safe Zone Project |
| ACON Pride Training | Many of these definitions were developed using the work of our wonderful colleagues at TransHub. | TransHub |
| QIC-LGBTQ2S glossary | The definitions in this … Glossary are adapted from the following sources: | (a list follows) |
| a university glossary | Definitions adapted from Human Rights Campaign, TransHub, … Merriam-Webster | 7 names |
| a transgender vocabulary page | Sources: The Guardian, Gender Dictionary, the Safezone Project (2015), … | 3 names (the fourth is on the next line) |

The two lines Sérgio found are both there. None of the 12 names is in the
Entity Registry (Human Rights Campaign, TransHub and the Safe Zone Project exist
only as entities the readers proposed), so all 12 are candidates.

**The whole archive**, as a dry run (English passages of 12,549 sources with
text, test-set sources left out): 471 credit lines in 312 sources. Kinds:
"Source(s):" lines 160, originally published 85, adapted 65, used with
permission 44, reprinted 42, excerpted 37, courtesy 29, reproduced 6,
republished 2, developed using 1.

**Hand checks** of random samples of that run:

| Sample | Code | Credit lines that credit the text | Names right |
|---|---|---:|---|
| 1 (50, seed 2611) | first version; used to tune | 49 of 50 (one picture caption) | 33 of 49; the rest broken by citation commas ("Hines, M."), "Ref. 62", "Dr.", addresses |
| 2 (50, seed 1126) | after the fixes from sample 1; used to tune | 47 of 50 (two remarks in brackets inside prose; one video-still caption) | 29 of 47; 12 with a stray part (addresses, a city, a degree, a date, prose), 6 cut short |
| 3 (40, seed 20261126, none of samples 1–2) | final; not tuned on | 39 of 40, 98% (95% interval 87–100%); the doubtful one is "Sources: Step #6." | 34 of 39, 87% (73–94%); 5 with a stray or cut part |

What is still weak: a title cut short where a PDF breaks the line; a name
written with a description ("Nancy Pearcey's recently released book"); a
credit of a figure or table ("Source: GEO (2018)") is recorded like a credit of
the whole text (the quote says which).

## Note markers (rule notes/v1)

Built 27 November 2026, for the third week-1 miss. Code: `archive/notes.py`.
Command: `python -m archive notes`. Adopted 28 Nov 2026 (`docs/ORCHESTRATION.md`,
S6); first run on every read source in wave 1.

### Why

In RationalWiki's "TERF glossary" a reader quoted "Self-description by TERFs,
because they think they get to decide who's an actual woman and who isn't."
and passed over the "[3]" after it. Note 3 names the article the statement
came from: "TERF Warning Signs to Look Out For" (Medium.com, 10 August
2018). A note marker is not a credit line: it ties one statement to one entry
of the source's notes. Following it says where a definition or a claim was
taken from, which is what the archive needs to trace how they travel
(`docs/REUSE.md`).

### What the pass does

Software only, no model. Markers and notes are found by their shape, never by
their meaning.

1. **Markers**: "[3]", "[4–6]", "[4, 5]"; in a text with no bracketed markers,
   a superscript the text kept as a bare number glued to a word or its
   punctuation ("…he later retracted.1 Another…", "…by Example,10 and…",
   "…a trait.2,8"). Not after a digit ("John 3:16", "2.5") or an
   abbreviation that takes a number ("p.12", "No.5"). Group markers
   ("[note 2]", "[a]") point at another list and are left out.
2. **Note lists**, in the whole text of one version (its passages joined;
   they have no gaps):
   - *MediaWiki* (RationalWiki, Wikipedia, Fandom): lines opening with "↑",
     numbered by their order. A note cited several times prints back-links:
     RationalWiki "↑ 3.0 3.1" (the number is printed: a checkpoint),
     Wikipedia "1 2 3 Title" (no arrow; the count of uses). A heading
     ("Notes[edit]", "References") ends a list; lines between two notes
     (sub-items) belong to the note before.
   - *Numbered*: lines opening with "[3]", "3." or "3)", or a bare "3 "
     under a notes heading, counting 1, 2, 3… A bare or dotted list must
     follow a notes heading (Notes, Endnotes, Footnotes, References, Sources,
     Bibliography, Works cited, Citations), so a numbered list in the body is
     not taken for notes. A note runs to the next number; inside, a blank
     line or a page break ends it once it reads as finished (PDF endnotes
     break lines and pages inside a note: "2. A.\n\nWriter, …"). The
     last note of a list takes a further line only while it reads as
     unfinished, so the text after the list stays out.
   - *Bullets*: an ordered list whose numbers the page's text lost
     ("- A. Writer, Workbook …") right under a notes heading,
     numbered by order.
3. **Only with certainty.** A marker is resolved only when the list it points
   at is beyond doubt:
   - MediaWiki: exactly one list has as many notes as the highest marker in
     the rest of the text; at least 90% of its numbers are cited; every
     printed number is the note's place; and at least 90% of the notes cited
     several times are cited as often as their back-links say (give or take
     one marker the extraction lost or repeated).
   - Numbered and bullet lists: the markers between the list before (or the
     start) and this list count up from 1 (a number cited again may repeat;
     up to three superscripts in a row may be lost), never start again from
     1 (a book's chapter notes gathered at its end are left out), reach
     exactly the list's last number, and cite at least 80% of its notes. A
     list checked by superscripts, or numbered by order only, has at least 3
     notes.
4. **Statements**: the readers' standing statements, that is located usages
   of reading runs that name no entity or concept (a name mention is not a
   statement), whose quote holds a marker or ends right before one (closing
   punctuation at most between). A run of markers ("[2][note 1]",
   "[120][121]") is taken whole.
5. **The record**, as the core rule requires, one per note:
   - a **usage**: the note's words located by software in its passage
     (`found_by` 'exact_match'), attributed to the source's author, else its
     publisher, as the source's own narration. A note that runs on into the
     next passage is quoted to the passage's end (14 on the trial);
   - a **relation** `<this source> cites <the work the note names>`, the
     vocabulary's `cites`, the note usage its evidence. The work is named as
     the note writes it (the citation, spaces folded); a quoted title is kept
     in the decision. It links to a registry entity only by exact label or
     variant (`definitions.Names`), the title first; any other is a
     candidate, never added;
   - the **statements** carrying the marker are named in both decisions
     (`new_state.statements`, their usage ids), not in `relation_usage`:
     reconcile finds a reading run's relations through the usages linked to
     them, and would take a note's relation for one reader's (and dispute
     it).
6. **Notes that name no work** are left out and counted: "Ibid." and the
   like, a note that is only a number or a link mark, and an explanatory note
   under a Notes heading (prose with no address, page, publisher, "et al.",
   scripture reference, or year: a year counts in a note of 40 words or
   fewer, and in a longer one only among its last 12 words, where a source
   follows a quotation). Under a References (Sources, Bibliography…) heading
   every note is taken as a citation.
7. **Decisions**: a 'propose' decision under `rule:notes/v1` for every usage
   and relation, with the marker, the note number, the list and the check it
   passed. Running a source again supersedes its earlier note records (not
   those a person has ruled on); `--undo RUN_ID` rejects a run's records.
   The relation rules (`relations/v1`, run by `reconcile`) leave note
   relations alone (`kept_software`): their subject is the source and their
   object the note's own words, and the end checks, written for what readers
   propose, would reject a work named by its web address (no capital letter)
   or a note split over two passages (21 of 379 on a first trial). Note
   records have no reader assessment: they are not held and do not enter the
   review queue; the reading order and the matching report do not count
   them; the weekly sample does not draw them yet.

```bash
python -m archive notes --read --dry-run          # what it would record, every read source
python -m archive notes --read                    # record; report in data/reports/notes-*.md
python -m archive notes --undo RUN_ID --reason "why"
```

### Measured (27 November 2026, on a copy)

**Dev split** (19 sources): no reader statement carries a note marker
(the French report's notes left no markers in its text); nothing recorded.
No dev expectation changed.

**The 74 read glossaries**: 441 statements carry a marker. 382 notes recorded
in 5 sources, linked to 417 statements; none of the works is in the registry
(382 candidates).

| Source | List | Check passed | Notes recorded |
|---|---|---|---:|
| RationalWiki, TERF glossary | MediaWiki, under References | 227 notes = highest marker; 27 printed numbers in place; 27 of 27 multi-cited notes cited exactly as often as printed | 178 |
| Definitions and Causes of Same-Sex Attractions (web chapter) | bullets under Footnotes | 93 notes = highest superscript 93; 86 cited | 80 |
| Identity, Terminology, and the Revoice Conference | bare numbers under NOTES | 69 = 69; 66 cited | 50 |
| A universally accepted definition of gender (Mayo Clinic Proceedings, PDF) | "1." under REFERENCES, over page breaks | 52 = 52; all cited | 45 |
| ABBI, conversion therapy terminology | "[1]" lines | 31 = 31; all cited | 29 |

The week-1 case is there: both statements carrying "[3]" point at note 3,
"TERF Warning Signs to Look Out For" (Medium.com, 10 August 2018).

Left out: 23 markers (17 group markers "[note n]"; 6 on a Fandom page whose
notes are missing from the text) and 4 notes naming no work (3 "Ibid.", 1
explanatory note).

**The archive**, as a dry run of the resolver alone (3,000 random sources,
test set left out, seed 1127): note lists in 104 versions; 1,274 markers
resolved in 39; outside the glossaries and dev, 918 markers in 35 sources
(503 MediaWiki, 300 numbered, 115 bullet lists; 724 in web pages, 182 in PDFs,
12 in plain text).

**Hand checks** (is it the note the marker points at; is the marker the
statement's; is the note cut right; does it name a work):

| Sample | Code | Right note | Other |
|---|---|---:|---|
| A: 40 recorded notes, glossary trial (at most 12 per source, seed 1127) | final; not tuned on | 40 of 40 | marker the statement's 40/40; note cut right 40/40; names a work 40/40 (some only as an address, a tweet or a short form "Nicolosi, Reparative Therapy, 21") |
| B: 40 resolved markers in the archive sample, outside the glossaries and dev (at most 3 per source, seed 20261127) | first version; its "names a work" test was tuned on it | 40 of 40 | with the final code: 36 recorded (30 clean citations or titles, 6 a citation inside an explanatory note, recorded whole), 4 left out rightly (1 Ibid., 3 explanatory) |
| C: 15 resolved only by the final code (Wikipedia's "1 2 3" notes, seed 271127) | final; not tuned on | 15 of 15 | |

All 95 resolutions checked point at the right note (95% interval 96–100%;
for the untuned samples A and C, 55 of 55, 93–100%). Between the first and the
final code no earlier resolution moved; three last notes lost the page text
that had run into them.

What is still weak or left out: notes of several chapters gathered at the end
of a book; footnotes at the foot of each PDF page (no heading, numbers not
starting at 1); group notes; superscripts the text kept with a space before
them ("Moberly 23"); "Ibid." (it means the note before; following it is a
small next step); a note that both explains and cites is recorded whole. In
the archive sample 18,757 of 21,403 markers are in texts where no note list
was found at all, mostly bracketed numbers whose reference list is not
written one numbered line per note.

## Reference entries and cited claims (rule citations/v1, 9 December 2026)

Sérgio's week-2 decision W2 extends this to the readers' statements that
are entries of a reference or resource list: each becomes a usage of the
entry and a `cites` relation, as a note does here, and the statement is
superseded; an entry notes/v1 already recorded is linked, not made again.
A statement in the author's own voice that carries a citation (a note
marker resolved here, or an author–year citation) is now spoken by the
cited work and relayed by the citing author. See `docs/REVIEW.md`,
*Week-2 rules*.
