"""#4427 (הכרעת נדב 01/12): בדיקת קיבולת רשת של `PROBE_SECONDS` ש' -- **רק לנתיב שלמוח אין עליו הוכחה**. הצד של השרת.

**מי עושה מה.** השרת מציע (`offer`), המשכפל הממתין מודד (`agent/lib/hw/netcapprobe.sh`), והתוצאה נרשמת (`record`) ונקראת בחזרה כהוכחה
לנתיב `cloner:<mac>` (`netcap._probes`). שלושה צעדים, כולם בלי טבלה חדשה ובלי ערוץ דחיפה:

1. **הצעה** -- ב-hello של משכפל, בתשובה: `net_probe = {"seconds", "token"}`. רק כש: אין סבב פעיל ואין גל פתוח או רץ (הבדיקה אינה
   נוגעת בגל), ל-`cloner:<mac>` אין הוכחה (`netcap.probe_paths`), לא נבדק ב-`RETRY_S` האחרונות (גם מדידה שנכשלה לא חוזרת בכל hello),
   ואין בדיקה אחרת בעיצומה. **אחת בכל פעם** בכל השרת: כמה משכפלים שמורידים אפסים יחד היו נחלקים בכרטיס ההפצה, וכל אחד מהם היה
   מוכיח פחות ממה שהנתיב שלו מעביר.
2. **שידור** -- `GET /api/v1/agent/netprobe`: אפסים מהזיכרון, **משך קבוע** (`SECONDS`, תקרה `MAX_SECONDS`), בלי דיסק בשום צד. הכרטיס
   נטען רק לאורך המשך הזה, פעם אחת למשכפל שאין לו הוכחה.
   **כרטיס אחד = זרם אחד** (`begin_stream`, מתחת ל-`_lock`; בקשה שנייה = 409), וכרטיס אחד בכל השרת, ולכן זרם אחד. הזרם חי פחות מהכרטיס
   (`MAX_SECONDS` < `GRANT_TTL_S`), כך ששני זרמים לא חופפים. **באמצע השידור `quiet` נבדק כל `RECHECK_S`**: נפתח סבב או גל, או שהקריאה
   נכשלה -- הזרם נקטע, והמדידה הקצרה היא `UNMEASURED`.
3. **תוצאה** -- `POST /api/v1/agent/netprobe`: בייטים שהגיעו וזמן שעבר, מדוד במשכפל. `judge` מחליט אם זו מדידה.

**"נמדד" רק מראיה חיובית (עיקרון 5).** מדידה היא בייטים חיוביים, `rc` 0 של ה-curl במשכפל, וזמן בין `MIN_SHARE` מהמשך ל-`MAX_SECONDS` ועוד
שוליים. כל מה שאחר -- בייטים חסרים, זמן קצר (השידור נקטע), `rc` שאינו 0, כרטיס שלא נקרא -- הוא `UNMEASURED`, נרשם בשמו, ואינו הוכחה
לדבר.

⚠️ מה שנמדד הוא קצב TCP (HTTP מעל TLS) של משכפל אחד מול השרת, **חסם תחתון** לקיבולת הנתיב: גם השרת או ה-TLS יכולים להיות הגבול.
זה מתאים למה שהוכחה אומרת ב-`netcap` ("הרשת העבירה את זה"), ואינו מוכיח שמולטיקאסט בקצב הזה נקי מאבדן (נדב 01/12: אבדן הופיע ב-500-580
בלי דיסק). גל עם אבדן בקצב שווה או נמוך מבטל את ההוכחה, כמו כל הוכחה. **בצל:** הקצב של הגל אינו משתנה.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import TypeGuard

from server.brain import memory, netcap
from server.db import SqlConnection
from server.rounds import chunk_rate, room_state

log = logging.getLogger("imagesrv.brain")

SECONDS = netcap.PROBE_SECONDS
#: התקרה הקשיחה של השידור, לא משנה מה המשכפל עושה. חריגה ממנה = השידור נעצר.
MAX_SECONDS = SECONDS + 2
#: זמן מדוד מעל `MAX_SECONDS` ועוד השוליים האלה אינו מדידה של השידור הזה (curl נתקע, או חיבור שנמשך).
OVER_S = 5.0
#: מדידה קצרה מ-`MIN_SHARE` מהמשך היא שידור שנקטע: השנייה הראשונה של TCP איטית, ובלי רוב המשך המספר נמוך מהאמת (נמדד 01/12).
MIN_SHARE = 0.8
#: כרטיס שהוצע ולא נענה (המשכפל כבה, או הסוכן מת) משחרר את התור הזה אחרי זמן.
GRANT_TTL_S = SECONDS + 30
#: משכפל שנבדק (מדדנו או נכשלנו) לא מוצע שוב לפני כן.
RETRY_S = 900
#: כל כמה שניות השידור בודק שעדיין אין סבב או גל פתוחים.
RECHECK_S = 1.0
BLOCK = bytes(128 * 1024)
ACTION, POINT = netcap.PROBE_ACTION, "#4427"
SHADOW_OUTCOME_HE = "צל: הקצב של הגל לא שונה"

_lock = threading.Lock()
_grant: dict | None = None                       # {"mac", "token", "until"} -- בדיקה אחת בכל פעם בשרת


def _take(mac: str, mono: float) -> str | None:
    """הכרטיס של `mac`, או None כשבדיקה אחרת בעיצומה. אותו משכפל מקבל שוב את אותו כרטיס (hello חוזר, בלי בדיקה שנייה)."""
    global _grant
    with _lock:
        if _grant is not None and _grant["until"] > mono and _grant["mac"] != mac:
            return None
        if _grant is None or _grant["until"] <= mono or _grant["mac"] != mac:
            _grant = {"mac": mac, "token": secrets.token_hex(8), "until": mono + GRANT_TTL_S, "streamed": False}
        return _grant["token"]


def holds(mac: str, token: object, mono: float | None = None) -> bool:
    """הכרטיס הזה חי ושל המשכפל הזה."""
    mono = time.monotonic() if mono is None else mono
    with _lock:
        return (_grant is not None and _grant["until"] > mono and _grant["mac"] == mac
                and isinstance(token, str) and secrets.compare_digest(_grant["token"], token))


def begin_stream(mac: str, token: object, mono: float | None = None) -> bool:
    """הרשאה אחת = **זרם אחד**: מסמן אותה כמשודרת מתחת ל-`_lock`, ובקשה שנייה עם אותו אסימון מקבלת False. כרטיס אחד בכל השרת, ולכן גם זרם אחד."""
    mono = time.monotonic() if mono is None else mono
    with _lock:
        if not (_grant is not None and _grant["until"] > mono and _grant["mac"] == mac and isinstance(token, str)
                and secrets.compare_digest(_grant["token"], token)) or _grant["streamed"]:
            return False
        _grant["streamed"] = True
        return True


def _release(mac: str) -> None:
    global _grant
    with _lock:
        if _grant is not None and _grant["mac"] == mac:
            _grant = None


def reset() -> None:
    """לטסטים: אין בדיקה בעיצומה."""
    global _grant
    with _lock:
        _grant = None


def _recent(conn: SqlConnection, mac: str, now: datetime) -> bool:
    since = (now - timedelta(seconds=RETRY_S)).isoformat(timespec="seconds")
    return any(d["action"] == ACTION for d in memory.decisions(conn, kind="machine", key=mac, rule=netcap.RULE,
                                                               since=since, limit=netcap.PROBE_SCAN))


def _busy(conn: SqlConnection) -> bool:
    """יש סבב פעיל או גל פתוח או רץ: הבדיקה לא נוגעת בגל. שגיאת קריאה נזרקת, והקורא (`offer`) לא מציע."""
    return bool(room_state.active_rounds(conn)
                or conn.execute("SELECT 1 FROM sessions WHERE state IN ('open', 'running') LIMIT 1").fetchone())


def quiet(conn: SqlConnection) -> bool:
    """אין סבב ואין גל **ונקרא**: רק זה משדר. קריאה שנכשלה אינה "שקט" (עיקרון 5). נבדק שוב בשידור, כי הצעה חיה כמה שניות."""
    try:
        return not _busy(conn)
    except Exception:             # noqa: BLE001
        log.exception("brain: the network capacity probe could not tell whether a wave is open")
        return False


def offer(conn: SqlConnection, mac: str, now: datetime | None = None, mono: float | None = None) -> dict | None:
    """מה שה-hello של המשכפל נושא: `{"seconds", "token"}`, או None -- אין בדיקה. לעולם אינו זורק: מצב שלא נקרא אינו "נדרש"."""
    now = datetime.now(timezone.utc) if now is None else now
    mono = time.monotonic() if mono is None else mono
    try:
        if _busy(conn):
            return None
        caps = netcap.learn(conn, None, [mac], chunk_rate.LOSS_PERMILLE)
        if f"{netcap.CLONER}:{mac}" not in netcap.probe_paths(caps) or _recent(conn, mac, now):
            return None
        token = _take(mac, mono)
        return None if token is None else {"seconds": SECONDS, "token": token}
    except Exception:             # noqa: BLE001 -- הבדיקה אינה מפילה hello
        log.exception("brain: the network capacity probe of %s was not offered", mac)
        return None


def _num(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def judge(nbytes: object, elapsed_s: object, rc: object = 0) -> tuple[int | None, str]:
    """`(bps, למה)`: ה-bps הוא ראיה חיובית למדידה שלמה, אחרת None והסיבה. טהור."""
    if rc != 0:
        return None, f"curl במשכפל יצא עם rc={rc!r}"
    if not _num(nbytes) or nbytes <= 0:
        return None, "לא הגיעו בייטים"
    if not _num(elapsed_s) or elapsed_s <= 0:
        return None, "הזמן לא נקרא"
    if elapsed_s < MIN_SHARE * SECONDS:
        return None, f"השידור נקטע אחרי {elapsed_s:.1f} ש' מתוך {SECONDS}"
    if elapsed_s > MAX_SECONDS + OVER_S:
        return None, f"המדידה נמשכה {elapsed_s:.1f} ש', מעל התקרה"
    return int(nbytes * 8 / elapsed_s), "ok"


def record(conn: SqlConnection, mac: str, token: object, nbytes: object, elapsed_s: object, rc: object = 0,
           mono: float | None = None) -> dict | None:
    """התוצאה של בדיקה שהוצעה. `None` = אין כרטיס חי לזה (פג או של אחר): לא נרשם דבר. אחרת `{"verdict", "bps"}`; הכרטיס משוחרר."""
    if not holds(mac, token, mono):
        return None
    try:
        bps, why = judge(nbytes, elapsed_s, rc)
        measured = bps is not None
        verdict = netcap.PROBE_MEASURED if measured else netcap.PROBE_UNMEASURED
        reason = (f"בדיקת קיבולת של {SECONDS} ש': {netcap.fmt(bps)}" if measured
                  else f"בדיקת קיבולת של {SECONDS} ש' לא נמדדה: {why}")
        memory.record(conn, mode="shadow", rule=netcap.RULE, point=POINT, action=ACTION, verdict=verdict, reason=reason,
                      evidence=[f"mac={mac}", f"bps={bps}" if measured else "bps=unmeasured",
                                f"bytes={nbytes if _num(nbytes) else 'unread'}",
                                f"elapsed_s={elapsed_s if _num(elapsed_s) else 'unread'}", f"secs={SECONDS}", f"why={why}"],
                      entity=("machine", mac), outcome=SHADOW_OUTCOME_HE)
        return {"verdict": verdict, "bps": bps}
    finally:
        _release(mac)


async def stream(seconds: float = SECONDS, mono=time.monotonic, still_quiet=None):
    """אפסים מהזיכרון, **משך קבוע**: נעצר ב-`seconds` ולעולם לא אחרי `MAX_SECONDS`. אין דיסק, אין ספירה.
    `still_quiet` (קורוטינה, אופציונלית): נבדקת כל `RECHECK_S` ש'; כשנפתח סבב או גל באמצע, או שהקריאה נכשלה, השידור נקטע -- הבדיקה לא רצה בזמן גל,
    והשרת שופט את המדידה הקצרה כ-`UNMEASURED`."""
    start = mono()
    end = start + min(seconds, MAX_SECONDS)
    next_check = start + RECHECK_S
    while (now := mono()) < end:
        if still_quiet is not None and now >= next_check:
            next_check = now + RECHECK_S
            if not await still_quiet():
                return
        yield BLOCK
        await asyncio.sleep(0)                   # מוותר ללולאה: שאר הבקשות של השרת ממשיכות להיענות
