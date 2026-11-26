# Baseline under validation-v1

**Version:** validation-v1. **Date:** 19 November 2026. The protocol
these numbers are read under is `VALIDATION.md`; how citations work is in
`README.md`.

For each kind of record, one table: one row per confidence level, with
the best measured rightness or error rate. "Best" means the measurement
closest to the method frozen on 19 November (read-v4 readers with
`reconcile/v3` and `relations/v1`; the stance pass, stance-v1 with
`stance/v1`; tag-v5 taggers with `actors/v2`,
`tags/v2` and `terms/v1`; check-v2; review-v3). Older or narrower figures
are under each table. Where nothing exists the table says **not
measured**.

**The reference is Sérgio** (`VALIDATION.md`, "The reference"). Each
table has a column for his rulings, apart from the second opinions of
model reviewers and judges (Claude Code sessions, Claude's own readings,
GPT-6.2 through Codex). On 19 November that column reads "not yet" on
every row: every figure below is a second opinion, named by its judge in
the "Models; judge" column. When his rulings exist (proposals in
`VALIDATION.md`, section 8), they go in that column, cumulative, with the
validation version, n and an interval, and the second opinions stay
where they are.

**Intervals and sample kinds.** The headline figures below carry a 95%
Wilson interval; section Q lists every proportion that has an n, with
its interval, the rule-of-three bound where there are no errors, and its
sample kind (random, targeted, in-sample, census). Only random samples
estimate a rate for the corpus. This follows a proposal of the two outside
design reviews (`VALIDATION.md`, 9.2); the intervals are those of
`archive/stats.py` (Wilson), which `scripts/tagging_report.py` reports.
Recall, what the archive misses, has its own section, R.

Short names: **31B** is Gemma 4 31B (roles `reading`, `tagging`);
**Qwen** is Qwen 3.8 27B (roles `reading_second`, `tagging_second`);
**12B** is Gemma 4 12B (role `checking`); **Claude** is the review model
(`review.model`). Their digests are in `config/models.yaml`. Every set is
**dev** unless the row says otherwise; `VALIDATION.md` section 1 describes
the sets. Counts of 10 or fewer are given as counts, not percentages.

## A. Quote location

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| located | not yet | **99.7%** of quotes located | quotes over 5 sources, about 104,000 characters (quote count not given) | 11 Nov | reading holdout of 10 Nov, unseen then | 31B, Qwen | read-v4, reconcile/v3, relations/v1 | [TESTSET: Holdout result (11 November 2026)] |
| unlocated | not yet | the remainder (0.3% on the holdout); such quotes are kept as `unlocated` and never published | as above | | | | | [READING: Checks software makes] |
| located where the reader meant | not yet | **not measured.** A located quote is by construction an exact slice of the text, but whether a phrase that occurs more than once was located at the place the reader meant has no measurement | | | | | | [READING: Checks software makes] |

Also measured:

- 98% located for each of four models on 13 short dev sources (69,351
  characters), read-v3, 10 Nov [MODELS: Reading baseline (10 November
  2026)].
- Claude as a test reader: all 2,250 of its quotes located, read-v4,
  11 Nov [MODELS: Claude as a test reader (11 November)].
- Tag cues and excerpt ends are located the same way or dropped; checker
  words joined by "…" were first not found, and are now accepted when each
  piece is found in order [TAGGING: Checker trial on dev (12 November
  2026)].
- The gate is 90% [TESTSET: The gate (from the plan)].

## B. Speaker (statements)

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | **not measured** as a rate. Known: mistakes both readers make pass as agreed. In the read-v3 judging, 9 of 16 failing expectations were failed by both models the same way; an interviewer's question credited to the interviewee is in every reading | 16 failing expectations | 10–11 Nov | dev | 31B, Qwen | read-v3; read-v4 | [ACCOUNTABILITY: 5; MODELS: Judged expectations (blind A/B, 10 November); TESTSET: In the archive, after the publishers were sorted] |
| `one_reader` | not yet | **not measured.** Published as "found by one reader". One known dev case: Chambers' words, quoted by Gagnon, given to Gagnon by Qwen alone and carried into the combined reading | | 10 Nov | dev | 31B, Qwen | read-v4 | [MODELS: Two readers with prompt read-v4 (10 November, evening)] |
| `readers_disagree` | not yet | of 26 statement disputes the reviewer chose the 31B's reading 10 times, Qwen's 7, and found **both wrong 9 times** (35%, derived; 95% interval 19–54%) | 26 | 10 Nov | dev queue | 31B, Qwen; reviewer Claude | read-v4, reconcile before v3, review-v1 | [REVIEW: First trial (10 November 2026, dev split, prompt review-v1)] |
| `single_reading` | not yet | **not measured** | | | | | | |
| `confirmed` by review | not yet | **not measured** against the researcher. Against the test set: of 31 packets touching an expectation, none made one worse; automatic failures fell from 3 to 2 | 61 packets | 10 Nov | dev | Claude | review-v1 | [REVIEW: First trial] |
| `researcher_verified` | not yet | **none recorded** | | | | | | |

Also measured:

- **Filled:** 95% on the holdout, 11 Nov [TESTSET: Holdout result];
  96.5% (31B) and 98.2% (Qwen) on dev, read-v4, each alone with the rules
  [MODELS: Other open models tried as readers (11 November)]; 97% for all
  four models on short dev sources, read-v3 [MODELS: Reading baseline].
- **Against Claude's reading,** on quotes both recorded: the speaker
  differs from the 31B's in 199 of 1,416 (14%, derived), mostly a role
  label or the website against the named person; from Qwen's in 276
  (denominator not given) [MODELS: Claude as a test reader].
- **Disputes:** 171 of 228 dev statement pairs differ on speaker, read-v4;
  49 of these are "unknown" against a name or a site [MODELS: Two readers
  with prompt read-v4].
