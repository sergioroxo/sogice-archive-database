"""What a source prints about itself: its dates, its author, its publisher (rule printed/v1; W5, Sérgio 9 Dec 2026).

The week-2 sample found dates and authors printed on the page but missing or wrong in the archive
(``data/review/researcher/week-02-findings.md``, finding 4): PDFs and Word files got no date at all (htmldate
reads web pages only), a web page's stored date was often its "modified" date, and ``archive authors`` never
read a printed "Author:" or "By" line. Software only, no model; docs/PRINTED.md:

- **Dates.** On the first page of a PDF or Word file (or of the transcribed copy of a scan): a date printed on
  a line of its own, perhaps after a label ("Published", "Updated", "Fecha", "Translated" …), a place
  ("Geneva, 3 May 2020") or a weekday. On a web page: the dates its code declares (``datePublished``,
  ``dateModified``, ``article:published_time`` …) and the labelled dates it prints ("Published: Dec 10, 2018").
  Each date keeps its kind (published, updated, translated, submitted, accepted, adopted, copyright, accessed)
  and its precision: "October 2022" is 2022-10, "2021" is 2021; a day is never invented. The published date is
  preferred over the updated one.
- **Authors.** A printed "Author:", "By" or "Written by" line (and its Spanish, Portuguese, French, German …
  forms) with a person's name, on a document's first page or in a web page's frame, for a source without one.
- **Publisher.** A "Published by …" line in a document, for a source without a publisher.

What is clear is stored as a draft: an ``edit`` decision on the source by ``rule:printed/v1``, with the line it
came from, the copy and the span (a date's certainty is ``inferred``). What is not clear (several dates or
names, a year alone, a numeric date that reads both ways, the page code and the printed label disagreeing, an
updated date only) is a ``propose`` decision that changes nothing. Both wait in the researcher app (``/dates``,
``archive/printed_view.py``), with the sources where nothing was found, for Sérgio to confirm, correct or fill:
each answer is a researcher decision (``settle``). A field he settled, an author or publisher already there, and
a date with certainty ``exact`` (a DOI record, an upload date) are never changed by the rule.

Every dated line found is kept, with its kind and precision, in the decision's ``dates``; ``source_dates`` gives
a source's standing list (his, once he has answered). Sources whose author changes must be read again (the
readers see the author): the run lists them (``read_again``); they are not read here.
"""
from __future__ import annotations

import html
import json
import re
import sqlite3
import time
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from . import paths
from .db import canonical_json, read_copy_sql, record_decision, utc_now

RULE = "printed/v1"
ACTOR_ID = f"rule:{RULE}"
RESEARCHER = "sergio"
FIRST_PAGE_CHARS = 3000
MIN_YEAR = 1900
GROUPS = {"date": ("published_date", "published_date_certainty"), "author": ("author",), "publisher": ("publisher",)}
KINDS = ("published", "updated", "translated", "submitted", "accepted", "adopted", "copyright", "accessed")
KIND_WORDS = {"published": "published", "updated": "updated", "translated": "translated", "submitted": "submitted",
              "accepted": "accepted", "adopted": "adopted or approved", "copyright": "copyright",
              "accessed": "accessed or printed"}
PRECISION = {4: "year", 7: "month", 10: "day"}
PRECISION_WORDS = {"year": "year only", "month": "month and year", "day": "day, month and year"}
CERTAINTIES = ("exact", "approximate")     # what the researcher may give; the rule's drafts are 'inferred'

# --------------------------------------------------------------------------- words

_MONTH_WORDS = {
    1: "january jan janv enero ene janeiro janvier januar jänner gennaio gen januari",
    2: "february feb febr febrero fevereiro fev février fevrier févr fevr februar febbraio februari",
    3: "march mar marzo março marco mars märz maerz mrz maart marts",
    4: "april apr abril abr avril avr aprile",
    5: "may mayo maio mai maggio mag mei maj",
    6: "june jun junio junho juin juni giugno giu",
    7: "july jul julio julho juillet juil juli luglio lug",
    8: "august aug agosto ago août aout augustus augusti",
    9: "september sep sept septiembre setiembre setembro set septembre settembre",
    10: "october oct octubre outubro out octobre oktober okt ottobre ott",
    11: "november nov noviembre novembro novembre",
    12: "december dec diciembre dic dezembro dez décembre decembre déc dezember dicembre desember",
}
MONTHS = {w: n for n, words in _MONTH_WORDS.items() for w in words.split()}
_WEEKDAYS = ("monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat sun "
             "lunes martes miércoles miercoles jueves viernes sábado sabado domingo segunda-feira terça-feira "
             "terca-feira quarta-feira quinta-feira sexta-feira lundi mardi mercredi jeudi vendredi samedi dimanche "
             "montag dienstag mittwoch donnerstag freitag samstag sonntag lunedì martedì mercoledì giovedì venerdì")
_SEASONS = "spring summer autumn fall winter primavera verano verão verao otoño otono outono invierno inverno " \
           "printemps été ete automne hiver frühling sommer herbst"
LABELS = {
    "published": "published | published on | publication date | date of publication | date published | first published "
                 "| posted | posted on | issued | date issued | release date | released | date | dated | publicado "
                 "| publicada | publicado el | publicado em | fecha de publicación | fecha de publicacion | fecha | data "
                 "| data de publicação | data de publicacao | publié | publiée | publié le | publiée le | date de publication "
                 "| parution | veröffentlicht | veröffentlicht am | erschienen | datum | pubblicato | pubblicato il "
                 "| data di pubblicazione | gepubliceerd | gepubliceerd op | publisert | publicerad | udgivet",
    "updated": "updated | updated on | last updated | last update | modified | last modified | revised | last revised "
               "| revision | reviewed | last reviewed | actualizado | actualizada | actualizado el | última actualización "
               "| ultima actualizacion | atualizado | atualizada | atualizado em | última atualização "
               "| ultima atualizacao | mis à jour | mis à jour le | mise à jour | dernière mise à jour | aktualisiert "
               "| aktualisiert am | zuletzt aktualisiert | aggiornato | aggiornato il | bijgewerkt | oppdatert "
               "| uppdaterad | opdateret",
    "translated": "translated | translation | traducido | traducción | traduccion | traduzido | tradução | traducao "
                  "| traduit | traduction | übersetzt | tradotto | vertaald",
    "submitted": "submitted | received | presented | filed | enviado | recibido | presentado | recebido | apresentado "
                 "| soumis | reçu | présenté | eingereicht",
    "accepted": "accepted | aceptado | aceito | aceite | accepté | angenommen",
    "adopted": "adopted | approved | enacted | signed | aprobado | aprobada | adoptado | adoptada | aprovado | aprovada "
               "| adopté | adoptée | approuvé | verabschiedet | beschlossen",
    "copyright": "© | copyright | copyright © | (c)",
    "accessed": "accessed | accessed on | retrieved | retrieved on | downloaded | downloaded on | printed | printed on "
                "| consultado | consultado el | consultado em | acceso | consulté | consulté le | abgerufen | abgerufen am",
}
LABEL_KIND = {p.strip(): kind for kind, phrases in LABELS.items() for p in phrases.split("|")}


def _alternation(words) -> str:
    return "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in sorted(set(words), key=len, reverse=True))


_MON = _alternation(MONTHS)
_LABEL = re.compile(rf"^(?P<label>{_alternation(LABEL_KIND)})(?![\w])\s*(?:[:：]\s*|[-–—]\s+)?"
                    rf"(?:(?:on|el|em|le|am|il|op|the)\s+)?", re.I)
_LABEL_ONLY = re.compile(rf"^(?P<label>{_alternation(LABEL_KIND)})\s*[:：]?$", re.I)
_WEEKDAY = re.compile(rf"^(?:{_alternation(_WEEKDAYS.split())})\.?,?\s+", re.I)
_PLACE = re.compile(r"^(?P<place>[A-ZÀ-ÖØ-Þ][\w.'’-]*(?:\s+(?:de\s+|da\s+|do\s+|del\s+)?[A-ZÀ-ÖØ-Þ][\w.'’-]*){0,2}),\s*")
_ARTICLE = re.compile(r"^(?:the|le|el|o|den|der|il)\s+", re.I)
_TIME = re.compile(r"\s*(?:,|at|à|às|as|a\s+las|um|-|–|—)?\s*\d{1,2}[:h.]\d{2}(?:[:.]\d{2})?\s*(?:[ap]\.?\s?m\.?)?"
                   r"(?:\s*(?:\(?[A-Z]{2,5}\)?|[+-]\d{2}:?\d{2}))?$", re.I)
_D_M_Y = re.compile(rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th|º|°|ª|er)?\.?(?:\s+of|\s+de)?[\s-]*(?P<m>{_MON})\.?,?"
                    rf"(?:\s+de|\s+del)?[\s-]*(?P<y>\d{{4}})", re.I)
