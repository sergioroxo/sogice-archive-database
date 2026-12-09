"""The dates screen of the researcher interface (``/dates``; W5, Sérgio 9 Dec 2026): what the sources print about
their dates, authors and publishers (rule printed/v1, ``archive/printed.py``), for him to confirm, correct or fill.

Three lists, each source in one of them:

- **To confirm**: what the rule found but could not settle (several dates, a year alone, a numeric date that reads
  both ways, the page code and the printed label disagreeing, two bylines). Nothing was changed.
- **Not found**: sources read, or held as a PDF or Word file, with no published date or no author, where the rule
  found nothing printed.
- **Drafts**: values the rule stored because the page prints them clearly, to be checked later.

A source's page shows every dated line found (its kind and precision, the line as printed, where), the bylines and
"Published by" lines, and one form. Each field he answers is a researcher decision (``printed.settle``): confirmed
as it is, corrected, filled, or "the source prints none". A field he does not tick is not answered.
"""
from __future__ import annotations

import json
import sqlite3
from urllib.parse import quote as urlquote

from . import printed
from .pages import e, flat, history, source_block, source_info

PER_PAGE = 50
LIST_WORDS = {"confirm": "To confirm", "missing": "Not found", "drafts": "Drafts"}
LIST_LEDES = {
    "confirm": "The rule found something but could not settle it: several dates, a year alone, a date that reads both "
               "ways, two bylines, the page code and the printed page disagreeing. Nothing has been changed. Confirm the "
               "proposal, correct it, or fill what is right.",
    "missing": "Sources that were read, or are held as a PDF or Word file, with no published date or no author, where "
               "nothing printed was found. Fill what the source prints, or say it prints none.",
    "drafts": "Values the rule stored because the source prints them clearly: draft values, to be checked when you have "
              "time. Each shows the line it came from.",
}
GROUP_WORDS = {"date": "Published date", "author": "Author", "publisher": "Publisher"}
WHERE_WORDS = {"text": "in the text", "page": "on the web page", "page code": "in the page code"}


def _state(d) -> dict:
    return json.loads(d["new_state"] or "{}") if d is not None else {}


def _proposal(d, group: str):
    """What a rule decision says for a group: the value drafted or proposed (None: nothing found)."""
    s = _state(d)
    if d is None:
        return None
    if d["action"] == "propose":
        return (s.get("proposed") or {}).get(printed.GROUPS[group][0])
    return s.get(printed.GROUPS[group][0])


def counts(conn: sqlite3.Connection) -> dict:
    q = printed.queue(conn)
    return {k: len(v) for k, v in q.items()}


def dates_panel(conn: sqlite3.Connection) -> str:
    """The overview's panel: how many sources wait in each list."""
    c = counts(conn)
    if not any(c.values()):
        return ""
    return (f'<section class="panel"><h2>Dates and authors</h2><a class="row-link" href="/dates">'
            f'<span class="row-title">{c["confirm"]} to confirm</span>'
            f'<span class="row-meta">{c["missing"]} with nothing found · {c["drafts"]} drafts to check later</span>'
            f'<span class="row-status">open the list →</span></a></section>')


def _value_words(group: str, value) -> str:
    if value in (None, ""):
        return "—"
    return printed.date_words(value) if group == "date" else str(value)


def _row(conn: sqlite3.Connection, which: str, item: dict) -> str:
    s = source_info(conn, item["source_id"]) or {"id": item["source_id"], "host": ""}
    if which == "missing":
        what = " and ".join({"date": "no date", "author": "no author"}[g] for g in item["lacking"])
        proposal, why = "—", "nothing printed found"
    else:
        parts, whys = [], []
        for g, d in item["groups"].items():
            parts.append(f"{GROUP_WORDS[g].lower()}: {_value_words(g, _proposal(d, g))}")
            if _state(d).get("why"):
                whys.append(_state(d)["why"])
        what = ", ".join(GROUP_WORDS[g].lower() for g in item["groups"])
        proposal, why = "; ".join(parts), "; ".join(whys) or "printed clearly"
    href = f"/dates/{urlquote(item['source_id'])}?list={which}"
    return (f'<tr><td><a href="{e(href)}">{e(flat(s.get("title")) or "(no title)")}</a>'
            f'<div class="muted small">{e(s.get("host") or "")}{" · read" if item.get("read") else ""}</div></td>'
            f'<td>{e(what)}</td><td>{e(proposal)}</td><td class="reason">{e(why)}</td></tr>')


