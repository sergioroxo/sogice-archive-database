# Models on the Mac Studio

Checked 9 November 2026 with `python scripts/check_models.py` (full JSON report
under `data/model_check/`, not committed). Model names live only in
`config/models.yaml`; re-run the check after changing it.

## Setup

| Item | Value |
|---|---|
| Machine | Mac Studio M2 Ultra, 64 GB |
| Python | 3.14.7 (Homebrew), venv in `.venv/` |
| Ollama server used | `http://127.0.0.1:11434`, started by the LaunchAgent `com.ollama.server` with `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=0`, `OLLAMA_NUM_PARALLEL=1`. It runs the app's binary as it was when the agent last started: 0.40.3 until 17 Nov 2026, 0.40.12 since (restarted 17 Nov 15:57, not recorded at the time). From 26 Nov every model run stores the server's version in its inputs (`ollama_version`) |
| Client | `archive/ollama.py` (standard library). Every call sends `keep_alive` (0 unless a role keeps the model for its batch); chat calls send `think: false` and a `num_predict` cap; a model past `ollama.unload_above_gb` after a call is unloaded (see the end of this file) |

**The server updates itself.** The Ollama app updates its own binary, and the
LaunchAgent's server picks up the new one at its next start (a restart or a
reboot). On 26 Nov the app on disk was 0.40.18, so the next start moves the
readers from 0.40.12 to 0.40.18. Runs before 26 Nov do not record the version:
those started before 17 Nov 15:57 ran on 0.40.3, later ones (among them the
trials of 17-19 Nov, the glossary readings and the definitions runs of 23-24
Nov) on 0.40.12. Whether to turn off the app's
automatic updates, and when to restart, is Sérgio's decision; before the bulk
run is better than during it.

**Two servers are running.** The Ollama menu-bar app starts a second server
(0.40.18 on 26 Nov) that answers on `[::1]:11434` without the one-model limit. Both
share the same model store, so digests now match. Our config uses
`127.0.0.1`, so the pipeline reaches the limited server. Anything that uses
`localhost` may reach the other one. The check script warns while both run.

## Roles

| Role | Ollama tag | Digest | Use |
|---|---|---|---|
| reading | `gemma4:12b-mlx` (nvfp4) | `117d0d84cf2a` | Bulk structured reading |
| audit | `gemma4:31b-mlx` (nvfp4) | `637cc0ff1570` | Hard cases, audit pass |
| embedding | `embeddinggemma-2:740m` (nvfp4) | `969600645b52` | Search and suggestions only |

Both Gemma models report the `thinking` capability; we switch it off. The
12B model also reports `vision` and `audio`, the 31B only `vision`.

## Results

### Reading and audit (one JSON-schema call on an invented two-speaker passage)

| Model | Time | Tokens in / out | JSON | Quotes located | Speaker + stance right |
|---|---:|---:|---|---|---|
| 12B | 7.4 s | 177 / 88 | yes | 2 / 2 | 2 / 2 |
| 31B | 15.2 s | 177 / 103 | yes | 2 / 2 | 2 / 2 |

The 12B model chose the shortest supporting span ("I believed I was
broken"); the 31B copied the whole sentence. Both are located by
`quote_locator`. Times include loading the model from disk.

### Embeddings

| Input | Works | Vector | Time | Sanity check |
|---|---|---:|---:|---|
| Text | yes | 768 | 2.1 s for 4 (incl. load) | — |
| Image (PNG, base64 in `input[].image`) | yes | 768 | 0.3 s | red image closer to "a plain red image" (0.72) than "a plain blue image" (0.63) |
| Audio (16 kHz WAV, `input[].audio`) | yes | 768 | 1.0 s | spoken sentence closer to its text (0.89) than to unrelated text (0.56) |
| Video (`input[].video`) | **no**: HTTP 400 `input.video not supported` | — | — | — |
| Video as frames (1 fps) + audio track | yes | 768 each | 0.8 s for a 4 s clip | audio track matches the speech clip (≈1.0) |

`ollama show` lists `embedding_length 512` and a 262k context. Both are
misleading: the vectors are 768-dimensional (the configured value) and the
server enforces **8,192 tokens per input**.

### Audio length per input

| Clip | Result |
|---|---|
| 60 s | ok, 0.7 s |
| 300 s | ok, 8.8 s |
| 330 s | fails: 8,254 tokens > 8,192 |
| 400 s | fails: 10,004 tokens |

About 25 tokens per second of audio. **Cut audio into chunks of at most
5 minutes** (`max_audio_seconds: 300`), with timecodes. Video is embedded as
one image per sampled frame plus the audio chunk for the same span.

## Consequences for the pipeline

- Embedding calls use `truncate: false`: an over-long input is an error, not a
  silently shortened vector.
- Video embeddings are a set of frame vectors and an audio vector per span,
  not one vector per clip.
- Reading calls always set `num_predict` (4,096 reading, 2,048 audit) and
  `num_ctx` 32,768 (see `config/models.yaml`).

## Reading baseline (10 November 2026)

Same test for every model: prompt `read-v3`, sections of 6,000 characters,
temperature 0, the 12 short dev entries of the test set (13 sources, 69,351
characters; 30 usage anchors plus the other software checks). Each trial
model read into its own copy of the database (`read --model-role trial_…
--db data/scratch/…`); judged expectations are not counted here.

| Model | Kind | Expectations failed | Quotes located | Speaker filled | s per 1,000 chars | English corpus (109 M chars) |
|---|---|---:|---:|---:|---:|---:|
| `gemma4:12b-mlx` | Gemma 4, 12B dense | 15 | 98% | 97% | 7.0 | ≈ 215 h |
| `gemma4:31b-mlx` | Gemma 4, 31B dense (**chosen**) | 3 | 98% | 97% | 12.9 | ≈ 390 h |
| `qwen3.6:35b-mlx` | Qwen 3.6, 35B mixture of experts | 11 | 98% | 97% | 12.0 | ≈ 365 h |
| `qwen3.8:27b-mlx` | Qwen 3.8, 27.8B dense | 2 | 98% | 97% | 11.9 | ≈ 360 h |

Corpus hours are measured on short pages, which cost the most per character
(each call repeats the prompt). On the three long dev sources the 31B read
at 8.7 s per 1,000 characters (French report 154,499 chars in 23.5 min;
Davidson interview 9.6 min; Trevor report 9.0 min), so the real total should
be lower.

What still goes wrong, by model:

- **12B, Qwen 3.6 MoE:** opposing a ban marked "criticizes"; testimony
  captions credited to the website; quoted parties and intermediaries left
  empty; whole sentences skipped.
- **31B:** the curriculum title page yields nothing; the Stop the Ban site's
  stance; one figure credited to the outlet instead of Le Refuge. On the long
  sources: the French list of people heard (pp. 63–64) became 20
  `affiliated_with` edges ("Name, role at organisation") and 3 stances, and
  in the Davidson captions (no speaker labels) the host's words went to
  Davidson twice.
- **Qwen 3.8 27B:** the Stop the Ban stance; the Le Refuge figure.

### Full dev set, including the long sources

All 16 dev entries (the 13 short sources above plus the French report, the
Davidson interview and the Trevor report; 360,000 characters), same settings.

| Model | Expectations failed | Located quotes | Speaker filled | Long sources, s per 1,000 chars |
|---|---:|---:|---:|---:|
| `gemma4:31b-mlx` | 7 | 810 on the long sources | 98.4% | 8.7 |
| `qwen3.8:27b-mlx` | 6 | 1,116 on the long sources | 99.7% | 8.4 |

Long sources one by one (located quotes, minutes):

| Source | 31B | Qwen 3.8 27B |
|---|---|---|
| French report 4501 (154,499 chars) | 412, 23.5 min | 612, 25.2 min |
| Davidson interview (73,676 chars) | 224, 9.6 min | 287, 8.3 min |
| Trevor report (62,669 chars) | 174, 9.0 min | 217, 7.3 min |

Failures both models share: the French list of people heard (pp. 63–64)
turned into `affiliated_with` edges (31B 20, Qwen 10) and stances; the host's
words in the Davidson captions (no speaker labels) credited to Davidson; the
Le Refuge figure credited to France 24. Only the 31B: no quote for Petit on
p. 49; a Harvest support-group sentence skipped. Only Qwen: the Stop the
Ban stance.

The two are level within noise. Qwen quotes 25–50% more on long sources at
the same speed, and proposes more relations (French report: 94 against 39),
which is more detail but also more to check. The shared failures point at
the prompt and the test set (is a stated role in a list an affiliation?),
not at the model. The 14 judged expectations are not scored yet.

Qwen 3.8 27B and the 31B are level on these sources (2 vs 3 failures out of
about 50 checks is within noise). The 31B reads (Sérgio, 10 Nov). Add a new
model as a `trial_…` role in `config/models.yaml` and run the same test.

### Judged expectations (blind A/B, 10 November)

`scripts/judge_packets.py` wrote one packet per judged expectation (source
text plus both readings, labelled A/B in random order per packet); a
separate Claude agent judged them without the key. Both models pass 8 of the
14. With these verdicts, the whole dev split (88 expectations): 31B fails 13,
Qwen 3.8 27B fails 12.

| | Expectations |
|---|---|
| Both fail (9) | interviewer's question credited to the interviewee (Christian Concern); Chambers quoted by Gagnon given to Gagnon (Eternity); Le Refuge figure credited to France 24; Petit's "pauses" use missing (French pp. 48–49); list of people heard turned into `affiliated_with` edges and stances (French pp. 63–64, two checks); covenant Sample 1 exceptions missing (Harvest); the host's words in the Davidson captions credited to Davidson (two checks) |
| Only the 31B fails (4) | all missed statements: Exodus affiliates continuing; Petit p. 49; Harvest church-discipline exception; MoU para. 6 exemptions |
| Only Qwen fails (3) | "transforming communities" marked as endorsing change; Stop the Ban stance; a pastoral exception missed |

What this says about using two models: the 7 model-specific failures are
what a second model can fix (5 missed statements that the other model
found, 2 stance disagreements a comparison would flag). The 9 shared ones it
cannot: both models make the same mistake, so they agree. Those need prompt
rules (who owns an interviewer's question, nested quotes, a stated role is
`employed_by`, a list of people heard states no stance, unlabelled captions)
and Sérgio's weekly sample. Correct records were never at issue: quotes are
located by software, so a model cannot invent text, only misattribute it.

## Two readers with prompt read-v4 (10 November, evening)

Both models read all 16 dev entries with `read-v4` (the rules for the shared
hard cases); `reconcile` then compared them. Each model's reading was also
scored alone, in a copy of the database with the other reader hidden.

Automatic checks (74 of the 88 expectations):

| Reading | read-v3 failures | read-v4 failures |
|---|---:|---:|
| 31B alone | 7 | 4 |
| Qwen 3.8 27B alone | 6 | 7 |
| Both, reconciled (what would be published) | – | 5 |

Judged expectations (14), blind, three readings shuffled per packet and
judged by a separate agent without the key: each reading fails 3 (read-v3:
6 each). Whole dev split (88 expectations):

| Reading | read-v3 | read-v4 |
|---|---:|---:|
| 31B alone | 13 | 7 |
| Qwen 3.8 27B alone | 12 | 10 |
| Both, reconciled | – | 8 |

Judged failures: all three still give the interviewer's question to Jack
Sterling (Christian Concern) and miss Petit's "pauses" use (French pp. 48–49;
the judge read the criterion as requiring all three uses, a stricter reading
than "keeps the senses apart"). The 31B alone still leaves out the covenant's
Sample 1 confidentiality promise and its exceptions, which Qwen records, so
the combined reading passes. Qwen gives Chambers' words, quoted by Gagnon,
to Gagnon (Eternity), and that one-reader record carries into the combined
reading.

