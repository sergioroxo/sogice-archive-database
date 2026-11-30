# Related tools: free and open-source software that already does parts of this (23 Nov 2026)

A survey of existing free and open-source software, standards and
reference data that already cover parts of what this archive does, or
could add to it. It is a reading list, not a plan: nothing here is
adopted until Sérgio decides. `docs/PLAN.md` stays the one plan.

**How to read it.** Each section starts with the part of the pipeline it
concerns, then lists tools with what they do and how they could help here.
The verdicts are:

- **Use**: could be added now with little effort, without changing the
  design.
- **Borrow**: take the idea, format or data model, not the software.
- **Compare**: an alternative to something we built; worth testing against
  ours on the test set.
- **Later**: fits a later product (wiki, network, WebXR, teaching).

**Caveats.** Compiled from knowledge up to mid-2026 and not checked
online for this note. Licences and project status change (several
"open" projects moved to source-available licences in 2023–25), so check
before adopting anything. Tools that are free but **not** open source are
marked as such. Anything that would send researcher copies, the database
or unpublished readings to a hosted service conflicts with the
boundaries in `CLAUDE.md` and is noted.

---

## Short list: the twelve most useful

| # | Tool or standard | For | Verdict |
|---|---|---|---|
| 1 | **Datasette** (+ Datasette Lite, Pagefind) | Instant search and browse over the SQLite release; static public search | Use |
| 2 | **Unitex/GramLab**, **FreeLing**, **simplemma**, **LemmInflect** | Generating plural and inflected labels, incl. Portuguese/Spanish head-first plurals | Use (as proposal generators) |
| 3 | **W3C Web Annotation selectors** (TextQuote/TextPosition) | A standard shape for "quote + where it sits" | Borrow |
| 4 | **OntoLex-Lemon** + **Skosmos** or **Lexonomy** | Publishing the lexicon with forms, senses and attested usages | Later |
| 5 | **Homosaurus** and **Wikidata** | Linking concepts and entities to shared LGBTQ+ and general identifiers | Borrow |
| 6 | **INCEpTION**, **Argilla** or **Grist** | The researcher review interface | Compare |
| 7 | **LangExtract** and **GLiNER** | Source-grounded extraction; cheap third opinion on entities | Compare |
| 8 | **Gephi Lite** + GEXF export, **3d-force-graph-vr** | 2D network exploration; a quick WebXR network prototype | Later |
| 9 | **IIIF AV** manifests + **OpenTimelineIO** | Documentary packets that open in viewers and video editors | Later |
| 10 | **Splink** / **nomenklatura** | Entity and source deduplication with recorded judgements | Borrow |
| 11 | **Browsertrix Crawler** (WACZ) | Capturing JavaScript-drawn pages that now yield no text | Use |
| 12 | **WhisperX** + **pyannote.audio** | Word-timed, speaker-separated transcripts of testimony | Use |

The rest of the document gives the long list, by pipeline stage.

---

## 1. Preserve: capturing and replaying web pages

We fetch, look up Wayback, store bytes by hash and extract text. The
preservation report lists large pages with almost no text (usually drawn
by JavaScript); these tools address that gap and the long-term format.

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Browsertrix Crawler** (Webrecorder) | Headless-browser crawler; writes WARC/WACZ | Re-capture the "large page, little text" list with a real browser, so JavaScript content is kept and extractable | Use |
| **WACZ / WARC formats**, **warcio** | Standard web-archive containers | Store a page and its assets as one self-describing file next to our hashes; readable by every web-archive tool | Borrow |
| **ReplayWeb.page**, **pywb** | Replay archived pages in a browser | Let Sérgio see a preserved page as it looked, from local files, in the researcher interface | Later |
| **ArchiveBox** | Self-hosted "save this URL" archive (HTML, PDF, screenshot, WARC) | A model for one-click capture from the browser while browsing; screenshots as visual evidence | Compare |
| **SingleFile** / **monolith** | Save a page as one HTML file | Quick manual captures Sérgio makes while browsing, attached like his PDFs | Use |
| **EDGI `wayback`** (Python) and **web-monitoring-diff** | Query Wayback CDX; diff two page versions | Track how a ministry's wording changes over time (e.g. "ex-gay" removed after a ban); diffs as evidence of rebranding | Later |
| **Memento / TimeTravel** | Find captures across many web archives, not only the Internet Archive | Fallback when Wayback has no copy (archive.today, national archives) | Compare |

