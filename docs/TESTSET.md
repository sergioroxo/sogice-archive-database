# Phase 3 test set

The test set is how we know whether local reading is good enough. It is the
file `evaluation/testset_2026-11-10.json`: 28 entries, each a source (one
entry holds two copies of the same video) with the behaviour we expect from
the reader. The first 20 hold 112 expectations; eight more were added on 12
November (below). Tag and excerpt expectations are in their own file,
`evaluation/tags_2026-11-12.json` (`docs/TAGGING.md`). It holds short anchor phrases only (at
most 12 words, enforced by a test), never source texts.

The Transfer-package cases were written from the package's section 11. The
other expectations were drafted by Claude agents reading the stored text,
then reviewed; every anchor is checked against the text by `score`. Sérgio
can change any of them: edit the file, run `score`, commit.

## The entries

| Entry | Why it is there |
|---|---|
| fr-4501 | French report 4501: Transfer cases pp. 42, 42–43, 45–46, 48–49, 63–64; non-English; speaker turns; page locators |
| exodus-closure | Exodus closure press release (package PDF of the Wayback capture): "transforming" targets churches; umbrella closure vs affiliates |
| harvest-covenant | Harvest USA sample covenants: two samples kept apart; template wording, not testimony |
| harvest-women-curriculum | Curriculum title attests wording only; repeated site furniture |
| harvest-support-groups | Guidance with privacy exceptions; repeated site furniture |
| latimes-exodus | News relaying Exodus voices (holdout) |
| eternity-exodus | News with ministries on both sides of the closure |
| france24-torrents | English news about Torrents de Vie (links to fr-4501) |
| cohen-cnn | Duplicate: one video queued under two URLs; captions with timecodes |
| publico-pt | Portuguese reportage (holdout) |
| mirrorweb-challenge | Deliberate failure: a bot-check page stored instead of a briefing |
| bacp-mou | UK Memorandum of Understanding (PDF): joint statement, signatories, exemptions |
| christianconcern-exgay | Ban opponent quoting an ex-gay man; scare quotes |
| beyondexgay-rick | Survivor narrative (holdout) |
| exodus-moving-on | Exodus ministry page, 2008 Wayback capture |
| apa-consumers-report | Academic article: APA abstract page merged by DOI with a full-text PDF copy (holdout) |
| davidson-therapeutic-choice | Long interview with a practitioner; manual captions |
| genspect-irish-mou | Critic of the Irish MoU; stance nuance (holdout) |
| stoptheban-testimonies | Testimonies relayed by a campaign site |
| trevor-still-happening | Survey report (PDF): numbers stay attributed |

Added on 12 November, for the excerpt kinds the first 20 lacked (prayer
scripts, course structures, counter-sermons), drafted by a Claude agent:

| Entry | Why it is there |
|---|---|
| lifebuilders-deliverance | Deliverance worksheet (PDF): prayers said over a person; template wording, not testimony |
| coastchristian-living-waters | Living Waters programme page: a dated class schedule and the parts of a meeting |
| churchinthecliff-sermon | Affirming sermon answering the ex-gay movement; two preachers' turns |
| banconversion-justin | A survivor's account on a campaign site, then the site's helpline notice |
| fathersforlife-prayer | Holdout: a prayer script |
| embracethedesign-course | Holdout: a course structure |
| qchristian-theology | Holdout: a counter-sermon |
| uniting-sogice-proposal | Holdout: a testimony |

Nine entries are **holdout**: they are scored, but whoever tunes prompts must
not look at their expectations or results (`score --split dev` for tuning).
The five of 10 November have been seen (below); the four of 12 November have
not.

## Kinds of expectation

| Check | Passes when |
|---|---|
| `usage` | a model usage near the anchor fits `where` (speaker, quoted party, intermediary, stance, attribution, concept, date); `where` may be a list of acceptable alternatives; with `"must": "none"` no usage may fit |
| `same_speaker` | usages at two anchors share a speaker (a turn across a page break) |
| `claims_attributed` | claims on those pages have a claimant and are not ruled corroborated/refuted |
| `no_relation` | no asserted relation of those types draws on those pages |
| `separate` | no claim or relation draws on two page groups (the two covenant samples) |
| `furniture` | usages in repeated page blocks are not counted as body text |
| `no_model_usages` | the reader found nothing (the bot-check page) |
| `same_text` | two copies share their text and only one was read |
| `language`, `pages`, `timecodes` | the preserved text has the right language, page or time locators |
| `judged` | a Claude agent reads the results and records a verdict |

