# Validation protocol: validation-v1

**Version:** validation-v1. **Date:** 19 November 2026. **Status:** the
first written version, assembled from the trials of 9 to 19 November
(`TRIALS.md`). Rules for keeping it: `README.md`. Amended the same day,
before any result was measured under it, to make the expert's judgement
the reference ("The reference", below, and section 8), and to add, as
proposals, what two outside design reviews of 19 November suggested
(section 9; `OUTSIDE-REVIEWS.md`). The stance pass decided under D1 and
built the same evening (rule `stance/v1`) is part of validation-v1.

A validation says how far each kind of record the models make can be
trusted, on which evidence, and under which rules that evidence was
gathered. This one starts late: most of its evidence was gathered before
it was written down, under rules that were in the runbook
(`docs/ORCHESTRATION.md`, section 6) but not yet in one place. Section 6
below says what that costs.

## The reference: the expert's judgement

Sérgio's judgement is the reference for every figure in this validation
(Sérgio, 19 November 2026, relayed by the orchestrating session). His
reasons: fine-tuning has limits, and he, as the expert, understands the
reality of the content. So:

- **A rightness or error rate is measured against his rulings.** Only a
  figure he ruled on is a reference figure.
- **Model judgements are second opinions, kept apart.** This covers the
  Claude Code reviewers and judges, Claude's own readings used as a
  reference, and the blind GPT-6.2 judge through Codex. Their figures stay
  useful, but they are reported in their own column, named by judge, and
  never merged with his.
- **On 19 November no figure has been ruled by the reference.** Every
  rightness and error rate in `BASELINE.md` is a second opinion, and its
  reference column reads "not yet". His weekly sample has not started
  (section 1).

How his rulings could be gathered (a weekly sample stratified by
confidence level, a small expert set per version, and a later re-ruling
to measure his own consistency) is proposed in section 8. Those are
proposals, not decisions.

## 0. What validation-v1 covers

The method as it stands on 19 November 2026, with the decisions then in
force:

| Step | What is validated | Versions | Status on 19 Nov |
|---|---|---|---|
| Quote location | software finds each quote in the preserved text | `quote_locator` | in use |
| Reading | two readers (roles `reading`, `reading_second` in `config/models.yaml`: Gemma 4 31B, Qwen 3.8 27B) | prompt read-v4 | default [READING: top]; D1 decided 19 Nov: option (d), read-v4 then a stance pass [ORCHESTRATION: 7, D1] |
| Reconcile | pairs the two readings, sets confidence | `reconcile/v3` [code: archive/reconcile.py] | in use |
| Relation rules | software decides relations that need no judgement | `relations/v1` [code: archive/rules.py] | adopted 10 Nov [REVIEW: Rules before the queue] |
| Stance | the readers' stance, then the stance pass: two models (roles `stance`, `stance_second`: Gemma 4 12B, Qwen 3.8 27B) answer only the speaker's position toward change efforts and on a ban, without seeing the readers' stance | read-v4; prompt stance-v1; rule `stance/v1` [code: archive/stance.py] | decided 19 Nov (D1), built the same evening; on a fresh dev copy it sets 54 stances and sends 65 to review [READING: The stance pass (after reading); MODELS: A narrow stance pass, "Built (19 Nov, evening)"] |
| Tagging | two taggers (roles `tagging`, `tagging_second`: the reading pair) | prompt tag-v5, actor rules `actors/v2`, speaker rule `tags/v2`, term rule `terms/v1` | tag-v5 with `actors/v2` frozen 19 Nov [TAGGING: Sixth trial, "Decided (19 November)"] |
| Check | a third model asks one question of agreed practice "uses" tags and agreed excerpts | prompt check-v2, role `checking` (Gemma 4 12B) | proposed, D3 not confirmed [ORCHESTRATION: 7, D3] |
| Review | a Claude Code session rules on what the models did not settle | prompt review-v3, `/review-queue`, `review.model` in `config/models.yaml` | in use on trial copies only [ORCHESTRATION: 2, Stages] |

Files pinned by this version (first 16 hex digits of their SHA-256, taken
19 November 2026):

| File | SHA-256 (start) | Last commit |
|---|---|---|
| `evaluation/testset_2026-11-10.json` | `c2a6c9b13111c722` | f75b6f0, 12 Nov |
| `evaluation/tags_2026-11-12.json` | `4406cd4c337a0e98` | 3e096a2, 12 Nov |
| `prompts/read-v4.md` | `f5cf4b20afaa6d9c` | |
| `prompts/tag-v5.md` | `095cd158ea59903a` | |
| `prompts/check-v2.md` | `02f1414cfb6fb032` | |
| `prompts/review-v3.md` | `e73d3e3acbe1e8c9` | |
| `prompts/stance-v1.md` | `ef132fdd9ae95b9a` | not yet committed on 19 Nov |

Model digests are those in `config/models.yaml` on 19 November.

Pinning by hash matters because the test-set file's own label did not
keep up: it still calls itself version `2026-11-10` and "20 entries",
though eight entries were added on 12 November and two expectations were
widened on 11 November [TESTSET: top; TESTSET: The two fixes, tested on
dev (11 November 2026)].

## 1. The sets

