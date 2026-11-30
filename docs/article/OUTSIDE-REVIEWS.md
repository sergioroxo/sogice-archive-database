# Two outside design reviews (19 November 2026)

On 19 November Sérgio asked two AI models from two different model
families how they would design this archive. They were given the problem,
not the design. Their answers were then compared with the archive as
built. This file records how that was done, what came out of it, and what
was folded into validation-v1. Everything taken from the reviews is a
**proposal for Sérgio**; nothing here is a decision.

Citations follow `README.md`. **[OUTSIDE: section]** means the section of
the comparison, `data/scratch/outside-review/synthesis-2026-11-19.md`.
The prompt is `data/scratch/outside-review/prompt-2026-11-19.md`. Both
files are local and not committed.

## How it was done

| Step | What was done | Source |
|---|---|---|
| The prompt | Neutral: only the problem and its limits. A social-science researcher working alone builds an archive of public material on change efforts (web pages, PDFs, parliamentary records, videos with captions, social media), in several languages, much of it only in web archives, with voices from every side. It must cite each statement to its exact place and record speaker, side, terms and arguments, for reuse in a lexicon, catalogue, network map, VR exhibition and teaching. Limits: one Mac Studio with 64 GB for local open models; a frontier assistant that can review samples but not the bulk; 30–50 items a week checked by the researcher; everything published traceable and correctable. Four questions: the design and who does what; how to state how sure each item is and test that honestly; risks and what to avoid; what to build first in four months. Each reviewer was asked to begin with its model name and the date, and to say where it was unsure. Nothing about the archive's design was given | prompt file |
| Two model families | Codex with GPT-6.2 "Astra light", and Claude Opus 5.5 in a fresh chat with no project context. Sérgio ran both | [OUTSIDE: top] |
| Date and model in each answer | The prompt asked for both. The comparison records the models as above and is dated 19 November. The date and model each answer states are **not recorded** in the comparison, and the original answers were **not yet saved** in the folder when this file was written. They are to be added here from the originals once Sérgio saves them | [OUTSIDE: top] |
| The comparison | Made by the orchestrating session (Claude Opus 5.5), which knows the design. **So it is not blind.** This file was written by another session that also knows the design, from that comparison alone | [OUTSIDE: top] |

What the method costs:

- **Not blind.** Sorting each answer into "agrees with what is built",
  "the archive lacks it" and "differs from a decision" is a judgement by a
  session that knows the design and helped build it. It may find agreement
  more readily than a blind comparer would. A blind comparison would give
  the two answers and a plain description of the archive to a judge that
  built neither.
- **One reviewer shares a family with the builders.** The Claude reviewer
  is the same model as the orchestrating session and the review queue's
  reviewer, although it had no project context. Its agreement with the
  design is less independent than Codex's.
- **No measurement.** The reviewers knew nothing of the archive, so no
  number about it comes from them. The examples of intervals in the
  comparison (for instance 5 of 50 spanning about 4–20%) were worked out
  by the comparing session [OUTSIDE: Where both reviewers say the same
  thing..., 2].
- **Two answers, one day.** Each model answered once. As with the readers,
  another run could stress other things.

## Where both reviewers agree with what is built

Both proposed, without being told, what the archive already does
[OUTSIDE: Where both reviewers agree with what is built]:

- frozen copies with checksums, files stored by content, SQLite with
  full-text search [PLAN: Pipeline, 1];
- models propose and software verifies: a quote must be an exact span of
  the stored text (in the archive's words, the model quotes, software
  locates) [CLAUDE.md; READING: Checks software makes];
- a statement is a span in a versioned extraction with a permanent id;
  corrections add versions and nothing is overwritten [ACCOUNTABILITY:
  What every record carries];
- statements are coded, not people; stance is toward a defined object,
  as read-v5 separates stance from the position on a ban [READING: What
  it returns];
- reported speech kept apart from a speaker's own words (quoted party,
  attribution; terms "uses" against "describes") [READING: What it
  returns; TAGGING: What is tagged];
- terms matched from the lexicon first, models only proposing new terms
  to a list [PLAN: Pipeline, 2; TAGGING: Built, not yet measured, D];
- confidence as a measured error rate of a process, never a model's own
  stated confidence [ACCOUNTABILITY: 8];
- versioned releases with DOIs, products built from releases [PLAN:
  Purpose; CLAUDE.md];
- Claude alone: fine-tuning only after several hundred expert-coded items
  and a failure that prompting cannot fix (the comparison lists it here;
  nothing in the archive is fine-tuned).

## Where both say the same thing and the archive lacks it

Twelve points [OUTSIDE: Where both reviewers say the same thing and the
archive does not have it yet]. The last column says where each went.

