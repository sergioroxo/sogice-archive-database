# Tags and excerpts

Tags are made in a separate step after reading, on the readers' statements,
not by the readers (Sérgio, 11 November 2026). The choices below are his
(12 November). How it works in detail is a proposal until it has been
tested on the dev set.

## Decisions (12 November 2026)

1. **Two taggers**: the reading pair, Gemma 4 31B and Qwen 3.8 27B. They
   read best on the test set, are installed, and we know their weak spots.
   Model names are in `config/models.yaml` (roles `tagging` and
   `tagging_second`).
2. **What is tagged**: actor, terms used, tactics, practices, functions.
3. **Harm is not tagged**: how much harm something did is too relative to
   label. Target (orientation, gender identity, minors) is not in the
   first pass either.
4. **Excerpts now**: testimonies, prayer scripts, conversion scripts,
   course structures and counter-sermons are kept whole, for the
   documentary and for teaching.
5. **A verification step**: everything must be checkable against the
   source.

## What tags are for

Tags are how the archive is searched and reused (`docs/PLAN.md`, Purpose):

- find every place a tactic or practice is described;
- show how a term is used, by whom and on which side;
- filter the network and the exhibition;
- pick material for a lesson or a film.

A tag never stands alone. It says something about one statement the readers
have already recorded, with its quote, speaker and stance:

> "In this quote, *speaker X* **uses** tactic Y" or "In this quote, *speaker X*
> **describes** practice Z".

So a tag can always be shown as "Source S states …", like every other record.

## What is tagged

All tags are given per statement. Both taggers see the same numbered
statements, so their answers can be compared one by one.

| Tag | List | Mode |
|---|---|---|
| Actor | Who the speaker is, as the text states it (below) | the speaker **is** it |
| Term used | The lexicon terms software found inside the statement (151,271 matches so far) | the tagger: the speaker's **own word**, or **held at a distance** (quoted, in scare quotes, "so-called", rejected). The lexicon's **uses** then needs a statement that endorses change efforts (below) |
| Cluster | The ontology's 7 clusters, C1–C7 (since tag-v2; tag-v1 offered the 44 tactics) | **uses** (argues this way) or **describes** |
| Practice | 14 (ILGA-Europe aligned) | **uses** (first-hand: does, offers, runs or went through it) or **describes** (reports, explains, promotes or criticises it from outside) |
| Function | 11 of the 12, now defined (slur, euphemism, pseudo-diagnostic…) | **uses** or **describes**, with the words that do it |

**Uses and describes.** A critic who says that a ministry "prays the gay
away" describes a practice, and is never tagged as using it.

**Terms: only an endorsing speaker uses them** (Sérgio, 12 November,
question 1 below: option B). A critic's or a reporter's plain
"conversion therapy" is "describes". The taggers are not asked to judge the
side: they mark only whether the term is the speaker's own word or held at a
distance, which they agree on (90% on dev). Software then sets the use from
the statement's stance, which both readers have already agreed on (view
`term_use`, rule `terms/v1`):

- held at a distance → describes;
- the speaker's own word, in a statement that endorses change efforts →
  uses;
- the speaker's own word in any other statement (criticizes, reports,
  describes, mixed…) → describes.

