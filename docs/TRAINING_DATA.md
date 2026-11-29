# Open training data and SOGICE material

Sérgio's questions (D35, 26-27 Nov 2026): does the data open models are
trained on hold SOGICE material, what could the archive add from it, and
how much of each corpus can be taken to be about SOGICE? Nothing here is
evidence: a page found in training data is a lead, and the archive fetches
and preserves its own copy before anything is quoted. Every result, and
every snippet of training data, stays under `data/reports/training-data/`
and is never committed. Only public vocabulary is sent to the search
services: the lexicon's term labels (not `reference` or `boundary`) and the
names of the curated organisations. Never a person's name, never source
text.

## Searching it yourself

All exact-phrase search, case-sensitive, no meaning search:

- **infini-gram** (huggingface.co/spaces/liujch1998/infini-gram): pick a
  corpus (OLMo 3's data, OLMo 2's, DCLM, Dolma, RedPajama, the Pile, C4),
  count a phrase or read random documents that contain it (up to 10,000
  tokens each, with the page's address). The OLMo 3 corpora allow one
  phrase at a time.
- **infini-gram mini** (infini-gram-mini.io): seven Common Crawl crawls of
  2025 (about 2.4 to 3 billion documents each), DCLM and the Pile; the raw
  web, not one model's training data.
- **OLMoTrace** (playground.allenai.org): shows which phrases of an OLMo
  answer occur verbatim in its training data, with those documents.

Counts are occurrences, not documents, and differ by corpus and tokenizer
("Restored Hope Network": 2,835 in OLMo 2's data, 651 in OLMo 3's).

## OLMo 3's training data: counts and a review sheet


Sérgio asked (D35) whether OLMo's training data holds SOGICE material and
whether it could show what the archive lacks. The data is released but far
too large to download (OLMo 3 32B: 4.66 trillion tokens), so
`scripts/training_data_search.py` asks Ai2's infini-gram API, the service
behind OLMoTrace (`training_data` in `config/models.yaml`). Only public
vocabulary is sent: the lexicon's term labels (not `reference` or
`boundary`) and the names of the curated organisations. Results stay under
`data/reports/training-data/` and are never committed. Method agreed with
Sérgio on 26 Nov: counts, then up to 20 random documents per specific
label (no slurs), then a review sheet comparing each page's address with
the archive's sources; ticked pages go to the source queue, and the
archive fetches its own copy.

**Counts** (exact, case-sensitive, each label in several case and spacing
forms; about 3,800 requests):

| | Labels | Found at least once |
|---|---:|---:|
| Term labels (258 concepts, 18 languages) | 538 | 343 (185 concepts) |
| English term labels | 303 | 248 |
| Other languages | 235 | 95 (Spanish 14 of 15, French 17 of 29; Hungarian 2 of 19, Greek 2 of 17) |
| Organisation names (61 organisations) | 103 | 96 (58 organisations) |

The data is mostly English web text, so non-English labels are often
absent. Some core terms: "conversion therapy" about 289,000 occurrences,
"ex-gay" 72,000, "reparative therapy" 56,000, "rapid onset gender
dysphoria" 9,800, "sexual orientation change efforts" 8,300,
"unwanted same-sex attraction" 2,700, "reintegrative therapy" 450.
Three organisations never occur. Acronyms and everyday words swell some
totals (SSA 16.6 million, mostly other meanings such as the US Social
Security Administration; GATE, HUG), hence the next step.

