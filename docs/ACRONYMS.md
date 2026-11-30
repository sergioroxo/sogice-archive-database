# Acronyms: what the sources spell out, and a check on every acronym match

Sérgio asked on 24 November 2026 what happens when a document writes "SSA" or "ILGA" and never says what it stands for. Exact matching (`archive match`) attaches an acronym to the lexicon or the registry by the acronym alone. "SSA" goes to same-sex attraction, and "ILGA" goes to ILGA World. The source itself often says what it means. This check reads that, with no model, and holds a match when the source says the acronym means something else.

Code: `archive/acronyms.py` (rule `acronyms/v1`), schema v17 table `abbreviation`, `scripts/acronym_sheet.py`. Tests: `tests/test_acronyms.py`, `tests/test_acronym_sheet.py`.

## 1. Pairs the sources spell out

Every passage is scanned for the two usual ways of spelling out an acronym:
- **Full form, then the short form in parentheses:** "Sexual Orientation Change Efforts (SOCE)".
- **Short form, then the full form in parentheses:** "ILGA (International Lesbian, Gay, Bisexual, Trans and Intersex Association)".

The check is strict, after Schwartz and Hearst (2003):
- The initials of the full form's words spell the short form in order, and the full form starts with a word beginning with the short form's first letter.
- A hyphen or a capital inside a word starts a new word ("same-sex", "SameSex").
- The full form has at most as many words as the short form has letters plus five, and at most twice as many.
- It does not cross the end of a sentence.

Each pair is stored with both forms as exact slices of the passage. A database trigger refuses any other. The table is rebuilt on every run with the same ids.

Glossary pairs found by the definitions pass count as well (`docs/DEFINITIONS.md`, Abbreviations).

## 2. The check (rule acronyms/v1)

Every exact match that is an acronym gets a status from what its own source says:

| Status | What the source says | What happens |
|---|---|---|
| spelled out | the acronym as the record's own wording, or the record's full name elsewhere in the text | nothing |
| spelled differently | another wording of the same name (most of the words in common, as in "Foundation" for "Federation"), or the record has no full wording to compare | nothing; listed as candidate wordings |
| other meaning | only something else ("skadelig seksuell atferd (SSA)"), or another registry name with the acronym beside the bare one ("ILGA-Europe" beside "ILGA") | **held** |
| mixed | both | **held** |
| ambiguous | two records share the acronym, and the source does not say which | **held** |
| unexplained | never spelled out | nothing |
| unexplained, nothing else on the topic | a lexicon acronym never spelled out, in a source with no other change-effort term | nothing; listed for a second look |

**Held** means the match is set to `disputed`, so it is not published. The decision belongs to `rule:acronyms/v1` and quotes the evidence, for example "skadelig seksuell atferd (SSA)". When the reason for a hold goes away (for example, the wording was added to the lexicon), the next run lifts the hold with an undo. A match that Sérgio or a reviewer has ruled on is never changed. Nothing is merged or attached.

Held exact matches do not enter `/review-queue`, because the queue works on the readers' assessments. They are listed in the report.

## 3. The report: one ruling per pair, not per match

`data/reports/acronyms-<time>.md`:
- **Totals and a table by acronym:** each status, counted.
- **Spelled out as something else:** each full form with its sources and an example. If it is a wording of the same record, it goes into the lexicon or the registry through a dated seed file, and the holds lift on the next run. If it is another meaning, the holds stay.
- **Spelled differently:** how sources name the organisation or term, for example the fifteen spellings of NARTH, or IFTCC as Foundation, Federation or Fellowship. These are candidate wordings and are not held.
- **Another registry name with the same acronym:** for example, ILGA-Europe beside ILGA.
- **Longer names around organisation acronyms:** for example, ILGA World, ILGA Portugal and NARTH Bulletin. Nothing is held for these. A branch or organisation added to the registry is matched as the longer name, and the bare acronym in its sources is then held.
- **Never spelled out, with nothing else on the topic:** listed source by source.
- **Pairs the lexicon and the registry do not have:** short forms spelled out in two or more sources, for example ADF, PATH and CCEF. These are candidates for Sérgio.

## 4. Recurring: connections found later

New sources, new wordings and new definitions change what the check finds. A pair that one source spelled out last month may now be in twenty. So the check runs again on its own, and says what is new.

**After every match.** `archive match` runs the check at its end (`--no-acronyms` skips it). Matching is redone whenever there are new sources or new seed files, so the check stays current.

