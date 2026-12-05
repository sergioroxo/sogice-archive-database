"""archive/server.py and archive/pages.py: the researcher interface on 127.0.0.1 (S7 step 2)."""
import json
import socket
import threading
import urllib.error
import urllib.request

import pytest

from archive import pages, researcher, server
from tests.test_tag import NOW, SID, conn  # noqa: F401


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app(conn, tmp_path):
    folder = tmp_path / "review"
    (folder / "keys").mkdir(parents=True)
    (folder / "researcher").mkdir()
    with conn:
        conn.execute("INSERT INTO relation(id, subject_label, type, object_label, created_at, evidence_state, review_state)"
                     " VALUES ('rel_a', 'Alan Chambers', 'leads', 'Exodus', ?, 'located', 'disputed')", (NOW,))
        conn.execute("INSERT INTO relation(id, subject_label, type, object_label, created_at, evidence_state, review_state)"
                     " VALUES ('rel_b', 'Alan Chambers', 'member_of', 'Exodus', ?, 'located', 'disputed')", (NOW,))
        for rid in ("rel_a", "rel_b"):
            conn.execute("INSERT INTO relation_usage(relation_id, usage_id) VALUES (?, 'use_s1')", (rid,))
    key = {"week": 3, "date": "2026-12-05", "seed": 1, "mix": [], "items": [
        {"n": 1, "kind": "statement", "stratum": "one_reader", "part": "random", "source_id": SID, "table": "usage",
         "ids": ["use_s2"], "readings": {"A": "reader-a"}},
        {"n": 2, "kind": "relation", "stratum": "disputed", "part": "high-stakes", "source_id": SID, "table": "relation",
         "ids": ["rel_a", "rel_b"], "readings": {"A": "reader-a", "B": "reader-b"}}]}
    (folder / "keys" / "researcher-week-03.json").write_text(json.dumps(key))
    packet_key = {"issue": "iss_00aa11bb22cc33dd", "kind": "relation_dispute", "table": "relation", "source_id": SID,
                  "priority": 1, "confidence": "readers_disagree", "passages": ["p1"], "context_passages": [],
                  "labels": {"A": {"id": "rel_b", "state": "disputed", "model": "reader-b"},
                             "B": {"id": "rel_a", "state": "disputed", "model": "reader-a"}}}
    (folder / "researcher" / "1-iss_00aa11bb22cc33dd.md").write_text(
        "# Review iss_00aa11bb22cc33dd\n\nKind: relation dispute\n\n**Question.** Which relation does the text state?"
        "\n\n## Source\n\nSource URL: https://example.org/a\n\n## Source text; ⟦ ⟧ marks the quoted words\n\n"
        "⟦Alan Chambers, president of\n\nExodus⟧, said\n\n## Reading A\n\n- type: member_of\n\n## Your verdict\n\nWrite it.\n")
    (folder / "researcher" / "iss_00aa11bb22cc33dd.key.json").write_text(json.dumps(packet_key))
    (folder / "researcher" / "iss_00aa11bb22cc33dd.verdict.json").write_text(
        json.dumps({"verdict": "needs_researcher", "confidence": "low", "reason": "Cannot tell from the passage."}))
    port = _free_port()
    a = server.App(db_path=tmp_path / "a.db", folder=folder, port=port, origins=("https://box.tail0.ts.net:8766",),
                   primary_model="reader-a")
    httpd = server.make_server(a)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield a
    httpd.shutdown()
    httpd.server_close()