## 2. Extract: text from PDFs, scans and audio/video

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **GROBID** | Turns scholarly PDFs into structured TEI (title, authors, sections, references) | The ~210 academic articles: reliable metadata, section headings, and the reference list (who cites whom becomes a network layer) | Use |
| **Docling** (IBM) | Layout-aware PDF/DOCX to Markdown/JSON; tables, reading order | The two-column PDFs and tables now on the review list; keeps page numbers | Compare |
| **Marker** | PDF to Markdown with layout models | Same problem as Docling; test both on the French report | Compare |
| **OCRmyPDF** + **Tesseract** | Adds a searchable text layer to scanned PDFs | Scanned PDFs are flagged now; this makes them searchable (still flagged as OCR) | Use; built 26 Nov as `archive ocr` |
| **Apache Tika** | Text and metadata from almost any file format | Catch-all for odd formats in the Syncthing collection | Compare |
| **WhisperX** | faster-whisper plus word-level timestamps and alignment | Exact clip boundaries for documentary packets; quotes located to the word | Use |
| **pyannote.audio** | Speaker diarisation ("who spoke when") | Separates interviewer from witness in testimony videos, so speaker attribution has a basis (model weights need accepting terms on Hugging Face) | Use |
| **aeneas** | Forced alignment of known text to audio | Align published transcripts to the audio they came from | Later |
| **ELAN** (Max Planck Institute) | Time-aligned annotation of audio/video | Hand-annotating a testimony video in tiers (speech, gesture, on-screen text) | Later |

## 3. Language detection

lingua is in use and is a good choice. For cross-checking short or mixed
passages: **fastText lid.176**, **GlotLID** (very many languages, useful for
minority and regional languages in Europe) and **CLD3**. Verdict: Compare,
only if lingua shows trouble on short passages.

## 4. Matching word variations

The matcher (`archive/match.py`) finds listed labels exactly, with
separators folded; variants must be listed as labels (D28 (a)). The
gap is generating those variants, especially plurals in Portuguese and
Spanish, where the first word changes ("terapia de conversão" →
"terapias de conversão"; "ministerio ex-gay" → "ministerios ex-gay").
The tools below keep the exact matcher as it is and only **propose** new
labels, as dated additions files for Sérgio to approve.

### Inflection and lemmas

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Unitex/GramLab** (+ DELA dictionaries) | Finite-state dictionaries for many languages, including Portuguese and Spanish; inflects **compound words** (MULTIFLEX) | The best fit for head-first plurals of multi-word terms: it knows which word in "terapia de conversão" inflects | Use |
| **FreeLing** | Morphological analysis for Spanish, Portuguese, Catalan, Galician and more | Lemma and number for each word; check a proposed plural is a real form | Use |
| **simplemma** (by the trafilatura author) | Small, dependency-light lemmatiser for ~50 languages | Fits "standard library first"; lemma lookup to group forms in `lexicon_gaps.py` reports | Use |
| **LemmInflect** / **pyinflect** | Generate English inflections from a lemma | Replace the hand-written English `plural()` with a tested one (irregulars, -y → -ies) | Use |
| **Hunspell** dictionaries (pt-PT, pt-BR, es, en) | Spell-checking dictionaries with affix rules | Validate that generated forms exist; covers both Portuguese standards | Use |
| **spaCy** (Matcher on `LEMMA`) and **Stanza** | Lemmatisation and part-of-speech for en/pt/es | A diagnostic pass: lemma-match all passages to find forms the label list misses, then propose them as labels. Not a replacement for exact matching | Compare |
| **SQLite FTS5 snowball tokenizer** (`fts5-snowball`) | Stemmed full-text search in many languages | Researcher search that finds "conversões" when typing "conversão"; the evidence matcher stays exact | Use |

### Fuzzy and fast matching

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **pyahocorasick** / **FlashText** | Match thousands of labels in one pass | Speed when the label list grows with pt/es | Later |
| **RapidFuzz** | Fast fuzzy string similarity | Find near-misses (typos, OCR errors, "homossexualidade" vs "homosexualidade") for review, never as automatic matches | Compare |
| **`regex` module** (fuzzy matching `{e<=1}`) | Regular expressions with error tolerance | Same as above inside the existing regex approach | Compare |

