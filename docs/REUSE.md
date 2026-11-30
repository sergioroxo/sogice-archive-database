# Text reuse: where the same words travel

A testimony, a ministry's article, a press release or a statement is often
carried by several sites: reprinted word for word, quoted at length, or
copied with small edits. `scripts/text_reuse.py` finds those shared texts
across the whole archive, groups them into **reuse clusters**, says whose
words each one is when the archive knows, and keeps a site repeating its own
menus and footers apart from text travelling between sites. It is software
only: no model, no network, and the database is only read.
Code: `archive/reuse.py`; tests: `tests/test_text_reuse.py`.

It answers questions like:

- every ministry page that carries a text by a given person (by a byline,
  a signature or a copyright line next to the text, or as the readers read it);
- every source that uses a given quote;
- where a text went, in date order: ministry site → campaign page →
  parliamentary submission.

## How it works

1. **Words.** Each preserved copy's text is cut into words, compared without
   case, punctuation or spacing. Bot-check pages and missing copies are
   skipped. Copies of one source, and sources merged into it, count under
   that one source (its keeper).
2. **Anchors.** Every run of eight words gets a number (a hash); one run in
   four, chosen by that number, is kept as an anchor, so the same run is kept
   in every copy that has it.
3. **Links.** Copies that share anchors are compared. Between sites, each
   site's first copy stands for the site; inside a site, each page is
   compared with the site's first page. A menu on 300 pages costs 300
   comparisons, not 45,000.
4. **Shared segments.** Anchors in the same order and close together make
   a chain, widened word by word while both texts agree. A segment is kept
   when both sides have at least 20 words and share at least a quarter of
   their anchors (a near copy with edits still counts).
5. **Clusters.** Segments join when they cover about the same words in one
   copy. A shorter text inside a longer shared one (a quote from a reprinted
   report) stays a cluster of its own, marked as **part of** the longer one.
   Joining them instead would chain every text that quotes a report to every
   compilation that reprints it (first trial: one cluster of 2,259 sources).

## What a cluster says

- **Records.** Each member is a source, with its copies, character offsets,
  passages and the first 600 characters of its shared text. Forty
  reproductions are forty records; how many independent origins lie behind
  them is not known and is never guessed.
- **Furniture or circulation.** Furniture: every member on one site (the
  site repeating itself). Circulation: two or more sites. A site is a
  registrable domain (a channel on YouTube and Vimeo). One organisation's
  several domains count as several sites; `docs/FINGERPRINTS.md` may show
  they are one, which this tool does not use.
- **Readers skip.** The matcher treats a passage repeated word for word on
  three or more sources as page furniture, and the readers never read it.
  Each copy says whether its shared text lies wholly in such passages.
- **Route.** Members in date order by the earliest evidence the archive
  holds: a published date from the page (usually "inferred") or the
  earliest Wayback capture. The earliest member is the earliest *evidence*,
  not proof of origin. A copy fetched live shows only that the text existed
  when it was fetched.
- **Whose words**, each marked with how the archive knows:
  - *stated in the text*: a byline or "Author:" line at the top of the
    shared text (or just before it), a signature at its end, a copyright,
    "reprinted from" or "source" line at either end; or the page's author
    (`source.author`, which `archive/authors.py` takes only from what the
    page prints) when the shared text is at least half the page;
  - *from the reading*: the readers' usages inside the shared text: the
    speaker, or the party the speaker quotes;
  - *unknown*: neither.

  A name the text only mentions (an exact match of a registry entity, or
  the name found by full-text search) is listed as *named in the text*,
  never as its author. A byline far inside a long text heads a part of it,
  and a byline after the text heads the next one: neither is used. In the
  answers, a name stated by at least half of the members is marked *in most
  members*; one stated in a few members is often a page's own footer next to
  a text it did not write.
- **Hint.** Reference list, scripture or template (cookie banners, the
  Internet Archive's donation banner in Wayback captures, licence lines): a
  guess from the text's shape, used only to group the report.

## Using it

```bash
.venv/bin/python scripts/text_reuse.py build --focus "Frank Worthen"   # about 2 minutes for the archive
.venv/bin/python scripts/text_reuse.py who "Frank Worthen"            # sources carrying text attributed to X
.venv/bin/python scripts/text_reuse.py cluster reuse_…                # all sources reusing cluster C
.venv/bin/python scripts/text_reuse.py route reuse_…                  # its route by date
.venv/bin/python scripts/text_reuse.py quote "words of a quote"       # every source holding these words
```

`build` writes `data/reports/text-reuse-<date>.json.gz` (the clusters, which
the other commands read) and `…md`, the report: numbers, the top clusters by
number of sites, examples side by side, a worked example per `--focus`
name, the sources the furniture rule leaves unread, and what the archive
could not tell. `--db` takes a copy made with
`sqlite3 -readonly data/archive.db ".backup data/scratch/COPY.db"`.

## Limits

- Shared texts under 20 words are not found; nor are translations,
  paraphrases, or text broken by OCR or by hyphenation across lines. A text
  with a long insertion or a replaced paragraph shows as two clusters.
- Bylines are found only in the written forms above. A name not in the
  entity registry is matched as written: its spellings are not joined.
- Most of the archive is not read yet, so *from the reading* is rare.

## First run (23 November 2026)

On a read-only copy of the archive (13,417 copies, 37 million words; under
two minutes): **21,433 clusters**, 14,587 of them between sites (44,496
records) and 6,846 a site repeating itself. Of the circulating texts,
software guesses 2,618 are reference-list entries, 898 scripture and 125
templates; the rest are prose: professional statements, laws and bills,
church documents, ministry articles and testimonies. 761 circulation
clusters have a stated author, 65 one from the reading, 13,761 none.

Worked example: Frank Worthen, co-founder of Exodus and founder of Love in
Action. He entered the registry the same day, proposed by the readers of
the glossaries, without name variants, so the matcher does not find him
yet; the tool matches his name as written. 19 clusters are attributed to
him, 9 of them by most of their members: his bylined article "Ex-Gay:
Fact, Fraud or Fantasy?" is carried by five ministry and college sites from
1999 (a Wayback capture) to 2021; three more of his articles are on three
or four sites each.

Of the 999 passage texts the matcher sets aside as furniture (word for word
on three or more sources), 802 are carried by two or more sites. 219
sources have at least half of their text set aside, so the readers barely
see them; among them a Scottish Parliament committee report, a US
congressional hearing and a collection of change-effort testimonies, each
posted on three sources.

## Not decided yet

Whether clusters are stored in the database, and whether the furniture rule
for reading changes, are decisions for Sérgio (proposed 23 November with the
first run).