_M_D_Y = re.compile(rf"(?P<m>{_MON})\.?\s*(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>\d{{4}})", re.I)
_M_Y = re.compile(rf"(?P<m>{_MON})\.?,?(?:\s+de|\s+del|\s+of)?\s*(?P<y>\d{{4}})", re.I)
_ISO = re.compile(r"(?P<y>\d{4})(?P<s>[-/.])(?P<m>\d{1,2})(?P=s)(?P<d>\d{1,2})")
_NUM = re.compile(r"(?P<a>\d{1,2})(?P<s>[-/.])(?P<b>\d{1,2})(?P=s)(?P<y>\d{4})")
_YM = re.compile(r"(?P<y>\d{4})-(?P<m>\d{2})|(?P<m2>\d{1,2})/(?P<y2>\d{4})")
_Y = re.compile(r"(?P<y>\d{4})")
_SEASON = re.compile(rf"(?P<season>{_alternation(_SEASONS.split())})(?:\s+of|\s+de)?\s+(?P<y>\d{{4}})", re.I)
_NUMERIC_ANYWHERE = re.compile(r"(?<![\d/.-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?![\d/.-])")
_SEGMENTS = re.compile(r"\s*[|•·;]\s*|\t+|\s{3,}")


# --------------------------------------------------------------------------- dates

@dataclass
class Found:
    """A date printed (or declared in page code) on a copy, located there."""
    kind: str
    value: str                  # YYYY, YYYY-MM or YYYY-MM-DD: a day is never invented
    line: str                   # the line (segment) as printed, or the page-code snippet
    label: str | None = None    # the label as printed ("Published:", "Fecha")
    weak: str | None = None     # why this date alone is not clear
    readings: list = field(default_factory=list)   # a numeric date that reads both ways
    version_id: str | None = None
    located_in: str = "text"    # 'text' (the copy's text) | 'page' (a web page's printed frame) | 'page code'
    method: str = "first page"
    char_start: int | None = None
    char_end: int | None = None
    passage_id: str | None = None
    utc: str | None = None      # the date as written in UTC, when the site's own time gives another (local_time)

    @property
    def precision(self) -> str:
        return PRECISION[len(self.value)]

    def as_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if v not in (None, [], "")}
        d["precision"] = self.precision
        return d


def _valid(y: int, m: int | None = None, d: int | None = None, limit: date | None = None) -> str | None:
    """The ISO value, or None for an impossible date, one before 1900 or after the copy was made."""
    limit = limit or date.today()
    try:
        if d is not None:
            day = date(y, m, d)
            return day.isoformat() if y >= MIN_YEAR and day <= limit else None
        if m is not None:
            return f"{y:04d}-{m:02d}" if 1 <= m <= 12 and y >= MIN_YEAR and (y, m) <= (limit.year, limit.month) else None
    except ValueError:
        return None
    return f"{y:04d}" if MIN_YEAR <= y <= limit.year else None


def numeric_order(text: str) -> str | None:
    """How the numeric dates of a page are written, from those that read only one way: 'dmy' (25/12/2020),
    'mdy' (12/25/2020), or None (no evidence, or both)."""
    seen = set()
    for a, sep, b, _ in _NUMERIC_ANYWHERE.findall(text):
        a, b = int(a), int(b)
        if a > 12 and b <= 12:
            seen.add("dmy")
        elif b > 12 and a <= 12:
            seen.add("mdy")
    return seen.pop() if len(seen) == 1 else None


def parse_core(s: str, *, order: str | None = None, limit: date | None = None, labelled: bool = False):
    """A date that is the whole of ``s``: (value, weak, readings) or None."""
    s = s.strip()
    for rx in (_D_M_Y, _M_D_Y):
        m = rx.fullmatch(s)
        if m:
            v = _valid(int(m["y"]), MONTHS[m["m"].casefold()], int(m["d"]), limit)
            return (v, None, []) if v else None
    m = _M_Y.fullmatch(s)
    if m:
        v = _valid(int(m["y"]), MONTHS[m["m"].casefold()], None, limit)
        return (v, None, []) if v else None
    m = _ISO.fullmatch(s)
    if m:
        v = _valid(int(m["y"]), int(m["m"]), int(m["d"]), limit)
        return (v, None, []) if v else None
    m = _NUM.fullmatch(s)
    if m:
        a, b, y = int(m["a"]), int(m["b"]), int(m["y"])
        if a == b or a > 12 or m["s"] == "." or (order == "dmy" and b <= 12):
            v = _valid(y, b, a, limit) if a <= 31 else None
            if a <= 12 and b > 12:
                v = _valid(y, a, b, limit)
            return (v, None, []) if v else None
        if b > 12 or order == "mdy":
            v = _valid(y, a, b, limit)
            return (v, None, []) if v else None
        readings = [x for x in (_valid(y, a, b, limit), _valid(y, b, a, limit)) if x]
        if len(readings) == 1:
            return readings[0], None, []
        v = _valid(y, None, None, limit)
        return (v, "a numeric date that reads both ways (day/month or month/day)", readings) if v else None
    if labelled:
        m = _YM.fullmatch(s)
        if m:
            v = _valid(int(m["y"] or m["y2"]), int(m["m"] or m["m2"]), None, limit)
            return (v, None, []) if v else None
    m = _SEASON.fullmatch(s)
    if m:
        v = _valid(int(m["y"]), None, None, limit)
        return (v, f"a season ({m['season']}) and a year", []) if v else None
    m = _Y.fullmatch(s)
    if m:
        v = _valid(int(m["y"]), None, None, limit)
        return (v, None if labelled else "a year alone on a line", []) if v else None
    return None


def parse_segment(text: str, *, order: str | None = None, limit: date | None = None,
                  label: tuple[str, str] | None = None) -> dict | None:
    """A date printed alone in ``text`` (one segment of a line), perhaps after a label, a place, a weekday, and
    before a time: {"kind", "label", "value", "weak", "readings", "time"}, or None. ``label``: (kind, label) of a
    label printed alone just before."""
    s = text.strip()
    if s[:1] in "([" and s[-1:] in ")]":
        s = s[1:-1]
    s = s.strip(" .,;:*")
    kind = lab = None
    m = _LABEL.match(s)
    if m and m.end() < len(s):
        lab = m["label"]
        kind = LABEL_KIND[re.sub(r"\s+", " ", lab.casefold())]
        s = s[m.end():].strip(" ,:")
    elif label:
        kind, lab = label
    s = _WEEKDAY.sub("", s, count=1)
    has_time = False
    t = _TIME.search(s)
    if t and t.start() > 0:
        s, has_time = s[:t.start()].strip(" ,"), True
    for n, attempt in enumerate((s, _PLACE.sub("", s, count=1))):
        attempt = _WEEKDAY.sub("", _ARTICLE.sub("", attempt, count=1), count=1)
        got = parse_core(attempt, order=order, limit=limit, labelled=kind is not None)
        if got and n == 1 and len(got[0]) == 4:
            got = None             # "(Dreger, 2012)" is a citation, not a dateline: a place needs a month
        if got:
            value, weak, readings = got
            if has_time and not kind:
                weak = weak or "a date with a time (a print or download stamp?)"
            return {"kind": kind or "published", "label": lab, "value": value, "weak": weak, "readings": readings,
                    "labelled": kind is not None}
        if not _PLACE.match(s):
            break
    return None


def label_only(text: str) -> tuple[str, str] | None:
    """A label printed alone ("Published:", "Fecha"), whose date is on the next line."""
    m = _LABEL_ONLY.match(text.strip().strip("*"))
    if not m:
        return None
    return LABEL_KIND[re.sub(r"\s+", " ", m["label"].casefold())], m["label"]


def lines_with_offsets(text: str, base: int = 0):
    """(line, start) for each line of ``text``; ``start`` is the offset in the copy (``base`` added)."""
    pos = 0
    for line in text.split("\n"):
        yield line, base + pos
        pos += len(line) + 1


def segments(line: str, start: int):
    """The parts of a line between separators (| • · ; tabs, wide gaps), each with its offset."""
    pos = 0
    for m in _SEGMENTS.finditer(line):
        if m.start() > pos:
            yield line[pos:m.start()], start + pos
        pos = m.end()
    if pos < len(line):
        yield line[pos:], start + pos


def dates_in_lines(lines, *, order: str | None = None, limit: date | None = None, labelled_only: bool = False,
                   method: str = "first page", located_in: str = "text") -> list[Found]:
    """Dates printed alone on lines [(text, start[, end])]: a label alone takes the date on the next line."""
    out, pending = [], None
    for item in lines:
        line, start = item[0], item[1]
        if not line.strip():
            continue
        lone = label_only(line)
        if lone:
            pending = lone
            continue
        for seg, seg_start in segments(line, start):
            got = parse_segment(seg, order=order, limit=limit, label=pending)
            if not got or (labelled_only and not got["labelled"]):
                continue
            lead = len(seg) - len(seg.lstrip())
            text = seg.strip()
            end = item[2] if len(item) > 2 else seg_start + lead + len(text)
            out.append(Found(kind=got["kind"], value=got["value"], line=text, label=got["label"], weak=got["weak"],
                             readings=got["readings"], located_in=located_in, method=method,
                             char_start=seg_start + lead if len(item) <= 2 else start, char_end=end))
        pending = None
    return out


