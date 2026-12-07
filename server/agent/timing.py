"""זמני ההמתנה והכיבוי האוטומטי כהגדרות בקונסולה (#2056, #2059; מוקאפ 05, נדב 24/10).

שלושה ערכים שהיו קבועים בקוד:

- ``lost_wait_seconds`` (#2056) — ההמתנה המזערית של השרת למשכפל שהפסיק לדווח.
  ברירת מחדל 180ש', **מותר רק להגדיל**, עד 30 דקות. סף האובדן בשרת
  (``effective_lost_seconds``, #4044) מתחשב גם בתקרת הרשת. הסוכן מקבל ב-hello את הערך השמור.
- ``gui_idle_poweroff_seconds`` (#2059) — כיבוי אוטומטי בגואי הקטן כשאין פעילות.
  ברירת מחדל 300ש' (``IDLE_POWEROFF_S`` ב-``agent/lib/core/idle.sh``), טווח 1–60 דקות.
- ``gui_end_poweroff_seconds`` (#2059) — ספירה לכיבוי בסוף משימה. ברירת מחדל 20ש'
  (``END_POWEROFF_S``), טווח 10–300ש'.
- ``drawer_disk_wait_seconds`` / ``drawer_net_wait_seconds`` (#3658, #3675, הכרעת נדב 18/11 בתגובה ל-#2997: "גם דיסק
  וגם רשת אחרי 2 דקות מוותר", ו"משהו שאני יכול לשנות בהגדרות") — כמה זמן מגירה שמחכה לדיסק שלה,
  או לרשת, ממתינה לפני שהיא מוותרת. ברירת מחדל 120ש' לשניהם, טווח 30–900ש'. הסוכן מחיל אותם ב-
  ``agent/lib/core/timing.sh``: הדיסק = ``FANOUT_STALL_EVICT_MS`` ו-``CHUNKCAST_WRITE_STALL_MS``,
  הרשת = ``WAIT_STREAM_STALL_S`` ו-``--receive-timeout``. למטה 30: זה זמן ניסיונות החוזרים של הקרנל
  על דיסק (#2988), ופחות ממנו ניתוק קצר של כבל מפיל סבב. למעלה 900: זו תקרת ההמתנה לבייט
  הראשון של המחיצה השנייה (``WAIT_STREAM_START_LATER_S``); מגירה שעומדת יותר מזה כבר אינה "ממתינה".

הגדרה אחת לכל סוגי המכונות (משכפל, מחשב בנייה, שחזור) — כמו במוקאפ. "מחשב עם דיסק
בעייתי לא נכבה לבד" (#2024) הוא כלל קבוע בסוכן ואינו כאן.

**ערך שנשמר ולא נקרא בחזרה אינו "הוחל" (עיקרון 5).** הסוכן מחזיר ב-hello את מה שהוא
באמת מחיל (``applied_timing``); השרת שומר את זה לכל מכונה, והקונסולה מראה ליד כל
ערך "הוחל ב-N מתוך M". מכונה שלא דיווחה — לא נספרת כמי שהוחל אצלה.
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone

from server.db import _settle, _write_lock, get_setting, SqlConnection, writing
from server.core import unreadable

log = logging.getLogger("imagesrv.agent_timing")

LOST = "lost_wait_seconds"
IDLE = "gui_idle_poweroff_seconds"
END = "gui_end_poweroff_seconds"
DISK_WAIT = "drawer_disk_wait_seconds"
NET_WAIT = "drawer_net_wait_seconds"
KEYS = (LOST, IDLE, END, DISK_WAIT, NET_WAIT)

#: #3262 (נדב 14/11): מתג, לא זמן, ולכן **אינו** ב-``KEYS`` (אין לו טווח, ספירת "הוחל"
#: או שורה בקונסולה). כבוי כברירת מחדל: יידלק רק אחרי שיש הוכחה שהמחשב מאתחל (#2526).
#: דיסק יעד קטן מהאימג' עד 64MB ועם מקום פנוי במחיצה האחרונה — מערכת הקבצים מוקטנת
#: ורק אחריה המחיצה (``agent/lib/restore/tailshrink.sh``).
TAIL_SHRINK = "tail_shrink_enabled"

#: (ברירת מחדל, מינימום, מקסימום) בשניות. LOST: הקלט של K-LOST (``brain.silence``);
#: IDLE/END: התאומים של ``IDLE_POWEROFF_S`` / ``END_POWEROFF_S`` ב-``agent/lib/core/idle.sh``.
RANGES: dict[str, tuple[int, int, int]] = {
    LOST: (180, 180, 30 * 60),
    IDLE: (300, 60, 60 * 60),
    END: (20, 10, 300),
    DISK_WAIT: (120, 30, 900),
    NET_WAIT: (120, 30, 900),
}
LABELS = {LOST: "המתנה למחשב שהתנתק באמצע שיכפול",
          IDLE: "כיבוי כשאין פעילות",
          END: "ספירה לכיבוי בסוף משימה",
          DISK_WAIT: "המתנה של מגירה לדיסק",
          NET_WAIT: "המתנה של מגירה לרשת"}
#: מי נספר כ"מחובר" לכל ערך: הערך הראשון חל על משכפלים בלבד, האחרים גם על מחשב הבנייה.
ROLES = {LOST: ("cloner",), IDLE: ("cloner", "build"), END: ("cloner", "build"),
         DISK_WAIT: ("cloner", "build"), NET_WAIT: ("cloner", "build")}
#: hello האחרון בן פחות מזה = מחובר (אותו חלון של "נראו ב-90 השניות האחרונות" במוניטור).
CONNECTED_SECONDS = 90

#: ``--retries-until-drop`` של 200 הוא כ-190ש' (המדידה ב-``sender.py``, #437). כדי שהשולח
#: לא יזרוק מקבל לפני שהשרת מכריז עליו אבוד, התקרה גדלה באותו יחס.
RETRIES_PER_SECOND = 200 / 190


def parse(key: str, raw: object) -> int | None:
    """שלם בטווח של ``key`` — או ``None``. ``bool`` אינו מספר, ואפס מוביל נדחה
    (ash קורא 020 כאוקטלי; אותו כלל של ``minfree.parse_gb``)."""
    _default, low, high = RANGES[key]
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif (isinstance(raw, str) and raw.isascii() and raw.isdigit()
            and (raw == "0" or not raw.startswith("0")) and len(raw) <= 5):
        value = int(raw)
    else:
        return None
    return value if low <= value <= high else None


def seconds(conn: SqlConnection, key: str) -> int:
    """ההגדרה, או ברירת המחדל. חסרה = לא נקבעה (ברירת מחדל, בשקט); פגומה = ברירת
    המחדל **עם שורת יומן** — לעולם לא "אינסוף" ולא 0."""
    default = RANGES[key][0]
    raw = get_setting(conn, key)
    if raw is None:
        return default
    value = parse(key, raw)
    if value is None:
        log.warning("setting %s=%r is outside %d-%d -- using %d", key, raw,
                    RANGES[key][1], RANGES[key][2], default)
        return default
    return value


def tail_shrink_enabled(conn: SqlConnection) -> bool:
    """המתג של #3262. רק ``"true"`` מדליק; חסר = כבוי; ערך פגום = כבוי **עם שורת יומן**
    (לא "דלוק": הכיווץ כותב לדיסק, וספק אינו הרשאה)."""
    raw = get_setting(conn, TAIL_SHRINK)
    if raw is None:
        return False
    if raw not in ("true", "false"):
        log.warning("setting %s=%r is not true/false -- off", TAIL_SHRINK, raw)
        return False
    return raw == "true"


def lost_seconds(conn: SqlConnection) -> int:
    return seconds(conn, LOST)


#: #4641 F3: אחרי שהזרם נגמר, המקבל מרוקן את תורי הכתיבה של כל הדיסקים תחת תקרה אחת: תקרת הכתיבה של הדיסק
#: (``drawer_disk_wait_seconds``) ועוד זה. התאום של ``CC_DRAIN_GRACE_MS`` (60000) ב-``agent/chunkcast.c`` -- טסט משווה.
DRAIN_GRACE_S = 60


def effective_lost_seconds(conn: SqlConnection) -> int:
    """#4044: תקרת הרשת של המגירה ועוד 30 ש' לחידוש הדיווח, ובכל מקרה לפחות ההמתנה שהוגדרה.

    #4641 F3: וכך גם הדיסק -- תקרת הניקוז של המקבל, ``drawer_disk_wait_seconds`` ועוד ``DRAIN_GRACE_S``. מכונה שמרוקנת
    דיסק איטי אינה מדווחת, ובלי זה השרת הכריז עליה אבודה ו"שתקה" בדיוק כשהיא עוד בתוך התקרה שלה (``ended`` מגיע אחרי שהשרת
    ויתר). בברירת המחדל (120 + 60 = 180) אין שינוי: רק מי שהעלה את המתנת הדיסק מעל 120 ש' מקבל סף גבוה יותר.
    ביקורת 02/12 (``lab/ledger/engine-unbounded-blocking-audit-1202.md``, F3) הציעה ``+ 90``, שמעלה את ברירת המחדל ל-210:
    לא נעשה כאן, זו החלטה."""
    return max(lost_seconds(conn), seconds(conn, NET_WAIT) + 30, seconds(conn, DISK_WAIT) + DRAIN_GRACE_S)


def retries_until_drop(base: int, lost: int) -> int:
    """תקרת הנטישה של השולח: לפחות ``base``, ובהגדלת ההמתנה — באותו יחס."""
    return max(base, math.ceil(lost * RETRIES_PER_SECOND))


def hello_fields(conn: SqlConnection) -> dict[str, int]:
    """השדות שנוספים לכל תשובת hello של מכונה רשומה (ממשק 3)."""
    return {"lost_wait_seconds": lost_seconds(conn),
            "idle_poweroff_seconds": seconds(conn, IDLE),
            "end_poweroff_seconds": seconds(conn, END),
            DISK_WAIT: seconds(conn, DISK_WAIT),
            NET_WAIT: seconds(conn, NET_WAIT)}


#: שם השדה ב-hello/``applied_timing`` לכל מפתח הגדרה.
WIRE = {LOST: "lost_wait_seconds", IDLE: "idle_poweroff_seconds", END: "end_poweroff_seconds",
        DISK_WAIT: DISK_WAIT, NET_WAIT: NET_WAIT}


def well_formed(raw: object) -> dict[str, int] | None:
    """מה שהסוכן אמר שהוא מחיל. שדה חסר/מחוץ לטווח נזנח (= "לא הוחל"); ``None`` =
    אין מה לרשום (השדה חסר או אינו אובייקט)."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in KEYS:
        value = parse(key, raw.get(WIRE[key]))
        if value is not None:
            out[WIRE[key]] = value
    return out


