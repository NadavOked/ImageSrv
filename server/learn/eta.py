"""#1843 — זמן סיום צפוי לגל, למשיכה (שחזור) ולקליטה, **לפי היסטוריה**.

הכרעת נדב 19/10: "זאת הולכת להיות רשת של הפצה ואני רוצה שילמד את המחשבי
שיכפול ובניה". הכלל: השרת לומד **רק ממדידה שלו**, והלמידה **לעולם אינה
חוסמת** — כאן היא רק מספר על המסך. בלי היסטוריה — `seconds: None` ו-`why`
אומר למה ("אין עדיין הערכה"), לעולם לא מספר מומצא (עיקרון 5ב).

שלוש הערכות, ולכל אחת המקור שלה בשם:

**גל** (`wave`) — לכל מחשב שיכפול בגל, עם מספר המגירות שלו בגל:

    goodput     = הבייטים שהמגירות כתבו / מגירות / משך הזרם      (`wave_rates`,
                  אותו מונה של #1758 — `delivered` ו-`stream.chunk.first_pass_s`)
    שלבים קבועים = (`closed_at` − `started_at` של הגל) − משך הזרם   (`sessions`:
                  ההמתנה לבייט הראשון, האימות וההרחבה אחרי הזרם — מה שנמדד, לא מנוחש)
    המכונה      = חציון השלבים + גודל האימג' / חציון ה-goodput
    הגל         = המכונה האיטית (הגל נגמר כשהאחרונה נגמרת)

  **משך הזרם של גל חתיכות (#3549):** אין לו `wall_s` ואין לו `ended` ברמה העליונה של `stream` (אלה היו של השולח הקודם,
  ו-#3173 מחק אותו: שורה ישנה כזו ב-DB משודרג אינה נקראת) -- מנוע החתיכות רושם הכול
  תחת `stream.chunk` (`chunk_rate.sample_of`). משך הזרם שלו הוא `chunk.first_pass_s` (המעברים הראשונים של כל המחיצות, בשעון
  המנוע; אותו מיפוי כמו `learn/tuning.py: _counters`), ו-`chunk.ended`. ההשלמה אחריהם (שידורים חוזרים ב-HTTP, שלב המחיצה
  האחרונה) אינה נרשמת כמשך נפרד, ולכן נופלת ל"שלבים קבועים" (`closed_at` − `started_at` − משך הזרם). הזנב הזה **כן** גדל עם האימג'
  (ועם הכונן האיטי: #4331, זנב של 1430ש' באימג' של 18.5GB נספר כקבוע בגל של 7.5GB שנמשך 3 דקות, ו-K16 חזה 27), ולכן גל נספר
  רק כשהאימג' שלו דומה לזה שמחזים: בייטים למגירה בטווח של `SIZE_RATIO` לכל כיוון. נכון להשלמה של חתיכות בודדות, והסכום
  `fixed + size / goodput` של אימג' בגודל דומה שווה בקירוב לזמן הגל בפועל. לפני התיקון 36 מ-36 גלי
  חתיכות בברזל 16/11 (r11-r16) דולגו, וההיסטוריה (והחיזוי שהמפעיל רואה) הייתה גלי המנוע הקודם בלבד.

  נלמד רק מגל שהסתיים כולו: `send_done`, כל מגירה של המכונה `done`, ונסגר
  (`closed`). מכונה אחת בגל בלי גל כזה **עם אותו מספר מגירות** — אין הערכה
  לגל כולו (`why: "no_history"`, ו-`missing` אומר מי). קצב של 2 מגירות אינו
  זמן של 4 (#1842) — ולכן אין גזירה ממספר מגירות אחר.

**משיכה** (`pull`, שחזור תחנה) — משיכות קודמות של **אותה מכונה** שהסתיימו
(`closed`, וכל חבר `done`): קצב = `bytes_total` / (`closed_at` − `started_at`).
הזמן הצפוי = גודל האימג' / חציון הקצב.

**קליטה** (`capture`) — קליטות קודמות של **אותה מכונה** (`done`):
קצב = `used_bytes_total` של האימג' שנקלט / (`updated_at` − `started_at` של
המשימה). הזמן הצפוי = הבייטים בשימוש שהסוכן דיווח בקליטה הזו
(`capture_detail.total_used_bytes`) / חציון הקצב. לפני שהסוכן דיווח את
המחיצות — `why: "size_unknown"`.

מה שהמסך עושה עם זה: גל פתוח — "לפי היסטוריה: כ-X"; גל שרץ — `ends_at`
(`started_at` + ההערכה), **וכשהקצב בפועל נמדד** (`eta_s` של #410) הוא
גובר, כך שההערכה מתעדכנת לפי מה שקורה עכשיו.

מה שנשמר: מספרים ותוצאות בלבד (#1924) — אין כאן שום דבר מתוכן הדיסקים.
לעולם אינו זורק: כשל בחישוב הוא `why: "error"`, והמסך מציג "אין עדיין הערכה".
"""