# --------------------------------------------------------------------------- web pages: the printed frame

_SKIP = re.compile(r"<!--.*?-->|<(script|style|noscript|template|svg|select|nav|aside|head|button)\b[^>]*>.*?</\1\s*>"
                   r"|<[^>]*>|[^<]+", re.I | re.S)
_BLOCK = re.compile(r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|td|th|table|section|article|header|footer|main|blockquote|pre"
                    r"|dt|dd|dl|figure|figcaption|form|hr|address|time|label|summary|details)\b", re.I)
_WAYBACK = re.compile(r"<!-- BEGIN WAYBACK TOOLBAR INSERT -->.*?<!-- END WAYBACK TOOLBAR INSERT -->", re.S)


def page_lines(page: str) -> list[tuple[str, int, int]]:
    """The printed lines of a web page (scripts, menus, sidebars and the head left out): (text, start, end), the
    offsets those of the text in the page's code, so a match is located there."""
    toolbar = _WAYBACK.search(page)
    skip_to = toolbar.span() if toolbar else (-1, -1)
    lines, cur = [], []

    def flush():
        if cur:
            text = re.sub(r"\s+", " ", " ".join(t for t, _, _ in cur)).strip()
            if text:
                lines.append((text, cur[0][1], cur[-1][2]))
            cur.clear()
    for m in _SKIP.finditer(page):
        if skip_to[0] <= m.start() < skip_to[1]:
            continue
        token = m.group(0)
        if token.startswith("<"):
            if m.group(1) or _BLOCK.match(token):
                flush()
            continue
        text = html.unescape(token)
        if text.strip():
            lead = len(token) - len(token.lstrip())
            cur.append((text.strip(), m.start() + lead, m.start() + len(token.rstrip())))
    flush()
    return lines


def web_printed_dates(page: str, limit: date | None = None) -> list[Found]:
    """Labelled dates in a web page's printed frame ("Published: Dec 10, 2018", "Updated:" alone then the date).
    An unlabelled date on a web page is left alone: archive menus and related posts print many."""
    lines = page_lines(page)
    order = numeric_order(" ".join(t for t, _, _ in lines[:400]))
    return dates_in_lines(lines, order=order, limit=limit, labelled_only=True, method="printed label",
                          located_in="page")


# --------------------------------------------------------------------------- web pages: the page code

_META = re.compile(r"<meta\b[^>]*>", re.I | re.S)
_ATTR = re.compile(r"([\w:.-]+)\s*=\s*(['\"])(.*?)\2", re.S)
_LDJSON = re.compile(r"<script\b[^>]*application/ld\+json[^>]*>(.*?)</script\s*>", re.I | re.S)
_TIME_TAG = re.compile(r"<time\b[^>]*>", re.I)
# (key, kind, tier): a lower tier is preferred; within the best tier present the values must agree
CODE_META = {
    "article:published_time": ("published", 1), "og:article:published_time": ("published", 1),
    "citation_publication_date": ("published", 2), "citation_date": ("published", 2),
    "citation_online_date": ("published", 2), "datepublished": ("published", 2),
    "dc.date.issued": ("published", 3), "dcterms.issued": ("published", 3), "dc.date": ("published", 3),
    "dcterms.date": ("published", 3), "dcterms.created": ("published", 3), "publish-date": ("published", 3),
    "publish_date": ("published", 3), "pubdate": ("published", 3), "parsely-pub-date": ("published", 3),
    "sailthru.date": ("published", 3), "date": ("published", 4),
    "article:modified_time": ("updated", 1), "og:updated_time": ("updated", 1), "datemodified": ("updated", 2),
    "dcterms.modified": ("updated", 3), "dc.date.modified": ("updated", 3), "last-modified": ("updated", 3),
}
ARTICLE_TYPES = frozenset({"article", "newsarticle", "blogposting", "scholarlyarticle", "report", "opinionnewsarticle",
                           "analysisnewsarticle", "reportagenewsarticle", "reviewnewsarticle", "backgroundnewsarticle",
                           "socialmediaposting", "creativework", "book", "chapter", "techarticle", "posting",
                           "videoobject", "podcastepisode", "legislation", "event"})
PAGE_TYPES = frozenset({"webpage", "itempage", "medicalwebpage", "aboutpage", "faqpage", "qapage", "profilepage"})


def code_value(raw: str, limit: date | None = None) -> str | None:
    """The date in a page-code value: ISO ("2023-12-12T22:00:00+00:00" → 2023-12-12, the date as written), or a
    written date ("Tue, 03 Mar 2020 10:00:00 GMT")."""
    raw = (raw or "").strip()
    m = re.match(r"(\d{4})(?:[-/](\d{1,2})(?:[-/](\d{1,2}))?)?(?=$|[T\s])", raw)
    if m:
        y, mo, d = int(m[1]), m[2] and int(m[2]), m[3] and int(m[3])
        return _valid(y, mo or None, d or None, limit)
    got = parse_segment(re.sub(r"\s+\d{1,2}:\d{2}.*$", "", raw), limit=limit)
    return got["value"] if got and not got["weak"] else None


def _node_types(node: dict) -> set[str]:
    t = node.get("@type")
    return {str(x).casefold() for x in (t if isinstance(t, list) else [t]) if x}


def code_dates(page: str, limit: date | None = None) -> list[Found]:
    """The dates a web page's code declares, each with its tier in ``method`` ("page code: datePublished, …")."""
    out = []

    def add(kind, raw, tier, how, start, end):
        value = code_value(raw, limit)
        if value:
            out.append(Found(kind=kind, value=value, line=page[start:end][:300], located_in="page code",
                             method=f"page code: {how}", char_start=start, char_end=end, label=f"tier {tier}"))
    for tag in _META.finditer(page):
        attrs = {}
        for a in _ATTR.finditer(tag.group(0)):
            attrs[a.group(1).casefold()] = (a.group(3), tag.start() + a.start(3), tag.start() + a.end(3))
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or (None,))[0]
        if key and "content" in attrs and key.casefold().strip() in CODE_META:
            kind, tier = CODE_META[key.casefold().strip()]
            value, start, end = attrs["content"]
            add(kind, value, tier, key.strip(), start, end)
    for block in _LDJSON.finditer(page):
        try:
            data = json.loads(block.group(1), strict=False)
        except ValueError:
            continue
        nodes: list[dict] = []

        def walk(x):
            if isinstance(x, dict):
                nodes.append(x)
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(data)
        for node in nodes:
            types = _node_types(node)
            tier = 0 if types & ARTICLE_TYPES else 2 if types & PAGE_TYPES else None
            if tier is None:
                continue
            for key, kind in (("datePublished", "published"), ("uploadDate", "published"), ("dateCreated", "published"),
                              ("dateModified", "updated")):
                raw = node.get(key)
                if not isinstance(raw, str):
                    continue
                start = page.find(raw, block.start(1), block.end(1))
                start, end = (start, start + len(raw)) if start >= 0 else (block.start(1), block.end(1))
                add(kind, raw, tier + (1 if key == "dateCreated" else 0), f"{key} ({'/'.join(sorted(types))})",
                    start, end)
    for tag in _TIME_TAG.finditer(page):
        attrs = {a.group(1).casefold(): (a.group(3), tag.start() + a.start(3), tag.start() + a.end(3))
                 for a in _ATTR.finditer(tag.group(0))}
        if "datetime" not in attrs:
            continue
        marks = " ".join(attrs.get(k, ("",))[0].casefold() for k in ("itemprop", "class"))
        kind = "updated" if re.search(r"modified|updated", marks) else \
            "published" if re.search(r"published|entry-date|post-date|pubdate", marks) else None
        if kind:
            value, start, end = attrs["datetime"]
            add(kind, value, 3, "time element", start, end)
    return local_time(out)


_STAMP = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})", re.I)


def _moment(raw: str) -> tuple[datetime, int] | None:
    """A timestamp with an offset: the moment (in UTC) and the offset in minutes."""
    m = _STAMP.fullmatch((raw or "").strip())
    if not m:
        return None
    offset = 0 if m[7].upper() == "Z" else (-1 if m[7][0] == "-" else 1) * (int(m[7][1:3]) * 60 + int(m[7][-2:]))
    try:
        written = datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]), int(m[6] or 0))
    except ValueError:
        return None
    return written - timedelta(minutes=offset), offset