### Term discovery (new terms the lexicon lacks)

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **TermSuite** | Multilingual terminology extraction with **term variant detection** (syntactic, morphological, cross-language) | Propose candidate new terms and group their variants; check Portuguese support before relying on it | Compare |
| **pke**, **YAKE**, **KeyBERT** | Keyphrase extraction | Candidate terms per source for `lexicon_gaps.py` | Compare |
| **NoSketch Engine** (open-source Sketch Engine core), **BlackLab**, **CQPweb / Corpus Workbench** | Corpus query: concordances (KWIC), collocations, CQL queries over lemmas and parts of speech | A linguist's view of the corpus: every "struggle with" in context, what words sit next to "healing"; good for the article and for spotting senses that differ (the French pp. 48–49 test case) | Later |
| **Voyant Tools**, **TXM** | Browser-based text analysis; textometry | Teaching and quick exploration of a release subset | Later |
| **AntConc** | Concordancer (free, **not open source**) | Familiar to linguists; reads plain text exports | Later |

### Cross-language links between terms

**OPUS-MT** (Helsinki-NLP), **Argos Translate / LibreTranslate** and **NLLB**
run locally and can give reference translations of pt/es passages for
reading and review. Translations are never evidence and never quoted
(same rule as for captions). For linking an English concept to its
Portuguese and Spanish wording, the embeddings already planned plus
Wikidata labels (section 7) are enough. Verdict: Later.

## 5. Reading and extraction with local models

The design rule is "the model quotes; software locates". Some open tools
are built on the same idea.

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **LangExtract** (Google, Apache 2.0) | LLM extraction where every item is grounded to exact character spans in the source; works with Ollama; has an HTML viewer of highlights | Very close to our quote locator. Worth comparing its alignment (fuzzy span matching) with ours on the test set, and borrowing its highlight viewer for review | Compare |
| **GLiNER** (multilingual variants) | Small zero-shot entity recogniser (runs on CPU) | A cheap, independent third signal on entities (person, organisation, law) to flag what both readers missed; does not need a resident large model | Compare |
| **NuExtract** | Open-weights model fine-tuned for template-filling extraction | Candidate small reader for mechanical fields; fits the fine-tuning idea | Later |
| **ReLiK** | Joint entity linking and relation extraction | Benchmark only; our closed relation vocabulary is narrower | Later |
| **Ollama structured outputs**, **Outlines**, **llama.cpp grammars** | Force replies to follow a JSON schema | Fewer unparseable replies; Ollama already accepts a JSON schema in `format` | Use |
| **DSPy** | Optimises prompts against a scored dataset | Automates step 4 of the local–Claude loop (re-run the anchor set, keep the change only if scores improve) | Compare |
| **promptfoo**, **Inspect** (UK AISI) | Prompt and model evaluation harnesses | Versioned scoring of read-vN / tag-vN on the test set with reports; overlaps `archive/testset.py` | Compare |
| **Langfuse** | Self-hosted tracing of model calls | A browsable record of every call (prompt, reply, time); our run tables already hold this. **Arize Phoenix** is similar but source-available (Elastic License), not open source | Later |
| **krippendorff** (Python), **NLTK agreement** | Inter-annotator agreement (Krippendorff's alpha, Cohen's kappa) | Standard agreement figures between the two readers, the two taggers, and Sérgio, for the validation article | Use |

## 6. Review, annotation and the researcher interface