What read-v4 changed:

- **Fixed for both:** the Le Refuge figure is now credited to Le Refuge.
- **Fixed for the 31B:** the list of people heard (pp. 63–64) no longer
  becomes `affiliated_with` edges (it gives `employed_by` from stated roles,
  as the rule says); Petit's p. 49 statement; one of the two Davidson host
  checks.
- **Still shared:** the list of people heard still gets stances (both); the
  host's Pink Therapy remark in the Davidson captions is credited to the
  guest (both).
- **New failures:** the 31B makes Torrents de Vie the speaker of words that
  reach the report only through Petit (p. 42); Qwen turns amendments into
  `co_signatory_of` and `authored_by` edges for the deputies who moved them
  (p. 42), and gives Petit's words after a page break to the rapporteure
  (p. 43).

What reconciling did, against the 31B alone:

- **Removed 31B errors** where Qwen disagreed: the Torrents de Vie line was
  disputed, so it is not published.
- **Added Qwen's misses back:** the Harvest church-discipline exception,
  which only Qwen recorded.
- **Added Qwen's errors:** every failing relation in the combined reading
  (7 records: amendments as `co_signatory_of`, the list of people heard as
  `affiliated_with` and `employed_by`) was proposed by Qwen alone.
- **Held back a correct reading:** the Stop the Ban stance (31B right, Qwen
  wrong) is disputed, so neither is published. That fails the check, but it
  is the safe kind of failure: nothing wrong is said.

Disagreements in the dev set (456 statements in 228 pairs, 19 relation
pairs): 171 on speaker, 128 on stance, 19 on relation type. Of the speaker
pairs, 49 are "unknown" against a name or a site, many from the list of
people heard. The commonest stance clash is criticizes against endorses on
statements that support the ban (49 pairs with the 31B saying criticizes,
which is the rule; 26 the other way): read-v4 says in words that stance is
toward the practice, never the ban, and Qwen often does not follow it.

Relations are where the readers agree least: 81 of 280 published relations
were proposed by both (63 of them `employed_by`); Qwen alone proposed 172,
the 31B alone 27.

Time (current read-v4 runs, 359,859 characters each):

| Model | Total | s per 1,000 chars | long sources | short sources |
|---|---:|---:|---:|---:|
| 31B | 62.4 min | 10.4 | 9.2 | 15.6 |
| Qwen 3.8 27B | 54.2 min | 9.0 | 8.3 | 12.0 |

The longer prompt costs about 20% on short sources (31B 12.9 → 15.6 s). Five
short sources go over 15 s per 1,000 characters for one reader, because each
call repeats the prompt; no source came near the run-time ceiling. Both
readers over the English corpus (109 M characters, about 60 M in short
sources): roughly 700 hours, a month of continuous running.

### Review of disputed and held records (10 November)

With single-reader relations held from publication, the combined reading
fails 3 automatic checks instead of 5. A first blind review of 61 packets by
Claude (`/review-queue`, on a copy of the database) brought it to 2: the
Stop the Ban stance is settled. Where the reviewer chose a reading it chose
the 31B 17 times and Qwen 17 times; in 9 of 26 statement disputes both were
wrong. Details and the reviewer's proposed rules: `docs/REVIEW.md`.

