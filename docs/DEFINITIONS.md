# Definitions

How the archive records the way each source defines its terms: glossaries, dictionary entries, terminology guides, and texts that say what a word means. Built 24 November 2026 (D32 b, Sérgio: "Yes, build it"), after the pilot in `docs/RELATED_TOOLS.md`.

## Why

The lexicon is the archive's largest contribution. To track how terms change over time, and how each side uses them, the archive keeps every definition a source gives, in the source's own words. A ministry's "healing", Stonewall's "conversion therapy" and the Trevor Project's list of names "that all refer to the same harmful practice" sit side by side, each attributed and dated by its source.

Reading (read-v4) asks for statements, not definitions, so this is a separate pass.

## How it works

The same two readers as reading (roles `definitions` and `definitions_second` in `config/models.yaml`) each read a source independently. They read it section by section, about 6,000 characters at a time, with prompt `prompts/definitions-v1.md`. For every term the section defines, a reader copies:
- the term as written;
- the text's explanation, word for word, at most 400 characters;
- the unit it is in;
- whoever the text says the definition comes from ("according to the APA").

**The model copies; software locates.** For each definition:
- **The explanation** is found in the section by the archive's quote locator, exact or normalised only. One it cannot find is dropped and counted, with examples kept in the run's inputs.
- **It is stored as a usage:** the exact words, spoken by the source's author or publisher. A body the text cites becomes the quoted party, but only if its name is in the section.
- **Each term gets a row in the `definition` table.** The row holds:
  - the term as printed;
  - where it is printed, found near its explanation (the headword before it). If the term isn't found there, it is kept as the reader wrote it, unlocated;
  - the lexicon concept or registry entity it is a label of, by exact label:
    - a term written as alternatives ("Cisgender or Cis") links when all of its parts that are labels name one concept;
    - only Entity Registry names count. The entities readers create while reading are unreviewed (one reader made "Butch" an event), so a term never links to them.
- **One explanation for a list of terms** is one usage with a row per term, marked `shared`.
- **Every usage and row** gets a 'propose' decision: model, run and prompt version.

**Runs.** Each source read is one run (role `extraction`, job `definitions`). Reading a source again supersedes that model's earlier run of it. A failed call is retried once. A source past three times its time budget (15 s per 1,000 characters) fails, and the batch continues.

## The two readers compared: rule definitions/v2

`archive definitions` compares the two readers' current runs, term by term:

| What the readers did | Outcome |
|---|---|
| Same term, explanations overlapping (at least 30% of the shorter) | **Agreed.** The first reader's row is kept. The second's is superseded (merged into it), and so is its usage once all of its rows are. |
| (v2) One reader wrote as a list what the other gave name by name ("Intersexuality or Disorders of Sexual Development"; "A, B and C"), or one wording inside the other ("+" and "the + in LGBTQ+"), on the same words | **Agreed**, as above. Inside a list of names, one name within another is a different name ("Conversion Counseling", "Same-Sex Attraction Conversion Counseling"). |
| The same words given as the explanation of different terms, neither agreed | **Disputed.** Both rows wait for review. |
| One reader only | **Held.** Kept, but not published until reviewed, as relations are. |

Running the comparison again first restores what the last comparison set. A reviewer's or Sérgio's ruling is never changed. Lexicon and registry links are refreshed from the current labels, so a term added to the lexicon later links on the next comparison.

v1 compared exact term keys only. It ran once, on the pilot, and disputed 13 rows that were only a list split differently. v2 replaced it the same day.

## The pilot (24 November)

The six glossaries of the D32 pilot, read with the built pass. Each reader took about 3.5 minutes for 49,000 characters (about 4.4 s per 1,000 characters).

| Glossary | Layout entries | First reader: rows, found / extra | Second reader: rows, found / extra | Agreed | One reader | Disputed |
|---|---:|---:|---:|---:|---:|---:|
| Trevor Project terminology guide | — | 53 | 103 | 53 | 50 | 0 |
| Stonewall LGBTQ+ terms | — | 57 | 57 | 55 | 4 | 0 |
| ewm.org "Definition of Healing" | — | 1 | 1 | 1 | 0 | 0 |
| Wisdom2Action conversion-therapy glossary | 45 | 45, 44 / 1 | 42, 42 / 1 | 42 | 3 | 0 |
| Mixed-Orientation Marriage glossary | 19 | 25, 19 / 2 | 25, 19 / 2 | 25 | 0 | 0 |
| Focus on the Family transgender terminology | 9 | 15, 7 / 0 | 8, 7 / 0 | 15 | 0 | 0 |