def note_applied(conn: SqlConnection, mac: str, raw: object) -> None:
    """רושם את ``applied_timing`` של המכונה. סוכן שלא שלח את השדה (ישן) משאיר את
    הרישום הקודם; סוכן ששלח — דורס. SELECT קודם: רוב ה-hello אינם משנים דבר."""
    applied = well_formed(raw)
    if applied is None:
        return
    body = json.dumps(applied, sort_keys=True)
    row = conn.execute("SELECT applied_timing FROM net_devices WHERE mac = ?", (mac,)).fetchone()
    if row is None or row["applied_timing"] == body:
        return
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("UPDATE net_devices SET applied_timing = ? WHERE mac = ?", (body, mac))


def _recent(stamp: str | None, now: datetime) -> bool:
    try:
        seen = datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        unreadable.said("net_devices.last_seen", stamp)   # #3129
        return False
    if seen is not None and seen.tzinfo is None:
        unreadable.said("net_devices.last_seen (no time zone)", stamp)   # #3129
    if seen is None or seen.tzinfo is None:
        return False
    return 0 <= (now - seen).total_seconds() <= CONNECTED_SECONDS


def applied_counts(conn: SqlConnection, now: datetime | None = None) -> dict[str, dict[str, int]]:
    """לכל הגדרה: ``{"applied": N, "connected": M}`` — M המכונות המחוברות מהתפקידים
    הרלוונטיים, N מביניהן שהחזירו בדיוק את הערך שבתוקף. הערך שבתוקף הוא מה שהשרת
    מגיש עכשיו (כולל ברירת מחדל), כך שמכונה שמחילה את ברירת המחדל נספרת."""
    now = now or datetime.now(timezone.utc)
    rows = conn.execute(
        "SELECT d.last_seen, d.applied_timing, g.role FROM net_devices d"
        " JOIN machines m ON m.mac = d.mac JOIN groups g ON g.id = m.group_id").fetchall()
    live = [r for r in rows if _recent(r["last_seen"], now)]
    out: dict[str, dict[str, int]] = {}
    for key in KEYS:
        want = seconds(conn, key)
        mine = [r for r in live if r["role"] in ROLES[key]]
        done = 0
        for r in mine:
            try:
                got = (json.loads(r["applied_timing"]) if r["applied_timing"] else {}).get(WIRE[key])
            except ValueError:
                got = None
            done += 1 if got == want else 0
        out[key] = {"applied": done, "connected": len(mine)}
    return out
