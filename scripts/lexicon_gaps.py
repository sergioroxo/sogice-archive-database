"""Where the lexicon misses words the archive uses: a report for the researcher (no model, read-only).

    .venv/bin/python scripts/lexicon_gaps.py --db data/archive.db        # writes data/reports/lexicon-gaps-<date>.md

Exact matching (``archive match``) finds only the wordings the lexicon already holds. This report looks the
other way, from the archive's text to the lexicon, in five parts:

1. **Concepts the matcher cannot find**: lexicon concepts with no exact-match usage, with the reason: a
   coined name (``Exploratory-Therapy-Rebranding``, ``AffirmativeOrExploratorySupport``) that prose never
   uses, so only the readers and taggers can find it; labels left for context reading (``seeds/match_rules.json``);
   or ordinary wording that simply does not occur yet.
   Labels with no occurrence are also checked for **near spellings** that do occur ("Gay Affermative
   Therapy", as an Italian review writes it, against "gay affirmative therapy").
2. **Plural forms in use**: the matcher takes wordings as written, so "conversion therapy" does not find
   "conversion therapies". Plurals of English labels that occur in at least ``MIN_PLURAL`` sources.
3. **Practice phrases not in the lexicon**: phrases of one or two words before a practice word (therapy,
   counseling, ministry, programme…) in English passages of sources that already match change-effort
   vocabulary, in at least ``MIN_SOURCES`` sources, that no label covers, written mostly in lower case.
   Many are ordinary clinical or church terms; some are names the lexicon lacks. The researcher sorts them.
4. **Names not in the registry**: the same phrases, and names ending in network, fellowship, institute…,
   written mostly in capitals (Desert Stream Ministries), that no entity or label covers: candidates for
   the Entity Registry.
5. **Held wordings**: wordings recorded on a concept but held for verification (``held`` in a
   ``lexicon_additions`` file; 'disputed' labels, which the matcher skips), with the sources that use them.

Nothing is added to the lexicon from here. An addition is the researcher's decision, recorded in a
``seeds/lexicon_additions_<date>.json`` file (as D27 was).
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from archive.match import NOT_COUNTED, eligible_labels, load_rules  # noqa: E402
from archive.seeds import is_acronym, normalize_label  # noqa: E402

MIN_PLURAL = 3
MIN_SOURCES = 5
TOP = 80
HEADS = {"therapy", "therapies", "counseling", "counselling", "ministry", "ministries", "treatment", "treatments",
         "program", "programs", "programme", "programmes", "intervention", "interventions", "coaching",
         "retreat", "retreats", "deliverance", "healing", "recovery", "course", "courses", "camp", "camps"}
STOP = set("""a an the this that these those his her its their our your my some any no all each every such so-called
of to in on at by for from with without into onto about against between through during before after over under
and or but nor than as if is are was were be been being has have had do does did not also only just more most
very much many few other another same own which who whom whose what where when why how there here it they we you
he she i me him them us one two three new old first second called known said say says get got go goes""".split())
NAME_HEADS = {"network", "fellowship", "institute", "alliance", "association", "foundation", "center", "centre",
              "church", "council", "coalition", "project", "society", "partnership", "outreach"}
TITLE_SHARE = 0.8          # a phrase is a name when at least this share of its occurrences is capitalised
SEGMENT = re.compile(r"[.!?;:()\[\]{}\"“”,|/•●\n]+")
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*[A-Za-z]|[A-Za-z]")
CAMEL = re.compile(r"[a-z][A-Z]|[A-Za-z]-[A-Z]")


def plural(label: str) -> str | None:
    """The plural of a label's last word (English), or None when the label does not end in a plain noun."""
    head, _, last = label.rpartition(" ")
    if not last.isalpha() or len(last) < 3 or last.endswith("s") or last.endswith("ing"):
        return None
    if re.search(r"[^aeiou]y$", last):
        last = last[:-1] + "ies"
    elif re.search(r"(x|z|ch|sh)$", last):
        last += "es"
    else:
        last += "s"
    return f"{head} {last}".strip()


def _fts_sources(conn: sqlite3.Connection, phrase: str) -> int:
    words = re.findall(r"\w+", phrase.lower())
    if not words:
        return 0
    try:
        return conn.execute(
            "SELECT COUNT(DISTINCT COALESCE(s.merged_into, v.source_id)) FROM passage_fts f"
            " JOIN passage p ON p.pk = f.rowid JOIN source_version v ON v.id = p.version_id"
            " JOIN source s ON s.id = v.source_id WHERE passage_fts MATCH ?", ('"' + " ".join(words) + '"',)).fetchone()[0]
    except sqlite3.OperationalError:
        return 0