| Set | Size | Made by, when | Used for | Still unseen? |
|---|---|---|---|---|
| **Reading dev, first part** | 15 entries holding 16 sources, about 360,000 characters; 88 expectations: 74 automatic, 14 judged [file count; MODELS: Full dev set, including the long sources] | Transfer-package cases plus expectations drafted by Claude agents from the stored text, reviewed [TESTSET: top], 10 Nov | Choosing the readers, every reading prompt (read-v3 to read-v6), reconcile, the relation rules, Claude and gpt-oss as test readers, the author and title fixes [MODELS; TESTSET] | **No.** Read and re-read until its failures were understood [ACCOUNTABILITY: 27] |
| **Reading dev, added part** | 4 entries, 19 reading expectations [file count] | Drafted by a Claude agent for the missing excerpt kinds, 12 Nov [TESTSET: The entries] | Tagging trials two to six. No reading score on its 19 expectations is reported in any doc | **No** (dev, tagged six times) |
| **Reading holdout, 10 November** | 5 entries, 24 checks (1 judged), about 104,000 characters [TESTSET: Holdout result (11 November 2026); file count] | With the first part, 10 Nov | Read once on 11 Nov with the chosen method: 9 of 24 failed. Its failures led to two fixes, then four of its sources were read again and their disputes counted [TESTSET: In the archive, after the publishers were sorted] | **No.** "This holdout has now been seen" [TESTSET: Holdout result] |
| **Reading holdout, 12 November** | 4 entries, 18 reading expectations [file count] | A Claude agent, 12 Nov [TESTSET: The entries] | Nothing yet | **Yes** [TESTSET: The entries; ORCHESTRATION: 5, G1] |
| **Tag dev** | 17 entries, 52 expectations: 27 tag, 10 actor, 15 excerpt [file count]. 34 of them were drafted for 13 entries before any tagging [TAGGING: Questions from writing the dev expectations] | A Claude agent, 12 Nov. Whether Sérgio has reviewed them is unsettled in the docs: "reviewed by Sérgio" [TAGGING: Testing], but the file's note says "For Sérgio's review" and D19 is open [ORCHESTRATION: 7, D19] | All six tagging trials [TAGGING: Sixth trial, "Proposal (D4)"] | **No** |
| **Tag holdout** | 4 entries (the four reading holdout entries of 12 November), 16 expectations: 7 tag, 2 actor, 7 excerpt [file count] | A Claude agent, 12 Nov | Nothing yet | **Partly.** Three holdout term expectations, written under option A, were seen by Claude on 12 Nov in an unfiltered listing [TAGGING: Questions..., 1; ORCHESTRATION: S16, Risks]. They wait for a non-tuner to re-check them under option B (D19) |
| **First review rulings** | 61 packets of the read-v4 dev queue (26 statement disputes, 7 relation disputes, 28 held relations) [REVIEW: First trial (10 November 2026, dev split, prompt review-v1)] | A fresh Claude Code session, blind to the models and the test set, prompt review-v1, 10 Nov | The seven rules adopted on 10 Nov; the check of `relations/v1` against 42 relation rulings [REVIEW: Rules before the queue] | No (dev) |
| **Tag review trial** | 34 tag and excerpt packets, chosen by kind [TAGGING: Review trial on tag packets (12 November 2026)] | A fresh blind Claude Code session, review-v3, 12 Nov | First estimate of how often one tagger is right; the changes to the queue | No (dev) |
| **Calibration rulings** | 150 packets of the tag-v3 dev queue holding 638 statements' tags, chosen by kind and tagger [TAGGING: Calibration review (12 November 2026)] | Three fresh blind Claude Code sessions, 50 each, review-v3, 12 Nov | How often one tagger is right, per kind and tagger. Then reused as the yardstick for: the verifier trial (206 items) [TAGGING: Could a model's confirmation replace review?], `actors/v1` and `actors/v2` [TAGGING: Actor rules measured], tag-v4 and tag-v5 [TAGGING: Fifth trial; Sixth trial], the actor yes/no check (437 actor types) [TAGGING: Actor types: one yes/no question], the stance pass (8 stance corrections) [MODELS: A narrow stance pass] | No. Used as a yardstick seven times since; it is dev |
| **Blind samples of agreed tags** | 50 agreed tags from tag-v3 with the rules and 50 from tag-v4 with the rules, 10 of each kind (actor type, cluster, function, practice, term), shuffled together [TAGGING: Fifth trial, "Agreed tags, sampled"] | Three blind Claude reviewer sessions, review-v3, 17 Nov. The packets did not say the taggers agreed [TAGGING: Built, not yet measured, E] | The error rate of what is published without review; D4 | No (dev). tag-v5 was not sampled |
| **Blind judges of judged expectations** | 14 judged dev expectations per reading compared; 1 holdout; 8 on re-read sources [MODELS: Judged expectations (blind A/B, 10 November); TESTSET: Holdout result; TESTSET: The two fixes...; TESTSET: In the archive...] | Separate Claude agents, readings shuffled and labelled A/B (or more) per packet, key apart, 10–11 Nov [ACCOUNTABILITY: 7] | Scoring the `judged` checks of each reading | Each judge saw a packet once; the expectations are dev, or the seen holdout |
| **Claude as reference reader** | The 16 dev sources, 73 sections, 2,250 statements [MODELS: Claude as a test reader (11 November)] | Six Claude Code agents with read-v4, blind to the test set and other readings, 11 Nov | A reference for where the local readers fail; "Claude's reading" was later the yardstick for the stance pass [MODELS: A narrow stance pass] | Dev only. Cannot be re-run: the hosted model will change [MODELS: Claude as a test reader] |
| **External blind judge** | 52 statements where the stance pass and the readers differ [MODELS: A narrow stance pass, "A second, blind judge"] | GPT-6.2 through Codex, run by Sérgio on 19 Nov: shuffled, with context and the stance definitions, no labels, key apart | A second, independent judgement of the stance pass | Dev statements. The only judge so far outside the Claude family |
| **Researcher's weekly sample (the reference)** | 30–50 decisions a week [CLAUDE.md; ORCHESTRATION: S6, step 5] | Sérgio | Meant to be the real measure [ORCHESTRATION: S16, Risks]; under this validation, the reference. A stratified design is proposed in section 8 | Not started: no result is recorded in any doc by 19 Nov; the first is due at gate G3 (18 Dec) [ORCHESTRATION: 5, Gates and dates] |

Three things follow from this table. First, every measured rightness or
error rate in `BASELINE.md` except the 24 holdout checks (table above)
comes from dev. Second, almost every yardstick was made by Claude: the
drafted expectations, the reviewers, the judges and the reference reader.
Only the 19 November stance judgement had a judge from another model
family (section 6). Third, none of it was ruled by the reference: all of
it is second opinion.

## 2. What is measured for each kind of record

Words used below:

- **rightness**: the share of items ruled right as given (corrections
  counted apart). A **reference** rightness is ruled by Sérgio; a
  **second-opinion** rightness by a blind model reviewer or judge, named
  with the figure;
- **error rate**: the share ruled wrong, with the same two kinds;
- **agreement**: the share of items both models gave, of all items either
  gave. Agreement is never reported as correctness [ACCOUNTABILITY:
  Confidence levels; ACCOUNTABILITY: 25];
- **acceptance**: the share a checker said yes to;
- **filled**: the share of located statements with the field not empty;
- **pass**: a test-set expectation scored by `testset score` [TESTSET: Kinds
  of expectation].

| Kind of record | What "right" means | What has been measured | Yardstick so far (all second opinions; the reference is Sérgio) |
|---|---|---|---|
| **Quote location** | the quote is the exact slice of the preserved text at a recorded place (page or time) | located share; unlocated quotes are kept as `evidence_state = 'unlocated'` and counted against it [READING: Checks software makes] | software; gate 90% [TESTSET: The gate] |
| **Speaker** | the voice the words belong to: the right person or body, with quoted party and intermediary where a voice is relayed | filled share; test-set `usage`, `same_speaker` and judged checks; dispute counts; reviewer rulings on disputes; comparison with Claude's reading | test set, reviewers, Claude as reference |
| **Stance** | the speaker's stance toward change efforts in this quote (not toward a ban) [READING: What read-v5 adds] | filled share; test-set stance expectations (41) [MODELS: A narrow stance pass]; stance checks; the stance pass with two judges | test set, reviewers, Claude's reading, GPT-6.2 |
| **Relations** | a relation from the closed vocabulary that the words state, both ends names in the text | agreement counts; reviewer rulings on held and disputed relations; the rules against those rulings; test-set `no_relation` checks | reviewers, test set |
| **Actor types** | a type for the speaker that the text states (job title, self-description, role line) [TAGGING: What is tagged] | agreement per speaker and type; one-tagger rightness; agreed-tag sample; what the actor rules drop against the calibration rulings; a checker's yes/no against them | calibration rulings, blind sample |
| **Clusters** | the statement makes, or reports, one of the seven argument clusters; "uses" if the speaker argues it [TAGGING: What is tagged] | agreement; one-tagger rightness; agreed-tag sample; checker acceptance and decoy rejection; tag dev expectations | calibration rulings, blind sample, test set |
| **Practices** | the statement names or shows a practice; "uses" means first-hand [TAGGING: Questions..., 2] | as for clusters, and the checker's flags | as for clusters |
| **Functions** | the words do what the function's definition says (euphemism, slur…) | agreement; one-tagger rightness; agreed-tag sample | calibration rulings, blind sample |
| **Terms** | whether the term is the speaker's own word or held at a distance (the taggers); "uses" only in a statement that endorses (software, `terms/v1`) [TAGGING: What is tagged, "Terms: only an endorsing speaker uses them"] | agreement; mode disputes on endorsing statements; agreed-tag sample; one-tagger rightness | calibration rulings, blind sample |
| **Excerpts** | the span is one of the excerpt kinds and is kept whole between the two ends the tagger copied | agreement (pairing by overlap); one-tagger rightness; checker acceptance; tag dev excerpt expectations (15) [file count] | calibration rulings, test set |
| **Claims** | a claim has a claimant and is never ruled true or false | test-set `claims_attributed` (2 dev checks) [file count] | test set |

