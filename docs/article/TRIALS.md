# Trials, 9 to 19 November 2026

Every measurement of the method from the first model check to the writing
of validation-v1, in order. Each entry says what changed, on which set,
the key numbers, what was decided, and where the numbers come from
(citation form: `README.md`). Entries T01 to T36 were made **before
validation-v1**; later entries name the version in force.

Short names: **31B** Gemma 4 31B; **Qwen** Qwen 3.8 27B; **12B** Gemma 4
12B; **Claude** the review model. "Automatic", "judged" and "holdout" refer
to the reading test set: 74 automatic and 14 judged dev checks, 24 holdout
checks (`VALIDATION.md`, section 1). Within a day the order follows the
docs where they make it clear. The **Source** line of each entry covers every number in
that entry.

## 9 November

### T01. First model check

- **Changed:** nothing yet; the installed models were checked.
- **Set:** one invented two-speaker passage, no source text.
- **Numbers:** the 12B and the 31B each located 2 of 2 quotes and got 2 of
  2 speakers and stances right, in 7.4 s and 15.2 s.
- **Decided:** the 12B for bulk reading, the 31B for hard cases and audit
  (changed on 10 November, T03).
- **Source:** [MODELS: Roles; MODELS: Results].

## 10 November

### T02. The test set

- **Changed:** the Phase 3 test set written: 20 entries, 112 expectations,
  5 holdout; the time gate changed from 5 minutes per source to 15 s per
  1,000 characters.
- **Set:** the test set itself. Transfer-package cases plus expectations
  drafted by Claude agents from the stored text; anchors of at most 12
  words.
- **Numbers:** 15 dev entries with 88 expectations, 5 holdout with 24
  [file count, first 20 entries].
- **Decided:** holdout entries are scored but never shown to whoever tunes.
- **Source:** [PLAN: Pipeline, "Phase 3 test set as built"; TESTSET: top;
  TESTSET: The gate (from the plan)].

### T03. Reading baseline: four models, read-v3

- **Changed:** the reading model, among four candidates. Before this,
  prompts read-v1 and read-v2 had shown that a model given one open list
  per section stops early, and that more attribution rules made the 12B
  quote less (no numbers recorded); read-v3 asks for one list per passage.
- **Set:** the 12 short dev entries (13 sources, 69,351 characters), then
  all dev entries (16 sources, about 360,000 characters). Automatic checks
  only.
- **Numbers:** short dev, expectations failed: 12B 15, 31B 3, Qwen 3.6
  35B 11, Qwen 3.8 27B 2; all four 98% of quotes located and 97% of
  speakers filled. Full dev: 31B 7, Qwen 6; located quotes on the long
  sources 810 and 1,116.
- **Decided:** the 31B reads (Sérgio, 10 Nov); the two are "level within
  noise". Later the same day: two readers, the 31B and Qwen, each reading
  every source, with a budget of 15 s per 1,000 characters per reader
  (CLAUDE.md, 10 Nov).
- **Source:** [MODELS: Reading baseline (10 November 2026); MODELS: Full
  dev set, including the long sources; ACCOUNTABILITY: 2, 3, 4].

### T04. Blind judging of the judged checks

- **Changed:** the 14 judged dev expectations scored for the first time.
- **Set:** dev; one packet per judged expectation, the two readings
  labelled A/B at random, judged by a separate Claude agent without the
  key.
- **Numbers:** each model passes 8 of 14. Whole dev (88): 31B fails 13,
  Qwen 12. Of 16 failing expectations, 9 are failed by both in the same
  way; 4 by the 31B only (all omissions), 3 by Qwen only.
- **Decided:** the shared failures need prompt rules (read-v4) and
  Sérgio's sample; a second reader can fix only model-specific failures.
  Judging is blind from now on.
- **Source:** [MODELS: Judged expectations (blind A/B, 10 November);
  ACCOUNTABILITY: 5, 7].

### T05. Two readers with read-v4

- **Changed:** prompt read-v4 (rules for the shared hard cases); both
  readers on every dev source; `reconcile` compares them.
- **Set:** dev, all 88 checks; three readings judged blind and shuffled.
- **Numbers:** automatic failures: 31B 4, Qwen 7, both reconciled 5.
  Judged: 3 each. Whole dev: 7, 10, 8. Disagreements: 456 statements in
  228 pairs; 171 on speaker, 128 on stance, 19 relation pairs on type.
  Relations: 81 of 280 published proposed by both, 172 by Qwen alone, 27
  by the 31B alone; every failing relation in the combined reading (7
  records) was Qwen's alone. Time: 10.4 and 9.0 s per 1,000 characters.
  The first reconciliation compared the 31B with a replaced 12B reading;
  it was caught because 47% of statements showed as never reconciled, and
  undone with recorded undos.
