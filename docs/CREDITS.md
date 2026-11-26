# Credit lines (rule credits/v1)

Built 26 November 2026, from Sérgio's week-1 sample. Code: `archive/credits.py`.
Command: `python -m archive credits`. Adoption on the live archive is his call
(`docs/ORCHESTRATION.md`, S6).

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
   them is a small change once Sérgio adopts the pass.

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

## Not built: note markers

The third week-1 miss, a note marker "[3]" whose note names the article the
statement came from, is not a credit line: it links one statement to one entry
of the source's notes. RationalWiki numbers notes by order ("↑" entries), other
sites and PDFs by number. A pass that finds the note a marker points at, and
records it as a located usage with a `cites` relation from the statement's
source, is a follow-up (`docs/ORCHESTRATION.md`, S6).