def _labels(conn: sqlite3.Connection) -> list[tuple[str, str, str, str | None]]:
    """(concept id, label, language, notation) of live term concepts."""
    return [tuple(r) for r in conn.execute("""
        SELECT l.concept_id, l.label, COALESCE(l.language, 'en'), c.notation FROM concept_label l
        JOIN concept c ON c.id = l.concept_id
        WHERE c.scheme = 'term' AND c.review_state NOT IN ('rejected', 'superseded')
          AND l.review_state NOT IN ('rejected', 'superseded')""")]


def _vocabulary(conn: sqlite3.Connection, minimum_docs: int = 20) -> tuple[dict, list]:
    """The full-text index's words: {word: passages}, and the frequent ones (for near spellings)."""
    conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS temp.gaps_vocab USING fts5vocab(main, passage_fts, row)")
    docs = dict(conn.execute("SELECT term, doc FROM temp.gaps_vocab"))
    return docs, sorted(w for w, n in docs.items() if n >= minimum_docs and w.isalpha() and len(w) > 3)


def _fold(text: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def near_spellings(conn: sqlite3.Connection, labels: list[str], minimum: int = MIN_PLURAL) -> list[dict]:
    """For labels that never occur: the same label with one rare word replaced by a close, frequent word,
    when that wording occurs in at least ``minimum`` sources."""
    import difflib
    docs, frequent = _vocabulary(conn)
    out = []
    for label in labels:
        words = re.findall(r"\w+", _fold(label.lower()))      # the index folds accents
        for i, w in enumerate(words):
            if docs.get(w, 0) >= 3 or len(w) < 5:
                continue
            for close in difflib.get_close_matches(w, frequent, n=3, cutoff=0.85):
                phrase = " ".join(words[:i] + [close] + words[i + 1:])
                n = _fts_sources(conn, phrase)
                if n >= minimum:
                    out.append({"label": label, "occurs_as": phrase, "sources": n})
    return out


def unlocated(conn: sqlite3.Connection, rules_path: Path | None = None) -> list[dict]:
    """Live term concepts without an exact-match usage, each with the reason the matcher cannot find it."""
    matched = {r[0] for r in conn.execute(
        "SELECT DISTINCT concept_id FROM usage WHERE found_by = 'exact_match' AND concept_id IS NOT NULL"
        " AND review_state NOT IN ('rejected', 'superseded')")}
    _, excluded = eligible_labels(conn, load_rules(rules_path))
    held = defaultdict(list)
    for e in excluded:
        if e["target"]:
            held[e["target"]].append(f"{e['label']} ({e['reason'].replace('_', ' ')})")
    by_concept = defaultdict(list)
    for cid, label, language, notation in _labels(conn):
        by_concept[(cid, notation)].append((label, language))
    out = []
    for (cid, notation), labels in sorted(by_concept.items()):
        if cid in matched:
            continue
        coined = [label for label, _ in labels if CAMEL.search(label)]
        near = []
        if held.get(cid) and all(text.endswith("(held)") for text in held[cid]):
            reason = "held for verification: " + "; ".join(held[cid])
        elif held.get(cid):
            reason = "left for context reading: " + "; ".join(held[cid])
        elif coined and len(coined) == len(labels):
            reason = "coined name: prose does not use it"
        else:
            plain = [label for label, _ in labels if not CAMEL.search(label)]
            present = max((_fts_sources(conn, label) for label in plain), default=0)
            if present:
                reason = (f"found by the index, not by the matcher: the words in sequence in {present} sources; "
                          "punctuation inside the label, accents written differently, a match only inside a web "
                          "address, or words that run across a full stop")
            else:
                reason = "no occurrence yet"
                near = near_spellings(conn, plain)
        out.append({"concept": cid, "notation": notation or "", "labels": [label for label, _ in labels],
                    "languages": sorted({lang for _, lang in labels}), "reason": reason, "near": near})
    return out


def held_wordings(conn: sqlite3.Connection) -> list[dict]:
    """Wordings held for verification ('disputed' labels): what the matcher skips until the researcher decides."""
    rows = conn.execute("""
        SELECT l.label, l.concept_id, c.notation FROM concept_label l JOIN concept c ON c.id = l.concept_id
        WHERE l.review_state = 'disputed' ORDER BY l.concept_id, l.label""").fetchall()
    out = [{"label": label, "concept": cid, "notation": notation or "", "sources": _fts_sources(conn, label)}
           for label, cid, notation in rows]
    return sorted(out, key=lambda r: (-r["sources"], r["label"]))


def plurals(conn: sqlite3.Connection, minimum: int = MIN_PLURAL, rules_path: Path | None = None) -> list[dict]:
    """Plural forms of English labels that occur in at least ``minimum`` sources and are not labels."""
    labels = _labels(conn)
    known = {normalize_label(label) for _, label, _, _ in labels}
    _, excluded = eligible_labels(conn, load_rules(rules_path))
    held = {normalize_label(e["label"]) for e in excluded}
    out, seen = [], set()
    for cid, label, language, notation in labels:
        if language != "en" or is_acronym(label) or CAMEL.search(label):
            continue
        form = plural(normalize_label(label))
        if not form or form in known or (cid, form) in seen:
            continue
        seen.add((cid, form))
        n = _fts_sources(conn, form)
        if n >= minimum:
            out.append({"plural": form, "label": label, "concept": cid, "notation": notation or "",
                        "sources": n, "singular_sources": _fts_sources(conn, label),
                        "context": normalize_label(label) in held})
    return sorted(out, key=lambda r: (-r["sources"], r["plural"]))


def phrases(conn: sqlite3.Connection, minimum: int = MIN_SOURCES, top: int = TOP) -> tuple[list, list]:
    """(practice phrases, names): phrases ending in a practice or organisation word, in English passages of
    sources that match change-effort vocabulary, not covered by a label or an entity name."""
    relevant = {r[0] for r in conn.execute("""
        SELECT DISTINCT COALESCE(s.merged_into, v.source_id) FROM usage u JOIN concept c ON c.id = u.concept_id
        JOIN passage p ON p.id = u.passage_id JOIN source_version v ON v.id = p.version_id
        JOIN source s ON s.id = v.source_id
        WHERE u.found_by = 'exact_match' AND u.review_state NOT IN ('rejected', 'superseded')
          AND COALESCE(c.notation, '') NOT IN (%s)""" % ",".join("?" * len(NOT_COUNTED)), NOT_COUNTED)}
    heads = HEADS | NAME_HEADS
    sources: dict[str, set] = defaultdict(set)
    count: Counter = Counter()
    titled: Counter = Counter()
    rows = conn.execute("""
        SELECT COALESCE(s.merged_into, v.source_id), p.text FROM passage p
        JOIN source_version v ON v.id = p.version_id JOIN source s ON s.id = v.source_id
        WHERE p.language = 'en'""")
    for sid, text in rows:
        if sid not in relevant:
            continue
        for segment in SEGMENT.split(text):
            raw = WORD.findall(segment)
            words = [w.lower() for w in raw]
            for i, w in enumerate(words):
                if w not in heads or i == 0 or words[i - 1] in STOP or words[i - 1] in heads:
                    continue
                spans = [i - 1]
                if i >= 2 and words[i - 2] not in STOP and words[i - 2] not in heads:
                    spans.append(i - 2)
                for start in spans:
                    g = normalize_label(" ".join(words[start:i + 1]))
                    sources[g].add(sid)
                    count[g] += 1
                    if all(x[0].isupper() for x in raw[start:i + 1]):
                        titled[g] += 1
    labels = {normalize_label(label) for _, label, _, _ in _labels(conn)}
    entities = {r[0] for r in conn.execute("SELECT normalized_label FROM entity_variant")}

    def inside(phrase: str) -> list[str]:
        padded = f" {phrase} "
        return [label for label in labels | entities if label and f" {label} " in padded]

    practice, names = [], []
    for phrase, srcs in sources.items():
        if len(srcs) < minimum:
            continue
        found = inside(phrase)
        head = phrase.rsplit(" ", 1)[-1]
        row = {"phrase": phrase, "sources": len(srcs), "occurrences": count[phrase], "contains": sorted(found)}
        if titled[phrase] >= TITLE_SHARE * count[phrase]:
            if not any(phrase in e or e in phrase for e in entities if len(e) > 3 and " " in e) \
                    and not any(set(label.split()) & heads for label in found):
                names.append(row)
        elif head in HEADS and not any(set(label.split()) & HEADS for label in found):
            practice.append(row)

    def rank(rows):
        rows.sort(key=lambda r: (-r["sources"], r["phrase"]))
        longer = {r["phrase"]: r["sources"] for r in rows if r["phrase"].count(" ") == 2}
        # a two-word phrase that nearly always appears inside one longer listed phrase adds nothing
        rows = [r for r in rows if not (r["phrase"].count(" ") == 1 and any(
            p.endswith(" " + r["phrase"]) and n >= 0.9 * r["sources"] for p, n in longer.items()))]
        return rows[:top]

    return rank(practice), rank(names)


def render(gaps: dict) -> str:
    lines = [f"# Lexicon gaps ({gaps['date']})", "",
             "From the archive's text to the lexicon (`scripts/lexicon_gaps.py`, no model). Candidates for the "
             "researcher: nothing is added without a decision.", "",
             "## 1. Concepts the matcher cannot find", "",
             f"{len(gaps['unlocated'])} live lexicon concepts have no exact-match usage.", ""]
    by_reason = Counter(r["reason"].split(":")[0] for r in gaps["unlocated"])      # the reason without its detail
    lines += [f"- {k}: {v}" for k, v in by_reason.most_common()]
    near = [(r, n) for r in gaps["unlocated"] for n in r["near"]]
    if near:
        lines += ["", "**Near spellings that do occur** (the label is not found, a close wording is):", "",
                  "| Concept | Label | Occurs as | Sources |", "|---|---|---|---:|"]
        lines += [f"| {r['concept']} | {n['label']} | {n['occurs_as']} | {n['sources']} |" for r, n in near]
    lines += ["", "| Concept | Kind | Labels | Reason |", "|---|---|---|---|"]
    for r in gaps["unlocated"]:
        lines.append(f"| {r['concept']} | {r['notation']} | {'; '.join(r['labels'][:4])} | {r['reason']} |")
    lines += ["", "## 2. Plural forms in use, not labels", "",
              f"Plurals of English labels found in at least {MIN_PLURAL} sources by a phrase search. \"context\": "
              "the singular is left for context reading, so the plural would be too.", "",
              "| Plural | Label | Concept | Sources (plural) | Sources (label) | |", "|---|---|---|---:|---:|---|"]
    lines += [f"| {r['plural']} | {r['label']} | {r['concept']} | {r['sources']} | {r['singular_sources']} | "
              f"{'context' if r['context'] else ''} |" for r in gaps["plurals"]]
    lines += ["", "## 3. Practice phrases not in the lexicon", "",
              f"One or two words before a practice word, in English passages of sources that match change-effort "
              f"vocabulary, in at least {MIN_SOURCES} sources, mostly in lower case, with no label covering the "
              f"phrase. \"Contains\": labels inside it that do not name the practice. Top {TOP} by sources.", "",
              "| Phrase | Sources | Occurrences | Contains |", "|---|---:|---:|---|"]
    lines += [f"| {r['phrase']} | {r['sources']} | {r['occurrences']} | {', '.join(r['contains'])} |"
              for r in gaps["phrases"]]
    lines += ["", "## 4. Names not in the registry", "",
              f"The same phrases, and names ending in an organisation word, capitalised in at least "
              f"{TITLE_SHARE:.0%} of their occurrences, that no entity or label covers: candidates for the "
              f"Entity Registry. Top {TOP} by sources.", "",
              "| Name | Sources | Occurrences |", "|---|---:|---:|"]
    lines += [f"| {r['phrase']} | {r['sources']} | {r['occurrences']} |" for r in gaps["names"]]
    lines += ["", "## 5. Held wordings (potential, need verification)", "",
              "Recorded on their concept, not matched, not published, until a `lexicon_additions` file lists them "
              "as variants. Sources: a phrase search of the full-text index.", "",
              "| Wording | Concept | Kind | Sources |", "|---|---|---|---:|"]
    lines += [f"| {r['label']} | {r['concept']} | {r['notation']} | {r['sources']} |" for r in gaps.get("held", [])]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", type=Path, default=ROOT / "data" / "archive.db")
    p.add_argument("--out", type=Path, help="default data/reports/lexicon-gaps-<date>.md")
    args = p.parse_args(argv)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    started = time.time()
    practice, names = phrases(conn)
    gaps = {"date": time.strftime("%Y-%m-%d"), "unlocated": unlocated(conn), "plurals": plurals(conn),
            "phrases": practice, "names": names, "held": held_wordings(conn)}
    out = args.out or ROOT / "data" / "reports" / f"lexicon-gaps-{gaps['date']}.md"
    out.write_text(render(gaps))
    print(f"{len(gaps['unlocated'])} concepts without a match "
          f"({sum(len(r['near']) for r in gaps['unlocated'])} near spellings), {len(gaps['plurals'])} plurals in use, "
          f"{len(practice)} practice phrases, {len(names)} names, {len(gaps['held'])} held wordings; "
          f"{time.time() - started:.0f} s; written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
