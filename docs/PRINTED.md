# Dates, authors and publishers the sources print (rule printed/v1)

Sérgio's week-2 sample (7 Dec 2026) found that 7 of the 8 sources behind his
notes lacked or misstated a date or an author that the source prints
(`data/review/researcher/week-02-findings.md`, finding 4). PDFs and Word
files had no date at all, because only web pages were dated (by htmldate),
and htmldate often took a page's "modified" date. `archive authors` never
read a printed "Author:" or "By" line.

He accepted the fix on 9 December (W5 in the decisions doc), with a note
that shapes it: these are **draft values, to be validated later**. Clear ones
are stored as drafts. Ones with low confidence, and sources where nothing was
found, are listed in the researcher app for him to confirm, correct or fill.
Expect undated documents, dates with only a month and a year or only a year,
and several dates on one document (published, last modified, translated):
each kind is kept with its precision, and a day is never invented.

Code: `archive/printed.py` (the rule), `archive/printed_view.py` (the
screen). Software only, no model.

## What it reads

**Dates.**

- On the first page of a PDF or Word file, or of the transcribed copy of a
  scan: a date printed on a line of its own. It may follow a label
  ("Published", "Updated", "Fecha", "Translated", "Received", "Adopted", "©"
  and their forms in Spanish, Portuguese, French, German, Italian, Dutch and
  the Nordic languages), a place or a title ("Geneva, 3 May 2020",
  "Newsweek, December 1, 2008") or a weekday, and come before a time. A label
  alone on its line takes the date on the next line. "Received: …; Accepted:
  …; Published: …" on one line is three dates.
