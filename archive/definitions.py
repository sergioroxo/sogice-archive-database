"""Definitions (D32, 24 November 2026): how glossaries, dictionary entries and terminology texts define terms.

Two readers (roles ``definitions`` and ``definitions_second``, the reading pair) each read a source section by
section (about 6,000 characters, as in reading) with prompt definitions-v1 and list the terms it defines, each
with the text's own explanation copied word for word. Software then:

- locates every explanation in the section (``quote_locator``: exact or normalised, never by guesswork); one it
  cannot find is dropped and counted, with examples in the run's inputs;
- stores it as a usage: the exact words, spoken by the source's author or publisher (``speaker``) and, when the
  text says the definition comes from someone else, a name the section contains (``quoted_party``);
- stores a ``definition`` row per term: the term as printed, located near its explanation when software finds
  it (else kept as the reader wrote it, unlocated), and the lexicon concept or registry entity it is a label of,
  by exact label (``Names``). One explanation given for a list of terms is one usage with a row per term
  (``shared``: the Trevor Project's list of names that "all refer to the same harmful practice");
- writes a 'propose' decision for each usage and each row (model, run, prompt version).

Each source read is one run (role 'extraction', job 'definitions'); reading it again supersedes the model's
earlier run of it. ``compare`` (rule definitions/v2) then records what the two readers' current runs agree on,
term by term:

- the same term with explanations that overlap (at least MIN_OVERLAP of the shorter) → agreed: the first
  reader's row kept, the second's superseded (merged into it), and its usage too once all its rows are. The
  same term (``same_term``): the same key, or (v2) one reader wrote as a list what the other gave name by name
  ("Intersexuality or Disorders of Sexual Development"), or one wording inside the other ("+", "the + in LGBTQ+");
- the same words given as the explanation of different terms, neither agreed → both disputed;
- one reader only → held (assessment ``one_reader``): kept, not published until reviewed.

A term that names no lexicon concept or registry entity is a candidate for the lexicon: ``report_markdown``
lists them. Nothing is added to the lexicon here: vocabulary goes through dated seed files (docs/DEFINITIONS.md).
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import uuid
from collections import Counter, defaultdict
from typing import Callable

from . import read
from .ollama import server_version
from .db import canonical_json, record_decision, utc_now
from .match import furniture_hashes
from .passages import sha256_text
from .quote_locator import locate_quote
from .seeds import expands, is_acronym, normalize_label

DEFAULT_PROMPT = "definitions-v1"
JOB = "definitions"
RULE = "definitions/v2"   # v2 (24 Nov): a term written as a list agrees with its parts; v1 ran on the pilot only
ACTOR_ID = f"rule:{RULE}"
ACTOR_PREFIX = "rule:definitions/"
MIN_OVERLAP = 0.3
MAX_TERM_CHARS = 120
MAX_TERM_WORDS = 12
MIN_DEFINITION_WORDS = 3
DEFAULT_SECONDS_PER_1000_CHARS = 15
_TERM_EDGES = " \t\r\n\"'“”‘’«»*•·:;,.–—-"
_PARENTHESIS = re.compile(r"^(.*?)\s*[(\[]([^()\[\]]+)[)\]]\s*$")
_ALTERNATIVES = re.compile(r"\s*(?:/|;|,|\bor\b)\s*", re.IGNORECASE)   # "Cisgender or Cis", "Gay/Lesbian"


class DefinitionError(RuntimeError):
    pass


# --------------------------------------------------------------------------- terms

def clean_term(term) -> str:
    """The term without the punctuation a headword carries ("Conversion therapy:", "* SSA")."""
    return term.strip(_TERM_EDGES) if isinstance(term, str) else ""


def term_forms(term: str) -> list[str]:
    """Normalised forms to look a term up by: as written, without a trailing parenthesis, the parenthesis."""
    forms = [normalize_label(term)]
    m = _PARENTHESIS.match(term)
    if m:
        forms += [normalize_label(m.group(1)), normalize_label(m.group(2))]
    return [f for f in dict.fromkeys(forms) if f]


_LIST = re.compile(r"\s*(?:/|;|,|\bor\b)\s*", re.IGNORECASE)
_LAST_AND = re.compile(r"\s+and\s+", re.IGNORECASE)
_FILLERS = {"more", "etc", "others", "so on", "the like"}


def term_parts(term: str) -> set:
    """The term's key and, when it is written as a list ("Gender-bender, gender blender … and more") or as
    alternatives ("Intersexuality or Disorders of Sexual Development"), each of its parts. "and" separates
    only the last names of a comma list ("A, B and C"): "Gender and Sexuality Alignment Therapy" is one name."""
    m = _PARENTHESIS.match(term)
    base = m.group(1) if m else term
    pieces = _LIST.split(base)
    if "," in base:
        pieces = pieces[:-1] + _LAST_AND.split(pieces[-1])
    parts = {re.sub(r"^(?:and|or) ", "", normalize_label(p)) for p in pieces} - {""} - _FILLERS
    return parts | {term_key(term)}


def same_term(one: str, other: str, *, inside: bool = True) -> bool:
    """Do two readers name the same term? The same key; a part in common (one wrote the list, the other its
    names); or, with ``inside``, one key inside the other as whole words ("+" and "the + in LGBTQ+"). Not
    inside a list of names: "Conversion Counseling" and "Same-Sex Attraction Conversion Counseling" are two."""
    if term_parts(one) & term_parts(other):
        return True
    if not inside:
        return False
    short, long = sorted((term_key(one).split(), term_key(other).split()), key=len)
    return bool(short) and any(long[i:i + len(short)] == short for i in range(len(long) - len(short) + 1))


def _same(x: dict, y: dict) -> bool:
    return same_term(x["term"], y["term"], inside=not (x["shared"] or y["shared"]))


def in_words(phrase: str, text: str) -> bool:
    """Is the phrase in the text as whole words (case, dashes and punctuation folded)?"""
    words = lambda t: " " + re.sub(r"[^\w]+", " ", normalize_label(t)).strip() + " "
    return bool(phrase.strip()) and words(phrase) in words(text)


def term_key(term: str) -> str:
    """What two readers' terms are compared by: the term without a trailing parenthesis."""
    m = _PARENTHESIS.match(term)
    return normalize_label(m.group(1)) if m and normalize_label(m.group(1)) else normalize_label(term)


class Names:
    """Exact labels of the lexicon (concepts of scheme 'term') and of the Entity Registry, for software linking.

    Registry entities only: the entities readers create from what they read ("Butch", an event) are unreviewed
    proposals, never a target to link a defined term to.
    """

    def __init__(self, conn: sqlite3.Connection):
        self.concepts: dict[str, set] = defaultdict(set)
        self.entities: dict[str, set] = defaultdict(set)
        for label, cid in conn.execute(
                """SELECT l.normalized_label, l.concept_id FROM concept_label l JOIN concept c ON c.id = l.concept_id
                   WHERE c.scheme = 'term' AND c.review_state NOT IN ('rejected', 'superseded')
                     AND l.review_state NOT IN ('rejected', 'superseded')"""):
            self.concepts[label].add(cid)
        for label, eid in conn.execute(
                """WITH registry AS (SELECT * FROM entity e WHERE e.review_state NOT IN ('rejected', 'superseded')
                       AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.target_table = 'entity' AND d.target_id = e.id
                                       AND +d.actor_kind = 'model' AND d.action = 'propose'))   -- '+': by target
                   SELECT normalized_label, id FROM registry
                   UNION SELECT v.normalized_label, v.entity_id FROM entity_variant v JOIN registry r ON r.id = v.entity_id
                   WHERE v.review_state NOT IN ('rejected', 'superseded')"""):
            self.entities[label].add(eid)

    def resolve(self, term: str) -> tuple[str | None, str | None]:
        """(concept id, entity id): the first form that is the label of exactly one concept; else, for a term
        written as alternatives ("Cisgender or Cis"), the one concept all its parts that are labels name; else
        the first form that is the name of one registry entity."""
        for form in term_forms(term):
            if len(self.concepts.get(form, ())) == 1:
                return next(iter(self.concepts[form])), None
        m = _PARENTHESIS.match(term)
        parts = [normalize_label(p) for p in _ALTERNATIVES.split(m.group(1) if m else term) if p.strip()]
        if len(parts) > 1:
            named = {cid for p in parts if len(self.concepts.get(p, ())) == 1 for cid in self.concepts[p]}
            if len(named) == 1:
                return named.pop(), None
        for form in term_forms(term):
            if len(self.entities.get(form, ())) == 1:
                return None, next(iter(self.entities[form]))
        return None, None


