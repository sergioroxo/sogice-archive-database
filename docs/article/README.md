# The record behind a methods article

This folder is the research record for an academic article on how the
archive works, centred on one question: how far can each kind of record
the models make be trusted, and how do we know? Sérgio asked for it on
19 November 2026. It gathers what the trials of 9 to 19 November found,
scattered until now over `docs/MODELS.md`, `docs/TAGGING.md`,
`docs/REVIEW.md`, `docs/TESTSET.md`, `docs/ACCOUNTABILITY.md` and
`docs/ORCHESTRATION.md`, and turns it into a validation that has rules of
its own and a version number.

It was written from those docs, the two evaluation files and the code
that sets the confidence levels. No model was run and nothing was
measured for it.

## The files

| File | What it holds |
|---|---|
| `VALIDATION.md` | The protocol, **validation-v1** (19 November 2026): the reference (Sérgio's judgement, with model judgements as second opinions), the sets, what is measured for each kind of record, every confidence level and what it claims, the rules, when a new version is needed, the planned second selection, and proposals for gathering the expert's rulings |
| `BASELINE.md` | One table per kind of record: for each confidence level, Sérgio's rulings (the reference; none yet) and, apart, the best second-opinion rightness or error rate, with n, date, models and judge, prompt and rule versions, and where it comes from. "Not measured" where nothing exists |
| `TRIALS.md` | Every trial from 9 to 19 November, in order: what changed, on which set, the key numbers, what was decided |
| `OUTSIDE-REVIEWS.md` | The two outside design reviews of 19 November (Codex with GPT-6.2; Claude Opus 5.5 in a fresh chat): how they were asked, where they agree with the archive, what it lacks, where they differ from decisions, their new ideas, and what was folded into validation-v1 as proposals. The comparison is not blind |

## How numbers are cited

Every number points to where it was first written down:

- **[MODELS: Holdout (11 November)]** means the section headed "Holdout
  (11 November)" in `docs/MODELS.md`. The same for `TAGGING`, `REVIEW`,
  `TESTSET`, `READING`, `ACCOUNTABILITY`, `ORCHESTRATION`, `AUTHORS`,
  `TITLES`, `PLAN`. `CLAUDE.md` is cited for the project's dated
  decisions.
- **[OUTSIDE: section]** means the section of the comparison of the two
  outside design reviews, `data/scratch/outside-review/synthesis-2026-11-19.md`.
  It is local and not committed, so a reader of the public repository
  cannot check it; it and the original answers can be deposited with the
  article if Sérgio decides so.
- **[file count]** means counted on 19 November from
  `evaluation/testset_2026-11-10.json` or `evaluation/tags_2026-11-12.json`
  by their `split` and `check` fields only. No expectation was opened or
  printed; the holdout stays unseen.
- **[code: archive/x.py]** means the behaviour is read from that module.
- **(derived)** marks a figure worked out here from numbers in a cited
  section, such as a percentage of two cited counts. The cited section
  holds the counts.

If a source doc is later corrected, the figure here is corrected with a
dated note, never silently.

## How the folder is kept

- **After every measurement**, the session that made it adds an entry to
  `TRIALS.md` (dated, with the validation version in force) and updates the
  affected rows of `BASELINE.md`. The measurement itself is still written
  first in the doc of its subproject, as `docs/ORCHESTRATION.md` section 6
  asks; this folder cites it.
- **Nothing here replaces a subproject doc.** It gathers, cites and
  compares. A number that exists only here is a mistake.
- **No source texts.** The repository is public. At most a few words
  where a doc already quotes them; no packets, no model outputs, nothing
  from `data/`. Holdout expectations are never copied here, not even in
  part.
- **Plain language**, as in the other docs. Where the docs disagree, say
  so; do not pick one.

## The versioning rule

The validation is versioned like a prompt: a version that results were
measured under is never edited.

1. `VALIDATION.md` and `BASELINE.md` always hold the current version.
   Their first lines name it and its date.
2. A new version is needed when any of these changes: a set (an entry or
   expectation added, removed or edited, a split changed, a holdout seen),
   a measure (what counts as right, the unit counted, scoring code that
   changes outcomes), a prompt, model or rule that is being validated, or a
   confidence level (a new one, a changed meaning, a changed rule for what
   is published). `VALIDATION.md`, section 5, lists them in full.
3. To make a new version, copy the current `VALIDATION.md` and
   `BASELINE.md` unchanged to `versions/validation-vN.md` and
   `versions/baseline-vN.md`, then edit the live files, raise the number
   and date them. Old results stay readable under the version they were
   measured with.
4. New results under unchanged rules (for example the first agreed-tag
   sample on the demo set) do not need a new version: add them to
   `BASELINE.md` and `TRIALS.md`, dated.
5. `TRIALS.md` is never rewritten, only added to. Each entry says which
   validation version was in force ("before v1" for T01 to T36, up to
   the writing of v1 on 19 November).
6. Sérgio decides on method; a new validation version records a change,
   it does not make one.
