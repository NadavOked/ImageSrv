"""#1847 — מכונה שלא מתעוררת מ-WoL: זיהוי, שליחה חוזרת מוקדמת, התראה.

הכרעת נדב 19/10: השרת לומד **ממדידה שלו**, ושום דבר אינו נחסם בגלל הלמידה.

`sendto` של חבילת הקסם מצליח גם כשהמכונה לעולם לא תתעורר (#74, #1721) — "נשלח"
אינו "התעורר". הראיה היחידה שהמכונה התעוררה היא שהיא **דיברה עם השרת**: הפירור
הראשון של האתחול (`boottrace.record` — הקושחה ביקשה את התפריט) או hello.

**מה נרשם** (`wol_wakes`, שורה לכל הערה):

    `sent`     — WoL שנשלח בהצלחה (`wol.wake_machine` / `wol.wake_group`) למכונה
                 **שלא נראתה** ב-`AWAKE_S` האחרונות. מכונה ערה מתעלמת מהחבילה, ו-"ענתה"
                 שלה אינו מדידה. שליחה נוספת בזמן שהערה פתוחה (`room_rewake` כל 60ש')
                 היא **אותה הערה** — `resent` עולה, השעון אינו מתאפס.
    `answered` — הראיה הראשונה מהמכונה תוך `ANSWER_S`: `seconds` = מהשליחה הראשונה.
    הערה שלא נענתה תוך `ANSWER_S` — **לא התעוררה**.

**מה נלמד לכל MAC** (`stats`, על `WINDOW` ההערות האחרונות שהוכרעו): שיעור
ההצלחה וזמן ההתעוררות הטיפוסי (חציון, רק עם `MIN_SAMPLES` הצלחות לפחות).

**מה נעשה** (`sweep`, משעון החדר — `app._room_clock`):

    הערה פתוחה שעברה 2 × הזמן הטיפוסי של המכונה → שליחה חוזרת **אחת**, מוקדמת
        (`wol_resent`) — לפני ש-`room_rewake` (60ש') או אדם היו שולחים
    `FAIL_STREAK` הערות אחרונות בלי תשובה → התראה **אחת** לרצף (`wol_no_wake`)
        ושורה כתומה במסך הבריאות: "לא מתעורר מ-WoL — BIOS/כבל"

ו-**`wol_arm_failed`** (הסוכן דיווח שלא הצליח לדרוך WoL לפני כיבוי) נרשם **פעם
אחת לכל אתחול** (`arm_failure_is_new`) — עד כאן כל hello, כל 5 דקות, הוסיף שורה.

⚠️ מכונה שהתעוררה למערכת המקומית ואינה עולה ב-PXE (מחשב בנייה ב-Windows) אינה
משאירה ראיה — היא תיספר "לא התעוררה". ההתראה אומרת זאת במפורש.

מה שנשמר: MAC וזמנים בלבד (#1924). לעולם אינו זורק.

**#3768 — שעון:** משך (`seconds`, גיל הערה, `2 × typical`) נמדד ב-`steadyclock.now`
(קיר בתחילת התהליך + monotonic), ולכן קפיצת שעון בין השליחה לתשובה אינה מנפחת אותו ואינה
הופכת הערה פתוחה ל"לא התעוררה". `sent_epoch` נכתב באותו בסיס; `sent_at`/`answered_at`
(תצוגה) ו-`net_devices.last_seen` (`_awake`, מכויל ב-`clockstep.rebase`) נשארים שעון קיר.
דגימה שהפרשה מחוץ ל-[0, ANSWER_S] (קפיצה בין אתחולי תהליך) נסגרת בלי `seconds` — המכונה
התעוררה, אבל אין מדידה אמינה, והיא אינה נכנסת לחציון.
"""

from __future__ import annotations

import logging
import statistics
import time
from datetime import datetime, timezone

from server.brain import silence
from server.db import _write_lock, SqlConnection, writing
from server.core.logtext import one_line
from server.system import steadyclock
from server.system.health_rows import check

log = logging.getLogger("imagesrv.learn_wol")