- **Decided:** a relation only one reader proposed is held until reviewed
  (CLAUDE.md, 10 Nov).
- **Source:** [MODELS: Two readers with prompt read-v4 (10 November,
  evening); ACCOUNTABILITY: 9–12].

### T06. First review trial

- **Changed:** a Claude Code session works the review queue, blind to the
  models and the test set, with prompt review-v1.
- **Set:** 61 of 446 dev packets: the 31 touching a test-set expectation
  and the next 30; on a copy.
- **Numbers:** 26 statement disputes: the 31B's reading 10, Qwen's 7,
  both wrong 9. 7 relation disputes: the 31B's 6, to the researcher 1. 28
  held relations: confirmed 11, corrected 2, rejected 15. Where a reading
  was chosen, each model 17 times. Automatic failures 3 → 2. Confidence: 43
  high, 17 medium, 1 low. 11 minutes.
- **Decided:** Sérgio adopted the reviewer's seven rules (10 Nov); prompt
  review-v2 with the trial's fixes.
- **Source:** [REVIEW: First trial (10 November 2026, dev split, prompt
  review-v1); MODELS: Review of disputed and held records (10 November);
  ACCOUNTABILITY: 13–16].

### T07. The relation rules and reconcile v3

- **Changed:** `relations/v1` (software rules for relations) and
  `reconcile/v3` (role labels, two names of one entity, hosting site as
  intermediary).
- **Set:** the read-v4 dev readings and the trial's rulings.
- **Numbers:** against 42 relation records ruled on: same outcome 26, same
  result by another route 6, better 4, the lawyer's packet decided by the
  rule, left to the queue 4; never contradicted a ruling. Queue 446 → 368
  packets; relation packets 218 → 150; consequential 98 → 39; statement
  disputes 228 → 218; held relations 199 → 139; automatic failures stay 3.
  A second `reconcile` brought back folded copies: fixed so that a rerun
  decides nothing new. The scorer was fixed to find relations through any
  located quote; the combined figure of 5 (before holding) held.
- **Decided:** the rules run after every `reconcile`.
- **Source:** [REVIEW: Rules before the queue; MODELS: Review of disputed
  and held records; ACCOUNTABILITY: 17–19].

## 11 November

### T08. read-v5 and the ban field

- **Changed:** prompt read-v5 (the seven rules; each statement's position
  on a ban, from which software sets the stance: rule `ban/v1`, then
  `ban/v2`).
- **Set:** dev, on a copy; four readings per judged packet, two blind
  judges with seven packets each.
- **Numbers:** both reconciled: automatic 5 (read-v4 with the rules: 3),
  judged 2 (2). 31B alone 5 and 4; Qwen alone 7 and 3. The ban field set
  the stance in 37 of the 31B's statements and 200 of Qwen's; Qwen had
  given ban-directed stances 98 times (57 + 41). Stance-only disputes 57 →
  31 pairs. The catalogue title "r4501" became a speaker 116 times (85 of
  262 disputed pairs). Queue 368 → 505 packets. Time 12.3 and 10.6 s per
  1,000 characters.
- **Decided:** read-v4 stays the default; `ban/v2` keeps describes and
  reports as the reader gave them.
- **Source:** [MODELS: Prompt read-v5 and the relation rules (11
  November); READING: What it returns; ACCOUNTABILITY: 20–22].

### T09. read-v6

- **Changed:** four clarifications added to read-v5.
- **Set:** dev, automatic checks only.
- **Numbers:** both reconciled 7, 31B 8, Qwen 7 (6, 7, 6 without
  `fr-p42-no-authorship`). Disputed pairs: read-v4 218, read-v5 262,
  read-v6 198 ("r4501" still 78 of them). Queue 479, of which 33
  consequential relations. None of the four clarifications fixed its case.
- **Decided:** not adopted; read-v4 stays. Next: repair source titles,
  speaker lists for unlabelled recordings, settle the amendment
  expectation.
- **Source:** [MODELS: Prompt read-v6 (11 November); ACCOUNTABILITY: 25].

### T10. Claude as a test reader

- **Changed:** six Claude Code agents read dev with read-v4, blind;
  replayed through the reading code as role `trial_claude`; not stored in
  the archive.