"Found" counts the layout entries (`scripts/glossary_entries.py`) whose definition a reader's overlaps; "extra" counts the definitions that overlap none.

- **Trevor guide.** Both readers record the guide's one explanation once, as a shared list ("more than 150 different terms that all refer to the same harmful practice: conversion therapy"). The first reader names 53 of the terms, the second 103. The 53 agree; the second reader's other 50 are held.
- **Focus on the Family.** Its sentence on "dozens of terms to describe the condition of gender confusion" is kept as one shared explanation of seven names: a change-effort-side definition, now beside Stonewall's definitions of the same words.
- **Locating.** Seven of 279 copied explanations could not be found in the text and were dropped.

## Defines, or names as a form of (24 November)

Sérgio's first weekly sample showed that some explanations do not define their term. The Trevor Project's list of names that "all refer to the same harmful practice: conversion therapy" says that each name is a form of conversion therapy, but not what the name means. He decided that the two are recorded apart.

The definitions prompt stays as it is, so the reading is not made harder. A narrow pass asks each reader one question about every stored explanation (`archive definitions --kind`, prompt `prompts/definitions-kind-v1.md`):
- **kind:** does the explanation *define* its term, or only *name* it as a name, form or variant of something else?
- **refers_to:** for "names", what the text names it a form of, copied as written. Software keeps it only if those words are in the text.

Each answer is recorded as a decision and changes nothing by itself. Rule `definitions/kind-v1` then sets the kind on the explanation's terms where both readers give the same answer. It adds the lexicon concept the term is named a form of, when that is a lexicon label. Where the readers differ, nothing is set. A term Sérgio or a reviewer has ruled on is never changed.

In the report, named terms have their own section, grouped by what they are named a form of. They are candidate wordings of it, attributed to their source. They are left out of the definitions side by side and out of the new-term candidates.

On the six pilot glossaries, both readers agreed with all five of Sérgio's week-1 rulings (Trevor's terms named as forms of conversion therapy). They also named Focus on the Family's seven terms as forms of "the condition of gender confusion". The rule set 106 terms to "names" and 134 to "defines"; the readers differed on one explanation. It took about two minutes per reader.

On all 74 English glossaries (24 November; log `data/reports/definitions-kind-glossaries-en-2026-11-24.log`, report `data/reports/definitions-20261124-173607.md`):
- **Time:** 42 minutes (first reader) and 32 minutes (second reader). No source failed. The second reader's "refers to" words were not in the text twice, and were dropped.
- **Result:** of the 3,458 standing definitions, 3,082 define their term and 241 name it a form of something else. 135 are not settled and are still shown as definitions. For 133 of them (117 explanations) the readers differ. The other 2 Sérgio confirmed in week 1, and the rule does not change what he ruled on.
- **Conversion therapy:** 114 of the 241 are named as forms of conversion therapy, from two sources (the Trevor Project's list and ABBI's "Conversion therapy terminology – the evolution").

**What the 241 are.** A check of 30 of the names the rule set outside the pilot found three groups:
- **Abbreviations with their full form**: about a third of the 30, and 42 of all 241 (see Abbreviations below). For example "SRS: an acronym for sex reassignment surgery" and "AFAB: acronym of assigned female at birth". The prompt counts "another word for Y" as names, so these are right by its terms. But an abbreviation is the same thing as its full form, not a form of it, so the report lists them apart.
- **Lists and alternative words** are what the pass was made for, for example "the harmful practices exist under a multitude of misleading monikers", the Super Straight meme's variants, and "an alternative spelling of 'women'".
- **A few rows were never definitions**, and "names" at least takes them out of the definitions: a citation of the *Oxford English Dictionary*, a sentence comparing "gay" with early uses of "queer", and a heading over a list. "Refers to" is sometimes vague ("alternatives", "harmful practices") or the term itself.

Some borderline cases call a term a name *and* say what it means. In one, a source called "top-surgery or bottom-surgery" "euphemisms designed to disguise reality". Moving such a row to "names" keeps the quote and the speaker, but takes it out of the definitions side by side.