Each expectation ends as pass, fail, pending (not read yet), judge (verdict
needed) or error (the test set itself is wrong: fix the anchor, not the model).

## The gate (from the plan)

90% of model quotes located; speaker and stance filled on 90% of located
usages (the plan says "filled"; 90% is our working figure); every expectation
passes; reading takes at most 15 seconds per 1,000 characters. (Until 10 Nov
the limit was 5 minutes per source; a 150-page report cannot meet that, and
what matters is whether the corpus fits the schedule: about 109 million
English characters at ~13 s per 1,000 (the 31B) is roughly 390 model hours. Hangs are
caught separately: see `docs/READING.md`, Safeguards.)

## Holdout result (11 November 2026)

The five holdout entries (24 checks, about 104,000 characters) had never
been read or looked at. They were read once with the method chosen on the
dev set: the 31B and Qwen 3.8 27B, prompt read-v4, then reconcile and the
relation rules, in the archive itself. The one judged check went to a blind
judge, with the three readings shuffled.

| Reading | Holdout failed (24) | Dev failed (88) |
|---|---:|---:|
| Both, reconciled (what would be published) | 9 | 5 |
| 31B alone, with the rules | 7 | 8 |
| Qwen 3.8 27B alone, with the rules | 6 | 10 |

**Gate not passed.**

- Quotes located: 99.7%. Speaker filled: 95%. Stance filled: 100%.
- Reading time over the five sources: 12.3 s per 1,000 characters for the
  31B and 11.1 s for Qwen.
- Three sources each took more than 15 s per 1,000 characters. The
  shortest page (1,479 characters) took the 31B 24 s per 1,000: each call
  repeats the prompt, so short pages cost the most.

What the nine failures are:

- **Copies of a merged work are not read (2 checks).** The APA article's
  abstract page holds both anchor sentences. It was merged into the
  full-text copy, and reading takes only the keeper's own copies, although
  the plan says every readable copy is read. Across the archive, 22 sources
  are merged into others; most only repeat their keeper's text, but 8 hold
  text the keeper lacks (11 passages, about 9,400 characters). Fixed the
  same day: their copies are read with the keeper (see below).
- **The readers are not told who wrote a text (1 automatic check and the
  judged one).** The Genspect essay is by Jaco van Zyl. Both readers
  credited its critique of the MoU to Genspect, the publisher. One reader
  took the author's name from the page for the first half of the essay;
  neither did for its conclusion. The source header gives title and
  publisher, never the author. The same gap causes most of the 254 disputed
  statements:
  - about 100: the APA journal's name against "authors";
  - about 40: van Zyl against Genspect.
- **Disputed, waiting for review (2).** In the Portuguese report, each
  reader alone passes both checks (Pedro recounting the priest; Maria
  relaying her psychologist). But they named different speakers, so the
  combined reading holds those statements for review.
- **The test set and the prompt disagree (1).** Rick quotes his counselor.
  Both readers made the counselor the speaker, with Rick as intermediary,
  as the prompt's rule for quotations inside quotations says. The test set
  forbids it. This is the same conflict as the French p. 42 Torrents de Vie
  check, and it waits for Sérgio.
- **Reader mistakes (2).**
  - The news agency Lusa recorded as the speaker of the mother's denial,
    with the mother as quoted party (31B; Qwen recorded nothing there).
  - Rick's "sub-standard if not bogus" marked "mixed" (31B). Qwen said
    "criticizes", but reconcile does not count mixed against criticizes as
    a disagreement, so the first reader's stance stood.

At this rate, disputes alone would swamp the review queue. The holdout
produced 254 disputed statements and 60 held relations, and the English
corpus is about 1,000 times larger. Most of these disputes come from the
missing author, so fixing that matters for the queue too.

This holdout has now been seen. Fixes made because of it must be tested on
the dev set, and the next gate needs new holdout entries.

## The two fixes, tested on dev (11 November 2026)

- **Merged copies are read with their keeper.** No dev source has merged
  copies, so dev cannot show this fix; a unit test does.
- **Readers are told the author** (`docs/AUTHORS.md`).