- **Set:** dev, 73 sections; Claude and the 31B judged together by one
  blind judge.
- **Numbers:** failures, automatic / judged / total: Claude 3 / 0 / 3, 31B
  4 / 4 / 8, Qwen 7 / 3 / 10. All 2,250 of Claude's quotes located; the
  31B recorded 1,354 statements, Qwen 1,691. On shared quotes the speaker
  differs from the 31B's in 199 of 1,416, the stance is opposite in 64;
  against Qwen 276 and 172. About 1.26 million tokens.
- **Decided:** Claude is a reference, not a reader of record; its two
  disagreements with the test set go to Sérgio (D7).
- **Source:** [MODELS: Claude as a test reader (11 November);
  ACCOUNTABILITY: 26].

### T11. Other open models

- **Changed:** gpt-oss:20b tried as a reader; Bonsai 2 27B could not be
  installed on the running Ollama server.
- **Set:** dev, automatic checks.
- **Numbers:** gpt-oss:20b failed 36 of 74, with 199 located statements
  and 77.9% of speakers filled; at low reasoning 63 of 88 sections came
  back empty.
- **Decided:** not a candidate; removed from the Mac Studio.
- **Source:** [MODELS: Other open models tried as readers (11 November)].

### T12. The holdout of 10 November

- **Changed:** nothing; the chosen method (read-v4, both readers,
  reconcile, the rules) read the five holdout entries once.
- **Set:** reading holdout, 24 checks, about 104,000 characters; the
  judged check went to a blind judge.
- **Numbers:** failed: both reconciled 9, 31B alone 7, Qwen alone 6
  (dev: 5, 8, 10 of 88). Quotes located 99.7%, speakers filled 95%,
  stances 100%. 254 disputed statements (about 100 a journal against its
  authors, about 40 an author against the publisher) and 60 held
  relations. Two causes outside the models: merged copies not read (22
  merged sources, 8 with text the keeper lacks) and no author in the
  header.
- **Decided:** gate not passed. Two fixes: merged copies are read with
  their keeper; readers are told the author. This holdout now counts as
  seen; the next gate needs new unseen entries.
- **Source:** [TESTSET: Holdout result (11 November 2026); MODELS:
  Holdout (11 November); ACCOUNTABILITY: 27].

### T13. Titles, publishers and authors

- **Changed:** poor source titles repaired (page code, then the 12B on
  first pages); publishers read again; authors set (`docs/AUTHORS.md`).
- **Set:** the whole archive, on a copy first.
- **Numbers:** of 1,191 poor titles, 556 repaired; every ninth first-page
  repair was checked and found right; one wrong repair excluded. Of 344
  publishers prompt title-v1 set, about a third were people; sorted the
  same day. Authors: about 1% of names wrong on the copy.
- **Decided:** run in the archive, after a backup.
- **Source:** [TITLES: First run (11 November 2026); TITLES: Publishers
  read again (11 November 2026); AUTHORS: First run (11 November 2026)].

### T14. The two fixes, on dev

- **Changed:** authors in the header and repaired titles (on a copy,
  indistinguishable here); five dev sources re-read. Two expectations
  widened to accept the named author.
- **Set:** dev; the eight judged checks on the re-read sources to a blind
  judge, old and new shuffled.
- **Numbers:** automatic failures: both 3 → 3, 31B 4 → 3, Qwen 7 → 7.
  Judged: 7 ruled the same for both (5 pass, 2 fail); 1 regressed, caused
  by a sample heading set as publisher.
- **Decided:** publishers sorted (T13).
- **Source:** [TESTSET: The two fixes, tested on dev (11 November 2026);
  AUTHORS: Effect on the dev set].

### T15. In the archive, after the publishers were sorted

- **Changed:** nine already-read sources (five dev, four holdout) re-read
  in the archive with authors and sorted publishers.
- **Set:** dev for scores; dev and seen holdout for dispute counts.
- **Numbers:** automatic failures: both 4, 31B 3, Qwen 7. Judged (new blind
  judge, three readings): before the fixes 6 pass 2 fail, on the copy 4 and
  4, in the archive 6 and 2. Disputed statements 450 → 378; 78 of the 378
  differ only in author against outlet.
- **Decided:** an own-voice rule in reconcile proposed, for Sérgio (D6).
  The counts measure the queue, not the gate.
- **Source:** [TESTSET: In the archive, after the publishers were sorted
  (11 November 2026); ACCOUNTABILITY: 28].

## 12 November

### T16. Tag and excerpt expectations