The scorer used to miss relations whose evidence quote had been folded into
the other reader's copy; it now finds relations through any located quote
in the source. The combined figure above (5 before holding) was re-checked
with the fixed scorer and holds.

## Prompt read-v5 and the relation rules (11 November)

Both readers read the 16 dev entries with `read-v5` (the trial's rules:
`docs/REVIEW.md`), on a copy of the database; reconcile v3 and the relation
rules (`archive/rules.py`) then ran on it. The comparison is with the read-v4
readings put through the same reconcile and rules. Each reader alone is
scored in a copy where the other reader is hidden and the rules are applied
again to that reader's records (`scripts/solo_copy.py --rules`). Judged
expectations: four readings per packet, shuffled, two blind judges (seven
packets each) without the key.

| Reading | read-v4 + rules | read-v5 + rules |
|---|---:|---:|
| Both, reconciled: automatic (74) | 3 | 5 |
| Both, reconciled: judged (14) | 2 | 2 |
| 31B alone: automatic | 4 | 5 |
| 31B alone: judged | 3* | 4 |
| Qwen 3.8 27B alone: automatic | 7 | 7 |
| Qwen 3.8 27B alone: judged | 3* | 3 |

\* from the 10 November judging, before the rules; the rules decide
relations only.

read-v5 is not better on the dev set, so read-v4 stays the default.

**What the ban field did.** Software set the stance from the speaker's
position on a ban in 37 of the 31B's statements and 200 of Qwen's. Against
the same quotes read with read-v4, Qwen had given `endorses` to supporters
of a ban 57 times and `criticizes` to its opponents 41 times (stance toward
the ban, not the practice); the 31B 5 times. Stop the Ban now passes, for
both together and for Qwen alone. Disputes on stance alone fell from 57
pairs to 31.

**What went wrong:**

- **A law that is not a ban.** The CNN interview is about repealing a 1950
  California law ordering research into a "cure". Qwen marked Lowenthal as
  opposing "the law", and software made her criticism `endorses`.
- **Descriptions became criticism.** The first mapping (`ban/v1`) replaced
  every stance of a ban supporter, so "la sanction est portée à trois ans"
  (what a bill contains) and "22 states have enacted bans" became
  `criticizes` (about 30 Qwen statements). `ban/v2` keeps describes and
  reports as the reader gave them.
- **A catalogue title as a speaker.** The French report's title in the
  archive is "r4501". The 31B named the report's own text by it 116 times
  (read-v4: never), so 85 of 262 disputed statement pairs are "r4501"
  against the mission or the commission. Without them, disputes would have
  fallen from 218 pairs to 177. 820 sources have no title and many have
  poor ones ("Untitled", "Home", "Accueil").
- **Two 31B slips.** It gives Rod Benson's quote (introduced at the end of
  the unit before) to "unknown", and the MoU's exemption for exploratory
  help `not_applicable`. Qwen gave the exemption `mixed`, but the stances do
  not clash, so reconcile kept the primary reader's.

**Other effects:**

- Fixed for the 31B: Torrents de Vie as the speaker of Petit's words
  (p. 42). The list of people heard gets fewer stances (both together: 3
  forbidden stances became 1).
- "host"/"guest" against a name: 31 disputed pairs became 13. The host's
  Pink Therapy remark still fails: the 31B now says "unknown" instead of
  "guest", Qwen still names the guest. A speaker list for the recording
  (`python -m archive speakers`) is what would settle it.
- Reference lists now give relations: 31B 127 → 228, Qwen 272 → 318. Most
  are held as one reader's (held relations 139 → 223, of which `authored_by`
  69 and `cites` 61).
- The review queue grew from 368 packets to 505 (statement disputes 218 →
  262, held relations 139 → 223); consequential relations 39 → 44.
- Time on the same 359,859 characters: 31B 61 → 74 min (10.2 → 12.3 s per
  1,000 characters), Qwen 54 → 63 min (9.0 → 10.6 s). Both are within the
  15 s budget; the longer prompt costs about 20%.

## Prompt read-v6 (11 November)

`read-v6` keeps read-v5 and adds four short clarifications aimed at its
failures (`docs/READING.md`). Same dev set, same reconcile and rules, and
the narrower ban rule (`ban/v2`). Automatic checks (74):

| Reading | read-v4 + rules | read-v5 + rules | read-v6 + rules |
|---|---:|---:|---:|
| Both, reconciled | 3 | 5 | 7 |
| 31B alone | 4 | 5 | 8 |
| Qwen 3.8 27B alone | 7 | 7 | 7 |

One of the read-v6 failures in each row is `fr-p42-no-authorship`: both
readers now give the amendments as authorship, as adopted rule 3 says, so
the relation is no longer held and the test set's opposite expectation
fails (`docs/REVIEW.md`). Without it, read-v6 fails 6, 7 and 6. The judged
expectations were not run: on the automatic checks alone read-v6 is not
better, so it is not adopted and read-v4 stays the default.

None of the four clarifications did what it was written for:

- **The catalogue title.** The 31B still names the French report "r4501"
  (111 statements) although the prompt now says never to use a file name or
  code: it is what the header calls the report. The fix is the title, not
  the prompt.
- **The law that is not a ban.** Qwen still marks Lowenthal as opposing "the
  law", although the prompt now names a law ordering research into a "cure"
  as the example; its own stance was `criticizes`, and software turned it
  into `endorses`. The 31B said `supports` (the repeal bill), which keeps
  her stance right.
- **Benson.** The 31B still gives his quote to "unknown".
- **The MoU exemption.** Still `not_applicable` from the 31B, which reconcile
  keeps as the primary reader's.

And the new wording moved other things: the 31B now misses Petit's "pauses"
(p. 49) and the Exodus affiliates' continuation, and Qwen gives the
Davidson host's own story to the guest, which carries into the combined
reading.

The readers agree more. Disputed statement pairs: read-v4 218, read-v5 262,
read-v6 198. The "r4501" disputes alone are 78 of the 198; without them the
pairs fall to 120, and those on "unknown" (49 → 22), on host and guest
labels (31 → 8) and on two different names (81 → 57) all fell. Agreement is
not correctness, but it is what makes the review queue smaller: 479
packets, of which 33 consequential relations (read-v4 with rules: 368 and
39). Time: 31B 12.5 s and Qwen 10.7 s per 1,000 characters.

What this says about working with these models: at temperature 0 the
readings are repeatable, but any change of wording moves answers well away
from the passage it was written for, so a dev set of 74 checks can only
tell large effects from small ones. read-v5 fixed two of the cases it was
written for (Stop the Ban, stances on the list of people heard) and broke
three other checks; read-v6 fixed none of its four and broke three.
The gains that held came from software (relation rules, the ban field's
stance rule, reconcile) and from what the readers are told about a source.
The next steps are therefore not a read-v7 but: repair poor source titles
(`docs/FINGERPRINTS.md`), speaker lists for the three unlabelled recordings,
and settling the amendment expectation.

## Claude as a test reader (11 November)

Sérgio decided that open models read, because their readings can be
re-run and checked; Claude is a helper that makes the system better. To
see how far the local readers are from a strong reader, six Claude Code
agents read the dev set exactly as a local model does: prompt read-v4, the
same 73 sections and units, blind to the test set and to every other
reading (`scripts/claude_reader.py`). Their answers were replayed through
the normal reading code, so the quotes were located, the records written
and the rules applied as for any reader, under the role `trial_claude`.
None of it is stored in the archive.

