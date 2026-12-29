"""#3658 (אפיק #3653, נדב 18/11) A16, A20, A14: תקרות ההמתנה של הסוכן. מקור אחד, **המוח**; השרת מוסר אותן בתשובת ה-hello (`wait_ceilings`), והסוכן רק מחיל.

עד היום "פג הזמן, נכשל" נקבע בסוכן, בקבועים מפוזרים (`WAIT_*` ב-`waits.sh`, `DISCARD_MAX_S`, `HTTP_STALL_TIMEOUT`), והשרת לא ידע מה הם. המוח ב-enforce היה מתנגש בטיימר
מקומי שמכשיל קודם. עכשיו כל תקרה כזו היא **פסק של המוח** (כלל ``K-WAIT``), והסוכן קורא אותה מהתשובה האחרונה (`wait_ceilings_take`, `agent/lib/core/waitceil.sh`).

| תקרה | ערך | מה היא קובעת | המשתנה בסוכן |
|---|---|---|---|
| ``stream_start_s`` | 600 | עד הבייט הראשון של המחיצה הראשונה; בלי בייט, המקבל נכשל | `WAIT_STREAM_START_S` |
| ``stream_start_later_s`` | 900 | עד הבייט הראשון של המחיצה השנייה והלאה; חייבת להיות מעל 600 של השולח | `WAIT_STREAM_START_LATER_S` |
| ``drawer_drain_s`` | 300 | ניקוז מגירה אחרי סוף הזרם; כתיבת טבלת מחיצות; הגג של שיכפול מקומי | `WAIT_DRAWER_S` |
| ``helper_s`` | 30 | תהליך עזר שכבר קיבל EOF ורק צריך לסיים | `WAIT_HELPER_S` |
| ``shrink_gui_s`` | 1800 | תשובת המפעיל לשאלת הכיווץ; פקיעה = הקליטה מבוטלת בגלוי | `WAIT_SHRINK_GUI_S` |
| ``smart_gui_s`` | 1800 | תשובת המפעיל לשאלות המגירה במסך מחשב השיכפול | `WAIT_SMART_GUI_S` |
| ``writecheck_s`` | 30 | בדיקת הכתיבה לפני הגל, לכל דיסק | `WAIT_WRITECHECK_S` |
| ``readback_s`` | 7200 | האימות אחרי הכתיבה, דיסק אחד | `WAIT_READBACK_S` |
| ``smartctl_s`` / ``nvme_s`` | 30 / 30 | קריאה אחת של smartctl / nvme; מעבר = "לא נבדק", בשמו | `SMARTCTL_MAX_S` / `NVME_MAX_S` |
| ``discard_s`` | 180 | TRIM של דיסק שלם לפני השחזור; מעבר = היעד נכשל | `DISCARD_MAX_S` |
| ``http_stall_s`` | 120 | העברה ארוכה (מחיצה, העלאת קליטה) בלי בייט: חיבור מת | `HTTP_STALL_TIMEOUT` |
| ``drawer_plug_settle_s`` | 15 | כמה אחרי חיבור מגירה מחכים לפני שמחפשים אותה (#3660) | `DRAWER_PLUG_SETTLE_S` |
| ``drawer_out_gone_s`` | 5 | כמה הקרנל מקבל להפיל צומת אחרי הוצאה בטוחה; אחריו המגירה "לא יצאה" (#3660) | `DRAWER_OUT_GONE_S` |
| ``line_word_s`` | 60 | פס ייצור: כמה דיסק חדש מחכה למילה של השרת לפני שהוא מוותר (#3661, A33) | `PL_WORD_S` |
| ``line_ask_s`` | 60 | פס ייצור: כמה שאלת התור ממתינה לתשובה ראשונה לפני שהמכונה מסיימת (#3661, A33) | `LINE_WAIT_ASK_S` |
| ``direct_silent_s`` | 60 | הפצה ישירה: כמה שרת שלא עונה ממתינים לו (30 דגימות של 2 ש') לפני שהמקור נכשל, בשמו (#3669, B8) | `DIRECT_SILENT_S` |
| ``recv_quiet_grace_s`` | 420 | מקלט שהסוכן הריץ (`_chunk_run`): כמה מעבר לתקרת תחילת הזרם בלי דבר עמיד חדש לפני `kill -9` (קוד 99, נכשל); **נגזר**: הגדרת הרשת + ניקוז (#3656, A17) | `CHUNK_QUIET_GRACE_S` |
| ``recv_ask_s`` | 540 | המתנה לשרת שאינה למכונות אחרות לפני שהמעבר נסגר (`chunk_partition_drawers`); **נגזר**: 2*הרשת + ניקוז (#3656, A18) | `CHUNK_ASK_S` |
| ``recv_server_silent_s`` | 120 | שרת שלא עונה ל"מה עכשיו" לפני שהמעבר נסגר, בשמו; **נגזר**: הגדרת הרשת (#3656, A18) | `CHUNK_SILENT_S` |

**הערכים לא השתנו** (אותם ערכים שהיו קבועים בסוכן): "אין שינוי סף", וההוכחה היא טסט שטוען את `waits.sh`, `discard.sh` ו-`common.sh` ומשווה לטבלה הזו.
המקור של כל הערכים הוא הקוד שהיה (הערכה, לא מדידה); ``readback_s`` מנומק (500GB ב-70MB/s).

**שני הזמנים של המגירה הם קלט של המשתמש (קבוצה ב', #3675), לא החלטה כאן:** ``drawer_net_wait_seconds`` (ממתינה לרשת) ו-``drawer_disk_wait_seconds`` (ממתינה לדיסק), ברירת מחדל 120,
עוברים לסוכן בשדות ה-hello שלהם (`server/agent/timing.py`, `applied_timing` מחזיר מה שהוחל), והמוח **קורא אותם כקלט** ורושם אותם בראיה של השורה. הם לא כפולים ב-``wait_ceilings``.

**מה שלא עבר, ולמה** (רשום גם בסוכן, `waitceil.sh`, "אין החלטה"): ``HTTP_TIMEOUT`` / ``HTTP_RETRIES`` הם הקריאה שמביאה את ההחלטה עצמה (ה-hello), לא ניתן להסתמך עליה לפני שהגיעה;
``WAIT_POLL_S`` הוא קצב דגימה; ``WAIT_TIMED_OUT`` הוא קוד יציאה. סיווג העצירה (`stall.sh`, A21) ושאר הספים הקטנים (A42) הם תוויות ומנגנון, לא "מי נכשל".
ו-``DISCARD_MAX_S`` ושאר הנקודות של קבוצה (ג) לא זזו.

**אין החלטה = הערכים של היום.** שרת ישן, כלל שנפל או ערך שאינו מספר שלם בטווח: הסוכן נשאר עם הערך שטען. **נרשם ב-`brain_decisions`** (כלל ``K-WAIT``, נקודה A16, פעולה
``WAIT_CEILINGS``, פסק ``SET``, ישות `machine`, **בצל**; הפסק מבוצע גם בצל, כמו K-IDLE) פעם אחת למכונה בתהליך, ושוב כשהתקרות או שתי הגדרות המגירה משתנות; ``off`` מחליט ואינו רושם.
hello בקריאה בלבד אינו רושם דבר. **לא נבדק על ברזל** (needs:metal): מה שמוותר בפועל אחרי התקרה של המוח.

**#5103: ההתאמה לקוד הישן (`old_match`, `note_applied`).** הקוד הישן הוא הקבועים של הסוכן (`WAITCEIL_OWN_*` ב-`timing.sh`). הסוכן מדווח ב-hello שלו, בשדה
`applied_wait`, לכל תקרה ``[own, applied, src]``: הקבוע שלו, מה שהחיל, ומי אמר (``b`` המוח, ``o`` הקבוע). השרת משווה את הפסק לקבוע **שהסוכן דיווח**, לא ל-
``CEILINGS``. ``matched`` נכתב לשורת ה-``SET`` האחרונה של המכונה כשכל התקרות שהמוח פסק דווחו ושוות (``True``), או כשאחת דווחה ושונה (``False``); תקרה שלא דווחה
משאירה ``NULL`` (לא נמדד).
"""