# Abbreviations (software, no model). An abbreviation is the same thing as its full form, written short: a
# wording of one concept, not a form of something else. Found three ways in the glossaries: an explanation
# that only says so ("SRS: an acronym for sex reassignment surgery"), a term printed with both ("Sex
# Reassignment Surgery (SRS)"), and a definition that opens with the full form ("SOCE: Sexual Orientation
# Change Efforts. …"). Strict: the full form's word initials spell the short form in order, starting with its
# first word; a short form that is not an acronym ("ace", "trans") counts only where the text says so.
_SAYS_SHORT = re.compile(r"\b(?:acronyms?|abbreviations?|abbreviated|initialism|initials|short\s+form|shorthand)"
                         r"(?:\s+(?:that|which))?\s*(?:stands?\s+for|meaning|means|for|of)\b\W*", re.IGNORECASE)
_STANDS_FOR = re.compile(r"^\W*(?:stands?\s+for|short\s+for|refers\s+to|means|is|aka|a\.k\.a\.?|=)(?:\b|(?<=\.))\W*",
                         re.IGNORECASE)
_PLURAL = re.compile(r"^([A-Z0-9][A-Z0-9.&+\-]*[A-Z0-9.+])(?:s|['’]s)$")
_QUOTES = "\"'“”‘’«»"


def short_form(term: str) -> str:
    """The term without a trailing parenthesis, quotes or a plural ending ("TERFs" -> "TERF")."""
    m = _PARENTHESIS.match(term)
    text = (m.group(1) if m and m.group(1).strip() else term).strip().strip(_QUOTES).strip()
    plural = _PLURAL.match(text)
    return plural.group(1) if plural else text


def acronym_like(text: str) -> bool:
    return is_acronym(text.replace(".", "").rstrip("+"))


def _letters(text: str) -> str:
    return "".join(ch for ch in text.upper() if ch.isalnum())


def spelled_by(short: str, phrase: str) -> str | None:
    """The shortest opening of the phrase whose word initials spell the short form ("SOGI", "Sexual
    Orientation and Gender Identity. Refers to …" -> "Sexual Orientation and Gender Identity"); None if none."""
    letters = [ch for ch in short.upper() if ch.isalpha()]
    if len(letters) < 2:
        return None
    phrase = _SAYS_SHORT.sub("", phrase, count=1) if _SAYS_SHORT.match(phrase.lstrip(_QUOTES + " ")) else phrase
    opening = re.match(r"^\W*" + r"\W*".join(map(re.escape, _letters(short))) + r"(?:s|['’]s)?\b", phrase,
                       re.IGNORECASE)
    derived = re.match(r"^\W*" + re.escape(_letters(short)) + r"[a-z]+\b", phrase)   # "LARPing (Live Action …)"
    if opening:   # the explanation repeats the short form first ("AHF" refers to "adult human female")
        phrase = _STANDS_FOR.sub("", phrase[opening.end():], count=1)
    elif derived:
        phrase = phrase[derived.end():]
    phrase = re.sub(r"^\W*(?:(?:the|an?)\s+)", "", phrase.lstrip(_QUOTES + " :—–-("), flags=re.IGNORECASE)
    words = list(re.finditer(r"[^\s\-/]+", phrase))
    initial = lambda w: w.group(0).lstrip(_QUOTES + "(").upper()[:1]
    if not words or initial(words[0]) != letters[0]:
        return None
    for k in range(1, min(len(words), 2 * len(letters) + 2) + 1):
        end = words[k - 1].start() + len(words[k - 1].group(0).rstrip(_QUOTES + ".,;:)]"))
        ends = re.match(r"^[\s\"”’']*(?:$|[.,;:)\]–—(\-])", phrase[end:])   # the full form stops there
        if initial(words[k - 1]) == letters[-1] and ends:
            span = re.sub(r"\s+", " ", phrase[:end]).strip().strip(_QUOTES + ".,;:").strip()
            if expands(short, span.replace("/", " ")):
                return span
    return None


def abbreviation(row: dict) -> dict | None:
    """The short and full form a definition row gives, with how it gives them (``named``: the explanation only
    says it is an abbreviation; ``printed``: the term is printed with both; ``opens``: the definition opens with
    the full form); None if it gives none."""
    term = row["term"]
    m = _PARENTHESIS.match(term)
    if m and m.group(1).strip():
        outside, inside = (re.sub(r"\s+", " ", g).strip().strip(_QUOTES) for g in m.groups())
        for short, full in ((inside, outside), (outside, inside)):
            short = short_form(short)
            if acronym_like(short) and spelled_by(short, full) == full.strip().strip(".,;:"):
                return {"short": short, "full": full.strip().strip(".,;:"), "how": "printed"}
    short = short_form(term)
    if row.get("kind") == "names" and row.get("refers_to"):
        full = row["refers_to"]
        stated = _SAYS_SHORT.search(row["quote"] or "")
        cleaned = re.sub(r"\s+", " ", _SAYS_SHORT.sub("", full, count=1)).strip().strip(_QUOTES + ".,;:").strip()
        if acronym_like(short) and (found := spelled_by(short, cleaned)):
            return {"short": short, "full": found, "how": "named"}
        if acronym_like(cleaned) and spelled_by(cleaned, short):
            return {"short": cleaned, "full": short, "how": "named"}
        if stated and normalize_label(short) != normalize_label(cleaned) and in_words(cleaned, row["quote"]):
            return {"short": short, "full": cleaned, "how": "named"}
        return None
    if acronym_like(short) and (found := spelled_by(short, row["quote"] or "")):
        return {"short": short, "full": found, "how": "opens"}
    return None


def abbreviation_key(short: str) -> str:
    return _letters(short)


def locate_term(term: str, records: list[dict], unit_id: str, before: int) -> dict | None:
    """Where the term is printed: its last occurrence before the explanation in the same unit, else in the
    units before it (a headword line may be a passage of its own), else after it, else anywhere."""
    words = term.split()
    if not words:
        return None
    pattern = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(w) for w in words) + r"(?!\w)", re.IGNORECASE)
    order = [r["unit_id"] for r in records]
    at = order.index(unit_id) if unit_id in order else 0
    by_unit = {r["unit_id"]: r for r in records}

    def hit(uid, m):
        return {"unit_id": uid, "start": m.start(), "end": m.end(), "quote": by_unit[uid]["text"][m.start():m.end()]}

    same = list(pattern.finditer(by_unit[order[at]]["text"])) if order else []
    earlier = [m for m in same if m.end() <= before]
    if earlier:
        return hit(order[at], earlier[-1])
    for uid in reversed(order[:at]):
        found = list(pattern.finditer(by_unit[uid]["text"]))
        if found:
            return hit(uid, found[-1])
    if same:
        return hit(order[at], same[0])
    found = locate_quote(term, records, preferred_unit_id=unit_id)
    return {k: found[k] for k in ("unit_id", "start", "end", "quote")} if found else None


# --------------------------------------------------------------------------- model calls

def response_schema(unit_ids: list[str]) -> dict:
    item = {"type": "object", "additionalProperties": False,
            "required": ["terms", "definition", "unit", "attributed_to"],
            "properties": {"terms": {"type": "array", "items": {"type": "string"}},
                           "definition": {"type": "string"},
                           "unit": {"type": "string", "enum": list(unit_ids)},
                           "attributed_to": {"type": "string"}}}
    return {"type": "object", "additionalProperties": False, "required": ["definitions"],
            "properties": {"definitions": {"type": "array", "items": item}}}


def build_messages(prompt: read.Prompt, header: str, records: list[dict], where: tuple[int, int]) -> list[dict]:
    parts = [header, f"Section {where[0]} of {where[1]}.", "Units:"]
    for r in records:
        place = read._where(r)
        parts.append(f"[{r['unit_id']}]{' (' + place + ')' if place else ''}\n{r['text']}")
    return [{"role": "system", "content": prompt.text}, {"role": "user", "content": "\n\n".join(parts)}]