- **Changed:** 34 tag and excerpt expectations drafted for 13 dev entries
  before any tagging; eight entries added (four dev, four holdout) for the
  missing excerpt kinds.
- **Set:** the tag test set, 52 dev and 16 holdout expectations [file
  count].
- **Numbers:** seven questions raised; Sérgio settled six the same day.
  Three holdout term expectations were seen by Claude by mistake.
- **Decided (Sérgio, 12 Nov):** option B for terms; the seven clusters
  instead of the 44 tactics; up to two actor types; all functions defined;
  conversion script against course structure; the new entries. Harm is
  not tagged (CLAUDE.md, 11–12 Nov).
- **Source:** [TAGGING: Questions from writing the dev expectations (12
  November 2026); TAGGING: Decisions (12 November 2026); TESTSET: The
  entries].

### T17. First tagging trial, tag-v1

- **Changed:** the two taggers (the reading pair) with tag-v1: 44 tactics,
  one actor type per statement.
- **Set:** 15 dev sources, 1,845 statements; 33 of 52 expectations
  scorable.
- **Numbers:** agreed (both / mode disputed / one only): actor 475 / 0 /
  616; term 188 / 199 / 13; tactic 105 / 3 / 282; practice 64 / 3 / 104;
  function 5 / 0 / 67. Expectations passed: agreed 29, 31B alone 31, Qwen
  alone 32. Time 8.3 and 6.0 s per 1,000 characters.
- **Decided:** carried into the questions of T16.
- **Source:** [TAGGING: First trial: prompt tag-v1 on dev (12 November
  2026)].

### T18. Second trial, tag-v2, and the speaker rule

- **Changed:** tag-v2 with Sérgio's answers (clusters, two actor types,
  defined functions); then `tags/v2`: a stated role applies to all of the
  speaker's statements in the source.
- **Set:** 18 dev sources with statements, 2,051 statements.
- **Numbers:** share agreed v1 → v2: actor 44% → 46%, term 47% → 94%,
  cluster (tactic) 27% → 26%, practice 37% → 24%, function 7% → 32%.
  Expectations agreed: 25 of 33 and 12 of 18. With `tags/v2`: agreed actor
  types per statement 456 → 1,738; per speaker and type 79 both, 9 31B
  only, 50 Qwen only.
- **Decided:** `tags/v2` in use.
- **Source:** [TAGGING: Second trial: prompt tag-v2 on dev (12 November
  2026)].

### T19. Third trial, tag-v3

- **Changed:** wording only: actor types once per speaker; quoted terms are
  "describes"; practices need what is done; clusters are arguments for
  change efforts or against a ban.
- **Set:** the same 18 sources.
- **Numbers:** share agreed v2 → v3: actor (per speaker) 57% → 60%, term
  92% → 90%, cluster 27% → 30%, practice 25% → 43%, function 34% → 23%.
  Expectations: agreed 37, each alone 43 (v2 with the rule: 38, 42, 43).
  About 580 tags from one tagger only. The same section asked again gave a
  different answer: temperature 0 does not make replies repeatable.
- **Decided:** tag-v3 the default prompt.
- **Source:** [TAGGING: Third trial: prompt tag-v3 on dev (12 November
  2026)].

### T20. Checker trial

- **Changed:** a third model asks one yes/no question of agreed and
  one-tagger items, with decoy labels; two prompts (check-v1, check-v2),
  two candidates.
- **Set:** 364 questions per checker on the tag-v3 dev results.
- **Numbers:** decoys rejected: check-v1 96% (Qwen 3.6 35B), 98% (12B);
  check-v2 88%, 93%. Agreed clusters accepted: 52%, 53%; 79%, 68%. Agreed
  excerpts accepted (of 11): 2, 6; 9, 10. One-tagger clusters accepted:
  31%, 34%; 63%, 38%. Agreement with Claude's reading of 14 hard cases: 6,
  6; 9, 10.
- **Decided:** the 12B with check-v2 proposed as checker (D3, open). What
  one tagger alone gives is reviewed one by one (Sérgio, 12 Nov).
- **Source:** [TAGGING: Checker trial on dev (12 November 2026)].

### T21. Review trial on tag packets

- **Changed:** a fresh blind Claude Code session, review-v3, on tag and
  excerpt packets.
- **Set:** 34 dev packets chosen by kind.
- **Numbers:** confirmed / rejected: one-tagger actor types 1 / 5, other
  one-tagger tags 11 / 6, disputes 2 / 1, checker-flagged tags 3 / 0,
  one-tagger excerpts and new terms 3 / 2. Held one-tagger tags right 12 of
  23. Policy-Resistance "describes" on statements for a ban wrong 3 of 3.