def local_time(found: list[Found]) -> list[Found]:
    """A page's code often gives one moment twice: in UTC ("2013-10-03T02:17:07+00:00", article:published_time)
    and in the site's own time ("2013-10-02T21:17:07-05:00", the time element). The date the page prints is the
    local one, so a UTC value of the same moment takes the local value's date."""
    local = {}
    for f in found:
        got = _moment(f.line)
        if got and got[1] != 0:
            local.setdefault((f.kind, got[0]), f)
    for f in found:
        got = _moment(f.line)
        twin = got and got[1] == 0 and local.get((f.kind, got[0]))
        if twin and twin.value != f.value:
            f.utc, f.value = f.value, twin.value
            f.method += f" (in the site's time: {twin.line})"
    return found


# --------------------------------------------------------------------------- authors and publishers

_BYLINE = re.compile(r"^(?P<label>by|written\s+by|posted\s+by|author|authors|autor|autora|autores|auteur|auteure|auteurs"
                     r"|autore|autori|auteur\(s\)|author\(s\)|escrito\s+por|escrita\s+por|écrit\s+par|ecrit\s+par|por|par|von"
                     r"|door|av|af)\s*(?::\s*|\s+)(?P<names>.+)$", re.I)
_BYLINE_ALONE = re.compile(r"^(?:by|written\s+by|author|authors|autor|autora|autores|auteur|auteurs|autore|autori"
                           r"|author\(s\)|auteur\(s\)|escrito\s+por|por|par|von)\s*:?$", re.I)
_NAMES_END = re.compile(r"\s+[|•·]\s*|\s+[-–—]\s+|\s{2,}|\s+(?:on|el|em|le|am|il|op|in)\s+(?=\S*\d)|,\s*(?=\S*\d)"
                        r"|\s+(?:published|updated|posted|publicado|atualizado|actualizado|publié)\b"
                        r"|\s+\w+:(?=\s|$)", re.I)   # a next field ("Kris Olsen (Author) Format: Paperback")
_PARTICLES = frozenset({"van", "von", "de", "da", "do", "dos", "das", "del", "della", "di", "du", "le", "la", "bin", "al",
                        "y", "e", "ter", "ten", "den", "der", "op", "zu", "st.", "mac", "mc"})
# Words that make a "By …" line a menu, a heading or a sentence, not a person's name ("By Sitting Date Plenary").
NOT_NAMES = frozenset({
    "date", "sitting", "plenary", "category", "categories", "topic", "topics", "tag", "tags", "subject", "title",
    "name", "search", "sort", "filter", "type", "year", "month", "day", "week", "region", "country", "language",
    "most", "recent", "popular", "newest", "oldest", "relevance", "email", "phone", "post", "posts", "read", "more",
    "share", "print", "click", "here", "using", "following", "clicking", "signing", "continuing", "default", "request",
    "order", "section", "chapter", "page", "pages", "law", "act", "court", "god", "jesus", "christ", "lord",
    "alone", "spirit", "holy", "video", "audio", "photo", "photos", "image", "images", "getty", "shutterstock",
    "way", "means", "far", "now", "then", "design", "designed", "powered",
    "theme", "wordpress", "created", "developed", "hosting", "issue", "volume", "edition", "number", "keyword",
    "keywords", "author", "authors", "editor", "editors", "staff", "contributors", "contributor", "writers", "team", "admin", "guest", "anonymous", "unknown", "news",
    "media", "press", "release", "statement", "report", "office", "department", "minister", "ministry", "committee",
    "council", "government", "parliament", "commission", "agency", "society", "church", "ministries", "foundation",
    "translated", "illustrated", "photographed", "edited", "reviewed", "approved", "presented", "submitted",
    "format", "paperback", "hardcover", "kindle", "ebook"})


DETERMINERS = frozenset({"the", "this", "that", "these", "those", "our", "his", "her", "their", "its", "my", "your",
                         "all", "any", "some", "each", "every", "a", "an", "one", "many", "most", "other"})


def _before_place(text: str) -> str:
    """The name part up to a role or degree and what follows it: "N. E. Whitehead, Ph.D., Lower Hutt, New
    Zealand" is "N. E. Whitehead, Ph.D." (the place is not a second name); a part opening with "and" after the
    role names another person and is kept ("Jane Doe, PhD, and John Smith")."""
    from .authors import ROLE_WORDS
    parts = text.split(",")
    after_role = False
    for i, part in enumerate(parts[1:], start=1):
        words = part.split()
        if after_role and words and words[0].casefold() not in ("and", "&", "y", "e", "et", "und", "og", "en"):
            return ",".join(parts[:i]).strip()
        after_role = bool({w.strip(".()").casefold() for w in words} & ROLE_WORDS)
    return text


def person_names(text: str, others: set[str]) -> list[str]:
    """The persons' names in a byline's name part ("Jane Doe and John Smith, Staff Writer"), or [] when any part is
    not a person's name (then the line is not a byline)."""
    from .authors import plausible, split_names
    text = re.sub(r"\s*\([^)]*\)", "", _NAMES_END.split(text, maxsplit=1)[0]).strip(" .,;:")
    text = _before_place(text)
    if not text or len(text) > 160:
        return []
    names = split_names(text)
    if not names:
        return []
    for name in names:
        words = name.split()
        if not (2 <= len(words) <= 5) or not plausible(name, others) or words[0].casefold() in DETERMINERS:
            return []
        for w in words:
            bare = w.strip(".,'’()")
            if bare.casefold() in NOT_NAMES or any(ch.isdigit() for ch in bare):
                return []
            if bare.casefold() in _PARTICLES:
                continue
            if not bare or not (bare[0].isupper() or (len(bare) > 1 and bare[0] in "'’" and bare[1].isupper())):
                return []
    return names


@dataclass
class Byline:
    names: list[str]
    line: str
    char_start: int
    char_end: int
    located_in: str = "text"
    version_id: str | None = None
    passage_id: str | None = None
    method: str = "printed byline"

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], "")}


def bylines(lines, others: set[str], *, located_in: str = "text") -> list[Byline]:
    """'Author:', 'By', 'Written by' lines with persons' names; a label alone takes the names on the next line."""
    out, pending = [], False
    for item in lines:
        line, start = item[0].strip(), item[1]
        if not line:
            continue
        if _BYLINE_ALONE.match(line):
            pending = True
            continue
        m = _BYLINE.match(line)
        names = []
        if m and (m["label"][0].isupper() or not _NAMES_END.search(m["names"])):
            names = person_names(m["names"], others)
        elif pending:
            names = person_names(line, others)
        if names:
            end = item[2] if len(item) > 2 else start + len(item[0].rstrip())
            begin = start if len(item) > 2 else start + len(item[0]) - len(item[0].lstrip())
            out.append(Byline(names, line[:300], begin, end, located_in))
        pending = False
    return out


_PUBLISHED_BY = re.compile(r"^(?P<label>Published\s+by|Publicado\s+por|Publicada\s+por|Publié\s+par|Publiée\s+par"
                           r"|Pubblicato\s+da|Herausgegeben\s+von|Uitgegeven\s+door|Utgitt\s+av|Utgiven\s+av)\s*:?\s+"
                           r"(?P<rest>.+)$")
_PUBLISHER_END = re.compile(r",\s*|\s+(?:in|on|em|el|en|le|am)\s+|\s*\(|\s+[-–—|]\s+|\.\s+|\.$")


def publisher_lines(lines, *, order: str | None = None, limit: date | None = None) -> list[dict]:
    """'Published by …' lines: the organisation named, and a date printed after it ("…, October 2022")."""
    out = []
    for line, start in lines:
        text = line.strip()
        m = _PUBLISHED_BY.match(text)
        if not m:
            continue
        rest = m["rest"].strip()
        cut = _PUBLISHER_END.search(rest)
        name = (rest[:cut.start()] if cut else rest).strip(" .,;:")
        words = name.split()
        if not (1 <= len(words) <= 12) or not re.search(r"[^\W\d_]", name) or re.search(r"@|https?:|www\.|\d{3,}", name) \
                or not (name[0].isupper() or name.casefold().startswith("the ")) or words[-1].casefold() in (
                    "the", "of", "and", "for", "on", "in", "a", "an", "de", "la", "le", "du", "des", "por", "by"):
            continue
        lead = len(line) - len(line.lstrip())
        found = {"publisher": name, "line": text[:300], "char_start": start + lead, "char_end": start + lead + len(text)}
        if cut:
            when = parse_segment(rest[cut.end():].strip(), order=order, limit=limit, label=("published", m["label"]))
            if when:
                found["date"] = when
        out.append(found)
    return out


# --------------------------------------------------------------------------- one copy

DOC_MIMES = ("pdf", "word", "officedocument.wordprocessing", "msword", "rtf", "opendocument.text")


def is_document(v) -> bool:
    mime = (v["mime"] or "").casefold()
    return any(k in mime for k in DOC_MIMES) or (v["route"] == "transcription")


