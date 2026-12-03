"""#4546: the network-senses table (N4/N6/N8 per cloner) and `GET /api/console/network-senses`.

The rows are what `l2sense` recorded in `brain_decisions`, read through `memory.decisions`; this module only arranges them
(mockup 14 of the 01/12 package, item 10 of package B): per cloner the three senses, the state as a word and a tone, and the reason.
Negative control: without `server/brain/l2view.py` and the route, every test here fails.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server import db  # noqa: E402
from server.brain import l2sense, l2view, veto  # noqa: E402

A, B, C = "b4:2e:99:07:1a:c4", "78:ac:c0:9b:11:c2", "00:0e:0c:6c:26:0a"
T0 = 1_000_000.0
GOOD = {"v": 1, "window_s": 140, "age_s": 3, "igmp": {"queries": 4, "sources": ["10.44.12.1"], "versions": [2]}}


@pytest.fixture(autouse=True)
def _fresh_state():
    stores = (l2sense._last, l2sense._seen_sample, l2sense._absent_since)
    for store in stores:
        store.clear()
    veto.forget()
    yield
    for store in stores:
        store.clear()


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "senses.db")
    c.execute("PRAGMA foreign_keys = OFF")
    for n, mac in ((1, A), (2, B), (3, C)):
        c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, ?, 'g', '2026-12-01T00:00:00+00:00')", (mac, f"cloner-{n}"))
    return c


def _seen(conn, mac, now, ago_s):
    from datetime import datetime, timezone
    at = datetime.fromtimestamp(now - ago_s, timezone.utc).isoformat(timespec="seconds")
    conn.execute("INSERT OR REPLACE INTO net_devices (mac, last_seen) VALUES (?, ?)", (mac, at))


def _recorded(conn, mac, now, ago_s):
    """the rows were written just now (wall clock); say they were written `ago_s` before `now`"""
    from datetime import datetime, timezone
    at = datetime.fromtimestamp(now - ago_s, timezone.utc).isoformat(timespec="seconds")
    conn.execute("UPDATE brain_decisions SET at = ? WHERE entity_key = ?", (at, mac))


def _by_id(machine):
    return {s["id"]: s for s in machine["senses"]}


def test_a_cloner_that_just_came_up_is_pending_in_all_three_rows_with_the_window_text(conn):
    now = __import__("time").time()
    l2sense.note_hello(conn, A, None, now=now - 40)
    _recorded(conn, A, now, 40)
    _seen(conn, A, now, 5)
    [m] = l2view.table(conn, now)["machines"]
    assert m["name"] == "משכפל-1" and 38 <= m["since_s"] <= 42
    assert [s["id"] for s in m["senses"]] == ["N4", "N6", "N8"]
    for s in m["senses"]:
        assert s["state"] == "pending" and s["state_he"] == "עוד לא נמדד" and s["tone"] == "info"
        assert s["why"] == "חלון ההאזנה הראשון עוד לא הסתיים. התוצאה תופיע בעוד כדקה."
    assert [s["what"] for s in m["senses"]] == ["שאילת IGMP מגיעה למשכפל", "הצפת מולטיקאסט לפורט שלא ביקש", "תעבורה אחרת ברשת ההפצה"]


def test_a_cloner_that_does_not_send_a_listen_is_not_checked_and_n6_n8_say_same_as_n4(conn):
    now = __import__("time").time()
    l2sense.note_hello(conn, B, None, now=now - 720)
    l2sense.note_hello(conn, B, None, now=now - 720 + l2sense.ABSENT_GRACE_S)   # past the grace: the absence is real
    _seen(conn, B, now, 5)
    [m] = l2view.table(conn, now)["machines"]
    rows = _by_id(m)
    assert rows["N4"]["state"] == "not_checked" and rows["N4"]["state_he"] == "לא נבדק" and rows["N4"]["tone"] == "muted"
    assert "לעדכן סוכן" in rows["N4"]["why"] and "imagesrv-netwatch" in rows["N4"]["why"]
    assert rows["N6"]["why"] == rows["N8"]["why"] == "כמו N4" and rows["N6"]["same_as_n4"] and not rows["N4"]["same_as_n4"]


def test_a_real_listen_shows_the_state_words_and_tones(conn):
    now = __import__("time").time()
    l2sense.note_hello(conn, A, GOOD, now=now - 30)
    _seen(conn, A, now, 5)
    [m] = l2view.table(conn, now)["machines"]
    n4 = _by_id(m)["N4"]
    assert n4["state"] == "found" and n4["state_he"] == "נמצא" and n4["tone"] == "ok"
    assert all(s["state_he"] != "לא מוכר" for s in m["senses"]), "every state l2sense can write has a word"


def test_every_state_l2sense_can_write_has_a_word_and_a_tone():
    states = {l2sense.FOUND, l2sense.NONE_FOUND, l2sense.NOT_CHECKED, l2sense.PENDING, l2sense.FLOODED, l2sense.NOT_FLOODED,
              l2sense.UNMEASURED, l2sense.FOREIGN_SEEN, l2sense.QUIET}
    assert states <= set(l2view.STATE_HE) and states <= set(l2view.TONE)


def test_a_cloner_not_seen_for_a_quarter_of_an_hour_is_not_in_the_table_but_an_unknown_last_seen_is(conn):
    now = __import__("time").time()
    for mac in (A, B, C):
        l2sense.note_hello(conn, mac, GOOD, now=now - 2000)
    _seen(conn, A, now, l2view.FRESH_S + 60)      # gone
    _seen(conn, B, now, 20)                       # here
    #                                              C: no net_devices row -- "when was it seen" is not known, so it stays
    names = [m["name"] for m in l2view.table(conn, now)["machines"]]
    assert names == ["משכפל-2", "משכפל-3"]


def test_a_sense_that_was_never_recorded_is_said_not_hidden(conn):
    now = __import__("time").time()
    l2sense.record(conn, l2sense.n4_cloner(GOOD), ("machine", A))     # only N4
    _seen(conn, A, now, 5)
    [m] = l2view.table(conn, now)["machines"]
    rows = _by_id(m)
    assert rows["N4"]["state"] == "found"
    assert rows["N6"]["state"] is None and rows["N6"]["state_he"] == "לא נרשם" and rows["N8"]["tone"] == "muted"


def test_a_machine_without_any_sense_is_not_a_row(conn):
    assert l2view.table(conn, 1000.0) == {"machines": [], "fresh_s": l2view.FRESH_S}


def test_the_api_returns_the_table_to_a_signed_in_user_and_refuses_the_anonymous(tmp_path):
    from fastapi.testclient import TestClient

    from server.app import create_app
    from server.console import users
    app = create_app(tmp_path / "data", tmp_path / "images", "http://10.44.12.10:7712")
    ctx = app.state.ctx
    users.create(ctx.conn, "noc", "admin-pass-123", "admin", by="test", is_builtin=True, check_policy=False)
    ctx.conn.execute("PRAGMA foreign_keys = OFF")
    ctx.conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, 'cloner-1', 'g', '2026-12-01T00:00:00+00:00')", (A,))
    l2sense.note_hello(ctx.conn, A, None)
    admin, anon = TestClient(app), TestClient(app)
    assert admin.post("/api/console/login", json={"username": "noc", "password": "admin-pass-123"}).status_code == 200
    got = admin.get("/api/console/network-senses")
    assert got.status_code == 200
    [m] = got.json()["machines"]
    assert m["name"] == "משכפל-1" and [s["state"] for s in m["senses"]] == ["pending"] * 3
    assert anon.get("/api/console/network-senses").status_code == 401
    ctx.chunk.stop()
