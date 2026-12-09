# The review queue

After the two readers, `reconcile` and the relation rules, some records
cannot be published on the models' word alone. They wait in a review queue, which a Claude Code
session works through with a saved prompt, and Sérgio samples. Code:
`archive/review.py`. Prompt: `prompts/review-v3.md`. Command:
`/review-queue` (`.claude/skills/review-queue/SKILL.md`).

## What waits for review

| Kind | What it is | State while waiting |
|---|---|---|
| statement dispute | both readers recorded the same words with a different speaker or opposite stance | both copies `disputed`; neither published |
| relation dispute | the same two names with a different relation type | both copies `disputed` |
| relation held | a relation only one reader proposed (decided 10 Nov 2026) | `proposed` but held: not published until a reviewer confirms it |
| tag dispute | both taggers gave the same label to a statement, one as "uses", the other "describes" | both copies `disputed` |
| tag held | a tag only one tagger gave (decided 12 Nov 2026: reviewed one by one); one packet per speaker, label and mode (at most 8 statements, each ruled on, `except` for those that do not show it); an actor type is one packet per speaker and type | `proposed` but held |
| tag checked | both taggers agree, but the checker (`archive/check.py`) said the statement does not show it | `proposed` but held |
| excerpt held, excerpt checked | the same for excerpts and new terms | `proposed` but held |
| stance check | both taggers say the statement argues for change efforts (SSA-Rhetoric, Pastoral-Coercion, Pseudo-Science, Policy-Resistance), both readers marked it "criticizes"; the stance first, then the tag if it stands | the statement `proposed` |

A term in a statement that does not endorse is never in the queue: its use
is "describes" whatever the taggers said (`docs/TAGGING.md`).

Statements found by one reader only are published, labelled "found by one
reader"; they are not in the queue. Sérgio's weekly sample covers them.

## The loop

1. `python -m archive review prepare` writes one packet per open issue to
   `data/review/open/`. A packet holds the source text around the quotes
   (⟦ ⟧ marks them; pages and times kept), the readings labelled A and B in
   a random order with model names hidden, what differs, who speaks
   elsewhere in the source (statements both readers agreed on), and the
   names and terms the archive already knows in the passage (entity
   registry, lexicon definitions). File names start with a priority:
   1 consequential relations (employment, affiliation, funding, operation,
   co-signing, training), 2 statement disputes and stance checks, 3 other relations, 4 tag
   disputes, items the checker flagged and actor types, 5 other held tags,
   excerpts and new terms. A tag packet shows the statement, the label with
   its definition, what the mode means for that kind of tag, and the words
   the tagger gave; an excerpt packet shows the excerpt as marked, with the
   definitions of all excerpt kinds. Since 28 Nov these are Sérgio's D5
   rulings (`archive/check.py`): a prayer is a prayer script whoever is to
   say it, and any affirming theology is a counter-sermon. Rule by them,
   though the frozen tagging prompt still words both more narrowly.
   Which record and model is A or B is in `data/review/keys/`; the reviewer
   never opens it.
2. In Claude Code, `/review-queue 40` takes the next 40 packets. For each,
   the reviewer writes `data/review/verdicts/<issue>.json`: A, B, neither
   (optionally with the corrected field), or needs_researcher; the words in
   the source that decide it; a reason; a confidence; a pattern tag.
3. `python -m archive review apply` (the command runs it) checks each
   verdict and records it:
   - the deciding quote must be found in the source text, or nothing is
     applied;
   - the records must still be as the packet showed them (not re-read or
     ruled on since);
   - the chosen reading becomes `confirmed`, the other `rejected`; with a
     correction, reading A is edited and confirmed (for a tag the mode, for
     an excerpt its kind); low confidence or needs_researcher changes
     nothing and the packet goes to `data/review/researcher/`;
   - a ruling on an actor type covers each of the speaker's statements in
     the packet, and is stale if any of them changed since.

   Every change is a decision under the reviewer's model name
   (`config/models.yaml`, `review.model`) with the review prompt's version
   and hash, the quote and the reason. A reviewer never sets
   `researcher_verified`.