#: מכונה שנראתה בחלון הזה ערה — ההערה שלה אינה מדידה. אותו חלון כמו
#: `room.AWAKE_SECONDS` ("ערה" במסך החדר).
AWAKE_S = 30
#: אחרי כמה שניות בלי ראיה הערה "לא התעוררה" — הזמן שבו החדר עצמו מוותר, **הארוך** משני התקרות:
#: מכונה שנקטעה באמצע גל מקבלת 12×60+180 = 900 ש' (#3986), אחרת 6×60+180 = 540 ש'. 540 קבוע ספר
#: הערה שהצליחה בין 540 ל-900 ש' ככישלון, אף שהחדר עוד המתין לה (#4580).
ANSWER_S = silence.REWAKE_CUT_LIMIT_S
#: כמה הערות אחרונות שהוכרעו נחשבות לכל מכונה.
WINDOW = 10
#: כמה הצלחות נדרשות לפני שיש "זמן טיפוסי" — פחות מזה אין שליחה מוקדמת.
MIN_SAMPLES = 3
#: כמה הערות אחרונות בלי תשובה ברצף = התראה. "N כשלים" של ה-Issue. ⚠️ ניחוש
#: מנומק: אחת יכולה להיות חבילה שנבלעה (#1721), שתיים — מכונה שכובתה מהחשמל.
FAIL_STREAK = 3
#: פי כמה מהזמן הטיפוסי שולחים שוב — ההגדרה ב-Issue.
EARLY_FACTOR = 2

NO_WAKE_HE = ("לא מתעורר מ-WoL — BIOS/כבל ({n} הערות אחרונות בלי תשובה;"
              " או שהמחשב כבר היה דלוק במערכת המקומית)")


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat(timespec="seconds")


def _awake(conn: SqlConnection, mac: str, now: float) -> bool:
    row = conn.execute("SELECT last_seen FROM net_devices WHERE mac = ?", (mac,)).fetchone()
    try:
        seen = datetime.fromisoformat(row["last_seen"]).timestamp() if row else None
    except (TypeError, ValueError):
        seen = None
    return seen is not None and 0 <= now - seen <= AWAKE_S


def sent(conn: SqlConnection, mac: str, now: float | None = None) -> None:
    """WoL נשלח בהצלחה ל-`mac`. לעולם אינו זורק."""
    wall = time.time() if now is None else now
    now = steadyclock.now() if now is None else now
    try:
        if _awake(conn, mac, wall):
            return
        with _write_lock, writing(conn):
            if not conn.execute(
                    "UPDATE wol_wakes SET resent = resent + 1 WHERE mac = ?"
                    " AND answered_at IS NULL AND sent_epoch > ?",
                    (mac, now - ANSWER_S)).rowcount:
                conn.execute("INSERT INTO wol_wakes (mac, sent_at, sent_epoch) VALUES (?,?,?)",
                             (mac, _iso(wall), now))
    except Exception:             # noqa: BLE001 — הלמידה אינה מפילה הערה
        log.exception("recording a wake of %s failed", one_line(mac))


def answered(conn: SqlConnection, mac: str, now: float | None = None) -> None:
    """המכונה דיברה עם השרת (פירור אתחול / hello) — סוגר הערה פתוחה. לעולם אינו זורק."""
    wall = time.time() if now is None else now
    now = steadyclock.now() if now is None else now
    try:
        if not conn.execute("SELECT 1 FROM wol_wakes WHERE mac = ? AND answered_at IS NULL"
                            " AND sent_epoch > ?", (mac, now - ANSWER_S)).fetchone():
            return
        with _write_lock, writing(conn):
            # #3768: הפרש מחוץ ל-[0, ANSWER_S] הוא קפיצה בין אתחולי תהליך — נסגרת בלי seconds.
            conn.execute("UPDATE wol_wakes SET answered_at = ?, seconds = CASE"
                         " WHEN ? - sent_epoch BETWEEN 0 AND ? THEN ? - sent_epoch END"
                         " WHERE mac = ? AND answered_at IS NULL AND sent_epoch > ?",
                         (_iso(wall), now, ANSWER_S, now, mac, now - ANSWER_S))
    except Exception:             # noqa: BLE001
        log.exception("recording the answer of %s failed", one_line(mac))


