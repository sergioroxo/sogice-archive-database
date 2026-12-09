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
   - or the copy was cut off at the output cap, even after one more try
     (below, "Loops"), unless the second copy can stand in for that page.

   **The second copy's page (rule `transcribe-fallback/v1`, Sérgio, 5 Dec:
   "Yes, use Qwen's page").** When the first copy of a page is still cut off
   after its retry, the second copy is whole, and Tesseract (reading 20
   words or more on the page) read at least 90% of the second copy's words,
   the stored page is the second copy's. The decision lists those pages
   (`second_copy_pages`, and `from_second` with the Tesseract share,
   `second_backing`, for each page) and its reason names the rule; undoing
   the copy undoes them with it. Otherwise the page goes to review as
   before.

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
- the stored text, the second copy's page and Tesseract's page.

A reviewer (a Claude Code session, or Sérgio) looks at the image and
writes `data/review/transcription/verdicts/<version>.json`:

```
{"verdict": "keep" | "withdraw" | "needs_researcher", "reason": "…", "confidence": "high" | "low"}
```

`archive transcribe --apply-review` then records each verdict:

- **keep:** a `confirm` decision; the hold is lifted and the scan's text
  is marked superseded;
- **keep with pages** (rule `transcribe-pages/v1`; Sérgio, 7 Dec, P1 in
  the decisions doc: Accept): where a held page is wrong in the stored
  copy and right in the second copy or in Tesseract's reading, the verdict
  names it, `"pages": {"12": "second", "40": "tesseract"}`. The page is
  copied whole from that copy, never retyped. The copy is stored again
  with those pages as a new vision copy: a `propose` decision by the
  reviewer that names each page and where it came from, read instead of
  the scan's text, undone like any vision copy. The held copy is undone.
  Withdraw only when a wrong page has no right copy and its errors would
  misquote the source;
- **keep with a page left untranscribed** (rule `transcribe-pages/v2`;
  Sérgio, 7 Dec, P2 in the decisions doc: Accept): where no copy of a held
  page is right, the verdict names it `"none"`. The page then holds only the
  line "[Page N not transcribed: no copy of it was reliable. See the scan.]",
  so nothing on it can be quoted, and the rest of the copy is read. Withdraw
  only when the pages left would be most of the copy. Such pages wait for
  Sérgio under *Pages to settle* in the researcher app (`/transcription`,
  `docs/INTERFACE.md`): he takes the copy that is right or types the page
  from the scan (`confirm_page`), the copy is stored again in his name, and
  the source is read again (`archive transcribe --read-again FILE` lists
  the sources whose copy changed since their last reading);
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

## Old OCR layers (rule `ocr-layers/v1`; W6, Sérgio, 9 Dec)

```
python -m archive ocr --check-layers [--sources-file F | --source ID …]   # read-only
python -m archive ocr --redo-layers (--sources-file F | --source ID …) [--dry-run]
python -m archive ocr --undo DECISION_ID --reason "why"
```

Many scanned PDFs carry a text layer that another tool made long ago. The
indexer reads it as it is (flag `scanned`), and nothing checked it. On
week-2 item 29 the layer had "hanosse" for "homossexualismo" in 14 of the
source's 82 passages, on a clean page: the archive's text was wrong, not
the reading. The candidates list above did not see it, because it judges
Tesseract's reading of the page, not the text the archive holds. Sérgio
accepted the fix on 9 Dec (W6): compare each old layer with Tesseract's
reading of sample pages; where they differ much, make a fresh OCR copy or
a vision copy and read the source again; what no method gets right goes
back to him.

**Which layers.** A PDF flagged `scanned`, not a transcription, read now,
of a source not merged into another, with no OCR or vision copy of it.

**The check** (`--check-layers`, no model, the database only read).
Tesseract reads up to 5 pages spread through each document, in the text's
language plus English (cached in `data/transcribe/layers/<version>/`). Each
page's layer words are compared with Tesseract's:

- **sure words missing** (the score): of the words Tesseract read with
  confidence 90 or more (letters only, three or more), the share the layer
  lacks. Each occurrence counts; accents and case are ignored; a word cut
  at a line end ("homo-" / "sexuals") is taken whole. Tesseract is sure of
  the word and the layer does not have it, so the layer is the likelier one
  to be wrong there. This catches misread words, words run together
  ("thematernal"), letter-spaced words ("h o m o s e x u a l") and text the
  layer lacks (a figure, a slide image);
- **difference**: the share of words the two do not share. It also counts
  Tesseract's own slips, so it is shown, not used.