def copy_text(conn: sqlite3.Connection, version_id: str, limit_chars: int | None = None) -> tuple[str, list]:
    """A copy's text from its passages (they join back to its exact text) and the passages' (id, start)."""
    parts, starts, size = [], [], 0
    for pid, start, text in conn.execute("SELECT id, char_start, text FROM passage WHERE version_id = ? ORDER BY sequence",
                                         (version_id,)):
        parts.append(text)
        starts.append((pid, start))
        size += len(text)
        if limit_chars and size >= limit_chars:
            break
    return "".join(parts), starts


def first_page_of(text: str) -> str:
    cut = text.find("\f")
    return (text if cut < 0 else text[:cut])[:FIRST_PAGE_CHARS]


def _passage_at(starts: list, offset: int) -> str | None:
    pid = None
    for p, s in starts:
        if s > offset:
            break
        pid = p
    return pid


def _limit(v) -> date:
    when = (v["captured_at"] or v["created_at"] or "")[:10]
    try:
        return min(date.fromisoformat(when), date.today())
    except ValueError:
        return date.today()


def document_evidence(conn: sqlite3.Connection, v, others: set[str]) -> dict:
    """Dates and bylines on a document's first page, 'Published by' lines anywhere in it."""
    limit = _limit(v)
    text, starts = copy_text(conn, v["id"])
    page = first_page_of(text)
    order = numeric_order(page)
    lines = list(lines_with_offsets(page))
    dates = dates_in_lines(lines, order=order, limit=limit, method="first page")
    publishers = publisher_lines(lines_with_offsets(text), order=order, limit=limit)
    several = len({re.sub(r"\W+", "", p["publisher"].casefold()) for p in publishers}) > 1
    for p in publishers:
        if p.get("date"):
            d = p["date"]
            dates.append(Found(kind="published", value=d["value"], line=p["line"], label=d["label"],
                               weak=d["weak"] or ("one of several 'Published by' lines (a reference list?)" if several
                                                  else None),
                               readings=d["readings"], method="'Published by' line", char_start=p["char_start"],
                               char_end=p["char_end"]))
    names = bylines(lines, others)
    for x in (*dates, *names):
        x.version_id = v["id"]
        x.passage_id = _passage_at(starts, x.char_start or 0)
    for p in publishers:
        p.update(version_id=v["id"], passage_id=_passage_at(starts, p["char_start"]), located_in="text")
    return {"dates": dates, "bylines": names, "publishers": publishers}


def web_evidence(page: str, v, others: set[str]) -> dict:
    limit = _limit(v)
    lines = page_lines(page)
    order = numeric_order(" ".join(t for t, _, _ in lines[:400]))
    dates = code_dates(page, limit) + dates_in_lines(lines, order=order, limit=limit, labelled_only=True,
                                                     method="printed label", located_in="page")
    names = bylines(lines, others, located_in="page")
    for x in (*dates, *names):
        x.version_id = v["id"]
    return {"dates": dates, "bylines": names, "publishers": []}


# --------------------------------------------------------------------------- choosing

def compatible(a: str, b: str) -> bool:
    """Two values that can be the same date: one is the other or a less precise form of it (2022 ⊂ 2022-10)."""
    return a.startswith(b) or b.startswith(a)


def groups_of(values: list[str]) -> list[list[str]]:
    out: list[list[str]] = []
    for v in values:
        for g in out:
            if all(compatible(v, x) for x in g):
                g.append(v)
                break
        else:
            out.append([v])
    return out


def most_precise(values: list[str]) -> str:
    return max(values, key=len)


def _words(value: str | None) -> str:
    if not value:
        return "none"
    y, *rest = value.split("-")
    if len(rest) == 0:
        return y
    names = ("January February March April May June July August September October November December").split()
    if len(rest) == 1:
        return f"{names[int(rest[0]) - 1]} {y}"
    return f"{int(rest[1])} {names[int(rest[0]) - 1]} {y}"


def date_words(value: str | None) -> str:
    """'October 2022', '3 May 2020', '2021' (a value is never shown with more precision than it has)."""
    return _words(value)


def choose_document_date(found: list[Found]) -> dict:
    """The published date of a document from its printed lines: {"value", "confidence", "why", "best"}."""
    pubs = [f for f in found if f.kind == "published"]
    if not pubs:
        others = sorted({f.kind for f in found})
        if not others:
            return {"value": None, "confidence": None, "why": "no date printed on the first page"}
        why = "only an updated date is printed" if others == ["updated"] else \
            f"only dates of other kinds are printed ({', '.join(KIND_WORDS[k] for k in others)})"
        return {"value": None, "confidence": "low", "why": why}
    strong = [f for f in pubs if not f.weak]
    labelled = [f for f in strong if f.label and f.method == "first page"]   # a 'Published by' line only agrees
    pool = labelled if labelled and len(groups_of([f.value for f in labelled])) == 1 else strong or pubs
    groups = groups_of([f.value for f in pool])
    if len(groups) > 1:
        first = pool[0]
        return {"value": first.value, "confidence": "low", "best": first,
                "why": f"several dates printed ({', '.join(date_words(g[0]) for g in groups[:4])})"}
    value = most_precise(groups[0])
    best = next(f for f in pool if f.value == value)
    if not strong:
        return {"value": value, "confidence": "low", "best": best, "why": best.weak}
    return {"value": value, "confidence": "clear", "best": best, "why": None}


def choose_web_date(found: list[Found]) -> dict:
    """The published date of a web page: the page code's, the printed label's; they must agree."""
    code = [f for f in found if f.located_in == "page code" and f.kind == "published"]
    printed = [f for f in found if f.located_in == "page" and f.kind == "published" and not f.weak]
    p_value = q_value = None
    if code:
        best_tier = min(int(f.label.split()[1]) for f in code)
        tier = [f for f in code if int(f.label.split()[1]) == best_tier]
        g = groups_of([f.value for f in tier])
        if len(g) > 1:
            return {"value": tier[0].value, "confidence": "low", "best": tier[0],
                    "why": f"the page code declares several published dates ({', '.join(date_words(x[0]) for x in g[:4])})"}
        p_value = most_precise(g[0])
    if printed:
        g = groups_of([f.value for f in printed])
        if len(g) > 2:
            printed = []           # a listing: many posts, each with its date
        elif len(g) == 2:
            if p_value and sum(1 for x in g if compatible(x[0], p_value)) == 1:
                printed = [f for f in printed if compatible(f.value, p_value)]
            else:
                return {"value": printed[0].value, "confidence": "low", "best": printed[0],
                        "why": f"two published dates printed ({', '.join(date_words(x[0]) for x in g)})"}
        if printed:
            q_value = most_precise([f.value for f in printed])
    if p_value and q_value and not compatible(p_value, q_value):
        best = next(f for f in printed if f.value == q_value)
        return {"value": q_value, "confidence": "low", "best": best,
                "why": f"the page code says {date_words(p_value)}, the page prints {date_words(q_value)}"}
    value = most_precise([x for x in (p_value, q_value) if x]) if (p_value or q_value) else None
    if not value:
        kinds = sorted({f.kind for f in found})
        return {"value": None, "confidence": None, "why": "no published date declared or printed",
                "kinds": kinds}
    best = next((f for f in printed if f.value == value), None) or next(f for f in code if f.value == value)
    return {"value": value, "confidence": "clear", "best": best, "why": None}


def standing(conn: sqlite3.Connection, source_id: str) -> list[sqlite3.Row]:
    """The decisions on a source that still stand, newest first (undone ones and the undos left out)."""
    rows = conn.execute("SELECT * FROM decision WHERE target_table = 'source' AND target_id = ? ORDER BY seq DESC",
                        (source_id,)).fetchall()
    reverted = {r["reverts_decision_id"] for r in rows if r["action"] == "undo"}
    return [r for r in rows if r["action"] != "undo" and r["id"] not in reverted]


def touches(d, group: str) -> bool:
    state = json.loads(d["new_state"] or "{}")
    return state.get("field") == group or any(k in state for k in GROUPS[group])


def owner(decisions: list, group: str):
    """The standing decision that last set or proposed a field group (date, author, publisher), or None."""
    return next((d for d in decisions if d["action"] != "audit" and touches(d, group)), None)


def _family(conn: sqlite3.Connection, source_id: str) -> list[str]:
    return [r[0] for r in conn.execute(
        "WITH RECURSIVE family(id) AS (SELECT ? UNION SELECT s.id FROM source s JOIN family f ON s.merged_into = f.id)"
        " SELECT id FROM family", (source_id,))]


