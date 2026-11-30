# sogice-archive-database — instructions for Claude Code

A research archive of SOGICE (sexual orientation and gender identity change
efforts) material, worldwide with a European focus. Sole researcher: Sérgio
Galvão Roxo (UiB). One evidence store feeds six products: lexicon, catalogue/wiki,
2D network, WebXR exhibition scene, archive search and documentary packets.

Above all it is Sérgio's research tool: a searchable archive of everything he
has encountered on the topic, and the basis for the socio-educational work he
makes from it (lexicon, wiki, VR documentary, teaching). Design for finding
and citing things, and for reuse in outputs not planned yet (`docs/PLAN.md`,
Purpose).

The full plan is the "SurvivingSOGICE — Project Redesign" doc (9 Nov 2026).
`docs/PLAN.md` is the working summary. Read it before planning work.
An orchestrator starting cold reads `docs/ORCHESTRATION.md` next: who does what, in what order, with what gate.

## The core rule

A fact is stored once, as a **usage**: a short verbatim quote located by
software in a preserved source, with speaker, stance, language and date. Every
lexicon entry, tag, edge and documentary clip points back to usages. Nothing
is published as plain fact; edges read "Source X states…" with the quote.

## How the work is split

| Who | Does what |
|---|---|
| Python, no model | Fetch, preserve (Wayback), extract text, detect language, cut passages, full-text index, exact matching of seed vocabularies |
| Local models (Ollama on the Mac Studio) | Two independent readers: Gemma 4 31B and Qwen 3.8 27B, reconciled by software. Embeddings: EmbeddingGemma 2 (text, image, audio, video) |
| Claude agents (Claude Code / Cowork, Enterprise seat) | Review results and samples, score against the test set, propose prompt/vocabulary/rule changes as commits, organise the review queue. No API pipeline |
| Sérgio | Samples 30–50 AI decisions a week; final say on method changes |

The model quotes; software locates. Models never compute offsets.

## Decisions already made (9 Nov 2026)

- New project; SQLite + content-addressed files are the source of truth.
- Sanity is the publishing layer only, filled one way from each release.
- Languages: detect all; process English, then Portuguese, then Spanish.
- No human gate before publication. Every AI decision records actor, model,
  prompt version, quote, reason and audit verdict, and can be undone.
- All public testimony, from every side, is in scope with attribution.
- 10 Nov 2026: two readers. Gemma 4 31B and Qwen 3.8 27B each read every
  source; `reconcile` records agreement, which models read it and when;
  disagreements are disputed, not published. Reading time is budgeted per
  1,000 characters (15 s per reader), not per source. The Mac Studio may run
  continuously. See `docs/ACCOUNTABILITY.md`.
- 10 Nov 2026: a relation only one reader proposed is held from publication
  until reviewed. The review queue (`docs/REVIEW.md`) is worked by Claude
  Code with `/review-queue`; rulings are recorded decisions, never
  researcher-verified; low-confidence ones go to Sérgio.
- 10 Nov 2026: the review trial's seven rules adopted. Relations that need
  no judgement are decided by software after `reconcile` (`archive/rules.py`:
  ends must be names in the text; role lines are employed_by; a bare
  profession or a speaker label states nothing; amendments are authorship).
  Prompt read-v5 asks for the speaker's position on a ban, and software sets
  the stance from it. See `docs/REVIEW.md`.
- 11–12 Nov 2026: tags are made in a separate pass after reading, on the
  readers' statements, by two taggers (the reading pair): actor, terms
  used, tactics, practices, functions, each marked as used or only
  described. No harm tags. Excerpts (testimonies, prayer and conversion
  scripts, course structures, counter-sermons, new terms) are kept whole.
  Everything passes a verification step. See `docs/TAGGING.md`.
- 19 Nov 2026: tag-v5 with the actor rules `actors/v2` is the frozen
  tagging prompt (D4). Reading stays read-v4; a separate stance pass
  follows it (D1): two models answer only the speaker's position and the
  position on a ban, software sets the stance where both turn it the same
  way (rule `stance/v1`), and what only one turns goes to review. See
  `docs/READING.md` and `docs/MODELS.md`. Validation is versioned
  (validation-v1, `docs/article/`), with Sérgio's judgement as the
  reference.
