# Vision copies of hard pages (`archive transcribe`)

Approved by Sérgio on 5 Dec 2026 ("Yes, build it") after the vision trial
(`docs/MODELS.md`, "Vision: the readers copying hard pages").

The two readers can see. `archive transcribe` uses that to make a better
text of pages that Tesseract (`archive ocr`) reads badly: posters,
adverts, certificates, image files, magazine and newsletter pages with
columns, boxes or pull quotes, and typescripts.

The core rule holds: models quote and software locates. A model looking
at a page image never quotes from it. It copies the page word for word,
and that copy is stored as a new version of the source. The readers then
read it like any other text, and every quote is located in it.

## Commands

```
python -m archive transcribe --candidates [--sources-file F] [--source ID …]
python -m archive transcribe (--sources-file F | --source ID …) [--limit N] [--dry-run] [--prompt transcribe-v2]
python -m archive transcribe --undo DECISION_ID --reason "why"
python -m archive transcribe --apply-review [--reviewer NAME]
```

- `--candidates` is read-only: the database is opened for reading only.
  It writes three files to `data/reports/`:
  - a report (`transcribe-candidates-*.md` and `.json`);
  - a sources file (`.txt`) that a run can take as it is, or after
    editing.
- A run needs a selection (`--sources-file` or `--source`). `--dry-run`
  lists the versions, pages and estimated hours and changes nothing.
- Model jobs go through `scripts/ms_job.sh`, as every model job does.

## Which pages need it (`--candidates`)

No model is used. Each scanned PDF (`needs_ocr` or `scanned`) and each
image file without a vision copy is given one of five kinds. Where a
source has several such copies, only its newest is taken.