from __future__ import annotations

import json
import logging
from server.db import SqlConnection
import statistics
from datetime import datetime, timedelta
from typing import TypeGuard

from server.agent import restore_stages

log = logging.getLogger("imagesrv.learn_eta")

#: כמה מדידות אחרונות נחשבות לכל (מכונה, מגירות) / מכונה. אותו חלון כמו
#: הזיכרון של הכוננים (`drive_rates.WINDOW`): מספיק כדי שחציון יבלע גל
#: חריג אחד, וקצר מספיק כדי שאימג'ים ומגירות שהתחלפו ייכנסו באותו שבוע.
WINDOW = 5
#: כמה גלים אחרונים סורקים כדי למצוא את החלון של כל מכונה — כמו
#: `drive_rates.MEMORY_SCAN`; `housekeeping` אינו מוחק את אלה.
SCAN = 50
#: מדידה קצרה או קטנה מדי היא רעש של התחלה וסוף — אותם ספים כמו
#: `drive_rates.MIN_SAMPLE_S` / `MIN_SAMPLE_BYTES` (#447).
MIN_SECONDS = 60
MIN_BYTES = 10 ** 9
#: #4331: `fixed_s` של גל כולל את זנב ההשלמה, שגדל עם האימג' ועם הכונן האיטי. מדידה נספרת רק כשהבייטים שהמגירה כתבה בה בטווח של
#: הגורם הזה מהאימג' שמחזים, לכל כיוון (הקצה כלול). הערכה, לא נמדד: 18.5GB מול 7.5GB (פי 2.47) היה הכישלון שנמדד.
SIZE_RATIO = 2


def with_clock(forecast: dict | None, trust: object | None) -> dict | None:
    """#2684: `forecast` + `clock` -- האם מותר לצייר ממנו **שעה** (`ends_at`).
    `clock` הוא `True` רק על ראיה חיובית (`trust.ok()`, `hello_eta.ClockTrust`: chrony
    מסונכרן, טרי); `trust` שלא הוזרק, או שזרק -- `False`. אותו שדה ואותה משמעות כמו
    `session.forecast.clock` ב-hello. `None` נשאר `None` (אין הערכה לצייר)."""
    if forecast is None:
        return None
    try:
        trusted = trust is not None and getattr(trust, "ok")() is True   # `trust` מגיע כ-object: בלי `ok` זו AttributeError, והיא נתפסת כאן
    except Exception:             # noqa: BLE001 -- מדידה שנכשלה היא "לא הוכח"
        log.exception("clock trust failed")
        trusted = False
    return {**forecast, "clock": trusted}


def _when(stamp: object) -> datetime | None:
    if not isinstance(stamp, str):
        return None
    try:
        got = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    return got if got.tzinfo is not None else None


def _span(since: object, until: object) -> float | None:
    start, end = _when(since), _when(until)
    if start is None or end is None:
        return None
    seconds = (end - start).total_seconds()
    return seconds if seconds > 0 else None


def _count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _none(why: str, **extra) -> dict:
    return {"seconds": None, "ends_at": None, "why": why, **extra}


def _ends(started_at: object, seconds: int) -> str | None:
    start = _when(started_at)
    return (start + timedelta(seconds=seconds)).isoformat(timespec="seconds") if start else None


# --- גל -----------------------------------------------------------------------


def _stream_clock(stream: dict) -> tuple[object, object]:
    """(`ended`, משך הזרם בשניות) של `wave_rates.stream`: `chunk.ended` ו-`chunk.first_pass_s` (#3549). #3173: גל של המנוע
    הקודם מ-DB משודרג (`wall_s` ברמה העליונה, בלי `stream.chunk`) -- (None, None): אינו מדידה, נשאר בטבלה ואינו נקרא."""
    if "wall_s" in stream or not isinstance(stream.get("chunk"), dict):
        return None, None
    return stream["chunk"].get("ended"), stream["chunk"].get("first_pass_s")


def _similar(written: int, image_bytes: int | None) -> bool:
    """#4331: האם מדידה שכתבה `written` בייטים למגירה היא של אימג' דומה ל-`image_bytes` (`None` = בלי סינון)."""
    return image_bytes is None or (written * SIZE_RATIO >= image_bytes and image_bytes * SIZE_RATIO >= written)