def stats(conn: SqlConnection, mac: str, now: float | None = None) -> dict:
    """`{"decided", "answered", "rate", "typical_s", "streak"}` — `rate`/`typical_s`
    None כשאין על מה (אין הערות שהוכרעו / פחות מ-MIN_SAMPLES הצלחות). `streak` —
    כמה מההערות האחרונות שהוכרעו ברצף לא נענו."""
    now = steadyclock.now() if now is None else now
    rows = conn.execute(
        "SELECT answered_at, seconds FROM wol_wakes WHERE mac = ?"
        " AND (answered_at IS NOT NULL OR sent_epoch <= ?) ORDER BY sent_epoch DESC LIMIT ?",
        (mac, now - ANSWER_S, WINDOW)).fetchall()
    good = [r["seconds"] for r in rows if r["answered_at"] is not None and r["seconds"] is not None]
    streak = 0
    for r in rows:
        if r["answered_at"] is not None:
            break
        streak += 1
    return {"decided": len(rows), "answered": len(good),
            "rate": len(good) / len(rows) if rows else None,
            "typical_s": statistics.median(good) if len(good) >= MIN_SAMPLES else None,
            "streak": streak}


def health_checks(conn: SqlConnection, now: float | None = None) -> list[dict]:
    """שורה כתומה לכל מכונה עם רצף של `FAIL_STREAK` הערות בלי תשובה. בלי הערות
    שנמדדו — אין שורה; עם הערות ובלי רצף — שורה ירוקה אחת."""
    now = steadyclock.now() if now is None else now
    try:
        macs = [r["mac"] for r in conn.execute("SELECT DISTINCT mac FROM wol_wakes ORDER BY mac")]
        if not macs:
            return []
        names = {r["mac"]: r["suffix"] for r in conn.execute("SELECT mac, suffix FROM machines")}
        bad = []
        for mac in macs:
            got = stats(conn, mac, now)
            if got["streak"] >= FAIL_STREAK:
                bad.append(check(f"wol:{mac}", names.get(mac) or mac, "warn",
                                 NO_WAKE_HE.format(n=got["streak"])))
        if bad:
            return bad
        return [check("wol", "Wake-on-LAN", "ok",
                      f"{len(macs)} מחשבים הוערו — אף אחד אינו ברצף של {FAIL_STREAK} הערות בלי תשובה")]
    except Exception:             # noqa: BLE001 — "לא בדקנו" אינו "תקין"
        log.exception("wol health failed")
        return [check("wol", "Wake-on-LAN", "off", "לא נבדק — הקריאה נכשלה")]


#: #4427: כמה שעות אחורה `wol_arm_failed` נחשב "המכונה כובתה בלי WoL דרוך". הערכה, כמו חלון הדה-דופליקציה למטה (24 שעות).
ARM_FAILED_LOOKBACK_H = 24


def arm_failed_count(conn: SqlConnection, macs, now: float | None = None) -> int | None:
    """#4427: כמה מהמכונות ב-``macs`` דיווחו `wol_arm_failed` ב-``ARM_FAILED_LOOKBACK_H`` השעות האחרונות (הסוכן לא הצליח לדרוך WoL
    לפני הכיבוי, ולכן הערה אליהן לא תעזור). ``None`` = לא נקרא (כשל בקריאה): "לא נבדק", לא "אפס". ריק = 0 נקרא."""
    now = time.time() if now is None else now
    try:
        since = _iso(now - ARM_FAILED_LOOKBACK_H * 3600)
        return sum(1 for mac in macs if conn.execute(
            "SELECT 1 FROM journal WHERE event = 'wol_arm_failed' AND detail = ? AND julianday(ts) >= julianday(?) LIMIT 1",
            (mac, since)).fetchone() is not None)
    except Exception:             # noqa: BLE001 -- "לא נבדק" אינו "תקין"
        log.exception("wol_arm_failed count failed")
        return None


def arm_failure_is_new(conn: SqlConnection, mac: str, now: float | None = None) -> bool:
    """`wol_arm_failed` פעם אחת לכל אתחול: True כשאין עוד שורה כזו למכונה מאז
    תחילת האתחול הנוכחי (`boot_steps.first_at`). בלי שביל אתחול (מחוץ לוילן,
    בדיקות) — פעם ב-24 שעות. כשל בקריאה — True: עדיף שורה כפולה משורה שנבלעה."""
    now = time.time() if now is None else now
    try:
        row = conn.execute("SELECT first_at FROM boot_steps WHERE mac = ?", (mac,)).fetchone()
        since = row["first_at"] if row and row["first_at"] else _iso(now - 86400)
        return conn.execute(
            "SELECT 1 FROM journal WHERE event = 'wol_arm_failed' AND detail = ?"
            " AND julianday(ts) >= julianday(?) LIMIT 1", (mac, since)).fetchone() is None
    except Exception:             # noqa: BLE001
        log.exception("wol_arm_failed dedupe for %s failed", one_line(mac))
        return True