The researcher interface (PLAN, "Researcher interface") is not built.
These tools already do much of it. The archive must stay the source of
truth, so any of them would read from and write back to SQLite as
recorded, undoable researcher decisions.

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Datasette** (+ plugins) | Publishes a SQLite file as a browsable, searchable, queryable website; JSON API; plugins for maps, charts, editing | Sérgio could browse sources, usages and review lists today with one command, locally. Saved queries become review lists | Use |
| **Grist** (Apache 2.0; documents are SQLite files) | Spreadsheet-database with forms and linked views | A friendly review sheet: doubtful PDF matches, title matches, entity merges, with dropdowns for the decision; imported back as researcher decisions | Compare |
| **INCEpTION** (TU Darmstadt) | Text annotation with knowledge-base linking, several annotators, **curation** of disagreements, agreement statistics | Mirrors the two-reader design: show both readings side by side on the text and pick, with the decision recorded | Compare |
| **Argilla** | Human review of model outputs (accept / correct / reject), with metadata filters | A review queue for AI decisions with the quote and reason shown; exports datasets for later fine-tuning | Compare |
| **Label Studio** (community edition) | General labelling for text, audio, video and images | Reviewing timecoded clips and page images, not only text | Compare |
| **Taguette**, **QualCoder** | Qualitative data analysis: codebook and highlighted excerpts (QualCoder also codes audio/video) | Familiar QDA workflow for Sérgio's own coding next to the AI tags; QualCoder exports to REFI-QDA (works with NVivo/ATLAS.ti) | Compare |
| **CATMA** | Collaborative annotation for humanities text analysis | Teaching: students annotate a released excerpt with the codebook | Later |
| **Hypothesis** | Web annotation (W3C standard) in the browser | Private group annotations while Sérgio reads live pages; imported as notes. Do not annotate publicly without deciding to | Later |
| **POTATO** | Lightweight annotation server with active learning | Option for a small stance-only review round | Later |

**Borrow: W3C Web Annotation Data Model.** Its `TextQuoteSelector`
(exact quote with a little text before and after) and
`TextPositionSelector` (character offsets) are exactly the usage anchor
we store. Exporting usages in that shape makes them readable by
Hypothesis, INCEpTION, IIIF viewers and other tools without extra code.

## 7. Vocabulary, lexicon and shared identifiers

The vocabulary is one SKOS-style concept scheme with labels per
language. The lexicon will be deposited with a DOI.

| Tool or standard | What it does | How it could help here | Verdict |
|---|---|---|---|
| **OntoLex-Lemon** (W3C community model) | Standard for lexicons as linked data: entries, **forms** (each plural/variant), senses, and usage examples with sources | The lexicon's natural export format: every form is a label we match, every usage an attested example with citation | Borrow |
| **Skosmos** | Web browser for SKOS vocabularies (search, hierarchy, multilingual labels) | Publish the concept scheme as a navigable thesaurus page per concept, generated from a release | Later |
| **Lexonomy** | Open-source dictionary writing and publishing system; exports to OntoLex | An editor and public view for lexicon entries if Sérgio wants to write definitions by hand | Later |
| **VocBench 3**, **TemaTres**, **iQvoc** | Thesaurus editors and servers | Alternatives to Skosmos; VocBench is the most complete, TemaTres the lightest | Compare |
| **Skosify**, **qSKOS** | Validate and check quality of a SKOS file | A release check: no orphan concepts, no duplicate labels, missing language labels | Use |
| **SKOS Play!** | Turns a SKOS file into printable lists, trees and visualisations | Quick printable lexicon handouts for teaching | Later |
| **Homosaurus** | Open linked-data vocabulary of LGBTQ+ terms used by libraries and archives | Map lexicon concepts to Homosaurus identifiers so libraries and archives can connect to this lexicon; also reveals terms they lack (the change-effort vocabulary is underrepresented there) | Borrow |
| **Wikidata** (and **OpenTapioca** for linking) | Shared identifiers and multilingual labels for people, organisations, laws, events | Entity names in Portuguese and Spanish for free; a check on duplicates; later, contributing well-sourced items is outreach (publishing, so Sérgio decides) | Borrow |
| **Wikidata Lexemes** | Lexicographic data in Wikidata | A possible public home for the terms after the lexicon DOI | Later |

**Reference documents for the vocabulary** (not software): ILGA World,
*Curbing Deception* (2020); OutRight Action International, *Harmful
Treatment* (2019); the UN Independent Expert on SOGI report on so-called
conversion therapy (A/HRC/44/53, 2020). The practice list is already
ILGA-aligned; the other two give comparable categories to cross-check.

## 8. Entities, duplicates and site fingerprints

