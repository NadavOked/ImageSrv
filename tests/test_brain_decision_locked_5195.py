"""#5195 -- החלטת מוח שנרשמת מתוך מסך החדר לא אובדת ב-`database is locked` כשתהליכון אחר עושה commit באמצע.

**מה נמדד (lab-A, 11/12, שני משכפלי VM):** 6 שורות `database is locked` ב-`brain_decisions` (`K-STUCK` ו-`K3`), בזוגות, בתחילת גל.
`memory._write` כבר לוקח `_settle` + `_write_lock` + `writing`, ולכן לא היה מי שמחזיק את נעילת הכתיבה: השורש הוא **תמונת קריאה ישנה על
אותו חיבור**. `room.status_view` רץ בלולאה `for row in conn.execute("SELECT ... FROM machines")` וקרא מתוך הגוף ל-`drawer_list` ->
`drawerstuck.watch` / `etasmooth.watch` -> `memory.record`. ה-cursor של הלולאה עדיין פעיל, ולכן על החיבור פתוחה טרנזאקציית קריאה (WAL)
בתמונה שהתחילה בצעד הראשון. כל hello שעושה commit בזמן הלולאה (ובגל זה כל כמה מאות ms) מייתר את התמונה, ו-INSERT של ההחלטה (שדרוג
קריאה לכתיבה) נכשל **מיד** ב-`SQLITE_BUSY_SNAPSHOT` -- שמדווח כ-`database is locked` -- בלי להמתין ל-`busy_timeout`. לכן הגדלת
`busy_timeout` לא הייתה עוזרת, ולכן הכשל בא בזוגות: אותה איטרציה, שתי החלטות.

**התיקון:** שאילתת המכונות נקראת במלואה (`fetchall`) לפני הלולאה, כך שאין cursor פעיל כשההחלטה נכתבת.

מה נבדק: (1) תהליכון אחר עושה commit באמצע הלולאה, וההחלטה שנרשמה מתוכה נשמרת (ולא `None`); (2) ללא ה-commit הזר היא נשמרת
כמו תמיד; (3) כשל כתיבה אמיתי עדיין נרשם ביומן בשם ההחלטה ואינו נבלע.
"""

from __future__ import annotations

import logging
import threading

from server import db
from server.brain import memory, veto
from server.rounds import room
from test_server_room import CLONER1, cloner_hello, room as room_json, room_body, room_server  # noqa: F401 -- room_server: fixture


def _open_round(rs) -> None:
    deploy, anon = rs["deploy"], rs["anon"]
    assert deploy.post("/api/console/room", json=room_body(rs, 2, {CLONER1: ["S1", "S2"]})).status_code == 200
    cloner_hello(anon, CLONER1, ["S1", "S2"])


def _commit_from_another_thread(ctx) -> None:
    """מה ש-hello עושה בגל: תהליכון אחר, חיבור אחר, כתיבה ו-commit."""
    def write():
        db.journal(ctx.conn, "hello_probe", "x")
    other = threading.Thread(target=write)
    other.start()
    other.join(10)
    assert not other.is_alive()


def _record_from_the_drawer_loop(monkeypatch, ctx, *, foreign_commit: bool) -> list:
    """מחליף את `drawerstuck.watch` (הנקרא מתוך הלולאה של `status_view`) בקריאה אחת ל-`memory.record` -- ההחלטה, על החיבור של הלולאה."""
    got: list = []

    def watch(conn, round_id, mac, target, started_at, old_rate_bps):
        if got:
            return None
        if foreign_commit:
            _commit_from_another_thread(ctx)
        got.append(memory.record(conn, mode="shadow", rule="K-STUCK", point="5195", action="DRAWER_STUCK", verdict="MOVING",
                                 reason="#5195", entity=("round", round_id or "none"), round_id=round_id))
        return None

    monkeypatch.setattr(room.drawerstuck, "watch", watch)
    return got


def _rows(ctx) -> list:
    return ctx.conn.execute("SELECT id FROM brain_decisions WHERE rule = 'K-STUCK' AND point = '5195'").fetchall()


def test_a_decision_recorded_inside_the_room_view_survives_a_commit_of_another_thread(room_server, monkeypatch):
    ctx = room_server["ctx"]
    veto.forget()
    _open_round(room_server)
    got = _record_from_the_drawer_loop(monkeypatch, ctx, foreign_commit=True)
    assert room_server["deploy"].get("/api/console/room").status_code == 200
    assert got and got[0] is not None, "the decision was lost: database is locked on a stale read snapshot"
    assert len(_rows(ctx)) == 1


def test_the_same_decision_without_a_foreign_commit_is_recorded(room_server, monkeypatch):
    ctx = room_server["ctx"]
    veto.forget()
    _open_round(room_server)
    got = _record_from_the_drawer_loop(monkeypatch, ctx, foreign_commit=False)
    assert room_server["deploy"].get("/api/console/room").status_code == 200
    assert got and got[0] is not None
    assert len(_rows(ctx)) == 1


def test_a_write_that_really_fails_is_still_named_in_the_log_and_not_swallowed(room_server, caplog):
    ctx = room_server["ctx"]
    ctx.conn.execute("DROP TABLE brain_decisions")
    ctx.conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        got = memory.record(ctx.conn, mode="shadow", rule="K-STUCK", action="DRAWER_STUCK", verdict="STUCK", reason="x")
    assert got is None
    assert any("K-STUCK DRAWER_STUCK STUCK was not remembered" in r.getMessage() for r in caplog.records)
