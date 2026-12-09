"""Pages of the researcher interface (S7 step 2), rendered on the server for ``python -m archive serve``.

Plain HTML, one stylesheet and one small script (``archive/static/``); no build step, no framework. Every
answer and every undo goes through ``archive/researcher.py`` and is a decision in the researcher's name.

- Screen (a): the weekly sample (``data/review/keys/researcher-week-NN.json``) and the "for the
  researcher" packets (``data/review/researcher/``). Blind until answered: an item shows the source, the
  quoted words in their context and the reading, never the models, the agreement, a rule or the record's
  state; a packet keeps the reviewer's note folded away. Once answered, the item shows what the answer did
  and links the record.
- Screen (b): a record page (source, passage, statement, relation, definition, tag) with the decision
  history and an undo button on every decision that can be set back.
- Pages to settle (``/transcription``): the pages of vision copies left untranscribed because no copy of
  them was right (rule transcribe-pages/v2), each beside its scan with every copy the archive has; he takes a
  copy or types the page, and the source waits to be read again (the list under them).

Nothing a model, a reviewer or a rule decided is shown as checked by the researcher: "checked by you" is
said only of a record whose standing ruling is his.
"""
from __future__ import annotations

import html
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import quote as urlquote

from . import paths, researcher, transcribe
from .depot import Depot
from .read import ATTRIBUTIONS, STANCES
from .relationship_vocabulary import RELATIONSHIP_TYPES
from .urls import host_of

STANCE_WORDS = {"endorses": "in favour of change efforts", "criticizes": "against change efforts",
                "denies": "denies something about change efforts", "minimizes": "plays down harm",
                "acknowledges": "acknowledges", "reports": "reports neutrally", "describes": "describes neutrally",
                "mixed": "mixed", "unclear": "unclear", "unknown": "not given", "not_applicable": "no position"}
ATTRIBUTION_WORDS = {"direct_quote": "direct quote", "reported_speech": "reported speech",
                     "paraphrase_attributed": "attributed paraphrase", "editorial_narration": "the text's own narration",
                     "source_claim_without_named_speaker": "no named speaker", "unknown": "attribution not given"}
BAN_WORDS = {"supports": "supports a ban", "opposes": "opposes a ban", "none": "no position on a ban"}
VERDICT_WORDS = {"agree": "Agree", "disagree": "Disagree", "correct": "Correct", "a": "A is right", "b": "B is right",
                 "both": "Both right", "neither": "Neither"}
ACTION_WORDS = {"confirm": "confirmed", "edit": "corrected", "reject": "rejected", "dispute": "disputed",
                "merge": "folded into the other copy", "audit": "answer recorded", "undo": "undone",
                "attach": "file attached", "propose": "proposed", "supersede": "superseded"}
TABLE_WORDS = {"usage": "Statement", "relation": "Relation", "definition": "Definition", "tag": "Tag",
               "asset": "Excerpt", "source": "Source", "source_version": "File", "passage": "Passage"}
KIND_TABLE = {"statement": "usage", "relation": "relation", "definition": "definition"}
CONTEXT = 380
CURRENT = ' aria-current="page"'


