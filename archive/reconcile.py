"""Two readings, one record: compare the models' readings of a source.

Each source is read by two models (roles ``reading`` and ``reading_second``),
independently and with the same prompt. Their readings are layers: neither
replaces the other. This module compares them and records, for every
statement and relation, how sure we can be and who looked at it.

Statements are paired when their located quotes overlap in the same passage
(at least ``MIN_OVERLAP`` of the shorter quote). For each pair:

- **two_readers_agree**: same speaker (one name contains the other, or they
  share a surname-length word) and no opposite stance. The primary reader's
  usage stays; the second one is folded into it (``superseded``, a 'merge'
  decision), so nothing is counted twice. Smaller differences (attribution
  mode, quoted party) are kept in ``differences``.
- **readers_disagree**: different speakers, or opposite stances (endorses
  against criticizes/denies/minimizes). Both usages become ``disputed`` (a
  'dispute' decision each) and wait for review; neither is asserted.
- **one_reader**: only one model recorded the statement. It stays, and the
  assessment says so: both models read the passage, one proposed it. A
  relation found by one reader is held from publication until reviewed
  (``archive/review.py``).

Relations are paired by subject, type and object (names compared loosely);
the same two names with different types is a disagreement. Claims follow
their usage. A source read by one model only gets ``single_reading``.

Only the two configured readers are compared (``models``), and only runs
that have not been superseded: an old reading by another model, kept in the
database for the record, never takes part.

Every assessment lists the readers (model, run, prompt, when) and which of
them proposed the record. Re-running is safe: states set by an earlier
reconciliation are restored first (to the state recorded before it); a
researcher's or reviewer's decision is never undone. Records of runs no longer compared
that an earlier reconciliation changed get an 'undo' decision back to the
state their run implies (superseded run: superseded).

v4 (26 Nov 2026, from Sérgio's week-1 sample, where all six reader disputes were false alarms) teaches
the comparison four cases (docs/REVIEW.md, "Reconcile v4"):

- **spelling**: one name written two ways ("Julia Serano" / "Juliaserano", "Forgiven Much Ministries" /
  "forgivenmuchministries.org"): the same letters once case, accents, spaces, punctuation and a web
  address's ending are set aside, and one of the two is run together. The agreed record takes the name
  as written with spaces.
- **own_voice**: the source's own words credited to its author by one reader and to its publisher (or
  site) by the other ("David RICH" / "France 24"). Only when the source has a recorded author, both
  readers give the words as the source's own (not a quote or a report of someone) and neither names a
  quoted party. The agreed record takes the author, as the readers do once they are told the byline.
- **broader_type**: the same two names with types where one implies the other: employed_by is a form
  of affiliated_with; any type that states a relation is a form of other_stated
  (``relationship_vocabulary.broader_type``). The agreed record takes the broader type, the one both
  readers state; the narrower stays in the differences and in the folded copy.

The primary reader's record stays the agreed one (tagging and the stance pass read it). When the
label or type to keep is the other reader's, the primary's record gets an 'edit' decision with the
previous value, so ``review undo --run`` restores it. The folded copy's 'merge' decision names the rule.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
import uuid
from collections import Counter, defaultdict

from dataclasses import dataclass, field

from .db import canonical_json, record_decision, utc_now
from .relationship_vocabulary import broader_type

RULE = "reconcile/v4"
ACTOR_ID = f"rule:{RULE}"
ACTOR_PREFIX = "rule:reconcile/"   # earlier versions of this rule too
MIN_OVERLAP = 0.3
STANCE_POLE = {"endorses": "+", "criticizes": "-", "denies": "-", "minimizes": "-"}
_STOP = {"the", "and", "of", "for", "mme", "mrs", "miss", "president", "director", "member", "board",
         "chair", "founder", "pastor", "interviewer", "host", "guest",
         # v3: role words say what someone is, not who: "X, rapporteure" and "Y, rapporteure" are two people
         "presidente", "rapporteur", "rapporteure", "rapporteuse", "depute", "deputee", "ministre", "minister",
         "secretaire", "secretary", "spokesperson", "executive", "chief", "officer", "commission", "vice",
         "garde", "sceaux", "senateur", "senatrice", "unknown", "viewer", "unnamed", "template", "signatories",
         "madame", "monsieur", "directeur", "directrice", "fondateur", "fondatrice", "membre", "chairman"}
_HONORIFIC = {"m", "mme", "mmes", "mm", "me", "mr", "mrs", "ms", "dr", "madame", "monsieur", "the", "le", "la", "l",
              "les", "votre", "notre", "our", "your"}


def _norm(text: str | None) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def same_speaker(a: str | None, b: str | None) -> bool:
    x, y = _norm(a), _norm(b)
    if x == y:
        return True
    if not x or not y or "unknown" in (x, y):
        return False
    if x in y or y in x:
        return True
    words = lambda s: {w for w in s.split() if len(w) >= 4 and w not in _STOP}
    return bool(words(x) & words(y))


def same_name(a: str | None, b: str | None) -> bool:
    return same_speaker(a, b)


def _role_only(label: str | None) -> str | None:
    """'Mme la rapporteure' -> 'rapporteure': a label that names a role and no one (None otherwise)."""
    words = [w for w in _norm(label).split() if w not in _HONORIFIC]
    return " ".join(words) if words and all(w in _STOP for w in words) else None


def speaker_aliases(labels: list[str]) -> dict[str, str]:
    """Role-only labels the source makes one person: 'Mme la rapporteure' is 'Laurence Vanceunebrock,
    rapporteure' when she is the only speaker in the source given that role. Folded role -> name."""
    names_by_role: dict[str, set] = defaultdict(set)
    for label in labels:
        if not label or "," not in label:
            continue
        name, role = label.split(",", 1)
        role_key = _role_only(role)
        if role_key and not _role_only(name):
            names_by_role[role_key].add(name.strip())
    aliases = {}
    for role, names in names_by_role.items():   # one person, however spelt ("Mme X" and "X")
        ordered = sorted(names, key=len, reverse=True)
        if all(same_speaker(ordered[0], other) for other in ordered[1:]):
            aliases[role] = ordered[0]
    return aliases