| Kind | How it is found |
|---|---|
| `image` | an image file |
| `poor_ocr` | the OCR copy is poor or empty (`archive ocr`'s rule: under 200 letters, or under half the characters letters), or there is no OCR copy yet |
| `poster` | under 80 words a page on the pages Tesseract reads |
| `layout` | two or more pairs of paragraphs side by side (columns, boxes, pull quotes), or a page of 12 or more small blocks of text, under 20 words each (call-outs, infographics; a report's headings and lists have longer blocks) |
| `low_confidence` | Tesseract's mean word confidence under 94 (typescripts, old or poor scans, handwriting) |

The last three kinds come from Tesseract reading up to three pages spread
through the document. The thresholds were set on the trial's 18 pages:

- the clean journal scans and the typeset report scored 94–96 with one
  column and were left out;
- every page where vision helped falls into one of the kinds.

Clean one-column typeset scans are left out: Tesseract is nearly as good
there, twenty times faster, and keeps the source's spelling. What each
document's pages showed is cached in
`data/transcribe/candidates-cache.json`, so a second listing is quick.

Hours are estimated at 16 s a page for each model (the trial's median),
so 32 s a page for both.

## What a run does

For each chosen version (a scan PDF or an image file):

1. **Pages.** Each page is rendered with `pdftoppm`, with the long side
   about 1,700 pixels, as in the trial. An image file is used as it is, or
   converted to PNG.
2. **Two copies.** The first transcriber (role `transcription`, the 31B)
   copies every page of every chosen version. Then the second (role
   `transcription_second`, Qwen 3.8) copies them all too. One model is
   loaded at a time. Settings: prompt `transcribe-v2`, thinking off,
   temperature 0, at most 4,096 output tokens. A failed page is tried once
   more. A version with a page that still fails is not stored, and the
   batch goes on. A later run copies only the pages still missing; the
   work folder is `data/transcribe/work/`.
3. **Tesseract** reads every page in the text's own language (plus
   English), as `archive ocr` does. Its word boxes are kept in
   `data/boxes/<version>/page-NNN.tsv`, with `pages.json` giving each
   page's resolution, so located quotes can be highlighted on the page
   later.
4. **Comparison.** Software compares the two copies of each page word by
   word. Order does not count, punctuation and case are ignored, and a
   hyphen at a line end is no difference. Tesseract's words are a third
   vote: for each difference, whether Tesseract read the first copy's
   words, the second's, both or neither.

   The comparison also lists the first copy's words that Tesseract read
   with other accents. Both models sometimes "correct" a source's accents
   in the same way, and the prompt does not stop it (`docs/MODELS.md`,
   transcribe-v2), so the two copies alone cannot show it. Tesseract drops
   accents too, so this list is a pointer for the reviewer, not a vote.
5. **Storage.** The first copy is stored as a new version of the source:
   - route `transcription`, mime `text/plain`;
   - pages joined by form feeds, so passages keep their page numbers;
   - flags `vision` and `vision_of_<scan version>`;
   - the scan's capture date.

   One recorded AI decision (`propose`, by the first model) holds:
   - the model, prompt, server version and language;
   - the second model and its copy (kept in the depot, not as a version);
   - where the word boxes are;
   - each page's counts: words in each copy, words that differ, how many
     Tesseract backs on each side, accent differences, and why the page
     went to review.

   The new copy is indexed at once.
6. **Hold or read.** A page goes to review when:
   - its copies differ in 10 words or more;
   - or in 3 words or more that are at least 5% of the page;
   - or the first copy is empty while Tesseract read 20 words or more;
   - or the copy was cut off at the output cap.

   If any page goes to review, the whole copy is held (flag
   `vision_review`). The reader skips a held copy, and the scan's own text
   and OCR copy are read as before. Otherwise the scan's own text (if it
   has any) and its OCR copies are marked `superseded_by_vision`. They are
   kept and searchable, but the reader takes the page from the vision
   copy, so nothing is read twice. Each mark is a recorded decision.

The scan and the Tesseract copy are never replaced.

After a run, for the transcribed sources (model steps under
`scripts/ms_job.sh`):

1. Work any held copies (`data/review/transcription/open/`), then run
   `--apply-review`. A held source is read from its OCR copy until then.
2. `archive match`, which runs the acronym check afterwards.
3. `archive read --both --prompt read-v4`. Sources read before from their
   OCR copy need `--again`.
4. `archive credits` and `archive notes`.
5. `archive stance`, then `archive tag`, then `archive check`.

That is Mac Studio time; Sérgio decides when.

## Which steps take the vision copy

A source's page is read and matched once. The copies a vision copy stands
in for (`superseded_by_vision`), and a vision copy held for review
(`vision_review`), are left out here:

- **Reading** (`archive read`, `read.SKIP_FLAGS`), and so everything that
  takes the reader's units: definitions, credit lines (`credits`) and note
  markers (`notes`).
- **Text reuse** (`archive/reuse.py`), which uses the same skip flags.
- **Matching** (`archive match`): a page is matched in one copy only.
  Matches on a superseded copy disappear at the next `match` unless a
  relation, claim or decision points at them.
- **The acronym scan** (what each source spells out).
- **The relation rules' first page** (`archive/rules.py`).
- **The `titles` step**: it reads the first page of a copy that is read.

The shared test is `db.read_copy_sql()` / `db.NOT_READ_FLAGS`.

Stance, tagging and the check follow the statements, so they follow the
reading. Reviews and reports show the passage a record points at, whatever
its copy.

Kept on purpose:

- **Full-text search** (`passage_fts`) finds every copy, superseded and
  held ones included: they stay stored and searchable.
- **`archive index`** indexes every copy.
- **`archive report`** counts every passage.

Readings made on an OCR copy before its vision copy existed stay as they
are until the source is read again with `--again`. That reading supersedes
them as recorded decisions.

## Review

A held copy gets one packet in `data/review/transcription/open/`. For each
held page it shows:

- why the page was held;
- the page image (copied to `images/`);
- a table of the places where the copies differ, with Tesseract's side;
- the stored text.

A reviewer (a Claude Code session, or Sérgio) looks at the image and
writes `data/review/transcription/verdicts/<version>.json`:

```
{"verdict": "keep" | "withdraw" | "needs_researcher", "reason": "…", "confidence": "high" | "low"}
```

`archive transcribe --apply-review` then records each verdict:

- **keep:** a `confirm` decision; the hold is lifted and the scan's text
  is marked superseded;
- **withdraw:** the copy is undone, as below;
- **needs_researcher or low confidence:** the packet goes to
  `researcher/` for Sérgio, and nothing changes.

Verdicts are recorded under the review model's name (config `review`), or
under the researcher named with `--reviewer`.

## Undo

`--undo DECISION_ID --reason "…"` takes out the copy stored by that
decision:

- the marks on the scan's text and OCR copies are reversed, so they are
  read again;
- the copy, its sections and passages are removed. It is software output,
  made again from the scan at any time.

Every step is an `undo` decision that holds the previous state. A copy
that readings, matches or other records already point at is not removed:
the command lists what refers to it, so those can be undone first.

## Not done here

- **Born-digital PDFs in two columns** (the BACP MoU) already have the
  right characters in the wrong order. There the model should give only
  the order, and software keep the text layer's own words. Not built.
- **Not decided yet:** joining a hyphen across a line break in the quote
  locator, and retrying unlocated quotes when a better copy arrives.
  Neither is built.
- **Highlighting located quotes** from the kept word boxes was shown in
  the trial (part B) but is not wired into any output yet.

## First runs (5 December)

**End to end, on a copy of the database.** Five sources, 19 pages: the
two posters with poor OCR copies, the advert, the Smithsonian typescript
(4 pages) and the Desert Stream magazine (12 pages).

- The 31B took 381 s for its copies and Qwen 372 s, about 20 s a page
  each.
- All five copies were stored and indexed, with page numbers. Their pages
  differ between the two models in 0 to 5 words, so none went to review.
- The OCR copies were marked superseded, and the reader then took the
  magazine from its vision copy.
- An undo restored the rainbow poster's OCR copy and removed its vision
  copy. A second undo of the same decision was refused.
- One more spelling "correction" turned up: on the typescript the 31B
  wrote "responses" where the page has "responsess" (with v1 it had kept
  it). The comparison cannot show this when both models make it.

**Candidates on the live database (read-only).**

| Kind | Sources | Pages | Hours (both models) |
|---|---:|---:|---:|
| image | 0 | 0 | 0 |
| poor_ocr | 4 | 4 | 0.04 |
| poster | 5 | 49 | 0.4 |
| layout | 56 | 1,095 | 9.7 |
| low_confidence | 15 | 534 | 4.8 |
| **All** | **80** | **1,682** | **14.9** |

- 52 scans were left out as clean.
- There are no image files among the sources yet. Sérgio's images in
  `Files from Multiple` would be candidates once attached.
- The largest items are the Mattachine Society white paper (189 pages, two
  columns), Love in Action's French articles (98 pages) and two old
  law-review scans (103 and 81 pages, low confidence).
- The report and a sources file ready for a run are
  `data/reports/transcribe-candidates-20261205-113214.*`.

After a run, the new copies also need matching, reading, stance and
tagging.
