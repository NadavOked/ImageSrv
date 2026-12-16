"""#3321 / #3655-#3675 (10/12): ``matched`` בשלושה כללים של פס הייצור -- B1 (קבלת דיסק מאוחר) ו-B38 (המטרה); B22 אינו כאן בכוונה.

**מה "התאמה" אומרת כאן** (הצעה של הכותב, נדב 10/12: "המוח מציע"): פסק המוח מול מה שהקוד הישן **עשה בפועל**.

- **B1:** ``ACCEPT`` מתאים כש-`prodline.note_report` קשר לדיסק שורה (``joined``); ``REFUSE`` מתאים כשלא קשר. הקוד הישן אינו בודק SMART
  ובדיקת כתיבה, ולכן ``REFUSE`` מול דיסק שהתקבל הוא אי-התאמה אמיתית.
- **B38:** אף קוד ישן אינו צורך את המטרה, ולכן הקוד הישן הוא מספר הגלים שהסבב **ריץ**: ``FASTEST_DISK`` = גל אחד, ``MOST_PER_HOUR`` = יותר.
  נמדד רק סבב שנסגר מעצמו (``room_done``) בלי מגירות שדולגו או בוטלו.

``None`` = לא נמדד (עיקרון 5): אינו התאמה ואינו אי-התאמה.

**בקרה שלילית:** מחזירים את ``joiner.py``, ``joinwatch.py``, ``line.py`` ו-``room.py`` לבסיס (כולם, לא חלק).
"""

from __future__ import annotations

import json

import pytest

from server.brain import joiner as J
from server.brain import line as L


# --- B1: הפונקציה הטהורה ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("verdict,actual,reported,expected", [
    (J.ACCEPT, "joined:writing", "waiting", True),         # קיבלנו, והקוד הישן קיבל
    (J.ACCEPT, "not_joined", "waiting", False),            # קיבלנו, והקוד הישן דחה (אין שם פנוי)
    (J.REFUSE, "joined:writing", "waiting", False),        # היינו דוחים (SMART אדום), והקוד הישן קיבל
    (J.REFUSE, "not_joined", "waiting", True),             # שניהם דוחים
    (J.ACCEPT, "joined:failed", "failed", True),           # נקשר ואחר כך נכשל: הקבלה הייתה
])
def test_b1_the_verdict_against_what_the_old_code_did(verdict, actual, reported, expected):
    assert J.old_match(verdict, actual, reported) is expected


@pytest.mark.parametrize("verdict,actual,reported", [
    (J.UNDECIDED, "joined:writing", "waiting"),            # המוח לא הכריע
    ("WAITING", "joined:writing", "waiting"),              # פסק של שאלה אחרת
    (None, "joined:writing", "waiting"),
    (J.ACCEPT, None, "waiting"),                           # ה-DB לא נקרא: אינו "לא התקבל"
    (J.REFUSE, None, "waiting"),
    (J.ACCEPT, "garbage", "waiting"),
    (J.ACCEPT, 7, "waiting"),
    (J.ACCEPT, "not_joined", "failed"),                    # הקוד הישן לעולם אינו מקבל דיסק שדיווח failed: לא הייתה החלטה
    (J.REFUSE, "not_joined", "skipped"),
    (J.ACCEPT, "not_joined", "cancelled"),
])
def test_b1_not_measured_is_neither_a_match_nor_a_mismatch(verdict, actual, reported):
    assert J.old_match(verdict, actual, reported) is None


def test_b1_the_states_the_old_code_never_accepts_are_the_ones_prodline_names():
    from server.rounds import prodline                                      # noqa: PLC0415

    assert tuple(J.NOT_A_CANDIDATE) == tuple(prodline.NO_NAME_STATES)


# --- B1: דרך ה-API (המנוע האמיתי, והערך ב-DB) -----------------------------------------------------------------------

pytest.importorskip("fastapi")

from test_brain_joiner_3064 import _line, _rows                             # noqa: E402
from test_prodline_3181 import CLONER1, _progress, _t                        # noqa: E402
from test_server_room import room_server                                      # noqa: E402,F401


def _smart(rs, wave, serial, port, verdict):
    rs["ctx"].conn.execute("INSERT INTO disk_events (session_id, mac, disk, port, serial, verdict, updated_at)"
                           " VALUES (?, ?, ?, ?, ?, ?, '2026-12-10T10:00:00+00:00')",
                           (wave, CLONER1, f"sd{chr(96 + port)}", port, serial, verdict))
    rs["ctx"].conn.commit()


def _matched(rs, serial):
    return [(r["verdict"], r["matched"]) for r in _rows(rs, "B1", serial)]


def test_b1_matched_is_written_from_what_prodline_did_with_the_disk(room_server):
    """שלושה דיסקים נכנסים לפס שיש בו שני שמות בתור: שניים מתקבלים בקוד הישן, והשלישי נדחה (אין שם פנוי).
    המוח אומר REFUSE על הראשון (SMART אדום, שהקוד הישן אינו בודק), ACCEPT על השני והשלישי, ו-UNDECIDED על הרביעי."""
    rs = room_server
    wave = _line(rs)
    _smart(rs, wave, "N1", 6, "fail")
    _smart(rs, wave, "N2", 7, "ok")
    _smart(rs, wave, "N3", 8, "ok")                    # זה שנדחה: אין שם
    ok = {"write_preflight": {"state": "ok", "mbps": 400}}
    _progress(rs, wave, CLONER1, [_t("sdf", "N1", 6, "waiting", **ok), _t("sdg", "N2", 7, "waiting", **ok),
                                  _t("sdh", "N3", 8, "waiting", **ok), _t("sdi", "N4", 9, "waiting", **ok)])
    assert _matched(rs, "N1") == [("REFUSE", 0)], "הקוד הישן קיבל דיסק עם SMART אדום: אי-התאמה"
    assert _matched(rs, "N2") == [("ACCEPT", 1)]
    assert _matched(rs, "N3") == [("ACCEPT", 0)], "המוח היה מקבל, והקוד הישן דחה: אין שם פנוי"
    assert _matched(rs, "N4") == [("UNDECIDED", None)], "אין SMART: לא הוכרע, לא נמדד"