def copies(conn: sqlite3.Connection, source_id: str) -> list[sqlite3.Row]:
    """The copies read for a source and its merged copies, newest first (challenge pages left out)."""
    family = _family(conn, source_id)
    marks = ",".join("?" for _ in family)
    return [v for v in conn.execute(
        f"""SELECT v.id, v.path, lower(v.mime_type) AS mime, v.acquisition_route AS route, v.captured_at, v.created_at,
                   v.quality_flags FROM source_version v WHERE v.source_id IN ({marks}) AND {read_copy_sql('v')}
            ORDER BY coalesce(v.captured_at, v.created_at) DESC""", family).fetchall()
            if "challenge_page" not in (v["quality_flags"] or "")]


def examine(conn: sqlite3.Connection, source: dict, base: Path) -> dict:
    """Everything the source's copies print about its dates, author and publisher, and the choice for each."""
    from .authors import _others
    others = _others(source)
    docs, webs = {"dates": [], "bylines": [], "publishers": []}, {"dates": [], "bylines": [], "publishers": []}
    kinds = set()
    for v in copies(conn, source["id"]):
        if is_document(v):
            got, into = document_evidence(conn, v, others), docs
            kinds.add("document")
        elif "html" in (v["mime"] or ""):
            try:
                page = (base / v["path"]).read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            got, into = web_evidence(page, v, others), webs
            kinds.add("web")
        else:
            continue
        for k in into:
            into[k] += got[k]
    if docs["dates"]:
        choice = choose_document_date(docs["dates"])
        choice["kind"] = "document"
    elif webs["dates"]:
        choice = choose_web_date(webs["dates"])
        choice["kind"] = "web"
    else:
        choice = {"value": None, "confidence": None, "why": "no date printed", "kind": "document" if "document" in kinds
                  else "web" if kinds else None}
    found = docs["dates"] + webs["dates"]
    return {"copies": sorted(kinds), "dates": found, "date": choice,
            "author": choose_author(docs["bylines"] or webs["bylines"], web=not docs["bylines"]),
            "publisher": choose_publisher(docs["publishers"])}


def choose_author(found: list[Byline], *, web: bool) -> dict:
    from .authors import _squash
    sets: dict[str, Byline] = {}
    for b in found:
        sets.setdefault("|".join(sorted(_squash(n) for n in b.names)), b)
    if not sets:
        return {"names": None, "confidence": None}
    first = next(iter(sets.values()))
    if web and len(sets) > 2:
        return {"names": None, "confidence": None, "why": f"{len(sets)} different bylines: a listing page"}
    if len(sets) > 1:
        shown = "; ".join(", ".join(b.names) for b in list(sets.values())[:3])
        return {"names": first.names, "confidence": "low", "best": first, "why": f"different bylines ({shown})",
                "candidates": [b.names for b in sets.values()]}
    return {"names": first.names, "confidence": "clear", "best": first}


def choose_publisher(found: list[dict]) -> dict:
    names: dict[str, dict] = {}
    for p in found:
        names.setdefault(re.sub(r"\W+", "", p["publisher"].casefold()), p)
    if not names:
        return {"name": None, "confidence": None}
    first = next(iter(names.values()))
    if len(names) > 1:
        return {"name": first["publisher"], "confidence": "low", "best": first,
                "why": f"several 'Published by' lines ({'; '.join(p['publisher'] for p in list(names.values())[:3])})"}
    return {"name": first["publisher"], "confidence": "clear", "best": first}


# --------------------------------------------------------------------------- the run

TEASER_GENRES = ("genre:home-page", "genre:directory-or-list")


def _read_sources(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT DISTINCT json_extract(inputs, '$.source_id') FROM run WHERE role = 'reading'"
                                       " AND outcome = 'succeeded'") if r[0]}


def plan(conn: sqlite3.Connection, source: dict, seen: dict) -> list[dict]:
    """The decisions the rule makes on one source from what it found (``seen``, from ``examine``)."""
    decisions = standing(conn, source["id"])
    out = []
    dates = [f.as_dict() for f in seen["dates"]]
    # dates ------------------------------------------------------------------
    own = owner(decisions, "date")
    choice = seen["date"]
    held, certainty = source.get("published_date"), source.get("published_date_certainty")
    if own is not None and own["actor_kind"] == "researcher":
        pass
    elif certainty == "exact":
        pass
    else:
        value = choice.get("value")
        modified = {f["value"] for f in dates if f["kind"] == "updated"} | \
            {f["utc"] for f in dates if f["kind"] == "updated" and f.get("utc")}
        # the date held may be the chosen date's moment in UTC (htmldate reads the UTC value)
        held_utc = bool(held) and bool(value) and any(f.get("utc") == held and compatible(f["value"], value)
                                                      for f in dates if f["kind"] == "published")
        best = choice.get("best")
        line = best.line if best else None
        base = {"rule": RULE, "field": "date", "dates": dates, "copies": seen["copies"]}
        if best is not None:
            base.update(method=best.method, line=line, version_id=best.version_id, located_in=best.located_in,
                        char_start=best.char_start, char_end=best.char_end, passage_id=best.passage_id,
                        kind=best.kind, precision=PRECISION[len(value)] if value else None)
        same_as_held = held and value and compatible(held, value) and len(held) >= len(value)
        held_is_updated = bool(held) and held in modified and not (value and compatible(held, value))
        if choice.get("confidence") == "clear" and value and not same_as_held:
            if held and not held_is_updated and not held_utc and not compatible(held, value):
                why = f"the date held, {held}, is not one the source prints as published; it prints {date_words(value)}"
                out.append({"field": "date", "action": "propose", "confidence": "low", "why": why,
                            "new_state": {**base, "confidence": "low", "why": why,
                                          "proposed": {"published_date": value}}})
            else:
                note = f" (the date held, {held}, is its updated date)" if held_is_updated else \
                    f" (the date held, {held}, is the same moment in UTC)" if held_utc else \
                    f" (more precise than the {held} held)" if held else ""
                out.append({"field": "date", "action": "edit", "confidence": "clear", "why": note.strip(" ()") or None,
                            "previous_state": {"published_date": held, "published_date_certainty": certainty},
                            "new_state": {**base, "confidence": "clear", "published_date": value,
                                          "published_date_certainty": "inferred"}})
        elif choice.get("confidence") == "low" and not same_as_held:
            why = choice["why"]
            proposed = {"published_date": value} if value else {}
            out.append({"field": "date", "action": "propose", "confidence": "low", "why": why,
                        "new_state": {**base, "confidence": "low", "why": why, "proposed": proposed,
                                      **({"readings": best.readings} if best is not None and best.readings else {})}})
        elif not value and held_is_updated:
            why = f"the date held, {held}, is the page's updated date; no published date is declared or printed"
            out.append({"field": "date", "action": "propose", "confidence": "low", "why": why,
                        "new_state": {**base, "confidence": "low", "why": why, "proposed": {"published_date": None}}})
        elif any(f["kind"] != "published" for f in dates) or (same_as_held and best is not None):
            out.append({"field": "date", "action": "audit", "confidence": None, "why": None,
                        "new_state": {**base, "agrees": bool(same_as_held)}})
        last = next((d for d in decisions if d["actor_id"] == ACTOR_ID and touches(d, "date")), None)
        if out and last is not None:
            prior, new = json.loads(last["new_state"]), out[-1]["new_state"]
            keys = ("dates",) if out[-1]["action"] == "audit" else ("published_date", "proposed", "dates")
            if all(prior.get(k) == new.get(k) for k in keys):
                out.pop()            # the same as the rule's standing decision: nothing new
    # author ------------------------------------------------------------------
    a = seen["author"]
    own = owner(decisions, "author")
    if source.get("genre") in TEASER_GENRES or re.fullmatch(r"https?://[^/?#]+/?", source.get("url") or ""):
        a = {"names": None}          # a home page or a list: a byline there belongs to a teaser
    if a.get("names") and not (source.get("author") or "").strip() and not (own and own["actor_kind"] == "researcher"):
        from .authors import as_text
        b = a["best"]
        state = {"rule": RULE, "field": "author", "method": b.method, "line": b.line, "version_id": b.version_id,
                 "located_in": b.located_in, "char_start": b.char_start, "char_end": b.char_end,
                 "passage_id": b.passage_id, "confidence": a["confidence"]}
        if a["confidence"] == "clear":
            out.append({"field": "author", "action": "edit", "confidence": "clear", "previous_state": {"author": None},
                        "new_state": {**state, "author": as_text(a["names"])}})
        else:
            out.append({"field": "author", "action": "propose", "confidence": "low", "why": a["why"],
                        "new_state": {**state, "why": a["why"], "proposed": {"author": as_text(a["names"])},
                                      "candidates": [as_text(c) for c in a.get("candidates", [])]}})
        if own is not None and own["actor_id"] == ACTOR_ID and json.loads(own["new_state"]).get(
                "author" if a["confidence"] == "clear" else "proposed") == out[-1]["new_state"].get(
                "author" if a["confidence"] == "clear" else "proposed"):
            out.pop()
    # publisher ---------------------------------------------------------------
    p = seen["publisher"]
    own = owner(decisions, "publisher")
    if p.get("name") and not (source.get("publisher") or "").strip() and not (own and own["actor_kind"] == "researcher"):
        b = p["best"]
        state = {"rule": RULE, "field": "publisher", "method": "'Published by' line", "line": b["line"],
                 "version_id": b["version_id"], "located_in": "text", "char_start": b["char_start"],
                 "char_end": b["char_end"], "passage_id": b.get("passage_id"), "confidence": p["confidence"]}
        if p["confidence"] == "clear":
            out.append({"field": "publisher", "action": "edit", "confidence": "clear",
                        "previous_state": {"publisher": source.get("publisher")},
                        "new_state": {**state, "publisher": p["name"][:300]}})
        else:
            out.append({"field": "publisher", "action": "propose", "confidence": "low", "why": p["why"],
                        "new_state": {**state, "why": p["why"], "proposed": {"publisher": p["name"][:300]}}})
        if own is not None and own["actor_id"] == ACTOR_ID and json.loads(own["new_state"]).get(
                "publisher" if p["confidence"] == "clear" else "proposed") == out[-1]["new_state"].get(
                "publisher" if p["confidence"] == "clear" else "proposed"):
            out.pop()
    return out


