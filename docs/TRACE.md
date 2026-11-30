# Source traces: what the archive did to a source, and what it found

A trace page shows one source's way through the pipeline. Each page shows
which steps are done, which are still to do and which failed, and what the
source yielded. It is the first version of the view Sérgio asked for ("all
documents have a mermaid of themselves"), and a prototype of the network
view: the second diagram already links people, organisations, terms and tags
through the source.

```bash
.venv/bin/python scripts/source_trace.py --source src_… [--source …] [--sources-file F]
```

The script reads `data/archive.db` read-only and calls no model. It writes
`data/reports/trace/<source_id>.md` and an index,
`data/reports/trace/index.md`, listing every page in that folder. The pages
quote the sources, so they stay under `data/` and are never committed.
`--max-nodes N` sets how many items the second diagram draws (30 by
default). `--db` and `--out` choose another database or folder; a folder
inside the repository must be under `data/`.

Diagrams are Mermaid. They show on GitHub, in Obsidian, in VS Code's
Markdown preview and in the Mermaid Live Editor. Each diagram is followed by
a table with the same content, so a page can be read without them.

## 1. Steps

A flowchart of the steps the database records for the source, in pipeline
order. Exact matching runs beside the two readers; the rest follow one
another.

| Step | What it is read from |
|---|---|
| Fetched and preserved | `source_version` (one row per preserved copy: route, file type), `fetch_attempt` outcomes, `source.archive_url` |
| Text extracted | the copy's text hash, extraction tool and `quality_flags` (`no_text`, `challenge_page`: failed) |
| Language | `source.language` and each passage's language, weighted by characters |
| Passages cut | `passage` rows: count, characters, date |
| Exact matching | usages with `found_by = 'exact_match'`; with none, whether the last matching run came after the passages were cut |
| First reader, second reader | `run` rows with role `reading` for this source, told apart by the models named for `reading` and `reading_second` in `config/models.yaml`: the current run's prompt, statements, relations and date; a failed or running run |
| Reconcile | current `assessment` rows: statements and relations agreed, by one reader, disputed (each pair counted once); to do when a reading is newer than the comparison |
| Stance pass | `audit` decisions by the `stance` and `stance_second` models (run job `stance`) on the source's statements: how many each answered; stances set by rule `stance/v1` |
| Tagging | each tagger's current tagging run (job `tagging`): tags and excerpts; the comparison's agreements |
| Review rulings | rulings that still stand on the source's records, by a rule (`rules`), a reviewer (`review`, publisher rulings) or the researcher; what still waits in the review queue (`archive/review.py`, the same list `review prepare` would write) |

Each node is marked **✓ done**, **· to do**, **✗ failed** or
**– not applicable** (for example, no statements to tag). Its colour and
border say the same thing. A step whose input is missing is to do, with the
reason ("waits for passages"). A source merged into another has its open
steps marked not applicable; the page names the source it was merged into.

The index gives each source one character per step, in this order, so open
work shows at a glance. `✓✓✓✓✓······` is a source that has been matched but
not read. "Next" names the first failed step, otherwise the first step to do.

## 2. What was found

A graph with the source in the middle. Speakers point to it; on the other
side are the lexicon concepts, entities (people, organisations,
publications), tags and excerpts found in it. The readers' relations
connect those items ("employed_by", "authored_by"…). Every node and edge
says how sure the archive is of it:

| Tier | Meaning | Shown as |
|---|---|---|
| **high** | an exact match of a lexicon wording that is not held; two readers agree; or a rule, reviewer or the researcher confirmed it | solid green |
| **one reader** | only one reader (or one tagger) recorded it, or it has not been compared yet. A relation in this tier is held from publication until reviewed | dashed amber |
| **disputed** | the readers disagree (another speaker, an opposite stance, another relation type); it waits for review and is not asserted | dashed red |
| **held** | a wording held for verification: a 'disputed' row in `concept_label`, which the matcher skips | dotted grey; never shown as found |

Held wordings are potential vocabulary, not findings. They are never counted
as found and never drawn as concepts. The page says how many the lexicon
holds and lists each one that occurs in this text, with an example. One grey
node says how many occurrences there are.

A node that gathers several records (a speaker's statements, a tag on
several statements) takes the strongest tier among them, and its label gives
the count per tier ("5 high, 10 one reader, 22 disputed"). Records that were
rejected or superseded (the second reader's copy of an agreed statement) are
not drawn. Rejected and superseded relations stay in the relations table,
marked "not shown".

The diagram draws at most `--max-nodes` items. It takes the largest of each
kind in turn (concept, tag, excerpt, speaker, entity, name), so the lexicon
terms are not crowded out by the many names the readers record. The rest
are listed under the diagram.

## 3. The facts

The same items in tables: concepts and entities (exact matches and how many
times the readers named each), speakers (statements per tier), relations
(tier, state, the readers' agreement, who ruled, the quote), tags and
excerpts, and the held wordings found in the text. Quotes are trimmed to
120 characters. An exact match shows its words in bold, with the text around
them.

## What the schema cannot tell (yet)

- **The step that cut a source's text into passages and detected its
  language has no run of its own.** The page shows the dates of the passages
  and the preserved copy, not when extraction or language detection ran.
- **Matching runs over the whole archive, not per source.** A source with no
  matches counts as done when the last matching run started after its
  passages were cut.
- **Reconcile and the stance pass record their source count, not which
  sources they covered.** The page infers them from the source's assessments
  and from the stance answers on its statements. A stance run that failed on
  a source is found in that run's list of failures.
- **The two readers are told apart only by model name.** A reading by any
  other model (an earlier reader or a trial) is listed as "other readings,
  not compared" and left out of what was found.
- **Where an exact match came from.** The usage does not record which
  wording matched it. A match counts as high because the matcher skips held
  wordings.
- **Review verdicts that went to the researcher** (`data/review/researcher/`)
  are files, not database records, so the page cannot see them. Packets
  already prepared but not yet ruled on count as waiting.
- **A source the researcher removed** is deleted from `source`; only the
  decision remains, so it cannot be traced.

## Building on it

The page is generated from the database each time, so it is never out of
date for long, and nothing in it is an edit. The second diagram is a first
cut of the network element. The next step is one graph across many sources,
with entities and concepts shared between them, built from the same query
and the same tiers.