from __future__ import annotations

import logging
import threading
from typing import NamedTuple

log = logging.getLogger("imagesrv.brain")

RULE, POINT, ACTION = "K-WAIT", "A16", "WAIT_CEILINGS"
SET, UNDECIDED = "SET", "UNDECIDED"
OFF = "off"
MAX_KEPT = 1024


class Ceiling(NamedTuple):
    var: str        # המשתנה בסוכן
    value: int      # הערך של היום
    low: int        # הטווח שהסוכן מקבל, וגם הטווח שהשרת מוכן להגיש
    high: int


#: השדה ב-``wait_ceilings`` -> התקרה. **תאום של ``WAITCEIL_TABLE`` ב-`agent/lib/core/waitceil.sh`** (טסט משווה). הטווח אינו ההחלטה: הוא רק מה שהסוכן מוכן לקבל.
#: ``smartctl_s`` עד 35: ``SMART_SELFTEST_STOP_S`` (70) מכסה שתי קריאות של smartctl.
CEILINGS: dict[str, Ceiling] = {
    "stream_start_s": Ceiling("WAIT_STREAM_START_S", 600, 60, 7200),
    "stream_start_later_s": Ceiling("WAIT_STREAM_START_LATER_S", 900, 60, 7200),
    "drawer_drain_s": Ceiling("WAIT_DRAWER_S", 300, 30, 3600),
    "helper_s": Ceiling("WAIT_HELPER_S", 30, 5, 600),
    "shrink_gui_s": Ceiling("WAIT_SHRINK_GUI_S", 1800, 60, 14400),
    "smart_gui_s": Ceiling("WAIT_SMART_GUI_S", 1800, 60, 14400),
    "writecheck_s": Ceiling("WAIT_WRITECHECK_S", 30, 5, 600),
    "readback_s": Ceiling("WAIT_READBACK_S", 7200, 600, 86400),
    "smartctl_s": Ceiling("SMARTCTL_MAX_S", 30, 5, 35),
    "nvme_s": Ceiling("NVME_MAX_S", 30, 5, 300),
    "discard_s": Ceiling("DISCARD_MAX_S", 180, 30, 3600),
    "http_stall_s": Ceiling("HTTP_STALL_TIMEOUT", 120, 10, 900),
    # #3660 (F6) / #3661 (A33): ערכי התחלה, לא מדידה (`source = unknown` בקטלוג). הטווח מתחיל ב-5: מהערך של היום ומעלה אפשר, מתחתיו לא.
    "drawer_plug_settle_s": Ceiling("DRAWER_PLUG_SETTLE_S", 15, 5, 300),
    "drawer_out_gone_s": Ceiling("DRAWER_OUT_GONE_S", 5, 5, 60),
    "line_word_s": Ceiling("PL_WORD_S", 60, 5, 1800),
    "line_ask_s": Ceiling("LINE_WAIT_ASK_S", 60, 5, 1800),
    # #3669 (B8): הפצה ישירה -- כמה זמן שרת שלא עונה ממתינים לו לפני "נכשל". 60 ש' = 30 דגימות של 2 ש', כמו הקבוע שהיה. ערך התחלה, לא מדידה.
    "direct_silent_s": Ceiling("DIRECT_SILENT_S", 60, 10, 1800),
    # #3656 PR 2 (A17/A18): תקרות המקלט ב-`chunkrecv.sh`. **נגזרות** מהגדרת המשתמש (`drawer_net_wait_seconds`, 120) ומ-``drawer_drain_s`` (300),
    # בדיוק כמו הנוסחה שישבה בסוכן; הערך כאן הוא של ברירת המחדל של ההגדרה. "הגבול" הוא ``stream_start_s``/``stream_start_later_s`` שהסוכן כבר מחזיק.
    "recv_quiet_grace_s": Ceiling("CHUNK_QUIET_GRACE_S", 420, 60, 7200),      # A17: מעבר לתקרת תחילת הזרם, בלי דבר חדש במצב: kill -9, קוד 99
    "recv_ask_s": Ceiling("CHUNK_ASK_S", 540, 60, 7200),                      # A18: המתנה שאינה למכונות אחרות עד סגירת המעבר
    "recv_server_silent_s": Ceiling("CHUNK_SILENT_S", 120, 10, 3600),         # A18: שרת שלא עונה עד סגירת המעבר, בשמו
}
DERIVED = ("recv_quiet_grace_s", "recv_ask_s", "recv_server_silent_s")      # ערכם נגזר מהגדרת הרשת של המשתמש (ראו ``judge``)