def _reason(d: dict) -> str:
    s = d["new_state"]
    where = {"text": "the first page" if s.get("method") == "first page" else "the text",
             "page": "the printed page", "page code": "the page code"}.get(s.get("located_in"), "the source")
    if d["field"] == "date":
        if d["action"] == "edit":
            return (f"[{RULE}] Published date {date_words(s['published_date'])} ({PRECISION_WORDS[s['precision']]}) from "
                    f"{where}" + (f": {d['why']}" if d.get("why") else "") + ". A draft, to be checked.")
        if d["action"] == "audit":
            return f"[{RULE}] Dates the source prints, kept with their kinds; the published date held is unchanged."
        return f"[{RULE}] Not clear: {d['why']}. Listed for the researcher; nothing changed."
    what = d["field"]
    if d["action"] == "edit":
        return f"[{RULE}] {what.capitalize()} from a printed line in {where}. A draft, to be checked."
    return f"[{RULE}] {what.capitalize()} not clear: {d['why']}. Listed for the researcher; nothing changed."


def _apply(conn: sqlite3.Connection, run_id: str, source_id: str, d: dict) -> str:
    from .review import _set
    previous = None
    if d["action"] == "edit":
        values = {k: d["new_state"][k] for k in GROUPS[d["field"]]}
        previous = _set(conn, "source", source_id, values)
    return record_decision(conn, actor_kind="model", actor_id=ACTOR_ID, run_id=run_id, action=d["action"],
                           target_table="source", target_id=source_id, reason=_reason(d),
                           quote=(d["new_state"].get("line") or "")[:1000] or None, previous_state=previous,
                           new_state=d["new_state"])["id"]


def sources_to_do(conn: sqlite3.Connection, source_ids: list[str] | None = None) -> list[dict]:
    where, params = ["s.merged_into IS NULL"], []
    if source_ids:
        where.append(f"s.id IN ({','.join('?' for _ in source_ids)})")
        params += source_ids
    return [dict(r) for r in conn.execute(f"SELECT * FROM source s WHERE {' AND '.join(where)} ORDER BY s.id", params)]


def run(conn: sqlite3.Connection, *, source_ids: list[str] | None = None, data_dir: Path | None = None,
        dry_run: bool = False, log=None) -> dict:
    """The rule over every source (not merged), or the given ones: drafts for what is clear, proposals for what is
    not, the dates found kept. Returns counts, the decisions made (or that would be) and the read-again list."""
    base = data_dir or paths.data_dir()
    sources = sources_to_do(conn, source_ids)
    read = _read_sources(conn)
    counts: Counter = Counter(sources=len(sources))
    made, read_again = [], []
    run_id = None
    if not dry_run:
        run_id = f"run_{uuid.uuid4().hex}"
        with conn:
            conn.execute("INSERT INTO run(id, role, inputs, started_at) VALUES (?, 'other', ?, ?)",
                         (run_id, canonical_json({"job": "printed", "rule": RULE, "sources": len(sources)}), utc_now()))
    started = time.monotonic()
    for n, s in enumerate(sources, 1):
        seen = examine(conn, s, base)
        for kind in seen["copies"]:
            counts[f"copies: {kind}"] += 1
        decisions = plan(conn, s, seen)
        if not seen["date"].get("value") and not s.get("published_date"):
            counts["date: nothing found"] += 1
        for d in decisions:
            counts[f"{d['field']}: {d['action']}" + (f" ({d['confidence']})" if d.get("confidence") else "")] += 1
            entry = {"source": s, "decision": d, "read": s["id"] in read, "copies": seen["copies"]}
            if not dry_run:
                with conn:
                    entry["id"] = _apply(conn, run_id, s["id"], d)
            made.append(entry)
            if d["field"] == "author" and d["action"] == "edit" and s["id"] in read:
                read_again.append(s["id"])
        if not decisions:
            counts["no decision"] += 1
        if log and n % 500 == 0:
            log(f"  {n}/{len(sources)} sources, {time.monotonic() - started:.0f} s")
    if run_id:
        with conn:
            conn.execute("UPDATE run SET outcome = 'succeeded', finished_at = ?, inputs = ? WHERE id = ?",
                         (utc_now(), canonical_json({"job": "printed", "rule": RULE, "sources": len(sources),
                                                     "counts": dict(counts), "read_again": len(read_again)}), run_id))
    return {"runs": [run_id] if run_id else [], "counts": dict(counts), "made": made, "read_again": read_again,
            "read": read}


# --------------------------------------------------------------------------- the researcher's answers

class PrintedError(ValueError):
    pass


_ISO_VALUE = re.compile(r"\d{4}(?:-\d{2}(?:-\d{2})?)?")


def check_value(value: str | None) -> str | None:
    """A date as he typed it: YYYY, YYYY-MM or YYYY-MM-DD (a real date, not before 1900, not in the future)."""
    value = (value or "").strip()
    if not value:
        return None
    if not _ISO_VALUE.fullmatch(value):
        got = parse_segment(value)
        if not got or got["weak"] and got["readings"]:
            raise PrintedError(f"not a date: {value!r} (write 2022, 2022-10 or 2022-10-03)")
        value = got["value"]
    parts = [int(x) for x in value.split("-")]
    if _valid(*parts) is None:
        raise PrintedError(f"not a possible date: {value!r}")
    return value


def source_dates(conn: sqlite3.Connection, source_id: str) -> list[dict]:
    """The dates a source prints, each with its kind and precision: the researcher's list once he has answered,
    else the rule's last."""
    for d in standing(conn, source_id):
        state = json.loads(d["new_state"] or "{}")
        if "dates" in state and (d["actor_kind"] == "researcher" or d["actor_id"] == ACTOR_ID):
            return state["dates"]
    return []


def dates_run(conn: sqlite3.Connection, day: str | None = None) -> str:
    """The run that holds his answers on the dates screen on one day (made on first use; the caller's
    transaction)."""
    from .researcher import start_run
    day = day or utc_now()[:10]
    row = conn.execute("SELECT id FROM run WHERE json_extract(inputs, '$.job') = 'dates screen'"
                       " AND json_extract(inputs, '$.day') = ? ORDER BY started_at LIMIT 1", (day,)).fetchone()
    return row[0] if row else start_run(conn, "dates screen", day=day, via="interface", rule=RULE)


def _clean_dates(dates: list[dict] | None) -> list[dict]:
    out = []
    for x in dates or []:
        kind, v = (x.get("kind") or "").strip(), check_value(x.get("value"))
        if not v:
            continue
        if kind not in KINDS:
            raise PrintedError(f"the kind of a date must be one of {', '.join(KINDS)}")
        item = {"kind": kind, "value": v, "precision": PRECISION[len(v)]}
        item.update({k: x[k] for k in ("line", "label", "version_id", "located_in", "char_start", "char_end",
                                       "passage_id", "method") if x.get(k) not in (None, "")})
        if item not in out:
            out.append(item)
    return out