# --- B38 -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("verdict,waves,expected", [
    (L.FASTEST_DISK, 1, True), (L.FASTEST_DISK, 2, False), (L.MOST_PER_HOUR, 3, True), (L.MOST_PER_HOUR, 1, False),
    (L.UNDECIDED, 1, None), ("KEEP", 1, None), (None, 1, None),
    (L.FASTEST_DISK, 0, None), (L.FASTEST_DISK, None, None), (L.MOST_PER_HOUR, True, None), (L.MOST_PER_HOUR, "2", None)])
def test_b38_the_objective_against_the_waves_the_round_ran(verdict, waves, expected):
    assert L.objective_match(verdict, waves) is expected


@pytest.fixture()
def conn(tmp_path):
    from server import db                                                   # noqa: PLC0415

    L.forget()
    c = db.connect(tmp_path / "b38.db")
    yield c
    L.forget()


def _round(conn, round_id, state, waves, *, skipped=(), cancelled=(), done=True):
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, wave_number, skipped_serials, cancelled_serials,"
                 " opened_by, created_at) VALUES (?, 'img', 9, ?, ?, ?, ?, 'noc', '2026-12-10T10:00:00+00:00')",
                 (round_id, state, waves, json.dumps(list(skipped)), json.dumps(list(cancelled))))
    if done:
        conn.execute("INSERT INTO journal (ts, event, detail, round_id) VALUES ('2026-12-10T11:00:00+00:00', 'room_done', 'x', ?)",
                     (round_id,))
    conn.commit()


def _objective(conn, round_id, *, target, drawers):
    assert L.decide_objective(conn, round_id=round_id, target=target, drawers=drawers, cloners=2) is not None


def _b38(conn, round_id):
    return [(r["verdict"], r["matched"]) for r in conn.execute(
        "SELECT verdict, matched FROM brain_decisions WHERE rule = 'LINE' AND action = 'OBJECTIVE' AND round_id = ?", (round_id,))]


def test_b38_a_round_that_closed_by_itself_gets_its_match_from_the_waves(conn):
    _objective(conn, "r1", target=5, drawers=9)               # FASTEST_DISK
    _objective(conn, "r2", target=20, drawers=9)              # MOST_PER_HOUR
    _objective(conn, "r3", target=20, drawers=9)              # MOST_PER_HOUR, אבל הקוד הישן סיים בגל אחד
    _round(conn, "r1", "closed", 1)
    _round(conn, "r2", "closed", 3)
    _round(conn, "r3", "closed", 1)
    assert L.settle_objectives(conn) == 3
    assert _b38(conn, "r1") == [("FASTEST_DISK", 1)]
    assert _b38(conn, "r2") == [("MOST_PER_HOUR", 1)]
    assert _b38(conn, "r3") == [("MOST_PER_HOUR", 0)], "המוח אמר 'יותר מגל', והסבב נגמר בגל אחד"


def test_b38_what_is_not_evidence_stays_null_and_an_open_round_waits(conn):
    for rid in ("open", "operator", "skipped", "failed", "unknown", "cancelled"):
        _objective(conn, rid, target=5, drawers=9)
    _objective(conn, "undecided", target=5, drawers=None)
    _round(conn, "open", "active", 1)
    _round(conn, "operator", "closed", 1, done=False)         # המפעיל סגר מוקדם: אין room_done
    _round(conn, "skipped", "closed", 1, skipped=["S1"])
    _round(conn, "cancelled", "closed", 1, cancelled=["S2"])
    _round(conn, "failed", "failed", 1)
    _round(conn, "undecided", "closed", 1)
    assert L.settle_objectives(conn) == 0                     # "unknown": אין שורה ב-room_rounds. כולם נשארים ריקים
    for rid in ("open", "operator", "skipped", "cancelled", "failed", "unknown"):
        assert _b38(conn, rid)[0][1] is None, rid
    assert _b38(conn, "undecided") == [("UNDECIDED", None)]
    conn.execute("UPDATE room_rounds SET state = 'closed' WHERE id = 'open'")
    conn.execute("INSERT INTO journal (ts, event, detail, round_id) VALUES ('2026-12-10T11:00:00+00:00', 'room_done', 'x', 'open')")
    conn.commit()
    assert L.settle_objectives(conn) == 1, "אחרי שנסגר, באותו תהליך, הוא נמדד"
    assert _b38(conn, "open") == [("FASTEST_DISK", 1)]
    assert L.settle_objectives(conn) == 0, "פעם אחת: לא נדרס ולא נספר שוב"


def test_b38_the_room_tick_settles_it(room_server):
    """הדופק של החדר הוא שמחבר: בלי הקריאה ב-`room.tick` ה-matched לא היה מתמלא לעולם."""
    from server.rounds import room                                          # noqa: PLC0415

    ctx = room_server["ctx"]
    L.forget()
    _objective(ctx.conn, "rnd_tick", target=20, drawers=9)
    _round(ctx.conn, "rnd_tick", "closed", 2)
    assert _b38(ctx.conn, "rnd_tick") == [("MOST_PER_HOUR", None)]
    room.tick(ctx.conn, ctx.store)
    assert _b38(ctx.conn, "rnd_tick") == [("MOST_PER_HOUR", 1)]