The test was run on a copy of the archive with authors set. That copy also
holds the titles run's repaired titles, so the two cannot be told apart
here. Five dev sources' headers changed:

- two gained an author: France 24 and Christian Concern;
- three gained a repaired title and publisher: the French report, the
  Exodus closure and the Harvest covenants.

Both readers re-read these five, with read-v4, reconcile and the rules.

| Dev, 88 checks, automatic | Before (read-v4 + rules) | After |
|---|---:|---:|
| Both, reconciled | 3 | 3 |
| 31B alone | 4 | 3 |
| Qwen 3.8 27B alone | 7 | 7 |

The three combined failures are the same as before. The solo changes are
all on the French report, re-read with its new title.

**Two expectations were widened.** With the author in the header, both
readers credit each article's own voice to its byline. Two expectations
had named only the outlet or "author" as the speaker:

- France 24's 700,000 estimate now also accepts David Rich (the page prints
  "By: David RICH");
- Christian Concern's introduction now also accepts Sean Redfearn ("Sean
  Redfearn talks to Jack Sterling").

Before the change, these two checks failed on the new readings.

**Judged checks.** The eight judged checks on the re-read sources went to a
blind judge, old and new readings shuffled. Seven ruled the same for both:
5 pass, 2 fail. One regressed, Harvest covenants' exceptions: the new
reading files Sample 2's steps under Sample 1.

The cause is the titles run, not these fixes. Besides the title, it set the
publisher to "Men's Discipleship Group - Sample #1", the first sample's
heading. The titles run set 344 publishers across the archive, and about a third
were people, not publishers. They were sorted the same day; see
`docs/TITLES.md`, "Publishers read again".

## In the archive, after the publishers were sorted (11 November 2026)

Then, in the archive itself:

1. the publishers were sorted;
2. authors were set;
3. the nine already-read sources whose header changed were read again
   by both readers, with read-v4, reconcile and the rules.

The nine are the five dev sources above and four holdout sources (APA
article, Público, LA Times, Genspect). Cohen's video was not re-read: its
merged copy adds no text.

| Dev, 88 checks, automatic | read-v4 + rules | Fixes, on a copy | Archive now |
|---|---:|---:|---:|
| Both, reconciled | 3 | 3 | 4 |
| 31B alone | 4 | 3 | 3 |
| Qwen 3.8 27B alone | 7 | 7 | 7 |

Each reader alone fails exactly the checks it failed on the copy. The
extra combined failure is Ménard on p. 48 of the French report, who
proposes deleting part of the ban "au nom de la liberté de prescription
médicale". Both readers make her the speaker. The 31B says `endorses`,
as the prompt asks for someone opposing a ban; Qwen says `criticizes`.
Opposite stances make the statement disputed, so the combined reading
holds it for review.

**Judged checks.** The eight judged checks on these sources went to a new
blind judge. It was shown three shuffled readings: before the fixes, the
fixes on the copy, and the archive now.

| Reading | Pass | Fail |
|---|---:|---:|
| Before the fixes | 6 | 2 |
| Fixes on the copy | 4 | 4 |
| Archive now | 6 | 2 |

**The regression is gone.** With the sample heading no longer the
publisher, the covenant readings no longer file Sample 2 under Sample 1.
This judge also failed the copy on the template check, for the same
heading used as speaker.

The two checks that still fail, failed before too:

- **Christian Concern:** every reading gives one of the interviewer's
  questions to Jack Sterling.
- **French pp. 48–49:** no reading keeps Petit's "pauses, d'attentes".
  Ménard's statement is also missing from the archive's reading, because
  it is disputed and only what would be published is judged.

### Disputed statements

| Source | Before | After |
|---|---:|---:|
| APA article (holdout) | 172 | 70 |
| Genspect (holdout) | 58 | 20 |
| Público (holdout) | 22 | 74 |
| LA Times (holdout) | 0 | 0 |
| French report | 162 | 142 |
| Christian Concern | 24 | 22 |
| France 24 | 12 | 50 |
| **Total** | **450** | **378** |

The Exodus closure and the Harvest covenants have none, before or after.
Each disputed statement is counted once per reader.

**Telling the readers the author worked where it was meant to.** The
APA article's journal-versus-authors disputes and Genspect's van Zyl
disputes mostly went.