A page with fewer than 20 words is not scored. The report
(`data/reports/ocr-layers-*.md` and `.json`) lists every layer with its
pages, and writes two sources files: `-ocr.txt` and `-vision.txt`.

**Threshold: sure words missing over 2%.** On 9 Dec the 34 layers scored
52.5, 5.2, 5.0, 3.9, 2.8, 2.3%, then 1.7, 1.7, 1.1% and the rest under 1%.
The six over 2% lose words in running text; the item-29 source scored 5.0%.
Of the two at 1.7%, one has words run together only in its notes and the
other lacks only a logo line. Publishers' layers score under 1%
(`data/reports/w6-ocr-layers-2026-12-09.md`).

**What replaces a layer over it.** Tesseract's page signals decide, as on
the candidates list (`classify`):

- **Tesseract reads the scan cleanly** (none of the kinds above): a fresh
  OCR copy (`--redo-layers`). OCRmyPDF reads every page again, re-rendered
  (`--force-ocr`), in the text's language. The copy is stored as any OCR
  copy (route `transcription`, flags `ocr`, `ocr_of_<scan>`,
  `ocr_forced`), with one recorded decision (`propose`, actor
  `rule:ocr-layers/v1`) that holds the scores before and after, the
  sampled pages, the tools and the language. The copy is scored on the same
  sampled pages, and one that is not better than the layer is not stored.
  The scan's layer is then marked `superseded_by_ocr` (a `supersede`
  decision): kept and searchable, not read (`db.NOT_READ_FLAGS`).
- **Otherwise:** a vision copy (`archive transcribe --sources-file
  …-vision.txt`, a model job under `scripts/ms_job.sh`). Its review works as
  above. A page no copy gets right is left untranscribed and goes to Sérgio
  under *Pages to settle* (rule `transcribe-pages/v2`), never settled by
  the reviewer.

**Undo.** `--undo DECISION_ID --reason "…"` takes a fresh OCR copy out: the
mark on the layer is reversed, so it is read again, and the copy, its
sections and passages are removed. Each step is an `undo` decision. A copy
that readings or other records point at is not removed: the command lists
them, so they can be undone first.

**Reading again.** `archive transcribe --read-again FILE` lists the sources
read before whose fresh OCR copy or vision copy was stored since their last
reading. The researcher app's *Pages to settle* screen lists them too.
Sources not read yet are read from the new copy when their turn comes.