**What changed since the last check.** Each run stores a snapshot next to its report (`acronyms-<time>.json`): what is held, the candidate pairs and the longer names, each with its number of sources. The next report starts with "Since the last check":
- matches held and holds lifted;
- pairs now spelled out in two or more sources that were not before;
- pairs found in at least two more sources than before;
- longer names that have appeared.

**Sérgio's sheet.** `scripts/acronym_sheet.py` draws a sheet from the archive as it stands, in four parts. He answers each item once, never match by match:
- **A. Another wording of a record:** "National Association of Research and Therapy of Homosexuality" for NARTH. Answer yes, held or no. A registry name may also take a kind: misspelling, former_name or translation.
- **B. A full form that means something else:** the Norwegian SSA. Answer same or other.
- **C. A longer name around an organisation acronym:** ILGA Portugal, ILGA World or NARTH Bulletin. Answer branch, same, `of <record>`, or neither. The name can be edited on the sheet.
- **D. A pair neither the lexicon nor the registry has, in three or more sources:** ADF, PATH or CCEF. Answer organisation, publication, term or no.
  - After term, **reference** marks a term outside the change-effort vocabulary, such as an identity or clinical word like LGBTQ+. Such a term is matched, but it does not count for the gate.
  - A term id after term links the new term to it: `term reference term:intersex`.

Each part shows the most widespread items first (25, 25, 15 and 20). The rest wait for a later sheet.

`--apply <sheet>` writes his yes answers into new dated seed files, and never over an existing one:
- `seeds/lexicon_additions_<date>_acronyms.json` for lexicon wordings, held wordings and new terms;
- `seeds/registry_additions_<date>.json` for new names of known organisations and for new organisations, loaded by `archive/seeds.py`.

Then `archive seed` and `archive match` load and use them. The check runs as part of the match: holds lift, and the new names are matched.

An item already answered is not asked again. An item he declined (no, other or neither) comes back only when it has spread to two or more extra sources and to at least one and a half times as many as before. His earlier answer is shown with it. Nothing else is recorded: the filled sheets are the record.

For C and D, a Name line can hold several names separated by ` / `, the current one first ("Alliance Defending Freedom / Alliance Defense Fund").

**Pre-answered by Claude** (Sérgio, 25 Nov). A Claude Code session can rule on a sheet before he answers it. It reads each item against the record and the passages, then writes its rulings as JSON (`data/review/keys/acronyms-sheet-NN-claude.json`: answer, confidence, reason, name). `--pre-answer` shows every ruling on its item:
- **high or medium:** the ruling fills in the Answer line. He keeps it, changes it, or empties it.
- **low:** the Answer line stays empty, and the ruling says which way it leans. These are mostly about whether a word belongs in the lexicon at all.

A sheet that already has answers is never pre-answered. When he applies the sheet, every answer on it counts as his. Each seed entry carries `claude` (the ruling, and whether his answer is the same). `--apply` prints the tally: rulings kept, changed and emptied. That tally measures the Claude review layer.

## Command

```bash
.venv/bin/python -m archive acronyms
```

```bash
.venv/bin/python scripts/acronym_sheet.py
```

```bash
.venv/bin/python scripts/acronym_sheet.py --apply 1
```

`archive match` runs it at its end; run it alone after new definitions. A re-run of `match` keeps held matches, because they carry a decision.

Flags:
- `--check-only`: use the stored pairs.
- `--no-hold`: judge and report only.
- `--report-only`: change nothing.

The scan takes about 12 seconds.

## First run (24 November 2026)

Log: `data/reports/acronyms-2026-11-24.log`; report: `data/reports/acronyms-20261124-205353.md`; backup before the run: `data/backups/archive-before-acronyms-2026-11-24.db`.

- **Pairs:** 15,499 pairs in 2,957 sources, 2,941 short forms.
- **Matches:** of 29,051 acronym matches, 24,148 are spelled out and 742 are spelled differently. 3,893 are never spelled out, and 170 more are never spelled out in a source with nothing else on the topic.
- **Held:** 98 matches, 28 for another meaning and 70 mixed:
  - 97 are bare "ILGA" uses in sources that also name ILGA-Europe;
  - one is the Norwegian page where SSA is *skadelig seksuell atferd*, harmful sexual behaviour in children.