def judge(role: object, net: int | None = None) -> dict[str, int] | None:
    """טהור. כל התקרות לכל מכונה רשומה (תפקיד לא ריק); ``None`` לתפקיד שאינו מחרוזת.

    ``net`` = ``drawer_net_wait_seconds`` של המשתמש (קלט, לא החלטה). שלוש תקרות המקלט (#3656, A17/A18) נגזרות ממנו כמו שהסוכן חישב אותן:
    ההמתנה לשרת = ``net``; מעבר לתחילת הזרם = ``net`` + ניקוז המגירה; סגירת המעבר = 2*``net`` + ניקוז. ``None`` = ברירת המחדל של ההגדרה."""
    if not isinstance(role, str) or not role:
        return None
    out = {field: c.value for field, c in CEILINGS.items()}
    if net is not None:
        drain = CEILINGS["drawer_drain_s"].value
        out.update(recv_quiet_grace_s=net + drain, recv_ask_s=2 * net + drain, recv_server_silent_s=net)
    return out


_lock = threading.Lock()
_last: dict[str, tuple] = {}                    # MAC -> מה נרשם לו בתהליך הזה
_failed: set[str] = set()
_rows: dict[str, tuple[int, dict[str, int]]] = {}   # #5103: MAC -> (מספר שורת ה-SET האחרונה שלו, התקרות שהיא אמרה), עד שהדיווח של הסוכן הגיע