Rule: no silent merges; exact or variant matches attach, everything else
is a recorded decision.

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **OpenRefine** | Clustering of name variants (fingerprint, n-gram, phonetic keys); reconciliation against Wikidata | Sérgio cleans the Entity Registry interactively; its clusters become proposals, not merges | Use |
| **Splink** (UK Ministry of Justice) | Probabilistic record linkage with explainable match weights | Sources and entities that might be the same, with a score and the fields that drove it, for review | Borrow |
| **nomenklatura** (OpenSanctions) | Entity deduplication where each pairwise judgement (positive / negative / unsure) is stored and replayable | Same principle as our decisions table; its judgement model is a good reference | Borrow |
| **FollowTheMoney** data model (OCCRP) | Schema for people, organisations, ownership, membership, documents | A tested vocabulary for organisation relations (membership, directorship, funding) to compare with ours | Borrow |
| **Datashare** (ICIJ) | Local document search with entity extraction for journalists | A ready-made researcher search tool to compare against ours; runs on a laptop | Compare |
| **OpenAleph** (community fork of OCCRP Aleph) | Document archive with entity graph and cross-referencing | The closest existing system to the whole archive idea; check project status before relying on it | Compare |
| **AnalyticsRelationships** and similar scripts; the **Bellingcat Online Investigations Toolkit** (list) | Find websites sharing an analytics ID; catalogue of open investigation tools | Cross-check `docs/FINGERPRINTS.md` results and find more identifier types | Compare |
| **webappanalyzer** (open fork of the Wappalyzer rules) | Detects the technology a website is built with | Shared CMS themes, donation platforms and hosts as weak links between ministries (weak: platforms are shared by unrelated sites) | Later |

## 9. Search and embeddings

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Datasette Lite** | Datasette running entirely in the browser (WebAssembly), loading a SQLite file from a URL | Public archive search on GitHub Pages from a release file, no server | Later |
| **Pagefind** | Static search index for generated websites | Search box for the static wiki and lexicon pages | Later |
| **LanceDB**, **Qdrant**, **Chroma** | Vector databases | Only if `sqlite-vec` becomes too slow; keep one store otherwise | Compare |
| **Meilisearch**, **Typesense** | Typo-tolerant search engines with facets | Faceted public search (speaker, tactic, country, year) if FTS5 facets feel limited | Compare |
| **BERTopic** | Topic modelling over embeddings | Exploratory clusters of passages to find themes the codebook lacks; never evidence | Later |

## 10. Viewing embeddings and networks

### Embedding-space viewers

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Embedding Atlas** (Apple, open source) | Interactive map of millions of embedded items, with search, filters and density | Explore all passages as a map coloured by stance, country or tactic | Later |
| **Latent Scope** | Pipeline and viewer for exploring and labelling clusters of text embeddings | Name clusters by hand and export them as candidate concepts | Later |
| **datamapplot** + **UMAP** | Labelled, publication-quality maps of embeddings | Figures for the article and the exhibition | Later |
| **TensorBoard Embedding Projector** | Classic 3D embedding viewer | Quick checks, no setup | Later |
| **PixPlot** (Yale DHLab) | WebGL map of thousands of images by visual similarity | Page images, flyers, book covers, video stills as a browsable visual map | Later |
| **VIKUS Viewer** (FH Potsdam) | Browses a cultural collection on a timeline and by similarity | A strong exhibition and projector piece: the archive's material over time | Later |

### Network viewers and analysis

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Gephi** / **Gephi Lite** (browser) | The standard network exploration tool; Gephi Lite reads GEXF and runs in a browser | Export each release as GEXF so Sérgio and students can explore the network themselves; same team as Sigma.js | Use |
| **Retina** (OuestWare) | Publishes a Gephi network as a shareable web page | A quick public network page before the custom Sigma.js app | Later |
| **Graphology** | The graph library under Sigma.js; layouts, metrics, community detection in JavaScript | Already implied by the Sigma.js plan | Use |
| **Cytoscape.js** | Network visualisation library with many layouts | Alternative for small ego-networks on wiki pages | Compare |
| **cosmos.gl / Cosmograph** | GPU network rendering for very large graphs | If co-mention layers grow to hundreds of thousands of edges | Later |
| **NetworkX**, **igraph**, **leidenalg** | Network analysis and community detection | Communities of organisations, bridging actors; reported with the "Source X states" caveat | Use |
| **node2vec**, **PyTorch Geometric**, **Karate Club** | Network embeddings (nodes as vectors) | Find structurally similar actors across countries (two ministries in the same position in their networks); exploratory only | Later |
| **Hyphe** (Sciences Po médialab) | Researcher-driven web crawler that builds a network of websites linking to each other | Map the hyperlink ecosystem of SOGICE organisations, a layer separate from statements | Later |
| **Minet** (médialab) | Command-line web mining (URL resolution, social media, crawls) | URL cleaning and resolving shortened links in the queue | Compare |
| **Table2Net** (médialab) | Turns a table into a network file | Fast ad hoc networks from any export, for teaching | Later |
| **Palladio** (Stanford) | Browser tool for maps, networks and timelines from CSV | Students explore a release export without code | Later |