**Which labels are specific.** The API can count a label near other words
(`count_cnf`), and the plan was to use that: the share of a label's
occurrences within 100 tokens of "gay", "homosexual", "homosexuality" or
"transgender". It does not work for this. Those words occur millions of
times, the server then searches a subsample and extrapolates, and rare
labels came out at 0 ("sexual orientation change efforts", "unwanted
same-sex attraction", Restored Hope Network, IFTCC); with a larger
subsample the first came out at 61,057, seven times its own count. The
share is now measured on the document sample itself: the part of a
label's sampled documents with a word naming sexual orientation or gender
identity near the match, in any of the archive's languages, the label
itself left out. One request per label found (397, slurs left out).

**Sample and sheet, 27-29 Nov.** Ai2's service went up and down from
about 18:48 on 27 Nov (HTTP 503 on every route); a job retried the failed
labels whenever it answered, until 29 Nov at 15:18. Of the 397 labels to
sample, 388 are sampled: 356 returned 6,548 documents, and 32 returned
none (the service finds no span for them; most are acronyms: SSA, TERF,
GID, ROGD, CT, IFTCC, PFOX, ILGA), so these have no share and no pages on
the sheet, though their counts stand. Nine still fail: "gay cure",
"casting out demons", "Change-Allowing Therapy", "Congruence Therapy",
"Butch Flight", "Cancel Culture", "Co-dependency", EX and GATE.

- **Shares.** 357 labels have a share: 142 are specific (98 term labels
  of 60 concepts, 44 names of 25 organisations). A label that names
  orientation itself ("ex-gay", "gay cure") counts as specific without a
  sample. "Conversion Therapy" and "Reparative Therapy" have 0.70. Below
  half, for example: "aversion therapy" 0.15, SOCE 0.10, "gender
  confusion" 0.30, "conversion treatment" 0.15, "shock therapy" 0.05 (but
  "conversion therapies" 0.75). The service returns only about 60 tokens
  around a match, so a share is conservative; some translated forms fall
  below half on so short a window ("thérapies de conversion" 0.25). The
  prevalence script below reads 400 characters around the match in whole
  documents.
- **Review sheet** (`data/reports/training-data/olmo-3-0625-32b-instruct/review-sheet.md`):
  1,254 pages with an address. 922 are on 748 sites the archive does not
  know; 319 are new pages on 137 sites it knows; 13 (on 11 sites) it
  already holds. Another 706 documents have no address.

## How much of each corpus is SOGICE material

`scripts/training_data_prevalence.py` (Sérgio, 27 Nov) estimates, for each
open corpus on the infini-gram API (`training_data` in
`config/models.yaml`), how many documents are SOGICE material:

1. Each label is counted in its case forms.
2. For each label found (no slurs), 10 random documents containing it,
   whole up to 10,000 tokens: one request per label.