class DefinitionReader:
    def __init__(self, client, role, prompt: read.Prompt):
        self.client, self.role, self.prompt = client, role, prompt
        self.seconds, self.tokens_in, self.tokens_out, self.calls, self.salvaged = 0.0, 0, 0, 0, 0

    def ask(self, header: str, records: list[dict], where: tuple[int, int], *, retried: bool = False) -> list[dict]:
        """The reader's definitions for a section. Retried once; a reply cut off at the token cap is asked
        again in two halves, or, for one unit, what parses of it is kept."""
        try:
            result = self.client.chat_json(
                self.role.model, build_messages(self.prompt, header, records, where),
                schema=response_schema([r["unit_id"] for r in records]),
                temperature=0 if self.role.temperature is None else self.role.temperature,
                num_predict=int(self.role.extra.get("num_predict", 4096)), num_ctx=self.role.extra.get("num_ctx"),
                think=self.role.extra.get("think", False), keep_alive=self.role.extra.get("keep_alive", "10m"))
        except Exception as exc:   # OllamaError, timeouts
            if retried:
                raise DefinitionError(f"section {where[0]}: {exc}") from None
            return self.ask(header, records, where, retried=True)
        self.calls += 1
        self.seconds += result.seconds or 0
        self.tokens_in += result.prompt_tokens or 0
        self.tokens_out += result.output_tokens or 0
        data = result.data
        if result.truncated or not isinstance(data, dict):
            if result.truncated and len(records) > 1:
                half = len(records) // 2
                return (self.ask(header, records[:half], where, retried=True)
                        + self.ask(header, records[half:], where, retried=True))
            salvaged = read.salvage_json(result.text) if result.truncated else None
            if isinstance(salvaged, dict):
                self.salvaged += 1
                data = salvaged
            elif retried:
                raise DefinitionError(f"section {where[0]}: " + ("reply cut off at the token cap" if result.truncated
                                                                  else "reply was not JSON"))
            else:
                return self.ask(header, records, where, retried=True)
        items = data.get("definitions")
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []


# --------------------------------------------------------------------------- storing

def speaker_of(conn: sqlite3.Connection, source_id: str) -> str:
    """Whose words a source's own definitions are: its author, else its publisher, else unknown."""
    row = conn.execute("SELECT author, publisher FROM source WHERE id = ?", (source_id,)).fetchone()
    if row and row[0]:
        from .authors import shown
        return shown(row[0])
    return (row[1] if row and row[1] else "unknown").strip() or "unknown"


def write_definitions(conn: sqlite3.Connection, source_id: str, sections: list[tuple[list[dict], list[dict]]], *,
                      role, prompt: read.Prompt, run_id: str, names: Names) -> tuple[Counter, list[dict]]:
    """Insert the usages and definition rows of one reader's reading of a source (the caller commits)."""
    now = utc_now()
    counts: Counter = Counter()
    unlocated: list[dict] = []
    speaker = speaker_of(conn, source_id)
    spans: dict = {}
    seen: set = set()

    def decide(table, target_id, reason, quote):
        record_decision(conn, actor_kind="model", actor_id=role.model, run_id=run_id, action="propose",
                        target_table=table, target_id=target_id, quote=quote, reason=f"{prompt.version}: {reason}")

    for records, items in sections:
        by_unit = {r["unit_id"]: r for r in records}
        section_text = " ".join(r["text"] for r in records)
        for item in items:
            counts["items"] += 1
            definition = item.get("definition") if isinstance(item.get("definition"), str) else ""
            found = locate_quote(definition, records, preferred_unit_id=item.get("unit"))
            if found is None:
                counts["definitions_unlocated"] += 1
                if len(unlocated) < 20:
                    unlocated.append({"terms": item.get("terms"), "definition": definition[:200]})
                continue
            if len(found["quote"].split()) < MIN_DEFINITION_WORDS:
                counts["definitions_too_short"] += 1
                continue
            unit = by_unit[found["unit_id"]]
            span = (unit["passage_id"], found["start"], found["end"])
            terms = []
            for raw in item.get("terms") or []:
                term = clean_term(raw)
                key = normalize_label(term)
                if not key:
                    continue
                if len(term) > MAX_TERM_CHARS or len(term.split()) > MAX_TERM_WORDS:
                    counts["terms_too_long"] += 1
                elif key == normalize_label(found["quote"]):
                    counts["terms_same_as_definition"] += 1
                elif (span, key) in seen:
                    counts["repeats_dropped"] += 1
                else:
                    seen.add((span, key))
                    terms.append(term)
            if not terms:
                counts["no_term"] += 1
                continue
            usage_id = spans.get(span)
            if usage_id is None:
                attributed = (item.get("attributed_to") or "").strip() if isinstance(item.get("attributed_to"), str) else ""
                if attributed and not in_words(attributed, section_text):
                    counts["attribution_not_in_text"] += 1
                    attributed = ""
                usage_id = f"use_{uuid.uuid4().hex[:20]}"
                row = {"id": usage_id, "passage_id": unit["passage_id"], "char_start": found["start"],
                       "char_end": found["end"], "quote": found["quote"], "quote_sha256": sha256_text(found["quote"]),
                       "speaker": speaker, "quoted_party": attributed or None,
                       "attribution_mode": "reported_speech" if attributed else "editorial_narration",
                       "stance": "unknown", "language": unit["language"], "found_by": "model", "run_id": run_id,
                       "created_at": now, "evidence_state": "located"}
                conn.execute(f"INSERT INTO usage({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                             list(row.values()))
                decide("usage", usage_id, f"Definition in the text, copied by the reader; located by software "
                                          f"({found['method']})" + (f"; the text attributes it to {attributed}"
                                                                    if attributed else "") + ".", found["quote"])
                spans[span] = usage_id
                counts["usages"] += 1
            for term in terms:
                where = locate_term(term, records, found["unit_id"], found["start"])
                printed = where["quote"] if where else term
                concept_id, entity_id = names.resolve(printed)
                definition_id = f"def_{uuid.uuid4().hex[:20]}"
                conn.execute(
                    "INSERT INTO definition(id, usage_id, source_id, term, normalized_term, term_passage_id, term_start,"
                    " term_end, concept_id, entity_id, run_id, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (definition_id, usage_id, source_id, printed, normalize_label(printed),
                     by_unit[where["unit_id"]]["passage_id"] if where else None, where and where["start"],
                     where and where["end"], concept_id, entity_id, run_id, now))
                link = (f"; lexicon {concept_id}" if concept_id else f"; registry {entity_id}" if entity_id
                        else "; not in the lexicon")
                decide("definition", definition_id, f"The text defines '{printed}'"
                                                    + ("" if where else " (term not found as written near it)")
                                                    + link + ".", found["quote"])
                counts["definitions"] += 1
                counts["terms_located"] += bool(where)
                counts["lexicon" if concept_id else "registry" if entity_id else "new_terms"] += 1
    for (usage_id,) in conn.execute("SELECT usage_id FROM definition WHERE run_id = ? GROUP BY usage_id"
                                    " HAVING COUNT(*) > 1", (run_id,)).fetchall():
        conn.execute("UPDATE definition SET shared = 1 WHERE usage_id = ?", (usage_id,))
        counts["shared_usages"] += 1
    return counts, unlocated


def _runs_query(models: list[str] | None) -> tuple[str, list]:
    where = f" AND r.model IN ({','.join('?' for _ in models)})" if models else ""
    return ("""SELECT * FROM run r WHERE role = 'extraction' AND outcome = 'succeeded'
               AND json_extract(inputs, '$.job') = 'definitions' AND json_extract(inputs, '$.source_id') = ?
               AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.target_table = 'run' AND d.target_id = r.id
                               AND d.action = 'supersede')
               AND NOT EXISTS (SELECT 1 FROM run later WHERE later.role = 'extraction' AND later.outcome = 'succeeded'
                               AND json_extract(later.inputs, '$.job') = 'definitions' AND later.model = r.model
                               AND later.started_at > r.started_at
                               AND json_extract(later.inputs, '$.source_id') = json_extract(r.inputs, '$.source_id'))"""
            + where, list(models or []))


def current_runs(conn: sqlite3.Connection, source_id: str, models: list[str] | None = None) -> list:
    """The latest succeeded, not superseded definitions run of each model for a source, in ``models`` order."""
    sql, extra = _runs_query(models)
    runs = conn.execute(sql, [source_id, *extra]).fetchall()
    order = {m: i for i, m in enumerate(models or [])}
    return sorted(runs, key=lambda r: (order.get(r["model"], len(order)), r["model"]))


def supersede_earlier(conn: sqlite3.Connection, source_id: str, new_run_id: str, *, model: str) -> int:
    """This model's earlier definitions runs of the source: their rows and usages superseded (one decision a run)."""
    old_runs = [r[0] for r in conn.execute(
        """SELECT id FROM run WHERE role = 'extraction' AND outcome = 'succeeded' AND id <> ? AND model = ?
           AND json_extract(inputs, '$.job') = 'definitions' AND json_extract(inputs, '$.source_id') = ?
           AND id NOT IN (SELECT target_id FROM decision WHERE target_table = 'run' AND action = 'supersede')""",
        (new_run_id, model, source_id))]
    for old in old_runs:
        conn.execute("UPDATE definition SET review_state = 'superseded' WHERE run_id = ?", (old,))
        conn.execute("UPDATE usage SET review_state = 'superseded' WHERE run_id = ?", (old,))
        record_decision(conn, actor_kind="model", actor_id=model, run_id=new_run_id, action="supersede",
                        target_table="run", target_id=old,
                        reason=f"Definitions of {source_id} read again by run {new_run_id}; earlier records superseded.",
                        previous_state={"review_state": "proposed"},
                        new_state={"review_state": "superseded", "superseded_by": new_run_id})
    return len(old_runs)