- In a document, a "Published by …, October 2022" line anywhere.
- On a web page, the dates its code declares (`datePublished` and
  `dateModified` of an article or the page itself, never of the whole site;
  `article:published_time`, `citation_publication_date`, Dublin Core, a
  `<time>` element) and the labelled dates its frame prints ("Published: Dec
  10, 2018", "Updated:" and the date in the next block). An unlabelled date on
  a web page is left alone: archive menus and related posts print many.
  A moment the code gives twice, in UTC (`2013-10-03T02:17:07+00:00`) and in
  the site's own time (`2013-10-02T21:17:07-05:00`), is dated by the site's
  time, the date the page prints (2 October).

Each date keeps its **kind** (published, updated, translated, submitted,
accepted, adopted or approved, copyright, accessed or printed) and its
**precision**: "October 2022" is `2022-10`, "2021" is `2021`, "3 May 2020" is
`2020-05-03`. Dates before 1900, after the copy was made, or impossible
("30 February") are refused.

A numeric date that reads both ways ("09/07/2024") is read the way the page
writes its other numeric dates: the Cureus article's "Review began
08/19/2024" shows it writes month first, so its "Published 09/07/2024" is
7 September 2024. With no such evidence only the year is proposed, with both
readings shown.

**Authors.** A line "Author: Name", "By Name", "Written by Name" (and "Por",
"Par", "Von", "Escrito por", "Autor" …) on a document's first page or in a web
page's frame, or the label alone with the names on the next line, for a
source without an author. The names must be persons' names: two to five
words, capitalised, not a menu or a heading ("By Sitting Date Plenary", "By
Topic"), not an organisation, not the site's own name (the checks of
`archive/authors.py`). A lowercase "by" counts only when the names are the
whole rest of the line ("by David Wilkerson", not a wrapped sentence). The
name is kept as printed ("Pastor John Smid"), only a role after a comma or in
brackets dropped, and what follows a role or a degree ("N. E. Whitehead,
Ph.D., Lower Hutt, New Zealand": a place) or starts another field ("Kris
Olsen (Author) Format: Paperback"). Home pages and lists get no author: a byline there is a
teaser's.

**Publisher.** A document line starting "Published by …" (and its forms in
other languages), for a source without a publisher: the organisation named,
up to a comma, a bracket or "in".

## Clear or not

| | Clear: stored as a draft | Not clear: proposed, nothing changed |
|---|---|---|
| Document date | one date (or several agreeing) on the first page, a month at least, or a labelled year | several different dates; a year alone; a season; a date that reads both ways; a date with a time; only an updated date |
| Web date | the page code and the printed label agree, or only one of them gives a date | the page code and the page disagree; the code declares several published dates; two printed published dates |
| Date held | none, or the page's updated date, or a less precise form of the same date | a different date (htmldate found another) |
| Author | one byline | two different bylines (three or more on a web page: a listing, nothing proposed) |
| Publisher | one "Published by" | several different ones |

The published date is always preferred over the updated one. A page whose
held date is its updated date and that declares no published date is
proposed for him with no date.

Never changed by the rule: a field he settled, a date with certainty `exact`
(from a DOI record or an upload date), an author or a publisher already
there.

## Records

Each value is a decision on the source by `rule:printed/v1`, in one run:

- a draft is an `edit`: the source's field set (a date's certainty is
  `inferred`), the earlier value in the decision, the line it came from as
  the quote, the copy and the span (`version_id`, `char_start`, `char_end`,
  in the copy's text, the printed page or the page code);
- a proposal is a `propose`: the value proposed, why it is not clear, and the
  same location; the source is not changed;
- dates of other kinds found where the published date does not change are an
  `audit` decision, so they are kept.

Every decision on a date carries `dates`: every dated line found on the
source's copies, each with its kind, value, precision, the line as printed and
where. `printed.source_dates(conn, source)` gives a source's standing list:
his, once he has answered, else the rule's last.

A run is undone in one step:

```bash
python -m archive review undo --run RUN_ID --reason "why"
```

The same run again records nothing new.

## His answers (the researcher app, `/dates`)

Three lists, each source in one of them, read sources first:

- **To confirm**: the rule's proposals;
- **Not found**: sources read, or held as a PDF or Word file, with no
  published date or no author, where nothing printed was found;
- **Drafts**: values stored by the rule, to be checked later.

A source's page shows every dated line found, the byline and the "Published
by" line, and a form with the date (and how sure: as printed or approximate),
the other dates it prints, the author and the publisher. He ticks what he
answers. Each field he answers is a researcher decision in the run of the
day's answers on this screen (`printed.settle`): `confirm` when the value
stays as it is, `edit` when it changes (a proposal taken, a draft corrected,
an empty field filled, a wrong value cleared). "The source prints no date"
sets the certainty `unknown` with no date; "prints no author" is recorded the
same way. A field he answered leaves the lists and the rule does not touch it
again. Each decision can be undone from the source's page.

## Reading again

The readers see a source's author, date and publisher. Sources already read
whose author the run set are written to a list,
`data/reports/printed-read-again-*.txt` (a sources file for `archive read
--sources-file`). They are not read here.

```bash
python -m archive printed --dry-run                  # report only
python -m archive printed                            # the archive
python -m archive printed --source SRC …             # some sources
```

The report (`data/reports/printed-*.md`) gives the counts, twenty examples of
each list, and every decision.

## First run (9 December 2026)

Tried three times on a copy of the database (`data/scratch/w5-dates/`), then
run on the archive (run `run_1c4a621538654ccca7aa934ceb40e828`), with the
same counts as the last trial. The trials found three faults, fixed before
the live run: a shop's "Format: Paperback" and a place after a degree read as
names, and a web page's UTC date taken for the day before or after the one it
prints.

| | |
|---|---:|
| Sources looked at (not merged) | 14,013 |
| with a web copy / a document copy | 10,850 / 1,273 |
| Drafts stored (`edit`) | 2,294 |
| published dates | 1,067 |
| authors | 1,206 |
| publishers | 21 |
| Proposed, nothing changed (`propose`) | 443 |
| dates | 402 |
| authors (two different bylines) | 41 |
| Dates of other kinds kept (`audit`) | 3,562 |
| Sources read whose author was set (to read again) | 54 |

Why dates were proposed: the held date is the page's updated date and it
declares no published date (185, most of them Transgender Map pages); the held
date is not one the source prints (76); the page code declares several
published dates (49, often a listing or a journal page with its online date);
a year alone on a line (39); only an updated date printed (11); a date with a
time (9); a season (8); the code and the printed page disagree (11); and a few
of each other kind.

In the app: 442 sources to confirm, 1,484 with nothing found, 1,850 with
drafts. The report is `data/reports/w5-dates-2026-12-09.md` (the last trial,
with the examples) and `w5-dates-2026-12-09-live.md` (the live run); the
read-again list is `data/reports/w5-dates-read-again-2026-12-09.txt`. A
second run on the copy recorded nothing new.