def canonical_speaker(label: str | None, aliases: dict[str, str]) -> str | None:
    role = _role_only(label)
    return aliases.get(role, label) if role else label


def _quiet_intermediary(a: str | None, b: str | None, site: list[str]) -> bool:
    """An intermediary difference that means nothing: empty against the site or publisher that hosts the
    record, or two spellings of it ('youtube.com' vs the channel's name)."""
    x, y = _norm(a), _norm(b)
    hosts = {_norm(s) for s in site if s}
    hosts |= {h.replace(" ", "") for h in hosts}
    def is_site(v):
        return v in hosts or v.replace(" ", "") in hosts or v in ("youtube com", "youtube")
    return (not x and is_site(y)) or (not y and is_site(x)) or (is_site(x) and is_site(y))


def stances_clash(a: str, b: str) -> bool:
    return {STANCE_POLE.get(a), STANCE_POLE.get(b)} == {"+", "-"}


# --------------------------------------------------------------------------- v4: one voice named two ways

_WEB = re.compile(r"^(?:https?://)?(?:www\.)?([^\s/]+?)\.(?:com|org|net|edu|gov|info|biz|co\.uk|org\.uk|ac\.uk|"
                  r"com\.au|org\.au|org\.nz|co\.nz|nz|ca|uk|au|ie|eu|io|us)/?$", re.IGNORECASE)
# Words around a person's name that are not the name ("Biff F. Palmer, MD"; "Anthony Venn-Brown OAM").
_POSTNOMINALS = {"md", "phd", "dr", "prof", "oam", "am", "ao", "obe", "mbe", "cbe", "mba", "ma", "msc", "ms", "lcsw",
                 "lmft", "lpc", "psyd", "rn", "jr", "sr", "ii", "iii", "rev", "revd"}
QUOTING_MODES = ("direct_quote", "reported_speech", "paraphrase_attributed")   # someone else's words


def _web_name(label: str | None) -> str | None:
    """'forgivenmuchministries.org' -> 'forgivenmuchministries': a web address standing for a name."""
    m = _WEB.match((label or "").strip())
    return m.group(1) if m else None


def squeezed(label: str | None) -> str:
    """The letters and digits of a name, a web address's ending set aside."""
    return re.sub(r"[\W_]", "", _norm(_web_name(label) or label))


def _run_together(label: str | None) -> bool:
    return bool(_web_name(label)) or len(_norm(label).split()) == 1


def spelled_alike(a: str | None, b: str | None) -> str | None:
    """v4 rule ``spelling``: two labels that are one name written two ways; returns the label to keep.

    The same letters once case, accents, spaces, punctuation and a web address's ending are set aside, at
    least six of them, and one of the two run together (one word, or a web address), so two names that
    only share letters ("Anna Bel", "Ann Abel") never match. The label kept is the one written as a name:
    not a web address, more words; the first on a tie.
    """
    x, y = squeezed(a), squeezed(b)
    if len(x) < 6 or x != y or _norm(a) == _norm(b) or not (_run_together(a) or _run_together(b)):
        return None
    score = lambda s: (not _web_name(s), len(_norm(s).split()))
    return b if score(b) > score(a) else a


def _person_words(name: str) -> list[str]:
    return [w for w in _norm(name).split() if w not in _POSTNOMINALS and w not in _HONORIFIC]


def same_person(a: str, b: str) -> bool:
    """'Biff F. Palmer MD' and 'Biff F. Palmer'; 'Palmer' and 'Biff F. Palmer'; 'B. Palmer' and 'Biff Palmer'."""
    x, y = _person_words(a), _person_words(b)
    if not x or not y:
        return False
    if x == y:
        return True
    if x[-1] != y[-1] or len(x[-1]) < 3:      # the surname
        return False
    return len(x) == 1 or len(y) == 1 or x[0][0] == y[0][0]


@dataclass
class Voice:
    """What names a source's own voice: its recorded authors, and its publisher and site."""
    authors: list[str] = field(default_factory=list)
    documents: list[str] = field(default_factory=list)   # publisher, web host, the host's first label
    registry: dict = field(default_factory=dict)

    def names_author(self, label: str | None) -> bool:
        from .authors import split_names
        if not self.authors or not label or self.names_document(label):
            return False
        return any(same_person(part, author) for part in split_names(label) for author in self.authors)

    def names_an_author_in(self, quote: str) -> bool:
        """The quote names one of the authors (their surname as a word): words about the author, such as the
        publisher's line on who wrote the piece."""
        words = set(_norm(quote).split())
        return any((w := _person_words(author)) and len(w[-1]) >= 3 and w[-1] in words for author in self.authors)

    def names_document(self, label: str | None) -> bool:
        if not label:
            return False
        for doc in self.documents:
            if _norm(label) == _norm(doc) or (len(squeezed(label)) >= 3 and squeezed(label) == squeezed(doc)):
                return True
            if self.registry and _entity_of(label, self.registry) and _entity_of(label, self.registry) == _entity_of(doc, self.registry):
                return True
        return False