4. The reviewer writes `data/review/patterns-<date>.md`: recurring mistakes
   with counts and examples, and proposed rule changes. Changes are tested on
   the test set before use; Sérgio decides.
5. Sérgio works `data/review/researcher/` and samples the reviewer's rulings
   with the rest of his weekly sample.

`reconcile` never changes a record a reviewer or the researcher has ruled
on. `python -m archive review undo --run RUN_ID` reverses a whole review run
(each change gets an `undo` decision); the issues come back at the next
`reconcile` and `prepare`. `review status` counts what is open, waiting,
done and sent to the researcher. The difficulties register lists the
rulings and the relations still held.

## Why a reviewer sees what it sees

- **Blind labels.** A and B are shuffled per packet so a ruling cannot lean
  on which model is thought to be better.
- **The text decides.** Context (speakers, known names, definitions) helps
  tell who is who; the ruling must rest on a quote from the source itself,
  and software checks that the quote is there.
- **The lexicon as context, not as evidence.** Definitions and names come
  from the seed vocabularies and the registry; they say what a word means
  and who someone is, never what this source says.
- **"I can't tell" is allowed.** Low confidence goes to Sérgio unapplied.

## Checking the reviewer

`scripts/review_testset.py` lists the packets that touch a test-set
expectation, so a review run can be scored: apply it to a copy of the
database and run `testset score` on the copy.

### First trial (10 November 2026, dev split, prompt review-v1)

The dev split gave 446 packets: 228 statement disputes, 19 relation
disputes, 199 held relations. A fresh Claude Code session, blind to the
test set, to the docs on these cases and to which model wrote which
reading, worked 61 of them with `/review-queue`: the 31 that touch a
test-set expectation and the first 30 of the rest in queue order. It took
11 minutes. Everything ran on a copy of the database.

| Kind | Packets | Ruling |
|---|---:|---|
| statement dispute | 26 | 31B's reading 10, Qwen's 7, both wrong and corrected 9 |
| relation dispute | 7 | 31B's reading 6, to the researcher 1 |
| relation held | 28 | confirmed 11, corrected 2, rejected 15 |

- **Test set:** automatic failures went from 3 to 2. The Stop the Ban stance
  (31B right, Qwen wrong, both disputed) is now settled the right way. No
  touched expectation got worse. The Davidson host check still fails: the
  reviewer set the speaker of the host's story to "unknown" (the captions
  have no labels), which is safe but not what the test set expects.
- **Holding single-reader relations was right:** more than half of those
  reviewed (15 of 28) were rejected.
- **A dispute is not always a choice between two:** in 9 of 26 statement
  disputes both readings were wrong.
- **Neither model is "the right one":** where the reviewer chose a reading,
  it chose each model about equally (17 and 17).
- **Confidence:** 43 high, 17 medium, 1 low; one packet went to Sérgio (a
  lawyer listed under an association in the list of people heard: the rules
  do not say whether a profession under a heading states a relation).
- **Fixed after the trial:** quotes from the context before or after the
  passage are now accepted (3 verdicts were first refused); the context is
  marked clearly; a relation can be reversed (`"reverse": true`; amendments
  "de M. X" were recorded the wrong way round); a confirmed relation
  identical to one already confirmed in the source is folded into it. The
  prompt is now review-v2.

The reviewer proposed seven rules (its patterns note is in the trial
folder, not committed). Sérgio adopted all seven on 10 November; where each
now lives:

| # | Rule | Where |
|---|---|---|
| 1 | Role lines: "Name, role, Organisation", or "Name, role" under a heading naming it, is employed_by; a bare profession states nothing | `archive/rules.py` (software) and read-v5/v6 |
| 2 | Both ends of a relation are names in the text, not a profession, title, description or speaker label | `archive/rules.py` and read-v5/v6 |
| 3 | "Amendement CL34 de M. X" is the amendment authored_by X, not co-signed | `archive/rules.py` (turns the relation round) and read-v5/v6 |
| 4 | The speaker's position on a ban is its own field; software sets the stance from it; criticizing LGBT groups or affirming therapists is not "criticizes" | read-v5/v6 (`ban_position`) and `archive/read.py` (rule `ban/v2`) |
| 5 | "host" and "guest" are not names; a question read out belongs to its sender; a speaker list per recording from Sérgio | read-v5/v6, `archive/read.py`, `python -m archive speakers` |
| 6 | Two names of one speaker are one speaker; an intermediary that is only the hosting site is no difference | reconcile v3 (`archive/reconcile.py`) |
| 7 | Reference-list entries are `cites` relations, not statements | read-v5/v6 |

Also from the trial: "unknown" is no longer an allowed attribution in
read-v5, and a disputed relation whose other copy a rule has settled comes
to the queue on its own.

## Rules before the queue

`archive/rules.py` runs after `reconcile` (the `reconcile` command and
`read --both` run both) on every relation still open. Each ruling is a
decision under `rule:relations/v1` (from 9 December 2026 `relations/v2`, see
*Week-2 rules* below) with the quote, the reason and the rule's
name; a run can be undone with `review undo --run`. A record a reviewer or
Sérgio has ruled on is never touched, and reconcile leaves ruled records as
they are.