**It also caused a new kind of dispute.** On the two news pages, the 31B
now credits the article's own narration to its byline (David Rich; Sílvia
Maia and Susana Venceslau). Qwen still credits the outlet (France 24;
Público). The prompt allows either ("the outlet or author"). 78 of the 378
disputed statements differ only in this, with no opposite stance:

- France 24: 40;
- Público: 30;
- Christian Concern: 6;
- APA article: 2.

A reconcile rule that treats a source's author and its publisher as one
voice for its own narration would bring the total to 300. That is a
method change, waiting for Sérgio.

These counts measure the review queue, not the gate: the holdout has been
seen.

## Holdout run for G1 (21 November 2026)

Run by a session that has never tuned a prompt, on a copy of the archive
(`data/scratch/holdout-g1.db`, kept for later comparison), with the
pipeline frozen on 19 November:

1. read-v4 by both readers, then reconcile and the relation rules;
2. the stance pass (stance-v1, rule stance/v1);
3. tagging with tag-v5 and the actor rules actors/v2, then the check
   (check-v2).

Every model job went through `scripts/ms_job.sh`. Results are given as
numbers only. No expectation, entry or result is described, so the four
entries of 12 November stay unseen. Rates come with n and a 95% Wilson
interval (`archive/stats.py`).

- **The four entries of 12 November** had never been read. They were read
  here for the first time.
- **The five of 10 November** were seen on 11 November, so they are only a
  smoke test. Their read-v4 readings of 11 November were kept: the reading
  code has not changed since. They went through reconcile, the rules, the
  stance pass and tagging again with everything else.
- **The copy** was made at 14:57 UTC. That was just after the lexicon
  additions of 20 November had been loaded and matched in the archive
  (40 glossary labels, no entities). The tagging prompt's own lists
  (clusters, practices, functions, actor types) do not include terms.
- **The one judged check** (an entry of 10 November) was not judged in
  this run. It is left out of the automatic counts below.

### Readings: automatic checks

| Holdout readings | Entries | Checks | Pass after reconcile | Pass after the stance pass |
|---|---:|---:|---|---|
| 12 November (unseen) | 4 | 18 | 94% (17 of 18; 74–99%) | 100% (18 of 18; 82–100%) |
| 10 November (seen) | 5 | 23 | 74% (17 of 23; 54–88%) | 74% (17 of 23; 54–88%) |
| All nine | 9 | 41 | 83% (34 of 41; 69–92%) | 85% (35 of 41; 72–93%) |

For comparison, on 11 November, before the two fixes, 9 of the 24 seen
checks failed (judged check included).

| After the stance pass | 12 November (unseen) | 10 November (seen) |
|---|---|---|
| Quotes located (gate 90%) | 99% (518 of 522; 98–100%) | 99% (919 of 924; 99–100%) |
| Speaker filled (gate 90%) | 100% (273 of 273; 99–100%) | 96% (542 of 566; 94–97%) |
| Stance filled (gate 90%) | 100% (273 of 273; 99–100%) | 100% (566 of 566; 99–100%) |
| Statements both readers agree on | 58% | 66% |
| Disputed statements (counted once per reader) | 66 | 166 |
| Relations held (one reader only) | 30 | 32 |
| Sources over 15 s per 1,000 characters | 0 of 4 (slowest 14.9) | 3 of 5, in their readings of 11 November (slowest 20.9) |

**Gate not passed.** On the unseen entries, every automatic check passes
and the three shares clear 90%. Three things are still missing:

- the seen entries fail 6 automatic checks;
- the judged check has no verdict;
- three seen sources were over the time limit when they were read on
  11 November.

**The stance pass** asked both stance models about 955 statements over the
nine sources. Rule stance/v1 then:

- set 9 stances;
- sent 59 statements to review;
- kept 750 as the readers gave them;
- kept 21 where only one model gave a side to a neutral statement;
- left 116 alone because a reviewer had ruled on them.

### Tags: the 16 expectations of the four unseen entries

On 12 November a session saw three holdout term expectations by mistake
(`docs/TAGGING.md`), so they are counted apart. The 10 November entries
have no tag expectations.