def already_defined(conn: sqlite3.Connection, source_id: str, model: str, prompt: read.Prompt) -> bool:
    return conn.execute(
        """SELECT 1 FROM run WHERE role = 'extraction' AND outcome = 'succeeded' AND model = ?
           AND prompt_version = ? AND json_extract(inputs, '$.job') = 'definitions'
           AND json_extract(inputs, '$.source_id') = ? LIMIT 1""", (model, prompt.version, source_id)).fetchone() is not None


def define_sources(conn: sqlite3.Connection, client, role, source_ids: list[str], *, prompt: read.Prompt | None = None,
                   again: bool = False, chunk_chars: int = read.DEFAULT_CHUNK_CHARS,
                   log: Callable[[str], None] = lambda _: None) -> dict:
    """One reader reads these sources for definitions, one run per source. A source that fails (a call failed
    twice, or past three times its time budget) is marked failed and the batch continues."""
    conn.row_factory = sqlite3.Row
    prompt = prompt or read.load_prompt(DEFAULT_PROMPT)
    with conn:   # runs a dead process left open
        conn.execute("UPDATE run SET outcome = 'failed', error = 'left running by an earlier process', finished_at = ?"
                     " WHERE role = 'extraction' AND outcome = 'running' AND model = ?"
                     " AND json_extract(inputs, '$.job') = 'definitions'", (utc_now(), role.model))
    reader = DefinitionReader(client, role, prompt)
    furniture = furniture_hashes(conn)
    names = Names(conn)
    per_1000 = float(role.extra.get("seconds_per_1000_chars", DEFAULT_SECONDS_PER_1000_CHARS))
    totals: Counter = Counter()
    failed: list[dict] = []
    runs: list[str] = []
    started = time.monotonic()
    try:
        for n, requested in enumerate(source_ids, 1):
            source_id = read.keeper(conn, requested)
            if not again and already_defined(conn, source_id, role.model, prompt):
                totals["already_read"] += 1
                continue
            units, skipped = read.source_units(conn, source_id, furniture)
            if not units:
                totals["no_text"] += 1
                continue
            chunks = read.make_chunks(units, chunk_chars)
            chars = sum(len(u["text"]) for u in units)
            ceiling = max(read.MIN_CEILING_SECONDS, read.CEILING_FACTOR * per_1000 * chars / 1000)
            run_id = f"run_{uuid.uuid4().hex}"
            inputs = {"job": JOB, "source_id": source_id, "requested": requested, "prompt_sha256": prompt.sha256,
                      "chars": chars, "sections": len(chunks), "skipped": {k: (len(v) if isinstance(v, list) else v)
                                                                          for k, v in skipped.items()}}
            inputs["ollama_version"] = server_version(client)
            with conn:
                conn.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at)"
                             " VALUES (?, 'extraction', ?, ?, ?, ?)",
                             (run_id, role.model, prompt.version, canonical_json(inputs), utc_now()))
            runs.append(run_id)
            seconds0, calls0, in0, out0 = reader.seconds, reader.calls, reader.tokens_in, reader.tokens_out
            header = read.source_header(conn, source_id)
            try:
                sections = []
                for k, chunk in enumerate(chunks, 1):
                    records = [{**u, "unit_id": f"P{i}"} for i, u in enumerate(chunk, 1)]
                    sections.append((records, reader.ask(header, records, (k, len(chunks)))))
                    if reader.seconds - seconds0 > ceiling:
                        raise DefinitionError(f"stopped after section {k} of {len(chunks)}: past {ceiling:.0f} s, "
                                              f"three times the budget for {chars} characters")
                with conn:
                    counts, unlocated = write_definitions(conn, source_id, sections, role=role, prompt=prompt,
                                                          run_id=run_id, names=names)
                    counts["superseded_runs"] = supersede_earlier(conn, source_id, run_id, model=role.model)
                    conn.execute("UPDATE run SET outcome = 'succeeded', seconds = ?, input_tokens = ?, output_tokens = ?,"
                                 " inputs = ?, finished_at = ? WHERE id = ?",
                                 (round(reader.seconds - seconds0, 1), reader.tokens_in - in0, reader.tokens_out - out0,
                                  canonical_json({**inputs, "calls": reader.calls - calls0, "counts": dict(counts),
                                                  "unlocated_examples": unlocated}), utc_now(), run_id))
            except Exception as exc:   # DefinitionError, or a fault in storing: this source fails, the batch goes on
                with conn:
                    conn.execute("UPDATE run SET outcome = 'failed', error = ?, seconds = ?, finished_at = ? WHERE id = ?",
                                 (str(exc)[:1000], round(reader.seconds - seconds0, 1), utc_now(), run_id))
                totals["failed_sources"] += 1
                failed.append({"source_id": source_id, "error": str(exc)[:300]})
                log(f"[{n}/{len(source_ids)}] {source_id}: failed: {exc}")
                continue
            except BaseException as exc:   # interrupted: the run is marked failed, nothing half-written stays
                with conn:
                    conn.execute("UPDATE run SET outcome = 'failed', error = ?, finished_at = ? WHERE id = ?",
                                 (f"interrupted: {exc!r}"[:1000], utc_now(), run_id))
                raise
            totals.update(counts)
            totals["sources"] += 1
            log(f"[{n}/{len(source_ids)}] {source_id}: {counts['definitions']} definitions "
                f"({counts['lexicon']} lexicon, {counts['new_terms']} new), {counts['definitions_unlocated']} unlocated, "
                f"{reader.seconds - seconds0:.0f} s for {chars} chars")
    finally:   # one resident model at a time
        try:
            client.unload(role.model)
        except Exception:
            pass
    return {"model": role.model, "prompt": prompt.version, "runs": len(runs), "seconds": round(reader.seconds, 1),
            "wall_seconds": round(time.monotonic() - started, 1), "calls": reader.calls, "salvaged": reader.salvaged,
            "counts": dict(sorted(totals.items())), "failed": failed}


# --------------------------------------------------------------------------- comparing the two readers

def _settled(conn: sqlite3.Connection, table: str, record_id: str) -> bool:
    """A reviewer or the researcher has ruled on it: comparing must not change it."""
    from .reconcile import _effective_last
    last = _effective_last(conn, table, record_id, skip_audits=True)
    return bool(last) and last["action"] != "propose" and not last["actor_id"].startswith(ACTOR_PREFIX)


def _last_compare(conn: sqlite3.Connection, table: str, record_id: str):
    from .reconcile import _effective_last
    last = _effective_last(conn, table, record_id, skip_audits=True)
    if last and last["actor_id"].startswith(ACTOR_PREFIX) and last["action"] in ("merge", "dispute"):
        return last
    return None


def _overlap(a: dict, b: dict) -> float:
    if a["passage_id"] != b["passage_id"]:
        return 0.0
    shared = min(a["char_end"], b["char_end"]) - max(a["char_start"], b["char_start"])
    shortest = min(a["char_end"] - a["char_start"], b["char_end"] - b["char_start"])
    return shared / shortest if shared > 0 and shortest > 0 else 0.0