## 11. Catalogue and wiki makers

Products are built from releases and never edited by hand. Static site
generators fit that rule best; database-backed platforms fit only as
one-way publishing targets, like Sanity.

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **CollectionBuilder** | Static digital-collection sites from a CSV (browse, map, timeline, subjects) | A catalogue built from a release CSV in an afternoon; GitHub Pages | Compare |
| **Wax** (minimal computing) | Static digital exhibitions with IIIF images from a spreadsheet | Online companion to the physical exhibition | Later |
| **Quartz** | Static "digital garden" from Markdown with backlinks and a graph view | A wiki generated from the release as Markdown pages, with links between concepts, people and organisations | Compare |
| **MkDocs Material**, **Astro Starlight**, **Hugo**, **Eleventy** | Static documentation sites | General wiki shell; MkDocs is Python like the rest of the project | Compare |
| **Wikibase** / **Wikibase Cloud** | Wikidata's software: statements with **qualifiers and references** | Its data model ("statement + reference + qualifier") matches "Source X states…"; useful to study even if not used | Borrow |
| **Semantic MediaWiki** | Wiki with structured data and queries | A collaborative wiki if others will edit later; conflicts with "never edited by hand" unless one-way | Compare |
| **Omeka S** | Collections, linked data, exhibits; widely used by archives and museums | A familiar public catalogue for heritage partners; one-way import only | Compare |
| **AtoM (Access to Memory)** | Archival description to ISAD(G) standards | If the archive is ever deposited with an archive institution, its standard description is ready | Later |
| **Scalar** | Multimedia scholarly publishing with non-linear paths | Socio-educational essays that walk through sources, clips and quotes | Later |
| **Mukurtu CMS** | Community archive platform with cultural access protocols | A model for tiered access to sensitive testimony (who may see what) | Borrow |
| **Directus**, **Strapi** | Headless CMS over a database | Alternatives to Sanity. Directus is source-available (BSL), not open source | Compare |

## 12. WebXR exhibition and documentary

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **3d-force-graph-vr** (Vasturiano, on A-Frame) | A force-directed network in WebXR, from JSON | A working VR network of 50–300 nodes on the Quest in a day; a prototype before the custom scene | Use |
| **A-Frame**, **Three.js**, **Babylon.js**, **PlayCanvas engine** | WebXR frameworks | The scene itself; A-Frame is the quickest, Babylon has built-in XR UI | Compare |
| **Godot** (OpenXR, Quest export) | Open-source game engine | If the exhibition needs to run offline as a native Quest app | Compare |
| **Hubs** (Hubs Foundation community edition) | Self-hosted multi-user 3D rooms in the browser | A shared virtual exhibition room students can visit together | Later |
| **SuperSplat** and Gaussian-splat viewers | View and edit 3D captures of real spaces | Recreating a type of space (a counselling room, a church hall) from photos; consider carefully what a real place reveals | Later |
| **Resonance Audio**, **Omnitone** | Spatial audio for the web | Testimony voices placed in the scene | Later |
| **IIIF Presentation 3.0 (AV)**; viewers **Mirador**, **Universal Viewer**, **Clover IIIF**, **Ramp** | Standard for images and timecoded audio/video with annotations | Documentary packets as IIIF manifests: each clip a time range with its quote as an annotation, viewable in any IIIF player | Borrow |
| **OpenTimelineIO** (Academy Software Foundation) | Interchange format for editing timelines | Export a packet as a timeline that opens in Kdenlive, DaVinci Resolve or Premiere, every clip carrying its source and quote | Later |
| **Kdenlive**, **Shotcut**, **FFmpeg** | Open-source video editing and cutting | Cutting the clips; FFmpeg for automatic packet builds | Use |
| **TimelineJS**, **StoryMapJS** (Knight Lab) | Timelines and map stories from a spreadsheet | Bans, closures and rebrands by country and year | Later |
| **Leaflet**, **MapLibre**, **kepler.gl** | Web maps | Where organisations operate and where bans passed | Later |