def forget() -> None:
    """לבדיקות: הזיכרון של התהליך."""
    with _lock:
        _last.clear(); _failed.clear(); _rows.clear()


def _inputs(conn) -> tuple[int, int, int, int]:
    """הגדרות המשתמש שהמוח קורא כקלט ואינן שלו: המגירה (ממתינה לרשת, ממתינה לדיסק), וגם #3664 (A34/A35, K10): הכיבוי בבטלה והספירה
    לכיבוי בסוף משימה (``gui_idle_poweroff_seconds``, ``gui_end_poweroff_seconds``, #2059 -- מדיניות של המפעיל, לא ספי המוח)."""
    from server.agent import timing      # noqa: PLC0415 -- נטען כשצריך
    return (timing.seconds(conn, timing.NET_WAIT), timing.seconds(conn, timing.DISK_WAIT),
            timing.seconds(conn, timing.IDLE), timing.seconds(conn, timing.END))


def _net(conn) -> int | None:
    """הגדרת הרשת של המשתמש, או ``None`` (לא נקראה: התקרות הנגזרות נשארות ברירת המחדל, שהיא גם מה שהסוכן מחזיק בלי החלטה)."""
    try:
        return _inputs(conn)[0]
    except Exception:                           # noqa: BLE001 -- קלט שלא נקרא אינו מפיל את ההחלטה
        log.exception("brain: drawer_net_wait_seconds was not read; the receiver ceilings stay at the defaults")
        return None


def _record(conn, mac: str, verdict: str, reason: str, evidence: tuple[str, ...]) -> int | None:
    from server.brain import memory, veto       # noqa: PLC0415 -- כמו שאר כללי ה-hello
    mode = veto.mode(conn)
    if mode != OFF:
        return memory.record(conn, mode=mode, rule=RULE, point=POINT, action=ACTION, verdict=verdict, reason=f"{mac}: {reason}",
                             evidence=evidence, entity=("machine", mac), outcome="לא בוצע דבר" if verdict == UNDECIDED else None)
    return None


def decide(conn, mac: str, role: object, *, record: bool = True) -> dict[str, int] | None:
    """``wait_ceilings`` של התשובה, או ``None`` (תפקיד לא תקין, או שהכלל נפל: אין שדה, והסוכן נשאר עם מה שיש לו). לעולם אינו זורק."""
    try:
        ceilings = judge(role, _net(conn))
        if ceilings is None:
            return None
    except Exception as exc:                    # noqa: BLE001 -- אין החלטה, אין שדה
        log.exception("brain: the wait ceilings of %s were not decided", mac)
        if record:
            _note(conn, mac, None, f"הכלל נפל ({type(exc).__name__}): אין החלטה, והסוכן נשאר עם הערכים שיש לו")
        return None
    if record:
        _note(conn, mac, ceilings, "תקרות ההמתנה של הסוכן: כמה זמן בלי התקדמות לפני ש'פג הזמן' מכשיל, בשמו")
    return ceilings