| Reading (alone, with the rules) | Automatic (74) | Judged (14) | Total (88) |
|---|---:|---:|---:|
| Claude (read-v4) | 3 | 0 | 3 |
| 31B (read-v4) | 4 | 4 | 8 |
| Qwen 3.8 27B (read-v4) | 7 | 3* | 10 |

\* from the 10 November judging. Claude and the 31B were judged together,
blind, by one judge.

Claude's three automatic failures are mostly disagreements with the test
set rather than mistakes: it records the amendments as authorship, as rule
3 says (`fr-p42-no-authorship`); it gives Torrents de Vie the words Petit
reads out from its site, with Petit as intermediary, as the prompt's rule
for quotations inside quotations says, where the test set forbids it
(`fr-p42-tdv-not-speaker`, which the 31B also fails); and the check on
pp. 63–64 counts the committee's closing request to adopt the bill, which
falls inside its window. Both conflicts are for Sérgio to settle. Every one
of Claude's 2,250 quotes was located.

Compared quote by quote with the local readers:

- Claude records more: 2,250 statements against 1,354 (31B) and 1,691
  (Qwen); 834 of its statements have no 31B counterpart.
- On the quotes both recorded, the speaker differs from the 31B's in 199 of
  1,416 (mostly "Mme la rapporteure" or the website against the named
  rapporteure) and the stance is opposite in 64; against Qwen, 276 and 172.
- The opposite stances show the readers' confusions the prompt already
  rules on: the 31B marks an ex-gay activist who criticises Exodus's
  president as "criticizes", where the prompt says defending change efforts
  is "endorses"; Qwen marks speeches for the French ban as "endorses".

Limits of the comparison. The agents were not the same kind of reader: one
went back and corrected earlier sections of the Davidson recording after
seeing all of it (a local reader sees one section at a time), and they
checked their own quotes with small scripts. Their readings cannot be
re-run: the hosted model will change. The cost was about 1.26 million
tokens for the 0.36 M characters of the dev set, roughly 3,500 tokens per
1,000 characters; the English corpus alone (109 M characters) would need
some 380 million. So Claude cannot be the reader of record here, and was
not meant to be. What it is good for:

- a reference that shows where the local readers fail and why, by kind,
  across a whole source rather than on 88 checks;
- finding where the test set and the rules disagree;
- drafting corrections that Sérgio checks, as the review queue does now.
  Using its readings as training data for an open model needs a check of
  UiB's agreement with Anthropic first.

## Other open models tried as readers (11 November)

Sérgio asked whether other open models in the Ollama library could help.
Two could read: gpt-oss:20b and Bonsai 2 27B. The others are built for
other tasks: clef-flash and autotrust-jev choose between given options,
mimo-v2.6 writes code, and phonon is text-to-speech.

### gpt-oss:20b

OpenAI's open model (Apache 2.0): a 21B mixture of experts with 3.6B
active, 13 GB. It read the 16 dev entries as the other readers did (prompt
read-v4, the same sections, and the source titles they saw then), in a copy
of the database. It was then scored alone, with the rules
(`scripts/solo_copy.py --rules`).

- **It cannot answer without reasoning first.** With thinking switched off,
  Ollama lets it reason anyway: on a 1,600-character section it spent the
  whole 4,096-token cap reasoning and gave no answer. So its trial role sets
  its own reasoning level (`think: low`) and a cap of 8,192 tokens. Options
  a trial role sets replace the reading ones, and each run records them.
- **At "low" it skips most of the text.** 63 of 88 sections came back
  empty, in 2 to 3 seconds each. On one French section its whole reasoning
  was "Hard. Probably minimal.", followed by empty lists.
- **At "medium" it never finishes.** The same 5,300-character section
  reasoned for 3 minutes and hit a 16,384-token cap with no answer. That is
  34 s per 1,000 characters, more than twice the reading budget.

| Reading (alone, with the rules) | Automatic (74) failed | Located statements | Speaker filled |
|---|---:|---:|---:|
| gpt-oss:20b (read-v4, low reasoning) | 36 | 199 | 77.9% |
| 31B (read-v4) | 4 | 1,354 | 96.5% |
| Qwen 3.8 27B (read-v4) | 7 | 1,691 | 98.2% |
| Claude (read-v4) | 3 | 2,250 | 100% |

The 14 judged checks were not judged: with 36 automatic failures they
could not change the result. gpt-oss:20b is not a candidate reader for
this task. A model that must reason before it answers spends its budget
reasoning rather than copying quotes. The readers that work here answer
directly. Sérgio's conclusion: the 31B stays the best open reader here,
and gpt-oss:20b was removed from the Mac Studio. Its trial role stays in
`config/models.yaml` so the settings behind these figures are on record.

### Bonsai 2 27B