def compare_source(conn: sqlite3.Connection, source_id: str, *, models: list[str], run_id: str,
                   names: Names | None = None) -> Counter:
    """Rule definitions/v1 for one source (the caller commits)."""
    conn.row_factory = sqlite3.Row
    names = names or Names(conn)
    counts: Counter = Counter()
    conn.execute("UPDATE assessment SET current = 0 WHERE source_id = ? AND target_table = 'definition'", (source_id,))
    runs = current_runs(conn, source_id, models)
    if not runs:
        return counts
    readers = [{"model": r["model"], "run_id": r["id"], "prompt": r["prompt_version"],
                "read_at": r["finished_at"] or r["started_at"]} for r in runs]
    rows: dict = {}
    for r in runs:
        for uid, in conn.execute("SELECT id FROM usage WHERE run_id = ?", (r["id"],)).fetchall():
            last = _last_compare(conn, "usage", uid)   # undo what an earlier comparison set (rulings stay)
            if last and not _settled(conn, "usage", uid):
                conn.execute("UPDATE usage SET review_state = ? WHERE id = ?",
                             (json.loads(last["previous_state"] or "{}").get("review_state", "proposed"), uid))
        records = [dict(x) for x in conn.execute(
            """SELECT d.*, u.passage_id, u.char_start, u.char_end, u.quote FROM definition d
               JOIN usage u ON u.id = d.usage_id WHERE d.run_id = ? ORDER BY u.passage_id, u.char_start""", (r["id"],))]
        for x in records:
            last = _last_compare(conn, "definition", x["id"])
            if last and not _settled(conn, "definition", x["id"]):
                x["review_state"] = json.loads(last["previous_state"] or "{}").get("review_state", "proposed")
                conn.execute("UPDATE definition SET review_state = ? WHERE id = ?", (x["review_state"], x["id"]))
            concept_id, entity_id = names.resolve(x["term"])   # the lexicon may have grown since the reading
            if (concept_id, entity_id) != (x["concept_id"], x["entity_id"]):
                conn.execute("UPDATE definition SET concept_id = ?, entity_id = ? WHERE id = ?",
                             (concept_id, entity_id, x["id"]))
                counts["relinked"] += 1
            x["key"] = term_key(x["term"])
        rows[r["model"]] = [x for x in records if x["review_state"] not in ("rejected", "superseded")]
    now = utc_now()

    def assess(record, confidence, *, counterpart=None, proposed_by, differences=None):
        conn.execute("INSERT INTO assessment(id, run_id, source_id, target_table, target_id, counterpart_id, confidence,"
                     " readers, proposed_by, differences, created_at) VALUES (?,?,?, 'definition', ?,?,?,?,?,?,?)",
                     (f"asm_{uuid.uuid4().hex[:20]}", run_id, source_id, record["id"],
                      counterpart and counterpart["id"], confidence, canonical_json(readers),
                      canonical_json(sorted(proposed_by)), canonical_json(differences) if differences else None, now))
        counts[confidence] += 1

    def set_state(table, record_id, previous, state, action, reason, quote, *, verdict="not_audited", extra=None):
        if _settled(conn, table, record_id):
            counts["kept_reviewed"] += 1
            return
        conn.execute(f"UPDATE {table} SET review_state = ? WHERE id = ?", (state, record_id))
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action=action,
                        target_table=table, target_id=record_id, reason=reason, audit_verdict=verdict, quote=quote,
                        previous_state={"review_state": previous}, new_state={"review_state": state, **(extra or {})})

    if len(runs) == 1:
        for x in rows[runs[0]["model"]]:
            assess(x, "single_reading", proposed_by=[runs[0]["model"]])
        return counts
    first, second = runs[0]["model"], runs[1]["model"]
    both = [first, second]
    a, b = rows[first], rows[second]
    links: list = []   # (x, y, merge): x agrees with y; merge: y is folded into x
    agreed: set = set()
    merged: set = set()
    for x in a:   # the same term, one to one
        y = max((y for y in b if y["id"] not in merged and y["key"] == x["key"] and _overlap(x, y) >= MIN_OVERLAP),
                key=lambda y: _overlap(x, y), default=None)
        if y is not None:
            links.append((x, y, True))
            agreed.add(x["id"])
            merged.add(y["id"])
    for y in b:   # v2: one reader wrote as a list (or a longer wording) what the other gave name by name
        if y["id"] in merged:
            continue
        x = max((x for x in a if _overlap(x, y) >= MIN_OVERLAP and _same(x, y)),
                key=lambda x: (x["id"] not in agreed, _overlap(x, y)), default=None)
        if x is not None:
            links.append((x, y, True))
            agreed.add(x["id"])
            merged.add(y["id"])
    for x in a:   # the other names of a list the second reader wrote as one term
        if x["id"] in agreed:
            continue
        y = max((y for y in b if y["id"] in merged and _overlap(x, y) >= MIN_OVERLAP and _same(x, y)),
                key=lambda y: _overlap(x, y), default=None)
        if y is not None:
            links.append((x, y, False))
            agreed.add(x["id"])
    assessed_x: set = set()
    for x, y, merge in links:
        differences = {}
        if (x["passage_id"], x["char_start"], x["char_end"]) != (y["passage_id"], y["char_start"], y["char_end"]):
            differences["span"] = [[x["char_start"], x["char_end"]], [y["char_start"], y["char_end"]]]
        if x["term"] != y["term"]:
            differences["term"] = [x["term"], y["term"]]
        if x["id"] not in assessed_x:
            assessed_x.add(x["id"])
            assess(x, "two_readers_agree", counterpart=y, proposed_by=both, differences=differences or None)
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="audit",
                            target_table="definition", target_id=x["id"], audit_verdict="pass", quote=x["quote"],
                            reason=f"Both readers ({', '.join(both)}) give this definition of '{x['term']}'"
                                   + (f" (the other reader's term: '{y['term']}')" if "term" in differences else "")
                                   + ("; their spans differ, the first reader's is kept." if "span" in differences
                                      else "."))
        if merge:
            assess(y, "two_readers_agree", counterpart=x, proposed_by=both, differences=differences or None)
            set_state("definition", y["id"], y["review_state"], "superseded", "merge",
                      f"Same definition of '{y['term']}' as {x['id']} from the other reader.", y["quote"],
                      extra={"merged_into": x["id"]})
    rest_a = [x for x in a if x["id"] not in agreed]
    rest_b = [y for y in b if y["id"] not in merged]
    disputed: set = set()
    for x in rest_a:
        clash = [y for y in rest_b if _overlap(x, y) >= MIN_OVERLAP and not _same(x, y)]
        if not clash:
            continue
        for record, others in [(x, clash)] + [(y, [x]) for y in clash]:
            if record["id"] in disputed:
                continue
            disputed.add(record["id"])
            assess(record, "readers_disagree", counterpart=others[0], proposed_by=both,
                   differences={"terms": [x["term"]] + [y["term"] for y in clash]})
            set_state("definition", record["id"], record["review_state"], "disputed", "dispute",
                      f"The readers give these words as the definition of different terms: "
                      f"{', '.join(repr(t) for t in [x['term']] + [y['term'] for y in clash])}.", record["quote"],
                      verdict="fail", extra={"counterpart": others[0]["id"]})
    for x in rest_a:
        if x["id"] not in disputed:
            assess(x, "one_reader", proposed_by=[first])
    for y in rest_b:
        if y["id"] not in disputed:
            assess(y, "one_reader", proposed_by=[second])
    # the second reader's usages whose every row was merged: merged too, so nothing is counted twice
    merged_into = {y["id"]: x["usage_id"] for x, y, merge in links if merge}
    for usage_id in sorted({y["usage_id"] for y in b}):
        states = [s for (s,) in conn.execute("SELECT review_state FROM definition WHERE usage_id = ?", (usage_id,))]
        if states and all(s == "superseded" for s in states):
            into = next((merged_into[y["id"]] for y in b if y["usage_id"] == usage_id and y["id"] in merged_into), None)
            previous = conn.execute("SELECT review_state FROM usage WHERE id = ?", (usage_id,)).fetchone()[0]
            if previous != "superseded":
                set_state("usage", usage_id, previous, "superseded", "merge",
                          "All its definitions agree with the first reader's; merged into its usage.",
                          conn.execute("SELECT quote FROM usage WHERE id = ?", (usage_id,)).fetchone()[0],
                          extra={"merged_into": into})
                counts["usages_merged"] += 1
    return counts


def compare(conn: sqlite3.Connection, source_ids: list[str], *, primary_model: str, second_model: str) -> dict:
    """Rule definitions/v1 over these sources, one run (the function commits)."""
    conn.row_factory = sqlite3.Row
    run_id = f"run_{uuid.uuid4().hex}"
    totals: Counter = Counter()
    models = [primary_model, second_model]
    names = Names(conn)
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                     (run_id, canonical_json({"job": "compare definitions", "rule": RULE, "models": models,
                                              "sources": len(source_ids)}), utc_now()))
        for sid in source_ids:
            totals += compare_source(conn, read.keeper(conn, sid), models=models, run_id=run_id, names=names)
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({"job": "compare definitions", "rule": RULE, "models": models,
                                                 "sources": len(source_ids), "counts": dict(totals)}), run_id))
    return {"run_id": run_id, "rule": RULE, "sources": len(source_ids), "counts": dict(sorted(totals.items()))}


# --------------------------------------------------------------------------- report