def _note(conn, mac: str, ceilings: dict[str, int] | None, reason: str) -> None:
    """שורה אחת למכונה בתהליך, ושוב כשהתקרות או שתי הגדרות המגירה משתנות. כשל הרישום הוא שורת לוג."""
    try:
        net, disk, idle, end = _inputs(conn) if ceilings is not None else (0, 0, 0, 0)
        key = (tuple(sorted((ceilings or {}).items())), net, disk, idle, end)
        with _lock:
            if ceilings is None:
                if mac in _failed:
                    return
                if len(_failed) >= MAX_KEPT:
                    _failed.clear()
                _failed.add(mac)
            else:
                if _last.get(mac) == key:
                    return
                if len(_last) >= MAX_KEPT and mac not in _last:
                    _last.pop(next(iter(_last)), None)
                _last[mac] = key
        if ceilings is None:
            _record(conn, mac, UNDECIDED, reason, ())
            with _lock:
                _rows.pop(mac, None)            # #5103: אין שורת SET שהדיווח יכול להתאים לה
        else:
            row = _record(conn, mac, SET, reason, (*(f"{k}={v}" for k, v in ceilings.items()),
                                                    f"input:drawer_net_wait_seconds={net}", f"input:drawer_disk_wait_seconds={disk}",
                                                    f"input:gui_idle_poweroff_seconds={idle}", f"input:gui_end_poweroff_seconds={end}"))
            with _lock:
                if row is None:
                    _rows.pop(mac, None)
                else:
                    if len(_rows) >= MAX_KEPT and mac not in _rows:
                        _rows.pop(next(iter(_rows)), None)
                    _rows[mac] = (row, {k: v for k, v in ceilings.items() if k not in DERIVED})   # #3656: a derived ceiling has no constant of the agent's own to match
    except Exception:                           # noqa: BLE001 -- הרישום אינו מפיל hello
        log.exception("brain: the wait ceilings of %s were not recorded", mac)


def old_match(decided: object, applied_wait: object) -> bool | None:
    """#5103: פסק המוח (``decided``: תקרה -> שניות) מול **הקבועים של הסוכן** כפי שדיווח (``applied_wait``: תקרה -> ``[own, applied, src]``). הקבוע של הסוכן
    (``own``) הוא הקוד הישן, והוא נכתב שם ואינו קלט של הפסק: ``independent=True``.

    ``True``: כל תקרה שהמוח פסק דווחה, והקבוע של הסוכן שווה לפסק. ``False``: תקרה אחת לפחות דווחה והקבוע שלה שונה (אין צורך בכל השאר כדי להוכיח אי-התאמה).
    ``None`` (לא נמדד): אין דיווח, או שתקרה לא דווחה (או דווחה בצורה פגומה) ואף אחת שדווחה לא שונה. ``src`` ו-``applied`` אינם משפיעים כאן: הם נרשמים בראיה."""
    from server.brain import oldmatch       # noqa: PLC0415 -- oldmatch קורא את memory, כמו המודול הזה
    if not isinstance(decided, dict) or not decided or not isinstance(applied_wait, dict):
        return None
    seen = 0
    for field, want in decided.items():
        got = oldmatch.reported(applied_wait.get(field))
        if got is None:
            continue
        if got[0] != want:
            return False
        seen += 1
    return True if seen == len(decided) else None


def note_applied(conn, mac: str, raw: object) -> bool | None:
    """#5103: ``applied_wait`` של ה-hello -> ``matched`` לשורת ה-``SET`` האחרונה של המכונה, ומה שהסוכן דיווח בראיה שלה. ``None`` = לא נמדד (אין שורה, אין דיווח, דיווח חלקי):
    השורה נשארת NULL, ושוב ב-hello הבא. שורה שנכתבה אינה נדרסת. לעולם אינו זורק."""
    try:
        with _lock:
            held = _rows.get(mac)
        if held is None or not isinstance(raw, dict):
            return None
        row, decided = held
        got = old_match(decided, raw)
        if got is None:
            return None
        from server.brain import memory         # noqa: PLC0415
        from server.brain import oldmatch       # noqa: PLC0415
        memory.set_matched(conn, row, RULE, got, oldmatch.note_of(     # #5291: the ceilings the brain decided, numbers and b/o only
            "agent_reported(own/applied/src)", (f"{k}={oldmatch.shown(raw[k])}" for k in sorted(decided) if k in raw)))
        with _lock:
            if _rows.get(mac) == held:
                del _rows[mac]
        return got
    except Exception:                           # noqa: BLE001 -- ההשוואה אינה מפילה hello
        log.exception("brain: the applied wait ceilings of %s were not matched", mac)
        return None