def source_voice(conn: sqlite3.Connection, source_id: str, registry: dict | None = None) -> Voice:
    from .authors import split_names
    row = conn.execute("SELECT author, publisher, url FROM source WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        return Voice(registry=registry or {})
    host = re.sub(r"^www\.", "", re.sub(r"^https?://([^/]+).*$", r"\1", row["url"] or ""))
    authors = [n for part in (row["author"] or "").split(";") for n in split_names(part)
               if not part.strip().startswith("and ")]
    documents = [x for x in (row["publisher"], host, host.split(".")[0] if host else None) if x]
    return Voice(authors=authors, documents=documents, registry=registry or {})


def own_voice(a: dict, b: dict, voice: Voice | None) -> str | None:
    """v4 rule ``own_voice``: the source's own words, credited by one reader to its recorded author and by the
    other to its publisher or site; returns the author's label (the one to keep), or None."""
    if voice is None or not voice.authors:
        return None
    if a.get("attribution_mode") in QUOTING_MODES or b.get("attribution_mode") in QUOTING_MODES:
        return None
    if (a.get("quoted_party") or "").strip() or (b.get("quoted_party") or "").strip():
        return None
    if voice.names_an_author_in(a.get("quote") or ""):   # words about the author (a bio line): not settled
        return None
    for author, publisher in ((a, b), (b, a)):
        if voice.names_author(author["speaker"]) and voice.names_document(publisher["speaker"]):
            return author["speaker"]
    return None


WHY = {"spelling": "one name written two ways (the same letters once case, spaces, punctuation and a web "
                   "address's ending are set aside), kept as written with spaces.",
       "own_voice": "the source's own words, credited by one reader to its recorded author and by the other to "
                    "its publisher or site (neither gives them as a quote), kept with the author."}


def one_voice(a: dict, b: dict, voice: Voice | None = None) -> tuple[str, str] | None:
    """v4: two different speaker labels that name one voice: (rule, label to keep), or None."""
    kept = spelled_alike(a["speaker"], b["speaker"])
    if kept is not None:
        return "spelling", kept
    kept = own_voice(a, b, voice)
    if kept is not None:
        return "own_voice", kept
    return None


# --------------------------------------------------------------------------- what to compare

def _readings_query(models: list[str] | None) -> tuple[str, list]:
    where = f" AND r.model IN ({','.join('?' for _ in models)})" if models else ""
    return ("""SELECT * FROM run r WHERE role = 'reading' AND outcome = 'succeeded'
           AND json_extract(inputs, '$.source_id') = ?
           AND NOT EXISTS (SELECT 1 FROM decision d WHERE d.target_table = 'run' AND d.target_id = r.id
                           AND d.action = 'supersede')
           AND NOT EXISTS (SELECT 1 FROM run later WHERE later.role = 'reading' AND later.outcome = 'succeeded'
                           AND later.model = r.model AND later.started_at > r.started_at
                           AND json_extract(later.inputs, '$.source_id') = json_extract(r.inputs, '$.source_id'))"""
            + where + " ORDER BY model", list(models or []))


def current_readings(conn: sqlite3.Connection, source_id: str, models: list[str] | None = None) -> list[sqlite3.Row]:
    """The latest succeeded, not superseded reading run of each model (of ``models``, if given)."""
    sql, extra = _readings_query(models)
    return conn.execute(sql, [source_id, *extra]).fetchall()


def _effective_last(conn: sqlite3.Connection, table: str, record_id: str, *, skip_audits: bool = False):
    """The latest decision on a record that still stands (undone decisions and the undos are skipped)."""
    reverted = set()
    for d in conn.execute("SELECT * FROM decision WHERE target_table = ? AND target_id = ? ORDER BY seq DESC",
                          (table, record_id)):
        if d["action"] == "undo":
            reverted.add(d["reverts_decision_id"])
            continue
        if d["id"] in reverted or (skip_audits and d["action"] == "audit"):
            continue
        return d
    return None


def _last_reconcile_decision(conn: sqlite3.Connection, table: str, record_id: str):
    last = _effective_last(conn, table, record_id)
    if last and last["actor_id"].startswith(ACTOR_PREFIX) and last["action"] in ("merge", "dispute"):
        return last
    return None


def settled(conn: sqlite3.Connection, table: str, record_id: str) -> bool:
    """A reviewer or the researcher has ruled on this record: reconciliation must not change its state."""
    last = _effective_last(conn, table, record_id, skip_audits=True)
    return bool(last) and last["action"] != "propose" and not last["actor_id"].startswith(ACTOR_PREFIX)


def frozen(conn: sqlite3.Connection, table: str, record_id: str) -> bool:
    """Ruled on (by a reviewer, the researcher or a rule), or folded by an earlier reconciliation into a
    record that was: reconciliation leaves it as it is, with the assessment it had (v3)."""
    if settled(conn, table, record_id):
        return True
    last = _last_reconcile_decision(conn, table, record_id)
    if last and last["action"] == "merge":
        target = json.loads(last["new_state"] or "{}").get("merged_into")
        return bool(target) and settled(conn, table, target)
    return False


def _set_claims(conn: sqlite3.Connection, usage_id: str, state: str) -> None:
    conn.execute("UPDATE claim SET review_state = ? WHERE id IN (SELECT claim_id FROM claim_usage WHERE usage_id = ?)",
                 (state, usage_id))


def _restore(conn: sqlite3.Connection, table: str, ids: list[str]) -> None:
    """Undo states an earlier reconciliation set on these records (researcher decisions stay)."""
    for record_id in ids:
        last = _last_reconcile_decision(conn, table, record_id)
        if last:
            before = json.loads(last["previous_state"] or "{}").get("review_state", "proposed")
            conn.execute(f"UPDATE {table} SET review_state = ? WHERE id = ?", (before, record_id))
            if table == "usage":  # its claims followed it
                _set_claims(conn, record_id, before)


def _run_records(conn: sqlite3.Connection, run_id: str) -> tuple[list[str], list[str]]:
    usages = [r[0] for r in conn.execute("SELECT id FROM usage WHERE run_id = ?", (run_id,))]
    relations = [r[0] for r in conn.execute(
        "SELECT DISTINCT ru.relation_id FROM relation_usage ru JOIN usage u ON u.id = ru.usage_id WHERE u.run_id = ?",
        (run_id,))]
    return usages, relations


def _release_others(conn: sqlite3.Connection, source_id: str, compared: set[str], run_id: str) -> int:
    """Records of reading runs not compared now, changed by an earlier reconciliation: undo that change."""
    undone = 0
    for other in conn.execute("""SELECT r.id, EXISTS (SELECT 1 FROM decision d WHERE d.target_table = 'run'
                                        AND d.target_id = r.id AND d.action = 'supersede') AS superseded
                                 FROM run r WHERE role = 'reading' AND json_extract(inputs, '$.source_id') = ?""",
                              (source_id,)).fetchall():
        if other["id"] in compared:
            continue
        state = "superseded" if other["superseded"] else "proposed"
        usages, relations = _run_records(conn, other["id"])
        for table, ids in (("usage", usages), ("relation", relations)):
            for record_id in ids:
                last = _last_reconcile_decision(conn, table, record_id)
                if not last:
                    continue
                current = conn.execute(f"SELECT review_state FROM {table} WHERE id = ?", (record_id,)).fetchone()[0]
                conn.execute(f"UPDATE {table} SET review_state = ? WHERE id = ?", (state, record_id))
                if table == "usage":
                    _set_claims(conn, record_id, state)
                record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="undo",
                                target_table=table, target_id=record_id, reverts_decision_id=last["id"],
                                reason=f"This record's run ({other['id']}) is not one of the readings compared now"
                                       f"{' (it was superseded)' if other['superseded'] else ''}; the earlier "
                                       f"'{last['action']}' is undone.",
                                previous_state={"review_state": current}, new_state={"review_state": state})
                undone += 1
    return undone