Bonsai 2 27B is a 27B model with ternary weights (8.3 GB). Ollama refused
the download: the model needs a newer Ollama server than 0.40.3, which then ran
the readers. (Correction, 26 Nov: the readers' server has run 0.40.12 since
17 Nov, so the download may now work. Restarting onto 0.40.18 would change
the software under the two readers of record, so that is Sérgio's decision.)
The role `trial_bonsai27b` is ready in `config/models.yaml`.

## Holdout (11 November)

The chosen method was read once on the five holdout entries. It failed 9
of 24 checks (31B alone 7, Qwen alone 6), against 5 of 88 on the dev set.
Two causes are outside the models: copies of a merged work were not read,
and the readers are not told a text's author. Details: `docs/TESTSET.md`.

## A narrow stance pass with Gemma 4 12B (19 November)

D1 option (d): read with read-v4, then set stance in a pass of its own.
Gemma 4 12B answered two questions per statement, without seeing the
readers' stance: the speaker's position toward change efforts in this
quote (for, against, neither) and on a ban (supports, opposes, none).
Software: a ban supported is "criticizes", a ban opposed "endorses", else
the position; two answers that contradict (for and supports) set nothing.
Only endorses, criticizes, not_applicable, unclear and unknown are
replaced. Trial prompt and scripts in `data/scratch/stance` and
`data/scratch/diag/stance_*.py` (not committed); a copy of the tag-v5 dev
database; dev entries only.

| Measure | Result |
|---|---|
| Statements, time | 2,051 in 13 min: 1.9 s per 1,000 characters (reading budget 15 s) |
| Direction differs from the readers' | 52 (2.5%) |
| Of those, the 12B right on Claude's reading | 46 (`disagreements-12b-judged.json`) |
| Calibration stance corrections (8, all "endorses") | 4 right, 3 no direction, 1 wrong (the readers: 0) |
| Test-set stance expectations (41) | 38 pass, as with the readers' stances |

**A second, blind judge.** The 52 went to GPT-6.2 through Codex (19 Nov,
Sérgio ran it): shuffled, with context, the stance definitions and no
labels (`data/scratch/stance/codex-packet.md`, key apart). It gave a side
on 48: the 12B's on 44, the readers' on 4 (exactly four of the six Claude
had given to the readers), and "neither" on the other 4. It never took
the opposite side to Claude's reading. So on two independent readings the
12B is right in 44 to 46 of the 52.

It corrects both reader errors: French deputies backing the ban, marked
"endorses" because they endorse the bill, and defenders who attack "LGBT
ideology", affirming therapists or critics (Davidson, Strong Support,
Life Builders, Sennitt, Sterling), marked "criticizes". Five of its six
errors are defenders read as critics, in coded language: rights talk ("a
threat to our fundamental human rights"), "watchful waiting", Ménard's
"écoute prudente". The sixth is Chambers' 2013 apology read as a defence.
A first software rule let the ban answer win: Richard Cohen supports a
California law that funds research into "healing", so the 12B answered
"for" and "supports", and all 20 of his statements turned "criticizes".

**With the Entity Registry as context (same day).** Each speaker the
readers' relations link to organisations got a note, e.g. "Mike Davidson
(registry: linked to Core Issues Trust; Out Loud; Strong Support)": 31 of
141 dev speakers, organisations only, no descriptions (a description such
as "pro-SOGICE" would give the answer). The prompt says the note tells who
they are, not what they say here. Same time per character.

| Measure | 12B | 12B + registry note | Both runs agree |
|---|---:|---:|---:|
| Direction differs from the readers' | 52 | 58 | 43 |
| Of those, the 12B right on Claude's reading | 46 (88%) | 48 (83%) | 39 (91%) |
| Calibration stance corrections, of 8 | 4 | 5 | 4 |
| Test-set stance expectations, of 41 | 38 | 38 | 38 |

The note does not help. It fixed one rights-language error ("a
totalitarianism … will take away fundamental human rights") and gave no
direction on two of the old errors, but four of the six old errors stayed,
and it made six new ones, half of them Davidson's own statements read as
criticism. What changed most is which statements disagree at all: 9 of
the 52 went, 15 came. A small change to the prompt moves the 12B on
borderline statements, so one run's answer is not stable.

**Built (19 Nov, evening).** The pass is `archive/stance.py` with rule
`stance/v1` (`docs/READING.md`, "The stance pass"). On a fresh dev copy:

- it reproduces the trial's answers;
- it sets 54 stances (the 67 the two models agree on, less 13 already
  ruled on by a reviewer);
- it sends 65 statements to review as stance checks;
- it records, but does not queue, 117 cases where only Qwen gives a side
  to a statement the readers marked as having none;
- the dev score is unchanged.

**A second model: Qwen 3.8 27B (same day, same prompt as the 12B).**
3.3 s per 1,000 characters (22 min on dev). Qwen is also the second
reader, but here it answers the narrow question without seeing any stance.

| Measure | 12B | Qwen 3.8 27B | 12B and Qwen agree |
|---|---:|---:|---:|
| Direction differs from the readers' | 52 | 128 | 45 |
| Of those, right on Claude's reading | 46 | (sample of 20 of Qwen's own 83: all plausible) | 45 |
| Of those, Codex sides with the pass / the readers / neither | 44 / 4 / 4 (of 52) | – | 43 / 0 / 2 |
| Calibration stance corrections, of 8 (wrong) | 4 (1) | 7 (0) | 4 (0) |
| Test-set stance expectations, of 41 | 38 | 38 | 38 |

Where both models give the same direction against the readers, every one
of the 45 is right on Claude's reading and Codex never sides with the
readers: the 12B's six errors all drop out, because Qwen disagrees with it
on each. Qwen alone finds much more: 83 more statements, nearly all
defenders the readers marked "criticizes" (Davidson criticising the
Memorandum and the Royal College, Strong Support, an opponent of the
French bill such as Breton on its drafting). In the sample of 20 none is
plainly wrong; three are procedural remarks by Breton where "neither"
would also be defensible. Qwen also gives a side to many statements the
readers had as not applicable (139 on dev); those were not judged.

**What it means.** A fast model on one narrow question is worth having:
the disagreements are few and mostly the readers' errors, so they make a
short stance-check queue. Two independent answers that agree are better
than one (91% on the 43 where two 12B runs agree; 45 of 45 where the 12B
and Qwen agree). A design that follows: the 12B and Qwen answer the
narrow question; where both give the same direction against the readers,
software sets the stance (a recorded decision, undoable); where only one
does, a stance check goes to review (90 packets on dev, mostly right
flips, so quick). Machine time for the English corpus: about 58 h for the
12B and 100 h for Qwen, against about 590 h for reading with both readers
(`docs/ORCHESTRATION.md`, S3) and 425 h for tagging. The registry note is not worth
adding. The coded statements it misses are in an automatic transcript
of a podcast, where the speaker's side is already plain from the text.

## OLMo 3.1 32B as a reader (27 November)

D35 (a): OLMo 3.1 32B Instruct is Ai2's open model (Apache 2.0, with its
training data, code and papers released). It was tried as a reader the way
the other readers were: prompt read-v4, the reading settings, the 14
sources of the 13 short dev entries (110,195 characters), in a copy of the
database (`data/scratch/olmo-trial/`), model jobs through
`scripts/ms_job.sh`. Ollama has only a GGUF build (Q4_K_M, 19.5 GB; the
readers run MLX builds). Every run recorded the server version (0.40.12).
Its trial role allows 60 s per 1,000 characters: at the readers' 15, a
short source was stopped half read.

Each reading was scored alone and in pairs, all built the same way from
the same copy (`scripts/solo_copy.py --rules`, with `--with` for a pair:
the two are reconciled, every other reader hidden, then the relation
rules). Stance pass not run; the same for every copy. 67 expectations on
these entries, 9 of them judged (not judged here), so 58 automatic.

| Reading | Automatic (58) failed | Quotes located | Speaker named (located statements) | s per 1,000 chars | Tokens per s | English corpus (192.5 M chars) |
|---|---:|---:|---:|---:|---:|---:|
| 31B alone | 5 | 99.7% | 99.2% | 12.0 | 53 | ≈ 640 h |
| Qwen 3.8 27B alone | 2 | 99.8% | 99.2% | 11.5 | 77 | ≈ 615 h |
| OLMo 3.1 32B alone | 12 | 89.0% | 86.3% | 48.4 | 21 | ≈ 2,590 h |
| 31B + Qwen (the readers of record) | 2 | | | | | |
| OLMo + Qwen | 7 | | | | | |
| 31B + OLMo | 5 | | | | | |

Corpus hours at the short-page rate, as in the 10 November table; long
sources cost less per character, so all three are high, but the ratio
holds: OLMo needs about four times either reader's time.

What goes wrong with OLMo:

- **It copies carelessly.** 109 of its 990 quotes could not be found in
  the text (each reader: 2). Of the 109, 58 differ from the text only in
  punctuation, 6 join two passages, 42 leave out or change words, and 3
  are reworded. Nothing located is wrong (software stores the source's own
  slice), but the statements behind the 109 are lost.
