"""כמה שרתי משנה מקבלים אימג' בו-זמנית (#1233, מוקאפ 11 שנדב אישר ב-01/12).

העברת אימג' מהראשי לשרת משנה (push) רצה היום ברגע שנפתחה. כשיש הרבה שרתי משנה על קו אחד, כולם יחד
מחנקים אותו. ההגדרה:

    `settings.intersite_parallel_transfers` — מספר שלם 0–10; **0 או חסר = בלי תור** (כמו היום)

מעבר לתקרה, העברה נוספת **ממתינה בתור** (`state = 'queued'`) עד שאחת מסתיימת — לפי סדר הפתיחה.

* ההגבלה היא על **שרתי משנה** ולא על העברות: שרת שכבר מקבל אימג' ומקבל עוד אחד לא תופס מקום נוסף.
* היא חלה על **push** בלבד. משיכה משרת משנה לראשי (pull) איננה "שרת שמקבל" ולא נתפסת בתור.
* השינוי תופס בתוך `POLL_S` גם להעברות שכבר ממתינות: הגדלה או איפוס ל-0 משחררים אותן.
* עיקרון 5: ערך פגום ב-DB (עריכה ידנית) הוא ברירת המחדל **עם שורת לוג**, והקונסולה מציגה את הערך שבתוקף.
"""

from __future__ import annotations

import logging

from server.db import SqlConnection, get_setting

log = logging.getLogger("imagesrv.transfer_parallel")

SETTING = "intersite_parallel_transfers"
DEFAULT = 0      # בלי תור: כמו לפני #1233
MAXIMUM = 10
#: כל כמה שניות העברה בתור בודקת שוב אם התפנה מקום.
POLL_S = 1.0
ACTIVE = ("sending", "verifying")


def parse(raw: object) -> int | None:
    """מספר שלם 0–10 — או `None`. `bool`, אפס מוביל, סימן ונקודה נדחים."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.isascii() and raw.isdigit() and (raw == "0" or not raw.startswith("0")) and len(raw) <= 3:
        value = int(raw)
    else:
        return None
    return value if 0 <= value <= MAXIMUM else None


def limit(conn: SqlConnection) -> int:
    """מספר שרתי המשנה המרבי שמקבלים בו-זמנית; 0 = בלי תור. ערך פגום = ברירת המחדל, עם לוג."""
    raw = get_setting(conn, SETTING)
    if raw is None:
        return DEFAULT
    value = parse(raw)
    if value is None:
        log.warning("setting %s=%r is not 0-%d -- using %d (no queue)", SETTING, raw, MAXIMUM, DEFAULT)
        return DEFAULT
    return value


def may_start(conn: SqlConnection, transfer_id: str) -> bool:
    """האם ההעברה הזו רשאית להתחיל עכשיו. נקרא תחת נעילת הכתיבה, כדי שהבדיקה וההתחלה יהיו צעד אחד.

    כן כש: אין תקרה; או שהשרת שלה כבר מקבל אימג' (לא תופס מקום נוסף); או שמספר השרתים שמקבלים, ועוד
    השרתים שממתינים לפניה, קטן מהתקרה. לפי סדר הפתיחה (`rowid`), כך שהעברה חדשה לא עוקפת ישנה."""
    cap = limit(conn)
    if cap == 0:
        return True
    me = conn.execute("SELECT node_id, rowid AS r FROM storage_transfers WHERE id = ?", (transfer_id,)).fetchone()
    if me is None:
        return True       # נמחקה: אין מה להמתין לה, והקורא כבר יסתדר עם זה
    marks = ",".join("?" for _ in ACTIVE)
    receiving = {r["node_id"] for r in conn.execute(
        f"SELECT DISTINCT node_id FROM storage_transfers WHERE direction = 'push' AND state IN ({marks})", ACTIVE)}
    if me["node_id"] in receiving:
        return True
    ahead = {r["node_id"] for r in conn.execute(
        "SELECT DISTINCT node_id FROM storage_transfers WHERE direction = 'push' AND state = 'queued' AND rowid < ?",
        (me["r"],))} - receiving
    return len(receiving) + len(ahead) < cap