def _statements(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT * FROM usage WHERE run_id = ? AND entity_id IS NULL AND evidence_state <> 'unlocated'
           AND review_state NOT IN ('rejected', 'superseded', 'disputed')""", (run_id,))]


def _relations(conn: sqlite3.Connection, run_id: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        """SELECT DISTINCT rel.* FROM relation rel JOIN relation_usage ru ON ru.relation_id = rel.id
           JOIN usage u ON u.id = ru.usage_id WHERE u.run_id = ?
           AND rel.review_state NOT IN ('rejected', 'superseded', 'disputed')""", (run_id,))]


def _overlap(a: dict, b: dict) -> float:
    if a["passage_id"] != b["passage_id"]:
        return 0.0
    shared = min(a["char_end"], b["char_end"]) - max(a["char_start"], b["char_start"])
    shortest = min(a["char_end"] - a["char_start"], b["char_end"] - b["char_start"])
    return shared / shortest if shared > 0 and shortest > 0 else 0.0


def pair_statements(first: list[dict], second: list[dict]) -> tuple[list[tuple[dict, dict]], list[dict], list[dict]]:
    """Greedy one-to-one pairing by overlap. Returns (pairs, only_first, only_second)."""
    candidates = sorted(((_overlap(a, b), i, j) for i, a in enumerate(first) for j, b in enumerate(second)),
                        reverse=True)
    used_a, used_b, pairs = set(), set(), []
    for score, i, j in candidates:
        if score < MIN_OVERLAP:
            break
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        pairs.append((first[i], second[j]))
    return (pairs, [a for i, a in enumerate(first) if i not in used_a],
            [b for j, b in enumerate(second) if j not in used_b])


def compare(a: dict, b: dict, *, aliases: dict | None = None, site: list[str] = (),
            registry: dict | None = None, voice: Voice | None = None) -> tuple[bool, dict]:
    """(material disagreement?, differences). ``compare_readings`` also says which v4 rule, if any, agreed."""
    clash, differences, _ = compare_readings(a, b, aliases=aliases, site=site, registry=registry, voice=voice)
    return clash, differences


def compare_readings(a: dict, b: dict, *, aliases: dict | None = None, site: list[str] = (),
                     registry: dict | None = None, voice: Voice | None = None) -> tuple[bool, dict, tuple | None]:
    """(material disagreement?, differences, (v4 rule, speaker label to keep) or None).

    v3: speakers are compared after role-only labels are resolved to the one person the source gives
    that role (``aliases``) and through the entity registry (two names of one entity are one speaker);
    an intermediary difference against the hosting site is not recorded.
    v4: two labels that are one name spelt two ways, or the author and the publisher of the source's own
    words (``one_voice``), are one speaker too.
    """
    aliases = aliases or {}
    differences = {}
    for name in ("speaker", "quoted_party", "intermediary", "attribution_mode", "stance"):
        if _norm(a.get(name)) != _norm(b.get(name)):
            if name == "intermediary" and _quiet_intermediary(a.get(name), b.get(name), site):
                continue
            differences[name] = [a.get(name), b.get(name)]
    x, y = canonical_speaker(a["speaker"], aliases), canonical_speaker(b["speaker"], aliases)
    one_entity = bool(registry) and _entity_of(x, registry) is not None and _entity_of(x, registry) == _entity_of(y, registry)
    same = same_speaker(x, y) or one_entity
    settled = None if same else one_voice(a, b, voice)
    clash = not (same or settled) or stances_clash(a["stance"], b["stance"])
    return clash, differences, (None if clash else settled)


def _evidence_quote(conn: sqlite3.Connection, relation_id: str) -> str | None:
    """The quote a relation rests on (its first evidence usage)."""
    row = conn.execute("""SELECT u.quote FROM relation_usage ru JOIN usage u ON u.id = ru.usage_id
                          WHERE ru.relation_id = ? ORDER BY u.char_start LIMIT 1""", (relation_id,)).fetchone()
    return row[0] if row else None


def _entity_of(label: str | None, registry: dict) -> str | None:
    """The registry entity a speaker label names (the part before any role), if any."""
    from .rules import bare
    name = (label or "").split(",")[0]
    return registry.get(" ".join(bare(name)))


# --------------------------------------------------------------------------- reconcile one source

def reconcile_source(conn: sqlite3.Connection, source_id: str, *, primary_model: str, run_id: str,
                     models: list[str] | None = None) -> Counter:
    """Compare the current readings of one source by ``models`` (default: every model; caller commits)."""
    runs = current_readings(conn, source_id, models)
    counts: Counter = Counter()
    undone = _release_others(conn, source_id, {r["id"] for r in runs}, run_id)
    if undone:
        counts["undone"] += undone
    ruled: set[str] = set()   # records ruled on since: kept as they are, with their assessment
    for r in runs:
        usages, relations = _run_records(conn, r["id"])
        ruled |= {x for x in usages if frozen(conn, "usage", x)} | {x for x in relations if frozen(conn, "relation", x)}
    stale = [row[0] for row in conn.execute("SELECT id, target_id FROM assessment WHERE source_id = ? AND current = 1",
                                            (source_id,)) if row[1] not in ruled]
    conn.executemany("UPDATE assessment SET current = 0 WHERE id = ?", [(x,) for x in stale])
    if ruled:
        counts["kept_ruled"] += len(ruled)
    if not runs:
        return counts
    for r in runs:  # restore first, then read the records' states
        usages, relations = _run_records(conn, r["id"])
        _restore(conn, "usage", [x for x in usages if x not in ruled])
        _restore(conn, "relation", [x for x in relations if x not in ruled])
    readers = [{"model": r["model"], "run_id": r["id"], "prompt": r["prompt_version"],
                "read_at": r["finished_at"] or r["started_at"]} for r in runs]
    runs = sorted(runs, key=lambda r: r["model"] != primary_model)       # primary first
    statements = {r["id"]: [u for u in _statements(conn, r["id"]) if u["id"] not in ruled] for r in runs}
    relations = {r["id"]: [x for x in _relations(conn, r["id"]) if x["id"] not in ruled] for r in runs}
    model_of = {r["id"]: r["model"] for r in runs}
    now = utc_now()
    from .rules import _registry, _document_names
    aliases = speaker_aliases([u["speaker"] for rows in statements.values() for u in rows])
    site = _document_names(conn, source_id)
    registry = _registry(conn)
    voice = source_voice(conn, source_id, registry)

    def assess(table, record, confidence, *, counterpart=None, differences=None, proposed_by):
        conn.execute(
            "INSERT INTO assessment(id, run_id, source_id, target_table, target_id, counterpart_id, confidence,"
            " readers, proposed_by, differences, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (f"asm_{uuid.uuid4().hex[:20]}", run_id, source_id, table, record["id"], counterpart and counterpart["id"],
             confidence, canonical_json(readers), canonical_json(sorted(proposed_by)),
             canonical_json(differences) if differences else None, now))
        counts[f"{table}:{confidence}"] += 1

    def set_state(table, record, state, action, reason, *, verdict="not_audited", new_state=None, quote=None):
        if settled(conn, table, record["id"]):   # a review or researcher decision stands
            counts["kept_reviewed"] += 1
            return
        conn.execute(f"UPDATE {table} SET review_state = ? WHERE id = ?", (state, record["id"]))
        if table == "usage":  # a claim stands or falls with its usage
            _set_claims(conn, record["id"], state)
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action=action,
                        target_table=table, target_id=record["id"], reason=reason, quote=quote or record.get("quote"),
                        audit_verdict=verdict, previous_state={"review_state": record["review_state"]},
                        new_state={"review_state": state, **(new_state or {})})

    def edit(table, record, values, reason, rule):
        """v4: give the kept record the label or type both readers' words support ('edit', undoable)."""
        if settled(conn, table, record["id"]):
            return
        before = {k: record[k] for k in values}
        conn.execute(f"UPDATE {table} SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?",
                     [*values.values(), record["id"]])
        record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="edit",
                        target_table=table, target_id=record["id"], reason=f"[{rule}] {reason}",
                        quote=record.get("quote") or _evidence_quote(conn, record["id"]), previous_state=before,
                        new_state={**values, "rule": rule})
        record.update(values)
        counts[f"v4:{table}:edit:{rule}"] += 1

    if len(runs) == 1:
        only = runs[0]
        for u in statements[only["id"]]:
            assess("usage", u, "single_reading", proposed_by=[only["model"]])
        for x in relations[only["id"]]:
            assess("relation", x, "single_reading", proposed_by=[only["model"]])
        return counts

    if len(runs) > 2:
        raise ValueError(f"{source_id}: {len(runs)} models' readings; name the two to compare (models=…)")
    first, second = runs[0], runs[1]
    pairs, only_first, only_second = pair_statements(statements[first["id"]], statements[second["id"]])
    both = [first["model"], second["model"]]
    for a, b in pairs:
        clash, differences, settled_by = compare_readings(a, b, aliases=aliases, site=site, registry=registry,
                                                          voice=voice)
        if clash:
            for record, other in ((a, b), (b, a)):
                assess("usage", record, "readers_disagree", counterpart=other, differences=differences,
                       proposed_by=both)
                set_state("usage", record, "disputed", "dispute",
                          f"The two readers disagree on {', '.join(differences) or 'this statement'}: "
                          + "; ".join(f"{k}: {v[0]!r} vs {v[1]!r}" for k, v in differences.items()),
                          verdict="fail", new_state={"counterpart": other["id"]})
        else:
            assess("usage", a, "two_readers_agree", counterpart=b, differences=differences, proposed_by=both)
            assess("usage", b, "two_readers_agree", counterpart=a, differences=differences, proposed_by=both)
            rule, keep = settled_by or (None, None)
            why = ""
            if rule:
                text = (f"The readers name one voice two ways ({a['speaker']!r} / {b['speaker']!r}): {WHY[rule]} "
                        f"The agreed record says {keep!r}.")
                why = f"[{rule}] {text} "
                counts[f"v4:usage:agree:{rule}"] += 1
                if keep != a["speaker"]:
                    edit("usage", a, {"speaker": keep}, text, rule)
            record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action="audit",
                            target_table="usage", target_id=a["id"], quote=a["quote"], audit_verdict="pass",
                            reason=why + f"Both readers ({', '.join(both)}) recorded this statement with the same "
                                         f"speaker and no opposite stance.")
            set_state("usage", b, "superseded", "merge", why + f"Same statement as {a['id']} from the other "
                                                               "reader; folded into it so it is counted once.",
                      verdict="pass", new_state={"merged_into": a["id"], **({"rule": rule} if rule else {})})
    for rows, run in ((only_first, first), (only_second, second)):
        for u in rows:
            assess("usage", u, "one_reader", proposed_by=[run["model"]])

    # relations: subject, type, object
    left, right = relations[first["id"]], relations[second["id"]]
    matched_right = set()
    for x in left:
        named = [y for y in right if y["id"] not in matched_right and same_name(x["subject_label"], y["subject_label"])
                 and same_name(x["object_label"], y["object_label"])]
        # v4: the other reader's copy with the same type first, then one with a broader or narrower type
        partner = (next((y for y in named if y["type"] == x["type"]), None)
                   or next((y for y in named if broader_type(x["type"], y["type"])), None)
                   or (named[0] if named else None))
        if partner is None:
            assess("relation", x, "one_reader", proposed_by=[first["model"]])
            continue
        matched_right.add(partner["id"])
        wide = broader_type(x["type"], partner["type"])
        if partner["type"] == x["type"]:
            assess("relation", x, "two_readers_agree", counterpart=partner, proposed_by=both)
            assess("relation", partner, "two_readers_agree", counterpart=x, proposed_by=both)
            set_state("relation", partner, "superseded", "merge", f"Same relation as {x['id']} from the other "
                                                                  "reader; folded into it.",
                      verdict="pass", new_state={"merged_into": x["id"]})
        elif wide:
            given = [x["type"], partner["type"]]
            narrow = given[0] if given[1] == wide else given[1]
            why = (f"The readers give the same two names as {given[0]} and {given[1]}: {narrow} is a form of "
                   f"{wide}, so both state {wide}, and the agreed record says {wide}; the narrower type stays in "
                   f"the differences and in the folded copy.")
            assess("relation", x, "two_readers_agree", counterpart=partner, differences={"type": given},
                   proposed_by=both)
            assess("relation", partner, "two_readers_agree", counterpart=x, differences={"type": given},
                   proposed_by=both)
            counts["v4:relation:agree:broader_type"] += 1
            if x["type"] != wide:
                edit("relation", x, {"type": wide}, why, "broader_type")
            set_state("relation", partner, "superseded", "merge",
                      f"[broader_type] {why} Same relation as {x['id']} from the other reader; folded into it.",
                      verdict="pass", new_state={"merged_into": x["id"], "rule": "broader_type", "types": given},
                      quote=_evidence_quote(conn, partner["id"]))
        else:
            differences = {"type": [x["type"], partner["type"]]}
            for record, other in ((x, partner), (partner, x)):
                assess("relation", record, "readers_disagree", counterpart=other, differences=differences,
                       proposed_by=both)
                set_state("relation", record, "disputed", "dispute",
                          f"The two readers give different relation types: {x['type']} vs {partner['type']}.",
                          verdict="fail", new_state={"counterpart": other["id"]})
    for y in right:
        if y["id"] not in matched_right:
            assess("relation", y, "one_reader", proposed_by=[second["model"]])
    return counts