def settle(conn: sqlite3.Connection, source_id: str, *, reason: str, date: dict | None = None,
           author: dict | None = None, publisher: dict | None = None, actor_id: str = RESEARCHER) -> list[str]:
    """His answer on one source, in one transaction: one researcher decision per field group he answers, ``confirm``
    when the value stays as it is, ``edit`` when it changes (a proposal taken, a draft corrected, an empty field
    filled, a wrong value cleared). A group left out (None) is not answered.

    - ``date``: {"value": "2022-10" or None, "certainty": "exact"|"approximate", "none": the source prints no date,
      "dates": [{"kind", "value", …}] the other dates it prints (updated, translated …)};
    - ``author``: {"value": "Jane Doe; John Smith" or None, "none": the source prints no author};
    - ``publisher``: {"value": … or None}.

    Returns the decision ids."""
    from .researcher import ResearcherError, _set, transaction
    reason = (reason or "").strip()
    if not reason:
        raise PrintedError("a reason is required")
    wanted: dict[str, tuple[dict, dict]] = {}
    if date is not None:
        value, certainty = check_value(date.get("value")), date.get("certainty") or "exact"
        if certainty not in CERTAINTIES:
            raise PrintedError(f"certainty must be one of {', '.join(CERTAINTIES)}")
        if date.get("none") and value:
            raise PrintedError("give a date, or say the source prints none, not both")
        values = {"published_date": value, "published_date_certainty": certainty if value else
                  "unknown" if date.get("none") else None}
        extra = {"dates": _clean_dates(date.get("dates"))}
        if date.get("none"):
            extra["no_date"] = True
        wanted["date"] = (values, extra)
    if author is not None:
        value = (author.get("value") or "").strip() or None
        if author.get("none") and value:
            raise PrintedError("give an author, or say the source prints none, not both")
        wanted["author"] = ({"author": value}, {"no_author": True} if author.get("none") else {})
    if publisher is not None:
        wanted["publisher"] = ({"publisher": (publisher.get("value") or "").strip()[:300] or None}, {})
    if not wanted:
        raise PrintedError("nothing answered")
    made = []
    try:
        with transaction(conn):
            row = conn.execute("SELECT * FROM source WHERE id = ?", (source_id,)).fetchone()
            if row is None:
                raise PrintedError(f"no source {source_id}")
            if row["merged_into"]:
                raise PrintedError(f"source {source_id} is merged into {row['merged_into']}: answer there")
            run_id = dates_run(conn)
            for group, (values, extra) in wanted.items():
                current = {k: row[k] for k in values}
                changed = current != values
                before = _set(conn, "source", source_id, values) if changed else dict(current)
                made.append(record_decision(
                    conn, actor_kind="researcher", actor_id=actor_id, run_id=run_id,
                    action="edit" if changed else "confirm", target_table="source", target_id=source_id,
                    reason=reason, previous_state=before,
                    new_state={**values, "field": group, "via": "dates screen", **extra})["id"])
    except ResearcherError as exc:
        raise PrintedError(str(exc)) from exc
    return made


# --------------------------------------------------------------------------- the lists for the researcher

LISTS = ("confirm", "missing", "drafts")


def queue(conn: sqlite3.Connection) -> dict:
    """The three lists of the dates screen, each a list of {"source_id", "groups": {group: decision}, "read", …}:

    - ``confirm``: a field the rule proposed (not clear) that he has not answered;
    - ``missing``: a source read, or with a PDF or Word copy, that has no published date or no author, where the
      rule found nothing and he has not answered;
    - ``drafts``: a field the rule set as a draft that he has not checked yet.
    """
    rows = conn.execute("SELECT * FROM decision WHERE target_table = 'source' AND (actor_id = ? OR actor_kind = 'researcher')"
                        " ORDER BY seq DESC", (ACTOR_ID,)).fetchall()
    reverted = {r["reverts_decision_id"] for r in rows if r["action"] == "undo"}
    by_source: dict[str, list] = {}
    for r in rows:
        if r["action"] != "undo" and r["id"] not in reverted:
            by_source.setdefault(r["target_id"], []).append(r)
    read = _read_sources(conn)
    out = {k: [] for k in LISTS}
    in_lists: set[str] = set()
    for sid, ds in by_source.items():
        groups = {}
        for g in GROUPS:
            o = owner(ds, g)
            if o is not None and o["actor_id"] == ACTOR_ID:
                groups[g] = o
        confirm = {g: d for g, d in groups.items() if d["action"] == "propose"}
        drafts = {g: d for g, d in groups.items() if d["action"] == "edit"}
        if confirm:
            out["confirm"].append({"source_id": sid, "groups": confirm, "read": sid in read})
            in_lists.add(sid)
        elif drafts:
            out["drafts"].append({"source_id": sid, "groups": drafts, "read": sid in read})
    docs = {r[0] for r in conn.execute(
        "SELECT DISTINCT coalesce(s.merged_into, s.id) FROM source_version v JOIN source s ON s.id = v.source_id"
        " WHERE lower(v.mime_type) LIKE '%pdf%' OR lower(v.mime_type) LIKE '%word%' OR lower(v.mime_type) LIKE '%msword%'"
        " OR v.acquisition_route = 'transcription'")}
    keepers = {r[0]: r[1] for r in conn.execute("SELECT id, coalesce(merged_into, id) FROM source")}
    scope = {keepers.get(s, s) for s in read} | docs
    missing: set[str] = set()
    for s in conn.execute("SELECT id, published_date, published_date_certainty, author FROM source WHERE merged_into IS NULL"
                          " AND ((published_date IS NULL AND coalesce(published_date_certainty, '') <> 'unknown')"
                          " OR author IS NULL OR author = '')"):
        if s["id"] not in scope or s["id"] in in_lists:
            continue
        ds = by_source.get(s["id"], [])
        lacking = []
        if s["published_date"] is None and s["published_date_certainty"] != "unknown" and owner(ds, "date") is None:
            lacking.append("date")
        if not s["author"] and owner(ds, "author") is None:
            lacking.append("author")
        if lacking:
            out["missing"].append({"source_id": s["id"], "groups": {}, "lacking": lacking, "read": s["id"] in read,
                                   "document": s["id"] in docs})
            missing.add(s["id"])
    out["drafts"] = [x for x in out["drafts"] if x["source_id"] not in missing]   # each source in one list only
    for k in LISTS:
        out[k].sort(key=lambda x: (not x["read"], not x.get("document", True), x["source_id"]))
    return out


# --------------------------------------------------------------------------- reports

def _cell(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).replace("|", "/")[:160]


def write_read_again(result: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# Sources read before whose author was set by rule {RULE} (run {', '.join(result['runs']) or 'dry'}):"
                    " read them again (archive read --sources-file FILE)\n"
                    + "".join(f"{sid}\n" for sid in result["read_again"]), encoding="utf-8")
    return path


def write_report(result: dict, path: Path | None = None, *, dry_run: bool = False, examples: int = 20,
                 title: str | None = None, conn: sqlite3.Connection | None = None) -> Path:
    """Counts, then examples of each kind (clear drafts, not clear, nothing found), then every decision."""
    path = path or paths.reports_dir() / f"printed-{time.strftime('%Y%m%d-%H%M%S')}{'-dry' if dry_run else ''}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    made = result["made"]
    lines = [f"# {title or 'Dates, authors and publishers the sources print'}" + (" (dry run: nothing written)" if dry_run else ""),
             "", f"Rule {RULE}. Run: {', '.join(result['runs']) or '–'} (undo with `python -m archive review undo --run …`)."
             f" Read again (author changed on a source already read): {len(result['read_again'])}.", "",
             "| Count | |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(result["counts"].items())]

    def row(m):
        s, d = m["source"], m["decision"]
        st = d["new_state"]
        value = st.get(GROUPS[d["field"]][0]) if d["action"] == "edit" else (st.get("proposed") or {}).get(GROUPS[d["field"]][0]) \
            if d["action"] == "propose" else "(held)"
        return (f"| [{s['id']}]({s.get('url') or ''}) | {_cell(s.get('title'))} | {'/'.join(m['copies'])}{' · read' if m['read'] else ''}"
                f" | {d['field']} | {d['action']} | {_cell(value)} | {_cell(st.get('line'))} | {_cell(d.get('why'))} |")
    head = ["| Source | Title | Copies | Field | Decision | Value | Line printed | Why |", "|---|---|---|---|---|---|---|---|"]
    clear = [m for m in made if m["decision"]["action"] == "edit"]
    low = [m for m in made if m["decision"]["action"] == "propose"]
    step = lambda xs: xs[::max(1, len(xs) // examples)][:examples]   # spread over the list, not the first N
    lines += ["", f"## Examples: clear, stored as drafts ({len(clear)})", ""] + head + [row(m) for m in step(clear)]
    lines += ["", f"## Examples: not clear, listed for the researcher ({len(low)})", ""] + head + [row(m) for m in step(low)]
    if conn is not None:
        missing = queue(conn)["missing"]
        lines += ["", f"## Examples: nothing found, listed for the researcher ({len(missing)})", "",
                  "| Source | Title | Lacks | Read |", "|---|---|---|---|"]
        for x in step(missing):
            s = conn.execute("SELECT id, url, title FROM source WHERE id = ?", (x["source_id"],)).fetchone()
            lines.append(f"| [{s['id']}]({s['url'] or ''}) | {_cell(s['title'])} | {', '.join(x['lacking'])} | {'yes' if x['read'] else ''} |")
    lines += ["", "## Every decision", ""] + head + [row(m) for m in made]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
