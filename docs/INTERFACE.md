# The researcher interface (S7)

A local web app where Sérgio answers the weekly sample and the packets the
reviewers left for him, looks at any record with its history, and undoes a
decision. Every answer and every undo is a decision in his name
(`actor_kind = 'researcher'`), recorded the moment he saves it.

D14 (revised 5 Dec 2026): a polished web app, not Streamlit, not Flutter.
The actions are Python functions (`archive/researcher.py`); the server is the
Python standard library (`archive/server.py`); the pages are rendered on the
server (`archive/pages.py`) with one stylesheet and one small script
(`archive/static/`). No build step, no framework, no login: one user.

## Starting it

```bash
.venv/bin/python -m archive serve                 # http://127.0.0.1:8766/
.venv/bin/python -m archive serve --db COPY.db --folder data/scratch/review   # a copy, for trying things
```

- It listens on 127.0.0.1 only. Port 8766 by default; 8765 was the OLMo
  review page's own server (retired 5 Dec, below) and is refused.
- `--db` (default `data/archive.db`) and `--folder` (default `data/review`,
  where the weekly-sample keys and the packets are).
- A yellow label in the top bar names the database when it is not the live
  one.

### Always running (since 5 Dec 2026)

Sérgio asked for one hub with less running ("combine the pages to have less
stuff always running"), so the interface runs as the LaunchAgent
`org.sogice.researcher-app` (`~/Library/LaunchAgents/`; outside the repo).
It starts at login, restarts if it stops, logs to
`~/Library/Logs/sogice-researcher-app.log`, and serves the training-data
review pages too (below). The pages, packets and sheets are read on every
request, so new weeks, packets and published corpora need no restart; a
changed `archive/` module does:

```bash
launchctl kickstart -k gui/$(id -u)/org.sogice.researcher-app      # restart after a code change
launchctl bootout gui/$(id -u)/org.sogice.researcher-app           # stop
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/org.sogice.researcher-app.plist   # start
```

### The training-data pages (D35)

`--training-page INDEX_HTML --training-sheet SHEET` serves the training-data
review pages at `/training-data/` (`archive/training_view.py`), with a
"Training data" link in the top bar and a panel on the overview: each
corpus, its entries and how many he has ticked. The pages themselves are
built outside the repository, because they carry snippets of the training
corpora (`data/scratch/training-data-view/`, with `sites.json` listing the
other corpora); ticks are saved into each page's review sheet as before,
through the interface's host, origin and JSON checks. These pages keep their
own inline script and style, so they get a policy that allows those; the
interface's own pages keep the strict one.

They replaced the review page's scratch server and its LaunchAgent
(`org.sogice.review-page`, port 8765, set aside in
`data/scratch/training-data-view-build/retired/`) and its Tailscale entry.

**Comparing the sources** (6 Dec 2026; Sérgio: "so we can see the graph of
each and all together and I can select the sources"). The top bar's
"Training data" opens `/training-data/compare`, an interface page with the
strict policy. He ticks the corpora to compare and chooses all together or
each source, which kind of concept, and how many rows. It shows three things:

- **The review sheets.** Per source: entries, addresses, new sites, pages
  already held and ticks. "Together" counts each address once; documents
  without an address can't be matched across corpora, so they are added up.
- **How often each concept occurs.** The count is the occurrences of the
  concept's specific labels, as on each page. All together stacks the
  sources in one bar per concept, which adds the counts up; the corpora
  overlap in part, so the page says so. Each source gives one graph per
  corpus, each on its own scale.
- **The sites with the most pages.**

Everything is read from the data each built page carries, and kept until the
page changes. The sources keep one colour each, in the menu's order (checked
for colour-blind separation in light and dark). Hovering or focusing a bar
shows its numbers, and a table gives them all.

### From his other devices (Tailscale)

As with the review page, Tailscale forwards to the local port and the server
never listens beyond 127.0.0.1. It needs one `tailscale serve` entry on the
Mac Studio, added with his approval (existing entries stay as they are):

```bash
tailscale serve --bg --https=8766 http://127.0.0.1:8766
```

and the server started with that address as an allowed origin:

```bash
.venv/bin/python -m archive serve --origin https://MAC-STUDIO.TAILNET.ts.net:8766
```

Every request must name one of the expected hosts (127.0.0.1 or localhost
on this port, or an `--origin`), against DNS rebinding. A save must come
from one of those origins, as JSON; anything else is refused. Pages carry a
strict content security policy (only the app's own script and stylesheet).

## Screens

**Overview** (`/`): the weeks drawn, how far each is answered, the packets
waiting, his last decisions with an undo button.

**Weekly sample** (`/week/N`), screen (a). All items on one page, a rail
with the item numbers and the progress. Each item shows the source (title,
site, date, publisher, author; links to the page, the Wayback copy and the
text held), the quoted words marked in their context with the location (page,
time in a recording, passage), and the reading: speaker, attribution and
stance for a statement; subject, relation and object for a relation; the term
for a definition; two readings A and B for a disputed pair.

Blind until answered: no model names, no agreement, no rule, no state, no
link to the record. A repeated item (to measure his consistency) looks like
any other and is shown as it was before his first ruling.

The answer: *agree*, *disagree* or *correct* (for two readings: *A*, *B*,
*both*, *neither*), and a note. *Correct* opens the record's fields filled in
with what is recorded; he changes what is wrong. Once saved, the item says
what the answer did ("reading A: confirmed; reading B: rejected", "corrected
and confirmed (stance: … → …)") and links the records. *Change* gives another
answer (the first is undone, then the new one recorded); *Clear* undoes it.

**For you** (`/packets`, `/packet/ID`), screen (a): the "for the researcher"
packets (`data/review/researcher/`), as the reviewer saw them, with the source
block and the reference lists folded. Two readings: A, B, both, neither; one
record: agree (A is right), disagree, correct; a group of statements: agree
with the ones that do not show it ticked. The reviewer's note stays folded,
marked as a model's and not checked by him.

**Records** (`/record/TABLE/ID`, `/source/ID`, `/text/VERSION`), screen (b):
the record with its source and passage, its fields, the tags, relations or
statements linked to it, and every decision on it, newest first, with who made
it (him, a model, a rule), what changed and why. A decision that can be set
back has an *Undo* button, which asks for a reason. Confirm, reject or dispute
the record from here too (a reason is required). "Checked by you" appears only
when his ruling is the record's standing one; a reviewer's or a rule's never
shows as his.

**Pages to settle** (`/transcription`, `/transcription/VERSION/N`; Sérgio,
7 Dec, P2: "it would go back into review part of the app where I could
confirm the information and push into the queue"): the pages of vision
copies that a reviewer left untranscribed because no copy of them was right
(rule `transcribe-pages/v2`, `docs/TRANSCRIBE.md`). Each page is shown beside
its scan (rendered once from the scan, kept under `data/transcribe/pages/`),
with the first model's copy, the second model's copy and Tesseract's reading,
and a box to type the page. *Correct this copy* puts a copy in the box to be
corrected. He picks the copy that is right, or types the page, gives a
reason and confirms: the copy is stored again in his name, indexed at once,
and the copy before it is kept but no longer read. The source then waits to
be read again: the list under the pages shows the sources whose copy changed
since their last reading (a vision copy, or a fresh OCR copy that replaced
an old text layer, rule `ocr-layers/v1`), and `python -m archive transcribe
--read-again FILE` writes them for the next model run. The overview counts both. Undo the
decision to read the copy before again.

**Dates and authors** (`/dates`, `/dates/SOURCE`; W5, Sérgio, 9 Dec: draft
values, "confirmed in the app", low-confidence and not-found ones listed
there): what the sources print about themselves, as rule `printed/v1` found
it (`docs/PRINTED.md`). Three tabs, each source in one, read sources first,
fifty to a page: *To confirm* (what the rule could not settle: several dates,
a year alone, a date that reads both ways, two bylines, page code and page
disagreeing; nothing was changed), *Not found* (sources read, or held as a
PDF or Word file, with no published date or no author, nothing printed
found) and *Drafts* (values the rule stored, to check later). A source's
page shows every dated line found, with its kind (published, updated,
translated …), its precision (year only, month and year, full date), the
line as printed and where (first page, page code, the printed page, with a
link into the text held), and the byline and "Published by" line taken. The
form has the published date (as precise as printed: `2022`, `2022-10`,
`2022-10-03`; "as printed" or "approximate"; or "the source prints no date"),
the other dates it prints, the author (or "prints no author") and the
publisher. He ticks the fields he answers; the open ones are ticked. *Save
and next* records one researcher decision per field, in the day's run for
this screen: confirmed as it is, or corrected, filled or cleared. Answered
fields leave the lists and the rule leaves them alone; each decision has an
undo on the source's page. The overview counts the three lists.

**Your decisions** (`/decisions`): the last 100, newest first.

## What an answer does

| Answer | One record | Two readings |
|---|---|---|
| agree | confirmed, `researcher_verified` | — |
| disagree | a statement: disputed (its words are there; the reading is wrong); anything else: rejected | — |
| correct | the fields he changed, then confirmed; with only a note: disputed, the note kept | — |
| A / B | — | the one picked confirmed, the other rejected |
| both | — | both confirmed; two copies of one statement: the first reader's kept, the other folded into it |
| neither | — | both rejected |

The same mapping serves the Markdown sheet (`scripts/weekly_sample.py
--record`), through `researcher.rulings_for`. A repeated item changes no
record: its answer is an `audit` decision. A week answered in the interface
needs no recording; `scripts/weekly_sample.py --week N --results` writes its
`week-NN-results.md` from the decisions.

## The actions (`archive/researcher.py`)

Each is one short transaction (`BEGIN IMMEDIATE` … commit) that changes the
record and appends the decision, so a model job writing at the same time
waits a moment at most (`busy_timeout`). Each is tested, undo included.

- `confirm`, `reject`, `dispute`, `edit` (the settable fields, `EDITABLE`:
  every column a reviewer may correct, and a source's title, publisher and
  author);
- `undo_decision`: one decision set back, his or a model's. Refused when the
  record has changed since (a later decision, or a value that is no longer the
  one it set): undo the later one first. A reader's proposal has no earlier
  state to set back;
- `attach_file`: a PDF or Word copy as a version of a source
  (`manual_upload`, `researcher_copy`); undone while no text has been cut from
  it;
- `set_speakers`: who speaks in a recording without speaker labels
  (`data/speakers/<source>.json`, as `archive speakers` writes it);
- `answer`, `clear_answer`: his answer to a weekly-sample item or a packet;
- `confirm_page`: a page left untranscribed, settled from one of its copies
  or typed from the scan (`transcribe.confirm_page`); `undo_decision` takes
  the new copy out again (`transcribe.undo`).
- `printed.settle` (in `archive/printed.py`): his answer on a source's
  published date (and the other dates it prints), author and publisher, one
  decision per field (`confirm` or `edit`); a source's published date and its
  certainty are settable fields now (`EDITABLE`), so `undo_decision` sets
  them back.

## Keyboard

`j` / `k` next and previous item · `1`–`4` choose an answer · `n` note ·
`Enter` save (`⌘ Enter` in a note) · `e` change a saved answer · `Esc` leave
a field · `g o`, `g w`, `g p`, `g d`, `g t` overview, weekly sample, packets,
decisions, dates · `?` the list.

## Not yet

- Screens (c) review lists (doubtful PDF and title matches, failed sources,
  lexicon candidates), (d) attach a PDF to a source, (e) wordings and
  acronyms. The functions for (d) and the speaker list exist; their screens
  do not.
- Search (S9) to find a record; for now a record is reached from an item, a
  packet or a decision.
- Drawing a week from the interface (a session draws it with
  `scripts/weekly_sample.py --week N`).
- Running it permanently (a LaunchAgent like the review page's) and the
  Tailscale entry: both with Sérgio's approval.