- **Holdout:** of its 9 failures, 6 are about voices: the author not given
  to the readers (2), two speakers held as disputed (2), the test set
  against the prompt on a quotation inside a quotation (1), a news agency
  made the speaker (1) [TESTSET: Holdout result].

## C. Stance (statements)

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | **not measured** as a rate. In the targeted subset of stance checks (both taggers say the statement argues for change efforts, both readers marked it "criticizes"): **8 of 8 stances wrong** (95% interval 68–100%; targeted) | 8 | 12 Nov | dev, calibration | readers 31B, Qwen; taggers the same pair | read-v4; tag-v3; review-v3 | [TAGGING: Calibration review (12 November 2026), "The other kinds"] |
| agreed and one-reader together | not yet | the stance pass's direction differs from the readers' on **52 of 2,051** statements; on those the stance pass was ruled right 46 times (Claude; 88%, 95% interval 77–95%) and 44 times (GPT-6.2; 85%, 72–92%). So the readers' stance is not the right one on at least 44–46 of 2,051 (about 2.1–2.2%, derived): a floor, since statements where the stance pass agrees with the readers were not checked. Where the 12B and Qwen, asked the same narrow question, both turn the readers' stance: **45 of 45 right** on Claude's reading (95% interval 92–100%; by the rule of three at least 93%); GPT-6.2 sides with the pass on 43, with the readers on none, "neither" on 2. Qwen alone differs on 83 more (128 in all); a sample of 20 of those was all plausible on Claude's reading; they are not counted in the floor | 2,051 | 19 Nov | dev (copy of the tag-v5 dev database) | readers 31B, Qwen; stance pass 12B, then 12B and Qwen; judges Claude, GPT-6.2 | read-v4; trial stance prompt, not committed | [MODELS: A narrow stance pass with Gemma 4 12B (19 November)] |
| `one_reader` | not yet | **not measured** separately | | | | | | |
| `readers_disagree` | not yet | **not measured** apart from speaker: the 26 rulings in section B mix the two. 128 of 228 dev pairs differ on stance; the commonest clash is criticizes against endorses on supporters of a ban (49 with the 31B saying criticizes, 26 the other way) | 228 pairs | 10 Nov | dev | 31B, Qwen | read-v4 | [MODELS: Two readers with prompt read-v4] |
| `single_reading` | not yet | **not measured** | | | | | | |
| set by rule `stance/v1` (both stance models turn it the same way) | not yet | **not measured** for the built pass. On a fresh dev copy it reproduces the trial's answers and **sets 54 stances** (the 67 both models agree on, less 13 already ruled on by a reviewer); the dev score is unchanged. In the trial, where the 12B and Qwen agreed against the readers, 45 of 45 were right on Claude's reading (95% interval 92–100%) and GPT-6.2 sided with the readers on none. The docs do not say how the 67 relate to the trial's 45, so the 45 of 45 is evidence for the rule, not a measure of the 54 | 54 | 19 Nov | dev (fresh copy) | stance 12B, Qwen; judges Claude, GPT-6.2 (trial) | read-v4; stance-v1; `stance/v1` | [MODELS: A narrow stance pass, "Built (19 Nov, evening)"; "A second model: Qwen 3.8 27B"; READING: The stance pass (after reading)] |
| stance check from `stance/v1` (one model turns it, or the two point opposite ways) | not yet | **not measured.** 65 statements sent to review on dev. In the trial the 12B's six errors were all statements Qwen disagreed with, and a sample of 20 of Qwen's own 83 flips was all plausible on Claude's reading | 65 | 19 Nov | dev (fresh copy) | as above | as above | as above |
| recorded, not queued (the readers gave no side, one model gives one) | not yet | **not measured**; 117 on dev, "nearly all signature lines and procedural remarks"; not judged | 117 | 19 Nov | dev (fresh copy) | as above | as above | as above |
| `confirmed` by review (including stance checks) | not yet | **not measured** against the researcher | | | | | | |

Also measured:

- **Test-set stance expectations:** 38 of 41 pass with the readers'
  stances, read-v4 [MODELS: A narrow stance pass].
- **Filled:** 100% on the holdout [TESTSET: Holdout result].
- **Against Claude's reading:** opposite stance in 64 of 1,416 shared
  quotes for the 31B (4.5%, derived), 172 for Qwen (denominator not given)
  [MODELS: Claude as a test reader].
- **The stance pass (D1 option d, a trial, not in the method):** right on
  44–46 of the 52 statements where it differs from the readers (two
  judges); with a registry note, 48 of 58 on Claude's reading (83%); where
  both runs differ from the readers, 39 of 43 (91%); of the 8 calibration
  stance corrections, 4 right, 3 with no direction, 1 wrong (the readers:
  0 right); 1.9 s per 1,000 characters [MODELS: A narrow stance pass].
- **The stance pass with a second model, Qwen 3.8 27B (same prompt, no
  stance shown):** 3.3 s per 1,000 characters; differs from the readers on
  128; of the 8 calibration stance corrections, Qwen 7 right (0 wrong), the
  12B 4 (1 wrong), the two agreeing 4 (0 wrong); test-set stance
  expectations 38 of 41 for each. Where both agree against the readers, the
  12B's six errors all drop out, because Qwen disagrees with it on each.
  Qwen also gives a side to 139 statements the readers had as not
  applicable; those were not judged. The design that follows: where both
  give the same direction against the readers, software sets the stance;
  where only one does, a stance check goes to review (90 packets on dev)
  [MODELS: A narrow stance pass, "A second model: Qwen 3.8 27B"]. D1 is
  still open: Sérgio decides after outside design reviews by Claude and
  Codex [ORCHESTRATION: 7, D1].
- **Agreement between the two judges:** GPT-6.2 took a side on 48 of the
  52 and agreed with Claude on every one of them; "neither" on 4; never the
  opposite side [MODELS: A narrow stance pass, "A second, blind judge"].