def reconcile(conn: sqlite3.Connection, source_ids: list[str], *, primary_model: str,
              models: list[str] | None = None) -> dict:
    run_id = f"run_{uuid.uuid4().hex}"
    totals: Counter = Counter()
    with conn:
        conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                     (run_id, canonical_json({"job": "reconcile", "rule": RULE, "primary_model": primary_model,
                                              "models": models, "sources": len(source_ids)}), utc_now()))
        for sid in source_ids:
            totals += reconcile_source(conn, sid, primary_model=primary_model, run_id=run_id, models=models)
        conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ? WHERE id = ?", (utc_now(), run_id))
    return {"run_id": run_id, "sources": len(source_ids), "counts": dict(sorted(totals.items()))}


# --------------------------------------------------------------------------- difficulties

def difficulties(conn: sqlite3.Connection, source_ids: list[str] | None = None, *, examples: int = 40) -> dict:
    """What the readers found hard: disagreements by field, single-reader records, failed or cut-off runs."""
    where, args = "", []
    if source_ids:
        where = f" AND a.source_id IN ({','.join('?' for _ in source_ids)})"
        args = list(source_ids)
    rows = conn.execute(f"""SELECT a.*, COALESCE(u.quote, r.subject_label || ' ' || r.type || ' ' || r.object_label) AS what,
                                   s.url FROM assessment a
                            LEFT JOIN usage u ON a.target_table = 'usage' AND u.id = a.target_id
                            LEFT JOIN relation r ON a.target_table = 'relation' AND r.id = a.target_id
                            JOIN source s ON s.id = a.source_id
                            WHERE a.current = 1{where}""", args).fetchall()
    confidence = Counter((r["target_table"], r["confidence"]) for r in rows)
    fields: Counter = Counter()
    by_field: dict[str, list] = defaultdict(list)
    seen_pairs = set()
    for r in rows:
        if r["confidence"] != "readers_disagree":
            continue
        pair = tuple(sorted([r["target_id"], r["counterpart_id"] or ""]))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        diffs = json.loads(r["differences"] or "{}")
        material = [f for f in ("speaker", "stance", "type") if f in diffs]
        for f in material or list(diffs):
            fields[f] += 1
            if len(by_field[f]) < examples:
                by_field[f].append({"url": r["url"], "quote": (r["what"] or "")[:160], "values": diffs.get(f)})
    one_reader = Counter()
    for r in rows:
        if r["confidence"] == "one_reader":
            one_reader[(r["target_table"], json.loads(r["proposed_by"])[0])] += 1
    sid_filter = f" AND json_extract(inputs, '$.source_id') IN ({','.join('?' for _ in source_ids)})" if source_ids else ""
    runs = conn.execute(f"""SELECT model, outcome, COUNT(*) n,
                                   SUM(COALESCE(json_extract(inputs, '$.counts.unlocated'), 0)) unlocated,
                                   SUM(COALESCE(json_extract(inputs, '$.counts.salvaged_sections'), 0)) salvaged,
                                   SUM(COALESCE(json_extract(inputs, '$.gap_calls'), 0)) gap_calls
                            FROM run WHERE role = 'reading'{sid_filter} GROUP BY model, outcome""",
                        source_ids or []).fetchall()
    corrections = conn.execute(
        "SELECT target_table, COUNT(*) n, MIN(created_at) first, MAX(created_at) last FROM decision"
        " WHERE action = 'undo' AND actor_id LIKE ? GROUP BY target_table", (ACTOR_PREFIX + "%",)).fetchall()
    reviews = conn.execute(
        f"""SELECT d.actor_kind, d.actor_id, d.action, d.audit_verdict, COUNT(*) n FROM decision d
            JOIN run ru ON ru.id = d.run_id WHERE ru.role = 'audit' AND json_extract(ru.inputs, '$.job') = 'review'
            AND d.action <> 'undo' AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id)
            GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3""").fetchall()
    rule_rows = conn.execute(
        """SELECT json_extract(d.new_state, '$.rule') AS rule, d.action, COUNT(*) n, MIN(d.reason) example
           FROM decision d WHERE d.actor_id LIKE 'rule:relations/%' AND d.action IN ('reject', 'edit', 'confirm')
           AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id)
           GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
    agreed_rows = conn.execute(   # v4: readings the comparison found to say one thing, by rule
        """SELECT json_extract(d.new_state, '$.rule') AS rule, d.target_table, d.action,
                  COUNT(DISTINCT d.target_id) n, MIN(d.reason) example
           FROM decision d WHERE d.actor_id LIKE ? AND d.action IN ('merge', 'edit')
           AND json_extract(d.new_state, '$.rule') IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM decision u WHERE u.reverts_decision_id = d.id)
           GROUP BY 1, 2, 3 ORDER BY 1, 2, 3""", (ACTOR_PREFIX + "%",)).fetchall()
    held = sum(1 for r in rows if r["target_table"] == "relation" and r["confidence"] in ("one_reader", "single_reading")
               and conn.execute("SELECT review_state FROM relation WHERE id = ?", (r["target_id"],)).fetchone()[0] == "proposed")
    return {"confidence": {f"{t}:{c}": n for (t, c), n in sorted(confidence.items())},
            "corrections": [dict(r) for r in corrections],
            "reviews": [dict(r) for r in reviews],
            "rules": [dict(r) for r in rule_rows],
            "agreed_by_rule": [dict(r) for r in agreed_rows],
            "held_relations": held,
            "disagreements_by_field": dict(fields.most_common()),
            "examples": {k: v for k, v in by_field.items()},
            "one_reader": {f"{t}:{m}": n for (t, m), n in sorted(one_reader.items())},
            "runs": [dict(r) for r in runs]}


def difficulties_markdown(report: dict) -> str:
    conf = report["confidence"]
    statements = {k.split(":")[1]: v for k, v in conf.items() if k.startswith("usage:")}
    total = sum(statements.values()) or 1
    lines = ["# What the readers found hard", "",
             "Generated by `python -m archive reconcile --report`. Each statement and relation the models",
             "proposed has an assessment: which models read the source, which proposed the record, and",
             "whether they agreed. Disagreements are disputed and wait for review; they are not published",
             "as findings.", "", "## How sure we are (statements)", "",
             "| Confidence | Statements | Share |", "|---|---:|---:|"]
    for name in ("two_readers_agree", "one_reader", "readers_disagree", "single_reading"):
        if name in statements:
            lines.append(f"| {name.replace('_', ' ')} | {statements[name]} | {statements[name] / total:.0%} |")
    rel = {k.split(":")[1]: v for k, v in conf.items() if k.startswith("relation:")}
    if rel:
        lines += ["", "Relations: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in rel.items())]
    lines += ["", "## Where the readers disagreed", ""]
    for field, n in report["disagreements_by_field"].items():
        lines += [f"### {field} ({n})", ""]
        for ex in report["examples"].get(field, [])[:12]:
            a, b = ex["values"] or ["", ""]
            lines.append(f"- “{ex['quote']}” — {a!r} vs {b!r} ({ex['url'][:70]})")
        lines.append("")
    lines += ["## Found by one reader only", ""]
    lines += [f"- {k.replace(':', ' by ')}: {v}" for k, v in report["one_reader"].items()]
    if report.get("corrections"):
        lines += ["", "## Corrections to earlier reconciliations", "",
                  "Changes an earlier reconciliation made to records it should not have compared, undone",
                  "with a recorded 'undo' decision each:", ""]
        lines += [f"- {c['target_table']}: {c['n']} ({c['first'][:10]}–{c['last'][:10]})" for c in report["corrections"]]
    if report.get("rules"):
        lines += ["", "## Relations decided by rule", "",
                  "Software rules on the readers' relations (archive/rules.py), each a recorded decision with",
                  "its reason; `review undo --run` reverses a run:", "",
                  "| Rule | Action | Relations | Example |", "|---|---|---:|---|"]
        lines += [f"| {r['rule']} | {r['action']} | {r['n']} | {r['example'][:110].replace('|', '/')} |"
                  for r in report["rules"]]
    if report.get("agreed_by_rule"):
        lines += ["", "## Readings found to agree by rule (reconcile v4)", "",
                  "Two readings that differ only in how a voice is written (spelling), in naming the source's",
                  "author or its publisher for its own words (own_voice), or in a narrower against a broader",
                  "relation type (broader_type). The copy is folded (merge); where the kept record took the other",
                  "reader's label or the broader type, an edit records the old value:", "",
                  "| Rule | Records | Action | Count | Example |", "|---|---|---|---:|---|"]
        lines += [f"| {r['rule']} | {r['target_table']} | {r['action']} | {r['n']} | "
                  f"{(r['example'] or '')[:110].replace('|', '/')} |" for r in report["agreed_by_rule"]]
    lines += ["", "## Review", "",
              f"Relations held from publication (one reader only, not yet reviewed): {report.get('held_relations', 0)}", ""]
    if report.get("reviews"):
        lines += ["Rulings on the review queue (each a recorded decision; `review undo` reverses a run):", "",
                  "| Reviewer | Action | Verdict | Records |", "|---|---|---|---:|"]
        lines += [f"| {r['actor_id']} | {r['action']} | {r['audit_verdict']} | {r['n']} |" for r in report["reviews"]]
    else:
        lines.append("No rulings on the review queue yet.")
    lines += ["", "## Reading runs", "", "| Model | Outcome | Runs | Unlocated quotes | Cut-off sections kept | Gap passes |",
              "|---|---|---:|---:|---:|---:|"]
    for r in report["runs"]:
        lines.append(f"| {r['model']} | {r['outcome']} | {r['n']} | {r['unlocated']} | {r['salvaged']} | {r['gap_calls']} |")
    return "\n".join(lines) + "\n"