## 13. Publishing the dataset and its provenance

| Standard or tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **W3C PROV-O** | Standard vocabulary for provenance: who/what produced what, when, from what | Export the decisions table (actor, model, prompt version, quote, reason) in a standard others can read | Borrow |
| **Nanopublications** | Smallest publishable unit: one assertion + its provenance + publication info | The core rule ("a fact stored once, as a usage, with provenance") is already a nanopublication; a possible release format | Borrow |
| **RO-Crate** | Packaging of research data with metadata (JSON-LD) | The Zenodo / DataverseNO deposit as a self-describing package: data, code version, prompts, test set | Use |
| **Frictionless Data** (Data Package, validation) | Table schemas and validation for CSV releases | Validate every release table before deposit | Use |
| **CITATION.cff**, **Zenodo–GitHub integration** | Citable software and automatic DOIs per GitHub release | DOI for the code alongside the dataset DOI | Use |
| **schema.org ClaimReview** | Markup used by fact-checkers for a claim and its rating | Not for us to rate claims; but useful to see how fact-checks of SOGICE claims are published and link to them | Borrow |

## 14. Collecting more material

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Zotero** (+ Better BibTeX, Zotero API) | Reference manager, open source | Sérgio already collects PDFs; a Zotero library synced from releases makes every source citable in his writing with one click | Use |
| **Paperless-ngx** | Self-hosted document management with OCR and tags | A home for scanned leaflets and printed material before ingest | Compare |
| **4CAT** + **Zeeschuimer** (Amsterdam) | Capture and analyse social media (Telegram, TikTok, Instagram, forums) | SOGICE content increasingly lives on Telegram and TikTok; captures with metadata, for public posts only and with care for private individuals | Later |
| **Media Cloud** | Open-source news collection and analysis | Track press coverage of bans and closures across countries and languages | Later |
| **Instaloader**, **yt-dlp** (in use) | Download public social media posts / video metadata | yt-dlp is already used; Instaloader for public Instagram accounts of organisations | Later |
| **Gargantext** (CNRS) | Text mining to term maps for collective research | Comparable workflow (corpus → terms → maps); a source of design ideas | Borrow |

## 15. Ethics, privacy and teaching

| Tool | What it does | How it could help here | Verdict |
|---|---|---|---|
| **Microsoft Presidio** | Finds and masks personal data (names, phone numbers, emails) in text | Public testimony is in scope with attribution, but people named in passing (a minor, a family member) can be masked in public products while the archive keeps the original | Use |
| **H5P** | Interactive learning content (quizzes, timelines, branching scenarios), works in Moodle and WordPress | Teaching modules built from released quotes: "Who said this, and what was their stance?" | Later |
| **Twine**, **ink** (inkle) | Interactive, branching narrative tools | A narrative piece built from real, cited testimony (each passage linked to its source), for school use or inside the VR documentary | Later |

---

## Ideas beyond the current plan

Possible additions suggested by the tools above, each building on data
the archive already has:

1. **Change-over-time view.** Wayback diffs of the same page across
   years (section 1) show rebranding: "ex-gay" becoming "unwanted
   same-sex attraction", "conversion" becoming "counselling". The
   archive already keeps dated captures; diffs make this visible as
   evidence for the lexicon and the article.
2. **Rebrand tracker in the lexicon.** OntoLex forms with dates
   (section 7) let each term show when it first and last appeared, per
   organisation. A "term timeline" is a strong exhibition panel.
3. **Citation network of the academic literature.** GROBID's reference
   lists (section 2) give who-cites-whom among the ~210 articles: which
   studies the change-effort side relies on, and which critiques answer
   them.
4. **Hyperlink ecosystem as its own layer.** Hyphe (section 10) maps
   which sites link to which, a structural layer independent of what
   anyone says, alongside the fingerprint links already found.