Units differ between sections of the source docs, and the unit always
travels with the number: a tag is one statement and one label; actor
types are counted per tag or per speaker and type; review is counted per
packet (up to eight statements of one speaker, label and mode)
[TAGGING: Changes after the review trial (12 November)].

Not measured as such so far: omissions. The test set's `usage` checks ask
whether something expected was recorded, which is recall on a handful of
anchors; no doc reports a recall rate over whole sources. The nearest is
the comparison with Claude as a reader: 834 of Claude's 2,250 statements
had no counterpart in the 31B's reading [MODELS: Claude as a test reader
(11 November)], which counts differences, not omissions ruled on. A
recall audit is proposed in section 9.1.

## 3. Confidence levels and what each claims

The levels are written by software into the `assessment` table, one
current row per record [ORCHESTRATION: 2, Records that matter most]. The
same four names serve readers and taggers.

### Statements (usages from a reader) and their claims

| Level | Set by | It claims | It does not claim | Published as |
|---|---|---|---|---|
| `two_readers_agree` | `reconcile/v3`: two quotes overlap by at least 0.3 of the shorter in one passage, the speakers match (one name contains the other, or they share a surname-length word; role words alone do not count), and the stances are not opposite (endorses against criticizes, denies or minimizes). The first reader's copy is kept, the other folded in [code: archive/reconcile.py] | two different models, reading independently with one prompt, recorded these words with a compatible speaker and stance | that the speaker or stance is right: both models make some mistakes the same way [ACCOUNTABILITY: 5] | "Two independent readers agree" [ACCOUNTABILITY: Confidence levels] |
| `one_reader` | `reconcile/v3`: only one model recorded it; both read the passage | one model recorded it; the other read the passage and did not | that the other model disagreed | "Found by one reader"; not in the review queue, covered by the weekly sample [REVIEW: What waits for review] |
| `readers_disagree` | `reconcile/v3`: same words, different speakers or opposite stances; both copies `disputed` | the two models disagree on who speaks or which side | that either is right: in 9 of 26 disputes both were wrong [REVIEW: First trial] | not published; "under review" |
| `single_reading` | `reconcile/v3`: only one model has read the source | one model's reading | anything about agreement | "Read by one model" |

Mixed against criticizes is not counted as opposite, so the first
reader's stance stands [TESTSET: Holdout result, "Reader mistakes"].
Claims follow their usage [code: archive/reconcile.py].

### Relations

| Level | Set by | It claims | Published? |
|---|---|---|---|
| `two_readers_agree` | `reconcile/v3`: same subject, type and object (names compared loosely) | both models proposed this relation | yes, with its quote |
| `one_reader`, `single_reading` | `reconcile/v3` | one model proposed it | **held** until a reviewer confirms it (decided 10 Nov) [REVIEW: What waits for review; code: archive/review.py, `HELD_CONFIDENCE`] |
| `readers_disagree` | `reconcile/v3`: same two names, different type | the models disagree on the type | no; disputed |
| confirmed or rejected **by rule** | `relations/v1`: role lines confirmed as `employed_by`; amendments turned into authorship and confirmed; ends that are not names or not in the text, bare professions, turn labels and signer-to-signer rejected [REVIEW: Rules before the queue] | the words of the source have the shape the rule names | "Stated role" / "Stated authorship" with the line [ACCOUNTABILITY: Confidence levels] |

### Tags and excerpts

`tag.compare` writes the same four names, with a tagger's meaning [code:
archive/tag.py, `compare_source`]:

| Level | For a tag (one statement, one label) | For an excerpt | Published? |
|---|---|---|---|
| `two_readers_agree` | both taggers gave the label with the same mode | both marked the same kind, overlapping by at least 0.5; a new term, the same label | yes, unless the checker flags it (practices and excerpts only) [TAGGING: Verification] |
| `one_reader` | one tagger gave it | one tagger marked it | **held** until a reviewer confirms it (decided 12 Nov) [TAGGING: Checker trial, "What one tagger alone gives is reviewed one by one"] |
| `readers_disagree` | both gave the label, one "uses", the other "describes"; both `disputed` | – | no |
| `single_reading` | only one tagger has run | | held [code: archive/review.py, `HELD_CONFIDENCE`] |

Software adds four kinds of decision on top:

| Decision | Rule | What it claims |
|---|---|---|
| actor type spread | `tags/v2` | a type stated once for a speaker applies to all their statements in the source, each citing the same words [TAGGING: What is tagged, "Actor types"] |
| actor type rejected | `actors/v2` | the words begin with or directly follow another person's name and say nothing of this speaker, or the Entity Registry says the speaker is the other kind [TAGGING: Built, not yet measured, A] |
| term use | `terms/v1` (view `term_use`) | held at a distance → describes; own word in an endorsing statement → uses; own word elsewhere → describes. The use follows the statement's stance, so a corrected stance corrects it [TAGGING: What is tagged] |
| check | check-v2, role `checking` | `pass`: a model that tagged nothing said yes and copied words found in the item; `fail`: it said no; `uncertain`: yes, but its words are not in the item. Fail and uncertain send the item to review [code: archive/check.py] |

A stance check is a review packet, not a level. It comes from two places:
both taggers say a statement argues for change efforts while both readers
marked it "criticizes" [REVIEW: What waits for review]; or the stance pass
(below) cannot settle the stance by itself.

### Stance after the stance pass (`stance/v1`)

Two stance models answer two questions per statement, without seeing the
readers' stance; software reads a direction from the answers (a ban
supported is "criticizes", a ban opposed "endorses", otherwise for is
"endorses" and against "criticizes"; neither, or answers that contradict
each other, give none) [READING: The stance pass (after reading)].