| Rule | What it does |
|---|---|
| end_not_a_name | rejects a relation whose end is a profession, title, office or description ("Psychotherapist", "grand rabbin de France", "organisation évangélique"); capitals are not used as evidence in automatic captions; registry entities always count as names; from v2 a web address, an acronym and (in a relation about a work) a title in sentence case are names |
| end_not_in_text | rejects a relation whose end is not written in the passage or the one before, is not a speaker in the source, and is not the document itself (title, publisher, site, file name, first page) |
| role_line | confirms "Name, role, Organisation" and "Name, role" under a list heading as employed_by (and corrects affiliated_with to it); a portfolio ("en charge de la lutte contre…") or an internal body ("membre du bureau national") points to the heading's organisation; when the line names another body, it does not decide |
| profession_only | rejects a relation that rests on a profession alone ("Me X, avocate" under a lawyers' association) |
| speaker_label | rejects a relation that rests on a turn label ("Mme X, rapporteure.") |
| amendment | turns "X co_signatory_of Amendement CL34" into "Amendement CL34 authored_by X"; confirms it when the quote has the "amendement … de M./Mme X" form |
| signer_to_signer | rejects co_signatory_of between two people |

Checked on the read-v4 dev readings (both readers, 10 November):

- **Against the trial's 42 relation rulings:** the same outcome 26 times; the
  same result by another route 6 times (the other reader's affiliated_with
  copy corrected and folded into the employed_by one, where the reviewer
  rejected it); better 4 times (amendments turned round, which the review
  prompt then could not do); the lawyer's packet ("Me X, avocate") rejected
  by the adopted rule (the reviewer had sent it to Sérgio); left to the
  queue 4 times (a
  role naming another body, twice; membership implied by speaking for a
  group; a co-signature). It never contradicted a ruling.
- **The queue:** 446 packets became 368; relation packets 218 became 150,
  and the consequential ones (employment, affiliation, funding, co-signing,
  training) 98 became 39. Statement disputes went from 228 to 218 (reconcile
  v3).
- **The test set:** automatic failures unchanged at 3 (the rules decide
  relations; the three failing checks are about statements). Held relations
  199 became 139.
- **A conflict to settle:** the test set's `fr-p42-no-authorship` forbids
  any authorship relation on pp. 42–43, and rule 3 makes amendments there
  `authored_by` their movers. Today they stay held (one reader), so the
  check passes, but a confirmed one would fail it. Either the expectation is
  narrowed to exclude amendments or the rule stops at correcting the shape;
  Sérgio decides.

On the read-v5 dev readings (11 November) the rules made 158 decisions
(role lines 64, amendments 29, ends that are not names or not in the text
17, turn labels 12, professions 3, folded copies 33). The queue still grew,
to 505 packets, because read-v5 records reference lists as relations (held
when one reader gives them) and because one reader named the French report
by its catalogue title; `docs/MODELS.md` has the figures. Reference-entry
relations (`cites`, and `authored_by` within one entry) are the next
candidates for a rule.

Scale: the dev split is 0.36 M characters; the English corpus is 109 M. At
this rate the full queue would be far beyond what review sessions can work
through, so these proposals matter more than the queue itself: each one
turns a recurring mistake into a rule, and the queue is left with the cases
that need judgement.

Tags add to it. On the tag-v3 dev results (0.40 M characters) the tag and
excerpt packets were 759, about 1.9 per 1,000 characters; with terms the
stance settles left out and held tags grouped per speaker and label, 476
(about 1.2 per 1,000): some 130,000 for the English corpus at today's
agreement. What brings that down is the same
as for relations: rules for recurring mistakes, and better agreement
between the taggers.

```bash
python -m archive review prepare                       # all reconciled sources
python -m archive review prepare --testset --split dev
python -m archive review status
python -m archive review apply                         # after /review-queue wrote verdicts
python -m archive review undo --run run_…              # reverse one review run
```

## Reconcile v4: the week-1 false alarms (26 November 2026)

Sérgio's week-1 sample held six reader disputes, and all six were false alarms
(he answered "both" each time). They were of four kinds. On 26 November he
approved teaching the comparison all four, each measured on dev before it is
adopted. Rule `reconcile/v4` (`archive/reconcile.py`,
`relationship_vocabulary.broader_type`) now agrees two readings when:

| Rule | The two readings | The agreed record says | Why |
|---|---|---|---|
| spelling | one name written two ways: "Julia Serano" / "Juliaserano" (the site's name), "Forgiven Much Ministries" / "forgivenmuchministries.org". The same letters once case, accents, spaces, punctuation and a web address's ending are set aside (at least six), and one of the two is run together | the name written with spaces | how the source writes the person or body |
| own_voice | the source's own words, credited by one reader to its recorded author and by the other to its publisher or site ("David RICH" / "France 24"; an article's authors / its journal) | the author | the readers credit an article's own voice to its byline once they are told it (`docs/AUTHORS.md`), and the test set accepts the byline |
| broader_type | the same two names, employed_by / affiliated_with | affiliated_with | a position in a body is an affiliation with it, so both readers state affiliated_with; employed_by is a stronger claim only one reader makes, and a relation only one reader gives is held until reviewed (10 Nov) |
| broader_type | the same two names, any type that states a relation / other_stated (authored_by / other_stated) | other_stated | the same reasoning; in week 1 and on the glossaries the authored_by reading pointed the wrong way ("Cleo Manago authored_by Same-Gender Loving": the term was coined by him) |

What stays a dispute: own_voice needs a recorded author (`source.author`, from
`archive authors`), and never applies when either reader gives the words as a
quote or a report (direct quote, reported speech, attributed paraphrase), names
a quoted party, or when the quote names the author (a line about the author,
such as the publisher's note on who wrote the piece); opposite stances are a
dispute as before. links_to and co_mentioned say that no relation is stated, so
against any other type they stay disputes, as does a pair where neither type
implies the other (employed_by / operated_by, authored_by / uses_term).

How it is recorded: the primary reader's record stays the agreed one (tagging
and the stance pass read it). When the name or type to keep is the other
reader's, the primary's record gets an `edit` decision under
`rule:reconcile/v4` with the old value; the other copy is folded with a `merge`
decision that names the rule; both carry the quote. `review undo --run`
restores names, types and states; reconciling again changes nothing. The
narrower relation type stays in the assessment's differences and in the folded
copy. The difficulties register has a section for readings agreed by rule.

Also in v4: when one reader gives the same two names more than once, its copy
with the same type is paired first. v3 paired the first copy with matching
names, which could set two different relations against each other.

### Measured on a copy (26 November)

A copy of the archive of 26 November (read-v4, both readers). Baseline: the
copy reconciled with v3, relation rules included (a second v3 run changed
nothing). Packets as `review prepare` counts them.

| | Dev split, 19 sources: v3 → v4 | The 74 read glossaries (no test-set source): v3 → v4 |
|---|---:|---:|
| statement disputes | 293 → 270 | 1,498 → 614 |
| relation disputes | 9 → 2 | 62 → 30 |
| relations held (one reader) | 150 → 150 | 829 → 831 |
| consequential relation packets (priority 1) | 42 → 34 | 124 → 96 |
| all packets | 452 → 422 | 2,389 → 1,475 |

- **Dev**: the 23 own-voice disputes of the S4 gate (46 statements: France 24
  40, Christian Concern 6) all agree, kept with the byline; 6 relation disputes
  agree on affiliated_with, and one more (The Trevor Project: a citation of one
  report against a signature of another) is gone through pairing by type.
  Dev expectations: 88 pass, 5 fail, 14 to judge, before and after; no check
  changed status.
- **Glossaries**: spelling 884 (Julia Serano 850, Forgiven Much Ministries
  34); broader_type 29; own_voice none, because none of the 74 had a recorded
  author: `archive authors` (software) had not been run on them. On a copy where
  it ran, it found three (the Mayo Clinic Proceedings article, Ambassadors &
  Bridge Builders International, bridges-across.org), and own_voice settled 145
  more: statement disputes 614 → 469.
- **Week 1's six**: all six agree under v4: spelling 2, broader_type 2, and the
  two Mayo statements once the article's author is recorded.
- **Pairing by type first** moved 1 pair on dev (above) and 5 relations on the glossaries: 3 pairs that
  v3 had set against each other because their names shared a word ("The Trevor
  Project cites Humanistic and Economic Burden…" against "… co_signatory_of The
  Good Fruit Project") now pair by type; 2 relations are held (one reader)
  instead of disputed.

**Hand check**, of every ruling or a sample, for a real disagreement the rule
would settle:

- spelling: two label pairs, 884 statements; each pair is one name. None.
- own_voice: all 23 dev rulings right (7 are name lines under photographs that
  both readers recorded as statements; the voice is right). In the first
  glossary run one ruling was wrong: an author's note at the end of a
  Whosoever article ("… founded Evangelicals Concerned …"), written about the
  author, went to the author. The rule now leaves a quote that names the author
  as a dispute. With authors recorded, 25 of the 145 checked: all the source's
  own narration.
- broader_type, 35 rulings (6 dev, 29 glossaries): 30 sound, the words state
  an affiliation ("… of EAGLE", "a member of the American Association
  of Christian Counselors", an article's author affiliations); in 8 of these
  employed_by was the more exact reading (founder, board member), so the agreed
  edge is less precise but not wrong. 2 loose ("a graduate of Rosemead School of
  Psychology"; a guest writer for a blog). 3 where the words state no role at
  all (Mike Davidson and IFTCC, and Mike Davidson and Out Loud, in a webinar's
  captions; a person quoted from Campus Crusade's magazine): both readers were
  wrong. A reviewer would probably have rejected both copies; under v4 they
  stand as agreed affiliated_with. The same already happens when two readers
  give the same wrong type, which v3 agrees without review.

Copies kept for a later comparison: `data/scratch/week1-fixes/before.db` (v3),
`after.db` (v4, with a credits run), `after-authors.db` (v4 after the authors
pass on the 74). The credit-line pass Sérgio approved the same day is in
`docs/CREDITS.md`.

## Same-name twins in the registry (rule registry-twins/v1, 30 November 2026)

The Entity Registry has two kinds of record. Curated records come from the
dated seeds and have readable ids (`organization:…`). Reader-made records
(`ent_…`) are made by the readers when a source names something the registry
lacks. When a seed later adds a curated record with exactly the same name,
that name has two records: the readings so far point at the reader-made one,
and `match` fills the curated one. Acronym sheet 2 made three such pairs
(PAHO, EHRC, the Magnus Hirschfeld Foundation); US HHS had one already.

- **The step** (`archive/registry_twins.py`) attaches each reader-made record
  to the curated record of the same normalised name and kind. Everything that
  points at the reader-made record moves to the curated id: usages (the
  entity named, the speaker, the quoted party, the intermediary), relation
  subjects and objects, section speakers, claimants and definitions. The
  columns are read from the schema, so a new one moves too. The reader-made
  record stays, marked superseded. Each attachment is one `merge` decision
  under `rule:registry-twins/v1`, reason "Exact normalised name", with the
  moved rows in its previous state. Rows that reach an attached record later
  (a reading made with older code) follow it on the next run, as an `attach`
  decision.
- **The readers.** `EntityResolver` (`archive/read.py`) prefers the curated
  record when a name is the label of both, so new readings attach to it.
  Labels still come before variants.
- **When it runs.** After the registry additions, in every `archive seed`;
  and alone. A second run does nothing. Undo moves the listed rows back and
  restores the record; an undone attachment is not made again.

```
python -m archive registry-twins --dry-run      # what it would attach, and what it holds
python -m archive registry-twins
python -m archive registry-twins --undo dec_… --reason "why"
```

Only an exact name attaches. The report lists the rest as held, for a ruling:
a name that is only a variant of a curated record (an abbreviation, another
or a former name), the same name of another kind, a name two curated records
share, and a reader-made record with names of its own.

**Dry run on a copy of 30 November** (not run on the live database; wave 1
reads from the main checkout until about 4 December, and Sérgio decides when
it lands):

| Name | Usages | Relations | Claims |
|---|---:|---:|---:|
| U.S. Department of Health and Human Services | 11 | 9 | 0 |
| Equality and Human Rights Commission | 8 | 3 | 0 |
| Pan American Health Organization | 23 | 12 | 4 |
| Bundesstiftung Magnus Hirschfeld | 3 | 2 | 0 |
| **4 twins** | **45** | **26** | **4** |

Held: 11 records, 98 usages. Ten are only variants: ILGA Mundo (20 usages),
LDS Church (17), ECHR (14), Metropolitan Community Church (8), National Centre
for Lesbian Rights (5), PAHO (5, and 7 claims), Universal Fellowship of
Metropolitan Community Churches (4), the bare Department of Health and Human
Services (3; Sérgio held this name on 30 November because it also names other
governments), NARTH Institute (2) and US Department of Health and Human
Services (2). One is another kind: the readers made the European Convention
on Human Rights a law (18 usages); sheet 2 made it a publication. On the copy
the step took 3 seconds, a second run did nothing, undo put the rows back, and
the decision chain verified. `match` recounts the evidence states on its next
run.

**Run on the live database, 3 December** (Sérgio's yes of 2 December, "after
wave 1"; wave 1 ended at 15:39 that day). The merge landed on the working
branch, the tests passed, a copy of the database was kept
(`data/scratch/twins-2026-12-03/before.db`), and the step ran after a dry run:
4 `merge` decisions under `rule:registry-twins/v1`; a second dry run found
nothing; the decision chain verified; `match` ran after it (gate passed).
The demo set's reading of 1 December added two usages to the EHRC twin:

| Name | Usages | Relations | Claims |
|---|---:|---:|---:|
| U.S. Department of Health and Human Services | 11 | 9 | 0 |
| Equality and Human Rights Commission | 10 | 3 | 0 |
| Pan American Health Organization | 23 | 12 | 4 |
| Bundesstiftung Magnus Hirschfeld | 3 | 2 | 0 |
| **4 twins** | **47** | **26** | **4** |

Held: the same 11 records, now 116 usages (ECHR 20, the European Convention
on Human Rights as a law 28, NARTH Institute 4; the rest as above).

Open: whether the variant-only names may attach too. An alternative or
former name the registry lists is close to exact; an abbreviation is not
(see `docs/ACRONYMS.md`), and neither is a name held for context.

## Week-2 rules (9 December 2026)

Sérgio's week-2 sample (answered in the app on 7 December) raised eight
questions, W1–W8, all accepted on 9 December in the decisions doc. Four of
them are software rules over the stored readings, built the same day; no
model is called. Each change is a decision under the rule's name, with the
quote and the reason, and a run can be undone as a whole
(`--undo RUN_ID --reason …`, `archive/rule_runs.py`: records the run made
are rejected, the rest get their previous values back, and a record a
person has ruled on since keeps that ruling). A record a person has ruled
on is never touched, and a second run changes nothing new.

### W7: relations/v2 and a second look at "not a name"

His words: "I think so, this is very vague rulings". In week 2 he agreed
with two relations the end_not_a_name rule had rejected ("Wolpe, J."
authored_by "The practice of behavior therapy"; One by One affiliated_with
the Presbyterian church), and in week 1 with a third (a web address).
`relations/v2` (`archive/rules.py`) counts as names:

- a **web address** ("transgenderni.org.uk", "www.example.org/help");
- an **acronym** ("UN", "ILGA-EUROPE");
- in a relation about a work (authored_by, published_by, cites,
  translates, responds_to), a **title in sentence case** (three words or
  more, the first capitalised: "The practice of behavior therapy").

It also fixes a v1 fault: honorifics and articles were stripped as letters,
not words, so "Presbyterian church" lost its "Pr", "Lancet" its "La" and
"Drescher" its "Dr", and "UN" was read as the French article "un"; those
names then had no capital left. Professions, titles and descriptions are
still rejected ("faux queen", "Psychotherapist").

`python -m archive relook` looks again at every relation v1 rejected as not
a name whose rejection still stands. One v2 would also reject stays
rejected. Otherwise the relation is reopened (an `edit` under
`rule:relations/v2` naming the v1 decision, back to proposed or disputed)
and the v2 rules check it like any open relation: it may be rejected for
another reason, confirmed, or left open for the review queue.

```bash
python -m archive relook --dry-run
python -m archive relook
python -m archive relook --undo run_… --reason "why"
```

### W4: names in one source (names/v1)

The readers cut or shorten names, mostly in captions ("Ella Ros"
for Ella Rose; "Adam" beside "Adam Rodwell"). `archive/names.py`:

- **Speakers.** Within one source (its merged copies too), a reader
  statement's speaker joins the full name another statement of the source
  gives, when exactly one fits: a *first name* (one word, the full name's
  first), or, in captions and transcripts only, a *cut name* (the last word
  cut short by two letters or more). One letter less is an ending, not a
  cut ("Ella Rose" / "Ella Roses"). A full name is two to five
  capitalised words that read as a person's name: no title or role first
  ("Magistrate Example", "Pastor Smith"), no body, event or document word
  ("Revoice Conference", "Catholic Strength Now", "JURY VERDICT SHEET").
  When more than one full name fits ("Paul": Paul Sample and Paul Writer)
  nothing changes and the report lists it. Disputed statements wait for
  review. His note, "always saves the name as we can later check the
  connections": each join keeps the name as written in its decision
  (`new_state.as_written`); `python -m archive names --as-written` lists
  every standing join.
- **Authorship of the document itself** (his item 21). Authored_by
  relations whose one end is the document's title (or main title): one
  written "<person> authored_by <document>" is turned round; for each
  author the source records (`source.author`), the relations naming that
  author are confirmed, one kept and the others folded into it; a relation
  naming several recorded authors in one end ("A; B; C") is split into one
  per author (a relation is made, with the same quote as evidence, for an
  author who has none) and superseded. A relation a person confirmed stays
  as they left it. An author the readings never name gets no relation:
  there is no quote to rest it on. W5 improves the recorded authors, so
  each authorship decision keeps the authors it relied on; when they
  change, the earlier decisions on that source are undone and the source
  is done again.

```bash
python -m archive names --read --dry-run
python -m archive names --read
python -m archive names --as-written
python -m archive names --undo run_… --reason "why"
```

### W2: cited claims and reference entries (citations/v1)

In week 2 he moved the speaker of three statements whose words come from a
cited work: the cited work became the speaker and the citing author the
intermediary (items 1, 2 and 4). `archive/citations.py`:

- **Cited claims.** A reader statement in the author's own voice
  (editorial narration, or the source's claim without a named speaker)
  followed by an author–year citation ("(Kim and Kim, 2021; Power et al.,
  2014)": names and years only, not "(Grand Rapids: Zondervan, 2015)" or
  "(Fall 2016)"), or by a note marker the note resolver (notes/v1) ties to
  one note naming a work. The speaker becomes the citation as written, or
  the note's words; the intermediary the speaker it had; attribution
  `paraphrase_attributed`; the stance is unchanged. Left alone: a quote
  that names the cited author ("Spitzer (2003) found…") or work, which is
  the author's account of it and stays the summariser's (his item 10); a
  statement whose speaker already names the cited author; a note over 400
  characters (it explains more than it names); a marker whose note cannot
  be found (counted).
- **Reference entries.** A reader statement whose words are an entry of a
  reference or resource list, inside a list under a Notes, References,
  Sources or Bibliography heading, or a line shaped as an entry
  ("Surname, I. (1999). Title. Journal, 9(3), 1–2."; "Name, Title (Place:
  Publisher, 1999)"; "Title (2012)" over "Book by …"), becomes, as a note
  does under notes/v1 (`docs/CREDITS.md`), a usage of the entry's words and
  a relation `<this document> cites <the entry>`; an entry notes/v1 already
  recorded is linked, not made again. The reader statement is superseded,
  its decision naming the relation.

```bash
python -m archive citations --read --dry-run
python -m archive citations --read
python -m archive citations --undo run_… --reason "why"
```

### W8 and the weekly results

W8: his verdict on a relation also judges its *stated by*. The weekly
sample always shows who states a relation ("stated by not recorded" when
the readers gave none) and asks: "does the source state this, about these
two, in the marked words, and is it stated by the one named? Your verdict
covers the *stated by* too: if only that is wrong, answer *correct* and
write who states it." The results say so.

W7 also found a scoring fault: a relation a rule rejected is recorded as
rejected, so his *agree* (the source states it) overturns the rule, but
weeks 1 and 2 counted it as right. `scripts/weekly_sample.py` now counts
*disagree* as right there and *agree* or a correction as wrong, and the
results have a table of the rules' rulings, upheld or overturned. A
relation another rule has reopened since is no longer drawn as a rule
ruling.

### Run on 9 December 2026

First on a copy of the live archive, then on the live archive (845 read
sources; report `data/reports/week2-rules-2026-12-09.md`, with ten examples
per rule):

| Rule | Changed | Left alone |
|---|---|---|
| relook (relations/v2) | 614 of the 1,398 standing v1 rejections reopened: 367 web addresses, 128 titles, 110 names v1 had cut ("Presbyterian church", "Labour"), 9 acronyms; then 13 rejected for another reason, 1 confirmed, 600 open for review | 784 upheld (descriptions, professions) |
| names/v1, speakers | 238 statements joined to a full name (25 names; 235 first names, 3 cut names) | 6 names where more than one full name fits (98 statements); 95 disputed statements |
| names/v1, authorship | 172 turned round; 62 confirmed (one per recorded author named), 48 folded, 1 split | 26 ends that are not a person; 239 of 301 recorded authors never named in a reading |
| citations/v1, cited claims | 346 statements now spoken by the cited work (182 author–year, 164 by a note) | 80 the author's own words about a work or their study; 19 whose speaker already named the cited author; 9 naming the cited author or work; 8 long notes; 232 markers whose note cannot be found |
| citations/v1, reference entries | 1,050 statements became 1,044 cites records (541 author–year lines, 490 in note lists, 13 other shapes); 182 were already recorded by notes/v1 and are linked | |

The first live citations run (424 claims) gave the cited work some of the
author's own words about a work ("The findings in this study are in marked
contrast to … another study"); it was undone the same afternoon, before any
review, and run again with those left as the summariser's. Second runs of
each rule changed nothing; undo was tried at scale on the copy; the decision
chain verified after each step.