- 24 Nov 2026: a definitions pass (D32 b). The reading pair copies each
  term a glossary or terminology text defines with the text's own words
  (prompt definitions-v1); software locates the words and links terms to
  the lexicon by exact label; rule `definitions/v2` compares the readers.
  LangExtract was piloted and not adopted. New terms are candidates for
  Sérgio, never added automatically. See `docs/DEFINITIONS.md`.
- 24 Nov 2026: acronyms (D34). Software reads what each source spells out
  ("Sexual Orientation Change Efforts (SOCE)") and rule `acronyms/v1`
  holds an acronym match whose source gives it another meaning (the
  Norwegian "skadelig seksuell atferd (SSA)"; bare ILGA beside
  ILGA-Europe). Holds lift when the lexicon learns the wording. See
  `docs/ACRONYMS.md`.
- 26 Nov 2026: the faith-practice boundaries (D5, in part). Divide by what
  is done: spirits cast out or renounced is Deliverance; prayer asking God
  to heal or change someone, their own prayer included, is Spiritual
  Healing; counsel, accountability or discipline is Pastoral Care.
  Exorcism goes by the source's own word. A setting named without what is
  done there is not a practice. The definitions are Sérgio's recorded edits
  in a dated seed (`redefine`). See `docs/TAGGING.md`.
- 28 Nov 2026: the rest of D5; the tag lists are frozen. A prayer is a
  prayer script whoever says it (rule `tags/v3` pairs the two script
  kinds). All affirming theology is a counter-sermon: review applies this,
  but the tagging prompt says less until a tag-v6. ROGD-type claims are
  Anti-Trans/ROGD only. Recruitment Frame is direct address only. The 19
  actor types are frozen.
- 28 Nov 2026: Sérgio's week-1 fixes adopted (he left the course of action
  to the orchestrating session). Reconcile v4 settles four kinds of false
  dispute: one name spelled two ways; the source's own words given to its
  author or to its publisher; employed_by against affiliated_with; a type
  against other_stated. Software also records credit lines (rule
  `credits/v1`) and note markers (`notes/v1`), each as a located usage with
  a `cites` relation. See `docs/REVIEW.md` and `docs/CREDITS.md`.
- Releases: GitHub (code, static site); Zenodo or DataverseNO (dataset + DOI).
- Target: working exhibition demo by 31 March 2027.

## Boundaries

- This repository is public. Never commit source texts, PDFs, media, the
  database, model outputs or credentials. They live under `data/` (ignored).
- One resident model at a time on the Mac Studio (64 GB).
- No signed approvals, budgets, ledgers or recovery machinery. A failed job
  is retried once, then marked failed; the batch continues.
- No silent merges: exact or variant matches attach; other merges are
  recorded AI decisions; embedding similarity alone never merges.
- Model names live only in `config/models.yaml`.

## Where old material lives

- Old repo: `~/surviving-sogice-ingest` (retired). Live old code is on its
  branch `codex/archive-evidence-foundation`; read with
  `git -C ~/surviving-sogice-ingest show codex/archive-evidence-foundation:<path>`.
  `docs/PORTING.md` lists what to bring over.
- Old project data: `~/Library/Application Support/SurvivingSOGICE/projects/surviving-sogice/`
  (source queue `state/source_queue.db`, registry `state/knowledge.db`).
- Evaluation sources (French report 4501, Exodus, Harvest covenant):
  `~/surviving-sogice-ingest/Transfer/SurvivingSOGICE_Complete_Package/`.
  Use locally; do not commit.

## Conventions

- Python 3.10+, standard library first; SQLite with FTS5; `sqlite-vec` for vectors.
- Every module has tests; `pytest` must pass before a commit.
- Write plain-language docs in `docs/`; keep one plan, not many.