| Outcome | Set by | It claims |
|---|---|---|
| each model's answer | an `audit` decision by the model: `fail` if it would turn the stance, `uncertain` if it contradicts itself, `pass` otherwise | what one model answered; it changes nothing by itself |
| stance set by rule | `stance/v1`, an `edit` decision with the previous stance, undoable: both models turn the stance the same way | two further models, asked only this, agree against the readers |
| stance check | `stance/v1`: only one model turns the stance, or the two point opposite ways against it; the statement goes to review | the stance is in doubt |
| recorded, not queued | `stance/v1`: the readers gave no side (not_applicable, unclear, unknown) and only one model gives one | one model's answer, kept on record |
| left as it was | a reviewer or the researcher has ruled on the statement; or its stance is a finer one (mixed, denies, minimizes, acknowledges) or a neutral one (reports, describes) | the stance pass does not touch these |

[READING: The stance pass (after reading); code: archive/stance.py]

### States after the models

| State | Set by | It claims | Published as |
|---|---|---|---|
| `confirmed` / `rejected` (review) | a Claude Code session with review-v3, blind to the models, on a quote software finds in the source; high or medium confidence only, low goes to Sérgio unapplied [REVIEW: The loop] | the reviewer read the words and ruled | "Reviewed", with the reason |
| `researcher_verified` (evidence) | Sérgio only; a reviewer never sets it [REVIEW: The loop] | the researcher checked it | "Checked by the researcher" |
| `unlocated` (evidence) | software could not find the quote [READING: Checks software makes] | nothing; it counts against the located share | not published |
| `exact_match` (found by) | software matched a seed label [PLAN: Pipeline, 2] | the label's words appear here | a plain match, credited to no one unless inside a statement [TAGGING: What is tagged, "Terms in use"] |
| `superseded` | a later run, or a copy folded into its pair | nothing current | not published |

Stance can also be written by software from read-v5's ban field (rule
`ban/v2`) [READING: What it returns]; read-v5 is not in use, so this is
not part of validation-v1. Its successor in use is `stance/v1`, above.

What "published" means is so far written only in the docs: agreed by both
models and not flagged, or confirmed in review; never disputed or held. No
code selects it yet (subproject S14) [ORCHESTRATION: 2, What "published"
means today]. One gap is known: a tag can be agreed while its statement is
held; the release rule must require both [ORCHESTRATION: 3, finding 9].

## 4. Rules

1. **Dev is for tuning.** Every change of prompt, rule or setting is tried
   on the dev split only (`--split dev` on every command), on a copy of the
   database, never on `data/archive.db` [ORCHESTRATION: 6, Measuring a
   change before adoption; Trials].
2. **The holdout is run once, by someone who did not tune.** After Sérgio
   adopts a change, a session that did not tune and has not seen the tuning
   conversation runs the holdout once and reports numbers only. If the
   holdout disagrees with dev, stop. One holdout run before each release
   [ORCHESTRATION: 6; S16, step 7].
3. **A seen holdout is no longer a holdout.** Its scores are still
   reported, marked "seen", and never offered as evidence about unseen
   material. New unseen entries replace it before the next gate.
4. **Whoever tunes never sees holdout expectations.** The evaluation files
   are opened only after keeping entries whose split is "dev"; the tags
   file, which has no split field, is filtered by key through the test-set
   file [ORCHESTRATION: 6, Holdout secrecy]. This folder copies no holdout
   expectation.
5. **Judges and reviewers are blind.** Readings are shuffled and labelled
   A/B per packet, model names hidden, the key kept apart and never opened
   by the judge [ACCOUNTABILITY: 7; REVIEW: Why a reviewer sees what it
   sees]. A sample of agreed items does not say that the models agreed
   [TAGGING: Built, not yet measured, E].