- **read-v5 with `ban/v2` (not in use):** of the 6 calibration stance
  errors in the read-v5 copy, read-v5 gets 3 right, read-v4 none
  [ORCHESTRATION: 7, D1]; stance disputes alone fell from 57 pairs to 31
  [MODELS: Prompt read-v5 and the relation rules (11 November)].

## D. Relations

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` (published) | not yet | **not measured** as a rate. 81 of 280 published relations were proposed by both (63 of them `employed_by`); none of the 7 failing relation records in the combined dev reading was agreed: all were Qwen's alone | 280 | 10 Nov | dev | 31B, Qwen | read-v4, before `relations/v1` | [MODELS: Two readers with prompt read-v4] |
| `one_reader` (held) | not yet | **11 of 28 confirmed as given** (39%, derived; 95% interval 24–58%), 2 corrected, 15 rejected | 28 | 10 Nov | dev queue | 31B, Qwen; reviewer Claude | read-v4, review-v1 | [REVIEW: First trial; ACCOUNTABILITY: 14] |
| `readers_disagree` | not yet | the 31B's reading chosen in 6 of 7; 1 sent to the researcher | 7 | 10 Nov | dev queue | as above | read-v4, review-v1 | [REVIEW: First trial] |
| `single_reading` (held) | not yet | **not measured** | | | | | | |
| confirmed or rejected by rule | not yet | against the reviewer's rulings on 42 relation records: same outcome 26, same result by another route 6, better 4, one the reviewer had sent to Sérgio decided by the adopted rule, 4 left to the queue on purpose; **never contradicted a ruling** (0 of about 37 decided: 95% upper bound about 9%; in-sample). Measured on the rulings the rules were drawn from | 42 | 10 Nov | dev | 31B, Qwen | read-v4, `relations/v1` | [REVIEW: Rules before the queue; ACCOUNTABILITY: 17] |
| `confirmed` by review | not yet | **not measured** against the researcher | | | | | | |

Also measured:

- On the read-v5 dev readings the rules made 158 decisions (role lines
  64, amendments 29, ends not names or not in the text 17, turn labels 12,
  professions 3, folded copies 33); their rightness was not checked
  [REVIEW: Rules before the queue].
- 60 held relations on the holdout [TESTSET: Holdout result].
- One open conflict: the test set forbids authorship relations on
  pp. 42–43 of the French report; the amendment rule makes them (D7)
  [REVIEW: Rules before the queue].

## E. Tags of every kind together

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` (both taggers) | not yet | tag-v4: **4 of 49 wrong (8%; 95% interval 3–19%)**, 1 more sent to the researcher; tag-v3: **5 of 50 (10%; 4–21%)**. Both within chance of each other (with 50 items, 10% spans about 4–21%) | 50 + 50 | 17 Nov | dev, blind sample | taggers 31B, Qwen; three blind Claude reviewers | tag-v4 / tag-v3, `actors/v2`, `tags/v2`, review-v3 | [TAGGING: Fifth trial, "Agreed tags, sampled"] |
| `two_readers_agree`, tag-v5 | not yet | **not sampled.** A proxy only: of the tags the calibration had ruled on that tag-v5's taggers now agree on, 14 had been ruled wrong and 119 right (14 of 133, 10%, derived; 95% interval 6–17%). These are tags one tagger gave under tag-v3, not a random sample | 133 | 17 Nov | dev, calibration | 31B, Qwen | tag-v5, `actors/v2` | [TAGGING: Sixth trial] |
| `one_reader` (held) | not yet | **84 of 148 right as given (57%; 95% interval 49–64%)**, 9 more after a correction, 55 wrong; actor types counted apart (section F) | 148 | 12 Nov | dev, calibration | 31B, Qwen; three blind Claude reviewers | tag-v3, `tags/v2`, review-v3 | [TAGGING: Calibration review] |
| `readers_disagree` (opposite modes) | not yet | in 11 of 12 disputes the label fitted and one mode was right; in 1, neither | 12 | 12 Nov | dev, calibration | as above | as above | [TAGGING: Calibration review, "The other kinds"] |
| `single_reading` | not yet | **not measured** | | | | | | |
| `confirmed` by review | not yet | **not measured** against the researcher | | | | | | |

Also measured:

- tag-v4's proxy, as for tag-v5: 16 of 139 newly agreed tags had been
  ruled wrong, "about 1 in 9" [TAGGING: Fifth trial, "What it means"].
- The tag review trial: 12 of 23 held one-tagger tags right
  [TAGGING: Review trial on tag packets (12 November 2026)].
