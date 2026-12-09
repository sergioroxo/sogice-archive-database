"""The researcher interface (S7 step 2): ``python -m archive serve``.

A local web app on 127.0.0.1 (port 8766 by default; 8765 is the review page's), Python standard library
only: ``http.server``, pages rendered on the server (``archive/pages.py``), one stylesheet and one small
script (``archive/static/``). Single user, no login. Every change goes through ``archive/researcher.py``,
one short transaction per action, so a model job writing at the same time waits a moment at most
(``busy_timeout``) and the decision chain stays one line.

Reaching it from other devices: Tailscale forwards to it (``tailscale serve``); the server itself never
listens beyond 127.0.0.1. As on the review page, every request must name an expected Host (against DNS
rebinding), and a save must come from one of the page's own origins with a JSON body: 127.0.0.1 and
localhost on this port, and each ``--origin`` given (the Tailscale address).

GET  /                       overview: weeks, packets, your last decisions
GET  /week[/N]               the weekly sample (screen a)
GET  /packets, /packet/ID    the "for the researcher" packets (screen a)
GET  /record/TABLE/ID        a record with its decision history (screen b)
GET  /source/ID, /text/VERSION[?p=PASSAGE]   a source; the text held
GET  /decisions              your decisions, newest first
GET  /transcription          pages to settle: pages left untranscribed, sources waiting to be read again
GET  /transcription/VERSION/N[.png]   one such page beside its scan (the image rendered once from the scan)
GET  /dates[?list=confirm|missing|drafts&page=N]   dates, authors, publishers the sources print (rule printed/v1)
GET  /dates/SOURCE[?list=…]  one source: what it prints, the rule's draft or proposal, his answer
POST /api/answer             {"what": "week"|"packet", "week", "n" | "issue", "verdict", "note", "fields", "except"}
POST /api/clear              {"key"}: undo an answer
POST /api/undo               {"decision", "reason"}: undo one decision
POST /api/rule               {"table", "id", "action": confirm|reject|dispute, "reason"}
POST /api/page               {"version", "page", "choice": first|second|tesseract|typed, "text", "reason"}
POST /api/dates              {"source", "reason", "date": {…}, "author": {…}, "publisher": {…}}: his answer
GET|POST /training-data/…    the training-data review pages and their ticks (``archive/training_view.py``;
                             with ``--training-page`` and ``--training-sheet``)
GET  /training-data/compare  the sources side by side: their sheets, concept counts and sites, each or together
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import traceback
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import db, pages, paths, printed, printed_view, researcher, transcribe
from .depot import Depot
from .training_view import KINDS, PAGE_CSP, PREFIX as TRAINING, TOPS, VIEWS, TrainingView, compare_html, read_ticks, \
    write_ticks

DEFAULT_PORT = 8766
STATIC = Path(__file__).with_name("static")
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}
MAX_BODY = 200_000
MAX_TICKS_BODY = 2_000_000             # a training-data page saves every tick at once
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self';"
                               " base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


@dataclass
class App:
    db_path: Path
    folder: Path
    port: int = DEFAULT_PORT
    origins: tuple = ()
    primary_model: str | None = None
    training: TrainingView | None = None
    allowed: set = field(default_factory=set)
    hosts: set = field(default_factory=set)

    def __post_init__(self):
        self.allowed = {f"http://127.0.0.1:{self.port}", f"http://localhost:{self.port}", *self.origins}
        self.hosts = {urlsplit(o).netloc.lower() for o in self.allowed}
        self.live = Path(self.db_path).resolve() == paths.database_path().resolve()
        self.db_label = Path(self.db_path).parent.name + "/" + Path(self.db_path).name

    def connect(self) -> sqlite3.Connection:
        conn = db.connect(self.db_path, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout = 10000")
        return conn

    def layout(self, title: str, body: str, **kw) -> str:
        return pages.layout(title, body, db_label=self.db_label, live=self.live, training=self.training is not None,
                            **kw)


class ClientError(Exception):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def _week_item(folder: pages.Folder, week: int, n: int) -> tuple[dict, dict]:
    key = folder.week(week)
    item = next((i for i in (key or {}).get("items", []) if i["n"] == n), None)
    if item is None:
        raise ClientError(f"no item {n} in week {week}", 404)
    return key, item


def _fields(conn: sqlite3.Connection, table: str, record_id: str, posted: dict | None) -> dict:
    """The fields he changed (values that differ from what is recorded)."""
    posted = {k: v for k, v in (posted or {}).items() if k in researcher.EDITABLE.get(table, ())}
    if not posted:
        return {}
    row = conn.execute(f"SELECT {', '.join(posted)} FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if row is None:
        raise ClientError(f"no {table} {record_id}", 404)
    changed = {}
    for k, v in posted.items():
        v = v.strip() if isinstance(v, str) else v
        if (v or None) != (row[k] or None):
            changed[k] = v
    return changed


def answer(app: App, conn: sqlite3.Connection, body: dict) -> str:
    """Record one answer; returns the item re-rendered."""
    folder = pages.Folder(app.folder)
    verdict = (body.get("verdict") or "").strip().lower()
    if not verdict:
        raise ClientError("choose an answer first")
    note = (body.get("note") or "").strip() or None
    if body.get("what") == "week":
        week, n = int(body["week"]), int(body["n"])
        key, item = _week_item(folder, week, n)
        if pages.sheet_answers(conn, week):
            raise ClientError("this week was recorded from the Markdown sheet: change a ruling on its record page")
        table, ids = item["table"], item["ids"]
        pair = len(ids) == 2
        fields = _fields(conn, table, ids[0], body.get("fields")) if verdict == "correct" and not pair else {}
        if verdict == "correct" and not fields and not note:
            raise ClientError("change a field, or write in the note what is wrong")
        repeat = item.get("part") == "repeat"
        run = researcher.weekly_run(conn, week)
        reason = f"Weekly sample, week {week}, item {n}" + (" (shown again)" if repeat else "") + f": {verdict}" \
            + (f". Note: {note}" if note else "")
        researcher.answer(conn, run, table, ids, verdict, key=pages.week_key(week, n), reason=reason, note_text=note,
                          fields=fields, readings=item.get("readings"), primary_model=app.primary_model, repeat=repeat)
        mine = researcher.answers(conn, pages.week_key(week, n)).get(pages.week_key(week, n))
        return pages.week_item(conn, key, item, mine, None)
    if body.get("what") == "packet":
        p = folder.packet(str(body.get("issue") or ""))
        if p is None:
            raise ClientError("no such packet", 404)
        ids, pair, groups, models = pages.packet_target(p)
        table = p["key"]["table"]
        excepted = [x for x in (body.get("except") or []) if x in ids]
        if excepted and (pair or verdict == "disagree"):
            raise ClientError("statements are left out only of an agree or a correction")
        if excepted and len(excepted) == len(ids):
            raise ClientError("every statement is left out: answer disagree instead")
        fields = {}
        if verdict == "correct" and not pair:
            fields = _fields(conn, table, ids[0], body.get("fields"))
            if not fields and not note:
                raise ClientError("change a field, or write in the note what is wrong")
        reason = f"For the researcher, packet {p['issue']} ({p['key']['kind'].replace('_', ' ')}): {verdict}" \
            + (f". Note: {note}" if note else "")
        researcher.answer(conn, researcher.packets_run(conn), table, ids, verdict, key=pages.packet_key(p["issue"]),
                          reason=reason, note_text=note, fields=fields, readings=models, primary_model=app.primary_model,
                          pair=pair, except_ids=excepted)
        return pages.packet_article(conn, p)
    raise ClientError("unknown answer target")


def clear(app: App, conn: sqlite3.Connection, body: dict) -> str:
    key = str(body.get("key") or "")
    folder = pages.Folder(app.folder)
    m = re.fullmatch(r"week-(\d+)#(\d+)", key)
    if m:
        week, n = int(m.group(1)), int(m.group(2))
        wkey, item = _week_item(folder, week, n)
        researcher.clear_answer(conn, key, reason=f"Weekly sample, week {week}, item {n}: answer cleared")
        return pages.week_item(conn, wkey, item, None, None)
    m = re.fullmatch(r"packet:(iss_[0-9a-f]+)", key)
    if m and (p := folder.packet(m.group(1))):
        researcher.clear_answer(conn, key, reason=f"For the researcher, packet {p['issue']}: answer cleared")
        return pages.packet_article(conn, p)
    raise ClientError("unknown answer", 404)


class Handler(BaseHTTPRequestHandler):
    app: App
    server_version = "sogice-researcher/1"
    sys_version = ""

    # ------------------------------------------------------------------ plumbing
    def host_ok(self) -> bool:
        return (self.headers.get("Host") or "").lower() in self.app.hosts

    def send(self, code: int, body, ctype: str = "text/html; charset=utf-8", cache: str = "no-store",
             csp: str | None = None) -> None:
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, csp if csp and k == "Content-Security-Policy" else v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, code: int, body: dict) -> None:
        self.send(code, json.dumps(body, ensure_ascii=False), "application/json; charset=utf-8")

    def html(self, title: str, body: str | None, **kw) -> None:
        if body is None:
            self.send(404, self.app.layout("Not found", '<section class="empty"><h1>Not found</h1>'
                                           '<p><a href="/">Overview</a></p></section>'))
        else:
            self.send(200, self.app.layout(title, body, **kw))

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    # ------------------------------------------------------------------ GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, "refused", "text/plain; charset=utf-8")
        url = urlsplit(self.path)
        path, query = unquote(url.path), parse_qs(url.query)
        if path.startswith("/static/"):
            return self.static(path[len("/static/"):])
        if path == "/favicon.ico":
            return self.static("favicon.svg")
        if self.app.training and (hit := self.app.training.route(path)):
            return self.training_get(path, *hit, query=query)
        conn = self.app.connect()
        try:
            folder = pages.Folder(self.app.folder)
            if path == "/":
                training = self.app.training.summary() if self.app.training else None
                return self.html("Overview", pages.overview(conn, folder, training=training), nav="overview")
            if path in ("/week", "/week/"):
                weeks = folder.weeks()
                if not weeks:
                    return self.html("Weekly sample", '<section class="empty"><h1>No week drawn yet</h1></section>', nav="week")
                return self.redirect(f"/week/{weeks[0]['week']}")
            if m := re.fullmatch(r"/week/(\d{1,3})", path):
                week = int(m.group(1))
                return self.html(f"Week {week}", pages.week_page(conn, folder, week, self.app.primary_model),
                                 nav="week", wide=True)
            if path == "/packets":
                return self.html("For you", pages.packets_page(conn, folder), nav="packets")
            if m := re.fullmatch(r"/packet/(iss_[0-9a-f]{6,40})", path):
                return self.html("Packet", pages.packet_page(conn, folder, m.group(1)), nav="packets")
            if m := re.fullmatch(r"/record/(usage|relation|definition|tag|asset)/([\w:.-]{1,200})", path):
                return self.html("Record", pages.record_page(conn, m.group(1), m.group(2)))
            if m := re.fullmatch(r"/source/([\w-]{1,100})", path):
                return self.html("Source", pages.source_page(conn, m.group(1)))
            if m := re.fullmatch(r"/text/([\w-]{1,100})", path):
                span = None
                if (query.get("s") or [""])[0].isdigit() and (query.get("e") or [""])[0].isdigit():
                    span = (int(query["s"][0]), int(query["e"][0]))
                return self.html("Text held", pages.text_page(conn, m.group(1), (query.get("p") or [None])[0],
                                                              everything=bool(query.get("all")), span=span))
            if path == "/decisions":
                return self.html("Your decisions", pages.decisions_page(conn), nav="decisions")
            if path in ("/transcription", "/transcription/"):
                return self.html("Pages to settle", pages.transcription_page(conn), nav="pages")
            if m := re.fullmatch(r"/transcription/(ver_[0-9a-f]{6,40})/(\d{1,4})\.png", path):
                return self.page_image(conn, m.group(1), int(m.group(2)))
            if m := re.fullmatch(r"/transcription/(ver_[0-9a-f]{6,40})/(\d{1,4})", path):
                return self.html(f"Page {m.group(2)}", pages.page_review(conn, m.group(1), int(m.group(2))),
                                 nav="pages", wide=True)
            if path in ("/dates", "/dates/"):
                page = (query.get("page") or ["1"])[0]
                return self.html("Dates and authors", printed_view.list_page(
                    conn, (query.get("list") or ["confirm"])[0], int(page) if page.isdigit() else 1), nav="dates")
            if m := re.fullmatch(r"/dates/(src_[0-9a-f]{6,40})", path):
                return self.html("Dates and authors", printed_view.item_page(conn, m.group(1), (query.get("list") or [None])[0]),
                                 nav="dates")
            return self.html("Not found", None)
        except sqlite3.OperationalError as exc:
            self.send(503, self.app.layout("Busy", f'<section class="empty"><h1>The database is busy</h1>'
                                           f'<p>{pages.e(exc)}. A model job may be writing; reload in a moment.</p></section>'))
        except Exception:
            traceback.print_exc()
            self.send(500, self.app.layout("Error", '<section class="empty"><h1>Something went wrong</h1>'
                                           '<p>The error is in the server log.</p></section>'))
        finally:
            conn.close()

    def training_get(self, path: str, kind: str, page: dict | None, query: dict | None = None) -> None:
        if kind == "menu":
            return self.send_json(200, self.app.training.menu())
        if kind == "compare":
            return self.training_compare(query or {})
        if kind == "slash":
            return self.redirect(path + "/")
        if page is None:
            return self.send_json(404, {"error": "not found"})
        try:
            if kind == "ticks":
                return self.send_json(200, {"urls": read_ticks(Path(page["sheet"])) if page.get("ticks", True) else []})
            return self.send(200, self.app.training.html(page), csp=PAGE_CSP)
        except OSError as exc:
            return self.send_json(503, {"error": f"the page is not there ({exc.__class__.__name__})"})

    def training_compare(self, query: dict) -> None:
        """The sources side by side; the form sends f=1, so no source ticked is not a first visit."""
        def one(name, allowed, default):
            value = (query.get(name) or [default])[0]
            return value if value in allowed else default
        view, kind = one("view", VIEWS, "together"), one("kind", KINDS, "all")
        top = int(one("top", {str(t) for t in TOPS}, str(TOPS[0])))
        try:
            data = self.app.training.compare(query.get("s", []), top=top, kind=kind, none_means_all=not query.get("f"))
            return self.html("Training data", compare_html(data, view=view, top=top, kind=kind), nav="training",
                             wide=True)
        except Exception:
            traceback.print_exc()
            self.send(500, self.app.layout("Error", '<section class="empty"><h1>Something went wrong</h1>'
                                           '<p>The error is in the server log.</p></section>'))

    def page_image(self, conn: sqlite3.Connection, version_id: str, number: int) -> None:
        try:
            image = transcribe.page_image(conn, Depot(paths.data_dir()), version_id, number)
        except (transcribe.TranscribeError, OSError, RuntimeError) as exc:
            sys.stderr.write(f"page image {version_id} p{number}: {exc}\n")
            return self.send(404, "not found", "text/plain; charset=utf-8")
        ctype = "image/jpeg" if image.suffix == ".jpg" else "image/png"
        self.send(200, image.read_bytes(), ctype, cache="private, max-age=3600")

    def redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def static(self, name: str) -> None:
        path = (STATIC / name).resolve()
        if path.parent != STATIC.resolve() or path.suffix not in STATIC_TYPES or not path.is_file():
            return self.send(404, "not found", "text/plain; charset=utf-8")
        self.send(200, path.read_bytes(), STATIC_TYPES[path.suffix], cache="no-cache")

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        # only the page itself may save: an expected host, one of its origins, a JSON body
        if not self.host_ok() or self.headers.get("Origin") not in self.app.allowed or \
                not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self.send_json(403, {"error": "refused"})
        training = self.app.training.route(self.path) if self.app.training else None
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > (MAX_TICKS_BODY if training else MAX_BODY):
                return self.send_json(413, {"error": "too large"})
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self.send_json(400, {"error": "bad request"})
        if training:
            kind, page = training
            if kind != "ticks" or page is None:
                return self.send_json(404, {"error": "not found"})
            if not page.get("ticks", True):
                return self.send_json(403, {"error": "read-only"})
            urls = body.get("urls")
            if not isinstance(urls, list):
                return self.send_json(400, {"error": "bad request"})
            wanted = {u for u in urls if isinstance(u, str) and re.match(r"https?://", u)}
            return self.send_json(200, write_ticks(Path(page["sheet"]), wanted))
        conn = self.app.connect()
        try:
            if self.path == "/api/answer":
                return self.send_json(200, {"html": answer(self.app, conn, body)})
            if self.path == "/api/clear":
                return self.send_json(200, {"html": clear(self.app, conn, body)})
            if self.path == "/api/undo":
                did = researcher.undo_decision(conn, str(body.get("decision") or ""),
                                               reason=str(body.get("reason") or "Undone in the interface."))
                return self.send_json(200, {"decision": did})
            if self.path == "/api/rule":
                action = body.get("action")
                if action not in ("confirm", "reject", "dispute"):
                    raise ClientError("unknown action")
                did = getattr(researcher, action)(conn, str(body.get("table")), str(body.get("id")),
                                                  reason=str(body.get("reason") or ""))
                return self.send_json(200, {"decision": did})
            if self.path == "/api/page":
                text = body.get("text")
                made = researcher.confirm_page(conn, str(body.get("version") or ""), int(body.get("page")),
                                               str(body.get("choice") or ""), reason=str(body.get("reason") or ""),
                                               text=text if isinstance(text, str) else None)
                return self.send_json(200, made)
            if self.path == "/api/dates":
                return self.send_json(200, {"decisions": printed_view.answer(conn, body)})
            return self.send_json(404, {"error": "not found"})
        except (ClientError, researcher.ResearcherError, printed.PrintedError) as exc:
            self.send_json(getattr(exc, "code", 400), {"error": str(exc)})
        except (KeyError, TypeError, ValueError) as exc:
            self.send_json(400, {"error": f"bad request ({type(exc).__name__}: {exc})"})
        except sqlite3.OperationalError as exc:
            self.send_json(503, {"error": f"the database is busy ({exc}); nothing was saved, try again"})
        except sqlite3.IntegrityError as exc:
            self.send_json(400, {"error": f"the database refused it: {exc}"})
        except Exception:
            traceback.print_exc()
            self.send_json(500, {"error": "server error (see the server log); nothing was saved"})
        finally:
            conn.close()


def make_server(app: App) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app})
    return ThreadingHTTPServer(("127.0.0.1", app.port), handler)


def serve(app: App) -> None:
    conn = app.connect()
    db.init_db(conn)      # as every command does: the schema's indexes (undo looks up reverted decisions)
    conn.close()
    httpd = make_server(app)
    print(f"researcher interface on http://127.0.0.1:{app.port}/ · database {app.db_path} · review folder {app.folder}"
          f"\nsaves also accepted from: {', '.join(app.origins) or 'nowhere else'}"
          + (f"\ntraining-data pages at {TRAINING}/: {app.training.index}, ticks into {app.training.sheet}"
             if app.training else ""), flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