def _wave_samples(conn: SqlConnection, want: dict[str, int],
                  exclude: str | None, image_bytes: int | None = None) -> dict[str, list[dict]]:
    """לכל MAC ב-`want`: עד WINDOW מדידות מהגלים האחרונים שבהם היו לה בדיוק
    `want[mac]` מגירות, והגל הסתיים כולו (ראו את ראש המודול). **#3572:** וגם מספר המשכפלים בגל זהה (`len(want)`):
    גל של 6 משכפלים מגיע בקצב נמוך בהרבה מגל של אחד, והמכונה בו הייתה עם אותו מספר מגירות.
    **#4331:** עם `image_bytes`, רק גל שהאימג' שלו דומה (`SIZE_RATIO`); הסינון לפני החלון, כך שגל חדש שאינו דומה אינו דוחק החוצה דומים."""
    found: dict[str, list[dict]] = {mac: [] for mac in want}
    rows = conn.execute(
        "SELECT w.session_id, w.decision, w.stream, w.delivered, s.started_at, s.closed_at,"
        " s.state FROM wave_rates w JOIN sessions s ON s.id = w.session_id"
        " WHERE w.session_id IS NOT ? ORDER BY w.rowid DESC LIMIT ?", (exclude, SCAN))
    for row in rows:
        try:
            past = json.loads(row["decision"])
            stream = json.loads(row["stream"]) if row["stream"] else {}
            delivered = json.loads(row["delivered"]) if row["delivered"] else {}
        except (TypeError, ValueError):
            continue
        if (past.get("direct") or row["state"] != "closed" or not isinstance(stream, dict)
                or not isinstance(delivered, dict)):
            continue
        ended, wall = _stream_clock(stream)
        if ended != "send_done":
            continue
        total = _span(row["started_at"], row["closed_at"])
        if (not isinstance(wall, (int, float)) or isinstance(wall, bool) or wall < MIN_SECONDS
                or total is None):
            continue
        if len(delivered) != len(want):      # #3572: a wave of another number of cloners shares the wire differently
            continue
        for mac, drawers in want.items():
            got = delivered.get(mac)
            if len(found[mac]) >= WINDOW or not isinstance(got, dict):
                continue
            n, done, written = got.get("drawers"), got.get("done"), got.get("written_bytes")
            if not (_count(n) and n == drawers and done == n and _count(written)
                    and written // n >= MIN_BYTES and _similar(written // n, image_bytes)):
                continue
            found[mac].append({"session_id": row["session_id"],
                               "goodput_bps": written / n / wall,
                               "fixed_s": max(0.0, total - wall)})
    return found


def wave(conn: SqlConnection, drives: list[dict], image_bytes: object,
         started_at: str | None = None, session_id: str | None = None) -> dict:
    """ההערכה לגל של `drives` (`mac` לכל מגירה) על אימג' של `image_bytes`
    בייטים דחוסים (`total_compressed_bytes` — אותו ציר כמו `bytes_written`).

    `{"seconds", "ends_at", "why", "machines": [...], "missing": [...]}`:
    `seconds` — הזמן הצפוי לגל כולו; `ends_at` — `started_at` + `seconds`
    (None לגל שעוד לא יצא); `machines` — לכל מכונה: `drawers`, `waves`
    (כמה גלים נמדדו), `sessions`, `goodput_bps`, `fixed_s`, `seconds`.
    `why`: None (יש הערכה) · `no_drives` · `no_image_size` · `no_history`
    (`missing` — המכונות בלי גל קודם עם אותו מספר מגירות) · `error`."""
    try:
        want: dict[str, int] = {}
        for d in drives or []:
            mac = d.get("mac") if isinstance(d, dict) else None
            if not mac:
                return _none("no_drives")
            want[mac] = want.get(mac, 0) + 1
        if not want:
            return _none("no_drives")
        if not _count(image_bytes) or image_bytes <= 0:
            return _none("no_image_size")
        samples = _wave_samples(conn, want, session_id, image_bytes)
        missing = sorted(mac for mac, got in samples.items() if not got)
        if missing:
            return _none("no_history", missing=missing)
        machines = []
        spans: list[int] = []
        for mac, got in sorted(samples.items()):
            goodput = statistics.median(s["goodput_bps"] for s in got)
            fixed = statistics.median(s["fixed_s"] for s in got)
            sessions = [s["session_id"] for s in got]
            span = int(fixed + image_bytes / goodput)
            spans.append(span)
            machines.append({"mac": mac, "drawers": want[mac], "waves": len(got),
                             "sessions": sessions,
                             # #1883: השלבים שנמדדו (חציון; None = הגלים לא נשאו ציר זמן)
                             "stages_s": restore_stages.medians(conn, mac, sessions),
                             "goodput_bps": int(goodput), "fixed_s": int(fixed),
                             "seconds": span})
        seconds = max(spans)
        return {"seconds": seconds, "ends_at": _ends(started_at, seconds), "why": None,
                "machines": machines, "missing": []}
    except Exception:             # noqa: BLE001 — הערכה אינה מפילה את מסך החדר
        log.exception("wave forecast failed")
        return _none("error")


# --- משיכה --------------------------------------------------------------------


def pull(conn: SqlConnection, mac: str, image_bytes: object,
         started_at: str | None = None, session_id: str | None = None) -> dict:
    """ההערכה למשיכה (שחזור) של `mac`: `{"seconds", "ends_at", "why", "pulls",
    "sessions", "rate_bps"}`. `why`: None · `no_image_size` · `no_history` · `error`."""
    try:
        if not _count(image_bytes) or image_bytes <= 0:
            return _none("no_image_size")
        rates, sessions = [], []
        for row in conn.execute(
                "SELECT s.id, s.started_at, s.closed_at,"
                " MIN(m.done) AS all_done, SUM(m.bytes_total) AS total"
                " FROM sessions s JOIN session_members m ON m.session_id = s.id"
                " WHERE s.kind = 'unicast' AND s.state = 'closed' AND s.id IS NOT ?"
                " AND m.mac = ? GROUP BY s.id ORDER BY s.closed_at DESC LIMIT ?",
                (session_id, mac, SCAN)):
            seconds = _span(row["started_at"], row["closed_at"])
            if (row["all_done"] != 1 or seconds is None or seconds < MIN_SECONDS
                    or not _count(row["total"]) or row["total"] < MIN_BYTES):
                continue
            rates.append(row["total"] / seconds)
            sessions.append(row["id"])
            if len(rates) >= WINDOW:
                break
        if not rates:
            return _none("no_history")
        rate = statistics.median(rates)
        seconds = int(image_bytes / rate)
        return {"seconds": seconds, "ends_at": _ends(started_at, seconds), "why": None,
                "pulls": len(rates), "sessions": sessions, "rate_bps": int(rate)}
    except Exception:             # noqa: BLE001
        log.exception("pull forecast failed")
        return _none("error")


# --- קליטה --------------------------------------------------------------------


def capture(conn: SqlConnection, library, mac: str, used_bytes: object,
            started_at: str | None = None, task_id: str | None = None) -> dict:
    """ההערכה לקליטה של `mac` כשהסוכן כבר דיווח כמה בשימוש (`used_bytes`):
    `{"seconds", "ends_at", "why", "captures", "tasks", "rate_bps"}`. `why`:
    None · `size_unknown` (המחיצות טרם נמדדו) · `no_history` · `error`.
    `library` — הספרייה (`get(image_id)` → מניפסט), ממנה ה-`used_bytes` של
    כל קליטה קודמת; אימג' שנמחק או מחיצה שלא נמדדה — אינה מדידה."""
    try:
        if not _count(used_bytes) or used_bytes <= 0:
            return _none("size_unknown")
        rates, tasks = [], []
        for row in conn.execute(
                "SELECT id, image_id, started_at, updated_at FROM tasks"
                " WHERE mac = ? AND type = 'capture' AND state = 'done' AND id IS NOT ?"
                " ORDER BY updated_at DESC LIMIT ?", (mac, task_id, SCAN)):
            seconds = _span(row["started_at"], row["updated_at"])
            manifest = library.get(row["image_id"]) if library is not None else None
            used = _used_total(manifest)
            if seconds is None or seconds < MIN_SECONDS or used is None or used < MIN_BYTES:
                continue
            rates.append(used / seconds)
            tasks.append(row["id"])
            if len(rates) >= WINDOW:
                break
        if not rates:
            return _none("no_history")
        rate = statistics.median(rates)
        seconds = int(used_bytes / rate)
        return {"seconds": seconds, "ends_at": _ends(started_at, seconds), "why": None,
                "captures": len(rates), "tasks": tasks, "rate_bps": int(rate)}
    except Exception:             # noqa: BLE001
        log.exception("capture forecast failed")
        return _none("error")


def _used_total(manifest: object) -> int | None:
    """סכום `used_bytes` של כל המחיצות, או None — מחיצה אחת שלא נמדדה הופכת
    את הסכום ל"לא נמדד" (אותו כלל כמו `GET /api/console/images`)."""
    parts = manifest.get("partitions") if isinstance(manifest, dict) else None
    if not isinstance(parts, list) or not parts:
        return None
    total = 0
    for part in parts:
        used = part.get("used_bytes") if isinstance(part, dict) else None
        if not _count(used):
            return None
        total += used
    return total