def list_page(conn: sqlite3.Connection, which: str = "confirm", page: int = 1) -> str:
    which = which if which in printed.LISTS else "confirm"
    q = printed.queue(conn)
    items = q[which]
    pages_total = max(1, -(-len(items) // PER_PAGE))
    page = min(max(1, page), pages_total)
    shown = items[(page - 1) * PER_PAGE: page * PER_PAGE]
    current = ' aria-current="page"'
    tabs = "".join(f'<a href="/dates?list={k}"{current if k == which else ""}>{e(LIST_WORDS[k])}'
                   f' <span class="tab-n">{len(q[k])}</span></a>' for k in printed.LISTS)
    head = {"missing": "<th>Lacks</th><th></th><th></th>"}.get(which, "<th>What</th><th>Value</th><th>Why</th>")
    rows = "".join(_row(conn, which, x) for x in shown)
    pager = ""
    if pages_total > 1:
        prev_link = f'<a class="button quiet small" href="/dates?list={which}&amp;page={page - 1}">← previous</a>' if page > 1 else ""
        next_link = f'<a class="button quiet small" href="/dates?list={which}&amp;page={page + 1}">next →</a>' if page < pages_total else ""
        pager = f'<div class="pager">{prev_link}<span class="muted">page {page} of {pages_total}</span>{next_link}</div>'
    table = (f'<div class="table-wrap"><table class="history dates-list"><thead><tr><th>Source</th>{head}</tr></thead>'
             f'<tbody>{rows}</tbody></table></div>{pager}') if rows else '<p class="muted">None.</p>'
    return f"""<div class="narrow wide-ish">
<header class="page-head"><p class="crumbs"><a href="/">Overview</a> / Dates and authors</p>
<h1>Dates and authors</h1>
<p class="lede">What the sources print about themselves: the date they were published (and updated, translated …),
who wrote them, who published them. These are draft values (rule <code>{e(printed.RULE)}</code>): each of your answers
is a decision in your name, and can be undone. Read sources come first.</p></header>
<nav class="tabs" aria-label="Lists">{tabs}</nav>
<section class="panel"><p class="muted">{e(LIST_LEDES[which])}</p>{table}</section></div>"""


def _where(x: dict) -> str:
    where = WHERE_WORDS.get(x.get("located_in"), "")
    if x.get("method") == "first page":
        where = "first page"
    elif x.get("method", "").startswith("page code"):
        where = x["method"].replace("page code: ", "page code, ")
    elif x.get("method") == "'Published by' line":
        where = "'Published by' line"
    link = ""
    if x.get("located_in") == "text" and x.get("version_id"):
        link = f' · <a href="/text/{e(x["version_id"])}{("?p=" + e(x["passage_id"])) if x.get("passage_id") else ""}' \
               f'{("#" + e(x["passage_id"])) if x.get("passage_id") else ""}">in the text</a>'
    return e(where) + link


def _found_table(dates: list[dict]) -> str:
    if not dates:
        return '<p class="muted">No dated line found.</p>'
    rows = "".join(
        f'<tr><td>{e(printed.KIND_WORDS.get(x["kind"], x["kind"]))}</td>'
        f'<td class="nowrap"><b>{e(printed.date_words(x["value"]))}</b>'
        f'<div class="muted small">{e(printed.PRECISION_WORDS[x.get("precision") or printed.PRECISION[len(x["value"])]])}</div></td>'
        f'<td><q>{e(((x.get("label") + " ") if x.get("label") and not x.get("label", "").startswith("tier ") and x.get("label") not in (x.get("line") or "") else "") + flat(x.get("line") or ""))}</q>'
        + (f'<div class="muted small">{e(x["weak"])}</div>' if x.get("weak") else "")
        + (f'<div class="muted small">reads as {" or ".join(e(printed.date_words(r)) for r in x["readings"])}</div>' if x.get("readings") else "")
        + f'</td><td class="small">{_where(x)}</td></tr>' for x in dates)
    return ('<div class="table-wrap"><table class="history found"><thead><tr><th>Kind</th><th>Date</th><th>As printed</th>'
            f'<th>Where</th></tr></thead><tbody>{rows}</tbody></table></div>')


def _lines_found(decisions: list) -> str:
    """The bylines and 'Published by' lines the rule took (its standing decisions)."""
    out = []
    for g in ("author", "publisher"):
        d = next((x for x in decisions if x["actor_id"] == printed.ACTOR_ID and printed.touches(x, g)), None)
        s = _state(d)
        if s.get("line"):
            extra = ""
            if s.get("candidates"):
                extra = f'<div class="muted small">bylines: {e(" · ".join(s["candidates"]))}</div>'
            out.append(f'<li>{e(GROUP_WORDS[g])}: <q>{e(flat(s["line"]))}</q> <span class="muted small">'
                       f'{_where(s)}</span>{extra}</li>')
    return f'<ul class="found-lines">{"".join(out)}</ul>' if out else ""


def _kind_select(name: str, value: str | None) -> str:
    opts = "".join(f'<option value="{k}"{" selected" if k == value else ""}>{e(printed.KIND_WORDS[k])}</option>'
                   for k in printed.KINDS)
    return f'<select name="{e(name)}" aria-label="Kind of date">{opts}</select>'


def item_page(conn: sqlite3.Connection, sid: str, which: str | None = None) -> str | None:
    s = source_info(conn, sid)
    if s is None:
        return None
    if s.get("merged_into"):
        return (f'<section class="empty"><h1>Merged</h1><p>This source is merged into '
                f'<a href="/dates/{e(s["merged_into"])}">{e(s["merged_into"])}</a>: answer there.</p></section>')
    which = which if which in printed.LISTS else None
    decisions = printed.standing(conn, sid)
    q = printed.queue(conn)
    open_groups: dict[str, object] = {}
    for k in printed.LISTS:
        for x in q[k]:
            if x["source_id"] == sid:
                which = which or k
                open_groups.update({g: d for g, d in x["groups"].items()})
                for g in x.get("lacking", []):
                    open_groups.setdefault(g, None)
    for g in printed.GROUPS:                       # a draft or proposal still open counts even off this list
        own = printed.owner(decisions, g)
        if own is not None and own["actor_id"] == printed.ACTOR_ID:
            open_groups.setdefault(g, own)
    items = q.get(which or "confirm", [])
    ids = [x["source_id"] for x in items]
    after = ids[ids.index(sid) + 1] if sid in ids and ids.index(sid) + 1 < len(ids) else None
    next_url = f"/dates/{urlquote(after)}?list={which}" if after else f"/dates?list={which or 'confirm'}"
    dates = printed.source_dates(conn, sid)

    def notes(group: str) -> str:
        d = open_groups.get(group)
        st = _state(d)
        if d is None:
            if group in open_groups:
                return '<p class="field-note">Nothing printed was found. Fill it from the source, or tick “prints none”.</p>'
            return ""
        if d["actor_kind"] == "researcher":
            return ""
        if d["action"] == "propose":
            return f'<p class="field-note warn">Not clear: {e(st.get("why") or "")}.</p>'
        why = f" ({e(st['why'])})" if st.get("why") else ""
        return f'<p class="field-note">Draft from the line <q>{e(flat(st.get("line") or ""))}</q>{why}.</p>'

    hint = ' <span class="muted small">tick to answer this too</span>'

    def fieldset(group: str, inner: str) -> str:
        on = group in open_groups
        return (f'<fieldset class="settle-group" data-group="{group}"{"" if on else " disabled"}>'
                f'<legend><label class="check"><input type="checkbox" name="answer" value="{group}"{" checked" if on else ""}>'
                f' {e(GROUP_WORDS[group])}</label>'
                f'{"" if on else hint}</legend>'
                f'{notes(group)}{inner}</fieldset>')

    def value_for(group: str) -> str:
        d = open_groups.get(group)
        if d is not None and d["actor_id"] == printed.ACTOR_ID and d["action"] == "propose":
            v = _proposal(d, group)
            return v or ""
        return s.get(printed.GROUPS[group][0]) or ""

    others, kept = [], set()
    for x in dates:       # one row per kind and date: the page code often gives one date in two places
        if x["kind"] != "published" and (x["kind"], x["value"]) not in kept:
            kept.add((x["kind"], x["value"]))
            others.append(x)
    other_rows = "".join(
        f'<tr class="date-row" data-extra="{e(json.dumps({k: v for k, v in x.items() if k not in ("kind", "value", "precision")}))}">'
        f'<td>{_kind_select("kind", x["kind"])}</td>'
        f'<td><input type="text" name="value" value="{e(x["value"])}" aria-label="Date" autocomplete="off"></td>'
        f'<td class="small"><q>{e(flat(x.get("line") or ""))[:120]}</q></td>'
        f'<td><label class="check small"><input type="checkbox" name="drop"> not a date of this source</label></td></tr>'
        for x in others)
    other_rows += (f'<tr class="date-row"><td>{_kind_select("kind", "updated")}</td>'
                   f'<td><input type="text" name="value" value="" placeholder="add a date" aria-label="Date" autocomplete="off"></td>'
                   f'<td></td><td></td></tr>')
    certainty = s.get("published_date_certainty")
    date_inner = f"""<div class="field-row"><label class="field">Date published
<input type="text" name="date" value="{e(value_for("date"))}" placeholder="2022, 2022-10 or 2022-10-03" autocomplete="off"></label>
<label class="field">How sure
<select name="certainty"><option value="exact">as printed</option><option value="approximate"{" selected" if certainty == "approximate" else ""}>approximate</option></select></label>
<label class="check"><input type="checkbox" name="none-date"{" checked" if certainty == "unknown" else ""}> The source prints no date</label></div>
<p class="muted small">Only as precise as printed: “October 2022” is <code>2022-10</code>, a year alone is <code>2022</code>.</p>
<details class="other-dates"{" open" if any(x["kind"] != "published" for x in dates) else ""}><summary>Other dates it prints (updated, translated …)</summary>
<div class="table-wrap"><table class="history dates-other"><tbody>{other_rows}</tbody></table></div></details>"""
    author_inner = f"""<div class="field-row"><label class="field wide">Author
<input type="text" name="author" value="{e(value_for("author"))}" placeholder="Jane Doe; John Smith" autocomplete="off"></label>
<label class="check"><input type="checkbox" name="none-author"> The source prints no author</label></div>
<p class="muted small">Names as printed, separated by “; ”.</p>"""
    publisher_inner = f"""<div class="field-row"><label class="field wide">Publisher
<input type="text" name="publisher" value="{e(value_for("publisher"))}" autocomplete="off"></label></div>"""
    crumbs = (f'<a href="/">Overview</a> / <a href="/dates">Dates and authors</a>'
              + (f' / <a href="/dates?list={which}">{e(LIST_WORDS[which])}</a>' if which else ""))
    position = f'{ids.index(sid) + 1} of {len(ids)}' if sid in ids else ""
    return f"""<div class="narrow">
<header class="page-head"><p class="crumbs">{crumbs}</p>
<h1>{e(flat(s.get("title")) or "(no title)")}</h1><p class="muted">{e(position)}</p></header>
<section class="panel">{source_block(s)}</section>
<section class="panel"><h2>What the source prints</h2>{_found_table(dates)}{_lines_found(decisions)}</section>
<form class="dates-settle panel" data-source="{e(sid)}" data-next="{e(next_url)}">
<h2>Your answer</h2>
{fieldset("date", date_inner)}
{fieldset("author", author_inner)}
{fieldset("publisher", publisher_inner)}
<label class="reason-field">Why (recorded with your decision)
<input type="text" name="reason" value="Checked against the source." autocomplete="off"></label>
<div class="form-actions"><button class="button primary" type="submit">Save and next</button>
<a class="button quiet" href="{e(next_url)}">Skip</a></div></form>
<section class="panel"><h2>Decisions on this source</h2>{history(conn, "source", sid)}</section></div>"""


def answer(conn: sqlite3.Connection, body: dict) -> list[str]:
    """One saved form: {"source", "reason", "date": {...}|absent, "author": {...}|absent, "publisher": {...}|absent}."""
    def part(name):
        value = body.get(name)
        return value if isinstance(value, dict) else None
    date = part("date")
    if date is not None and not isinstance(date.get("dates", []), list):
        raise printed.PrintedError("dates must be a list")
    return printed.settle(conn, str(body.get("source") or ""), reason=str(body.get("reason") or ""), date=date,
                          author=part("author"), publisher=part("publisher"))