def _call(app, path, body=None, *, host=None, origin="same", ctype="application/json"):
    headers = {"Host": host or f"127.0.0.1:{app.port}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = ctype
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{app.port}" if origin == "same" else origin
    req = urllib.request.Request(f"http://127.0.0.1:{app.port}{path}", data=data, headers=headers,
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode(), dict(err.headers)


def test_pages_render_and_the_sample_is_blind_until_answered(app):
    for path in ("/", "/week/3", "/packets", "/packet/iss_00aa11bb22cc33dd", "/record/usage/use_s1",
                 "/record/relation/rel_a", f"/source/{SID}", "/text/ver_test?p=p1", "/decisions", "/static/app.css",
                 "/static/app.js"):
        status, body, headers = _call(app, path)
        assert status == 200, path
    status, body, headers = _call(app, "/week/3")
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    for hidden in ("reader-a", "reader-b", "one_reader", "readers_disagree", "disputed"):
        assert hidden not in body, hidden                         # no models, no agreement, no state
    assert "<mark>I prayed every night for God to heal me.</mark>" in body
    assert "/record/usage/use_s2" not in body                      # the record page opens after answering
    status, body, _ = _call(app, "/packet/iss_00aa11bb22cc33dd")
    assert "Your verdict" not in body and "<mark>Alan Chambers, president of</mark>" in body
    assert "<mark>Exodus</mark>" in body                            # a mark across blocks stays balanced
    assert _call(app, "/week/9")[0] == 404 and _call(app, "/record/usage/nothing")[0] == 404
    assert _call(app, "/static/../server.py")[0] == 404


def test_other_hosts_and_origins_are_refused(app):
    assert _call(app, "/", host="evil.example:8766")[0] == 403          # DNS rebinding
    body = {"what": "week", "week": 3, "n": 1, "verdict": "agree"}
    assert _call(app, "/api/answer", body, origin="http://evil.example")[0] == 403
    assert _call(app, "/api/answer", body, origin=None)[0] == 403
    assert _call(app, "/api/answer", body, ctype="text/plain")[0] == 403
    assert _call(app, "/api/answer", body, host="box.tail0.ts.net:8766", origin="https://box.tail0.ts.net:8766")[0] == 200


def test_an_answer_a_correction_a_clear_and_an_undo_are_researcher_decisions(app, conn):
    status, body, _ = _call(app, "/api/answer", {"what": "week", "week": 3, "n": 1, "verdict": "correct",
                                                 "fields": {"speaker": "Alan Chambers", "stance": "endorses"},
                                                 "note": "He asks to be healed."})
    assert status == 200
    html = json.loads(body)["html"]
    assert "answered" in html and "/record/usage/use_s2" in html and "stance: describes neutrally → in favour" in html
    row = conn.execute("SELECT speaker, stance, review_state FROM usage WHERE id = 'use_s2'").fetchone()
    assert tuple(row) == ("Alan Chambers", "endorses", "confirmed")
    d = conn.execute("SELECT * FROM decision WHERE target_id = 'use_s2' ORDER BY seq DESC LIMIT 1").fetchone()
    assert (d["actor_kind"], d["action"]) == ("researcher", "edit")
    assert json.loads(d["new_state"])["answer"]["key"] == "week-03#1"

    status, body, _ = _call(app, "/api/answer", {"what": "week", "week": 3, "n": 1, "verdict": "correct"})
    assert status == 400 and "change a field" in json.loads(body)["error"]

    status, body, _ = _call(app, "/api/answer", {"what": "week", "week": 3, "n": 2, "verdict": "b"})
    assert status == 200
    states = dict(conn.execute("SELECT id, review_state FROM relation WHERE id IN ('rel_a', 'rel_b')").fetchall())
    assert states == {"rel_a": "rejected", "rel_b": "confirmed"}

    status, body, _ = _call(app, "/api/clear", {"key": "week-03#1"})
    assert status == 200 and 'class="item open"' in json.loads(body)["html"]
    row = conn.execute("SELECT speaker, stance, review_state FROM usage WHERE id = 'use_s2'").fetchone()
    assert tuple(row) == ("Alan Chambers", "describes", "proposed")

    ruling = conn.execute("SELECT id FROM decision WHERE target_id = 'rel_a' AND action = 'reject'").fetchone()[0]
    status, body, _ = _call(app, "/api/undo", {"decision": ruling, "reason": "Second look."})
    assert status == 200
    assert conn.execute("SELECT review_state FROM relation WHERE id = 'rel_a'").fetchone()[0] == "disputed"
    status, body, _ = _call(app, "/api/undo", {"decision": ruling, "reason": "again"})
    assert status == 400 and "already undone" in json.loads(body)["error"]


def test_a_packet_is_answered_and_its_reviewer_note_is_a_models(app, conn):
    status, body, _ = _call(app, "/packet/iss_00aa11bb22cc33dd")
    assert "not checked by you" in body and "Cannot tell from the passage." in body
    status, body, _ = _call(app, "/api/answer", {"what": "packet", "issue": "iss_00aa11bb22cc33dd", "verdict": "a",
                                                 "note": "member, not leader"})
    assert status == 200
    states = dict(conn.execute("SELECT id, review_state FROM relation WHERE id IN ('rel_a', 'rel_b')").fetchall())
    assert states == {"rel_a": "rejected", "rel_b": "confirmed"}        # A is rel_b in this packet
    assert "packet:iss_00aa11bb22cc33dd" in researcher.answers(conn, "packet:")
    status, body, _ = _call(app, "/packets")
    assert "A is right" in body


def test_rule_from_a_record_page_needs_a_reason(app, conn):
    status, body, _ = _call(app, "/api/rule", {"table": "usage", "id": "use_s3", "action": "confirm", "reason": ""})
    assert status == 400
    status, body, _ = _call(app, "/api/rule", {"table": "usage", "id": "use_s3", "action": "confirm", "reason": "Right."})
    assert status == 200
    status, body, _ = _call(app, "/record/usage/use_s3")
    assert "checked by you" in body


def test_the_packet_markdown_is_escaped():
    html = pages.markdown("<script>alert(1)</script> **bold** <https://example.org/x?a=1&b=2>")
    assert "<script>" not in html and "<strong>bold</strong>" in html
    assert 'href="https://example.org/x?a=1&amp;b=2"' in html