5. **Interoperability with LGBTQ+ archives.** Homosaurus mappings and
   IIIF/Web Annotation exports (sections 6, 7, 12) let libraries,
   archives and museums cite the archive's items directly.
6. **Teaching kit per release.** A small static package (Datasette Lite +
   a GEXF network + H5P exercises) that a teacher can open without
   installing anything.
7. **A third, small, independent signal.** GLiNER for entities and a
   lemma-based diagnostic matcher (sections 4, 5) cost almost nothing to
   run and point to places where both readers and the exact matcher
   missed something, without becoming evidence themselves.

## Second opinion and what changes now (23 Nov 2026)

A second review (Codex, "Free and open tools for SurvivingSOGICE",
23 Nov; kept by Sérgio, not in the repository) checked tools against
their project pages and read the code; it installed nothing. It agrees
with this list on Datasette, inflection generators, the network viewers
and wiki makers. It adds:

- **A multilingual concordance as the first extension:** choose a term,
  see every occurrence in its original wording and context, grouped by
  sense, each opening at its passage. Datasette over a private export is
  its prototype.
- **Quotation circulation:** the matcher's repeated blocks (page
  furniture) also hold syndicated testimony, copied press releases and
  submissions. Sampling them could show testimony travelling from a
  ministry site to a campaign page to a parliamentary submission.
- **A route for unexpected language:** start from about 20 reviewed
  examples of a rhetorical move, retrieve neighbours by embedding in
  each language, and record for each candidate *same move*, *related but
  distinct*, *quoted or contested*, or *unrelated*, with a reason. This
  is the meaning-level counterpart of held wordings.
- **Cautions, all already followed here:** a fuzzy or lemma suggestion is
  never recorded as an exact match (held wordings); hidden columns do not
  protect rows in a downloadable file (public exports are allowlisted).

Checked on 23 Nov (project pages): **LangExtract** is Apache 2.0, version
1.7.2, grounds every extraction to character positions, runs with
Ollama, and draws an HTML view of the highlights. The package is 158 KB
but brings Google's cloud libraries, pandas and numpy, so it would live
in its own environment. **ArchiveWeb.page** and **ReplayWeb.page**
(Webrecorder) capture and replay pages as WACZ in the browser: a route
for pages Wayback cannot capture, and for a reading room.

**What changes before the glossary reading.** Nothing in either report
changes read-v4: the glossaries can be read with it now, like every other
source. But read-v4 asks for statements (speaker, stance, relations), not
definitions, and what the glossaries are wanted for is how each source
defines each term. That needs a definitions pass: for each entry, the
term and the definition as quoted, located by software, compared with
the lexicon as the Trevor guide was. Pilot it on about six glossaries of
different layouts before running all 74, comparing LangExtract with a
prompt in the archive's own two-reader machinery (D32).

**Tested 23 Nov (no model): LangExtract's locating against the
archive's.** On 200 real glossary definitions, each given six ways
(`data/scratch/langextract-test/align_test.py`):

| Quote given | Archive locator | LangExtract, default | LangExtract, strict |
|---|---|---|---|
| exact | 199 right | 199 right | 199 right |
| line breaks collapsed | 199 right | 199 right | 199 right |
| quote marks changed | 199 right | 139 right, 60 partial | 139 right, 60 missed |
| shortened | 198 right | 75 right, 122 partial | 75 right, 124 missed |
| one word changed | 195 of 195 rejected | **195 placed** | 195 rejected |
| an invented sentence | 200 of 200 rejected | **109 placed** | 200 rejected |

(The one "wrong place" in each row is a definition that occurs twice in
its passage; both take the first.) By default LangExtract places altered
and invented quotes in the source, which the archive's rule forbids. So
LangExtract may propose *what* to extract, but only the archive's
locator says *where*: its quotes go through `archive/quote_locator.py`
like the readers'.

**Pilot, 23 Nov (six glossaries, same local model):** LangExtract found no more than the archive's own call (70 of 73 reference entries each; 60 against 57 on one headword glossary) and silently dropped two chunks it could not parse. Verdict: Compare done; not adopted for the definitions pass (`data/reports/definitions-pilot-2026-11-24.md`).