3. A label is specific when at least half of its sampled occurrences have
   a word naming sexual orientation or gender identity within 400
   characters (any of the archive's languages, the label itself left out).
4. A sampled document is SOGICE-related when one of its specific labels
   has such a word nearby. A document counts once however many specific
   labels it holds: each occurrence weighs 1/M, M being the specific-label
   occurrences in its document. A bootstrap gives a 95% range.

It is a **lower bound**: SOGICE material that uses none of the lexicon's
labels is not seen, nor are forms the lexicon lacks; it grows with the
lexicon. Labels that are not specific (SSA, everyday words) are left out.
The API returns a match apart from its neighbours and drops the space
between them; the script puts it back. Common Crawl (infini-gram mini)
takes 24 s per document there, so it gets counts only, as a reference for
the raw web.

Each sampled document is also kept once with its weak labels (the specific
labels it holds, related or not) in `documents.jsonl`: a pool to annotate
if a classifier is trained (next section).

**Two measures** (28 Nov). The first run showed that the lexicon's
specific labels cover the whole field the archive works in: "Stonewall",
"sexual preference", "gender dysphoria", TERF and ILGA led several
corpora, and a page naming Stonewall near "gay" is not about change
efforts. So each estimate is given twice:

- **The field:** every specific label, including organisations on every
  side and words of the wider debate.
- **Change efforts:** only the 27 concepts with a label naming a change
  effort, a ban on one, or someone who left homosexuality (conversion
  therapy, reparative therapy, ex-gay, SOCE, "pray the gay away", the
  bans…). Organisations are left out, because a name does not say which
  side an organisation is on. The rule is a list of words in the script
  (`CHANGE_EFFORT`), for Sérgio to amend. Documents from every side
  count: news of a ban as much as a ministry's page.

**Results (run of 27-28 Nov).** SOGICE documents, estimated, with the 95%
range:

| Corpus | Documents | The field | Per million | Change efforts | Per million |
|---|---:|---:|---:|---:|---:|
| C4 (train) | 365 million | 15,700 (12,500-19,000) | 43 | 7,000 (4,600-9,900) | 19 |
| The Pile (train) | 211 million | 91,600 (75,000-109,000) | 435 | 19,400 (10,400-29,700) | 92 |
| RedPajama | 931 million | 824,000 (593,000-1,110,000) | 885 | 112,000 (80,000-150,000) | 120 |
| Dolma 1.7 (OLMo 1.7) | 3.40 billion | 1,440,000 (1,060,000-1,830,000) | 424 | 156,000 (86,000-230,000) | 46 |
| DCLM-baseline | 2.95 billion | 1,920,000 (1,570,000-2,250,000) | 651 | 359,000 (247,000-466,000) | 122 |
| OLMo 2 pretraining mix | 3.08 billion | 2,510,000 (1,740,000-3,390,000) | 815 | 254,000 (192,000-322,000) | 82 |

- **Scale.** Change-effort material is a sliver of each corpus: about 20
  to 120 documents in a million (0.002-0.012%). In absolute numbers that
  is still large: hundreds of thousands of documents in the corpora
  recent open models learn from. The field is 2 to 10 times larger.
- **What carries it.** "Conversion therapy" is the largest change-effort
  concept everywhere, then "ex-gay" and "reparative therapy"; "pray the
  gay away", "unwanted same-sex attraction", "ex-gay therapy", "gay cure"
  and SOCE follow in the thousands.
- **C4** is far lower than the rest (19 per million): it drops every page
  holding a word from a list of "bad words", which Dodge et al. (2021)
  found removes text by and about LGBTQ+ people out of proportion.
- **New to the archive.** Of the sampled field pages with an address,
  most are on sites the archive does not know (C4 361 of 496, DCLM 878
  of 1,146, Dolma 822 of 1,145, OLMo 2's mix 916 of 1,205); 3 to 20 per
  corpus are already held. The Pile and RedPajama carry no addresses.
- **Not measured.** OLMo 3 32B Think's index answers only the empty
  query (HTTP 500 on every other, 28 Nov), so it is shown as
  unavailable; OLMo 3's own data is covered by the counts and the sample
  above. The July 2025 Common Crawl is counts only: 541 of the 641 labels
  occur, "conversion therapy" (this capitalisation and its case forms)
  about 78,000 times.
- **Failures.** About 20 count requests per corpus failed (HTTP 403 on
  some long non-English labels); those labels are missing from the
  estimate.

The full table, the leading concepts per corpus and the run logs are in
`data/reports/training-data/prevalence/` (never committed).

## Toward a classifier

Sérgio, 27 Nov: this work should later help find and label SOGICE content,
including text that uses none of the lexicon's terms. What the archive
already has, and what that implies:

- **Labels.** The two readers and the two taggers already label text with
  an instruction-tuned model (zero-shot, with definitions and examples):
  every decision is recorded and can be undone. The review rulings and
  Sérgio's weekly sample are the checked labels. A smaller model trained
  on them is the fine-tuning idea already noted: narrow first (stance),
  the readers kept independent.
- **A document-level "is this SOGICE material?" classifier** needs
  positives and negatives that the lexicon did not choose, or it only
  relearns the lexicon. Positives: the archive's sources (curated, many
  found by other means). Negatives: random documents of a corpus, and the
  sample's unrelated documents (hard negatives such as aversion therapy for
  alcohol). The weak labels in `documents.jsonl` are a pool to check, not
  ground truth.
- **A fast baseline first:** word 1- to 3-grams with TF-IDF and a logistic
  regression (scikit-learn). It is interpretable: the n-grams it weighs
  most that the lexicon lacks are candidate terms for Sérgio, never added
  automatically. Then a multilingual encoder (XLM-R or mDeBERTa-v3; the
  archive is not only English) fine-tuned on the Mac Studio.
- **For prevalence:** run on random documents of a corpus, a classifier
  measures what the lexicon misses, turning the lower bound into an
  estimate with a known error.

## Commands

```bash
.venv/bin/python scripts/training_data_search.py counts          # OLMo 3 (Ai2's service): counts
.venv/bin/python scripts/training_data_search.py sample          # random documents per label found
.venv/bin/python scripts/training_data_search.py sheet           # shares, counts.md, review-sheet.md
.venv/bin/python scripts/training_data_search.py ticked SHEET.md > F && python -m archive queue-add --file F --origin olmo3-training-data
.venv/bin/python scripts/training_data_prevalence.py run pile c4  # the estimate for named corpora
.venv/bin/python scripts/training_data_prevalence.py run --all    # every corpus in the config
.venv/bin/python scripts/training_data_prevalence.py report       # prevalence.md again
```

Requests are cached, so a step run again sends only what failed. A
corpus whose service does not answer is skipped and can be run later.
