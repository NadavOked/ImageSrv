"""#3685 (אפיק #3653): "עסוק" של הפעלה מחדש של dnsmasq (K13) מול "עסוק" של הפעלה מחדש של השרת (B3668a).

הוכרע בקטלוג שהם שני פסקים במכוון: dnsmasq פוגע בהפעלה של מחשב בסבב ולא בתהליך השרת. הטסט הזה הוא ההכרעה כקוד, בשלושה חלקים:

1. **תת-קבוצה.** כל מה ש-`services.busy_reason` רואה כעסוק (סבב חדר פעיל, גל חי, משיכה) רואה גם `busy_db.reason` -- אין חישוב
   מקביל שמחליט אחרת על אותן שורות.
2. **הפער מכוון.** קליטה והעברה בין אתרים עושות את השרת עסוק ואת dnsmasq לא.
3. **כשל בבדיקה = עסוק**, בשני הפסקים (עיקרון 5).

והקטלוג: פריט K13 נושא את ההכרעה והנימוק, ו-B3668a מפנה אליו.

**בקרה שלילית:** ראו את גוף ה-PR (הקטלוג מוחזר לבסיס).
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from server.brain import services
from server.db import connect
from server.rounds import sessions
from server.system import busy_db

REPO = Path(__file__).resolve().parent.parent
NOW = "2026-11-30T10:00:00+00:00"


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "k13.db")
    c.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    c.commit()
    return c


def _ctx(conn):
    return SimpleNamespace(conn=conn, store=sessions.SessionStore(conn))


def _session(conn, kind, state="running"):
    conn.execute(
        "INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
        " created_at, last_join_at, kind) VALUES ('s1', 'g', 'img', 'p', 1, 1, ?, 'x', ?, 0, ?)", (state, NOW, kind))
    conn.commit()


def _round(conn, state="active"):
    conn.execute(
        "INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at)"
        " VALUES ('r1', 'img', 1, ?, 'x', ?)", (state, NOW))
    conn.commit()


@pytest.mark.parametrize("make, why", [
    (lambda c: _round(c), "יש סבב פעיל"),
    (lambda c: _session(c, "multicast", "open"), "יש גל פעיל"),
    (lambda c: _session(c, "unicast"), "יש משיכה פעילה"),
])
def test_what_makes_dnsmasq_busy_also_makes_the_server_busy(conn, make, why):
    make(conn)
    assert services.busy_reason(_ctx(conn)) == why
    assert busy_db.reason(conn), "הפסק של dnsmasq רואה מה שהפסק של השרת לא רואה: חישוב מקביל"


def test_the_gap_is_on_purpose_a_capture_busies_the_server_but_not_dnsmasq(conn):
    conn.execute(
        "INSERT INTO tasks (id, mac, type, disk, image_id, name, state, created_by, created_at, updated_at)"
        " VALUES ('t1', 'aa:bb:cc:00:36:85', 'capture', 'sda', 'img', 'n', 'running', 'x', ?, ?)", (NOW, NOW))
    conn.commit()
    assert busy_db.reason(conn) == "קליטת אימג' רצה"
    assert services.busy_reason(_ctx(conn)) is None


def test_a_closing_round_busies_the_server_but_not_dnsmasq(conn):
    _round(conn, "closing")
    assert busy_db.reason(conn) == "יש סבב חדר פתוח או רץ"
    assert services.busy_reason(_ctx(conn)) is None


def test_a_check_that_failed_is_busy_for_dnsmasq(conn):
    broken = SimpleNamespace(conn=None, store=None)
    assert services.busy_reason(broken) == "לא ניתן לבדוק אם יש סבב פעיל"


def _items():
    with (REPO / "server" / "brain" / "catalog.toml").open("rb") as f:
        return {it["id"]: it for it in tomllib.load(f)["item"]}


def test_the_catalog_records_the_decision_and_its_reason():
    k13 = _items()["K13"]["note"]
    assert "#3685" in k13 and "פסק נפרד במכוון" in k13, "ההכרעה על 'עסוק' של dnsmasq אינה בפריט K13"
    assert "תת-קבוצה" in k13 and "capture" in k13, "הנימוק (למה הפער מכוון) אינו בפריט K13"
    assert "#3685" in _items()["B3668a"]["note"], "B3668a אינו מפנה להכרעה"