- **Decided:** four proposals for Sérgio, none adopted then.
- **Source:** [TAGGING: Review trial on tag packets (12 November 2026)].

### T22. Changes to the queue; the checker with reasoning

- **Changed:** terms the stance settles leave the queue; held tags grouped
  per speaker, label and mode; reviewers may correct the label; stance
  checks. Separately, Qwen 3.6 35B allowed to reason as checker.
- **Set:** the dev queue.
- **Numbers:** of 42 term packets, 35 settled by the stance; dev queue
  759 → 476 tag packets; dev expectations 37 → 38 of 52. The reasoning
  checker was stopped after 63 of 143 items at about 22 s a question
  (accepted 51; 8 of 10 hard cases as Claude read them).
- **Decided:** the queue changes made; the 12B with check-v2 stays the
  proposal.
- **Source:** [TAGGING: Changes after the review trial (12 November)].

### T23. Calibration review

- **Changed:** a larger blind review to measure how often one tagger is
  right.
- **Set:** 150 dev packets (638 statements' tags), three blind Claude
  Code sessions, review-v3.
- **Numbers:** one-tagger tags right, 31B / Qwen: clusters 16 of 29 / 32
  of 49; functions 12 of 15 / 11 of 26; practices 4 of 15 / 6 of 11; actor
  type packets 4 of 6 / 4 of 9; terms – / 3 of 3. In all 84 of 148 right as
  given (57%), 9 after correction. Excerpts 5 of 9; new terms 6 of 7.
  Stance checks: 8 of 8 found a wrong stance. Checker flags on agreed
  clusters: false alarms 10 of 12; on practices 2 of 4 right. Disputes: 11
  of 12 had a right mode. 87 of 150 rulings medium confidence.
- **Decided:** review of one-tagger items is worth it either way; the
  checker to stop asking about clusters (built 16 Nov, item C).
- **Source:** [TAGGING: Calibration review (12 November 2026)].

### T24. Could a model's yes replace review?

- **Changed:** one yes/no question (check-v3) to a model that does not tag
  and to a small one.
- **Set:** the 206 items the calibration ruled on.
- **Numbers:** a "yes" right 79% (Qwen 3.6 27B) and 74% (12B); a "no" 55%
  and 54%; base rate 57%. 13 and 5½ minutes.
- **Decided:** a model's confirmation cannot replace review; at most it can
  order the queue.
- **Source:** [TAGGING: Could a model's confirmation replace review?].

### T25. The 12B as a tagger

- **Changed:** the 12B tagged dev with tag-v3.
- **Set:** the 18 dev sources.
- **Numbers:** 4.9 s per 1,000 characters; 32 of 52 expectations (the
  31B 43); agreement with the 31B: clusters 11%, practices 13%, functions
  5%, terms 49%.
- **Decided:** not a tagger.
- **Source:** [TAGGING: Gemma 4 12B as a tagger (12 November)].

## 16 November

### T26. Review of the project, and the tagging-v4 build (not a trial)

- **Changed:** a cloud session reviewed the project from the repository and
  built, with unit tests only, the actor rules, prompt tag-v4, the checker
  on practices and excerpts only, the lexicon-candidate list, the
  agreed-tag sample and a measurement script (16–17 Nov).
- **Numbers:** none measured. The review listed agreed tags without an
  error rate and a weak holdout among its findings.
- **Source:** [ORCHESTRATION: 3, findings 9 and 11; TAGGING: Built, not
  yet measured (16–17 November 2026)].

## 17 November

### T27. The actor rules

- **Changed:** `actors/v1`, then `actors/v2`, on stored tags (no model).
- **Set:** a copy of the tag-v3 dev trial, against the calibration
  rulings.
- **Numbers:** `actors/v1`: 1,438 rejections (1,178 from the name-only
  rule); dropped 115 types ruled right and 163 ruled wrong; agreement per
  speaker 60% → 58%. `actors/v2`: 222 rejections; 0 ruled right dropped,
  155 ruled wrong dropped, the rest all about someone else; agreement per
  tag 55% → 59%, per speaker 60%; statements in held-tag packets 1,812 →
  1,628; dev expectations unchanged (38; 43, 43). The Registry rule never
  fired.
- **Decided:** proposal to adopt `actors/v2` alone (D4); tag-v4 changed
  before any run (the name alone allowed only for a member in a
  parliament's own debate).
- **Source:** [TAGGING: Actor rules measured (17 November 2026);
  ORCHESTRATION: S5, step 1].

### T28. Fifth trial, tag-v4

- **Changed:** prompt tag-v4 with `actors/v2` before the comparison, then
  the checker.
- **Set:** the 19 dev entries, on a copy of the tag-v3 trial.
- **Numbers:** tag-v3 with the rules → tag-v4 with the rules: actor types
  per speaker 60% → 63%; clusters 30% → 31%; practices 43% → 40%;
  functions 23% → 33%; terms 90% → 84%; expectations 38; 43, 43 → 36; 42,
  41; tag packets 403 → 347. Calibration: 123 tags ruled right now agreed,
  43 lost; 16 ruled wrong now agreed. Checker: 4 flags on 22 items.
- **Decided:** measure the agreed-tag error rate before deciding.
- **Source:** [TAGGING: Fifth trial: tag-v4 with the actor rules (17
  November 2026)].

### T29. Agreed tags, sampled blind

- **Changed:** the first measurement of what is published without review.
- **Set:** 50 random agreed tags from each of the tag-v3 and tag-v4 copies
  (10 per kind), shuffled, three blind Claude reviewers.
- **Numbers:** wrong: tag-v3 5 of 50 (actor types 3, clusters 1,
  practices 1); tag-v4 4 of 49 (clusters 2, functions 2), 1 to the
  researcher. Terms 0 in both.
- **Decided:** no real difference; take tag-v4's direction as tag-v5.
- **Source:** [TAGGING: Fifth trial, "Agreed tags, sampled (S5 step 4, 17
  November)"].

### T30. Sixth trial, tag-v5

- **Changed:** tag-v4 with tag-v3's term lines, Policy-Resistance only
  against a named ban or restriction, functions only about sexuality or
  gender.
- **Set:** the same copy and entries.
- **Numbers:** actor types per speaker 63%; clusters 30%; practices 50%;
  functions 32%; terms 92% (6 disputes on endorsing statements);
  expectations 38; 44, 41; tag packets 331. Calibration: 119 ruled right
  now agreed, 44 lost; 14 ruled wrong now agreed. Checker: 4 flags on 28
  items. Agreed-tag error rate not sampled.
- **Decided:** proposal to freeze tag-v5 with `actors/v2` and to sample the
  agreed-tag error rate on the demo set, not on dev again.
- **Source:** [TAGGING: Sixth trial: tag-v5 with the actor rules (17
  November 2026)].

### T31. read-v5 against read-v4 on the stance errors

- **Changed:** nothing run; the read-v5 copy compared on the calibration's
  stance errors. Sérgio proposed D1 option (d), a narrow stance pass.
- **Set:** the calibration stance corrections held in the read-v5 copy.
- **Numbers:** of 6 such errors, read-v5 gets 3 right, read-v4 none.
- **Decided:** option (d) recommended, to be measured.
- **Source:** [ORCHESTRATION: 7, D1].

Also on 17 November, not trials: Sérgio answered the governance question
(D24) [ORCHESTRATION: 7, D24], and the corpus selection was built; its
first order listed 5,193 English sources, 107.5 million characters
[ORCHESTRATION: S3, State].

## 19 November

### T32. Tagging frozen

- **Decided:** tag-v5 with `actors/v2` frozen as the default of `archive
  tag` (D4, left by Sérgio to the orchestrating session). Any later change
  is tag-v6, measured on the demo set.
- **Source:** [TAGGING: Sixth trial, "Decided (19 November)";
  ORCHESTRATION: 7, D4].

### T33. Actor types: one yes/no question

- **Changed:** the 12B asked of each actor type the calibration ruled on,
  with the text around the tagger's words.
- **Set:** 437 actor types (200 ruled right, 237 wrong); 4 minutes.
- **Numbers:** "do these words state it?": a yes right 83%, a no 59%,
  keeps 38 of 200 right types. "Does the text show it?": a yes right 88%,
  a no 90%, keeps 177 of 200, catches 212 of 237. On the 282 left after
  `actors/v2`: 89% and 73%, catching 61 of 82.
- **Decided:** enough to order the queue, not to reject unseen.
- **Source:** [TAGGING: Actor types: one yes/no question with Gemma 4 12B
  (19 November 2026)].

### T34. A narrow stance pass, and an external judge

- **Changed:** D1 option (d) tried: the 12B answers two questions per
  statement (position toward change efforts; position on a ban) without
  seeing the readers' stance; software sets the stance. Trial prompt and
  scripts not committed.
- **Set:** a copy of the tag-v5 dev database, dev entries only, 2,051
  statements.
- **Numbers:** 13 minutes, 1.9 s per 1,000 characters. The direction
  differs from the readers' on 52 (2.5%); Claude ruled the 12B right on 46.
  GPT-6.2 through Codex, blind (run by Sérgio): a side on 48, the 12B's on
  44 and the readers' on 4, "neither" on 4, never against Claude's reading.
  Calibration stance corrections: 4 of 8 right (the readers 0). Test-set
  stance expectations: 38 of 41, unchanged. Five of the six errors are
  defenders read as critics in coded language. A first software rule let
  the ban answer win and turned 20 statements of one speaker the wrong way.
- **Decided:** recommendation (d) stands (D1 still open); the pass should
  have two models, as reading does.
- **Source:** [MODELS: A narrow stance pass with Gemma 4 12B (19
  November); ORCHESTRATION: 7, D1].

### T35. The stance pass with a registry note

- **Changed:** each speaker the readers' relations link to organisations
  got a note naming those organisations (31 of 141 dev speakers).
- **Set:** as T34.
- **Numbers:** direction differs from the readers' on 58 (without the
  note 52; both runs 43); right on Claude's reading 48 (83%), 46 (88%),
  39 (91%); calibration corrections 5, 4, 4 of 8; test-set expectations 38
  of 41 in each. 9 of the 52 disagreements went and 15 came.
- **Decided:** the note does not help; one run's answer on borderline
  statements is not stable.
- **Source:** [MODELS: A narrow stance pass, "With the Entity Registry as
  context (same day)"].

### T36. validation-v1

- **Changed:** this folder: the trials above gathered, the protocol written
  as validation-v1, the baseline tabled. No model run.
- **Source:** `VALIDATION.md`, `BASELINE.md`.

### T37. The stance pass with a second model, Qwen 3.8 27B

- **Validation version in force:** validation-v1.
- **Changed:** Qwen 3.8 27B, the second reader, asked the stance pass's
  narrow question with the 12B's prompt, without seeing any stance.
- **Set:** as T34.
- **Numbers:** 22 minutes, 3.3 s per 1,000 characters. Direction differs
  from the readers': Qwen 128, the 12B 52, both together 45. Where both
  agree against the readers, 45 of 45 are right on Claude's reading;
  GPT-6.2 sides with the pass on 43, with the readers on none, "neither" on
  2. The 12B's six errors all drop out, because Qwen disagrees with it on
  each. A sample of 20 of Qwen's own 83: all plausible on Claude's
  reading, three procedural remarks where "neither" is also defensible.
  Calibration stance corrections, of 8: Qwen 7 (0 wrong), the 12B 4 (1
  wrong), both 4 (0 wrong). Test-set stance expectations: 38 of 41 for
  each. Qwen gave a side to 139 statements the readers had as not
  applicable; not judged. Corpus machine time about 58 h (12B) and 100 h
  (Qwen).
- **Decided:** a proposed design: where both models give the same
  direction against the readers, software sets the stance (a recorded,
  undoable decision); where only one does, a stance check goes to review
  (90 packets on dev). D1 is still open: Sérgio decides after outside
  design reviews by Claude and Codex.
- **Source:** [MODELS: A narrow stance pass with Gemma 4 12B (19
  November), "A second model: Qwen 3.8 27B" and "What it means";
  ORCHESTRATION: 7, D1].

### T38. The expert as the reference

- **Validation version in force:** validation-v1, amended the same day.
- **Changed:** not a measurement. Sérgio's judgement made the reference
  for every figure; model judgements (Claude Code reviewers and judges,
  Claude's readings, GPT-6.2 through Codex) kept apart as second opinions.
  Proposed, not decided: a weekly sample stratified by confidence level, an
  expert set of about 100 items per version, and a re-ruling months later
  to measure his own consistency.
- **Numbers:** none. Every figure in `BASELINE.md` is now marked as a
  second opinion; the reference column is "not yet" throughout.
- **Decided:** the reference rule (Sérgio, 19 Nov, relayed by the
  orchestrating session). The three proposals wait for him.
- **Source:** `VALIDATION.md`, "The reference" and section 8.

### T39. Two outside design reviews

- **Validation version in force:** validation-v1, amended the same day.
- **Changed:** not a measurement. Sérgio asked Codex (GPT-6.2 "Astra
  light") and Claude Opus 5.5 in a fresh chat how they would design the
  archive, giving the problem and its limits but not the design. The
  orchestrating session, which knows the design, compared the answers
  with the archive: not blind.
- **Numbers:** none about the archive. Both agreed with eight features of
  what is built (Claude with a ninth) and named twelve things it lacks, first among them a
  recall measure and intervals on every rate.
- **Decided:** nothing. Folded into validation-v1 as proposals for Sérgio:
  a recall audit, intervals with random and targeted samples apart (applied
  to v1's numbers in `BASELINE.md`, section Q), a weekly budget,
  publication tiers, per-field provenance, text-quote selectors, a
  boundary-case flag, drift alarms, and a stratified pilot of 300–500
  sources as the second validation selection.
- **Source:** [OUTSIDE: all sections]; `OUTSIDE-REVIEWS.md`;
  `VALIDATION.md`, sections 7, 8 and 9.

### T40. Pilot-v1 planned (S17)

- **Validation version in force:** validation-v1.
- **Changed:** not a measurement. The second validation selection is now
  runbook step S17, "Pilot-v1: a random, stratified pilot with a recall
  audit", with its timing and thresholds as decision D25 and the weekly
  split in D9.
- **Numbers:** 400 sources (310 English, 30 each in Portuguese, Spanish
  and French); English strata of format × period, at most 2 per website,
  5 long sources apart; 100 sealed. Proposed thresholds for English web
  pages and PDFs: loose recall at least 85% and an error rate per field of
  agreed records at most 10%, judged by the bound of the interval.
- **Decided:** Sérgio approved planning it before the bulk run (19 Nov).
  D25 (timing; thresholds) is open, recommended (b): the bulk read behind
  the pilot and published only after its numbers.
- **Source:** [ORCHESTRATION: S17; 7, D9; 7, D25]; `VALIDATION.md`,
  section 7.

### T41. The stance pass built: `stance/v1`, the validation-v1 implementation of D1

- **Validation version in force:** validation-v1.
- **Changed:** D1 decided on 19 November: option (d), read with read-v4,
  then a stance pass (Sérgio, after the two outside design reviews). Built
  the same evening as `archive/stance.py` with prompt stance-v1 and rule
  `stance/v1`: two models (Gemma 4 12B, Qwen 3.8 27B) answer the speaker's
  position toward change efforts and on a ban without seeing the readers'
  stance; where both turn the stance the same way, software sets it as an
  undoable decision; where only one turns it, or the two point opposite
  ways, a stance check goes to review; where the readers gave no side and
  only one model gives one, the answer is recorded and not queued.
- **Set:** a fresh dev copy.
- **Numbers:** it reproduces the trial's answers; it sets 54 stances (the
  67 both models agree on, less 13 already ruled on by a reviewer); it
  sends 65 statements to review as stance checks; it records 117 cases
  where one model gives a side to a statement the readers marked as having
  none, nearly all signature lines and procedural remarks; the dev score is
  unchanged.
- **Decided:** the stance pass is part of validation-v1. Its results are
  second opinions until Sérgio's rulings exist.
- **Source:** [READING: The stance pass (after reading); MODELS: A narrow
  stance pass with Gemma 4 12B (19 November), "Built (19 Nov, evening)";
  ORCHESTRATION: 7, D1].

### T42. Intervals built; pilot-v1 drawn dry; the corpus grown (not a measurement)

- **Validation version in force:** validation-v1.
- **Changed:** `archive/stats.py` gives Wilson 95% intervals and
  `scripts/tagging_report.py` uses them; the intervals in `BASELINE.md`
  now match it (for example tag-v4's agreed tags, 8%, 4 of 49, 3–19%; its
  agreed clusters, 20%, 2 of 10, 6–51%). `scripts/pilot_selection.py`
  is built, and the blind-marking codebook is drafted (`docs/CODEBOOK.md`).
- **Numbers:** a dry draw of pilot-v1, seed 20261119: 398 sources, 100
  sealed, 5.9 million characters; not frozen. The English reading order
  now holds 10,696 sources and 192.5 million characters (17 November:
  5,193 and 107.5 million), about 2,065 Mac Studio hours for English.
- **Decided:** nothing yet. D26, the scope of the English bulk, is new,
  recommended (b); its option (c) depends on pilot-v1's long stratum.
- **Source:** [ORCHESTRATION: S17, State; 5, The budget, "Corpus growth
  (19 November)"; 7, D26]; `VALIDATION.md`, sections 7 and 9.2.