- **It leaves the speaker open or decorates it.** 14% of its located
  statements have no speaker ("unknown", "implied by context"), against
  1% for each reader: Favier's words (France 24) and the Church in the
  Cliff narration among them; a board member's words go to Exodus. Named
  speakers carry roles in the name ("…, interviewee", "Stop The Ban
  (publisher)").
- **Testimony captions go to the website** (two on Stop the Ban), as
  with the 12B and the Qwen 3.6 MoE on 10 November. The
  campaign site's helpline notice goes to Justin, and Justin's account of
  the exorcism is missed.
- **Stances:** Benson's mixed position becomes criticism; Sterling, who
  opposes the ban, is marked as criticising; Brookman's defence of
  continued ministry goes to the outlet (Eternity) or is a paraphrase.

It finds more relations (179 against 60 and 119), which the rules then
sort; they were not judged.

**What it means.** OLMo is not a candidate to replace either reader: alone
it fails 12 checks against 5 and 2, paired with Qwen 7 against the current
pair's 2, at four times the machine time. Its open training data is still
useful in another way: the next section. The four long dev sources (about
594,000 characters, roughly 6 to 8 more hours at its speed) were not read;
the short-source result already decides. Whether OLMo replaces a reader is
Sérgio's decision. He had the model and the six scoring copies removed
from the Mac Studio the same day (27 Nov; the readings stay in
`data/scratch/olmo-trial/olmo-dev.db`); its trial role stays in
`config/models.yaml` so the settings behind these figures are on record.

Not tried (Sérgio, 27 Nov: not needed now): OLMo 3.1 32B Think, the
reasoning version (gpt-oss showed that a reader that must reason first
spends its budget reasoning, and OLMo already writes 21 tokens a second),
and `inkling-2-mini` from the Ollama library.

## OLMo's training data (26-27 November)

OLMo's training data, and other open corpora, searched for the lexicon's
terms, and an estimate of how much of each is SOGICE material:
`docs/TRAINING_DATA.md`.

## Vision: the readers copying hard pages (5 December)

Sérgio asked on 5 Dec whether the readers could have vision. They already
have it: `/api/show` lists `vision` for both readers, so nothing was
downloaded. This trial asks a narrower question. Does a reader looking at
a page image make better text than Tesseract, which `archive ocr` has used
since 26 Nov? And for which kinds of document?

**How it fits the rule.** Models quote and software locates, so a model
reading an image cannot quote from it. Vision fits as a step before that.
The model copies the page word for word, and the copy is stored as a new
version of the source with route `transcription`, as `archive ocr` stores
its copies. That copy is then read like any other text. Nothing was stored
in this trial.

**Method.** 18 pages from 15 documents, listed in the table below. PDF pages
were rendered with `pdftoppm` at 150 dpi; the two small journal pages were
rendered at 200 dpi, so the long side is about 1,700 pixels. Image files
were used as they are. Each reader copied each page once with prompt
`transcribe-v1`: thinking off, temperature 0, at most 4,096 output tokens
(the longest reply was 1,065). The jobs went through `scripts/ms_job.sh`
on the readers' server (0.40.12).

The "Tesseract" column is the text the archive has for that page now:

- the page of the stored OCR copy (OCRmyPDF with Tesseract);
- for the BACP MoU, its born-digital text (pdftotext);
- for the three image files, which are not sources yet, Tesseract run on
  the image.

**How errors were counted.** A Claude agent made a reference copy of each
page from the page image. Where all three versions agree, those words were
taken as right. Every disagreement was looked up on the image, zoomed in.
Words were compared in lower case, without punctuation, with hyphenated
words joined (so a line-end hyphen is not an error) and with fill-in
blanks left out. An error is a wrong, missing or invented word.

A *jump* is a place where a version's text moves to another part of the
page or comes back. Two jumps on a poster or a spread can be a fair order
of its blocks. Many jumps mean that lines from different columns were
mixed together.

The script is `scripts/transcribe_trial.py` (`baseline`, `run`, `score`).
Pages, copies and references are in `data/scratch/vision-2026-12-05/`
(not committed).

**What the material turned out to be.**

- **The ILGA-Europe Ukraine report** (`src_e07ae4d9089770ad`) is not a
  scan. The Wayback capture stored on 30 Nov (taken 29 May 2022) is exactly
  1,048,576 bytes. The file it comes from is a 56-page linearised PDF of
  2.9 MB, so the capture stops at 1 MiB. Poppler, qpdf and Ghostscript
  find no page in it. Neither OCR nor vision can help: it
  needs a complete copy (another capture, or ILGA-Europe's current site).
  That is a fetch, and Sérgio's call.
- **The "3 OCR copies still poor" are two files.** pfox.org's `couple.pdf`
  (`src_81af1814071f63fa`) and Squarespace's `Marriage-poster.pdf`
  (`src_4a9f807c8fd93cb1`) are the same bytes: a banner. The third is
  pfox.org's `rainbow.pdf` (`src_fb1fd7204e4a5810`), a small graphic.
  Tesseract's copies have 72 letters and none.
- **Two columns.** The BACP MoU is the case the test set names. Two
  journal scans first taken for two-column pages are one column; they are
  kept as clean-scan controls. Three scans with columns or boxes were
  added from the OCR copies: a Desert Stream magazine page, a Spanish Love
  in Action testimony and a leaflet spread from the Smithsonian folders.

Each cell gives errors, with jumps in brackets. Seconds are per page,
without the model's one-time load (6-11 s).

| Page | Words | Tesseract | 31B | Qwen 3.8 | Seconds: Tesseract / 31B / Qwen |
|---|---:|---:|---:|---:|---|
| Banner, photo and display type (`couple.pdf` = `Marriage-poster.pdf`) | 17 | 7 (0) | 0 (0) | 0 (0) | 0.2 / 4.8 / 5.8 |
| Graphic with a slogan (`rainbow.pdf`) | 3 | 3 (0) | 0 (0) | 0 (0) | 0.1 / 4.6 / 4.2 |
| Film advert (`src_094dc17b117df22b`) | 67 | 12 (0) | 0 (0) | 1 (0) | 0.2 / 6.5 / 6.7 |
| Course certificate, script title, signatures (`src_d347d5d64992ab5e`) | 70 | 20 (0) | 0 (0) | 1 (0) | 0.5 / 10.1 / 11.8 |
| Magazine: pull quote in display type over a photo (`src_ca6f02f340ff0441` p. 2) | 34 | 24 (0) | 0 (0) | 0 (0) | 0.3 / 9.6 / 10.7 |
| Web graphic with a prayer script (image file) | 185 | 15 (0) | 0 (0) | 0 (0) | 0.7 / 12.4 / 21.0 |
| Infographic (image file) | 232 | 14 (6) | 0 (0) | 1 (2) | 0.8 / 16.1 / 11.7 |
| Policy bulletin with photos (image file) | 367 | 52 (0) | 0 (0) | 0 (2) | 1.2 / 19.1 / 39.1 |
| BACP MoU p. 2: two columns, born digital (`src_197078b61306148c`) | 566 | 0 (3) | 0 (0) | 0 (0) | 1.4 / 22.3 / 18.4 |
| Magazine: title over a photo, pull quote, column (`src_ca6f02f340ff0441` p. 1) | 294 | 23 (0) | 0 (2) | 2 (0) | 0.8 / 19.7 / 16.0 |
| Leaflet spread, columns and boxes (`src_7ef644f7e74e5911` p. 2) | 405 | 21 (16) | 1 (1) | 3 (2) | 1.1 / 26.7 / 30.6 |
| Spanish testimony in two columns (`src_3bbab1803afda990` p. 3) | 764 | 2 (50) | 4 (0) | 6 (0) | 1.8 / 38.9 / 30.0 |
| Typescript outline, handwritten date (`src_4475c979cb3c1081` p. 2) | 368 | 11 (2) | 0 (0) | 2 (0) | 1.0 / 19.7 / 27.8 |
| Typescript, handwritten date (`src_4475c979cb3c1081` p. 4) | 111 | 3 (0) | 0 (0) | 0 (0) | 0.4 / 10.8 / 23.0 |
| Journal scan, one column, 1977, bleed-through (`src_2bab7404d99c86ba` p. 2) | 316 | 16 (4) | 0 (0) | 0 (0) | 0.8 / 15.9 / 14.8 |
| Journal scan, one column, 1982 (`src_9a3fec6229ccbe10` p. 2) | 382 | 3 (0) | 0 (0) | 2 (0) | 1.1 / 22.0 / 17.5 |
| Journal scan, one column, 1983 (`src_0956cf3b58dc80a1` p. 3) | 292 | 0 (0) | 0 (0) | 0 (0) | 0.9 / 16.0 / 14.2 |
| Typeset report saved as images (`src_a17aa09d7452e21e` p. 7) | 457 | 5 (0) | 0 (0) | 0 (0) | 1.1 / 20.5 / 16.4 |
| **All 18 pages** | **4,930** | **231 (4.7%)** | **5 (0.1%)** | **18 (0.4%)** | median 0.8 / 16.1 / 16.2 |

On the leaflet, the 31B also copied a book's title from its cover in a
photo. Those 4 words are not counted, because the prompt asks for text in
pictures.

**What goes wrong.**

- **Tesseract with display type and text on pictures.** It finds nothing
  on the slogan graphic. It gets 10 of the banner's 17 words and 10 of the
  pull quote's 34. It drops the certificate's script title. In one
  sans-serif graphic it reads "I" as "|" seven times.
- **Tesseract with reading order.** It reads the Spanish testimony across
  both columns, line by line (50 jumps). It mixes lines from the leaflet's
  two pages (16 jumps). It puts the magazine's pull quote inside the body
  text. On the 1977 journal page it reads two lines out of order, one of
  them backwards.
- **Tesseract on clean one-column type** (two journal scans, the FRC
  report) is nearly perfect: 0 to 5 errors a page, mostly footnote numbers
  turned into quote marks. It also keeps the source's own spelling.
- **The BACP MoU's own text** has every word right but in the wrong order
  (3 jumps): the right column's first lines and the item numbers come
  before the left column.
- **The 31B** keeps every page complete and in order. That includes the
  handwritten dates and page numbers on the typescripts, small print in
  logos, and text on a screen in a photo. Its 5 errors are one letter in a
  web address and four on the Spanish page. There it corrected the source
  three times (an accent added, an accent removed, *calló* made *cayó*) and
  added an article.
- **Qwen 3.8** is just as complete and in order, but makes more wrong
  words:
  - real words where the page has others ("unflinching" for "unfailing");
  - misreadings ("salom", "copien", "unfulled", "IDOEEXIST");
  - the page's own spellings corrected (6 on the Spanish page, among them
    four accents taken off *dí*);
  - the signed "Andrew" written as the printed "Andy";
  - an extra "The" in a title.

  On large images it uses many more image tokens than the 31B (up to 6,754
  against about 1,400) and more time (39 s for the bulletin).
- **Neither model** summarised, added sentences or ran into the output
  cap. Their jumps are blocks put in another order, with every sentence
  whole (the spread's right page first, a byline after the pull quote).
- **The kind of error changes.** A Tesseract error usually looks like an
  error (`changeis`, `Apublisationof`). A model error is a real word or a
  correct spelling, and only the page shows that it is wrong. On the
  Spanish page both models made the same two corrections, and Tesseract
  had the source's spelling both times. Every other model error was made
  by one model only.

**Speed.** Tesseract takes 0.1-1.8 s a page (median 0.8). That is the
command line on the rendered page; OCRmyPDF adds work of its own. Each
reader takes 4-39 s a page: median 16.1 s for the 31B and 16.2 s for
Qwen, about 10 s per 1,000 characters copied. For scale:

- the 58 OCR copies have 1,164 pages: about 5 hours per reader;
- all 2,428 pages of the PDFs marked scanned: about 11 hours per reader.

**Recommendation (Sérgio decides).** An `archive transcribe` step is worth
building beside `archive ocr`, not instead of it.

- **Use it for** posters, banners, adverts, certificates, infographics,
  screenshots and other images: the PDFs that Tesseract leaves poor, and
  image files once they are sources. Also for scans laid out in columns,
  boxes or pull quotes (magazines, newsletters, leaflets), and for
  typescripts with handwriting. On these, Tesseract loses many words or
  their order, and the 31B lost almost none.
- **Not for** clean one-column typeset scans (journal articles, reports).
  There Tesseract is within a few errors, twenty times faster, and keeps
  the source's spelling.
- **Born-digital PDFs in two columns** (the BACP MoU) already have the
  right characters; only the order is wrong. Here the model should supply
  only the order. Software would store the text layer's own words in the
  model's order, and leave the layer as it is wherever the two do not
  match. Docling (`docs/RELATED_TOOLS.md`) is the other candidate for this
  job.
- **Transcriber: the 31B.** It made 5 errors against Qwen's 18, and on
  large images it uses a fifth to a third of Qwen's image tokens. To keep the
  two-reader discipline, Qwen can copy the page too, and software compares
  the two copies word by word. Where they differ, Tesseract's word is a
  third vote when there is an OCR copy, and pages with many differences go
  to review. In this trial that check would have flagged 19 of the 23
  model errors. The 4 it misses are the two corrections both models made,
  and Tesseract had those right.
- **Storage.** Store the copy as route `transcription` with a flag
  `vision` and the model, prompt and server. Never replace the scan or the
  Tesseract copy with it. Record that the copy is a model's, because its
  errors look like ordinary words.
- **Spelling.** Prompt `transcribe-v1` already says to keep mistakes, yet
  both models corrected Spanish spellings. Before Portuguese or Spanish
  sources are transcribed, a `transcribe-v2` should say it more strongly
  and be tested on these pages.
- **Limits.** 18 pages, one run each, all English but one Spanish page.
  The only handwriting was dates and signatures. No newspaper-size pages
  were tried: the 31B's fixed image budget (about 1,400 tokens) may be too
  small for their print, and such pages may need to be cut into parts.

### Added the same day: reading with the image, and quotes shown on the page

Sérgio widened the trial on 5 Dec ("Yes, add it"): there are quite a few
files that would benefit from vision. Quotes from such files keep to the
core rule if each one is located in a text version of the same page before
it counts. Script: `scripts/vision_read_trial.py` (`read`, `compare`,
`boxes`). Results are in `data/scratch/vision-2026-12-05/read/` and
`boxes_extra/` (not committed).

**A. Reading with the page image as well as the text.** Four pages where
layout carries meaning:

- a Brothers Road webinar slide (`src_3984d1403b9a596d`, slide 10). Its
  quote is a picture, with the speaker's name in script underneath; the
  PDF's own text for the slide is just "to in";
- the Desert Stream magazine page: author photo, byline, pull quote and
  column;
- the LGB Alliance bulletin: logo, photos, named speakers;
- the Reintegrative Therapy infographic: the publisher's logo, and claims
  attributed to the APA.

The shared text is the 31B's transcription; it copied the slide first, in
19 s. Each reader read every page with read-v4 and the reading settings
twice:

- once on the transcription alone;
- once with the page image attached as well, plus one paragraph: use the
  image for layout only, and quote only from the units' text.

Software located every quote in the same transcription, so both readers'
quotes, with or without the image, point into one text and can still be
reconciled. Nothing was stored, and the readers of record were not
changed.

| | 31B, text | 31B, text + image | Qwen, text | Qwen, text + image |
|---|---:|---:|---:|---:|
| Statements | 28 | 30 | 31 | 33 |
| Located | 26 | 29 | 30 | 32 |
| Seconds, 4 pages | 89 | 120 (+35%) | 90 | 123 (+38%) |
| Input tokens | 9,827 | 13,941 | 9,703 | 21,460 |

- **Speakers and stances hardly change.** Of 54 statements read in both
  conditions (the same quote span), one speaker and two stances changed.
  - The 31B gave the bulletin's sentence about Dr Az Hakeem to Hakeem
    instead of LGB Alliance. Nothing on the image supports the change, so
    it is not clearly better.
  - Qwen turned the Desert Stream title from "criticizes" to "endorses".
    That is better: it is a change ministry's headline.
  - Qwen turned LGB Alliance's "already illegal" from "criticizes" to
    "reports". Either can be argued.
- **What the image added was mostly more quotes.** The 31B added two (an
  activists' chant, the bulletin's blue call-out box). Qwen added four;
  three of them are the infographic's title, web address and logo. Without
  the image, Qwen quoted the slide's John C. Maxwell saying twice; with
  it, Qwen judged the slide not to be about the subject, as the 31B did
  both times.
- **No quote was text seen only in the image.** 5 of 122 quotes did not
  locate:
  - four are the same pull quote, under both readers and both conditions.
    The transcription kept its printed lines, including "change-" at a
    line end, and the quote locator does not join a hyphen across a line
    break. Without the line break the quote is found;
  - one is a copying slip ("of" for "on").
- **Why so little changes.** The vision transcription already carries what
  the image adds: logo names, the byline, the slide's attribution and the
  call-out box are all in the text. The image could matter where the text
  loses the link between words and a person, such as a caption that sits
  away from its photo, or a name that appears only in a picture. None of
  these pages needed that, and the readers cannot name people from faces
  anyway.

**What A means.** Adding the image to reading costs a third more time (on
large images Qwen's input more than doubles) for no clear gain on these
pages. Keep reading on text. If layout needs to reach the readers, the
cheaper test is a `transcribe-v2` that labels blocks in the copy (caption,
pull quote, logo), on lines of their own so quotes still locate.

**Not yet located.** A quote software cannot find is already kept, as a
usage with `evidence_state = 'unlocated'` and a recorded decision, and it
counts nowhere as located evidence. A shows no need for a new state: no
quote came from text seen only in the image. Two smaller things would
help, for Sérgio to decide:

- Locate a quote across a line-end hyphen ("change-⏎friendly",
  "conver-⏎sion"). This affects OCR copies and PDF text as much as vision
  copies.
- When a better copy of a source is stored (for example a vision
  transcription in place of a poor OCR copy), try its unlocated quotes
  again.

**B. Located quotes highlighted on the page.** Tesseract gives each word
it reads a box (`tesseract … tsv`, kept per page). A located quote's
character span in the 31B's transcription becomes boxes by text alignment:

- the quote's words are matched to Tesseract's words, each quote on its
  own, so Tesseract's reading order does not matter;
- leftover runs of three words or more get a second look;
- if less than half of a quote is found, it gets no box. Before this rule,
  3 quotes put a stray box on a common word elsewhere;
- the boxes of matched words are joined per printed line and drawn as a
  highlighter mark.

The Spanish page needs Tesseract in Spanish as well (`spa+eng`, as
`archive ocr` does). Otherwise accented words get no box.

| Quotes | Pages | Fully boxed (90%+ of words) | Partly | No box | Box on the wrong text |
|---|---|---:|---:|---:|---:|
| 44 real ones, from part A | slide, magazine, bulletin, infographic | 39 | 2 | 3 | 0 |
| 49 stand-ins (every 2nd or 3rd sentence) | Spanish two-column, BACP MoU, 1977 journal, typescript outline | 44 | 5 | 0 | 0 |

Each mark was checked on the drawn page. Of 1,535 quote words, 1,484
(97%) have a box.

- **No box:** text that Tesseract does not read. Here that was the script
  title, white text in a blue box, and the logo. Models give no positions
  (and by the rule they do not compute offsets), so such quotes stay
  without a mark.
- **Partly boxed:** an outline label or line number on the next line,
  words Tesseract misread, or a word the 31B had "corrected". So a quote
  word with no box on a page Tesseract reads well flags a possible
  transcription error. On the Spanish page the unboxed words were exactly
  the 31B's corrections.

**What B means.** Highlighting located quotes on the page works wherever
Tesseract can read the words, which covers ordinary text, columns and
scans. It is a cheap check on vision copies as well as a display feature.
It needs Tesseract's word boxes kept with each page image, made in the
text's own language.

### Prompt transcribe-v2 (5 December, for `archive transcribe`)

Sérgio approved `archive transcribe` on 5 Dec ("Yes, build it");
`docs/TRANSCRIBE.md` describes it. Its prompt, `transcribe-v2`, says more
strongly than v1:

- keep the page's own spelling, accents and mistakes;
- never add a word, not even a small one;
- write a word broken at a line end whole, but keep a word's own hyphen.

Its examples are not taken from the trial pages. The same 18 pages were
copied again by both readers and counted against the same references (the
book-cover title on the leaflet not counted).

| | v1 errors | v2 errors | Spanish page, v1 → v2 | Median s a page, v1 → v2 |
|---|---:|---:|---|---|
| 31B | 5 | 5 | 4 → 3 | 16.1 → 17.4 |
| Qwen 3.8 | 18 | 20 | 6 → 6 | 16.2 → 16.8 |

- **Accents are still "corrected".** On the Spanish page, both readers
  still make the same accent corrections under v2. The 31B no longer adds
  an article, but makes one new misreading elsewhere ("adnit"). Telling
  the model more firmly does not stop it. Because both models make the
  same correction, comparing the two copies cannot catch it. So
  `archive transcribe` also records, for each page, the words Tesseract
  read with other accents. That is a pointer for a reviewer, not a vote:
  Tesseract drops accents too ("escribi" for "escribí").
- **Line breaks are fixed.** Under v2 the 31B joins printed lines: none of
  its copies has a hyphen at a line end (v1: two). The pull quote that did
  not locate in part A ("change-⏎friendly") now comes as one line, so it
  would be found. Qwen still keeps printed lines.
- **Signatures.** Qwen now leaves the two signatures out instead of
  guessing a name. That is more cautious, but counts as 4 missing words.

`transcribe-v2` is the default. The 31B's copy is the one stored; Qwen's
copy is only compared with it.

## Memory: a model that grows while it stays loaded (7 December)

On 7 December at about 20:15 the Mac Studio was deep in swap: 55.7 GB of
the 64 GB in use and 34 GB swapped. The cause was the second stance model,
Qwen 3.8 27B (MLX build, context 32,768). The server reported it held
78.4 GB. It holds 18.3 GB when it is loaded. The roles keep a model loaded
through a batch (`keep_alive: 10m`), and over the calls of the stance pass
it kept taking memory it did not give back.

The stance job was paused, the model unloaded and the job resumed. The
model came back at 18.3 GB, and swap fell to 1.9 GB. It grew again quickly.
At 20:32, about ten minutes after it was reloaded, it was past 40 GB, and a
temporary watcher unloaded it once more. Unloading changes no setting: the
next call goes to the same model with the same prompt and options.

So since 7 December every job's client minds the memory
(`archive/ollama.py`, set in `config/models.yaml` as
`ollama.unload_above_gb: 44`):

1. After each call it asks the server how much the model holds.
2. Past 44 GB, it unloads the model and waits until the server has let it
   go.
3. The next call loads the model fresh, which takes seconds.

Each unload is written to the job's log, e.g. "ollama: qwen3.8:27b-mlx held
45.2 GB (limit 44); unloaded". A failed check never fails the call it
follows. At a 32,768 context Qwen holds 18 to 23 GB and the 31B about
35 GB (28 November), so normal work stays under the limit. With Qwen past
40 GB at 20:32 the machine was still not swapping; at 78 GB it was.