| # | Both reviewers say | The archive on 19 November | Folded into |
|---|---|---|---|
| 1 | **Measure recall:** random passages, speaker turns or time windows read blind by the researcher before seeing the model output, including passages where nothing was found and sources that failed to capture | Not measured; every rate is about what was found (`VALIDATION.md`, section 2) | `VALIDATION.md` 9.1; `BASELINE.md` R |
| 2 | **Every rate with n and a 95% interval** (Codex: Wilson; Claude: the rule of three, 0 errors in n bounds the error rate at about 3/n) | Some n given, few intervals | `VALIDATION.md` 9.2; `BASELINE.md` Q |
| 3 | **Random samples apart from targeted ones** | Dev, the calibration review and the stance disagreements are hard cases chosen on purpose | `VALIDATION.md` 9.2; `BASELINE.md` Q |
| 4 | **A weekly budget** for the researcher's checks, audited blind | 30–50 a week planned; mix open (D9) | `VALIDATION.md` 9.3 |
| 5 | **A gold set with a sealed holdout**, stratified by language, source type, stance and difficulty (Claude: 400–500 items), re-run on every change of model, prompt or extraction tool | 28 test-set entries, the holdout of 10 November seen | `VALIDATION.md` 7, 8 (b) |
| 6 | **Per-field provenance and status:** what settled each field | Status per record (evidence state, review state, confidence), not per field | `VALIDATION.md` 9.5 |
| 7 | **W3C Web Annotation text-quote selectors** (the exact words, a few words before and after, offsets into a named extraction version), and a test that citations reopen after reprocessing | Passage, offsets, page or time, version | `VALIDATION.md` 9.6 |
| 8 | **The researcher's own consistency**, re-coding a sample months later (Claude: Krippendorff's alpha), and an outside colleague on about 100 items; the frontier assistant's agreement is no substitute, since its errors may overlap the local models' | Not measured; already proposed as 8 (c) | `VALIDATION.md` 8 (b), 8 (c) |
| 9 | **A side-by-side review screen**, the original (PDF crop, video at its time, archived page) beside the fields | The researcher interface is not built (S7) | not folded: a building task (S7) |
| 10 | **A stratified pilot before scale:** Codex about 60 sources, then 300–500 with audits; Claude 300–500 by language, type, stance and decade | Sérgio's second validation selection, first planned after the bulk reading | `VALIDATION.md` 7: now pilot-v1, 400 sources, planned before the bulk run as runbook step S17 |
| 11 | **Coverage bias:** publish coverage by language, place, period, source type and capture success; link near-duplicates so copies are not counted as independent; record how each source was found | Work keys and `dedupe` for exact duplicates; coverage not published | not folded: release and corpus work (S1, S14); noted in 9.1 for failed captures |
| 12 | **Privacy:** pseudonymise private individuals in public outputs, a takedown route, separate decisions for keeping, internal access and public display; keep private people's testimony out of samples sent to outside assistants | RETTE approval; S15 steps 4–5 to build [ORCHESTRATION: 7, D24] | not folded: governance (S15) |

## Where they differ from decisions already taken

[OUTSIDE: Where they differ from the archive's decisions]

- **Publication.** Codex: publish only what the researcher has reviewed.
  Claude: publish in tiers, each with a stated promise (Verified,
  Sample-checked, Provisional, Disputed, Withdrawn), with the audit table
  published with each release. The archive decided on 9 November to publish
  without a human gate, every decision recorded and undoable [CLAUDE.md].
  Codex's answer contradicts that decision and is recorded only. Claude's
  tiers keep it and say what each item rests on; they are folded in as one
  possible answer (`VALIDATION.md`, 9.4).
- **Scale first or pilot first.** Both start small and measured; the plan
  heads for 5,193 English sources [ORCHESTRATION: S3, State]. Folded into
  section 7; the runbook now plans a pilot of 400 sources (S17), with the
  bulk read behind it and published only after the pilot's numbers (D25,
  recommended) [ORCHESTRATION: S17; 7, D25].
- **Two readers.** Neither reviewer knew of them. Claude proposes two
  model families for coding only; Codex one model. Both warn, in effect,
  that agreement is not proof when errors overlap. The archive's own
  evidence agrees: the 8 calibration stance errors were statements both
  readers agreed on [TAGGING: Calibration review (12 November 2026), "The
  other kinds"].

## New ideas from one reviewer

[OUTSIDE: New ideas from one reviewer]

From Claude:

- separate confidence dimensions (provenance, fidelity to the text,
  attribution, date, interpretation) instead of one confidence; folded
  with per-field provenance (9.5);
- a **boundary-case flag** in the codebook for contested categories, such
  as exploratory or pastoral approaches to gender identity; the 12B's
  "watchful waiting" error is one [MODELS: A narrow stance pass]; folded
  (9.7);
- **drift alarms that need no labels:** the two-model agreement rate per
  batch, the share of unfamiliar terms, the language mix; folded (9.8);
- capture–recapture over two discovery routes for a rough estimate of
  coverage; prediction-powered inference later; ParlaMint 5.0 for
  parliamentary debates (29 parliaments, speaker metadata, mostly from
  2015); triage for recall before model reading; flags for Whisper
  hallucinations and machine diarisation; storage in terabytes once video
  is kept; the researcher's own exposure (harassment, the weight of the
  testimonies). Not folded: they belong to the corpus, transcription and
  governance work, and to Sérgio.

From Codex:

- geography by role (where it happened, where the speaker was based,
  where it was published);
- counts as "occurrences in the collection" and distinct source families;
- tracking which outputs use each statement, so that a correction reaches
  every use;
- WACZ packaging for replayable captures.

Not folded: release, product and preservation work.

## What was folded into validation-v1

All as proposals, in `VALIDATION.md` section 9 unless noted:

| Proposal | Where |
|---|---|
| A recall audit: blind reading of random units, including passages with no output and sources that failed to capture | 9.1; `BASELINE.md` R |
| Every rate with n and a 95% interval (Wilson; the rule of three for zero errors), random and targeted samples reported apart | 9.2 and rule 13; intervals added in `BASELINE.md` Q |
| The weekly budget: about half random blind audits, a quarter recall, a quarter high-stakes | 9.3, set beside 8 (a) |
| Publication tiers, as one possible answer to "publish without a human gate" | 9.4 |
| Per-field provenance | 9.5 |
| W3C text-quote selectors | 9.6 |
| A boundary-case flag | 9.7 |
| Drift alarms without labels | 9.8 |
| The stratified pilot of 300–500 sources as the second validation selection | section 7, now pilot-v1 (400 sources, S17) |
| An outside human colleague on about 100 items | 8 (b) |