**First run (9 December).** 34 layers checked (10 read before); 6 over the
threshold. Fresh OCR copies of 5, tried first on a copy of the database,
then stored on the live one. Their sure words missing fell from 2.3–52.5% to
0.0–0.4%, and the pages that were wrong read right ("the maternal
influence", "for the homosexual group", the slide text). One vision copy
was made, of the item-29 source (48 pages, which Tesseract reads with low
confidence), on the Mac Studio. The two models differed on 28 pages, so the
copy was held. Claude Code checked those pages against the images. 19
stayed as copied, with small slips only: an accent, one letter, "têem" as
"têm". Six came from the second copy: on them the first copy dropped or
added a word, for example "pessoas que tinham enviadas" for "tinham sido
enviadas", or "sua missão" for "sua per / missão". Three pages (8, 18, 46)
were left untranscribed for Sérgio under *Pages to settle*, because no copy
is right on them: one garbles "heterossexuais", one garbles "a desviarmos",
and one adds "me". The copy now has "homossexualismo" 37 times and no
"hanosse"; the old layer had "hanosse" 15 times. Three sources read before
are on the read-again list: two fresh OCR copies and the vision copy.
Report: `data/reports/w6-ocr-layers-2026-12-09.md`.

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

**The live run, stopped (5 December, Sérgio: "maybe we should stop it, fix
the errors").** It ran from 11:53 to 17:19 and made the 31B's copies of
704 of the 1,682 pages; nothing had been stored yet (a copy is stored once
both models have copied its pages). The copies are kept in
`data/transcribe/work/` and a resumed run reuses them.

- 631 pages were copied well and 30 were blank (Tesseract reads at most
  2 words on any of them: the backs of pages).
- **Loops.** 43 pages (6%) were cut off at the output cap of 4,096
  tokens, and every one was a loop, not a long page. On 39 the model wrote
  the first heading and then spaces until the cap, apparently placing a
  page number at the right margin (34 of them in the Exodus hotline manual,
  `src_5605d83bda4761fb`, a clean typed page). On 4 it repeated one
  sentence until the cap. Each loop took about 68 s instead of 20.
- **The fix.** A page cut off at the cap is copied once more with two
  lines added to the prompt (`prompts/transcribe-retry-v1.md`: write each
  line once; never use spaces to place text, a page number or heading at
  the right margin goes on its own line), and twice the output cap (8,192
  tokens; added after the small run, for pages that are simply long). The
  page's meta records the
  retry, and the decision records `retried` for each page and
  `retry_prompt`. A page cut off before retries existed is copied again
  with the added lines only. Still cut off, it goes to review as before.
  Tried by hand first: the space loops all came out whole (5 of 5, about
  21 s a page), the sentence loops in 2 of 4. A repeat penalty did not
  help.
- **Memory.** The context was 32,768 tokens, and Ollama held the 31B at
  52.6 GB (about 50 GB in Activity Monitor). A page needs at most 5,709
  tokens (image and prompt 1,618, the copy up to the cap), so the context
  is now 16,384: the same model then held 21.1 GB.
- **A small run first** (Sérgio: "maybe we need to do small run to fix
  mistakes first"): the seven scans with a cut-off page, 117 pages, both
  models, on the live database (`data/reports/transcribe-small-run-2026-12-05.log`).

  Result (17:35–18:2x, `data/reports/transcribe-20261205-173527.json`):
  - Of the 43 cut-off pages, 35 came out whole on the retry (81%); 8 still
    looped. Qwen cut off one page of 117, a single page of about 3,400
    words, which is longer than the cap (the 31B's copy of it also ran to
    the cap); its retry was cut off again.
  - All 7 copies were stored and held. Five are held only for the loops
    (in the Exodus manual: pages 9, 10, 58, 60 and 61, each a "(continued)"
    page with a page number at the right margin; Qwen's copies of all five
    are whole and Tesseract backs nearly every word). Two are held for
    ordinary differences (7 to 16 words a page), and the Czech one for
    differences of about 10% on each page.
  - Apart from those five pages, the manual's two copies differ in 9 words
    over 56 pages. The index line Sérgio asked about is in the vision copy:
    "4/ Friend of Homosexual WITNESS 51".
  - A held copy can only be kept or withdrawn whole, so the loops kept the
    manual on its old OCR text. Sérgio answered the proposal "Yes, use
    Qwen's page": rule `transcribe-fallback/v1` (above), and a retry now
    doubles the output cap. The four copies held only for loops were undone
    and made again (`data/reports/transcribe-redo-2026-12-05.log`); the
    three held for ordinary differences stay in review.

  Redo (18:2x–19:00, `data/reports/transcribe-20261205-185756.json`): the
  Exodus manual is stored whole and read from now on, with pages 9, 10, 58,
  60 and 61 from Qwen's copy (Tesseract backs 94–99% of their words; the
  31B still looped on them at 8,192 tokens). So are the AC1428-B006-F003
  scan (page 6 from Qwen) and the one-page report of about 3,400 words
  (Qwen's retry finished it at the doubled cap; Tesseract backs 92%). On
  "New Perspectives on Homosexuality" the 31B's retry came out whole, and
  the page is held for 14 differing words, as any page would be.

**The live run, resumed (5 December, 19:0x):** the other 73 scans, 1,565
pages, reusing the 31B's 587 copies already made
(`data/reports/transcribe-run-2026-12-05b.log`).

## Review of the held copies (6–7 December)

The resumed run stored 35 copies and held 38. The 37 English held copies
were reviewed by Claude Code against the page images (6 December): 28 were
kept and 9 withdrawn. The held copies in Dutch, Spanish, French, Czech and
Arabic are still open.

- **Why copies were withdrawn:** a sentence left out, words changed inside
  a quotation, a name "corrected" into another name, wording made up on a
  faint or degraded page. One was withdrawn because the scan's own text
  layer is right and the vision copy "corrected" one term three times; it
  is read from that text.
- **Page-level review (7 December, rule `transcribe-pages/v1`).** The
  other 8 withdrawn copies were made again from the pages already copied
  (no model calls; the same version ids), and their 31 held pages were
  checked against the images. 3 copies were kept with 6 pages taken from
  another copy (4 from the second copy, 2 from Tesseract) and read again.
  On the other 5 a wrong page had no right copy. After Sérgio's P2 answer
  (rule `transcribe-pages/v2`), 4 of them were made again and kept with
  those 6 pages left untranscribed (205 of their 211 pages read); they wait
  for him under *Pages to settle*. A 2-page leaflet with both pages wrong
  stays withdrawn and is read from its earlier text.
- **What the review shows.** Where a page is hard to read (faint, faxed,
  a dark gutter), the two models go wrong in different words, and on some
  pages both make the same change (for example "ex-ex-gay" written as
  "ex-gay"), which the comparison cannot show. Tesseract, where it reads
  at all, makes character slips but does not invent words.