- **Longer names:** the list includes ILGA World (36 sources) and ILGA Portugal (6 sources). In the Portuguese sources, "ILGA" usually means ILGA Portugal, but these matches are not held. They will be held once ILGA Portugal is a registry name.
- **Unexplained SSA:** most of the 55 sources that use SSA with nothing else on the topic are ex-gay ministry pages and forums. Some say "Same-Sex Attractions" in the plural, which is not a lexicon label (see the note on inflected forms).

## Sheet 1 (24 November 2026)

`data/review/researcher/acronyms-01-2026-11-24.md`, 61 items:
- **A (25):** NARTH in eleven wordings, IFTCC as "Foundation", "Federation" and "Fellowship", SSA as "same-sex attracted", and ILGA's former name.
- **B (1):** the Norwegian SSA.
- **C (15):** ILGA World, ILGA Portugal, NARTH Bulletin, WPATH Standards and others.
- **D (20):** for example ADF, PATH, CCEF, AFA and GIDS. PATH shows its name change, from "Positive Alternatives to Homosexuality" to "Positive Approaches To Healthy Sexuality".

114 more items, in fewer sources, wait for later sheets.

Pre-answered by Claude on 25 November: 50 rulings filled in (47 high, 3 medium) and 11 left open (low). The open ones asked whether LGB, LGBTI, GLBT, SGL, SOGI, SRS, MSM, WSW, CBT, CAH and ICD belong in the lexicon. The rulings are in `data/review/keys/acronyms-sheet-01-claude.json`; the sheet as drawn is kept in `data/scratch/`.

**Answered and applied, 26 November.** Sérgio answered on `acronyms-01-2026-11-24_Sérgio.md`; the sheet's key now points there. He answered three points in chat, written onto the sheet with a dated note on each:
- The ten new terms are reference terms, like LGBTQ+ and Intersex: matched, but not counted as change-effort vocabulary.
- ICD is a publication.
- "Same-sex attracted" is a wording of SSA, not held. His note: they all mean the same thing, and stance is recorded on each use.

His notes also gave the other spellings to add: trans and transsexual for LGBTI, and "and" beside "or" for SOGI. CAH is linked to Intersex.

- **Claude's rulings:** of the 50 filled in, he kept 49 and changed 1 ("same-sex attracted"). Of the 11 left open, he answered 6 as Claude leaned and 5 otherwise: MSM, WSW, CBT and CAH became terms, and ICD a publication.
- **Seed files:** `seeds/lexicon_additions_2026-11-26_acronyms.json` (6 wordings, 10 reference terms) and `seeds/registry_additions_2026-11-26.json` (20 names, 8 organisations, 1 publication). Backup before loading: `data/backups/archive-before-acronym-sheet-01-2026-11-26.db`.
- **Matched (run of 26 November):** the largest are SOGI (6,521 usages in 928 sources), LGB (430 sources), LGBTI (282), SRS (257), the LDS Church (194), AFA (193) and ADF (159). PATH has 37 sources, CCEF 29 and ILGA Portugal 6. "Spelled differently" fell from 742 to 356 matches.
- **HHS:** "U.S. Department of Health and Human Services" is in only 4 sources. Most sources write "Department of Health and Human Services" without "U.S.", which is left unmatched because state departments share that name.
- **Holds:** 4 new, all bare "ILGA" in sources that name ILGA Portugal. None lifted, as expected: the Norwegian SSA is another meaning, and the 97 holds of ILGA beside ILGA-Europe were not on this sheet. 102 held in all.

Three-letter acronyms (ADF, AFA, HHS, LDS, LGB, MSM, SRS, CBT, CAH, ICD, SGL, WSW) are not matched on their own unless they are on the allow list in `seeds/match_rules.json`, so they are matched by their full names only.

Found on the way: the registry lists "Alliance for Therapeutic Choice and Scientific Integrity" as NARTH's *former* name. It is the name NARTH took later. **Decided 26 Nov (Sérgio): two linked organisations.** The name is retired from NARTH (`seeds/registry_additions_2026-11-26_narth.json`, `retire_variants`; the row stays, marked superseded), the Alliance keeps its own record, and the link rests on a located statement: Robert Bittner's brief to the Senate of Canada says NARTH "rebranded to the Alliance for Therapeutic Choice and Scientific Integrity" (relation `succeeded_by`, confirmed in his name). Matching was already sending the Alliance's name to the Alliance's own record.

## Sheet 2 (26 November 2026)