def current_definitions(conn: sqlite3.Connection, source_ids: list[str], models: list[str]) -> list[dict]:
    """Every standing definition row of the current runs, with its quote, source and current assessment."""
    out = []
    for sid in source_ids:
        source_id = read.keeper(conn, sid)
        runs = current_runs(conn, source_id, models)
        for r in runs:
            out += [dict(x) for x in conn.execute(
                """SELECT d.*, u.quote, u.passage_id, u.char_start, u.speaker, u.quoted_party, u.language,
                          s.title, s.url, ? AS model,
                          (SELECT a.confidence FROM assessment a WHERE a.target_table = 'definition'
                             AND a.target_id = d.id AND a.current = 1 ORDER BY a.created_at DESC LIMIT 1) AS confidence
                   FROM definition d JOIN usage u ON u.id = d.usage_id JOIN source s ON s.id = d.source_id
                   WHERE d.run_id = ? AND d.review_state NOT IN ('rejected', 'superseded')
                   ORDER BY u.passage_id, u.char_start""", (r["model"], r["id"]))]
    return out


def _cell(text: str | None, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", text or "").strip().replace("|", "\\|")
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _full_key(full: str) -> str:
    """Full forms that differ only in case, punctuation or plural endings are one."""
    words = re.sub(r"[^\w]+", " ", normalize_label(full)).split()
    return " ".join(re.sub(r"ies$", "y", w) if len(w) > 4 else w for w in
                    (re.sub(r"(?<=[^s])s$", "", w) if len(w) > 3 else w for w in words))


def _linked(names: Names, short: str, full: str) -> str:
    """Where the lexicon or the registry has the pair, by exact label only (a full form written as a list,
    "Jewish/Queer/Trans", is not split): one record, two, one side, or neither."""
    def exact(text: str) -> str | None:
        form = normalize_label(text)
        concepts, entities = names.concepts.get(form, ()), names.entities.get(form, ())
        return next(iter(concepts)) if len(concepts) == 1 else next(iter(entities)) if len(entities) == 1 else None
    one, other = exact(short), exact(full)
    if one and one == other:
        return f"`{one}`"
    if one and other:
        return f"`{one}` / `{other}`: check"
    if one:
        return f"short form: `{one}`"
    if other:
        return f"full form: `{other}`"
    return "neither (new)"


def abbreviations_markdown(rows: list[dict], found: dict, names: Names) -> list[str]:
    """The abbreviations section: each short form with the full forms the sources give it, and where the
    lexicon or the registry has them. A short form given more than one full form is listed first."""
    groups: dict = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["id"] in found:
            a = found[r["id"]]
            groups[abbreviation_key(a["short"])][_full_key(a["full"])].append((r, a))
    several = sorted(k for k in groups if len(groups[k]) > 1)
    named = sum(1 for r in rows if r["id"] in found and r["kind"] == "names")
    lines = ["## Abbreviations and their full forms", "",
             f"{len(groups)} short forms with the full form a source gives them, from {len(found)} definitions "
             f"(found by software: the full form's word initials spell the short form, or the text says it is an "
             f"abbreviation). {named} of them only name the abbreviation and are not repeated among the names "
             "below; the others are also definitions. An abbreviation is a wording of the same concept or name: "
             "where the lexicon or the registry has only one side, the other is a candidate wording "
             "(a dated seed file, as always).", ""]
    if several:
        lines += [f"Given more than one full form ({len(several)}): "
                  + "; ".join(f"**{groups[k][next(iter(groups[k]))][0][1]['short']}**: "
                              + " / ".join(v[0][1]["full"] for v in groups[k].values()) for k in several) + ".", ""]
    lines += ["| Short form | Full form | Sources | In the lexicon or registry |", "|---|---|---:|---|"]
    for key in sorted(groups, key=lambda k: (k not in several, k)):
        for variants in sorted(groups[key].values(), key=lambda v: -len({r["source_id"] for r, _ in v})):
            r, a = variants[0]
            sources = {x["source_id"] for x, _ in variants}
            lines.append(f"| {_cell(a['short'], 30)} | {_cell(a['full'], 100)} | {len(sources)}: "
                         f"{_cell(r['title'], 50)} (`{r['source_id']}`){' …' if len(sources) > 1 else ''} | "
                         f"{_linked(names, a['short'], a['full'])} |")
    return lines + [""]


def report_markdown(conn: sqlite3.Connection, source_ids: list[str], models: list[str]) -> str:
    conn.row_factory = sqlite3.Row
    rows = current_definitions(conn, source_ids, models)
    held = {(cid, label) for cid, label in conn.execute(
        "SELECT concept_id, normalized_label FROM concept_label WHERE review_state = 'disputed'")}
    concept_label = dict(conn.execute("SELECT id, pref_label FROM concept"))
    entity_label = dict(conn.execute("SELECT id, label FROM entity WHERE id IN (SELECT entity_id FROM definition)"))
    confidence = Counter(r["confidence"] or "not compared" for r in rows)
    by_model = Counter(r["model"] for r in rows)
    prompts = sorted({p for (p,) in conn.execute(
        f"SELECT DISTINCT r.prompt_version FROM run r WHERE r.id IN ({','.join('?' for _ in {r['run_id'] for r in rows})})",
        sorted({r["run_id"] for r in rows}))}) if rows else [DEFAULT_PROMPT]
    lines = [f"# Definitions: {len(source_ids)} sources ({time.strftime('%Y-%m-%d')})", "",
             f"Prompt {', '.join(prompts)}, rule {RULE}, readers {', '.join(models)}. Made by `archive definitions`; "
             "see docs/DEFINITIONS.md. Each definition is the text's own words, located by software.", "",
             "## Totals", "",
             f"- Standing definitions: {len(rows)}: "
             + "; ".join(f"{n} by {m}" for m, n in sorted(by_model.items(), key=lambda i: i[0] != models[0]))
             + " (the second reader's copies of agreed definitions are merged into the first's).",
             "- By the readers' agreement: " + ", ".join(f"{k} {v}" for k, v in sorted(confidence.items())) + ".",
             f"- Shared explanations (one explanation for a list of terms): "
             f"{len({r['usage_id'] for r in rows if r['shared']})}, covering {sum(1 for r in rows if r['shared'])} terms.",
             f"- What the words do (rule {KIND_RULE}): defines {sum(1 for r in rows if r['kind'] == 'defines')}; "
             f"names it a form of something else {sum(1 for r in rows if r['kind'] == 'names')} (abbreviations "
             f"among them listed apart); not settled "
             f"{sum(1 for r in rows if not r['kind'])} (shown as definitions).",
             f"- Terms that are lexicon labels: {sum(1 for r in rows if r['concept_id'])}; registry names: "
             f"{sum(1 for r in rows if r['entity_id'])}; neither: {sum(1 for r in rows if not r['concept_id'] and not r['entity_id'])}.",
             ""]
    shown = rows   # an agreed pair is one row here: the second reader's copy is superseded
    list_size = Counter(r["usage_id"] for r in rows)

    def order(r):
        return ({"two_readers_agree": 0, "one_reader": 1, "single_reading": 1, "readers_disagree": 2}.get(r["confidence"], 3),
                r["title"] or "")

    lines += ["## Lexicon concepts as the sources define them", "",
              "Agreed definitions first; \"one reader\" ones are held until reviewed. \"Held wording\": the term is a "
              "wording held for verification (not matched automatically).", ""]
    by_concept = defaultdict(list)
    for r in shown:
        if r["concept_id"] and r["kind"] != "names":
            by_concept[r["concept_id"]].append(r)
    for cid in sorted(by_concept, key=lambda c: (-len(by_concept[c]), concept_label.get(c, c))):
        lines += [f"### {concept_label.get(cid, cid)} (`{cid}`): {len(by_concept[cid])}", "",
                  "| Agreement | Term as printed | Source | Definition |", "|---|---|---|---|"]
        for r in sorted(by_concept[cid], key=order):
            mark = (" (held wording)" if (cid, r["normalized_term"]) in held else "") + (
                f" (one of {list_size[r['usage_id']]} names given this explanation)" if r["shared"] else "")
            lines.append(f"| {r['confidence'] or '—'} | {_cell(r['term'], 80)}{mark} | {_cell(r['title'], 70)} "
                         f"(`{r['source_id']}`) | {_cell(r['quote'])} |")
        lines.append("")
    entities = [r for r in shown if r["entity_id"]]
    if entities:
        lines += ["## Registry names the sources define", "", "| Agreement | Name | Registry | Source | Definition |",
                  "|---|---|---|---|---|"]
        for r in sorted(entities, key=order):
            lines.append(f"| {r['confidence'] or '—'} | {_cell(r['term'], 80)} | {_cell(entity_label.get(r['entity_id']), 60)} "
                         f"| {_cell(r['title'], 70)} | {_cell(r['quote'], 200)} |")
        lines.append("")
    abbreviations = {r["id"]: a for r in shown if (a := abbreviation(r))}
    if abbreviations:
        lines += abbreviations_markdown(shown, abbreviations, Names(conn))
    named = [r for r in shown if r["kind"] == "names" and r["id"] not in abbreviations]
    if named:
        lines += ["## Names given as forms of something else", "",
                  "Terms the text does not define but names as a form, variant or example of something else (a list "
                  "of names that \"all refer to\" conversion therapy). Each is a candidate wording of what it is named "
                  "as, attributed to its source.", ""]
        groups = defaultdict(list)
        for r in named:
            groups[(r["referent_concept_id"] and concept_label.get(r["referent_concept_id"], r["referent_concept_id"]))
                   or (r["refers_to"] or "(not said)")].append(r)
        for target in sorted(groups, key=lambda g: (-len(groups[g]), g.casefold())):
            group = groups[target]
            lines += [f"### Named as a form of: {target} ({len(group)})", "",
                      "| Term as printed | In the lexicon | Source | Agreement |", "|---|---|---|---|"]
            for r in sorted(group, key=lambda r: (r["source_id"], r["normalized_term"])):
                lines.append(f"| {_cell(r['term'], 80)} | {'`' + r['concept_id'] + '`' if r['concept_id'] else '—'} | "
                             f"{_cell(r['title'], 60)} (`{r['source_id']}`) | {r['confidence'] or '—'} |")
            lines.append("")
    new = defaultdict(list)
    for r in shown:
        if not r["concept_id"] and not r["entity_id"] and r["kind"] != "names":
            new[r["normalized_term"]].append(r)
    agreed_new = {k: v for k, v in new.items() if any(r["confidence"] == "two_readers_agree" for r in v)}
    lines += ["## Terms not in the lexicon: candidates (both readers)", "",
              f"{len(agreed_new)} terms both readers found defined, in the lexicon under no label. Candidates "
              "for Sérgio: a new concept, a wording of an existing one, or nothing (a general word). Nothing "
              "is added without a dated seed file.", "",
              "| Term | Sources | Definition (first) |", "|---|---:|---|"]
    for key in sorted(agreed_new, key=lambda k: (-len({r["source_id"] for r in agreed_new[k]}), k)):
        group = sorted(agreed_new[key], key=order)
        lines.append(f"| {_cell(group[0]['term'], 80)} | {len({r['source_id'] for r in group})} | "
                     f"{_cell(group[0]['quote'], 220)} (`{group[0]['source_id']}`) |")
    one = {k: v for k, v in new.items() if k not in agreed_new}
    lines += ["", f"One reader only (held, not listed one by one): {len(one)} terms.", ""]
    disputed = [r for r in rows if r["confidence"] == "readers_disagree"]
    lines += ["## Disputed: the same words given for different terms", ""]
    if disputed:
        lines += ["| Reader | Term | Source | Definition |", "|---|---|---|---|"]
        for r in disputed:
            lines.append(f"| {r['model']} | {_cell(r['term'], 80)} | `{r['source_id']}` | {_cell(r['quote'], 200)} |")
    else:
        lines.append("None.")
    lines += ["", "## By source", "", "| Source | Title | " + " | ".join(models) + " | Agreed | One reader | Disputed |",
              "|---|---|" + "---:|" * (len(models) + 3)]
    per_source = defaultdict(list)
    for r in rows:
        per_source[r["source_id"]].append(r)
    for sid in dict.fromkeys(read.keeper(conn, s) for s in source_ids):
        group = per_source.get(sid, [])
        title = conn.execute("SELECT title FROM source WHERE id = ?", (sid,)).fetchone()[0]
        made = {r["model"]: conn.execute("SELECT COUNT(*) FROM definition WHERE run_id = ?", (r["id"],)).fetchone()[0]
                for r in current_runs(conn, sid, models)}
        lines.append(f"| `{sid}` | {_cell(title, 70)} | " + " | ".join(str(made.get(m, "—")) for m in models)
                     + f" | {sum(1 for r in group if r['confidence'] == 'two_readers_agree')}"
                       f" | {sum(1 for r in group if r['confidence'] in ('one_reader', 'single_reading'))}"
                       f" | {sum(1 for r in group if r['confidence'] == 'readers_disagree')} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- kind: defines, or names as a form of

KIND_PROMPT = "definitions-kind-v1"
KIND_JOB = "definitions kind"
KIND_RULE = "definitions/kind-v1"   # under ACTOR_PREFIX: the comparison and this rule may redo what it set
KIND_RULE_ID = f"rule:{KIND_RULE}"
KINDS = ("defines", "names")
KIND_BATCH = 30
KIND_CONTEXT = 150


def _marked(text: str, start: int, end: int, width: int = KIND_CONTEXT) -> str:
    left, right = max(0, start - width), min(len(text), end + width)
    flat = lambda t: re.sub(r"\s+", " ", t).strip()
    return (("…" if left else "") + flat(text[left:start]) + " ⟦" + flat(text[start:end]) + "⟧ "
            + flat(text[end:right]) + ("…" if right < len(text) else ""))


def kind_items(conn: sqlite3.Connection, source_id: str, models: list[str]) -> list[dict]:
    """The standing explanations of a source, one item per usage with its standing terms (a shared
    explanation is asked about once)."""
    items: dict = {}
    for r in current_runs(conn, source_id, models):
        for x in conn.execute(
                """SELECT d.id, d.term, d.kind, d.refers_to, d.referent_concept_id, d.usage_id, u.passage_id,
                          u.char_start, u.char_end FROM definition d JOIN usage u ON u.id = d.usage_id
                   WHERE d.run_id = ? AND d.review_state NOT IN ('rejected', 'superseded')
                   ORDER BY u.passage_id, u.char_start, d.id""", (r["id"],)):
            item = items.setdefault(x["usage_id"], {"usage_id": x["usage_id"], "passage_id": x["passage_id"],
                                                    "start": x["char_start"], "end": x["char_end"], "terms": [],
                                                    "rows": []})
            item["terms"].append(x["term"])
            item["rows"].append(dict(x))
    return list(items.values())


def kind_schema(ids: list[str]) -> dict:
    item = {"type": "object", "additionalProperties": False, "required": ["kind", "refers_to"],
            "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "refers_to": {"type": "string"}}}
    return {"type": "object", "additionalProperties": False, "required": ["items"],
            "properties": {"items": {"type": "object", "additionalProperties": False, "required": list(ids),
                                     "properties": {i: item for i in ids}}}}


def build_kind_messages(prompt: read.Prompt, header: str, batch: list[dict]) -> list[dict]:
    parts = [header, "Items:"]
    for k, it in enumerate(batch, 1):
        parts.append(f"[D{k}] terms: {'; '.join(re.sub(r'\s+', ' ', t) for t in it['terms'])}\n{it['context']}")
    return [{"role": "system", "content": prompt.text}, {"role": "user", "content": "\n\n".join(parts)}]


class KindReader(DefinitionReader):
    def ask_kinds(self, header: str, batch: list[dict], *, retried: bool = False) -> dict:
        """{usage id: {"kind", "refers_to"}} for a batch. Retried once; a cut-off reply is asked in halves."""
        ids = [f"D{k}" for k in range(1, len(batch) + 1)]
        try:
            result = self.client.chat_json(
                self.role.model, build_kind_messages(self.prompt, header, batch), schema=kind_schema(ids),
                temperature=0 if self.role.temperature is None else self.role.temperature,
                num_predict=int(self.role.extra.get("num_predict", 4096)), num_ctx=self.role.extra.get("num_ctx"),
                think=self.role.extra.get("think", False), keep_alive=self.role.extra.get("keep_alive", "10m"))
        except Exception as exc:
            if retried:
                raise DefinitionError(f"kind: {exc}") from None
            return self.ask_kinds(header, batch, retried=True)
        self.calls += 1
        self.seconds += result.seconds or 0
        self.tokens_in += result.prompt_tokens or 0
        self.tokens_out += result.output_tokens or 0
        if result.truncated or not isinstance(result.data, dict):
            if len(batch) > 1:
                half = len(batch) // 2
                return {**self.ask_kinds(header, batch[:half], retried=True),
                        **self.ask_kinds(header, batch[half:], retried=True)}
            if retried:
                raise DefinitionError("kind: " + ("reply cut off at the token cap" if result.truncated
                                                  else "reply was not JSON"))
            return self.ask_kinds(header, batch, retried=True)
        answers = result.data.get("items") or {}
        return {it["usage_id"]: answers[i] for i, it in zip(ids, batch)
                if isinstance(answers.get(i), dict) and answers[i].get("kind") in KINDS}


def kind_answered(conn: sqlite3.Connection, usage_ids: list[str], model: str, prompt_version: str) -> set:
    done: set = set()
    for i in range(0, len(usage_ids), 500):
        chunk = usage_ids[i:i + 500]
        done |= {r[0] for r in conn.execute(
            f"""SELECT DISTINCT d.target_id FROM decision d JOIN run r ON r.id = d.run_id
                WHERE d.target_table = 'usage' AND d.action = 'audit' AND json_extract(r.inputs, '$.job') = ?
                  AND r.model = ? AND r.prompt_version = ? AND r.outcome = 'succeeded'
                  AND d.target_id IN ({','.join('?' for _ in chunk)})""", (KIND_JOB, model, prompt_version, *chunk))}
    return done


def answer_kinds(conn: sqlite3.Connection, client, role, source_ids: list[str], *, models: list[str],
                 prompt: read.Prompt | None = None, again: bool = False,
                 log: Callable[[str], None] = lambda _: None) -> dict:
    """One reader answers "defines or names as a form of" for every standing explanation of these sources
    (one run). Each answer is an audit decision on the explanation's usage; nothing is changed by it."""
    conn.row_factory = sqlite3.Row
    prompt = prompt or read.load_prompt(KIND_PROMPT)
    run_id = f"run_{uuid.uuid4().hex}"
    inputs = {"job": KIND_JOB, "sources": len(source_ids), "prompt_sha256": prompt.sha256, "again": again}
    inputs["ollama_version"] = server_version(client)
    with conn:
        conn.execute("INSERT INTO run(id, role, model, prompt_version, inputs, started_at) VALUES (?, 'audit', ?, ?, ?, ?)",
                     (run_id, role.model, prompt.version, canonical_json(inputs), utc_now()))
    reader = KindReader(client, role, prompt)
    counts: Counter = Counter()
    failed: list[dict] = []
    try:
        for n, requested in enumerate(source_ids, 1):
            source_id = read.keeper(conn, requested)
            items = kind_items(conn, source_id, models)
            if not again and items:
                done = kind_answered(conn, [it["usage_id"] for it in items], role.model, prompt.version)
                counts["already_answered"] += len(done)
                items = [it for it in items if it["usage_id"] not in done]
            if not items:
                continue
            texts = {}
            for it in items:
                if it["passage_id"] not in texts:
                    texts[it["passage_id"]] = conn.execute("SELECT text FROM passage WHERE id = ?",
                                                           (it["passage_id"],)).fetchone()[0]
                it["context"] = _marked(texts[it["passage_id"]], it["start"], it["end"])
            header = read.source_header(conn, source_id)
            try:
                answers: dict = {}
                for k in range(0, len(items), KIND_BATCH):
                    answers.update(reader.ask_kinds(header, items[k:k + KIND_BATCH]))
            except DefinitionError as exc:
                counts["failed_sources"] += 1
                failed.append({"source_id": source_id, "error": str(exc)[:300]})
                log(f"[{n}/{len(source_ids)}] {source_id}: failed: {exc}")
                continue
            with conn:
                for it in items:
                    a = answers.get(it["usage_id"])
                    if not a:
                        counts["no_answer"] += 1
                        continue
                    refers = (a.get("refers_to") or "").strip() if a["kind"] == "names" else ""
                    if refers and not in_words(refers, texts[it["passage_id"]]):
                        counts["refers_to_not_in_text"] += 1
                        refers = ""
                    record_decision(conn, actor_kind="model", actor_id=role.model, run_id=run_id, action="audit",
                                    target_table="usage", target_id=it["usage_id"],
                                    reason=f"{prompt.version}: {a['kind']}" + (f", a form of '{refers}'" if refers else "")
                                           + f" (terms: {'; '.join(it['terms'])[:200]})",
                                    new_state={"kind": a["kind"], "refers_to": refers or None})
                    counts[f"kind:{a['kind']}"] += 1
            counts["sources"] += 1
            log(f"[{n}/{len(source_ids)}] {source_id}: {len(answers)} answers, {reader.seconds:.0f} s")
    except BaseException as exc:
        with conn:
            conn.execute("UPDATE run SET outcome = 'failed', error = ?, seconds = ?, finished_at = ? WHERE id = ?",
                         (repr(exc)[:1000], round(reader.seconds, 1), utc_now(), run_id))
        raise
    finally:
        try:
            client.unload(role.model)
        except Exception:
            pass
    with conn:
        conn.execute("UPDATE run SET outcome = 'succeeded', seconds = ?, input_tokens = ?, output_tokens = ?, inputs = ?,"
                     " finished_at = ? WHERE id = ?",
                     (round(reader.seconds, 1), reader.tokens_in, reader.tokens_out,
                      canonical_json({**inputs, "calls": reader.calls, "counts": dict(counts), "failed": failed}),
                      utc_now(), run_id))
    return {"run_id": run_id, "model": role.model, "prompt": prompt.version, "seconds": round(reader.seconds, 1),
            "calls": reader.calls, "counts": dict(sorted(counts.items())), "failed": failed}


def latest_kinds(conn: sqlite3.Connection, usage_ids: list[str], models: list[str]) -> dict:
    """{(usage id, model): {"kind", "refers_to"}}: each model's latest answer."""
    out: dict = {}
    marks = ",".join("?" for _ in models)
    for i in range(0, len(usage_ids), 500):
        chunk = usage_ids[i:i + 500]
        for target, model, state in conn.execute(
                f"""SELECT d.target_id, r.model, d.new_state FROM decision d JOIN run r ON r.id = d.run_id
                    WHERE d.target_table = 'usage' AND d.action = 'audit' AND json_extract(r.inputs, '$.job') = ?
                      AND r.outcome = 'succeeded' AND r.model IN ({marks})
                      AND d.target_id IN ({','.join('?' for _ in chunk)}) ORDER BY d.seq""",
                (KIND_JOB, *models, *chunk)):
            out[(target, model)] = json.loads(state or "{}")
    return out


def apply_kind_rule(conn: sqlite3.Connection, source_ids: list[str], *, models: list[str]) -> dict:
    """Rule definitions/kind-v1: where both readers give the same kind, set it on the explanation's terms
    (with what they are named a form of, and its lexicon concept); otherwise leave it unsettled (the function
    commits). A term the researcher or a reviewer has ruled on is never changed."""
    conn.row_factory = sqlite3.Row
    if len(models) != 2 or models[0] == models[1]:
        raise ValueError("the kind rule compares two different models")
    names = Names(conn)
    run_id = f"run_{uuid.uuid4().hex}"
    counts: Counter = Counter()
    inputs = {"job": "definitions kind rule", "rule": KIND_RULE, "models": models, "sources": len(source_ids)}
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                     (run_id, canonical_json(inputs), utc_now()))
        for sid in source_ids:
            items = kind_items(conn, read.keeper(conn, sid), models)
            answers = latest_kinds(conn, [it["usage_id"] for it in items], models)
            for it in items:
                found = [answers.get((it["usage_id"], m)) for m in models]
                if not all(found):
                    counts["not_answered_by_both"] += 1
                    continue
                if found[0]["kind"] != found[1]["kind"]:
                    counts["readers_differ"] += 1
                    continue
                kind = found[0]["kind"]
                refers = (found[0].get("refers_to") or found[1].get("refers_to")) if kind == "names" else None
                referent = None
                if refers:
                    referent = names.resolve(refers)[0] or (names.resolve(found[1].get("refers_to") or "")[0]
                                                            if found[1].get("refers_to") else None)
                new = {"kind": kind, "refers_to": refers, "referent_concept_id": referent}
                for row in it["rows"]:
                    if _settled(conn, "definition", row["id"]):
                        counts["kept_ruled_on"] += 1
                        continue
                    old = {k: row[k] for k in new}
                    if old == new:
                        counts["unchanged"] += 1
                        continue
                    conn.execute("UPDATE definition SET kind = ?, refers_to = ?, referent_concept_id = ? WHERE id = ?",
                                 (kind, refers, referent, row["id"]))
                    record_decision(conn, actor_kind="model", actor_id=KIND_RULE_ID, run_id=run_id, action="edit",
                                    target_table="definition", target_id=row["id"], previous_state=old,
                                    new_state={**new, "rule": KIND_RULE},
                                    reason=f"Both readers ({', '.join(models)}) say the words {kind} '{row['term']}'"
                                           + (f" as a form of '{refers}'" if refers else "") + ".")
                    counts[f"set:{kind}"] += 1
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                     (utc_now(), canonical_json({**inputs, "counts": dict(counts)}), run_id))
    return {"run_id": run_id, "rule": KIND_RULE, "counts": dict(sorted(counts.items()))}