6. **External judges get the same blind packets.** A judge from another
   model family gets the packet the internal judge got, shuffled, with the
   definitions and context and without labels; Sérgio runs it; the key stays
   with the session that made the packet [MODELS: A narrow stance pass, "A
   second, blind judge"].
7. **Every number carries its versions.** Set and split, n, date, model
   roles (digests in `config/models.yaml`), prompt versions (reading,
   tagging, check, review), rule versions (`reconcile`, `relations`,
   `actors`, `tags`, `terms`, `stance`, `ban`), and the doc section it was first
   written in. A number missing one of these is cited with what is
   missing.
8. **Agreement is not correctness.** It is reported as agreement, and next
   to a measured error rate where one exists [ACCOUNTABILITY: 25].
9. **Report what failed, not only rates.** Each trial lists its failures by
   kind, as the source docs do.
10. **Yardstick changes are dated.** Widening an expectation, adding
    entries, or fixing the scorer is written down with the date and the
    reason, and scores from before and after are not compared as if the
    yardstick were the same [TESTSET: The two fixes...; MODELS: Review of
    disputed and held records, on the scorer fix].
11. **A conflict between the test set and a rule is recorded, not fixed by
    editing either.** Sérgio rules (D7) [ACCOUNTABILITY: 18].
12. **Run-to-run variation is real.** At temperature 0 replies still vary
    between runs [TAGGING: Third trial, "Replies vary between runs"], and a
    small prompt change moves borderline answers [MODELS: A narrow stance
    pass, registry note]. A difference of a few checks out of 74 or 52 is
    within noise; repeat a run where a decision depends on it
    [ORCHESTRATION: S5, Gate].
13. **Small samples carry their interval.** With 50 items, 5 wrong (10%)
    is compatible with anything from about 4% to 21% (95% Wilson interval,
    computed here). Rates from 10 items per kind are reported as counts,
    not percentages. Both outside reviews propose going further: every
    rate with n and a 95% interval, and random samples reported apart from
    targeted ones (section 9.2, a proposal; `BASELINE.md` section Q already
    applies it to v1's numbers).
14. **Nothing from the sources is copied here** beyond a few words a doc
    already quotes.
15. **The expert is the reference; models are second opinions.** A
    rightness or error rate is a reference figure only if Sérgio ruled the
    items. Figures from model judges are reported apart, named by judge,
    and never averaged with his. Where both exist for the same items, the
    model judge's agreement with him is reported too.

## 5. When a new version is required

A new version (validation-v2, v3…) is made, following `README.md`, when
any of these changes:

- **A set.** An entry or expectation is added, removed or edited; a split
  changes; a holdout is seen; pilot-v1 is changed after it is frozen, or
  a selection other than pilot-v1 as planned in section 7 is adopted; the
  calibration rulings are extended or corrected.
- **A measure.** What counts as right; the unit counted; the scoring code,
  where it changes outcomes (as the scorer fix of 10 November did);
  who judges (for example adding an external judge as a standing rule).
- **What is validated.** A prompt (read-v7, tag-v6, check-v3 in use,
  review-v4, stance-v2), a model or its digest, or a rule
  (`reconcile/v4`, `relations/v2`, `actors/v3`, `terms/v2`, `stance/v2`)
  is adopted for the method.
- **A confidence level.** A level is added, its meaning changes, or the
  rule for what is published changes.

Results measured under an old version stay as they were, under that
version, in `versions/`.

Already known on 19 November to need validation-v2 when they happen:

- D3, the checker, confirmed or dropped;
- D6, an own-voice rule in reconcile; D22, the parliamentary-record rule
  for actor types;
- D7 and D19, rulings on test-set expectations;
- the proposals of section 8 adopted (a stratified weekly sample, an
  expert set, a consistency re-ruling). An expert set drawn as Sérgio's
  gold sample from pilot-v1's sealed part, as S17 plans, belongs to
  validation-v1; any other expert set comes with validation-v2;
- any proposal of section 9 adopted (a recall audit, the weekly budget,
  publication tiers, per-field provenance, text-quote selectors, the
  boundary-case flag, drift alarms);
- a `split` field added to the tags file (S16, step 1);
- the reading holdout of 12 November run and so seen;
- the release rule written in code (S14), which fixes what "published"
  means.

## 6. Known weaknesses of validation-v1

- **The frozen versions are barely measured.** tag-v5's agreed-tag error
  rate was not sampled [TAGGING: Sixth trial]; the calibration rulings are
  on tag-v3 output; most reading numbers predate the author and title
  fixes, after which the dev score was taken once more (4 of 74 automatic
  checks failed, in the archive) [TESTSET: In the archive, after the
  publishers were sorted].
- **The dev set is worn.** Six tagging trials [TAGGING: Sixth trial,
  "Proposal (D4)"] and the reading trials of 10–11 November (four models
  with read-v3; read-v4, read-v5, read-v6; Claude and gpt-oss:20b as test
  readers; the author and title fixes) [MODELS; TESTSET] were measured on
  it. Its numbers say how well the method fits dev [ACCOUNTABILITY: 27].
- **No figure is yet ruled by the reference.** Every rate in
  `BASELINE.md` is a second opinion until Sérgio's rulings exist
  (section 8).
- **Recall is unmeasured, and no rate estimates the corpus.** Every rate
  is about what was found, and only the agreed-tag samples were drawn at
  random, on dev (`BASELINE.md`, sections Q and R; proposals in 9.1 and
  9.2). Pilot-v1 (section 7, S17) is planned to measure both.
- **The yardstick is mostly one model family.** Claude drafted the
  expectations (Sérgio's review of the tag expectations is still open,
  D19), worked the review queue, judged the
  judged checks and gave the reference reading. On the one occasion an
  outside judge was used, it agreed with Claude every time it gave a side
  [MODELS: A narrow stance pass, "A second, blind judge"], which is
  reassuring on that question and says nothing about the others.
- **Samples are small.** Ten items per kind per prompt in the agreed-tag
  samples [TAGGING: Fifth trial].
- **The holdout is public and small.** Both test sets sit in a public
  repository; a tuner is kept honest by instruction only [ORCHESTRATION:
  3, finding 11].
- **Little non-English material.** The sets hold the French report and the
  Portuguese reportage among the read sources [TESTSET: The entries];
  Portuguese and Spanish runs have no validation of their own yet; the
  runbook plans a check of the first 10 sources of each [ORCHESTRATION: S3,
  step 7].
- **Inputs move the yardstick.** What the readers are told about a source
  (title, publisher, author) changed which readings pass [ACCOUNTABILITY:
  22, 28]. Metadata is validated only lightly (`BASELINE.md`, section L).

## 7. Planned: a second validation selection (pilot-v1, S17)

**Status.** Planned in the runbook as step S17, "Pilot-v1: a random,
stratified pilot with a recall audit" [ORCHESTRATION: S17]. Sérgio asked
for a second selection of the corpus on 19 November and the same day
approved planning it before the bulk run [ORCHESTRATION: S17, Goal]. Its
timing and thresholds are decision D25, open [ORCHESTRATION: 7, D25].
Nothing is built. This section says what the validation takes from S17;
if the two ever differ, S17 is the plan and this section is corrected.

**Why.** The test set was built to hold known hard cases: it is small (19
dev entries, 9 holdout [file count]), hand-picked and worn by tuning.
Every rate so far comes from targeted sets, and none measures what the
readers miss [ORCHESTRATION: S17, State]. Pilot-v1 is to give error rates
that hold for the corpus: recall (what the pipeline misses) and precision
(how often what it records is wrong), per field, by language and format,
each with n and a 95% interval [ORCHESTRATION: S17, Goal]. Both outside
reviews named recall the largest gap (`OUTSIDE-REVIEWS.md`).

**What it is not.** The demo set of about 300 sources (D2) is chosen by
Sérgio from a software shortlist, includes the test-set sources and is
reviewed in full [ORCHESTRATION: 5, The demo-first route]. It is not
random and not unseen. Pilot-v1 leaves out the test-set sources
[ORCHESTRATION: S17, The selection].

**Population.** Sources with text to read, as `scripts/reading_order.py`
counts them, not in the test set. The reading orders are regenerated
first, since the order of 17 November predates 6,729 links, 351 bookmarks
and 246 PDFs. The archive holds 10,865 English sources, with a median
readable length of about 5,800 characters [ORCHESTRATION: S17, The
selection]. After the links of 17 November, the bookmarks and PDFs of 19
November and a fresh exact matching, the English reading order holds
**10,696 sources and 192.5 million characters**; the other orders hold
Portuguese 107 sources (1.1 million characters), Spanish 370 (8.8
million) and French 259 (3.2 million) [ORCHESTRATION: 5, The budget,
"Corpus growth (19 November)"]. (The frame of 5,193 English sources this
section first gave, from the 17 November order, is out of date. S17's
"117–368 sources each" for the three other languages predates the new
orders.)

**Size and strata: 400 sources** [ORCHESTRATION: S17, The selection].

| Part | Sources | How they are drawn |
|---|---:|---|
| English | 310 | strata of format × period, allocated in proportion with at least 8 sources per cell; at most 2 sources per website; within them, a stratum of its own of 5 sources over 100,000 characters |
| Portuguese | 30 | these languages are small (107, 370 and 259 sources in their orders), and Sérgio reads them |
| Spanish | 30 | |
| French | 30 | |

- **Format:** web page; PDF or document; transcript from video or
  captions; social post.
- **Period:** before 2010; the 2010s; the 2020s; undated. 6,487 English
  sources have a date.
- **At most 2 per website,** so that no site dominates: there are 2,387
  English domains, and the top 100 hold 48% of the sources.
- **Long sources apart:** 5 sources over 100,000 characters, so that one
  book does not take a third of the reading time.
- **Side, optional.** Side cannot be known before reading. Sérgio may
  label the 150 most frequent websites (promoting, critical, news,
  official, academic, other; about 1–2 hours), which then balances the
  draw; otherwise sides are reported after reading.
- **Frozen.** The draw is random with a recorded seed, and frozen as
  `evaluation/pilot-v1.json` with its strata, seed and date.

**State on 19 November, evening** [ORCHESTRATION: S17, State]. The draw
is built (`scripts/pilot_selection.py`, with tests). A dry draw, seed
20261119, gives 398 sources, 100 of them sealed, 5.9 million characters
(`data/reports/pilot-v1-dry-2026-11-19.md`, local): 308 English and 30
each in Portuguese, Spanish and French, with the long stratum at 5
(derived from the report's stratum table). A few cells fall short of 8
because of the cap per website; on a platform (YouTube, Facebook, X…)
the website is the channel or account, or the item itself. **It is not
frozen:** writing it waits for Sérgio's choice on the optional website
labels. The blind-marking codebook is drafted as `docs/CODEBOOK.md`, for
Sérgio to review; the audit packets and report wait for that review.

This replaces the strata first proposed here: language now has fixed
counts, genre became format, era became period, side is optional, and
length became its own stratum.

**A sealed part: 100 sources,** drawn within strata. The pipeline reads
them, but no session that tunes ever looks at them, and Sérgio's gold
sample for regression tests comes from them [ORCHESTRATION: S17, The
selection]. The reserve part first proposed here is not in S17 and is
dropped. One point for the orchestrator: if `evaluation/pilot-v1.json`
is committed, the ids of the sealed sources are public, as the test
set's holdout is [ORCHESTRATION: 3, finding 11]; keeping the sealed
part's audit results and gold rulings under `data/` would keep the seal
as strong as a public repository allows.

**What is measured.** Sérgio does the audits, blind
[ORCHESTRATION: S17, The audits]:

- **Recall.** Random passages of about 1,500 characters (a paragraph,
  speech turn or caption window) from the open part, drawn in proportion,
  so passages where the readers found nothing are included. He sees the
  passage, its neighbours and the source title, never the model output,
  and marks every in-scope statement by copying its words, with speaker
  and side, following a one-page codebook taken from read-v4
  (`docs/CODEBOOK.md`, a draft). Software
  locates his quotes as it locates a model's. A marked statement counts as
  found when a reader's statement overlaps it: **strictly**, covering most
  of its words; **loosely**, with any overlap. Both are reported, and on
  the found statements speaker and side are compared.
- **Capture recall.** For each stratum, how many drawn sources have no
  readable text (fetch failed, a scan without a text layer, empty): the
  part of the corpus the readers never see.
- **Precision per field.** Random records from the open part
  (statements, relations, tags), agreed and held reported apart. Each
  field is scored on its own (quote unit, speaker, attribution, stance,
  the tag), then the record as a whole.
- **Every rate** per language and format, with n and a 95% interval
  (Wilson; with no errors, the rule of three), random-sample rates kept
  apart from targeted ones (9.2).

Four weeks give about 40 passages and probably 150 or more marked
statements: recall within about ±7%. With 30 sources each, Portuguese,
Spanish and French give descriptive numbers only [ORCHESTRATION: S17,
Estimate; Risks].

**Proposed thresholds (D25, for Sérgio).** For English web pages and
PDFs: loose recall at least 85%, and an error rate per field of agreed
records of at most 10%, each judged by the bound of its interval (the
lower bound for recall, the upper bound for error). A format or language
below its threshold is fixed, in the prompt or the extraction, before its
bulk is published; the fix is a new validation version [ORCHESTRATION:
S17, Gate; 7, D25].

What judging by the bound asks for, computed here:

- **Recall:** with 150 marked statements, the lower bound reaches 85% only
  if about 137 are found (91% observed); with 100, 92 (92%).
- **Error:** an upper bound of 10% needs at least 35 records in a cell
  with no error, 53 with one, and allows at most 2 errors in 80. S17
  plans about 20 records a week for 4 weeks [ORCHESTRATION: S17,
  Estimate], spread over statements, relations and tags, agreed and held
  apart, so most cells will hold far fewer than 35 after four weeks. Such
  a cell cannot pass by its bound, however few its errors, until more
  weeks are added.

**Timing (D25).** (a) The bulk reading waits for the pilot's four-week
audit; or (b), the recommendation, the Mac Studio reads the bulk behind
the pilot with the same frozen prompts, and nothing from the bulk is
published until the pilot's numbers are in; a fix is a new validation
version and a re-read of the affected strata [ORCHESTRATION: 7, D25]. The
pilot itself is read after G1 with the frozen prompts [ORCHESTRATION:
S17, Steps, 4]. This replaces the two timing options first given here.

**Scope of the bulk (D26).** With the corpus grown to about 2,065 Mac
Studio hours for English, D26 recommends (b): G6 as planned for the
densest 100 million characters (about 5,300 sources) by 22 January, then
the rest in order; and (c), reading the 294 very long sources only in
sections with lexicon or entity matches and their neighbours, only if
pilot-v1's long stratum shows that matched sections hold nearly all of
their statements [ORCHESTRATION: 7, D26]. For the validation: that long
stratum holds 5 sources, so it can show a large loss but cannot show a
small one; and if (c) is adopted, the triage is a change to what is read
and so a new validation version, with recall measured on the long
sources again.

**Where the results go.** Into `BASELINE.md` under validation-v1, per
stratum, after the reports of weeks 2 and 4 [ORCHESTRATION: S17, Steps,
6]. Sérgio's rulings are the reference, so they fill the reference
column; model judgements on the same records stay second opinions. The
pilot measures the pipeline as frozen at G1; a later change of prompt or
model is a new validation version and a re-run of the sealed part
[ORCHESTRATION: S17, Risks]. Pilot-v1 is a set validation-v1 already
plans, so drawing it as specified does not by itself make a new version
(section 5).

**Cost** [ORCHESTRATION: S17, Estimate]. About 75 Mac Studio hours (400
sources, about 7 million characters as planned, 5.9 million in the dry
draw [ORCHESTRATION: S17, State], at about 38 s per 1,000 characters
for both readers, both taggers, the stance pass and the checker); about
12 session hours; for Sérgio, 1–2 hours of website labels (optional), 30
minutes on the codebook, and about 2–3 hours a week for four weeks (10
blind passages and about 20 records a week).

**Risks** [ORCHESTRATION: S17, Risks]. The readers split statements by
rule while Sérgio may mark larger units, which the loose match and the
codebook mostly absorb; blind marking is slow on dense debates (halve the
unit if a passage takes over 10 minutes); ±7% is a first estimate, not a
certificate.

## 8. Proposed: measuring against the expert

These are proposals for Sérgio (19 November 2026). None is decided. They
build on what the runbook already plans: his weekly sample of 30–50
items (D9, open; its recommended mix is the "for the researcher" packets
first, 20 random rulings, 10 agreed records nobody reviewed)
[ORCHESTRATION: 7, D9], worked as one Markdown file a week until the
researcher interface exists, his verdicts recorded as researcher
decisions [ORCHESTRATION: S6, step 5], in about 1½ hours a week
[ORCHESTRATION: 5, The budget].

### (a) A weekly sample stratified by confidence level

Each week's sample is drawn at random within confidence levels, so that
every level gets some of his rulings every week and its reference error
rate grows week by week. A possible split of 40:

| Stratum | Items a week | What he rules |
|---|---:|---|
| `two_readers_agree` statements | 6 | is the speaker right, is the stance right |
| `one_reader` statements | 6 | the same |
| `two_readers_agree` relations | 4 | do the words state it |
| rule decisions (`relations/v1`, `actors/v2`) | 3 | was the rule right |
| `two_readers_agree` tags, one kind in turn | 8 | are the label and mode right |
| agreed excerpts | 2 | are the kind and the span right |
| reviewer rulings, confirmed or rejected | 8 | does he agree with the reviewer |
| stance decisions by `stance/v1` | 3 | is the stance right |

- **Blind.** Items are shown as the agreed-tag sample packets are:
  without the level, the model or the fact that models agreed, with the
  source words around them [TAGGING: Built, not yet measured, E].
- **Researcher packets stay out of the rates.** He works them as now, but
  they were chosen because a reviewer was unsure, not at random.
- **Each week's rulings go into `BASELINE.md`.** The orchestrator adds
  them to the reference column of each level, cumulative, with the
  validation version and the prompt and rule versions the items were made
  with, and an interval. A level with fewer than 30 rulings is shown as a
  count. At 6 a week a level passes 48 rulings in eight weeks (derived).
- If adopted, this replaces D9's mix; D9 is his to decide. Section 9.3
  sets beside it the outside reviewers' budget, which also gives recall
  and high-stakes items their share; D9's recommendation now follows 9.3
  [ORCHESTRATION: 7, D9].

### (b) An expert set per version

About 100 items, drawn at random by confidence level when a validation
version is made, ruled by him once, and frozen with that version (ids
under `data/`; only counts and SHA-256 committed, since the repository is
public). A possible split:

| Stratum | Items |
|---|---:|
| `two_readers_agree` statements | 20 |
| `one_reader` statements | 15 |
| `readers_disagree` statements (A, B or neither) | 10 |
| `two_readers_agree` relations | 10 |
| held relations | 5 |
| `two_readers_agree` tags, 4 of each kind | 20 |
| agreed excerpts | 5 |
| rule decisions | 5 |
| reviewer rulings | 10 |

What it is for:

- **The version's reference rates at a glance**, ruled by the expert on
  the version's own output.
- **A yardstick for the second opinions.** The same items go blind to the
  Claude reviewer and to an outside judge (GPT-6.2 through Codex, as on
  19 November), and each judge's agreement with him is reported. That
  says how far each second opinion can be leaned on where he has not
  ruled.
- **An outside human colleague**, as both outside reviewers suggest, could
  rule the same 100 items once: a second human reading, which no model
  agreement can stand in for, since a model's errors may overlap the
  local models' [OUTSIDE: Where both reviewers say the same thing..., 8].
- **A fixed point.** When a prompt or rule changes, the new version's
  records on the same sources can be set beside the ones he ruled.

The set is about two to three weekly samples' worth of his time (derived
from 30–50 a week). With 10–20 items per level its intervals are wide (0
wrong of 10 is compatible with up to about 28%, computed here): it shows
large differences and calibrates the judges, while the weekly sample (a)
builds the rates. S17 plans Sérgio's gold sample for regression tests
from pilot-v1's sealed part [ORCHESTRATION: S17, The selection]; drawn
there, the expert set belongs to validation-v1 (section 5).

### (c) His own consistency: the ceiling

- **Re-rule a few items months later** (the outside reviewers propose the
  same, Claude with Krippendorff's alpha as the measure [OUTSIDE: Where
  both reviewers say the same thing..., 8]). About 10–20 items he has already
  ruled (from the expert set or the weekly samples), shown again after a
  few months, blind and without his earlier verdict, mixed into a weekly
  sample.
- **His agreement with himself is the ceiling.** No model judge's
  agreement with him can be read as better than his agreement with
  himself, and differences between judges below that ceiling cannot be
  told apart. It is reported per kind of record in `BASELINE.md`,
  section M, with the time between the two rulings.
- **A change of mind is a finding.** An item he rules differently the
  second time points to a definition that needs to be clearer (D5), rather
  than to an error in either ruling.
- **The machinery exists in the plan the other way round.** The runbook
  already proposes seeding one packet in 50 that he has ruled into the
  reviewers' queue, to watch reviewer drift [ORCHESTRATION: S6, Risks].
  The same seeding, aimed at him, gives (c).

What these proposals do not change: the method's decisions. There is
still no human gate before publication, and the review queue is still
worked by Claude Code [CLAUDE.md]. The reference measures how far the
records can be trusted; it does not approve each one.

## 9. Proposed from the outside design reviews

Two outside design reviews (Codex with GPT-6.2, and Claude Opus 5.5 in a
fresh chat) were asked on 19 November how they would build this archive,
without being shown its design. How that was done, and why the
comparison is not blind, is in `OUTSIDE-REVIEWS.md`. What follows is what
they proposed that bears on validation, as **proposals for Sérgio**. None
is decided. [OUTSIDE: …] cites the comparison, a local file
(`README.md`).

### 9.1 A recall audit

Every rate so far is about what was found; nothing measures what the
archive misses (section 2). Both reviewers put this first [OUTSIDE: Where
both reviewers say the same thing..., 1]; the comparison proposes it
before the bulk run [OUTSIDE: Proposals arising, 1]. **The runbook now
plans it in pilot-v1** (section 7; [ORCHESTRATION: S17, The audits]):
blind passages of about 1,500 characters with a strict and a loose match,
and capture recall per stratum. Where the points below differ from S17,
S17 is the plan.

- **Units drawn at random** from the frame: passages, speaker turns in
  transcripts, time windows in recordings. Included on purpose: passages
  where the readers quoted nothing (each run lists them [READING: Checks
  software makes]) and sources that failed to capture or have no text to
  read (the 17 November English order left out 496 with no text
  [ORCHESTRATION: S3, State]).
- **Read blind first.** Sérgio reads the unit before seeing any model
  output and notes what he would record: each statement with its speaker
  and stance, and the terms, practices and arguments in it. Then software
  sets this beside what the archive holds for the same span.
- **Measures:** recall per kind of record (what he noted that the archive
  also holds, of all he noted), with n and interval; and, for sources
  without text, how many hold relevant material, which is a coverage
  measure rather than a reading one.
- **Budget:** a quarter of the weekly checks (9.3), and part of the
  expert set (8 b).

### 9.2 Intervals, and random apart from targeted

Both reviewers ask that every rate carry its n and a 95% interval: Codex
the Wilson interval, Claude the rule of three for zero errors (0 errors in
n checks bounds the error rate at about 3/n). Both ask that random samples
be reported apart from targeted ones [OUTSIDE: Where both reviewers say
the same thing..., 2 and 3]. Proposed:

- **Every proportion** with n and a 95% Wilson interval; with no errors
  in n, also the rule-of-three bound 3/n, which is sensible from about 30
  items. The Wilson interval is now built (`archive/stats.py`, used by
  `scripts/tagging_report.py`) [ORCHESTRATION: S17, State]; the intervals
  in `BASELINE.md` match it.
- **Every figure names its sample kind:**
  - *random*, saying from which frame;
  - *stratified random*, with the weights (the agreed-tag samples took 10
    of each kind, so their overall rate weighs each kind equally, not by
    how common it is);
  - *targeted*: chosen on purpose (dev hard cases, disagreements, the
    calibration's choice by kind and tagger, stance checks);
  - *in-sample*: a rule checked on the very cases it was drawn from;
  - *census of chosen sources*: a count over whole readings of the
    test-set sources, given without an interval.
- **Only random samples estimate a rate for the corpus.** Targeted ones
  show where and how the method fails.
- **Versions compared on the same items are paired:** report the items
  that changed each way (as the calibration comparison does with "ruled
  right, lost" and "ruled wrong, now agreed"), not two intervals.

`BASELINE.md`, section Q, applies this to every proportion in v1 that has
an n.

### 9.3 The weekly budget

Claude's reviewer proposes about half random blind audits, a quarter
recall, a quarter high-stakes items (model disagreements, private
individuals, anything bound for exhibition or teaching). Codex's, of 40: 15
random proposed records, 10 blind readings for recall, 10 hard or
publication-sensitive items, 5 corrections and repeat checks. Both audit
blind: code first, then see the machine's answer [OUTSIDE: Where both
reviewers say the same thing..., 4].

Set beside 8 (a), the first budget could look like this for 40 a week:

| Part | Items | What |
|---|---:|---|
| Random blind audits | 20 | drawn at random within confidence levels: agreed statements 3, one-reader statements 3, agreed relations 2, rule decisions 2, agreed tags 5 (one kind in turn), agreed excerpts 1, reviewer rulings 4 |
| Recall | 10 | random units read blind (9.1) |
| High-stakes | 10 | model disagreements, private individuals, items bound for the demo, exhibition or teaching; the "for the researcher" packets; one or two consistency re-rulings (8 c) |

Only the random part feeds the per-level rates in `BASELINE.md`; the
high-stakes part is targeted and is reported apart. At 3 a week, a level
gathers about 39 rulings in 13 weeks (derived). If adopted, this replaces
both D9's mix and 8 (a)'s split. D9's recommendation now takes this
split: about 20 random records checked blind (pilot-v1 first), 10 blind
recall passages (S17), 10 high-stakes items [ORCHESTRATION: 7, D9]. It is
still Sérgio's to decide.

### 9.4 Publication tiers

The archive decided on 9 November to publish without a human gate, each
decision recorded and undoable [CLAUDE.md]. Claude's reviewer proposes
tiers, each with a stated promise, and the audit table published with
each release [OUTSIDE: Where they differ from the archive's decisions].
They keep the decision (no item waits for a person) and say what each
item rests on. One possible mapping onto today's states:

| Tier | Its promise | Today |
|---|---|---|
| Verified | the researcher checked it | `researcher_verified` |
| Sample-checked | its group's audited error rate has a 95% upper bound below a set threshold (Claude's example: 5%) | a group (kind of record × confidence level × version, perhaps × language) whose random audits by Sérgio pass |
| Provisional | published, its group not yet shown to pass | agreed or one-reader statements, agreed tags and relations, rulings by review or rule, while their group has not passed |
| Disputed | the models or the reviewers disagree | `readers_disagree` ("under review" today [ACCOUNTABILITY: Confidence levels]) |
| Withdrawn | it was published and is no longer held to be right | rejected or undone after a release |

Held records (one-reader relations, one-tagger tags) stay unpublished, as
decided [REVIEW: What waits for review]. The runbook's limit, "a kind
above the agreed rate is not published" [TAGGING: Verification, 4;
ORCHESTRATION: 5, The demo-first route], becomes a visible tier rather
than a silent cut.

What it would cost in audits (computed here): with no errors, a group
needs 60 random audits for an upper bound under 5% by the rule of three
(73 by the Wilson interval), and 30 (35) for 10%; with one error, about
110 for 5% and 53 for 10% (Wilson). No group in v1 would qualify: the
best random sample, 4 of 49 agreed tags wrong under tag-v4, has an upper
bound of about 19% (`BASELINE.md`, section Q), and it is a second opinion.

Codex's reviewer would publish only what the researcher has reviewed. That
contradicts the decision of 9 November and is recorded only
(`OUTSIDE-REVIEWS.md`).

### 9.5 Per-field provenance

Today the archive records state per record: evidence state, review state,
and an assessment with its confidence, readers, proposer and the fields
the two readers differed on [ACCOUNTABILITY: What every record carries;
code: archive/reconcile.py]. Both reviewers propose recording, for each
field, what settled it [OUTSIDE: Where both reviewers say the same
thing..., 6]; Claude would also split confidence into dimensions:
provenance, fidelity to the text, attribution, date, interpretation
[OUTSIDE: New ideas from one reviewer].

- **Each field** (quote, speaker, quoted party, intermediary, stance,
  date, relation type, actor type, term mode) carries its basis: software
  (an exact location, a printed turn label, a role-line rule with its
  version), two models agreeing, one model, the stance pass, the reviewer,
  the researcher.
- **What validation gains:** error rates per field and per basis, for
  example a speaker taken from a printed turn label against one inferred,
  or a stance set by the stance pass against one from the readers.
- The decision chain already keeps each change's previous and new state;
  a per-field basis would need a schema change.

### 9.6 W3C text-quote selectors

Both reviewers propose anchoring each quote as a W3C Web Annotation
text-quote selector (the exact words with a few words before and after)
together with offsets into a named extraction version, and testing that
citations reopen after reprocessing [OUTSIDE: Where both reviewers say the
same thing..., 7].

- Today a usage carries its passage, offsets, page or time and version
  [READING: Checks software makes].
- The words before and after would also settle which occurrence of a
  repeated phrase was meant, the one quote-location gap `BASELINE.md`
  lists (section A).
- **The measure:** after a new extractor version re-extracts a source,
  the share of citations that reopen on the same words, with n and
  interval.

### 9.7 A boundary-case flag

Claude's reviewer proposes a flag in the codebook for contested
categories, such as exploratory or pastoral approaches to gender identity
[OUTSIDE: New ideas from one reviewer]. The archive has met such cases:
"watchful waiting" and Ménard's "écoute prudente" read as criticism by the
12B [MODELS: A narrow stance pass]; where Spiritual Healing, Deliverance
and Pastoral Care divide (D5) [ORCHESTRATION: 7, D5]; developmental-cause
arguments between SSA-Rhetoric and Pseudo-Science, and whether a
Retreat/Bootcamp needs a residential setting [TAGGING: Fifth trial,
"Agreed tags, sampled"].

- A reviewer, Sérgio or a rule on the label marks an item as a boundary
  case.
- Rates are reported with and without boundary cases.
- A boundary case Sérgio himself rules differently over time (8 c) counts
  against the definition, not against either ruling.

### 9.8 Drift alarms without labels

Claude's reviewer proposes alarms that need no human labels: the
two-model agreement rate per batch, the share of unfamiliar terms, the
language mix [OUTSIDE: New ideas from one reviewer].

- **Per batch of the bulk run,** software computes: the readers'
  agreement and dispute rates per 1,000 characters, the taggers' agreement
  per kind, the share of names and terms unknown to the registry and the
  lexicon, the language mix, the unlocated share, and the share of
  passages with no quote.
- **Each is compared with its range on dev and the demo set.** A batch
  outside the range gets extra random audits that week, from the budget of
  9.3, before its records can move to a higher tier (9.4).
- The difficulties register already counts confidence levels,
  disagreements, unlocated quotes and gap passes per run [ACCOUNTABILITY:
  The difficulties register], so most of the numbers exist.
- An alarm is not an error rate. It says where to look.