`data/review/researcher/acronyms-02-2026-11-26.md`, 60 items:
- **A (25):** NCLR, WPATH, IFTCC and GIDS misspellings; Spanish and Italian wordings of LGBTI and GLBT; "same-gender-attracted" for SGA.
- **B (0):** the Norwegian SSA, answered other, has not spread.
- **C (15):** NARTH Institute, ILGA Asia, ILGA Mundo, and IFTCC's products and bodies.
- **D (20):** for example STD, the Metropolitan Community Churches, EMDR, PAHO, NAMBLA, EHRC, ECHR and TGD.

107 more wait for later sheets.

Pre-answered by Claude on 26 November: 56 rulings filled in (40 high, 16 medium) and 4 left open (low). The four ask about:
- a pejorative rewording of GID;
- AMS, the Spanish for SSA, which part D cannot add to `term:ssa`;
- ECHR, a treaty, which the sheet cannot record as a law;
- gay-straight alliances, which are not identity or clinical words.

The rulings are in `data/review/keys/acronyms-sheet-02-claude.json`. Part E, under the sheet, asks about three registry names with suggested answers; `--apply` does not read it:
- "Department of Health and Human Services" without "U.S.";
- the Magnus Hirschfeld Foundation;
- the German Medical Association.

Found while drawing it:
- **The draw stopped on Claude's rulings file.** The script's key glob (`acronyms-sheet-*.json`) also picks up `acronyms-sheet-01-claude.json`, which has no `file`. Sheet 2 was drawn from a copy of the folder without that file. **Fixed 27 Nov:** only `acronyms-sheet-NN.json` counts as a key, so sheet 3 can be drawn from `data/review` itself.
- **"&" and full stops in a label never matched.** The pattern dropped "&", and it allowed no full stop between words. So "Christian Counseling & Educational Foundation" matched nothing, and neither did "U.S. Department of Health and Human Services". HHS was matched only as "United States …" (7 uses), though 71 sources write "U.S.". The "4 sources" for HHS under sheet 1 came from this. **Fixed 27 Nov:** where a label has "&" or a full stop between words, the text may have it too or leave it out, as with commas; nowhere else. "&" does not stand for "and": CCEF's name with "and" is a label of its own. A read-only dry run (the next `archive match` makes these):
  - HHS: 115 more usages, 122 in all, in 70 sources (4 before);
  - CCEF: 8 more, 61 in all, in 30 sources (26 before);
  - names written as web addresses now match: Onderweg.nu (2 → 29 usages), AdamogEva.dk (0 → 7), Notthesamelove.com (1 → 2);
  - P.A.T.H: 7 more, in the same 37 sources.
- **One glossary counts as many sources.** Eight D items take most of their sources from one glossary: the Immigration and Refugee Board of Canada's SOGIESC list for interpreters, in about 20 language versions (WSW and SGL on sheet 1 were the same). Each version counts as a source, both on the sheet and in the rule that brings back declined items.

**Applied 30 November.** Sérgio answered in the decisions doc: the 56 pre-answers kept but one (EMDR: a counted term, "a practice"), #12 no (a term of its own, a candidate), #47 no (its wordings go to `term:ssa`), #54 publication, #55 term reference, part E as suggested with the bare "Department of Health and Human Services" held under `context_required`. Seeds: `lexicon_additions_2026-11-30_acronyms.json`, `registry_additions_2026-11-30.json`, `registry_additions_2026-11-30_part-e.json` and `lexicon_additions_2026-11-30_wordings.json` (the Spanish SSA wordings, and the Portuguese and Spanish umbrella wordings with "travesti" and "transexual(es)" he asked for). The tally: 55 filled rulings kept, 1 changed. Until 30 Nov it counted "term reference" answered "term" as the same; for a filled-in ruling, reference or not now counts, because it decides whether a term counts for the gate.

## Not done yet

- **Other ways of spelling out:** "SSA stands for …", "SSA, or same-sex attraction" and "SSA – same-sex attraction" are not found yet. Nor is a full form that runs straight on into the next words in a glossary.
- **Place of publication:** a source's country or language is not used. A bare "ILGA" in a Portuguese text waits for "ILGA Portugal" to be in the registry.
- **Stale matches:** a held match that `match` would no longer make (its label removed) stays until someone rules on it.
- **A section in the researcher interface** (Sérgio, 25 Nov; `docs/ORCHESTRATION.md`, S7 screen e and D30). The sheet moves there. Wordings spelled differently and misspellings count as potential matches: matched, held from publication, and shown in place, then confirmed or rejected once per wording by Sérgio or first by a Claude reviewer. The data is ready for it: each full form is already a located slice in the `abbreviation` table.
