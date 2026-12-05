"""#3672 (אפיק #3653, נדב 18/11) L2: מגבלות הזיכרון של כיווץ המקור בשיכפול המקומי (`agent/lib/localclone/lcsnap.sh`). המוח מחליט; הסוכן מבצע.

הכיווץ החלקי של המקור נעשה על עותק (snapshot) שיושב בזיכרון של המחשב. שני מספרים קבעו עד כה כמה ממנו, והם ישבו כקבועים בסוכן
(`LC_SNAP_RESERVE_MB`, `LC_SNAP_FIT_MB` ב-`lcsnap.sh`). עכשיו הם **פסק של המוח**, והשרת מוסר אותם בתשובת ה-hello (`lc_snap`); הסוכן קורא אותם
מהתשובה האחרונה ומבצע.

| מגבלה | ערך | מה היא קובעת | מקור הערך |
|---|---|---|---|
| ``reserve_mb`` | 1024 | כמה מ-`MemAvailable` נשמר להעתקה עצמה (חוצצי `fanout` ו-`partclone`); השאר מתחלק בין מחיצות התוכנית | `lcsnap.sh`, הכרעת נדב 07/11 (#2354): "1GiB להעתקה עצמה" |
| ``fit_mb`` | 1024 | כמה קרוב למאגר עוצר הכיווץ החלקי; כל חצייה היא מעבר אחד על ה-MFT (`ntfsresize -n`) | `lcsnap.sh` (#2354): ערך התחלה, לא נמדד |

**מה שלא עבר: מסך הסירוב** (`LC_SNAP_WHY`, `LC_ERROR` ב-`lcplan.sh`). הוא מציג למפעיל טקסט בעברית ולכן צריך מוקאפ מאושר לפני שינוי; כאן שום דבר
ממה שהמפעיל רואה לא השתנה, והערכים זהים לאלה של הסוכן.

**אין החלטה = הערכים של היום.** שרת ישן, כלל שנפל או ערך שאינו מספר שלם בין 1 ל-65536: הסוכן נשאר עם מה שטען (1024 / 1024, או מה שהסביבה קבעה).
**הערכים לא השתנו**, ולכן ההתנהגות כמו לפני #3672. הכלל אינו מקבל כרגע קלט משתנה מלבד התפקיד; מגבלה שתלויה בגודל ה-RAM או בגודל הדיסק תבוא
אחרי שיהיה לה מספר מדוד (עיקרון 5ב).

**נרשם ב-`brain_decisions`** (כלל ``K-SNAP``, נקודה L2, פעולה ``SNAP_LIMITS``, פסק ``SET``, ישות `machine`) פעם אחת למכונה בתהליך הזה, ושוב רק כשהערכים
משתנים; ``off`` מחליט ואינו רושם. hello בקריאה בלבד (`read_only`) אינו רושם דבר.
"""

from __future__ import annotations

import logging
import threading

log = logging.getLogger("imagesrv.brain")

RULE, POINT, ACTION = "K-SNAP", "L2", "SNAP_LIMITS"
SET, UNDECIDED = "SET", "UNDECIDED"
OFF = "off"
MAX_KEPT = 1024
#: התפקידים שמריצים שיכפול מקומי או קליטה עם כיווץ (`lcsnap.sh`)
ROLES = ("cloner", "build")

#: L2, T-SNAP-RESERVE. היה `LC_SNAP_RESERVE_MB` ב-`lcsnap.sh`.
RESERVE_MB = 1024
#: L2, T-SNAP-FIT. היה `LC_SNAP_FIT_MB` ב-`lcsnap.sh`.
FIT_MB = 1024


def judge(role: object) -> dict[str, int] | None:
    """טהור. המגבלות של תפקיד שמכווץ מקור בזיכרון; ``None`` לכל תפקיד אחר."""
    if role not in ROLES:
        return None
    return {"fit_mb": FIT_MB, "reserve_mb": RESERVE_MB}


_lock = threading.Lock()
_last: dict[str, dict[str, int]] = {}           # MAC -> מה נרשם לו בתהליך הזה
_failed: set[str] = set()


def forget() -> None:
    """לבדיקות: הזיכרון של התהליך."""
    with _lock:
        _last.clear(); _failed.clear()


def _record(conn, mac: str, verdict: str, reason: str, evidence: tuple[str, ...]) -> None:
    from server.brain import memory, veto       # noqa: PLC0415 -- כמו שאר כללי ה-hello: נטען כשצריך
    mode = veto.mode(conn)
    if mode != OFF:
        memory.record(conn, mode=mode, rule=RULE, point=POINT, action=ACTION, verdict=verdict, reason=f"{mac}: {reason}",
                      evidence=evidence, entity=("machine", mac), outcome="לא בוצע דבר" if verdict == UNDECIDED else None)


def decide(conn, mac: str, role: object, *, record: bool = True) -> dict[str, int] | None:
    """``lc_snap`` של התשובה, או ``None`` (תפקיד אחר, או שהכלל נפל: אין שדה, והסוכן נשאר עם מה שיש לו). לעולם אינו זורק."""
    try:
        limits = judge(role)
        if limits is None:
            return None
    except Exception as exc:                    # noqa: BLE001 -- אין החלטה, אין שדה
        log.exception("brain: the snapshot limits of %s were not decided", mac)
        if record:
            _note(conn, mac, None, f"הכלל נפל ({type(exc).__name__}): אין החלטה, והסוכן נשאר עם הערכים שיש לו")
        return None
    if record:
        _note(conn, mac, limits, "מגבלות הזיכרון של כיווץ המקור בשיכפול המקומי: כמה נשמר להעתקה, וכמה קרוב למאגר עוצר הכיווץ")
    return limits


def _note(conn, mac: str, limits: dict[str, int] | None, reason: str) -> None:
    """שורה אחת למכונה בתהליך, ושוב כשהערכים משתנים. כשל הרישום הוא שורת לוג."""
    try:
        with _lock:
            if limits is None:
                if mac in _failed:
                    return
                if len(_failed) >= MAX_KEPT:
                    _failed.clear()
                _failed.add(mac)
            else:
                if _last.get(mac) == limits:
                    return
                if len(_last) >= MAX_KEPT and mac not in _last:
                    _last.pop(next(iter(_last)), None)
                _last[mac] = dict(limits)
        if limits is None:
            _record(conn, mac, UNDECIDED, reason, ())
        else:
            _record(conn, mac, SET, reason, tuple(f"{k}={v}" for k, v in limits.items()))
    except Exception:                           # noqa: BLE001 -- הרישום אינו מפיל hello
        log.exception("brain: the snapshot limits of %s were not recorded", mac)