- **Could a model's yes replace review?** On 206 one-tagger, disputed and
  flagged items (base rate 57% right), a "yes" was right 79% of the time
  (Qwen 3.6 27B) and 74% (12B); a "no" 55% and 54%. Not enough
  [TAGGING: Could a model's confirmation replace review?].
- **Dev expectations, tag-v5:** 38 of 52 pass on what both agree; each
  tagger alone 44 and 41 [TAGGING: Sixth trial].

## F. Actor types

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | tag-v4: **0 of 10 wrong**; tag-v3: **3 of 10 wrong**. tag-v5 not sampled | 10 + 10 | 17 Nov | dev, blind sample | 31B, Qwen; Claude reviewers | tag-v4 / tag-v3, `actors/v2`, `tags/v2`, review-v3 | [TAGGING: Fifth trial, "Agreed tags, sampled"] |
| `one_reader` (held) | not yet | per actor tag: **200 of 437 ruled right** (46%, derived; 95% interval 41–50%); per speaker packet: 31B 4 of 6, Qwen 4 of 9 | 437 tags; 15 packets | 12 Nov rulings (437 counted 19 Nov) | dev, calibration | 31B, Qwen; Claude reviewers | tag-v3, `tags/v2`, review-v3 | [TAGGING: Actor types: one yes/no question with Gemma 4 12B (19 November 2026); TAGGING: Calibration review] |
| `readers_disagree` | not yet | does not occur: actor types have no mode (0 disputes in every trial) | | | | | | [TAGGING: trial tables] |
| `single_reading` | not yet | **not measured** | | | | | | |
| rejected by rule (`actors/v2`) | not yet | **0 of 222 rejections wrong** (95% upper bound 1.7%; rule of three 1.4%): 155 were types the calibration had ruled wrong, none ruled right, and every other rejection was read and is about someone else | 222 | 17 Nov | dev (tag-v3 trial copy) | rule, no model | `actors/v2` | [TAGGING: Actor rules measured (17 November 2026)] |
| spread by rule (`tags/v2`) | not yet | **not measured** separately. Known to spread one tagger's mistakes: Qwen gave Mike Davidson three organisation types, then held on each of his 144 statements | | 12 Nov | dev | Qwen | tag-v2, `tags/v2` | [TAGGING: Second trial: prompt tag-v2 on dev (12 November 2026)] |
| `confirmed` by review | not yet | **not measured** against the researcher | | | | | | |

Also measured:

- Agreement per speaker and type: 63% with tag-v5 and `actors/v2`
  [TAGGING: Sixth trial]; the runbook wants 80% [ORCHESTRATION: S5, step
  5].
- The review trial confirmed 1 of 6 one-tagger actor packets [TAGGING:
  Review trial].
- `actors/v1` (not in use) dropped 115 types ruled right and 163 ruled
  wrong [TAGGING: Actor rules measured].
- A 12B yes/no on the 437 (a trial, not in the method): asked whether the
  text shows the type, a "yes" was right 88% and a "no" 90%; on the 282
  left after `actors/v2`, 89% and 73% [TAGGING: Actor types: one yes/no
  question].

## G. Clusters

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | tag-v4: **2 of 10 wrong**; tag-v3: **1 of 10**. tag-v5 not sampled (it changed the Policy-Resistance line, where tag-v4's errors were) | 10 + 10 | 17 Nov | dev, blind sample | 31B, Qwen; Claude reviewers | tag-v4 / tag-v3, review-v3 | [TAGGING: Fifth trial, "Agreed tags, sampled"; TAGGING: Sixth trial] |
| `one_reader` (held) | not yet | 31B: **16 of 29 right** (5 more after a relabel); Qwen: **32 of 49** (1 more after a mode change) | 78 | 12 Nov | dev, calibration | as above | tag-v3, review-v3 | [TAGGING: Calibration review] |
| `readers_disagree` | not yet | within the 12 disputes of section E | | | | | | |
| `single_reading` | not yet | **not measured** | | | | | | |
| checker | not yet | clusters are not checked since 16 Nov: when they were, the checker's flags on agreed clusters were false alarms 10 times in 12 | 12 | 12 Nov | dev, calibration | 12B | check-v2 | [TAGGING: Calibration review; code: archive/check.py] |

Also measured: Policy-Resistance "describes" on statements for a ban was
wrong all 3 times in the review trial [TAGGING: Review trial]; the 12B
with check-v2 accepted 68% of agreed clusters and rejected 93% of decoys
[TAGGING: Checker trial]; agreement 30% with tag-v5 [TAGGING: Sixth
trial], wanted 45% [ORCHESTRATION: S5, step 5].

## H. Practices

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | tag-v4: **0 of 9 wrong**; tag-v3: **1 of 10**. tag-v5 not sampled | 9 + 10 | 17 Nov | dev, blind sample | 31B, Qwen; Claude reviewers | tag-v4 / tag-v3, review-v3 | [TAGGING: Fifth trial, "Agreed tags, sampled"] |
| `one_reader` (held) | not yet | 31B: **4 of 15 right** (2 more after a correction); Qwen: **6 of 11** (1 more after a relabel) | 26 | 12 Nov | dev, calibration | as above | tag-v3, review-v3 | [TAGGING: Calibration review] |
| `readers_disagree` | not yet | within the 12 disputes of section E | | | | | | |
| `single_reading` | not yet | **not measured** | | | | | | |
| checker `fail` / `uncertain` (agreed "uses") | not yet | of 4 flags in the calibration, 2 were right (both a wrong label) | 4 | 12 Nov | dev, calibration | 12B | check-v2 | [TAGGING: Calibration review] |
| checker `pass` | not yet | **not measured** as rightness. Acceptance: 17 of 22 agreed practices | 22 | 12 Nov | dev | 12B | check-v2 on tag-v3 | [TAGGING: Checker trial] |

Also measured: with tag-v5 the checker flagged 4 of 28 items (practices
and excerpts together); whether the flags were right was not reported
[TAGGING: Sixth trial]. Agreement 50% with tag-v5 [TAGGING: Sixth
trial], wanted 55% [ORCHESTRATION: S5, step 5].

## I. Functions

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | tag-v4: **2 of 10 wrong**; tag-v3: **0 of 10**. tag-v5 not sampled (it changed the function lines) | 10 + 10 | 17 Nov | dev, blind sample | 31B, Qwen; Claude reviewers | tag-v4 / tag-v3, review-v3 | [TAGGING: Fifth trial, "Agreed tags, sampled"; TAGGING: Sixth trial] |
| `one_reader` (held) | not yet | 31B: **12 of 15 right**; Qwen: **11 of 26** | 41 | 12 Nov | dev, calibration | as above | tag-v3, review-v3 | [TAGGING: Calibration review] |
| `readers_disagree` | not yet | within the 12 disputes of section E | | | | | | |
| `single_reading` | not yet | **not measured** | | | | | | |

Functions are not checked. Agreement 32% with tag-v5 [TAGGING: Sixth
trial], wanted 35% [ORCHESTRATION: S5, step 5].

## J. Terms

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` (own word or at a distance) | not yet | tag-v4: **0 of 10 wrong**; tag-v3: **0 of 10**. tag-v5 not sampled; its term lines are tag-v3's | 10 + 10 | 17 Nov | dev, blind sample | 31B, Qwen; Claude reviewers | tag-v4 / tag-v3, `terms/v1`, review-v3 | [TAGGING: Fifth trial, "Agreed tags, sampled"; TAGGING: Sixth trial] |
| `one_reader` (held, endorsing statements) | not yet | **3 of 3 right** (Qwen alone) | 3 | 12 Nov | dev, calibration | Qwen | tag-v3, review-v3 | [TAGGING: Calibration review] |
| `readers_disagree` on endorsing statements | not yet | **not measured.** tag-v5 leaves 6 such disputes on dev (Ex-Gay, SSA: one tagger "uses", the other "describes") | 6 | 17 Nov | dev | 31B, Qwen | tag-v5 | [TAGGING: Sixth trial] |
| use set by stance (`terms/v1`, statements that do not endorse) | not yet | **not measured** directly. The use follows the statement's stance, so its error is the stance error of section C (8 of 8 wrong in the stance-check subset) | | | | | `terms/v1` | [TAGGING: What is tagged] |
| `single_reading` | not yet | **not measured** | | | | | | |

Also measured: the taggers agree 90% on own word against at a distance
on dev [TAGGING: What is tagged], the tag-v3 figure [TAGGING: Third
trial]; 92% of term tags agreed with tag-v5
[TAGGING: Sixth trial]. On the tag-v3 dev results, of 384 agreed term
tags, 30 count as "uses" and 354 as "describes" [TAGGING: What is
tagged]. Of 42 term packets under tag-v3, 35 were settled by the stance
and left the queue [TAGGING: Changes after the review trial (12
November)].

## K. Excerpts

| Level | Reference: Sérgio | Second opinion: best measured | n | Date | Set | Models; judge | Versions | Source |
|---|---|---|---|---|---|---|---|---|
| `two_readers_agree` | not yet | **not measured**: no sample of agreed excerpts was ever drawn (the agreed-tag samples held tags only). The 12B accepted 10 of 11 agreed excerpts, which is acceptance, not rightness | 11 | 12 Nov | dev | 12B | check-v2 on tag-v3 | [TAGGING: Checker trial; TAGGING: Fifth trial] |
| `one_reader` (held) | not yet | **5 of 9 right** (1 more after a change of kind); new terms 6 of 7 | 9; 7 | 12 Nov | dev, calibration | 31B, Qwen; Claude reviewers | tag-v3, review-v3 | [TAGGING: Calibration review] |
| checker `fail` / `uncertain` | not yet | **not measured.** With tag-v4 the checker flagged 2 excerpts (and 2 practices) of 22 items | 22 | 17 Nov | dev | 12B | check-v2 | [TAGGING: Fifth trial] |
| `single_reading` | not yet | **not measured** | | | | | | |

Known failures on dev: Cohen's own story not kept as a testimony; a
class schedule kept but not the parts of a meeting; one tagger's
testimony stopping early [TAGGING: First trial; TAGGING: Second trial].
The tag test set holds 15 dev and 7 holdout excerpt expectations [file
count]. New terms leave the review queue for a lexicon list [TAGGING:
Built, not yet measured, D].

## L. Claims and metadata

| Record | Best measured | n | Date | Source |
|---|---|---|---|---|
| Claims (follow their usage) | **not measured** as a rate; 2 dev `claims_attributed` checks | 2 | | [file count] |
| Titles repaired from first pages | every ninth of 466 repairs checked: titles right and copied as printed; one wrong repair excluded | about 52 (derived) | 11 Nov | [TITLES: First run (11 November 2026)] |
| Authors | about 1% of names wrong on the trial copy (topic or section labels taken for people) | not given | 11 Nov | [AUTHORS: First run (11 November 2026)] |
| Publishers from prompt title-v1 | about a third of 344 were people, not publishers; sorted the same day | 344 | 11 Nov | [TITLES: Publishers read again (11 November 2026)] |

Metadata belongs here because it moves reading: a catalogue title made
the report a speaker 116 times, and a sample heading set as publisher made
both readers file one sample under another [MODELS: Prompt read-v5;
TESTSET: The two fixes, tested on dev (11 November 2026)].

## M. The reviewer and the researcher

| Measure | Result | n | Date | Source |
|---|---|---|---|---|
| Reviewer error against the researcher | **not measured**: the weekly sample has not started | | | [ORCHESTRATION: 5, Gates and dates, G3] |
| Reviewer confidence | first trial 43 high, 17 medium, 1 low; calibration 87 of 150 medium, none low | 61; 150 | 10 and 12 Nov | [REVIEW: First trial; TAGGING: Calibration review] |
| Reviewer consistency | one agreed tag was ruled wrong under tag-v3 and right under tag-v4 by one reviewer, right under both by another (reviewers apply the prompt the packet names) | 1 | 17 Nov | [TAGGING: Fifth trial, "Agreed tags, sampled"] |
| `researcher_verified` records | **none** | | | |
| Each second opinion's agreement with the reference (Claude reviewer, Claude as reader, GPT-6.2) | **not measured**: needs items ruled both by Sérgio and by the model judge (proposed: an expert set per version) | | | [VALIDATION.md, section 8 (b)] |
| Sérgio's agreement with himself, months apart (the ceiling) | **not measured** (proposed: re-ruling 10–20 items after a few months) | | | [VALIDATION.md, section 8 (c)] |

## N. Whole-method scores on the test set, for comparison

The expectations were drafted by Claude agents and reviewed [TESTSET:
top]; for the tag expectations Sérgio's review is still open (D19)
[ORCHESTRATION: 7, D19]. Under the reference rule they count as the
expert's yardstick only where he has reviewed them.

Reading (automatic checks of 74, judged of 14, holdout of 24 [file count; TESTSET: Holdout result]; failures):

| Reading | Dev automatic | Dev judged | Holdout | Date | Source |
|---|---:|---:|---:|---|---|
| read-v3, 31B alone | 7 | 6 | – | 10 Nov | [MODELS: Two readers with prompt read-v4] |
| read-v3, Qwen alone | 6 | 6 | – | 10 Nov | as above |
| read-v4, 31B alone, with the rules | 4 | 3 or 4 (see O.2) | 7 | 10–11 Nov | [MODELS: Prompt read-v5...; MODELS: Claude as a test reader; TESTSET: Holdout result] |
| read-v4, Qwen alone, with the rules | 7 | 3 | 6 | 10–11 Nov | as above |
| read-v4, both, reconciled | 5 | 3 | – | 10 Nov | [MODELS: Two readers with prompt read-v4] |
| read-v4, both, held relations and `relations/v1` | 3 | 2 | 9 | 10–11 Nov | [MODELS: Prompt read-v5...; TESTSET: Holdout result] |
| read-v4, both, after the first review trial | 2 | – | – | 10 Nov | [MODELS: Review of disputed and held records (10 November)] |
| read-v4, both, in the archive after the author and title fixes | 4 | 2 of 8 re-read | – | 11 Nov | [TESTSET: In the archive...] |
| read-v5, both, with the rules | 5 | 2 | – | 11 Nov | [MODELS: Prompt read-v5...] |
| read-v6, both, with the rules | 7 (6 without `fr-p42-no-authorship`) | not run | – | 11 Nov | [MODELS: Prompt read-v6 (11 November)] |
| Claude alone (read-v4), with the rules | 3 | 0 | – | 11 Nov | [MODELS: Claude as a test reader] |
| gpt-oss:20b alone (read-v4), with the rules | 36 | not run | – | 11 Nov | [MODELS: Other open models tried as readers] |

Tagging (dev, 52 expectations [file count]; passes on what both taggers
agree; each tagger alone):

| Prompt | Agreed view | 31B alone | Qwen alone | Source |
|---|---:|---:|---:|---|
| tag-v1 | 29 of 33 scored | 31 of 33 | 32 of 33 | [TAGGING: First trial: prompt tag-v1 on dev (12 November 2026)] |
| tag-v2 with `tags/v2` | 38 | 42 | 43 | [TAGGING: Third trial: prompt tag-v3 on dev (12 November 2026)] |
| tag-v3 | 37 | 43 | 43 | as above |
| tag-v3 after the review-trial changes | 38 | – | – | [TAGGING: Changes after the review trial] |
| tag-v3 with `actors/v2` | 38 | 43 | 43 | [TAGGING: Actor rules measured] |
| tag-v4 with `actors/v2` | 36 | 42 | 41 | [TAGGING: Fifth trial] |
| tag-v5 with `actors/v2` | 38 | 44 | 41 | [TAGGING: Sixth trial] |

No reading of the reading holdout of 12 November and no tagging of the
tag holdout has been scored [VALIDATION.md, section 1].

## O. Where the docs differ

Not settled here; listed so that the article does not choose silently.

1. **How big the reading dev set is.** "All 16 dev entries" [MODELS: Full
   dev set, including the long sources] are 15 entries in the file, one of
   them holding two copies of one video, so 16 sources [file count;
   TESTSET: The entries]. The tagging trials count sources ("15 dev
   sources", "18 dev sources that have statements") and later "the 19 dev
   entries" [TAGGING: First trial; Second trial; Fifth trial].
2. **The 31B's judged failures with read-v4.** 3 in the 10 November
   judging [MODELS: Two readers with prompt read-v4; the read-v5 table,
   marked \*], 4 in the 11 November judging, where it was judged with
   Claude [MODELS: Claude as a test reader]. So its whole-dev count is 7 in
   one place and 8 in others [TESTSET: Holdout result; ACCOUNTABILITY: 26].
3. **The relation rules against 42 rulings.** The outcomes listed add to
   41 [REVIEW: Rules before the queue]; ACCOUNTABILITY gives "the same
   result in 32 of 42" and "left 4 to the queue" [ACCOUNTABILITY: 17].
4. **One-tagger actor types, in three units.** Per speaker packet, 8 of 15
   right (53%, derived) [TAGGING: Calibration review]; per tag, 200 of 437
   (46%, derived) [TAGGING: Actor types: one yes/no question]; the runbook
   counts 237 actor types ruled wrong [ORCHESTRATION: S5, step 5]. Not
   contradictory, but the rate depends on the unit.
5. **The calibration's other tags, in two units.** "84 of 148" (57%),
   headed "per statement", leaves actor types out [TAGGING: Calibration
   review]; the runbook's comparison counts 305 and 307 calibration tags
   ruled wrong, of which 237 are actor types [ORCHESTRATION: S5, step 5],
   a count produced by `scripts/tagging_report.py` in another unit.
6. **Whether Sérgio has reviewed the tag expectations.** "Reviewed by
   Sérgio" [TAGGING: Testing]; the file's note says "For Sérgio's review",
   and D19 is open [ORCHESTRATION: 7, D19].
7. **The test-set file's own label.** It says version `2026-11-10` and "20
   entries"; it holds 28 [file count; TESTSET: top].
8. **How many calibration stance errors.** 8 [TAGGING: Calibration review;
   MODELS: A narrow stance pass]; 6 "in the read-v5 copy"
   [ORCHESTRATION: 7, D1]. Different copies; each right for its own.
9. **How many tagging trials.** "Tried four times on dev"
   [ORCHESTRATION: 2, Stages; S5, State]; six by 17 November
   [TAGGING: Sixth trial]. The runbook's status lines were not updated.
10. **Who gives a side in the 117 statements the stance pass records but
    does not queue.** "Only Qwen" [MODELS: A narrow stance pass, "Built (19
    Nov, evening)"]; "only one model" [READING: The stance pass (after
    reading)]. The trial had counted 139 such statements from Qwen, on
    another copy [MODELS: A narrow stance pass, "A second model"].
11. **Whether the stance pass is built.** "Not yet built" [ORCHESTRATION:
    7, D1]; built on the evening of 19 November [READING: The stance pass
    (after reading); MODELS: A narrow stance pass, "Built (19 Nov,
    evening)"].
12. **How many stance checks on dev.** 90 in the trial's design [MODELS: A
    narrow stance pass, "What it means"]; 65 from the built pass, on a
    fresh copy that leaves out statements a reviewer had ruled on [MODELS:
    "Built (19 Nov, evening)"].

## P. The biggest gaps

Above all: **no figure in this baseline is ruled by the reference**, and
**recall has never been measured** (section R). Every rightness and error rate below and above is a second opinion from a
model reviewer or judge; Sérgio's weekly sample has not started, and his
consistency with himself, the ceiling for any judge, is unmeasured
(section M).

Then, confidence levels whose records are published, or would be, with no
measured error rate even as a second opinion, or one measured only on dev.
Every figure in this list is cited in the section it comes from above.

1. **`two_readers_agree` statements: speaker and stance.** Published
   without review; no error rate. Only test-set checks, a targeted stance
   subset (8 of 8 wrong) and a floor from the stance pass (about 2%;
   where two stance models agree against the readers, 45 of 45 right on
   Claude's reading). The stance pass, part of validation-v1 since 19
   November, sets 54 stances on dev and queues 65; neither group has been
   judged as built.
2. **`one_reader` statements.** Published, labelled; never measured.
3. **`two_readers_agree` relations.** Published; never sampled.
4. **tag-v5's agreed tags, the frozen version.** Not sampled. What exists
   is tag-v3 and tag-v4, ten per kind, on dev, and a biased proxy for
   tag-v5.
5. **Agreed excerpts.** Never sampled; only checker acceptance.
6. **Review rulings (`confirmed`).** No error rate against the researcher;
   no `researcher_verified` record exists.
7. **Rule decisions.** `relations/v1` was checked only against the
   rulings it was drawn from; `actors/v2` only on the tag-v3 dev copy;
   `tags/v2` and `terms/v1` not on their own.
8. **Everything is dev.** Apart from the 24 checks of the holdout of 10
   November, now seen, every rate is on dev. The 12 November holdout (18
   reading and 16 tag expectations [file count]) has never been run.
9. **`single_reading`, for every kind.** Never measured; few sources were
   in that state in any trial.
10. **Portuguese and Spanish.** No validation yet; the French report and
    one Portuguese reportage are the only non-English sources scored
    [TESTSET: The entries].
11. **Exact matches.** 151,271 term matches [ORCHESTRATION: 2, Stages];
    how often a match is the concept rather than the same words in another
    sense has not been measured.
12. **Recall, for every kind.** What the archive misses has never been
    measured; all the rates above are about what was found (section R).
13. **Corpus rates.** Only the agreed-tag samples were drawn at random,
    and only on dev; every other rate is from a targeted or in-sample set
    (section Q), so no rate in this baseline estimates the corpus.

## Q. Every proportion with its interval and sample kind

95% Wilson intervals, and for zero errors with n of about 30 or more the
rule-of-three bound (3/n), computed from the cited counts with
`archive/stats.py`. The
sample kinds are those proposed in `VALIDATION.md`, 9.2. All are second
opinions; all are dev unless marked.

| § | Figure | k of n | Share | 95% interval | Rule of three | Sample kind |
|---|---|---|---:|---|---|---|
| B | statement disputes where both readings were wrong | 9 of 26 | 35% | 19–54% | | targeted: test-set packets first, then queue order |
| B | failing expectations failed by both readers alike (read-v3) | 9 of 16 | 56% | 33–77% | | targeted: test set |
| C | stance-check statements with a wrong stance | 8 of 8 | 100% | 68–100% | | targeted: defined by the stance-check rule |
| C | stance pass right where it differs from the readers, on Claude's reading | 46 of 52 | 88% | 77–95% | | targeted: disagreements |
| C | the same, on GPT-6.2's judgement | 44 of 52 | 85% | 72–92% | | targeted: disagreements |
| C | 12B and Qwen agree against the readers, right on Claude's reading | 45 of 45 | 100% | 92–100% | at least 93% | targeted: disagreements |
| C | the same, GPT-6.2 sides with the pass | 43 of 45 | 96% | 85–99% | | targeted: disagreements |
| C | stance pass with registry note, right on Claude's reading | 48 of 58 | 83% | 71–90% | | targeted: disagreements |
| C | two 12B runs agree against the readers, right on Claude's reading | 39 of 43 | 91% | 78–96% | | targeted: disagreements |
| C | test-set stance expectations passed by the readers | 38 of 41 | 93% | 81–98% | | targeted: test set |
| C | calibration stance corrections got right: 12B; Qwen | 4 of 8; 7 of 8 | 50%; 88% | 22–78%; 53–98% | | targeted: calibration |
| C | GPT-6.2 agrees with Claude where it takes a side | 48 of 48 | 100% | 93–100% | disagreement at most 6% | targeted: disagreements |
| C | Qwen's own 83 flips, sample judged plausible | 20 of 20 | 100% | 84–100% | | sample; how it was drawn is not stated |
| C | read-v5 right on the calibration stance errors in its copy | 3 of 6 | 50% | 19–81% | | targeted: calibration |
| D | held one-reader relations confirmed as given; rejected | 11 of 28; 15 of 28 | 39%; 54% | 24–58%; 36–70% | | targeted: test-set packets first, then queue order |
| D | relation disputes where the 31B's reading was chosen | 6 of 7 | 86% | 49–97% | | as above |
| D | relation rules contradicting a reviewer's ruling | 0 of about 37 | 0% | 0–9% | at most 8% | in-sample: the rulings the rules came from |
| E | agreed tags wrong, tag-v4 with `actors/v2` | 4 of 49 | 8% | 3–19% | | random, 10 of each kind (kinds weighed equally) |
| E | agreed tags wrong, tag-v3 with `actors/v2` | 5 of 50 | 10% | 4–21% | | random, 10 of each kind |
| E | calibration tags now agreed that were ruled wrong: tag-v5; tag-v4 | 14 of 133; 16 of 139 | 10%; 12% | 6–17%; 7–18% | | targeted: one-tagger tags under tag-v3 |
| E | one-tagger tags right as given (actor types apart) | 84 of 148 | 57% | 49–64% | | targeted: chosen by kind and tagger |
| E | tag disputes where the label fitted and one mode was right | 11 of 12 | 92% | 65–98% | | targeted: calibration |
| E | held one-tagger tags right, review trial | 12 of 23 | 52% | 33–71% | | targeted: chosen by kind |
| F | agreed actor types wrong: tag-v4; tag-v3 | 0 of 10; 3 of 10 | 0%; 30% | 0–28%; 11–60% | | random within kind |
| F | one-tagger actor types right: per tag; per speaker packet | 200 of 437; 8 of 15 | 46%; 53% | 41–50%; 30–75% | | targeted: calibration |
| F | `actors/v2` rejections that were wrong | 0 of 222 | 0% | 0–2% | at most 1.4% | census of the rule's rejections on the tag-v3 dev copy |
| F | one-tagger actor packets confirmed, review trial | 1 of 6 | 17% | 3–56% | | targeted: chosen by kind |
| G | agreed clusters wrong: tag-v4; tag-v3 | 2 of 10; 1 of 10 | 20%; 10% | 6–51%; 2–40% | | random within kind |
| G | one-tagger clusters right: 31B; Qwen | 16 of 29; 32 of 49 | 55%; 65% | 38–72%; 51–77% | | targeted: calibration |
| G | checker flags on agreed clusters that were false alarms | 10 of 12 | 83% | 55–95% | | targeted: calibration |
| G | Policy-Resistance "describes" on statements for a ban, wrong | 3 of 3 | 100% | 44–100% | | targeted: review trial |
| H | agreed practices wrong: tag-v4; tag-v3 | 0 of 9; 1 of 10 | 0%; 10% | 0–30%; 2–40% | | random within kind |
| H | one-tagger practices right: 31B; Qwen | 4 of 15; 6 of 11 | 27%; 55% | 11–52%; 28–79% | | targeted: calibration |
| H | checker flags on practices that were right | 2 of 4 | 50% | 15–85% | | targeted: calibration |
| I | agreed functions wrong: tag-v4; tag-v3 | 2 of 10; 0 of 10 | 20%; 0% | 6–51%; 0–28% | | random within kind |
| I | one-tagger functions right: 31B; Qwen | 12 of 15; 11 of 26 | 80%; 42% | 55–93%; 26–61% | | targeted: calibration |
| J | agreed term tags wrong: tag-v4; tag-v3 | 0 of 10; 0 of 10 | 0% | 0–28% each | | random within kind |
| J | one-tagger terms on endorsing statements right | 3 of 3 | 100% | 44–100% | | targeted: calibration |
| K | one-tagger excerpts right; new terms right | 5 of 9; 6 of 7 | 56%; 86% | 27–81%; 49–97% | | targeted: calibration |
| L | first-page title repairs found wrong | 0 of about 52 | 0% | 0–7% | at most 6% | systematic: every ninth repair |
| N | reading holdout checks failed (both readers, reconciled) | 9 of 24 | 38% | 21–57% | | test-set checks, unseen at the time; checks, not records |

Given without an interval, because they count whole readings of the
chosen test-set sources (census) or because the cited section gives no n:
the located shares (98%, 99.7%, Claude's 2,250 of 2,250), the filled
shares, the agreement shares, the comparisons with Claude's reading (199
and 64 of 1,416), the 52 of 2,051 stance differences, the checker's yes
and no rates, and the 1% of wrong author names.

What this shows: with 10 items per kind, a kind with no errors may still
be wrong up to 28% of the time; the agreed-tag rates of tag-v3 and tag-v4
(10% and 8%) overlap almost entirely; and the narrowest intervals are on
the targeted sets, which say nothing about the corpus.

## R. Recall: what the archive misses

| Kind of record | Recall measured | Nearest evidence | Source |
|---|---|---|---|
| Statements (speaker, stance) | **not measured** | 834 of Claude's 2,250 statements had no counterpart in the 31B's reading (differences, not omissions ruled on); the test set's `usage` checks ask for a few expected statements | [MODELS: Claude as a test reader (11 November)]; [TESTSET: Kinds of expectation] |
| Relations | **not measured** | the readers proposed very different numbers on the French report: Qwen 94, the 31B 39 | [MODELS: Full dev set, including the long sources] |
| Tags of every kind | **not measured** | each tagger alone passes more dev expectations than their agreement does (tag-v5: 44 and 41 against 38); tag-v5 no longer gives 44 tags the calibration had ruled right | [TAGGING: Sixth trial] |
| Excerpts | **not measured** | one testimony not kept in the first two trials | [TAGGING: First trial; Second trial] |
| Passages with no quote | **not measured** | each run lists them; gap passes re-read passages of 400+ characters with no quote | [READING: Checks software makes] |
| Sources with no text | **not measured** | the 17 November English order left out 496 sources with no text to read; how many hold relevant material is unknown | [ORCHESTRATION: S3, State] |

A recall audit is proposed in `VALIDATION.md`, 9.1, and planned in pilot-v1
(`VALIDATION.md`, section 7; [ORCHESTRATION: S17]): blind passages with a
strict and a loose match, and capture recall per stratum. Its results go
in this section under validation-v1.