def e(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def flat(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def words(table: str, name: str, value) -> str:
    table_words = {"stance": STANCE_WORDS, "attribution_mode": ATTRIBUTION_WORDS, "ban_position": BAN_WORDS}
    if value is None or value == "":
        return "—"
    return table_words.get(name, {}).get(value, str(value).replace("_", " "))


# --------------------------------------------------------------------------- layout

NAV = (("overview", "/", "Overview"), ("week", "/week", "Weekly sample"), ("packets", "/packets", "For you"),
       ("pages", "/transcription", "Pages"), ("dates", "/dates", "Dates"), ("decisions", "/decisions", "Your decisions"))


def layout(title: str, body: str, *, nav: str = "", db_label: str = "", live: bool = True, wide: bool = False,
           training: bool = False) -> str:
    items = NAV + ((("training", "/training-data/compare", "Training data"),) if training else ())
    links = "".join(f'<a href="{href}"{CURRENT if key == nav else ""}>{e(label)}</a>'
                    for key, href, label in items)
    badge = "" if live else f'<span class="db-badge" title="Not the live database">{e(db_label)}</span>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} · Researcher</title>
<link rel="stylesheet" href="/static/app.css"><script src="/static/app.js" defer></script></head>
<body data-nav="{e(nav)}">
<header class="top"><div class="top-inner">
<a class="brand" href="/">SOGICE archive<span>Researcher</span></a>
<nav class="main-nav">{links}</nav>{badge}
<button type="button" class="help-button" data-action="help" title="Keyboard shortcuts (?)">?</button>
</div></header>
<main class="{'wide' if wide else ''}">{body}</main>
<div id="toast" role="status" aria-live="polite"></div>
<dialog id="help"><h2>Keyboard</h2><dl class="keys">
<dt><kbd>j</kbd> <kbd>k</kbd></dt><dd>next and previous item</dd>
<dt><kbd>1</kbd>–<kbd>4</kbd></dt><dd>choose an answer (agree, disagree, correct · A, B, both, neither)</dd>
<dt><kbd>n</kbd></dt><dd>write a note</dd>
<dt><kbd>Enter</kbd></dt><dd>save the answer (<kbd>⌘</kbd> <kbd>Enter</kbd> inside a note)</dd>
<dt><kbd>e</kbd></dt><dd>change a saved answer</dd>
<dt><kbd>Esc</kbd></dt><dd>leave a field, close this</dd>
<dt><kbd>g</kbd> <kbd>o</kbd> · <kbd>g</kbd> <kbd>w</kbd> · <kbd>g</kbd> <kbd>p</kbd></dt><dd>overview · weekly sample · packets</dd>
<dt><kbd>?</kbd></dt><dd>this list</dd></dl>
<form method="dialog"><button class="button">Close</button></form></dialog>
<dialog id="ask"><form method="dialog"><p class="ask-text"></p>
<input type="text" name="reason" autocomplete="off" aria-label="Reason">
<div class="dialog-actions"><button class="button primary" value="ok">OK</button><button class="button quiet" value="cancel">Cancel</button></div>
</form></dialog>
</body></html>"""


def message_page(title: str, text: str, **kw) -> str:
    return layout(title, f'<section class="empty"><h1>{e(title)}</h1><p>{e(text)}</p><p><a href="/">Overview</a></p></section>', **kw)


# --------------------------------------------------------------------------- the review folder

class Folder:
    """The review folder (``data/review``): weekly-sample keys and the packets for the researcher."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def weeks(self) -> list[dict]:
        out = []
        for path in sorted((self.root / "keys").glob("researcher-week-*.json")):
            key = json.loads(path.read_text(encoding="utf-8"))
            out.append(key)
        return sorted(out, key=lambda k: k["week"], reverse=True)

    def week(self, week: int) -> dict | None:
        path = self.root / "keys" / f"researcher-week-{week:02d}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def packets(self) -> list[dict]:
        out = []
        folder = self.root / "researcher"
        for path in sorted(folder.glob("*-iss_*.md")):
            iid = path.stem.split("-", 1)[1]
            key_path = folder / f"{iid}.key.json"
            if key_path.exists():
                out.append({"issue": iid, "path": path, "key": json.loads(key_path.read_text(encoding="utf-8")),
                            "priority": path.stem.split("-", 1)[0]})
        return out

    def packet(self, iid: str) -> dict | None:
        if not re.fullmatch(r"iss_[0-9a-f]{6,40}", iid):
            return None
        folder = self.root / "researcher"
        key_path = folder / f"{iid}.key.json"
        path = next(folder.glob(f"*-{iid}.md"), None)
        if not key_path.exists() or path is None:
            return None
        verdict_path = folder / f"{iid}.verdict.json"
        return {"issue": iid, "path": path, "key": json.loads(key_path.read_text(encoding="utf-8")),
                "text": path.read_text(encoding="utf-8"), "priority": path.stem.split("-", 1)[0],
                "verdict": json.loads(verdict_path.read_text(encoding="utf-8")) if verdict_path.exists() else None}


def week_key(week: int, n: int) -> str:
    return f"week-{week:02d}#{n}"


def packet_key(iid: str) -> str:
    return f"packet:{iid}"


SHEET_REASON = re.compile(r"^Weekly sample, week \d+, item (\d+): (.*?)(?:\. Note: (.*))?$", re.S)


def sheet_answers(conn: sqlite3.Connection, week: int) -> dict:
    """Answers recorded from the Markdown sheet (``weekly_sample.py --record``): {item: answer}."""
    out: dict = {}
    runs = [r[0] for r in conn.execute(
        "SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'weekly sample' AND json_extract(inputs, '$.week') = ?"
        " AND json_extract(inputs, '$.via') IS NULL", (week,))]
    for run in runs:
        for d in conn.execute("SELECT id, reason, created_at, action, target_id FROM decision WHERE run_id = ?"
                              " AND action <> 'undo' ORDER BY seq", (run,)):
            m = SHEET_REASON.match(d["reason"])
            if not m or researcher.undone(conn, d["id"]):
                continue
            n = int(m.group(1))
            said = m.group(2).strip()
            entry = out.setdefault(n, {"said": said, "note": (m.group(3) or "").strip(), "decisions": [], "at": d["created_at"]})
            entry.update(said=said, note=(m.group(3) or "").strip(), at=d["created_at"])
            entry["decisions"].append(d["id"])
    for entry in out.values():
        entry["verdict"] = (entry["said"].split() or [""])[0].strip(".,;:").lower()
    return out


# --------------------------------------------------------------------------- records and evidence

def source_info(conn: sqlite3.Connection, source_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        return None
    s = dict(row)
    if s["published_date"]:
        s["when"] = f"published {s['published_date']}" + ("" if s["published_date_certainty"] == "exact"
                                                          else f" ({s['published_date_certainty']})")
    elif s["captured_date"]:
        s["when"] = f"captured {s['captured_date'][:10]}"
    else:
        s["when"] = "no date"
    s["host"] = host_of(s["url"]) if s["url"] else ""
    return s


def _passage(conn: sqlite3.Connection, passage_id: str) -> dict | None:
    row = conn.execute("SELECT p.*, v.source_id, (SELECT COUNT(*) FROM passage q WHERE q.version_id = p.version_id) AS total"
                       " FROM passage p JOIN source_version v ON v.id = p.version_id WHERE p.id = ?",
                       (passage_id,)).fetchone()
    return dict(row) if row else None


def where(p: dict) -> str:
    if p.get("page_start") is not None:
        end = p["page_start"] + (p.get("text") or "").count("\f")
        return f"page {p['page_start']}" + (f"–{end}" if end != p["page_start"] else "")
    if p.get("time_start") is not None:
        s = int(p["time_start"])
        return f"at {s // 3600:d}:{s // 60 % 60:02d}:{s % 60:02d}"
    return ""


def evidence(conn: sqlite3.Connection, table: str, record_id: str) -> dict | None:
    """Where the record's words are: {"passage", "start", "end", "quote"} (a relation: its first statement's)."""
    sql = {"usage": "SELECT passage_id, char_start, char_end, quote FROM usage WHERE id = ?",
           "definition": "SELECT u.passage_id, u.char_start, u.char_end, u.quote FROM definition d"
                         " JOIN usage u ON u.id = d.usage_id WHERE d.id = ?",
           "relation": "SELECT u.passage_id, u.char_start, u.char_end, u.quote FROM relation_usage ru"
                       " JOIN usage u ON u.id = ru.usage_id WHERE ru.relation_id = ? AND u.passage_id IS NOT NULL"
                       " ORDER BY u.char_start LIMIT 1",
           "tag": "SELECT u.passage_id, u.char_start, u.char_end, u.quote FROM tag g JOIN usage u ON u.id = g.usage_id"
                  " WHERE g.id = ?",
           "asset": "SELECT passage_id, NULL, NULL, substr(text, 1, 600) FROM asset WHERE id = ?"}.get(table)
    row = conn.execute(sql, (record_id,)).fetchone() if sql else None
    if not row or not row[0]:
        return None
    p = _passage(conn, row[0])
    if p is None:
        return None
    start, end = (row[1], row[2]) if row[1] is not None else (0, 0)
    return {"passage": p, "start": start, "end": end, "quote": row[3]}


def record_row(conn: sqlite3.Connection, table: str, record_id: str) -> dict | None:
    if table not in ("usage", "relation", "definition", "tag", "asset"):
        return None
    if table == "tag":
        row = conn.execute("SELECT g.*, c.pref_label AS label, c.scheme FROM tag g JOIN concept c ON c.id = g.concept_id"
                           " WHERE g.id = ?", (record_id,)).fetchone()
    else:
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    return dict(row) if row else None


def record_source(conn: sqlite3.Connection, table: str, record_id: str) -> str | None:
    ev = evidence(conn, table, record_id)
    if ev:
        row = conn.execute("SELECT COALESCE(merged_into, id) FROM source WHERE id = ?", (ev["passage"]["source_id"],)).fetchone()
        return row[0] if row else ev["passage"]["source_id"]
    row = record_row(conn, table, record_id)
    return (row or {}).get("source_id")


def as_seen(conn: sqlite3.Connection, table: str, record_id: str) -> dict | None:
    """The record as it was before the researcher first ruled on it (how a repeated item was first shown)."""
    row = record_row(conn, table, record_id)
    if row is None:
        return None
    first = conn.execute("SELECT previous_state FROM decision WHERE target_table = ? AND target_id = ?"
                         " AND actor_kind = 'researcher' AND action NOT IN ('undo', 'audit') ORDER BY seq LIMIT 1",
                         (table, record_id)).fetchone()
    if first and first[0]:
        row.update({k: v for k, v in json.loads(first[0]).items() if k in row})
    return row


# --------------------------------------------------------------------------- pieces

def source_block(s: dict | None, *, version_id: str | None = None, passage_id: str | None = None,
                 record_link: bool = True, title: bool = True) -> str:
    if s is None:
        return '<div class="source"><div class="source-title">(source not found)</div></div>'
    links = []
    if s.get("url"):
        links.append(f'<a href="{e(s["url"])}" target="_blank" rel="noreferrer noopener">page ↗</a>')
    if s.get("archive_url"):
        links.append(f'<a href="{e(s["archive_url"])}" target="_blank" rel="noreferrer noopener">Wayback ↗</a>')
    if version_id:
        links.append(f'<a href="/text/{e(version_id)}{("?p=" + e(passage_id)) if passage_id else ""}'
                     f'{("#" + e(passage_id)) if passage_id else ""}">text held</a>')
    if record_link:
        links.append(f'<a href="/source/{e(s["id"])}">source record</a>')
    meta = [x for x in (s.get("host"), s.get("when"), s.get("publisher") and f"publisher {s['publisher']}",
                        s.get("author") and f"by {s['author']}") if x]
    head = f'<div class="source-title">{e(flat(s.get("title")) or "(no title)")}</div>' if title else ""
    return (f'<div class="source">{head}'
            f'<div class="source-meta">{" · ".join(e(m) for m in meta)}</div>'
            f'<div class="source-links">{" ".join(links)}</div></div>')


def _context(text: str, start: int, end: int, width: int = CONTEXT) -> str:
    left, right = max(0, start - width), min(len(text), end + width)
    before, after = text[left:start], text[end:right]
    if left > 0 and " " in before:
        before = before[before.index(" ") + 1:]
    if right < len(text) and " " in after:
        after = after[:after.rindex(" ")]
    return (("…" if left > 0 else "") + e(flat(before)) + " <mark>" + e(flat(text[start:end])) + "</mark> "
            + e(flat(after)) + ("…" if right < len(text) else ""))


def _whole(text: str, spans: list[tuple[int, int]]) -> str:
    out, pos = [], 0
    for s, t in sorted(spans):
        if s < pos:
            continue
        out += [e(text[pos:s]), "<mark>", e(text[s:t]), "</mark>"]
        pos = t
    out.append(e(text[pos:]))
    return "".join(out).replace("\f", '<hr class="page-break">')


def quote_block(ev: dict | None, *, extra_spans: list[tuple[int, int]] = ()) -> str:
    if ev is None:
        return '<p class="muted">No located words for this record.</p>'
    p = ev["passage"]
    place = [x for x in (where(p), f"passage {p['sequence']} of {p['total']}") if x]
    if ev["end"] > ev["start"]:
        shown = _context(p["text"], ev["start"], ev["end"])
    else:
        shown = e(flat(ev["quote"]))
    spans = [(ev["start"], ev["end"])] if ev["end"] > ev["start"] else []
    return (f'<figure class="quote"><blockquote lang="{e(p.get("language") or "")}">{shown}</blockquote>'
            f'<figcaption>{" · ".join(e(x) for x in place)}'
            f' · <a href="/text/{e(p["version_id"])}?p={e(p["id"])}&amp;s={ev["start"]}&amp;e={ev["end"]}#{e(p["id"])}">in the text</a></figcaption>'
            f'<details class="whole"><summary>Whole passage</summary>'
            f'<div class="passage-text">{_whole(p["text"], spans + list(extra_spans))}</div></details></figure>')


def reading_html(table: str, r: dict) -> str:
    if table == "usage":
        how = [ATTRIBUTION_WORDS.get(r.get("attribution_mode"), r.get("attribution_mode") or "")]
        if r.get("quoted_party"):
            how.append(f"quoting {flat(r['quoted_party'])}")
        if r.get("intermediary"):
            how.append(f"relayed by {flat(r['intermediary'])}")
        ban = f' · <span class="k">ban</span> {e(BAN_WORDS[r["ban_position"]])}' if r.get("ban_position") in BAN_WORDS else ""
        return (f'<span class="k">spoken by</span> <strong>{e(flat(r.get("speaker")) or "unknown")}</strong>'
                f' <span class="muted">({e("; ".join(h for h in how if h))})</span>'
                f' · <span class="k">stance</span> <strong>{e(STANCE_WORDS.get(r.get("stance"), r.get("stance")))}</strong>{ban}')
    if table == "relation":
        by = f' <span class="muted">(stated by {e(flat(r["attribution"]))})</span>' if r.get("attribution") else ""
        return (f'<strong>{e(flat(r.get("subject_label")))}</strong> <span class="rel-type">'
                f'{e((r.get("type") or "").replace("_", " "))} →</span> <strong>{e(flat(r.get("object_label")))}</strong>{by}')
    if table == "definition":
        if r.get("kind") == "names":
            return (f'the text names <strong>“{e(flat(r.get("term")))}”</strong> as a form of '
                    f'<strong>{e(flat(r.get("refers_to")) or "something else")}</strong> (it does not define it)')
        shared = ' <span class="muted">(one explanation given for several terms)</span>' if r.get("shared") else ""
        return f'the text defines <strong>“{e(flat(r.get("term")))}”</strong> with the marked words{shared}'
    if table == "tag":
        return (f'<span class="k">{e(r.get("scheme") or "")}</span> <strong>{e(r.get("label") or r.get("concept_id"))}</strong>'
                f' · <span class="k">mode</span> {e(r.get("mode"))}')
    if table == "asset":
        return f'<span class="k">excerpt</span> <strong>{e((r.get("kind") or "").replace("_", " "))}</strong>'
    return ""


def _select(name: str, value, options, *, blank: bool = False) -> str:
    opts = (['<option value="">—</option>'] if blank else []) + [
        f'<option value="{e(o)}"{" selected" if o == value else ""}>{e(words("", name, o) if name in ("stance", "attribution_mode", "ban_position") else o.replace("_", " "))}</option>'
        for o in options]
    return f'<select name="{e(name)}" data-original="{e(value or "")}">{"".join(opts)}</select>'


def _text(name: str, value) -> str:
    return f'<input type="text" name="{e(name)}" value="{e(value or "")}" data-original="{e(value or "")}" autocomplete="off">'


def correction_fields(conn: sqlite3.Connection, table: str, r: dict) -> str:
    """The fields he may correct for this kind of record, filled in with what is recorded."""
    if table == "usage":
        rows = [("Speaker", _text("speaker", r.get("speaker"))),
                ("Quoting", _text("quoted_party", r.get("quoted_party"))),
                ("Relayed by", _text("intermediary", r.get("intermediary"))),
                ("Attribution", _select("attribution_mode", r.get("attribution_mode"), ATTRIBUTIONS)),
                ("Stance", _select("stance", r.get("stance"), STANCES)),
                ("Ban", _select("ban_position", r.get("ban_position"), ("supports", "opposes", "none"), blank=True))]
    elif table == "relation":
        rows = [("Subject", _text("subject_label", r.get("subject_label"))),
                ("Relation", _select("type", r.get("type"), RELATIONSHIP_TYPES)),
                ("Object", _text("object_label", r.get("object_label"))),
                ("Stated by", _text("attribution", r.get("attribution")))]
    elif table == "definition":
        rows = [("Term", _text("term", r.get("term"))),
                ("Kind", _select("kind", r.get("kind"), ("defines", "names"), blank=True)),
                ("A form of", _text("refers_to", r.get("refers_to")))]
    elif table == "tag":
        concepts = [c[0] for c in conn.execute("SELECT id FROM concept WHERE scheme = ? ORDER BY pref_label",
                                               (r.get("scheme"),))]
        rows = [("Mode", _select("mode", r.get("mode"), ("is",) if r.get("scheme") == "actor_type" else ("uses", "describes"))),
                ("Label", _select("concept_id", r.get("concept_id"), concepts))]
    elif table == "asset":
        rows = [("Kind", _select("kind", r.get("kind"), researcher.CHOICES[("asset", "kind")]))]
    else:
        rows = []
    return "".join(f'<label class="field"><span>{e(label)}</span>{control}</label>' for label, control in rows)


def verdict_buttons(name: str, pair: bool, chosen: str | None = None) -> str:
    choices = (("a", "A"), ("b", "B"), ("both", "Both"), ("neither", "Neither")) if pair else \
        (("agree", "Agree"), ("disagree", "Disagree"), ("correct", "Correct"))
    return '<div class="verdicts" role="radiogroup">' + "".join(
        f'<label class="verdict v-{v}"><input type="radio" name="{e(name)}" value="{v}"{" checked" if v == chosen else ""}>'
        f'<span>{label}</span><kbd>{i}</kbd></label>' for i, (v, label) in enumerate(choices, 1)) + "</div>"


def answer_form(target: dict, *, pair: bool, fields_html: str = "", groups: list[tuple[str, str]] = (),
                current: dict | None = None, hidden: bool = False) -> str:
    """The answer bar: a choice, the corrections (for 'correct'), the statements to leave out of a group, a note."""
    data = " ".join(f'data-{k}="{e(v)}"' for k, v in target.items())
    chosen = (current or {}).get("verdict")
    excepted = set((current or {}).get("except") or [])
    group = ""
    if groups:
        group = ('<fieldset class="group"><legend>Statements that do not show it</legend>' + "".join(
            f'<label class="check"><input type="checkbox" name="except" value="{e(rid)}"{" checked" if rid in excepted else ""}>'
            f'<span>{e(label)}</span></label>' for label, rid in groups) + "</fieldset>")
    fields = f'<div class="fields"><p class="fields-hint">Change what is wrong; the rest stays.</p>{fields_html}</div>' \
        if fields_html and not pair else ""
    return (f'<form class="answer{" hidden" if hidden else ""}" {data}>'
            f'{verdict_buttons("v-" + target.get("key", ""), pair, chosen)}{fields}{group}'
            f'<textarea name="note" rows="2" placeholder="Note (optional) — n">{e((current or {}).get("note") or "")}</textarea>'
            f'<div class="form-actions"><button type="submit" class="button primary">Save <kbd>↵</kbd></button>'
            + ('<button type="button" class="button quiet" data-action="cancel">Cancel</button>' if current else "")
            + '</div></form>')


def _did(conn: sqlite3.Connection, ids: list[str], labels: dict | None = None) -> str:
    """What an answer did, in words: "reading A: confirmed; reading B: rejected", "corrected (stance: … → …)"."""
    parts = []
    for did in ids:
        d = conn.execute("SELECT action, actor_kind, target_table, target_id, previous_state, new_state FROM decision WHERE id = ?",
                         (did,)).fetchone()
        if d is None:
            continue
        who = (labels or {}).get(d["target_id"])
        text = action_words(d)
        if d["action"] == "edit":
            before, after = json.loads(d["previous_state"] or "{}"), json.loads(d["new_state"] or "{}")
            changed = [f"{k.replace('_', ' ')}: {words(d['target_table'], k, before.get(k))} → {words(d['target_table'], k, after[k])}"
                       for k in after if k in researcher.EDITABLE.get(d["target_table"], ()) and before.get(k) != after[k]]
            text = "corrected and confirmed" + (f" ({'; '.join(changed)})" if changed else "")
        parts.append((f"{who}: " if who else "") + text)
    return "; ".join(parts)


def answered_block(conn: sqlite3.Connection, answer: dict, *, record_links: list[tuple[str, str]],
                   labels: dict | None = None, from_sheet: bool = False) -> str:
    verdict = VERDICT_WORDS.get(answer.get("verdict"), answer.get("verdict") or "?")
    did = _did(conn, answer.get("decisions", []), labels)
    note = f'<p class="answer-note">{e(answer["note"])}</p>' if answer.get("note") else ""
    links = " ".join(f'<a href="{e(href)}">{e(label)} →</a>' for label, href in record_links)
    when = (answer.get("at") or "")[:16].replace("T", " ")
    if from_sheet:
        actions = f'<span class="muted">Recorded from the Markdown sheet.</span> {links}'
    else:
        actions = (f'<button type="button" class="button quiet" data-action="edit">Change <kbd>e</kbd></button>'
                   f'<button type="button" class="button quiet" data-action="clear">Clear</button> {links}')
    return (f'<div class="answer-shown"><div class="answered-head"><span class="pill verdict-{e(answer.get("verdict"))}">{e(verdict)}</span>'
            f'<span class="did">{e(did)}</span><time>{e(when)} UTC</time></div>{note}'
            f'<div class="answered-actions">{actions}</div></div>')


# --------------------------------------------------------------------------- overview

def training_panel(summary: dict | None) -> str:
    """The training-data review pages (D35): one row per corpus, with its entries and ticks."""
    if not summary:
        return ""
    rows = []
    for p in summary["pages"]:
        items = f"{p['items']:,} entries" if isinstance(p.get("items"), int) else "entries"
        status = "read only" if p.get("ticks") is False else (
            f"{p['ticked']} ticked" if p.get("ticked") is not None else "open →")
        rows.append(f'<a class="row-link" href="{e(p["url"])}"><span class="row-title">{e(p["title"])}</span>'
                    f'<span class="row-meta">{e(items)} found in its training data</span>'
                    f'<span class="row-status">{e(status)}</span></a>')
    return (f'<section class="panel"><h2>Training data</h2><p class="muted">What the open models were trained on '
            f'that touches the topic; tick what is worth preserving (D35). '
            f'<a href="/training-data/compare">Compare the sources →</a></p>{"".join(rows)}</section>')


def overview(conn: sqlite3.Connection, folder: Folder, training: dict | None = None) -> str:
    weeks = folder.weeks()
    rows = []
    for key in weeks:
        total = len(key["items"])
        mine = researcher.answers(conn, f"week-{key['week']:02d}#")
        sheet = sheet_answers(conn, key["week"]) if not mine else {}
        done = len(mine) or len(sheet)
        status = "recorded from the sheet" if sheet and not mine else ("done" if done >= total else f"{done} of {total} answered")
        rows.append(f'<a class="row-link" href="/week/{key["week"]}"><span class="row-title">Week {key["week"]}</span>'
                    f'<span class="row-meta">drawn {e(key["date"])} · {total} items</span>'
                    f'<progress value="{done}" max="{total}"></progress><span class="row-status">{e(status)}</span></a>')
    packets = folder.packets()
    answered = researcher.answers(conn, "packet:")
    open_packets = [p for p in packets if packet_key(p["issue"]) not in answered]
    recent = recent_decisions(conn, limit=8)
    return f"""<section class="hero"><h1>Overview</h1>
<p class="lede">Your weekly sample, the packets the reviewers left for you, and what you decided last.
Every answer is a decision in your name and can be undone.</p></section>
<div class="grid-2">
<section class="panel"><h2>Weekly sample</h2>{"".join(rows) or '<p class="muted">No week drawn yet.</p>'}</section>
<section class="panel"><h2>For you</h2>
<a class="row-link" href="/packets"><span class="row-title">{len(open_packets)} open</span>
<span class="row-meta">packets the reviewers could not settle · {len(packets) - len(open_packets)} answered</span>
<span class="row-status">open the list →</span></a></section>
</div>
{pages_panel(conn)}
{dates_panel(conn)}
{training_panel(training)}
<section class="panel"><h2>Your last decisions</h2>{recent}</section>"""


def dates_panel(conn: sqlite3.Connection) -> str:
    """The dates screen's lists (archive/printed_view.py), counted."""
    from .printed_view import dates_panel as panel
    return panel(conn)


def recent_decisions(conn: sqlite3.Connection, limit: int = 50) -> str:
    rows = conn.execute("SELECT * FROM decision WHERE actor_kind = 'researcher' ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
    if not rows:
        return '<p class="muted">None yet.</p>'
    return '<div class="table-wrap"><table class="history"><thead><tr><th>When</th><th>Action</th><th>Record</th><th>Reason</th><th></th></tr></thead><tbody>' + "".join(
        f'<tr><td class="nowrap">{e(d["created_at"][:16].replace("T", " "))}</td><td>{e(action_words(d))}</td>'
        f'<td>{record_link(d["target_table"], d["target_id"])}</td><td class="reason">{e(flat(d["reason"]))}</td>'
        f'<td>{undo_button(conn, d)}</td></tr>' for d in rows) + "</tbody></table></div>"


def action_words(d) -> str:
    if d["action"] == "audit" and d["actor_kind"] != "researcher":
        return "checked (record unchanged)"
    return ACTION_WORDS.get(d["action"], d["action"])


def short_id(rid: str) -> str:
    return rid if len(rid) <= 30 else "…" + rid[-10:]


def record_link(table: str, rid: str) -> str:
    label = f'{e(TABLE_WORDS.get(table, table.replace("_", " ")))} <code title="{e(rid)}">{e(short_id(rid))}</code>'
    if table in ("usage", "relation", "definition", "tag", "asset"):
        return f'<a href="/record/{e(table)}/{e(rid)}">{label}</a>'
    if table == "source":
        return f'<a href="/source/{e(rid)}">{label}</a>'
    return label


def undoable(conn: sqlite3.Connection, d) -> bool:
    if d["action"] == "undo" or researcher.undone(conn, d["id"]):
        return False
    if d["action"] == "attach" and d["target_table"] == "source_version":
        return True
    if d["previous_state"]:
        return d["target_table"] in researcher.EDITABLE
    return d["action"] == "audit" and d["actor_kind"] == "researcher"


def undo_button(conn: sqlite3.Connection, d) -> str:
    if d["action"] == "undo":
        return '<span class="muted small">undo</span>'
    if researcher.undone(conn, d["id"]):
        return '<span class="muted small">undone</span>'
    if not undoable(conn, d):
        return ""
    return f'<button type="button" class="button small quiet" data-action="undo" data-decision="{e(d["id"])}">Undo</button>'


# --------------------------------------------------------------------------- screen (a): the weekly sample

def week_page(conn: sqlite3.Connection, folder: Folder, week: int, primary_model: str | None = None) -> str | None:
    key = folder.week(week)
    if key is None:
        return None
    mine = researcher.answers(conn, f"week-{week:02d}#")
    sheet = sheet_answers(conn, week) if not mine else {}
    articles, nav = [], []
    for item in key["items"]:
        n = item["n"]
        answered = n in sheet or week_key(week, n) in mine
        nav.append(f'<a href="#item-{n}" class="{"done" if answered else ""}" data-n="{n}">{n}</a>')
        articles.append(week_item(conn, key, item, mine.get(week_key(week, n)), sheet.get(n)))
    done = sum(1 for i in key["items"] if i["n"] in sheet or week_key(week, i["n"]) in mine)
    total = len(key["items"])
    others = " ".join(f'<a href="/week/{k["week"]}"{CURRENT if k["week"] == week else ""}>Week {k["week"]}</a>'
                      for k in folder.weeks())
    sheet_note = ('<p class="banner">This week was recorded from the Markdown sheet. The answers are shown as recorded; '
                  'open a record to undo a ruling.</p>') if sheet else ""
    return f"""<div class="with-rail">
<aside class="rail"><div class="rail-inner">
<div class="rail-title">Week {week}<span>drawn {e(key["date"])}</span></div>
<div class="progress-line"><progress id="progress" value="{done}" max="{total}"></progress>
<span id="progress-text">{done} of {total}</span></div>
<nav class="item-grid" aria-label="Items">{"".join(nav)}</nav>
<p class="rail-help">Blind: no models, no agreement, no rule. <kbd>j</kbd>/<kbd>k</kbd> move,
<kbd>1</kbd>–<kbd>4</kbd> answer, <kbd>n</kbd> note, <kbd>Enter</kbd> save.</p>
<div class="rail-weeks">{others}</div>
</div></aside>
<div class="items">
<header class="page-head"><h1>Weekly sample, week {week}</h1>
<p class="lede">Is the record right? <b>Statement</b>: are the marked words worth recording, the speaker right, the stance
toward change efforts right? <b>Relation</b>: does the source state this, about these two, in the marked words?
<b>Definition</b>: do the marked words explain this term? <b>Two readings</b>: which is right: A, B, both or neither?</p>
{sheet_note}</header>
{"".join(articles)}
<p class="end muted">End of week {week}.</p>
</div></div>"""


def week_item(conn: sqlite3.Connection, key: dict, item: dict, mine: dict | None, sheet: dict | None) -> str:
    week, n, table, ids = key["week"], item["n"], item["table"], item["ids"]
    pair = len(ids) == 2
    repeat = item.get("part") == "repeat"
    records = [(as_seen(conn, table, i) if repeat else record_row(conn, table, i)) for i in ids]
    if any(r is None for r in records):
        return (f'<article class="item missing" id="item-{n}" data-n="{n}"><header class="item-head"><span class="item-n">{n}</span>'
                f'</header><p class="muted">A record of this item is no longer in the database.</p></article>')
    ev = evidence(conn, table, ids[0])
    src = source_info(conn, item["source_id"])
    kind = item["kind"].capitalize() + (" · two readings" if pair else "")
    body = [source_block(src, version_id=ev and ev["passage"]["version_id"], passage_id=ev and ev["passage"]["id"],
                         record_link=bool(mine or sheet))]
    extra = []
    if pair and table == "usage":
        ev_b = evidence(conn, table, ids[1])
        if ev_b and ev_b["passage"]["id"] == ev["passage"]["id"] and (ev_b["start"], ev_b["end"]) != (ev["start"], ev["end"]):
            extra.append((ev_b["start"], ev_b["end"]))
    body.append(quote_block(ev, extra_spans=extra))
    if pair:
        alt = ""
        if table == "usage" and re.sub(r"\W+", "", records[1]["quote"]) != re.sub(r"\W+", "", records[0]["quote"]):
            alt = f'<p class="alt-quote">Reading B marks: “{e(flat(records[1]["quote"]))}”</p>'
        body.append(f'{alt}<dl class="readings"><dt>A</dt><dd>{reading_html(table, records[0])}</dd>'
                    f'<dt>B</dt><dd>{reading_html(table, records[1])}</dd></dl>')
    else:
        body.append(f'<p class="reading"><span class="reading-label">Recorded</span> {reading_html(table, records[0])}</p>')
    target = {"what": "week", "week": week, "n": n, "key": week_key(week, n), "table": table}
    links = [(TABLE_WORDS.get(table, table) + (f" {'AB'[i]}" if pair else ""), f"/record/{table}/{rid}")
             for i, rid in enumerate(ids)]
    labels = {rid: f"reading {'AB'[i]}" for i, rid in enumerate(ids)} if pair else None
    if sheet:
        state = answered_block(conn, sheet, record_links=links, labels=labels, from_sheet=True)
        form = ""
    elif mine:
        state = answered_block(conn, mine, record_links=links, labels=labels)
        form = answer_form(target, pair=pair, fields_html=correction_fields(conn, table, records[0]),
                           current=mine, hidden=True)
    else:
        state = ""
        form = answer_form(target, pair=pair, fields_html=correction_fields(conn, table, records[0]))
    status = "answered" if (mine or sheet) else "open"
    return (f'<article class="item {status}" id="item-{n}" data-n="{n}" data-pair="{int(pair)}" tabindex="-1">'
            f'<header class="item-head"><span class="item-n">{n}</span><span class="item-kind">{e(kind)}</span></header>'
            f'{"".join(body)}{state}{form}</article>')


# --------------------------------------------------------------------------- screen (a): packets

def packets_page(conn: sqlite3.Connection, folder: Folder) -> str:
    packets = folder.packets()
    answered = researcher.answers(conn, "packet:")
    rows = []
    for p in sorted(packets, key=lambda p: (packet_key(p["issue"]) in answered, p["priority"], p["issue"])):
        k = p["key"]
        src = source_info(conn, k.get("source_id")) if k.get("source_id") else None
        a = answered.get(packet_key(p["issue"]))
        status = f'<span class="pill verdict-{e(a["verdict"])}">{e(VERDICT_WORDS.get(a["verdict"], a["verdict"]))}</span>' if a \
            else '<span class="pill open">open</span>'
        rows.append(f'<a class="row-link" href="/packet/{e(p["issue"])}"><span class="row-title">{e(k["kind"].replace("_", " "))}</span>'
                    f'<span class="row-meta">priority {e(p["priority"])} · {e(flat((src or {}).get("title")) or k.get("source_id"))}</span>'
                    f'<span class="row-status">{status}</span></a>')
    return f"""<header class="page-head"><h1>For you</h1>
<p class="lede">Packets a reviewer could not settle (it said so, or was unsure). Answer from the source text; the
reviewer's note stays folded until you open it.</p></header>
<section class="panel">{"".join(rows) or '<p class="muted">Nothing waiting.</p>'}</section>"""


def packet_target(p: dict) -> tuple[list[str], bool, list[tuple[str, str]], dict]:
    """(record ids, two readings?, group statements, readings' models) of a packet's key."""
    labels = p["key"]["labels"]
    if "B" in labels:
        return [labels["A"]["id"], labels["B"]["id"]], True, [], {k: v.get("model") for k, v in labels.items()}
    ids = [labels["A"]["id"]] + [g["id"] for g in labels["A"].get("group", [])]
    statements = p["key"].get("statements") or {}
    groups = sorted(((label, rid) for label, rid in statements.items()), key=lambda x: int(x[0][1:])) if len(ids) > 1 else []
    return ids, False, groups, {}


def packet_page(conn: sqlite3.Connection, folder: Folder, iid: str) -> str | None:
    p = folder.packet(iid)
    if p is None:
        return None
    others = [x["issue"] for x in folder.packets()]
    i = others.index(iid) if iid in others else -1
    step = "".join(f'<a class="button quiet small" href="/packet/{e(others[j])}">{label}</a>'
                   for j, label in ((i - 1, "← previous"), (i + 1, "next →")) if 0 <= j < len(others))
    return (f'<div class="narrow"><header class="page-head"><p class="crumbs"><a href="/packets">For you</a> / packet</p>'
            f'<div class="head-row"><h1>{e(p["key"]["kind"].replace("_", " ").capitalize())}</h1><span>{step}</span></div></header>'
            f'{packet_article(conn, p)}</div>')


FOLDED = ("Who speaks elsewhere", "What the archive knows", "Names and terms the archive already knows")


def packet_body(conn: sqlite3.Connection, p: dict) -> str:
    """The packet's text: its question, the source as on every page, the sections, reference lists folded."""
    parts = re.split(r"(?m)^## ", packet_text(p["text"]))
    out = [markdown(re.sub(r"(?m)^Kind: .*\n?", "", parts[0]))]
    key = p["key"]
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        heading = heading.strip()
        if heading == "Source":
            passage = _passage(conn, key["passages"][0]) if key.get("passages") else None
            out.append(source_block(source_info(conn, key.get("source_id") or ""), version_id=passage and passage["version_id"],
                                    passage_id=passage and passage["id"]))
        elif heading.startswith(FOLDED):
            out.append(f'<details class="fold"><summary>{e(heading)}</summary>{markdown(body)}</details>')
        else:
            out.append(f'<h3>{e(heading).replace("⟦ ⟧", "<mark>&nbsp;&nbsp;</mark>")}</h3>{markdown(body)}')
    return "\n".join(out)


def packet_article(conn: sqlite3.Connection, p: dict) -> str:
    key = p["key"]
    table = key["table"]
    ids, pair, groups, _models = packet_target(p)
    mine = researcher.answers(conn, packet_key(p["issue"])).get(packet_key(p["issue"]))
    stale = [rid for label, info in key["labels"].items() for rid, state in
             [(info["id"], info["state"])] + [(g["id"], g["state"]) for g in info.get("group", [])]
             if (record_row(conn, table, rid) or {}).get("review_state") != state]
    warn = ('<p class="banner warn">Some records have changed since this packet was written '
            '(another ruling came first). Check the records before answering.</p>') if stale and not mine else ""
    first = record_row(conn, table, ids[0]) or {}
    target = {"what": "packet", "issue": p["issue"], "key": packet_key(p["issue"]), "table": table}
    links = [(f"Record {'AB'[i]}" if pair else f"Record {i + 1}", f"/record/{table}/{rid}") for i, rid in enumerate(ids)]
    labels = {rid: f"reading {'AB'[i]}" for i, rid in enumerate(ids)} if pair else \
        {rid: label for label, rid in groups}
    if mine:
        state = answered_block(conn, mine, record_links=links, labels=labels)
        form = answer_form(target, pair=pair, fields_html=correction_fields(conn, table, first), groups=groups,
                           current=mine, hidden=True)
    else:
        state, form = "", answer_form(target, pair=pair, fields_html=correction_fields(conn, table, first), groups=groups)
    verdict = p.get("verdict") or {}
    reviewer = ""
    if verdict:
        reviewer = (f'<details class="reviewer"><summary>The reviewer’s note (a model’s, not checked by you)</summary>'
                    f'<p>{e(verdict.get("reason"))}</p><p class="muted small">verdict {e(verdict.get("verdict"))} · '
                    f'confidence {e(verdict.get("confidence"))}</p></details>')
    choices = ("A, B, both or neither" if pair else "agree (A is right), disagree, or correct it")
    return (f'<article class="item packet {"answered" if mine else "open"}" id="packet-{e(p["issue"])}" data-pair="{int(pair)}" tabindex="-1">'
            f'<header class="item-head"><span class="item-kind">{e(key["kind"].replace("_", " "))}</span>'
            f'<span class="muted small">priority {e(p["priority"])} · <code>{e(p["issue"])}</code></span></header>'
            f'{warn}<div class="packet-text">{packet_body(conn, p)}</div>'
            f'<p class="ask">Your answer: {e(choices)}.</p>{state}{form}{reviewer}</article>')


def packet_text(text: str) -> str:
    """The packet as a reviewer sees it, without its title and the instructions for writing a verdict file."""
    text = re.split(r"\n## Your verdict\b", text)[0]
    text = re.sub(r"\A# Review .*\n", "", text)
    text = re.sub(r"^Tagging rules: .*\n", "", text, flags=re.M)
    for old in ("; or needs_researcher?", ", or needs_researcher?", " or needs_researcher?", "; or needs_researcher."):
        text = text.replace(old, "?")
    return text


def _inline(s: str) -> str:
    s = e(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noreferrer noopener">\1</a>', s)
    s = re.sub(r"&lt;(https?://[^\s]+?)&gt;", r'<a href="\1" target="_blank" rel="noreferrer noopener">\1</a>', s)
    return s.replace("⟦", "\x00").replace("⟧", "\x01")


def markdown(text: str) -> str:
    """The small part of Markdown the packets use: headings, paragraphs, lists, quotes, bold, code, links,
    and ⟦ ⟧ around the words under review (kept balanced across blocks)."""
    blocks: list[tuple[str, list[str]]] = []
    for line in text.split("\n"):
        stripped = line.strip()
        kind = ("h" if re.match(r"#{1,4} ", stripped) else "li" if stripped.startswith("- ")
                else "q" if stripped.startswith(">") else "blank" if not stripped else "p")
        if kind == "blank":
            blocks.append(("blank", []))
        elif kind == "p" and blocks and blocks[-1][0] in ("p", "li"):
            blocks[-1][1].append(stripped)
        elif kind == "q" and blocks and blocks[-1][0] == "q":
            blocks[-1][1].append(stripped[1:].strip())
        else:
            blocks.append((kind, [stripped[2:] if kind == "li" else stripped[1:].strip() if kind == "q" else stripped]))
    out, open_mark, in_list = [], False, False
    for kind, lines in blocks:
        if kind == "blank":
            continue
        if kind != "li" and in_list:
            out.append("</ul>")
            in_list = False
        body = _inline(" ".join(x for x in lines if x is not None))
        body = ("\x00" if open_mark else "") + body
        opens = body.count("\x00") - body.count("\x01")
        open_mark = opens > 0
        body = body + ("\x01" if open_mark else "")
        body = body.replace("\x00", "<mark>").replace("\x01", "</mark>")
        if kind == "h":
            level = min(4, len(re.match(r"#+", lines[0]).group(0)) + 1)
            out.append(f"<h{level}>{body.lstrip('#').strip()}</h{level}>")
        elif kind == "li":
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{body}</li>")
        elif kind == "q":
            out.append(f"<blockquote>{body}</blockquote>")
        else:
            out.append(f"<p>{body}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


# --------------------------------------------------------------------------- screen (b): records

def actor_badge(d) -> str:
    if d["actor_kind"] == "researcher":
        return '<span class="actor you">You</span>'
    if d["actor_id"].startswith("rule:"):
        return f'<span class="actor rule" title="software rule">{e(d["actor_id"][5:])}</span>'
    return f'<span class="actor model" title="a model; not checked by you">{e(d["actor_id"])}</span>'


def _state_change(d) -> str:
    before = json.loads(d["previous_state"]) if d["previous_state"] else {}
    after = json.loads(d["new_state"]) if d["new_state"] else {}
    parts = []
    for k in sorted(set(before) | set(after)):
        if k in ("answer", "note"):
            continue
        b, a = before.get(k), after.get(k)
        if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
            continue
        if k in before and b != a:
            parts.append(f'<span class="change"><span class="k">{e(k.replace("_", " "))}</span> {e(b)} → <b>{e(a)}</b></span>')
        elif k not in before and a is not None:
            parts.append(f'<span class="change"><span class="k">{e(k.replace("_", " "))}</span> <b>{e(a)}</b></span>')
    if "answer" in after:
        parts.append(f'<span class="change"><span class="k">answer</span> {e(VERDICT_WORDS.get(after["answer"].get("verdict"), after["answer"].get("verdict")))}</span>')
    return " ".join(parts)


def history(conn: sqlite3.Connection, table: str, rid: str) -> str:
    rows = conn.execute("SELECT * FROM decision WHERE target_table = ? AND target_id = ? ORDER BY seq DESC", (table, rid)).fetchall()
    if not rows:
        return '<p class="muted">No decisions on this record.</p>'
    body = "".join(
        f'<tr class="{"undone" if d["action"] != "undo" and researcher.undone(conn, d["id"]) else ""}">'
        f'<td class="nowrap">{e(d["created_at"][:16].replace("T", " "))}</td><td>{actor_badge(d)}</td>'
        f'<td>{e(action_words(d))}</td><td>{_state_change(d)}</td>'
        f'<td class="reason">{e(flat(d["reason"]))}{(" <q>" + e(flat(d["quote"])[:200]) + "</q>") if d["quote"] else ""}</td>'
        f'<td>{undo_button(conn, d)}</td></tr>' for d in rows)
    return ('<div class="table-wrap"><table class="history"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Change</th>'
            f'<th>Reason</th><th></th></tr></thead><tbody>{body}</tbody></table></div>')


def checked_by_you(conn: sqlite3.Connection, table: str, rid: str) -> bool:
    """His standing ruling is the record's last: only then is it shown as checked by him."""
    for d in conn.execute("SELECT id, actor_kind, action FROM decision WHERE target_table = ? AND target_id = ?"
                          " AND action IN ('confirm', 'edit', 'reject', 'dispute', 'merge', 'supersede') ORDER BY seq DESC",
                          (table, rid)):
        if researcher.undone(conn, d["id"]):
            continue
        return d["actor_kind"] == "researcher"
    return False


def state_pills(conn: sqlite3.Connection, table: str, r: dict) -> str:
    pills = [f'<span class="pill state-{e(r.get("review_state"))}">{e(r.get("review_state"))}</span>'] if r.get("review_state") else []
    if checked_by_you(conn, table, r["id"]):
        pills.append('<span class="pill you">checked by you</span>')
    a = conn.execute("SELECT confidence, readers FROM assessment WHERE target_table = ? AND target_id = ? AND current = 1",
                     (table, r["id"])).fetchone()
    if a:
        pills.append(f'<span class="pill quiet" title="the readers">{e(a["confidence"].replace("_", " "))}</span>')
    return " ".join(pills)


def record_page(conn: sqlite3.Connection, table: str, rid: str) -> str | None:
    r = record_row(conn, table, rid)
    if r is None:
        return None
    ev = evidence(conn, table, rid)
    sid = record_source(conn, table, rid)
    src = source_info(conn, sid) if sid else None
    related = ""
    if table == "usage":
        tags = conn.execute("SELECT g.id, g.mode, g.review_state, c.pref_label, c.scheme FROM tag g JOIN concept c ON c.id = g.concept_id"
                            " WHERE g.usage_id = ? ORDER BY c.scheme, c.pref_label", (rid,)).fetchall()
        rels = conn.execute("SELECT x.* FROM relation x JOIN relation_usage ru ON ru.relation_id = x.id WHERE ru.usage_id = ?",
                            (rid,)).fetchall()
        defs = conn.execute("SELECT * FROM definition WHERE usage_id = ?", (rid,)).fetchall()
        related = related_list("Tags", [(f"/record/tag/{t['id']}", f"{t['scheme']}: {t['pref_label']} ({t['mode']})", t["review_state"]) for t in tags]) \
            + related_list("Relations", [(f"/record/relation/{x['id']}", f"{x['subject_label']} — {x['type'].replace('_', ' ')} → {x['object_label']}", x["review_state"]) for x in rels]) \
            + related_list("Definitions", [(f"/record/definition/{x['id']}", x["term"], x["review_state"]) for x in defs])
    elif table == "relation":
        uses = conn.execute("SELECT u.id, u.quote, u.speaker, u.review_state FROM usage u JOIN relation_usage ru ON ru.usage_id = u.id"
                            " WHERE ru.relation_id = ?", (rid,)).fetchall()
        related = related_list("Statements", [(f"/record/usage/{u['id']}", f"“{flat(u['quote'])[:120]}” — {u['speaker'] or 'unknown'}", u["review_state"]) for u in uses])
    elif table in ("tag", "definition"):
        u = r.get("usage_id")
        if u:
            related = related_list("Statement", [(f"/record/usage/{u}", "the statement it belongs to", None)])
    fields = "".join(f'<dt>{e(k.replace("_", " "))}</dt><dd>{e(words(table, k, v))}</dd>'
                     for k, v in r.items() if k in researcher.EDITABLE.get(table, ()) and v not in (None, ""))
    actions = ""
    if researcher.STATES.get(table):
        actions = (f'<form class="record-actions" data-table="{e(table)}" data-id="{e(rid)}">'
                   f'<button type="button" class="button" data-action="rule" data-rule="confirm">Confirm</button>'
                   f'<button type="button" class="button" data-action="rule" data-rule="reject">Reject</button>'
                   f'<button type="button" class="button quiet" data-action="rule" data-rule="dispute">Dispute</button>'
                   f'<input type="text" name="reason" placeholder="Reason (required)" autocomplete="off"></form>')
    return f"""<div class="narrow">
<header class="page-head"><p class="crumbs"><a href="/">Overview</a> / {e(TABLE_WORDS.get(table, table))}</p>
<h1>{e(TABLE_WORDS.get(table, table))} <code class="id">{e(rid)}</code></h1>
<div class="pills">{state_pills(conn, table, r)}</div></header>
<section class="panel">{source_block(src, version_id=ev and ev["passage"]["version_id"], passage_id=ev and ev["passage"]["id"])}
{quote_block(ev) if table != "asset" else ""}
<p class="reading"><span class="reading-label">Recorded</span> {reading_html(table, r)}</p>
<dl class="fields-list">{fields}</dl>{actions}</section>
{related}
<section class="panel"><h2>Decisions</h2>{history(conn, table, rid)}</section></div>"""


def related_list(title: str, rows: list[tuple[str, str, str | None]]) -> str:
    if not rows:
        return ""
    items = "".join(f'<li><a href="{e(href)}">{e(label)}</a>'
                    + (f' <span class="pill small state-{e(state)}">{e(state)}</span>' if state else "") + "</li>"
                    for href, label, state in rows)
    return f'<section class="panel"><h2>{e(title)}</h2><ul class="related">{items}</ul></section>'


def source_page(conn: sqlite3.Connection, sid: str) -> str | None:
    s = source_info(conn, sid)
    if s is None:
        return None
    versions = conn.execute("SELECT v.*, (SELECT COUNT(*) FROM passage p WHERE p.version_id = v.id) AS passages FROM source_version v"
                            " WHERE v.source_id = ? ORDER BY v.created_at", (sid,)).fetchall()
    vrows = "".join(
        f'<tr><td><a href="/text/{e(v["id"])}">{e(v["id"])}</a></td><td>{e(v["acquisition_route"].replace("_", " "))}</td>'
        f'<td>{e(v["mime_type"])}</td><td class="num">{v["passages"]}</td><td class="nowrap">{e((v["created_at"] or "")[:10])}</td>'
        f'<td>{"researcher copy" if "researcher_copy" in (v["quality_flags"] or "") else ""}</td></tr>' for v in versions)
    counts = conn.execute(
        "SELECT u.review_state, COUNT(*) FROM usage u JOIN passage p ON p.id = u.passage_id JOIN source_version v ON v.id = p.version_id"
        " WHERE v.source_id = ? AND u.found_by = 'model' GROUP BY u.review_state", (sid,)).fetchall()
    smap = researcher._speaker_state(sid)
    speakers = ""
    if smap:
        speakers = ("<h3>Speakers (named by you)</h3><ul>" + "".join(
            f"<li>{e(x['name'])}{(' — ' + e(x['role'])) if x.get('role') else ''}</li>" for x in smap["speakers"]) + "</ul>"
            + (f'<p class="muted">{e(smap["note"])}</p>' if smap.get("note") else ""))
    meta = "".join(f'<dt>{e(k)}</dt><dd>{e(s.get(k))}</dd>' for k in ("author", "publisher", "language", "country")
                   if s.get(k))
    return f"""<div class="narrow">
<header class="page-head"><p class="crumbs"><a href="/">Overview</a> / Source</p>
<h1>{e(flat(s.get("title")) or "(no title)")}</h1><p class="muted"><code>{e(sid)}</code>{(" · merged into " + e(s["merged_into"])) if s.get("merged_into") else ""}</p></header>
<section class="panel">{source_block(s, record_link=False, title=False)}<dl class="fields-list">{meta}</dl>{speakers}</section>
<section class="panel"><h2>Statements read</h2><p>{" · ".join(f"{n} {e(st)}" for st, n in counts) or "none"}</p></section>
<section class="panel"><h2>Files held</h2><div class="table-wrap"><table class="history"><thead><tr><th>Version</th><th>How</th><th>Type</th><th>Passages</th><th>Added</th><th></th></tr></thead>
<tbody>{vrows}</tbody></table></div></section>
<section class="panel"><h2>Decisions</h2>{history(conn, "source", sid)}</section></div>"""


def text_page(conn: sqlite3.Connection, version_id: str, passage_id: str | None, everything: bool = False,
              span: tuple[int, int] | None = None) -> str | None:
    v = conn.execute("SELECT * FROM source_version WHERE id = ?", (version_id,)).fetchone()
    if v is None:
        return None
    s = source_info(conn, v["source_id"])
    seq = None
    if passage_id:
        row = conn.execute("SELECT sequence FROM passage WHERE id = ? AND version_id = ?", (passage_id, version_id)).fetchone()
        seq = row[0] if row else None
    if seq is not None and not everything:
        rows = conn.execute("SELECT * FROM passage WHERE version_id = ? AND sequence BETWEEN ? AND ? ORDER BY sequence",
                            (version_id, seq - 6, seq + 6)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM passage WHERE version_id = ? ORDER BY sequence LIMIT 2000", (version_id,)).fetchall()
    total = conn.execute("SELECT COUNT(*) FROM passage WHERE version_id = ?", (version_id,)).fetchone()[0]
    paras = "".join(
        f'<section class="text-passage{" current" if p["id"] == passage_id else ""}" id="{e(p["id"])}">'
        f'<div class="text-where">{e(where(dict(p)) or "")} <span class="muted">§{p["sequence"]}</span></div>'
        f'<div class="passage-text">{_whole(p["text"], [span] if span and p["id"] == passage_id and 0 <= span[0] < span[1] <= len(p["text"]) else [])}</div></section>'
        for p in rows)
    more = "" if everything or seq is None or total <= len(rows) else \
        f'<p><a class="button quiet" href="/text/{e(version_id)}?p={e(passage_id)}&amp;all=1#{e(passage_id)}">Show all {total} passages</a></p>'
    return f"""<div class="narrow">
<header class="page-head"><p class="crumbs"><a href="/source/{e(v["source_id"])}">Source</a> / Text held</p>
<h1>Text held</h1></header>
<section class="panel">{source_block(s)}</section>
{more}<div class="text-body">{paras}</div>{more}</div>"""


def decisions_page(conn: sqlite3.Connection) -> str:
    return f"""<header class="page-head"><h1>Your decisions</h1>
<p class="lede">The last 100 decisions in your name, newest first. An undo is itself a decision; nothing is deleted.</p></header>
<section class="panel">{recent_decisions(conn, limit=100)}</section>"""


# --------------------------------------------------------------------------- pages to settle (transcription)

CHOICE_WORDS = {"first": "First model's copy", "second": "Second model's copy", "tesseract": "Tesseract's reading",
                "typed": "Typed from the scan"}


def pages_panel(conn: sqlite3.Connection) -> str:
    copies, queue = transcribe.untranscribed_copies(conn), transcribe.read_again_queue(conn)
    if not copies and not queue:
        return ""
    n = sum(len(c["pages"]) for c in copies)
    return (f'<section class="panel"><h2>Pages to settle</h2><a class="row-link" href="/transcription">'
            f'<span class="row-title">{n} page{"" if n == 1 else "s"}</span>'
            f'<span class="row-meta">left untranscribed in {len(copies)} cop{"y" if len(copies) == 1 else "ies"}'
            f' · {len(queue)} source{"" if len(queue) == 1 else "s"} waiting to be read again</span>'
            f'<span class="row-status">open the list →</span></a></section>')


def transcription_page(conn: sqlite3.Connection) -> str:
    copies, queue = transcribe.untranscribed_copies(conn), transcribe.read_again_queue(conn)
    rows = []
    for c in copies:
        s = source_info(conn, c["source_id"]) or {}
        links = " ".join(f'<a class="button quiet" href="/transcription/{e(c["version_id"])}/{n}">page {n}</a>'
                         for n in c["pages"])
        rows.append(f'<div class="settle-row"><div><div class="source-title">{e(flat(s.get("title")) or "(no title)")}</div>'
                    f'<div class="source-meta">{e(s.get("host") or "")} · {c["page_count"] or "?"} pages · '
                    f'<a href="/text/{e(c["version_id"])}">text held</a></div></div>'
                    f'<div class="settle-pages">{links}</div></div>')
    waiting = "".join(
        f'<tr><td><a href="/source/{e(q["source_id"])}">{e(flat((source_info(conn, q["source_id"]) or {}).get("title")) or q["source_id"])}</a></td>'
        f'<td class="nowrap">{e(q["stored_at"][:16].replace("T", " "))}</td><td class="nowrap">{e(q["last_read"][:16].replace("T", " "))}</td></tr>'
        for q in queue)
    return f"""<div class="narrow">
<header class="page-head"><h1>Pages to settle</h1>
<p class="lede">Pages of vision copies that no copy got right: the first model, the second model and Tesseract
all misread them, so the reviewer left them untranscribed. Nothing on such a page can be quoted until you settle
it: take the copy that is right, or type the page from the scan. The copy is then stored again in your name and
the source waits to be read again.</p></header>
<section class="panel"><h2>Left untranscribed</h2>{"".join(rows) or '<p class="muted">None.</p>'}</section>
<section class="panel"><h2>Waiting to be read again</h2>
<p class="muted">Sources whose copy changed since they were last read. The next model run reads them again
(<code>python -m archive transcribe --read-again FILE</code> writes the list for it).</p>
{('<div class="table-wrap"><table class="history"><thead><tr><th>Source</th><th>Copy stored (UTC)</th><th>Last read (UTC)</th></tr></thead>'
  f'<tbody>{waiting}</tbody></table></div>') if waiting else '<p class="muted">None.</p>'}</section></div>"""


def page_review(conn: sqlite3.Connection, version_id: str, number: int) -> str | None:
    try:
        c = transcribe.page_copies(conn, Depot(paths.data_dir()), version_id, number)
    except transcribe.TranscribeError:
        return None
    s = source_info(conn, c["source_id"])
    note = conn.execute("SELECT reason, actor_id FROM decision WHERE target_table = 'source_version' AND target_id = ?"
                        " AND action = 'propose' ORDER BY seq DESC LIMIT 1", (version_id,)).fetchone()
    copies = []
    for key in ("first", "second", "tesseract"):
        text = c.get(key)
        body = (f'<pre class="copy-text">{e(text)}</pre>' if text else '<p class="muted">Not kept, or nothing read.</p>')
        copies.append(f'<div class="copy"><label class="copy-head"><input type="radio" name="choice" value="{key}"'
                      f'{"" if text else " disabled"}> {e(CHOICE_WORDS[key])}</label>{body}'
                      + (f'<button type="button" class="button quiet" data-action="start-from" data-from="{key}">'
                         f'Correct this copy</button>' if text else "") + '</div>')
    note_html = (f'<details class="reviewer-note"><summary>Note on the stored copy ({e(note["actor_id"])})</summary>'
                 f'<p>{e(note["reason"])}</p></details>') if note else ""
    settled = "" if c["untranscribed"] else (
        '<p class="note-ok">This page is settled in the copy read now. The form below is closed.</p>')
    form = "" if not c["untranscribed"] else f"""<form class="page-confirm" data-version="{e(version_id)}" data-page="{number}">
<fieldset class="copies"><legend>Which text is the page? Choose the copy that is right word for word.</legend>
{"".join(copies)}
<div class="copy typed"><label class="copy-head"><input type="radio" name="choice" value="typed"> {e(CHOICE_WORDS["typed"])}</label>
<textarea name="text" rows="14" spellcheck="false" placeholder="Type the page as printed, or press Correct this copy above to start from one."></textarea></div>
</fieldset>
<label class="reason-field">Why (recorded with your decision)
<input type="text" name="reason" autocomplete="off" placeholder="e.g. checked against the scan; the second copy is right"></label>
<div class="form-actions"><button class="button primary" type="submit">Confirm page {number}</button>
<a class="button quiet" href="/transcription">Back to the list</a></div></form>"""
    return f"""<div class="page-settle">
<header class="page-head"><p class="crumbs"><a href="/">Overview</a> / <a href="/transcription">Pages to settle</a> / Page {number}</p>
<h1>Page {number} of {c["page_count"]}</h1>
<p class="lede">Compare each copy with the scan. A copy is right only if every word matches what is printed;
spelling slips in the original stay as printed.</p></header>
<section class="panel">{source_block(s, version_id=version_id)}
{note_html}</section>
{settled}
<div class="settle-grid">
<figure class="page-scan"><img src="/transcription/{e(version_id)}/{number}.png" alt="Page {number} of the scan">
<figcaption><a href="/transcription/{e(version_id)}/{number}.png" target="_blank" rel="noopener">Open the image on its own</a></figcaption></figure>
<div>{form or "".join(copies).replace(' name="choice"', ' disabled name="choice"')}</div>
</div></div>"""

