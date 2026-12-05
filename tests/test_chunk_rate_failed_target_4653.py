"""#4653 (שני חצאים): ``רושם קצב על הורדה שנכשלה`` ו-``סבב שיעד בו נכשל מלמד את מודל הקצב אובדן``.

ברזל 02/12 (`lab/metal-1126/runs/r2528-cable`):

- 17:06:43 `chunk_fetch_rate` "הסתיימה בקצב 8.4MB/s (36s)" על הורדה שנקטעה (curl rc=23, apply rc=5, 430/7621 חתיכות).
  הסוכן אומר ב-`ended` אם ההורדה הסתיימה נקי (`fetch_ok`, ‏rc=0 בשני הצדדים), והשרת רושם קצב **רק** על ראיה חיובית.
- 17:10:47 `chunk_rate_recorded` "loss=413.26permille ... teaches" אף שמכונה אחת נכשלה באותו גל (`client_failed`
  17:10:32, `disk_failure cause=removed`). גל שיעד בו נכשל אינו מלמד: `skip = target_failed`.

**בקרה שלילית:** מחזירים את `chunkpass.py`, `chunk_rate.py` ו-`api.py` לבסיס -- הטסטים נכשלים על ערכים (שורת קצב
שנרשמה לפי שדה שלא היה צריך להירשם, `teaches` ו-`skip`, הקצב של הגל הבא), לא על `ImportError`.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from server import db
from server.rounds import chunkpass

from conftest import MANIFEST_256
from test_chunk_rate_3163 import basis_of, taught, wave
from test_chunksend_2533 import _index_the_image, _room_wave
from test_server_room import CLONER1, room_server  # noqa: F401 -- room_server הוא fixture

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _rows(conn, table):
    return [dict(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]


# --- חצי א: קצב ההורדה ------------------------------------------------------------------------------------------


def _fetch(conn, told, *, rnd=2):
    """`ended` של מחשב `c` שהוריד: 10 חתיכות של 4MB ב-10 שניות (4MB/s), עם מה ש`fetch_ok` של הסוכן אמר."""
    said = []
    log = chunkpass.PassLog(lambda *a: said.append(a), 4.0)
    log.conn = conn
    if told is not None:
        log.fetch_told("S", 3, rnd, "c", {"state": "ended", "fetch_ok": told})
    log.reported("S", 3, rnd, "c", "fetch", {"C1": None}, None, None, None, now=110.0, held=19, began=(100.0, 9))
    return said, [r for r in _rows(conn, "chunk_pass_counters") if r["pass"] == rnd][0]


def test_a_download_that_ended_clean_is_recorded_with_its_rate(conn):
    said, row = _fetch(conn, True)
    assert row["fetch_s"] == 10.0 and row["fetch_mbps"] == pytest.approx(4.0)
    assert any("הסתיימה בקצב 4.0MB/s" in detail for _e, detail, _s in said), said


def test_a_download_the_agent_says_failed_leaves_no_rate_and_says_so(conn):
    said, row = _fetch(conn, False)                  # 9 -> 19 chunks moved in 10 s, and the agent says curl/apply failed
    assert row["kind"] == "fetch" and row["fetch_s"] is None and row["fetch_mbps"] is None, row
    [(_e, detail, _s)] = [x for x in said if x[0] == "chunk_fetch_rate"]
    assert "נכשלה" in detail and "MB/s" not in detail, detail


@pytest.mark.parametrize("told", [None, "yes", 1])
def test_a_download_the_agent_did_not_vouch_for_leaves_no_rate(conn, told):
    """סוכן ישן, או `fetch_ok` שאינו בוליאני, הוא "לא נאמר" -- לא הצלחה (עיקרון 5)."""
    said, row = _fetch(conn, told)
    assert row["fetch_mbps"] is None and row["fetch_s"] is None, row
    assert any("לא נמדד" in detail for _e, detail, _s in said), said


def test_fetch_ok_is_read_only_for_the_message_it_came_with(conn):
    log = chunkpass.PassLog(lambda *a: None, 4.0)
    log.conn = conn
    log.fetch_told("S", 3, 2, "c", {"state": "ended", "fetch_ok": True})
    log.reported("S", 3, 2, "c", "fetch", {"C1": None}, None, None, None, now=110.0, held=19, began=(100.0, 9))
    log.reported("S", 3, 3, "c", "fetch", {"C1": None}, None, None, None, now=110.0, held=19, began=(100.0, 9))   # pass 3: nothing said
    by_pass = {r["pass"]: r for r in _rows(conn, "chunk_pass_counters")}
    assert by_pass[2]["fetch_mbps"] == pytest.approx(4.0) and by_pass[3]["fetch_mbps"] is None


def test_the_route_hands_the_agents_word_to_the_pass_log_before_the_report(room_server):
    """`POST /agent/chunk-pass`: `fetch_ok` של הגוף מגיע ל-`PassLog.fetch_told` לפני `ChunkEngine.report` של אותה הודעה."""
    ctx, anon = room_server["ctx"], room_server["anon"]
    _index_the_image(ctx)
    wave, _hello = _room_wave(room_server)
    part = next(p["index"] for p in MANIFEST_256["partitions"] if p.get("file"))
    order = []
    told, report = ctx.chunk.passlog.fetch_told, ctx.chunk.report
    ctx.chunk.passlog.fetch_told = lambda *a: (order.append(("told", a)), told(*a))[1]
    ctx.chunk.report = lambda *a: (order.append(("report", a[:2])), report(*a))[1]
    body = {"mac": CLONER1, "session_id": wave, "part": part, "pass": 2, "state": "ended", "fetch_ok": False,
            "targets": [{"serial": "S1", "write_mbps": 150}]}
    answer = anon.post("/api/v1/agent/chunk-pass", json=body)
    assert answer.status_code == 200, answer.text
    assert [kind for kind, _a in order] == ["told", "report"], order
    assert order[0][1][:4] == (wave, part, 2, CLONER1) and order[0][1][4]["fetch_ok"] is False, order


# --- חצי ב: גל שיעד בו נכשל ---------------------------------------------------------------------------------------


def _wave_members(conn, sid, members):
    """סבב עם מכונות: `members` = [(mac, מצב, [מצבי המגירות])]."""
    conn.execute("INSERT OR IGNORE INTO groups (id, label, role) VALUES ('g', 'g', 'cloner')")
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
                 " opened_by, created_at, last_join_at) VALUES (?, 'g', 'i', 'ROOM', 2, 1, 'running', 'x', ?, 0)",
                 (sid, db.now_iso()))
    for mac, state, drawers in members:
        conn.execute("INSERT INTO session_members (session_id, mac, state, updated_at, targets_json) VALUES (?,?,?,?,?)",
                     (sid, mac, state, db.now_iso(), json.dumps([{"serial": f"s{i}", "state": d}
                                                                  for i, d in enumerate(drawers)])))
    conn.commit()


def _skip(conn, sid):
    return json.loads(conn.execute("SELECT stream FROM wave_rates WHERE session_id = ?",
                                   (sid,)).fetchone()["stream"])["chunk"]["skip"]


@pytest.mark.parametrize("members", [
    [("aa:00", "failed", ["failed"]), ("bb:00", "done", ["done"])],        # r2528: a machine whose drawer was pulled
    [("aa:00", "partial", ["done", "failed"]), ("bb:00", "done", ["done"])],
    [("aa:00", "writing", ["failed"]), ("bb:00", "writing", ["writing"])],  # a drawer failed, the machine still goes on
])
def test_a_wave_in_which_a_target_failed_teaches_nothing_and_does_not_move_the_rate(conn, members):
    assert wave(conn, "w1") == "600m"
    assert wave(conn, "w2") == "700m"
    _wave_members(conn, "w3", members)
    wave(conn, "w3", lost=2000)                                  # 40% "lost" -- the pulled drawer's chunks, not the cable's
    assert taught(conn, "w3") is False and _skip(conn, "w3") == "target_failed"
    assert wave(conn, "w4") == "800m" and basis_of(conn, "w4") == "chunk_up"     # from w2, as if w3 had not run
    assert any("teaches nothing: target_failed" in r["detail"]
               for r in conn.execute("SELECT detail FROM journal WHERE event = 'chunk_rate_recorded'"))


def test_a_pulled_disk_on_record_alone_is_a_failed_target(conn):
    wave(conn, "w1")
    _wave_members(conn, "w2", [("aa:00", "writing", ["writing"]), ("bb:00", "writing", ["writing"])])
    conn.execute("INSERT INTO disk_failures (session_id, mac, dev, serial, at, cause) VALUES ('w2','aa:00','sda','s0',?,'removed')",
                 (db.now_iso(),))
    conn.commit()
    wave(conn, "w2", lost=2000)
    assert taught(conn, "w2") is False and _skip(conn, "w2") == "target_failed"


def test_a_wave_whose_machines_all_wrote_still_teaches_the_loss(conn):
    wave(conn, "w1")
    _wave_members(conn, "w2", [("aa:00", "done", ["done"]), ("bb:00", "done", ["done", "done"])])
    wave(conn, "w2", lost=10)
    assert taught(conn, "w2") is True and _skip(conn, "w2") is None
    assert wave(conn, "w3") == "525m" and basis_of(conn, "w3") == "chunk_down"     # 700m x 0.75


def test_a_member_whose_targets_cannot_be_read_is_not_proven_clean(conn):
    wave(conn, "w1")
    _wave_members(conn, "w2", [("aa:00", "writing", [])])
    conn.execute("UPDATE session_members SET targets_json = '{not json' WHERE session_id = 'w2'")
    conn.commit()
    wave(conn, "w2", lost=10)
    assert taught(conn, "w2") is False and _skip(conn, "w2") == "targets_unread"