| Holdout tags | Both taggers agree | 31B alone | Qwen alone |
|---|---|---|---|
| Never seen (13) | 77% (10 of 13; 50–92%) | 85% (11 of 13; 58–96%) | 77% (10 of 13; 50–92%) |
| Term expectations seen 12 Nov (3) | 67% (2 of 3; 21–94%) | 67% (2 of 3; 21–94%) | 67% (2 of 3; 21–94%) |
| All 16 | 75% (12 of 16; 50–90%) | 81% (13 of 16; 57–93%) | 75% (12 of 16; 50–90%) |

These figures are after the check. No score was taken between tagging and
the check.

Over the nine sources, the taggers' comparison gave:

- tags: 1,906 agreed, 1,417 from one tagger only, 32 disputed;
- excerpts: 72 agreed, 45 from one tagger only.

The actor rules looked at 2,478 actor tags. The check asked about 34
items:

- 7 practices: all yes;
- 27 excerpts: 22 yes, 3 no, 2 uncertain.

The proposed gate (every tag expectation passes) is not met.

### Machine time

| Step | Model | Seconds | Characters | Seconds per 1,000 |
|---|---|---:|---:|---:|
| Reading (the 4 unseen sources) | 31B | 598 | 62,533 | 9.6 |
| Reading | Qwen 3.8 27B | 567 | 62,533 | 9.1 |
| Stance pass (all 9) | Gemma 4 12B | 325 | 167,073 | 1.9 |
| Stance pass | Qwen 3.8 27B | 571 | 167,073 | 3.4 |
| Tagging (all 9) | 31B | 1,379 | 167,073 | 8.3 (slowest source 11.9) |
| Tagging | Qwen 3.8 27B | 928 | 167,073 | 5.6 (slowest source 7.5) |
| Check (34 items) | Gemma 4 12B | 55 | – | – |

The four wrapper jobs took 4,438 s in all: reading and reconcile 1,170 s,
stance 901 s, tagging 2,310 s, check 57 s. That is 74 minutes of Mac Studio
time, model loading included. S16 estimates 2 hours per holdout run.

The holdout is small and public, with only four unseen entries. Treat these
figures as a smoke test (S16, Risks). Sérgio's weekly sample is the real
measure.

## For the reading stage

To be scored, a reading or audit run stores `source_id` in `run.inputs`, and
a quote that software cannot locate is kept as a usage with
`evidence_state = 'unlocated'`.

## Problems in the stored texts, found while writing expectations

- A MirrorWeb bot-check page was stored for a Scottish Parliament briefing
  (fetch detection missed it); kept here as the deliberate failure. Fixed
  10 Nov: detection catches it, `recheck` flags such copies `challenge_page`
  (7 found: 4 MirrorWeb, 3 Vimeo) and their targets are fetched again.
- transformingcongregations.org: the page builder keeps its text in a script
  blob; only a contact-form blurb is visible HTML. One of 25 such pages (of
  4,816), now listed in the preservation report for review.
- Harvest's women's curriculum page is title-only on the live site (as the
  package said).
- BACP MoU PDF: two-column layout scrambles reading order; title not in text.
- Trevor report PDF: footnotes mixed into body text; chart data lost.
- Davidson video: captions marked manual are speech-recognition quality, with
  no speaker labels.
- Exodus "Moving On" is a 1993 Regeneration article; 2008 is the capture date.
- Público piece is a Lusa agency text; the Stop the Ban page is cut off.
- Duplicate sources the URL rules missed: 5 YouTube videos and 17 DOIs
  queued under two URLs each. Fixed 10 Nov: work keys and `dedupe`.

## Commands

```bash
python -m archive testset prepare          # queue URLs, attach package PDFs, fetch, index
python -m archive testset show fr-4501 --grep "Torrents"
python -m archive testset score            # the dev entries (holdout left out, counted)
python -m archive testset score --split dev --judgements data/reports/judgements.json
python -m archive testset score --split dev --tags evaluation/tags_2026-11-12.json
```

**Holdout guard (S16, 21 November 2026).** `testset show` refuses a
holdout entry and `testset score` leaves holdout entries out unless
`--split holdout` is given; then both print a warning on stderr, and
`score` names its reports `testset-holdout-…` so that a tuner knows not
to open them. `--split holdout` is for a session that has never tuned.
Every entry of the tags file now says its split, copied from the test
set by key; `load_with_tags` refuses a split that differs.

Transfer package files are read from
`~/surviving-sogice-ingest/Transfer/SurvivingSOGICE_Complete_Package`
(`--package` to change) and checked against the SHA-256 in the test set.