**Where the readers differ (117 explanations).** These are mostly abbreviations and "an alternate term for X" with extra meaning, such as homophile, twink and WSW. The first reader answers "names" more often (167 against 131). Nothing is set for these rows, so they stay definitions, as the prompt's "when unsure: defines" intends.

## Abbreviations

Sérgio decided on 24 November that abbreviations are listed apart from the names given as forms of something else. An abbreviation is the same term written short: a wording of one concept or name, not a form of something else. Pairs of short and full forms also tell the archive how to track a term, and later where a match needs a second look.

Software finds them, with no model, in three places:
- **An explanation that only names the abbreviation.** For example, "SRS: an acronym for sex reassignment surgery".
- **A term printed with both forms.** For example, "Sex Reassignment Surgery (SRS)".
- **A definition that opens with the full form.** For example, "SOGI: Sexual Orientation and Gender Identity. …".

The check is strict. The initials of the full form's words must spell the short form in order, starting with the first word, and the full form must end at a punctuation mark or at the end of the text. A short form that is not an acronym ("ace", "trans") counts only where the text says it is an abbreviation. A list named as forms of something, such as "LGBTIQ+ is the most frequently used acronym to refer to the diverse SOGIESC community", is not an abbreviation.

The report's section "Abbreviations and their full forms" shows each short form with every full form a source gives it, and where the lexicon or the registry has them, by exact label:
- **One record:** both forms are labels of the same concept or name.
- **Short form only** or **full form only:** the other form is a candidate wording. It enters through a dated seed file, as always.
- **Two records:** the two forms belong to different concepts or names, and need checking.

Short forms the sources give more than one full form are listed first. The data is not changed.

On the 74 English glossaries the check found 75 short forms in 135 definitions. 42 of them were among the "names", and are now shown only here.
- **8 short forms have more than one full form**, for example SRS ("sex reassignment surgery" and "sexual reconstruction surgery") and GID ("gender identity disorder" and "gender identity dysphoria").
- **APA:** Julia Serano's glossary says APA is the American Psychiatric Association, but the registry gives APA as the American Psychological Association's abbreviation. Matching skips "APA" for that reason, since it needs context.
- **New pairs:** 61 pairs are in neither the lexicon nor the registry. They include an ex-gay programme name, "L.I.F.E" (Living In Freedom Everyday), and "SSAD" (same-sex attachment disorder).
- **What the check misses:** a full form that runs straight on into the definition with no punctuation is missed. For example, "HOW: Husbands Out to Wives a support group for …". Such a term stays among the candidates.

The same strict check runs on every source's running text, and every acronym match is checked against what its source spells out (`docs/ACRONYMS.md`).

## New terms

A term that is no lexicon label and no registry name is a **candidate**. The report lists those both readers found, with the number of sources and a first definition. Nothing enters the lexicon from here. Sérgio decides whether each is:
- a new concept;
- a wording of an existing one;
- a general word to leave out.

Accepted ones go in through a dated `seeds/lexicon_additions_*.json` file, like every vocabulary change. A held wording (a label held for verification) still names its concept, and the report marks it "held wording".

## Commands

The whole run, both readers and then the comparison; one model job at a time:

```bash
scripts/ms_job.sh .venv/bin/python -m archive definitions --sources-file data/reports/glossaries-en.txt
```

Useful flags:
- `--compare-only`: no model, compare the stored readings.
- `--report-only`: write the report from what is stored.
- `--models first`: one reader only.
- `--again`: read sources already read with this prompt.
- `--kind`: the defines-or-names pass on stored definitions, both readers, then rule `definitions/kind-v1`.
- `--kind-rule-only`: the rule alone, on stored answers.

Every run writes `data/reports/definitions-<time>.md`. The report holds:
- the totals;
- each lexicon concept with its definitions side by side;
- the registry names defined;
- the terms named as forms of something else, grouped by what they are named;
- the candidates;
- the disputes;
- a table by source.

A JSON record of the run sits next to it.

## Not done yet

- **Review queue.** Disputed and held definitions are not yet part of `/review-queue`; they are listed in the report.
- **Publication.** Definitions are internal until the lexicon product (S10) publishes them, with their quotes and attribution.
- **Other languages.** French, Portuguese and Spanish glossaries are listed in `data/reports/glossaries.txt` and wait for their language's turn.
- **A recall check.** `scripts/glossary_entries.py` finds *Term: definition* entries by layout alone, with no model. It can measure what the readers miss in glossaries laid out that way, as in the pilot.
