"""Scheduled, busy-aware server reboot (#1406)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from server.paths import REPO_ROOT

from server.brain import busy as brain_busy
from server.rounds import room
from server.system import busy_db, inflight, steadyclock
from server.system.timedrun import run_timed
from . import update
from server.core.atomicfile import write_atomic
from .db import get_setting, journal

log = logging.getLogger("imagesrv.auto_reboot")

MODE = "auto_reboot"
TIME = "auto_reboot_time"
WEEKDAY = "auto_reboot_weekday"
MODES = {"off", "daily", "weekly"}
DEFAULT_TIME = "03:00"
MARKER = "scheduled-reboot"
CHECK_SECONDS = 60.0
RETRY_MINUTES = 10
GIVE_UP_MINUTES = 120
#: #1642: ``update_status`` שנשאר "רץ" בלי חותמת התקדמות חדשה כל כך הרבה זמן אינו
#: עדכון שרץ. ``server-upgrade.sh`` מחתים כל מעבר שלב (fetch/verify/install/
#: payload/restart), והמתנת ה-/health/live שלו היא 90 שניות. השעה **נבחרה, לא
#: נמדדה**: רחוק מעל שלב בודד, וקצר מהניסיון הבא של "כל יום".
STALE_UPDATE_MINUTES = 60


def parse_time(value) -> tuple[int, int] | None:
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return None
    try:
        hour, minute = (int(part) for part in value.split(":"))
    except ValueError:
        return None
    if f"{hour:02d}:{minute:02d}" != value or hour > 23 or minute > 59:
        return None
    return hour, minute


def parse_weekday(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        day = int(value)
    except (TypeError, ValueError):
        return None
    return day if str(day) == str(value) and 0 <= day <= 6 else None


def settings(conn) -> tuple[str, str, int]:
    mode = get_setting(conn, MODE) or "off"
    at = get_setting(conn, TIME) or DEFAULT_TIME
    raw_day = get_setting(conn, WEEKDAY)
    day = parse_weekday(raw_day if raw_day not in (None, "") else "0")
    return (mode if mode in MODES else "off", at if parse_time(at) else DEFAULT_TIME,
            day if day is not None else 0)


def next_occurrence(mode: str, at: str, weekday: int, now: datetime) -> datetime | None:
    """Next wall-clock occurrence; naive datetimes deliberately use server local time."""
    if mode == "off":
        return None
    parsed = parse_time(at)
    if parsed is None or mode not in MODES or not 0 <= weekday <= 6:
        return None
    hour, minute = parsed
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if mode == "daily":
        return candidate if candidate > now else candidate + timedelta(days=1)
    candidate += timedelta(days=(weekday - candidate.weekday()) % 7)
    return candidate if candidate > now else candidate + timedelta(days=7)


#: #3752: (חותמת ההתקדמות שנראתה, ה-monotonic שבו ראינו אותה לראשונה). חותמת ההתקדמות
#: נכתבת בשעון קיר ע"י הסקריפט; קפיצת שעון קדימה גרמה לעדכון חי להיראות תקוע ולאתחול
#: מתוזמן לרוץ באמצע. אחרי קפיצה, "תקוע" דורש שגם הקיר וגם מה שהשרת עצמו ראה (monotonic) יסכימו.
_progress_seen: tuple[datetime, float] | None = None


def _stale(seen: datetime, now: datetime) -> bool:
    """חותמת ההתקדמות ישנה מ-`STALE_UPDATE_MINUTES` **בשעון הקיר וגם** כבר
    `STALE_UPDATE_MINUTES` ש-**אותה** חותמת עומדת מול עיני השרת (monotonic).
    רק כשהשעון קפץ מאז שהתהליך עלה (`steadyclock.skew`); בלי קפיצה — השוואת הקיר
    כמו תמיד. חותמת חדשה מתחילה ספירה חדשה — "לא ידוע" נחשב עסוק (עיקרון 5)."""
    global _progress_seen
    limit = timedelta(minutes=STALE_UPDATE_MINUTES)
    if abs(steadyclock.skew()) <= steadyclock.JUMP_SECONDS:
        return now - seen > limit      # השעון לא קפץ: כמו תמיד (#1642)
    mono = steadyclock.mono()
    if _progress_seen is None or _progress_seen[0] != seen:
        _progress_seen = (seen, mono)
    return now - seen > limit and mono - _progress_seen[1] > limit.total_seconds()


def update_verdict(rt, now: datetime | None = None) -> tuple[bool, str | None]:
    """(עסוק, הערה) לגבי ``update_status``. קורא בלבד (#1642).

    ``running`` אינו בהכרח עדכון חי: הוא נשאר ב-DB גם כשהשרת כבר רץ על התג
    שלו. עסוק רק כשיש ראיה שהעדכון אולי עדיין רץ — גרסה אחרת (או שלא נקראה)
    ו**חותמת התקדמות טרייה**. "הגרסה הרצה היא התג" נקבע ב-``update.running_verdict``,
    אותה פונקציה שהקונסולה משתמשת בה. חותמת שאינה זמן תקין = לא ידוע = עסוק.
    ההערה (אם יש) היא מה שהתעלמנו ממנו, והיא נרשמת ביומן כשההפעלה מחדש יוצאת."""
    doc = update.get_status(rt.conn) or {}
    if doc.get("state") != "running":
        return False, None
    repo_dir = getattr(rt, "repo_dir", None) or REPO_ROOT
    hooks = {**update.default_hooks(), **(getattr(rt, "update_hooks", None) or {})}
    current = update.current_version(hooks, repo_dir)
    tag = doc.get("tag") or "ללא תג"
    if update.running_verdict(doc, current):
        return False, f"סטטוס עדכון {tag} נשאר 'רץ' אבל השרת כבר על הגרסה הזו"
    seen = update.last_progress(doc)
    if seen is not None and _stale(seen, now or datetime.now(timezone.utc)):
        return False, (f"סטטוס עדכון {tag} 'רץ' בלי התקדמות מאז {seen.isoformat(timespec='seconds')}"
                       f" (מעל {STALE_UPDATE_MINUTES} דקות); הגרסה הרצה: {current or 'לא ידועה'}")
    return True, None


def busy_reason(rt, now: datetime | None = None, *, include_update: bool = True, site: str = "auto_reboot") -> str | None:
    """מה מונע restart של השרת עכשיו, או None. ההגדרה **היחידה** של "עסוק" —
    האתחול המתוזמן, "החל עדכון", שינויי הגדרות שמחייבים אתחול
    (`update.restart_blocker`) ו-`server-upgrade.sh` קוראים כולם כאן (#1891).

    ``include_update=False``: למי שהוא עצמו העדכון — "החל עדכון" בודק עדכון
    רץ בנפרד (עם התג בהודעה), והסקריפט רץ **בתוך** מצב "רץ" של עצמו.

    #3668: המוח (`server/brain/busy.py`, S50/T2) מחזיק את הפסק, והוא רץ **בצל**: כאן נקראים החושים והקוד הקיים מחליט,
    והמוח רושם מה היה מחליט מאותם חושים (``site`` = מי שואל, לרישום). הערך שחוזר אינו משתנה."""
    seen: dict[str, str | None] = {}
    try:
        reason = _busy_reason(rt, now, include_update, seen)
    except Exception as exc:
        brain_busy.shadow(rt.conn, site, seen, include_update=include_update, legacy=None, error=exc)
        raise
    reading = brain_busy.shadow(rt.conn, site, seen, include_update=include_update, legacy=reason)
    if reading is not None and brain_busy.mode(rt.conn) == brain_busy.ENFORCE:
        return brain_busy.answer(reading)       # `brain_busy_mode=enforce`: the brain's verdict; no reading = the code above decides
    return reason


def _busy_reason(rt, now: datetime | None, include_update: bool, seen: dict[str, str | None]) -> str | None:
    """הקריאה של החושים לפי הסדר; ``seen`` נושא מה כל חוש שנקרא אמר, למוח."""
    conn = rt.conn
    in_db = seen["db"] = busy_db.reason(conn)
    if in_db:
        return in_db
    streams = inflight.running()
    seen["streams"] = " ו".join(streams) + " רצה" if streams else None
    if streams:
        return seen["streams"]
    if include_update:
        seen["update"] = "עדכון שרת רץ" if update_verdict(rt, now)[0] else None
        if seen["update"]:
            return seen["update"]
    vm = getattr(rt, "vmupdate", None)
    seen["vm"] = None
    if vm is not None:
        state = vm.status(None).get("state")
        if state not in ("idle", "saved", "error"):
            seen["vm"] = f"עדכון VM במצב {state}"
            return seen["vm"]
    # #1891 (סקירה): האות הזה מגיע מהמחשב עצמו. רק מחשב **רשום** נספר — ה-hello
    # שכתב אותו עבר את שער הזהות (identity_gate) לפני net_seen; MAC לא רשום
    # אינו חוסם כלום. ורק דיווח טרי (`local_copy_now`, AWAKE_SECONDS): מחשב
    # ששתק אינו "כותב". הרשימה בהודעה — כדי שהמנהל יידע את מי לבדוק.
    rows = conn.execute(
        "SELECT n.mac, n.local_clone, n.last_seen FROM net_devices n"
        " JOIN machines m ON m.mac = n.mac WHERE n.local_clone IS NOT NULL")
    copying = [row["mac"] for row in rows
               if room.local_copy_now(row["local_clone"], row["last_seen"])]
    seen["local_copy"] = f"מחשב מדווח על שיכפול מקומי: {', '.join(copying)}" if copying else None
    return seen["local_copy"]


def default_reboot() -> None:
    run_timed(["systemctl", "reboot"], check=True)   # #3127: how long, and how it ended


def consume_marker(conn, data_dir: str | Path) -> datetime | None:
    """זמן ההפעלה מחדש המתוזמנת שהעלייה הזו היא תוצאתה, או None כשאין סימן.

    #2407: המתזמן מקבל את הזמן (``ServerRuntime.auto_reboot_last``) כדי לא לבצע
    את אותו מופע שוב — שרת שעולה תוך פחות מדקה הופעל מחדש כשש פעמים ב-TA.
    סימן שלא נקרא (פגום, ריק, עם אזור זמן) **אינו** "אין סימן" (עיקרון 5): הוא
    נחשב כמופע שבוצע עכשיו, כדי שספק לא יפעיל מחדש באותה דקה — ונרשם ביומן."""
    marker = Path(data_dir) / MARKER
    if not marker.exists():
        return None
    try:
        done = datetime.fromisoformat(marker.read_text(encoding="ascii").strip())
        if done.tzinfo is not None:  # Scheduler writes naive server-local time
            raise ValueError(f"חותמת עם אזור זמן: {done.isoformat()}")
        note = ""
    except (OSError, ValueError) as exc:
        done = datetime.now()
        note = f" — הסימן לא נקרא ({type(exc).__name__}: {exc}); המופע הנוכחי נחשב כבוצע"
    marker.unlink()
    journal(conn, "auto_reboot", f"השרת אותחל לפי לוח הזמנים{note}")
    return done


@dataclass
class Scheduler:
    rt: object
    reboot: object = default_reboot
    now: object = datetime.now
    due: datetime | None = None
    first_deferred: datetime | None = None
    retry_at: datetime | None = None

    def tick(self) -> str | None:
        current = self.now().replace(second=0, microsecond=0)
        mode, at, weekday = settings(self.rt.conn)
        if mode == "off":
            self.due = self.first_deferred = self.retry_at = None
            return None
        if self.due is None:
            # Include the current scheduled minute on startup/tick — unless this boot is
            # that occurrence's own reboot (#2407): a server up in <1 min re-ran it.
            since = current - timedelta(minutes=1)
            last_done = getattr(self.rt, "auto_reboot_last", None)
            if last_done is not None:
                since = max(since, last_done)
            self.due = next_occurrence(mode, at, weekday, since)
        if current < self.due or (self.retry_at is not None and current < self.retry_at):
            return None
        try:
            reason = busy_reason(self.rt)
        except Exception as exc:
            log.warning("auto reboot: the busy check failed: %s: %s", type(exc).__name__, exc)
            journal(self.rt.conn, "auto_reboot", f"תקלה: {type(exc).__name__}. הפרטים ביומן השרת")
            reason = "לא ניתן לבדוק אם השרת עסוק"
        if (self.first_deferred is not None
                and current - self.first_deferred >= timedelta(minutes=GIVE_UP_MINUTES)):
            detail = (f"השרת היה עסוק במשך שעתיים: {reason}" if reason else
                      "ההפעלה מחדש המתוזמנת לא הושלמה במשך שעתיים (שרת עסוק או כשל בהפעלה מחדש)")
            journal(self.rt.conn, "auto_reboot", f"דולג — {detail}")
            self.due = next_occurrence(mode, at, weekday, current)
            self.first_deferred = self.retry_at = None
            return "skipped"
        if reason:
            self.first_deferred = self.first_deferred or current
            journal(self.rt.conn, "auto_reboot", f"נדחה — {reason}")
            self.retry_at = current + timedelta(minutes=RETRY_MINUTES)
            return "deferred"
        ignored = update_verdict(self.rt)[1]
        if ignored:
            journal(self.rt.conn, "auto_reboot", f"התעלמות — {ignored}")
        try:
            self.reboot()
        except Exception as exc:
            self.first_deferred = self.first_deferred or current
            self.retry_at = current + timedelta(minutes=RETRY_MINUTES)
            log.warning("auto reboot: the reboot failed: %s: %s", type(exc).__name__, exc)
            journal(self.rt.conn, "auto_reboot", f"נכשל — {type(exc).__name__}. הפרטים ביומן השרת")
            return "failed"
        write_atomic(Path(self.rt.data_dir) / MARKER, current.isoformat(), encoding="ascii")
        journal(self.rt.conn, "auto_reboot", "בוצע — הפעלה מחדש לפי לוח הזמנים")
        self.due = next_occurrence(mode, at, weekday, current)
        self.first_deferred = self.retry_at = None
        return "done"


async def run(rt, reboot=default_reboot, interval: float = CHECK_SECONDS) -> None:
    scheduler = Scheduler(rt, reboot)
    while True:
        try:
            await asyncio.to_thread(scheduler.tick)   # #2750: settings, busy checks and journal rows are sqlite
        except Exception as exc:  # one failed check must not kill the scheduler
            log.warning("auto reboot: a check failed: %s: %s", type(exc).__name__, exc)
            await asyncio.to_thread(journal, rt.conn, "auto_reboot", f"תקלה: {type(exc).__name__}. הפרטים ביומן השרת")
        await asyncio.sleep(interval)


def health_detail(ctx, now: datetime | None = None) -> str:
    task = getattr(ctx, "auto_reboot_task", None)
    if task is not None and task.done() and not task.cancelled():
        return "המתזמן אינו רץ"
    mode, at, weekday = settings(ctx.conn)
    nxt = next_occurrence(mode, at, weekday, now or datetime.now())
    return "כבוי" if nxt is None else nxt.strftime("%d/%m/%Y %H:%M")
