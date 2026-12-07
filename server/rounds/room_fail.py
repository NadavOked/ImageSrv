"""#2531 (מקבץ A, פרוסה 3): `fail_wave`, הכתיבה האחת ש-`direct` צריך מ-`room`, כ-leaf.

`direct` מייבא את `room` ברמת המודול ו-`room` מייבא את `direct` בתוך פונקציות: מעגל. `fail_wave` כותב לטבלת `room_rounds` דרך
`server.db` בלבד, ולכן לא יכול לשבת ב-`room_state` (שהחוזה שלו: אין כתיבה ואין טעינת `server.db`). כאן הוא עומד לבדו. אין כאן
ייבוא של `room` או של `direct`. `room.py` מייבא את השם בחזרה, כך ש-`room.fail_wave` (קוראים קיימים, בדיקות) הוא אותו אובייקט.
הגוף הועבר כפי שהוא, בלי שינוי התנהגות.
"""

from __future__ import annotations

from server.db import SqlConnection, now_iso, update_one, writing


def fail_wave(conn: SqlConnection, session_id: str, reason: str,
              *, commit: bool = True) -> bool:
    """הופך כשל שולח לסופי בחדר; רק מפעיל יכול לפתוח אותו מחדש.

    `commit=False` — הקורא כבר בתוך טרנזאקציה (`sessions.fail` מריץ אותה
    כ-`related` באותו מעבר אטומי); אחרת הכתיבה עוברת ב-`update_one`, שגם
    משחרר נעילה כשאף שורה לא תאמה (#54), ומסתיימת ב-`writing` (#525).
    """
    sql = ("UPDATE room_rounds SET state = 'failed', failed_reason = ?, closed_at = ?"
           " WHERE wave_session_id = ? AND state = 'active'")
    args = (reason, now_iso(), session_id)
    if not commit:
        return conn.execute(sql, args).rowcount == 1
    with writing(conn):
        return update_one(conn, sql, args)
