# Leads: what to explore next about a name or a site

Provenance research traces a sketch back through the hands it passed through.
The archive can do something similar for a person, an organisation or a
website. `scripts/leads.py` gathers what the archive already holds about one
of them and lists it as **leads**: documents, names, sites and texts worth
looking at next, each with its evidence. It answers Sérgio's question (24
November 2026): can the system point me to what I should explore further?

It is software only: no model, no network. The database is opened read-only,
so it can run while a model job is writing. Code: `scripts/leads.py`; tests:
`tests/test_leads.py`.

```bash
.venv/bin/python scripts/leads.py "Frank Worthen"          # a name: registry entity or free text
.venv/bin/python scripts/leads.py --entity ent_…           # a registry entity by id
.venv/bin/python scripts/leads.py --site couragerc.org     # a site: host or URL
```

The report goes to `data/reports/leads/<name>.md`. It quotes sources, so it
stays under `data/` and is never committed. Useful options:
- `--db` reads another database, such as a copy made with `sqlite3 -readonly`;
- `--result` reads another text-reuse result;
- `--out` writes to another folder. Inside the repository, the folder must be under `data/`.

## Every lead carries

- the source ids it rests on;
- a short verbatim quote, located in a stored text. The only exceptions are withheld emails and sources with no text;
- a date and what kind of date it is:
  - a published date from page metadata, mostly *inferred*;
  - a Wayback capture;
  - the day a live page was fetched.

  For a shared text the date is the *earliest evidence, not proof of origin*;
- the words **lead, not a finding**.

Nothing in a leads report is published or stated as fact. A report opens
with "Start here", the strongest lead of each kind, then the six lists.

## The six kinds of lead

1. **Texts by or about them, and their routes.** These come from text reuse
   (`docs/REUSE.md`). A shared text is attributed to a name when it carries
   their byline, signature or copyright line, the page prints them as author,
   or the readers give them as speaker. "In most copies" means at least half
   the copies say so. "In a few" is often a page footer next to someone
   else's text. Texts that only name them come next. Each text shows its
   route: the sites that carry it, in date order. For a site, the list shows
   the texts it shares with other sites. Whole prose texts come first, with
   the site's own words (by its own name) and the texts where its copy is
   the earliest evidence ranked higher.
2. **Documents named but not held.** These are books, reports and articles
   the archive knows of but holds no copy of. They are found in three ways:
   - lines in the texts such as "adapted from *Title* by *Author*", "reprinted
     from …" or "Source: …". They are taken from their own texts, from copies
     that name them, or from any line that names them;
   - titles printed as "*Title* by *Name*" where the name is theirs, as in
     book lists and catalogues;
   - relations the readers recorded: `cites` (the cited document), and
     `authored_by` or `published_by` (the work).

   A document counts as held when a source in the archive has that title,
   or one containing it; held documents are left out. "Used by permission
   of X" names a permission holder, not a document. These are listed apart.
3. **Sites that may share an owner or web manager.** These are identifiers
   shared in page code (`docs/FINGERPRINTS.md`). For a name, the code
   compared is that of the sites carrying their texts. Each lead keeps the
   fingerprint report's strength:
   - strong: one legal or financial owner;
   - medium: one web manager, possibly an agency;
   - weak: contact emails.

   Identifiers that belong to a site builder or provider are marked: they
   say who serves a site, not who runs it. Contact emails are personal
   data: they are used for matching, never printed. One lead counts the
   emails that a given set of sites shares. For a site, the report also
   lists the sites sharing the most texts with it. That is not a
   fingerprint, but a sister or older domain often shows there.
4. **People and organisations named alongside them.** These come from:
   - the readers' statements: whom they quote, and who quotes them;
   - relations;
   - registry names in the passages that name them;
   - names in the texts attributed to them;
   - the stated authors of shared texts that name them.

   They are ranked by how many sources. Passages repeated on three or more
   sources (page furniture) are left out. For a site, its own names (site
   name, copyright holder) are left out.
5. **Their words.** Lexicon terms matched exactly inside their texts. For a
   name, these are:
   - texts most copies attribute to them;
   - pages printing them as author;
   - the statements the readers give them.

   Reference terms come after the change-effort vocabulary. Then come the
   definitions their texts give, from the `definition` table, with the
   current definitions runs only.
6. **Gaps.** Sources concerning them that the archive has not preserved,
   not read yet, or skips as page furniture (the passage naming them, or
   half the text or more). Also listed: sources with no Wayback capture,
   which matters for a site whose pages may change. Each gap is shown with
   how the source concerns them, strongest first.

## What it reuses

- `archive/reuse.py`: the newest `data/reports/text-reuse-*.json.gz`, its
  `carrying` question, routes, mentions and statement patterns;
- `archive/fingerprints.py`: the clusters, their strength and their
  platform and provider reasons;
- `archive/definitions.py`: `current_runs`;
- `archive/reconcile.py`: `current_readings`, for what has been read;
- `archive/match.py`: furniture hashes.

## Limits

- A lead says where to look. A shared text, a shared identifier or a name in
  the same passage says nothing yet about who did what.
- Text reuse comes from a saved result. Sources preserved after it was built
  are not in it until `scripts/text_reuse.py build` runs again.
- Names outside the registry are matched as written. A name of one word is
  matched only as a whole name, never inside a longer one.
- "Not held" is by title. The archive may hold the document under another
  title, as a PDF without metadata for example.
- Titles are read only from "adapted from" lines and "*Title* by *Name*".
  Bibliographies and reference lists are not parsed.
- Most of the archive is not read yet (98 sources by both readers on 24
  November), so statements, relations and definitions are few.

## First run (24 November 2026)

Both reports took about two seconds each on the full archive.

- **Frank Worthen**, co-founder of Exodus and founder of Love in Action
  (public figure). 303 sources concern him:
  - 19 shared texts are attributed to him, 9 of them by most of their
    copies, and 42 more shared texts name him;
  - 14 documents are named but not held. Most are his own books and
    articles, named on bookstore, ministry and legal-advocacy pages;
  - weak email matches only: directory pages list several ministries'
    addresses;
  - 300 of the 303 sources are not read yet.
- **couragerc.org**, the site of Courage International (public
  organisation). 35 pages:
  - 121 texts shared with other sites. On 16 of them, the site's own copy
    is the earliest evidence. The archive's oldest copy of the "Five Goals"
    text predates the site's copy by 25 years and appears on ten other sites;
  - three medium fingerprints shared with one other site;
  - 34 pages not read, and 31 with no Wayback capture.

The reports are local; fingerprint findings stay unpublished, as
`docs/FINGERPRINTS.md` says.