The taggers' answer stays stored, so the archive can still show who
distances themselves from a word. A stance corrected in review corrects the
use at once. A term in a statement that does not endorse needs no agreement
between the taggers and no review: its use is "describes" whatever they
said (the view's `by_stance`). On the tag-v3 dev results, of 384 agreed term tags, 71 are
held at a distance and 313 are the speaker's own word; 30 of those are in
an endorsing statement, so 30 count as "uses" and 354 as "describes".

A first version also counted a speaker as approving when they endorsed
elsewhere in the same source and criticised nowhere in it. It was dropped:
the readers' stances on statements that are not about change efforts are
not reliable enough (a counter-sermon's statements on inclusive worship were
marked "endorses"), and one organisation can appear under several speaker
labels. A promoter's descriptive sentence therefore counts as "describes";
their endorsing sentences carry the term.

**Actor types.** The tagger gives up to two, only when the text says them:
a job title, a self-description, or a role line ("Alan Chambers, Exodus
president"). A role is usually stated once, so software gives a type it has
found stated for a speaker to all of that speaker's statements in the source,
each citing the same words (rule `tags/v2`, since the second trial).
Agreement and review of actor types go per speaker and type, not per
statement. The list (`seeds/tag_lists_2026-11-12.json`) is for Sérgio to
change:

- **People:** leader or founder, therapist or counsellor, pastor or clergy,
  someone who went through change efforts (by their own account),
  researcher, medical professional, politician or legislator, journalist,
  activist or campaigner, family member.
- **Organisations:** ministry, therapy practice, church or religious body,
  advocacy group, professional body, academic body, media outlet,
  government or parliament, political party.

The ontology's judgement types ("pseudo-professional body", "influencer",
"network node") are not asked of the taggers. They come only from the Entity
Registry, which Sérgio keeps.

**Terms in use**, without a model: software credits each term match inside
a statement to that statement's speaker, with its stance. The tagger adds
whether it is the speaker's own word; software sets the use (above). Matches outside any statement stay
plain matches: they can be searched, but are not credited to anyone.

**Tactics** are not tagged since tag-v2: the families overlapped too much
for two taggers to agree (Sérgio, 12 November). They stay in the
vocabulary, each tied to its cluster, for a later finer pass if needed.

## Excerpts

Some material is used whole, not as a short quote. The tagger names it and
copies its first and last words (at most 12 each). Software finds both in the
section and keeps the exact text between them, with its place in the
preserved copy.

| Kind | What |
|---|---|
| Testimony | A first-person account of going through, giving or leaving change efforts |
| Prayer script | The words of a prayer said for or over someone to change them |
| Conversion script | Scripted steps or dialogue for a session, group or covenant |
| Course structure | A programme's modules, steps or schedule |
| Counter-sermon | Affirming theology that answers change efforts |
| New term | A word or phrase used as a special term that is not in the lexicon (a proposal for the lexicon, never an entry) |

The ontology's other excerpt kinds are already covered:

- numbers are claims;
- network links are relations;
- legislative quotes are statements in legislative sources;
- a term's first use is worked out from dates.

Images and video frames come later, with embeddings.

## Verification

Everything published must be checkable: anyone can go from a tag or an
excerpt to the exact words in the preserved copy, and see who decided it
and how it was checked. Four layers, each recorded on the item:

1. **Found in the source (software).** The statement quote, the cue, the
   term and the excerpt are each the exact slice of the preserved text at a
   recorded place (page or timecode). That copy has a checksum and its
   Wayback link. Anything software cannot find is dropped.
2. **Two taggers.**
   - A tag both give, with the same mode, is kept.
   - A tag only one gives is held.
   - "Uses" against "describes" is disputed.

   Excerpts are paired by overlap, as statements are. Tags on a held or
   disputed statement are held with it.
3. **Checked (the extra layer).** Some agreed items get one more short
   question, from a checker that did not tag them (`archive/check.py`,
   prompts `check-v1` and `check-v2`):
   - every excerpt;
   - every "uses" tag of a cluster or practice: what someone argues or does.

   The checker sees only the item, its speaker and the definition: "Does
   this show X? Answer yes or no, and copy the words that show it." Those
   words must be found inside the item. A "no" sends the item to the review
   queue. Each answer is an audit
   decision on the item: pass, fail, or uncertain (yes, but the words are
   not in the item).

   The checker sees the source's title and the text around a statement
   (prompt `check-v2`). A trial also asks each item about a label it was
   not given (a decoy: another cluster, practice or excerpt kind). A good
   checker says yes to the real labels and no to the decoys. Gemma 4 12B is
   proposed after the dev trial (below).
4. **Review and samples.**
   - Claude Code works the queue (`docs/REVIEW.md`), one item at a time
     (Sérgio, 12 November): every tag or excerpt only one tagger gave,
     every disputed mode, and every agreed item the checker said no to.
     Actor types are ruled on per speaker and type. Nothing in these groups
     is published until a reviewer confirms it.
   - Sérgio samples each week.
   - Each kind of tag gets a measured error rate. A kind above the agreed
     rate is not published until it is fixed.

The products show how far each item got (for example "both taggers, checked,
sampled"), and link it to its source.

## Document tags: software first

| Facet | Where it comes from |
|---|---|
| Genre | The medium, the DOI record (journal article), the kind the titles step names (report, law, letter, statement…), recordings |
| Actor type, religious tradition | The publisher's entry in the Entity Registry; otherwise the actor tags of the source's own voice |
| Country | The organisation's country, not the text's language (ontology rule): the Entity Registry, then fingerprints (a UK charity number means GB). A country-code domain is only a hint, marked inferred. |
| Source stance | From the readings: the stance of the source's own voice (statements by its author or publisher). If it is split, "mixed". |
| Era | The publication date; when there is none, the capture date, marked as such |

What software cannot decide stays empty and goes on a review list for the
researcher interface.

## Records

- Tags go in a table `tag`: the statement (a usage), the concept, the mode,
  the optional cue span, the run and a review state.
- Excerpts go in a table `asset`: the kind, the version and the span in its
  text, the speaker, the run and a review state.
- Each is proposed, compared and checked as recorded decisions, and can be
  undone. Runs record the prompt version and the vocabulary version.

## Time

Measured on dev (trials below): two-thirds of reading time, not the third
to a half first guessed.

- About 430 to 480 hours for both taggers over the English corpus, on top
  of about 700 for reading.
- The checker's short questions on top.

Only one model fits in memory at a time. Tagging follows the reading batch
by batch; the machine time adds up either way.

## Testing

- **Dev expectations.** About 30 tag and excerpt expectations on the dev
  entries, drafted by Claude agents from the stored text and reviewed by
  Sérgio. They include "must not" cases:
  - a critic describing a practice is not tagged as using it;
  - the list of people heard in the French report carries no tags;
  - the Harvest covenant is a conversion script, template wording, not a
    testimony.
- **New holdout entries** get them too.
- **Proposed gate:** every expectation passes on dev and holdout, and the
  check layer's error rate is measured.

## Order of work

1. Tables `tag` and `asset`, the actor list, prompt `tag-v1`, the tagging
   pass and the comparison of the two taggers.
2. Run both taggers on dev, measure time, score against the expectations.
3. The checker: try the candidates on dev.
4. Terms in use and the document tags (software).

## First trial: prompt tag-v1 on dev (12 November 2026)

Both taggers tagged the 15 dev sources' 1,845 statements (73 sections), on a
copy of the archive, with tag-v1: 44 tactics, one actor type per statement.

**Time.** Tagging costs about two-thirds of reading, not a third:

| Tagger | Seconds per 1,000 characters | Tokens per call, in / out |
|---|---:|---:|
| Gemma 4 31B | 8.3 | 7,000 / 1,550 |
| Qwen 3.8 27B | 6.0 | 7,000 / 1,600 |

For the English corpus that is about 430 hours for both taggers, on top of
about 700 for reading: some 47 days of continuous running in all. A third
of each call's prompt was the tactic definitions, which tag-v2 drops.

**Agreement.** Counted per tag:

| Kind | Both taggers | Mode disputed | One tagger only |
|---|---:|---:|---:|
| Actor type | 475 | 0 | 616 |
| Term | 188 | 199 | 13 |
| Tactic | 105 | 3 | 282 |
| Practice | 64 | 3 | 104 |
| Function | 5 | 0 | 67 |

- **Term modes split on question 1 below.** For a critic's plain
  "conversion therapy", one tagger said "uses" and the other "describes".
- **Tactics agreed least.** That is one reason for clusters (question 3).
- **Functions had no definitions.** Almost every function tag came from one
  tagger only.

**Expectations.** 33 of the 52 dev expectations could be scored; the other
19 belong to the four new dev entries, not read yet.

| View | Pass | Fail |
|---|---:|---:|
| What both taggers agree on | 29 | 4 |
| 31B alone | 31 | 2 |
| Qwen alone | 32 | 1 |

What failed in the agreed view:

- Cohen's own story was not kept as a testimony.
- The Exodus "Moving On" programme got no practice that both agreed on.
- The Stop the Ban caption under a name got no actor type.
- One anchor has no statement at all: the readers recorded none there.

## Questions from writing the dev expectations (12 November 2026)

A Claude agent drafted 34 tag and excerpt expectations for 13 dev entries
(`evaluation/tags_2026-11-12.json`), from the stored text, before any
tagging. Writing them raised seven questions. Sérgio settled six the same
day; prompt `tag-v2` and `seeds/tag_lists_2026-11-12.json` carry the
answers.

1. **Is a critic's plain name for the practice "uses"?** No: "describes"
   (Sérgio, 12 November, option B: only a speaker who adopts the term
   approvingly uses it). The taggers keep the question they agree on (the
   speaker's own word, or held at a distance) and software sets the use
   from the statement's stance (above, "Terms: only an endorsing speaker
   uses them"). The options were: A, the speaker's own word whatever their
   side, with the stance showing the side; B, promoters only; C, three
   modes. The dev expectations already fit B. Three holdout expectations on
   terms were written under A, and two of them ask for "uses". They are to
   be re-checked under B by someone who does not tune the taggers. Claude
   saw them by mistake on 12 November, in a listing that was not filtered by
   split.
2. **Advocating a practice** (Claude's choice, on Sérgio's word). For a
   practice, "uses" means first-hand: the speaker or their organisation
   does, offers or runs it, or went through it. Promoting or defending it
   from outside is "describes"; the stance shows that they endorse it.
3. **Overlapping tactics: clusters instead** (Sérgio). The 44 tactics are no
   longer offered to the taggers. They tag the ontology's seven clusters
   (C1–C7), each with its core question and definition. The tactics stay
   in the vocabulary, each tied to its cluster.
4. **Actor types** (Claude, on Sérgio's word).
   - Up to two per statement, each with the words that state it.
   - Ex-gay or ex-trans means "went through change efforts".
   - A board member is a leader.
   - A theologian or ethicist is a researcher unless a religious office is
     stated.
   - A template has no actor type.
   - "Activist or campaigner" is added.
5. **Function definitions** (Claude, on Sérgio's word). All twelve are
   defined. "Disinformation Narrative" is not offered: calling a narrative
   false is a ruling on truth, which the archive does not make. The
   definitions are recorded decisions by the review model, with
   definition source "model".
6. **Conversion script or course structure** (Claude, on Sérgio's word). A
   conversion script holds the words to be said, prayed, vowed or signed.
   A course structure is the outline without the words: modules, steps,
   sessions, schedule, the parts of a group meeting.
7. **New entries for the missing excerpt kinds** (Sérgio: add them). Four
   dev and four holdout entries with prayer scripts, course structures and
   counter-sermons, drafted by a Claude agent; whoever tunes the taggers
   sees only the dev ones.

## Second trial: prompt tag-v2 on dev (12 November 2026)

Both taggers tagged the 18 dev sources that have statements (2,051
statements, the four new entries included), on a fresh copy of the archive.
Prompt tag-v2 carries the answers above: the seven clusters instead of the
tactics, up to two actor types, defined functions, and option A for terms.
The comparisons with tag-v1 below are on the 15 sources both trials tagged.

**Time.** Slower, not faster. The prompt is a seventh shorter, but the
taggers write more: actor types with their words, more cues.

| Tagger | Seconds per 1,000 characters, v1 → v2 | Tokens written, v1 → v2 |
|---|---|---|
| Gemma 4 31B | 8.3 → 9.0 | 113,000 → 125,000 |
| Qwen 3.8 27B | 6.0 → 6.8 | 118,000 → 141,000 |

For the English corpus that is about 480 hours for both taggers (20 days),
on top of about 700 for reading.

**Agreement**, per tag:

| Kind | Both | Mode disputed | 31B only | Qwen only | Share agreed, v1 → v2 |
|---|---:|---:|---:|---:|---|
| Actor type | 456 | 0 | 70 | 460 | 44% → 46% |
| Term | 374 | 17 | 0 | 9 | 47% → 94% |
| Cluster (v1: tactic) | 133 | 15 | 126 | 228 | 27% → 26% |
| Practice | 80 | 2 | 206 | 48 | 37% → 24% |
| Function | 67 | 0 | 34 | 110 | 7% → 32% |

- **Option A settled the terms.** The taggers now agree on 94% of them.
- **The function definitions worked**, from 7% to 32%.
- **Clusters did not agree better than tactics.** The taggers seldom pick
  different clusters for the same statement. They disagree on whether a
  statement shows one at all:
  - Qwen tags statements for a ban, or about the bill, as
    Policy-Resistance, which is the argument against a ban;
  - the 31B tags every general mention of "conversion therapy" as a
    practice described.

**Expectations**, what both taggers agree on:

| Entries | v1 | v2 |
|---|---|---|
| The 13 of the first trial (33 scored) | 29 pass, 4 fail | 25 pass, 8 fail |
| The four new ones (18) | not read yet | 12 pass, 6 fail |

Each tagger alone: the 31B 28 and 13 pass, Qwen 29 and 13. What failed:

- **Nothing to tag.** In three places the readers recorded no statement, or
  the only one is held (Stop the Ban on regret, the Lifebuilders worksheet,
  Church in the Cliff on the programme).
- **Actor types lost.** The 31B gives a speaker's type on each of their
  statements but copies the stating words only where they stand. Software
  dropped the others (362 for the 31B, 309 for Qwen), Justin's included.
- **Organisations.** The 31B gave Exodus International no type; Qwen gave it
  "leader or founder", a type for people.
- **Scare quotes.** The 31B left out "‘conversion therapy’" and
  "‘same-sex attraction’" instead of marking them "describes".
- **Lost with the tactics.** Two expectations asked for the rebranding
  tactic. With clusters, the taggers gave "euphemism, described" and the
  counselling-rebrand practice instead: these fit, but the expectations do
  not list them (for Sérgio's review).
- **Practices missed.** Coast Christian's own programme (both), Brookman's
  ministry (Qwen).
- **Excerpts.** Cohen's story is still not kept. At Coast Christian both kept
  the class schedule as a course structure, but not the parts of a meeting.
  Qwen's testimony of Justin stops early.

**The speaker rule** (software, `tags/v2`) answers the lost actor types.
Applied to the v2 results:

- agreed actor types per statement rise from 456 to 1,738, and Justin's
  expectation passes;
- counted per speaker and type, the taggers agree on 79, the 31B alone gives
  9 and Qwen alone 50;
- it also spreads a tagger's mistakes. Qwen gave Mike Davidson three types
  for organisations, now on each of his 144 statements: they are held, since
  the 31B did not give them. So the review queue shows actor types per
  speaker, not per statement.

## Third trial: prompt tag-v3 on dev (12 November 2026)

Tag-v3 changes the wording only; the lists stay those of tag-v2:

- **Actor types once per speaker**, on their first statement in the
  section, with words from anywhere in the section. Organisations get a type
  for organisations, from the words that say what they are.
- **Terms in quotation or scare quotes** are "describes", never left out.
- **A practice** is tagged only when the statement names or shows what is
  done, not for a general mention of conversion therapy.
- **A cluster** is an argument for change efforts or against a ban. A
  statement for a ban, or about a bill or a vote, shows none unless it
  reports or answers one of those arguments.

Run on the same 18 sources, on a fresh copy, with the speaker rule. Tag-v3
is the default prompt since.

**Time.** Faster: a quarter fewer tokens written, since an actor type is
given once.

| Tagger | Seconds per 1,000 characters, v2 → v3 | Tokens written, v2 → v3 |
|---|---|---|
| Gemma 4 31B | 8.9 → 8.2 | 138,000 → 105,000 |
| Qwen 3.8 27B | 6.6 → 5.7 | 154,000 → 111,000 |

For the English corpus: about 425 hours for both taggers (18 days).

**Agreement**, per tag (actor types per speaker and type):

| Kind | Both | Mode disputed | 31B only | Qwen only | Share agreed, v2 → v3 |
|---|---:|---:|---:|---:|---|
| Actor type | 75 | 0 | 14 | 36 | 57% → 60% |
| Term | 384 | 18 | 0 | 24 | 92% → 90% |
| Cluster | 120 | 10 | 115 | 158 | 27% → 30% |
| Practice | 82 | 5 | 60 | 42 | 25% → 43% |
| Function | 55 | 3 | 37 | 143 | 34% → 23% |

- Actor words that software could not find fell from 362 to 89 (31B) and
  from 309 to 53 (Qwen).
- The 31B no longer tags every mention of conversion therapy as a practice.
- Qwen now gives many functions alone. It still gives people types for
  organisations ("advocacy group" for Mike Davidson).

**Expectations** (52 on dev):

| View | v2 with the speaker rule | v3 |
|---|---|---|
| What both taggers agree on | 38 pass | 37 pass |
| 31B alone | 42 | 43 |
| Qwen alone | 43 | 43 |

- **Now pass:** Breton on detransition; Exodus as a ministry.
- **Now fail:**
  - France 24 on medication: neither tagger gave the medicalisation
    practice;
  - Cohen's self-description: Qwen gave no type;
  - Justin's exorcism: the 31B said "uses" and Qwen "describes", so it is
    disputed. He went through it, so "uses" is right by the prompt.
- **Replies vary between runs.** In the Christian Concern scare quotes, the
  31B gave no answer for the term in the run. Asked again with the same
  section, it marks it "describes", as it should. Temperature 0 does not
  make the replies the same from run to run.

**What this says.** Each tagger alone passes 43 of the 52 expectations, but
what both agree on passes only 37. Most failures in the agreed view are one
tagger missing something the other gave, not a wrong tag. With v3 on dev,
about 580 tags are given by one tagger only (most of them clusters and
functions): far too many for the review queue at the scale of the corpus.
The checker trial below asks whether a third model can settle them.

## Checker trial on dev (12 November 2026)

Two candidate checkers, Qwen 3.6 35B and Gemma 4 12B, each answered 364
questions on the tag-v3 results:

- what both taggers agreed on: 110 cluster and 22 practice "uses" tags, and
  11 excerpts;
- what only one tagger gave: 170 clusters, 28 practices and 23 excerpts, to
  see whether the check could settle those;
- once more for each item, about a label it was not given (a decoy).

Two prompts:

- **check-v1** shows only the statement, its speaker and the label's
  definition.
- **check-v2** also shows the source's title and the text around the
  statement. It says that the whole definition decides, not its first
  line, and asks for one continuous run of words.

| | v1, Qwen 35B | v1, Gemma 12B | v2, Qwen 35B | v2, Gemma 12B |
|---|---:|---:|---:|---:|
| Decoys rejected | 96% | 98% | 88% | 93% |
| Agreed clusters accepted | 52% | 53% | 79% | 68% |
| Agreed practices accepted (of 22) | 12 | 12 | 21 | 17 |
| Agreed excerpts accepted (of 11) | 2 | 6 | 9 | 10 |
| One-tagger clusters accepted | 31% | 34% | 63% | 38% |
| Agrees with Claude's reading of 14 cases | 6 | 6 | 9 | 10 |
| Seconds per question | 0.8 | 0.9 | 1.0 | 1.5 |

The 14 cases are agreed cluster tags that both checkers rejected with
check-v1. Claude judged 8 of them right in their context and 6 weak.

- **Check-v1 judged the statement out of context.** It could not see that a
  question in the French hearing belongs to the debate on gender-affirming
  care. It also read a cluster's first line literally: "banning it isn't
  going to stop people" was not opposing a ban, because it makes no rights
  argument.
- **For excerpts, check-v1 copied pieces joined by "..."**, which software
  could not find. Software now accepts such pieces when each is found, in
  order.
- **Context makes both checkers say yes more often, to decoys too.** Qwen
  35B with check-v2 accepts plainly wrong labels: an exorcism for Brookman's
  ministry, "Pro-Trans-SOGICE" for Cohen.
- **Gemma 4 12B with check-v2 is the better balance.** It rejects 93% of
  decoys, accepts two-thirds of agreed clusters and nearly all agreed
  practices and excerpts, and agrees most with Claude's reading. Proposed as
  the checker (role `checking`), for Sérgio to confirm.
- **No checker can settle what one tagger alone gave.** Gemma 12B accepts
  38% of those clusters, Qwen 35B 63%, and the decoys show how far a "yes"
  can be trusted.

**What one tagger alone gives is reviewed one by one** (Sérgio, 12
November; Claude had proposed keeping it searchable but unpublished, with
samples only). The review queue (`docs/REVIEW.md`) holds:

- every tag or excerpt only one tagger gave; actor types per speaker and
  type;
- disputes, where the taggers gave opposite modes;
- agreed items the checker said no to: with check-v2 about a quarter of the
  agreed clusters, and few practices or excerpts.

On the tag-v3 dev results (18 sources, 0.40 million characters, with the
Gemma 12B check) that was first 759 packets: 628 held tags (50 of them actor
types per speaker), 36 disputes, 39 tags and 1 excerpt the checker flagged,
55 held excerpts and new terms. The changes after the review trial (below)
bring it to 476.

The checker costs little: on dev, about 8 questions per source.

## Review trial on tag packets (12 November 2026)

A fresh Claude Code session, blind to the taggers, the check and this
document, worked 34 tag and excerpt packets from the dev queue with
`prompts/review-v3.md`, on a copy of the archive. The sample was chosen by
kind: 6 actor types, 17 other held tags, 3 disputes, 3 tags the checker
flagged, 5 held excerpts and new terms. It took 5½ minutes for the packets
(7 minutes with reading the prompts); every verdict applied on the first
run, none was low confidence or for Sérgio.

| Kind | Packets | Confirmed | Rejected |
|---|---:|---:|---:|
| Actor type, one tagger | 6 | 1 | 5 |
| Other tag, one tagger | 17 | 11 | 6 |
| Tag dispute | 3 | 2 | 1 (label does not fit) |
| Tag the checker flagged | 3 | 3 | 0 |
| Excerpt or new term, one tagger | 5 | 3 | 2 |

- **Held one-tagger tags are right about half the time** (12 of 23), so
  reviewing them before publication catches real mistakes.
- **Actor types from one tagger are mostly wrong.** Three gave "politician
  or legislator" to French deputies with only the speaker label as words
  (likely true, but the text read does not say it); two gave a TV anchor her
  guest's types from her own introduction of him.
- **Policy-Resistance "describes" on statements for a ban** was wrong all
  three times.
- **The checker flagged three right tags:** speakers against a ban whose
  statement does not name the ban (the section around it does).
- **Rulings the reviewer could not give:** a different label (the right
  practice was Psychotherapy, not Identity Realignment); corrections cover
  only the mode.
- It also found two reader stances to correct: pro-change statements
  against the memorandum of understanding marked "criticizes".

Proposals from the trial, for Sérgio (none adopted):

1. Software rejects an actor type whose words are only the speaker's name
   or a role line about someone else.
2. In a parliamentary record, the members speaking are deputies: a
   software rule from the source type, instead of the tagger.
3. Policy-Resistance "describes" needs words that name the argument against
   a ban.
4. Is affirming theology that never mentions change efforts a
   counter-sermon? The definition says it must answer them.

At this pace (about 10 seconds a packet) the dev queue's 759 tag packets
take about 2 hours of review sessions; the English corpus, about 200,000
packets at today's agreement, some 550 hours. Rules such as 1–3 shrink it
only a little: on dev, actor types (50 packets) and Policy-Resistance
"describes" (39) are 89 of the 628 held-tag packets. Most of the queue is
clusters and functions only one tagger gave; better agreement there is what
would shrink it.

### Changes after the review trial (12 November)

Sérgio asked for better ideas before going further. Measured on the dev
queue, these were made (none changes what is published without review):

- **Terms the stance settles leave the queue.** Under option B a term in a
  statement that does not endorse is "describes" whatever the taggers said,
  so a dispute or a one-tagger answer there needs no ruling. Of the 42 term
  packets, 35 were of this kind (16 of 18 disputes, 19 of 24 held terms). It also fixes one dev
  expectation (a ban opponent's scare quotes, where one tagger had left the
  term out): 38 of 52 dev expectations pass, up from 37.
- **Held tags are grouped per speaker, label and mode**, at most eight
  statements a packet, in text order. Each statement is still ruled on: the
  reviewer lists those that do not show the label in `except`. Half the held
  clusters (138 of 266) were for a label both taggers already agree this
  speaker argues elsewhere in the source; the packet says so.
- **A reviewer can correct the label** to another of the same kind (the
  packet lists them), not only the mode.
- **Stance checks.** When both taggers say a statement argues SSA-Rhetoric,
  Pastoral-Coercion, Pseudo-Science or Policy-Resistance (arguments only
  someone defending change efforts makes) and both readers marked it
  "criticizes", one of the two passes is wrong. The statement's stance goes
  to review first (in a sample of such cases on dev, mostly the readers'
  error: Mike Davidson and Life Builders attacking "LGBT ideology" marked
  "criticizes");
  if it stands, the tag goes to review. Under option B this matters: a wrong
  "criticizes" turns a promoter's own words into "describes". Anti-Gender,
  Anti-Trans/ROGD and Pro-Trans-SOGICE are left out, since critics of change
  efforts for LGB people can argue them (a French deputy for the ban did).

The dev queue's tag side went from 759 packets to 476 (353 held-tag
packets holding 1,812 statements' tags, 20 disputes, 39 checked tags, 56
excerpts and new terms, 8 stance checks): about 130,000 packets for the
English corpus at today's agreement.

**The Qwen MoE as checker, with reasoning on** (Sérgio asked whether it
could do better). The same Qwen 3.6 35B mixture of experts, allowed to
reason before answering (trial role `trial_qwen36_35b_think`), was stopped
after 63 of the 143 agreed items: it took about 22 seconds a question,
against 1.0 without reasoning and 1.5 for Gemma 4 12B, so checking the
corpus would take some 240 hours instead of about 16. On those 63 items it
accepted 51 (without reasoning 52, Gemma 12B 44), and on the 10 of the 14
hard cases it reached it agreed with Claude's reading 8 times, as Gemma
did. Reasoning does not make it stricter, and it is far slower: Gemma 4 12B
with check-v2 stays the proposal.

**Proposals, for Sérgio** (method changes, not made):

1. **Actor types from what the archive knows of the speaker.** Taggers
   give a type from a bare name ("M. Paul Molac" → politician) often, and
   both agree on it; the reviewer rejects it when one tagger alone does,
   since the text read does not state it. Instead: the Entity Registry's
   type when the speaker is in it; members speaking in a parliamentary
   record are politicians (a rule from the source type); the tagger only
   for the rest, and a type whose words are only the speaker's name is
   dropped.
2. **New terms leave the review queue** for a list of lexicon candidates
   that Sérgio works with the lexicon: they are proposals, never published
   as entries (32 one-tagger new terms on dev).
3. **A larger calibration review before the corpus run:** about 150
   packets (half an hour of a review session), to measure per kind and per
   tagger how often one-tagger tags are right. Qwen alone gives most held
   Policy-Resistance (65 of 81), Euphemism (39 of 42) and Pastoral Rhetoric
   (34 of 41) tags; if those are mostly wrong, tag-v4 should say so, or that
   tagger should not give them.
4. **The checker on clusters:** the three flagged clusters in the review
   trial were all right. If the calibration review confirms that, the
   checker keeps practices and excerpts only (39 cluster packets on dev).
5. **Functions from the lexicon.** 138 lexicon terms carry a function
   (SSA: Euphemism); software could add that function to a statement that
   uses the term (36 term uses on dev). Few of the taggers' function tags
   coincide with such a term (7 of 237), so this adds evidence rather than
   replacing the taggers.

## Calibration review (12 November 2026)

Before going further, Sérgio asked for a larger review sample to measure how
often what one tagger gives is right, per kind and per tagger. 150 packets
from the dev queue (the tag-v3 trial, with the Gemma 12B check), chosen by
kind and by tagger, held 638 statements' tags. Three fresh Claude Code
sessions, blind to the taggers, the check and this document, worked 50 each
in parallel with `prompts/review-v3.md`, on a copy of the archive: about 8½
minutes each (some 10 seconds a packet, 25 statements a minute). All 150
rulings applied (one after a fix: a quote taken from a statement listed in
an actor-type packet is now accepted, since those statements are exact
source text). No ruling was low confidence or for Sérgio; 87 of 150 were
medium.

**Tags only one tagger gave**, per statement:

| Kind | Gemma 4 31B alone | Qwen 3.8 27B alone |
|---|---|---|
| Cluster | 16 of 29 right (5 more right after a relabel) | 32 of 49 (1 after a mode change) |
| Function | 12 of 15 | 11 of 26 |
| Practice | 4 of 15 (2 after a correction) | 6 of 11 (1 after a relabel) |
| Actor type (packets per speaker) | 4 of 6 | 4 of 9 |
| Term (endorsing statements) | – | 3 of 3 |

In all, 84 of 148 one-tagger statement tags were right as given, 9 more
after a correction, 55 wrong: **57% right**. Reviewing them before
publication is worth it either way: published unreviewed, more than a third
would be wrong; dropped, the right ones (over half) would be lost. Excerpts from
one tagger: 5 of 9 right (1 more after a change of kind); new terms 6 of 7.

**The other kinds:**

- **Stance checks: 8 of 8 found a wrong stance**, each a defender of change
  efforts marked "criticizes" (three also had the wrong speaker: the host's
  turn given to the guest). All dev readings in this copy are read-v4, the
  reading prompt from before the position on a ban (read-v5) that targets
  this mistake. Under option B the stance now also decides whether a term is
  someone's own, which is a new reason to weigh read-v5/v6 for reading.
- **The checker's flags on agreed clusters were false alarms 10 times in
  12.** On practices, 2 of 4 flags were right (both a wrong label).
- **Disputes:** in 11 of 12 the label fitted and one of the two modes was
  right; in one, neither.

### Could a model's confirmation replace review?

Sérgio asked whether a small model proposing, one family of tags at a time
and with the lexicon, and a bigger model confirming afterwards, would help.
The step it rests on is the confirmation, so it was measured against the
rulings: the same 206 items (one-tagger, disputed and flagged tags of every
kind, both modes, and excerpts) were asked, one yes/no question each
(prompt check-v3, which also covers functions, actor types and
"describes"), of a bigger model that is not a tagger and of a small one:

| Verifier | A "yes" is right | A "no" is right | Of the right tags it accepts | Time, 206 questions |
|---|---:|---:|---:|---:|
| Qwen 3.6 27B (dense, not a tagger) | 79% | 55% | 43% | 13 min |
| Gemma 4 12B | 74% | 54% | 46% | 5½ min |

Against a base rate of 57%, a "yes" adds something, but a "no" is close to
a coin toss, and a "yes" still lets one wrong tag in five through. The
bigger model is hardly better than the small one. **A model's confirmation
cannot replace review** of these tags; at most it can order the queue.

What the design would still bring:

- **Time:** none saved. Reading the text is over half of a tagging run (the
  31B: 520,000 tokens read, 105,000 written on dev), so five one-family
  passes of a model about 2.8 times faster (Gemma 4 12B) cost about as much
  as one of today's taggers, and a confirmation adds about 3 seconds a
  candidate.
- **Recall for the lexicon:** a small model asked which lexicon concepts a
  statement expresses without the exact words (variants, paraphrases,
  translations), with software locating the words, would find what exact
  matching misses. That serves search, not the review queue; it is a
  separate pass worth a trial later (step 4 of the plan, with the
  embeddings).
- **Actor types per speaker**, from the Entity Registry and role lines
  first (proposal 1 above), fits a narrow pass better than the per-statement
  tagger.

### What the reviewers proposed

From their pattern notes (in the trial folder, not committed); for Sérgio:

- **Reading:** defenders who call critics' claims lies, complain of being
  "forced into" affirmation, or give their own worksheet endorse; a Bible
  verse is not a speaker; the host of a captioned recording is one speaker
  (a speaker list for the Strong Support webinar).
- **Tagging (a tag-v4):** an actor type's words may never be the name alone;
  a practice needs a stated method, not a general mention ("conversion
  courses", "ces comportements"); a testimony is first person; a law that
  funds research into a "cure" is not a ban (read-v6 already says so);
  Policy-Resistance needs a ban in view.
- **Vocabulary:** where Spiritual Healing, Deliverance and Pastoral Care
  divide; prayer script against conversion script; ROGD-Frame sits under two
  clusters; Recruitment Frame and Pseudo-Diagnostic overlap.
- **Review tools:** extend the stance check to one-tagger pro-change tags;
  let `except` carry a correction per statement; a way to correct the cue.
  Definitions of the other labels are now shown in packets (all three asked).

### Not yet measured

Tags both taggers agree on are published without review, and this sample
did not include them. Their error rate is the one that reaches the public;
a sample of agreed tags (about 50 packets) is the next measurement.

### Gemma 4 12B as a tagger (12 November)

Would small models do as taggers (Sérgio asked about Gemma 4 E4B and 12B)?
Gemma 4 12B, which is installed, tagged the 18 dev sources with tag-v3 on a
copy (trial role `trial_gemma12b`):

| Tagger | Seconds per 1,000 characters | Dev expectations passed, alone | Agreed with the 31B: clusters / practices / functions / terms |
|---|---:|---:|---|
| Gemma 4 31B | 8.2 | 43 of 52 | – |
| Qwen 3.8 27B | 5.7 | 43 | 29% / 42% / 23% / 86% |
| Gemma 4 12B | 4.9 | 32 | 11% / 13% / 5% / 49% |

Of the one-tagger labels the calibration reviewers kept, the 12B gave 17
of 113. It is hardly faster than Qwen 3.8 27B and would pass far fewer
expectations and multiply the review queue. Gemma 4 E4B (`gemma4:e4b-mlx`,
a 9.5 GB download, not installed) has fewer effective parameters still, so
it is not worth a trial as a tagger. If anywhere, a small model belongs in
the narrow lexicon pass above (concepts written without the lexicon's exact
words), where software and review filter its proposals.

## Built, not yet measured (16–17 November 2026)

A Claude Code session in the cloud built these on branch
`fable/tagging-v4`, from the proposals above. It had no models and no
database, so each has unit tests only. The measurement, with commands and
the table to fill, is in `docs/ORCHESTRATION.md` (S5). Nothing here is
adopted: tag-v3 stays the default prompt until Sérgio decides.

**A. Actor rules (`actors/v2`, software, no model; measured, see "Actor
rules measured" below).** `tag.apply_actor_rules` rejects an actor type
that needs no judgement, before the taggers are compared:

- *another person*: the words begin with the full name of another speaker
  of the source, or of a person in the Entity Registry (after a title of
  address: "Dr X, a psychologist"), or follow that name directly in the
  text, and say nothing of this speaker. First-person words are never
  about another;
- *registry kind*: the Entity Registry knows the speaker as a person and
  the type is for organisations, or the reverse. Speakers are matched by
  name or variant, the whole label first, then the name before a comma.

Words that are only the speaker's own name or label are counted
(`name_only_kept`), not rejected. A word counts against "name only" when
it is a role, profession, title or kind of body (the lists of
`archive/rules.py`), so "Exodus president" and "Core Issues Trust" are not
name-only. Each rejection is a recorded decision by `rule:actors/v2`, with
the words and the reason, and the run can be undone (`review undo --run`). The rules
run with tag-v4, with `tag --actor-rules`, or alone on stored tags with
`tag --rules-only` (no model: measure them on the tag-v3 trial first).
Actor-type packets now show the speaker's Entity Registry entry, as
context. Not built: the rule that members speaking in a parliamentary
record are politicians (proposal 2); it needs a reliable mark of which
sources are parliamentary records.

**B. Prompt tag-v4** (`prompts/tag-v4.md`; same lists as tag-v3, not
longer). What changed: actor words are the words that state the role,
not the name (the name alone only for a member speaking in a
parliament's own debate; changed on 17 November, before any run, after
the actor-rule measurement), and never
about someone else; a practice needs a named or shown method, with
examples of general mentions; a cluster for a ban needs words that report
or answer the argument; Policy-Resistance needs a ban in view, and a law
that funds or orders change efforts is not a ban; a function needs the
words that do it; a testimony is first person; "a tag you are not sure of
is left out".

**C. The checker asks about practices and excerpts only** (`check.SCHEMES`).
`check --schemes cluster practice` asks about clusters again, for trials.

**D. New terms leave the review queue.** They go to
`lexicon_candidates.json` in the queue folder (`review prepare` writes it;
`review candidates` alone): the term, the clause it is in, the source, and
which taggers proposed it, most widely found first.

**E. A sample of agreed tags.** `review prepare --sample-agreed N` writes N
packets (kind `tag_sample`) for random tags both taggers agree on, taken
in turn from each kind. The packet does not say that the taggers agree.
Rulings are applied like any other. Add `--sample-only` and a folder of
its own, so blind reviewers get the sample and nothing else (17 November;
without it the folder also holds the whole queue).

**F. One measurement script.** `scripts/tagging_report.py --db COPY --split
dev` prints agreement per kind (actor types also per speaker and type) and
the queue by kind; with `--calibration DB --runs …` what became of each
tag the calibration reviewers ruled on; with `--sample-folder` the error
rate of agreed tags.

## Actor rules measured (17 November 2026)

Opus on the Mac Studio, on a copy of the tag-v3 trial (`tag-dev3.db`),
with `tag --rules-only` (no model, about a second) and
`scripts/tagging_report.py` against the calibration rulings
(`docs/ORCHESTRATION.md`, S5 step 1).

**`actors/v1` as built failed.** The test was that no actor type the
calibration reviewers ruled right is dropped. It dropped 278 tags they
had ruled on: 163 ruled wrong and 115 ruled right. Agreement per speaker
fell from 60% to 58%. Of its 1,438 rejections, 1,178 came from the
name-only rule, mostly true types whose words were a name: deputies
speaking in the Assemblée nationale report as politicians or legislators,
Harvest USA as a ministry, The Trevor Project as an advocacy group, and a
survivor whose own account, elsewhere in the source, states what he went
through. The calibration reviewer had proposed flagging name-only words,
not refusing the type. The another-person rule matched a name anywhere in
the words, so a speaker who "started Strong Support" lost the type
"leader or founder".

**`actors/v2`.** Name-only words are counted, not refused; another person
counts only when the words begin with that name or directly follow it.
On a fresh copy of the same trial:

| Measure | tag-v3 | + `actors/v1` | + `actors/v2` |
|---|---:|---:|---:|
| Actor tags rejected by the rules | – | 1,438 | 222 |
| Calibration: ruled right, dropped | – | 115 | 0 |
| Calibration: ruled wrong, dropped | – | 163 | 155 |
| Actor types agreed, per tag | 55% | 53% | 59% |
| Actor types agreed, per speaker and type | 60% | 58% | 60% |
| Statements in held-tag packets | 1,812 | 1,438 | 1,628 |
| Actor-type packets | 49 | 38 | 48 |
| Dev expectations: agreed; each tagger alone | 38; 43, 43 | – | 38; 43, 43 |

Every rejection outside the calibration set was read, and all are about
someone else: another member's name given as the words, the president of
an association (Anthony Favier) credited to another speaker, an
organisation's name ("Strong Support") given as a person's role, a girl
the speaker talks about. Two types both taggers gave lose one tagger's
copy this way; the other copy goes to review, so neither type is lost.
The Registry rule never fired on dev.

**What it means.** The rules are safe and small: about a tenth less of the
held-tag load, no change in agreement per speaker. They do not reach the
80% the runbook asks of actor types; that needs tag-v4's wording, the
parliamentary-record rule (members speaking in a parliament's own record
are politicians, D22), or both. Proposal: adopt `actors/v2` alone now
(D4); decide tag-v4 after its dev run.

## Fifth trial: tag-v4 with the actor rules (17 November 2026)

Both taggers with `prompts/tag-v4.md` (as changed on 17 November) on a
copy of the tag-v3 trial (`tag-dev4.db`), the 19 dev entries, the actor
rules `actors/v2` before the comparison, then the checker. Commands:
`docs/ORCHESTRATION.md`, S5 steps 2 and 3. No failures. The tag-v3 column
is the fourth trial with `actors/v2` applied (see "Actor rules measured").

| Measure | tag-v3 + rules | tag-v4 + rules |
|---|---:|---:|
| Actor types agreed, per speaker and type | 60% | 63% |
| Clusters agreed | 30% | 31% |
| Practices agreed | 43% | 40% |
| Functions agreed | 23% | 33% |
| Terms agreed (mode disputes; on endorsing statements) | 90% (18; 2) | 84% (44; 7) |
| Dev expectations: agreed view; each tagger alone (of 52) | 38; 43, 43 | 36; 42, 41 |
| Tag packets in the dev queue | 403 | 347 |
| Statements in held-tag packets | 1,628 | 1,758 |
| Calibration, ruled right: now agreed / lost | 12 / 0 | 123 / 43 |
| Calibration, ruled wrong: no longer given / now agreed | 155 / 2 | 221 / 16 |
| Minutes for the dev entries (31B, Qwen) | 54.9, 38.3 | 47.8, 34.0 |

The checker (12B, practices and excerpts only) asked about 22 agreed
items in 42 seconds and flagged 4 (2 practices, 2 excerpts).

**What changed in the dev expectations.** Agreed view: one gained
(Cohen's actor type), three lost (root-cause theory in Exodus "Moving
on", Breton on "détrans", the Life Builders deliverance prayer, which the
31B now calls a conversion script). Each tagger alone lost one or two
the same way: a neighbouring label or excerpt kind, or Qwen missing
Justin's testimony. This is within the run-to-run variation seen before.

**Terms.** Most new mode disputes are "Conversion Therapy" in statements
that criticise, describe or report: option B makes those "describes" by
the stance, and they never reach the queue. On endorsing statements,
where the mode counts, disputes rose from 2 to 7 (Ex-Gay, SSA: the 31B
"uses", Qwen "describes"). tag-v4 shortened the term lines of tag-v3.

**What it means.** tag-v4 trades recall for agreement. It is about 13%
faster, gives 14% fewer tag packets and moves 123 tags the reviewers had
ruled right from the queue to agreement. But 16 tags ruled wrong are now
agreed (published without review), and 43 ruled right are no longer given
by either tagger: clusters 26, functions 11, practices 6. No actor type
ruled right is lost. Against the runbook's gate (no row worse beyond
noise, a smaller queue, the agreed-tag error rate measured), practices
and terms are worse, the queue is smaller, and the error rate is still
unmeasured: of the tags that became agreed, about 1 in 9 had been ruled
wrong (16 of 139), which is the order of error the sample has to settle.

**Proposal (for D4).** Adopt `actors/v2` now, with tag-v3. Before
deciding on tag-v4, measure the agreed-tag error rate (S5 step 4) on both
copies, `tag-dev3-rules.db` and `tag-dev4.db`, 50 tags each. If tag-v4's
is not higher, adopt it with tag-v3's term lines restored (as tag-v5);
if it is higher, keep tag-v3.

**Agreed tags, sampled (S5 step 4, 17 November).** 50 random agreed tags
from each copy (10 of each kind, `review prepare --sample-agreed 50
--sample-only`), shuffled together and judged by three blind Claude
reviewer sessions with review-v3, then applied (`review apply`).

| Agreed tags wrong | tag-v3 + rules | tag-v4 + rules |
|---|---:|---:|
| All | 5 of 50 (10%) | 4 of 49 (8%); 1 to the researcher |
| Actor types | 3 of 10 | 0 of 10 |
| Clusters | 1 of 10 | 2 of 10 |
| Functions | 0 of 10 | 2 of 10 |
| Practices | 1 of 10 | 0 of 9 |
| Terms | 0 of 10 | 0 of 10 |

With 50 tags each the two rates do not differ beyond chance; both are at
the runbook's 10%. The errors differ in kind. Under tag-v3, actor types:
a member of parliament named without a title, which tag-v3's rules do
not allow but tag-v4's do (the same tag was ruled wrong under tag-v3 and
right under tag-v4 by one reviewer, right under both by another: the
reviewers judge by the rules of the prompt the packet names), and "went
through change efforts" resting only on "struggled with SSA". Under
tag-v4: Policy-Resistance given twice without a ban in view (once to the
defence of a law that orders research into a cure, which tag-v4 itself
says is not a ban), a general religious maxim as Moral-Purity Frame, and
Testimonial Marketing for a story that promotes no programme. Unclear in
the rules: developmental-cause arguments between SSA-Rhetoric and
Pseudo-Science; whether a residential setting is needed for
Retreat/Bootcamp (sent to the researcher).

Outside the tags, the reviewers flagged wrong stances again (defenders of
change efforts marked "criticizes", deputies backing the ban marked
"endorses") and a host's words credited to the guest in the Davidson
interview: reading errors, which matter for D1 more than any tag.

**Proposal (for D4), updated.** tag-v4 does not raise the error rate of
what is published, gives 14% fewer packets and is 13% faster. Adopt its
direction as tag-v5: tag-v4 with tag-v3's term lines restored and the
Policy-Resistance line made stricter, then one dev run (about 85
minutes) and the same report before the bulk run. `actors/v2` now.

## Sixth trial: tag-v5 with the actor rules (17 November 2026)

`prompts/tag-v5.md`: tag-v4 with tag-v3's term rules back (a critic's
plain use is "uses"; a quoted term is "describes", never left out),
Policy-Resistance only against a ban or restriction the statement or its
section names (not the defence of a law that funds or orders change
efforts, not talk of rights and freedom), and functions only about
sexuality or gender. Same length as tag-v3. Same copy, entries, rules and
checker as the fifth trial (`tag-dev5.db`). No failures.

| Measure | tag-v3 + rules | tag-v4 + rules | tag-v5 + rules |
|---|---:|---:|---:|
| Actor types agreed, per speaker and type | 60% | 63% | 63% |
| Clusters agreed | 30% | 31% | 30% |
| Practices agreed | 43% | 40% | 50% |
| Functions agreed | 23% | 33% | 32% |
| Terms agreed (mode disputes; on endorsing statements) | 90% (18; 2) | 84% (44; 7) | 92% (20; 6) |
| Dev expectations: agreed view; each tagger alone (of 52) | 38; 43, 43 | 36; 42, 41 | 38; 44, 41 |
| Tag packets in the dev queue | 403 | 347 | 331 |
| Statements in held-tag packets | 1,628 | 1,758 | 1,918 |
| Calibration, ruled right: now agreed / lost | 12 / 0 | 123 / 43 | 119 / 44 |
| Calibration, ruled wrong: no longer given / now agreed | 155 / 2 | 221 / 16 | 226 / 14 |
| Checker flags (practices and excerpts) | – | 4 of 22 | 4 of 28 |
| Minutes for the dev entries (31B, Qwen) | 54.9, 38.3 | 47.8, 34.0 | 47.6, 34.2 |

**What it means.** tag-v5 keeps what tag-v4 gained (speed, fewer packets,
actor types and functions) and recovers what it lost on terms and dev
expectations; practices agree most often of all three. It keeps tag-v4's
trade-off: about 44 tags the calibration reviewers ruled right are no
longer given by either tagger (mostly clusters and functions: the stricter
rules make both taggers give fewer). The real term disputes on endorsing
statements stay at 6 (Ex-Gay and SSA: one tagger "uses", the other
"describes"). Its agreed-tag error rate was not sampled; it changed only
lines where tag-v4's sampled errors were (Policy-Resistance, functions)
and term lines, where neither prompt had an error.

**Proposal (D4).** Freeze tag-v5 with `actors/v2` for the bulk run, and
measure the agreed-tag error rate on the demo set instead of again on dev
(the dev set has now been used for six tagging trials). Stance: a narrow
pass of its own after reading (`docs/ORCHESTRATION.md`, D1), not more
tagging rules.

**Decided (19 November).** Sérgio left D4 to the orchestrating session:
tag-v5 with `actors/v2` is frozen. It is the default of `archive tag`
(`archive/tag.py`, `DEFAULT_PROMPT`), so no bulk command runs an older
prompt; earlier prompts stay for trials with `--prompt`. Any change from
here is tag-v6, measured on the demo set, not on dev.

## Actor types: one yes/no question with Gemma 4 12B (19 November 2026)

The 437 actor types the calibration reviewers ruled on (200 right, 237
wrong), each put to Gemma 4 12B as one question with the text around the
tagger's words (script `data/scratch/diag/actor_check.py`, not committed;
4 minutes in all).

| Question | A "yes" is right | A "no" is a wrong type | Right types kept | Wrong types caught |
|---|---:|---:|---:|---:|
| t1: do these words state that the speaker is this type? | 83% | 59% | 38 of 200 | 229 of 237 |
| t2: does the text show that the speaker is this type? | 88% | 90% | 177 of 200 | 212 of 237 |
| t2 on the 282 left after `actors/v2` | 89% | 73% | 177 of 200 | 61 of 82 |

t1 asks what `actors/v1` asked and fails the same way: a name alone is
often a right type (a member in a parliament's own debate), so it says no
to almost everything the second tagger gave. t2 asks what the reviewers
ruled on. After the actor rules a "no" from it is right three times in
four and a "yes" nine in ten (base rate 71%): enough to order the queue,
not to reject unseen, since a "no" would lose 23 of 200 right types.

## D5: where the faith practices divide (26 November 2026)

**What the trial showed.** In the tag-v5 dev trial (`tag-dev5.db`) the
two taggers split on 27 of the 57 statements touching Spiritual Healing,
Deliverance, Exorcism or Pastoral Care. Only 2 splits were over which
label; 25 were one tagger giving a practice where the other gave none.
12 of those were general mentions ("thérapies religieuses", "pastoral
help", "church counseling offices") or single lines of a deliverance
worksheet ("2. Child abuse"). The rest were support-group method lines and
an ex-gay testimony about the speaker's own prayer.

**Sérgio's rulings (chat, 26 November).**

1. Divide by what is done. Spirits or "strongholds" cast out, bound or
   renounced: Deliverance. Prayer, anointing or worship asking God to heal
   or change the person: Spiritual Healing. Counsel, accountability or
   church discipline by a pastor, leader or group: Pastoral Care. A
   statement showing two gets both.
2. Exorcism by the source's own word (exorcism, exorcisme, exorcismo,
   Exorzismus), not by "degree of formality", which a tagger cannot see.
   The same act under another name is Deliverance.
3. A person's own prayer or Bible study presented as what changed them is
   Spiritual Healing, mode "uses".
4. A kind or setting named without what is done there is not a practice
   (the term tags record it). A line or heading of a list is not tagged on
   its own: the statement that shows the method is, and a script is kept
   whole as an excerpt.

**Where they live.** Rulings 1–3 are the four definitions in
`seeds/lexicon_additions_2026-11-26_practices.json` (key `redefine`: each
change is Sérgio's recorded edit, with the old wording in the decision).
Ruling 4 is a note shown to the taggers above the practice list, from
`seeds/tag_lists_2026-11-26.json` (key `scheme_notes`; the lists are
otherwise those of 12 November, and `LISTS_SEED` points at the new file).
The prompt is unchanged: tag-v5 stays frozen. The vocabulary text the
taggers read changed, so its hash in each run changes too.

**Not measured.** The examples came from the dev trial, so a dev run would
flatter the rulings, and dev has had six tagging trials. The G1 holdout
run (21 November) came before these rulings, and the holdout is kept for
the next release. The measure is the demo set, with the agreed-tag
sample D4 asked for: practices agreed (50% with tag-v5 on dev) and the
faith-practice splits by kind.

### The rest of D5 (28 November 2026)

Asked the same way, with the tag-v5 dev trial's splits as examples.

| Question | What the trial showed | Sérgio's ruling | Where it lives |
|---|---|---|---|
| Prayer script against conversion script | Both taggers kept the same 4 deliverance-worksheet prayers, one as prayer scripts, the other as conversion scripts, so none were agreed | Any prayer, said over someone or by the person themselves, is a prayer script; a conversion script is the other words to be said, vowed or signed. When both taggers keep the same text, one as each kind, software records it as a prayer script | Rule `tags/v3` in `archive/tag.py` (`compare_source`); the excerpt definitions in `archive/check.py` |
| Counter-sermons | One tagger kept 6 passages of an affirming sermon (worship language, women's poverty, an inclusive church); 1 answers change efforts, and the other tagger kept only that one | All affirming theology counts, whether or not it answers change efforts | The excerpt definitions in `archive/check.py`, which the checker and the review packets show |
| ROGD-Frame under two clusters | Desistance figures ("60 to 90%") got Pseudo-Science from one tagger and Anti-Trans/ROGD from the other | A clinical or statistical claim used against trans identity or gender-affirming care (ROGD, social contagion, desistance figures, the Blanchard typology) is Anti-Trans/ROGD only; Pseudo-Science is for such claims about sexual orientation or change efforts in general. The ontology keeps the cross-reference for the lexicon and network | A note above the cluster list, `seeds/tag_lists_2026-11-26.json` |
| Recruitment Frame against Pseudo-Diagnostic | Recruitment Frame was given 10 times (8 by one tagger), almost never agreed: to a worksheet's "signs of strongholds", which the other tagger called Pseudo-Diagnostic, and to "struggling" said of others, which the other called Euphemism | Recruitment Frame only for words that speak to the reader or listener as someone who needs change; a list of signs or causes, clinical or spiritual, is Pseudo-Diagnostic; "struggling" said of others is Euphemism | Three function definitions, his edits in `seeds/lexicon_additions_2026-11-28_d5.json` |
| The actor-type list | 63% of speaker types agreed with `actors/v2` | Frozen as it is (19 types). A UN or Council of Europe body counts as "government or parliament", its expert as "researcher" or by their role | `seeds/tag_lists_2026-11-26.json`, unchanged |

**D5 is decided** and the tag lists are frozen for the bulk run (gate G1).

**What the frozen prompt still says.** tag-v5 defines the excerpt kinds
itself: a prayer script is a prayer "said for or over someone", a
conversion script includes words to be "prayed", and a counter-sermon is
affirming theology "that answers change efforts". The rulings are applied
after the taggers: `tags/v3` settles the two script kinds when both kept
the text, and the review queue judges one-tagger excerpts by the new
definitions (shown in each excerpt packet). The taggers will keep fewer
counter-sermons than the ruling allows, because they are told to keep
only those that answer change efforts. To collect all affirming theology
the excerpt lines of the prompt must change: that is tag-v6, measured on
the demo set (D4).
