"""#2531 (room <-> interrupt): `_attach_wave`, הצמדת גל לסבב, כ-leaf.

`interrupt` (המשך הסבב אחרי שאלת "כתוב מחדש") קרא ל-`room._attach_wave`, ו-`room` מייבא את `interrupt` בתוך פונקציות: מעגל. הפונקציה
נשענת על `room_state` ו-`room_targets` (קבוצת המשכפלים, חישובי הצפי והרשימה) ועל `server.db`, `brain` ו-`sessions` בלבד, ולכן יושבת כאן
בלי ייבוא של `room` או של `interrupt`. `room.py` מייבא את השם בחזרה (`room._attach_wave` הוא אותו אובייקט). הגוף הועבר כפי שהוא, בלי
שינוי התנהגות; מי שמזייף את `update_one` של ההצמדה מזייף אותו כאן (`room_wave.update_one`).
"""

from __future__ import annotations

import sqlite3

from server.brain import cpucap, services as brain_services
from server.db import SqlConnection, journal, update_one
from server.rounds.room_state import CLONERS_GROUP, _expected, _roster
from server.rounds.room_targets import _IN_ROOM
from server.rounds.sessions import SessionError, SessionStore


def _attach_wave(conn: SqlConnection, store: SessionStore,
                 round_row: sqlite3.Row, total: int) -> None:
    """מצמיד לסבב גל — קיים או חדש.

    **קודם מאמצים.** גל שנפתח ואיש לא הספיק להצביע עליו כבר מחזיק את
    חריץ המולטיקאסט היחיד, ופתיחת גל נוסף הייתה נכשלת ב-`TAKEN` בכל
    דופק מכאן והלאה. הזיהוי הוא קבוצה + קידומת + אימג' — חתימה שסבב
    כיתה אינו נושא.
    """
    existing = store.active_for_group(CLONERS_GROUP)
    opened_here = False
    if (existing is not None and existing["prefix"] == "ROOM"
            and existing["image_id"] == round_row["image_id"]):
        wave_id = existing["id"]
    else:
        machines = conn.execute(
            f"SELECT COUNT(*) AS n FROM machines WHERE {_IN_ROOM}"
        ).fetchone()["n"]
        brain_services.gate(conn, point="attach_wave", round_id=round_row["id"])      # K13 (צל)
        if cpucap.gate(conn, point="attach_wave", round_id=round_row["id"],
                       live=len(store.active_pulls())).hold:      # K12: רק `brain_cpu_gate` דלוק; הדופק הבא ינסה שוב
            return
        try:
            wave_id = store.open(
                CLONERS_GROUP, round_row["image_id"], prefix="ROOM",
                expected_clients=_expected(round_row, machines), opened_by="",
                expand_partition=round_row["expand_partition"],
                roster=_roster(round_row),
            )
        except SessionError:
            # החריץ תפוס בידי סבב אחר. **לא נבלע**: המצב כבר ביומן
            # (`room_wave_lost`) וגם על המסך (`wave_state: closed`),
            # והדופק הבא ינסה שוב. חריגה כאן הייתה מייצרת
            # `room_tick_failed` בכל hello — רעש שמכסה על השורה שכן
            # אומרת משהו.
            return
        opened_here = True
    if not update_one(
        conn,
        "UPDATE room_rounds SET wave_session_id = ?, wave_number = wave_number + 1"
        " WHERE id = ? AND state = 'active' AND wave_session_id IS NULL",
        (wave_id, round_row["id"]),
    ):
        # תהליכון אחר הקדים אותנו. גל שאיש אינו מצביע עליו יחזיק את החריץ
        # לנצח, ולכן סוגרים את מה ש**אנחנו** פתחנו — אבל רק אחרי שנבדק
        # שהסבב אינו מצביע עליו: המנצח יכול היה לאמץ בדיוק את הגל הזה
        # (זה הענף הראשון כאן), וסגירתו הייתה מחזירה את החדר למצב שממנו
        # באנו. שאילתה, ולא הנחה — הראיה החיובית היא שהמצביע אינו שלנו.
        if opened_here and conn.execute(
            "SELECT 1 FROM room_rounds WHERE id = ? AND wave_session_id = ?",
            (round_row["id"], wave_id),
        ).fetchone() is None:
            store.close(wave_id, "")
        return
    conn.commit()
    journal(conn, "room_wave",
            f'{round_row["id"]} wave={round_row["wave_number"] + 1}'
            f' written={total}/{round_row["target_drives"]}', round_id=round_row["id"])
