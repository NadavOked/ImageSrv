"""#3667 (S38): WoL שלא מתעורר -- הספים הם של המוח; השרת מבצע ומציג.

עד #3667 שני הספים ישבו ב-`server/learn/wol.py` ו-`wol_sweep.py` והחליטו שם: שליחה חוזרת מוקדמת אחרי `EARLY_FACTOR` x
הזמן הטיפוסי, והתראה אחרי `FAIL_STREAK` הערות ברצף בלי תשובה. עכשיו ההחלטה היא כאן (`resend_due`, `no_wake`), והשרת שואל
ומבצע. כל פעולה שבוצעה נרשמת ב-`brain_decisions` (כלל ``LR14``) **בצל**: ``outcome`` = "הקוד הקיים ביצע". המתג
`brain_veto_mode` = ``off`` מכבה רק את הרישום; ההחלטה עצמה, והפעולה, זהות בכל מצב (אין כאן אכיפה חדשה).
`learn/wol.py` ממשיך לייצא את אותם שמות (`EARLY_FACTOR`, `FAIL_STREAK`) לתצוגה ולבדיקות, והערכים נקראים מכאן.
"""

from __future__ import annotations

import logging

from server.brain import memory, veto

log = logging.getLogger("imagesrv.brain")

RULE = "LR14"
RESEND, NO_WAKE = "WOL_RESEND", "WOL_NO_WAKE"
#: פי כמה מהזמן הטיפוסי של המכונה מחכים לפני שליחה חוזרת מוקדמת. ההגדרה ב-#1847.
EARLY_FACTOR = 2
#: כמה הערות אחרונות בלי תשובה ברצף = התראה. אחת יכולה להיות חבילה שנבלעה (#1721), שתיים -- מכונה שכובתה מהחשמל.
FAIL_STREAK = 3


def resend_due(typical_s: float | None, age_s: float) -> bool:
    """הערה פתוחה בגיל ``age_s`` צריכה שליחה חוזרת. בלי זמן טיפוסי (פחות מ-`MIN_SAMPLES` הצלחות) -- לא ידוע, לא "כן"."""
    return typical_s is not None and age_s >= EARLY_FACTOR * typical_s


def no_wake(streak: int) -> bool:
    return streak >= FAIL_STREAK


def _note(conn, mac: str, action: str, verdict: str, reason: str, evidence: list) -> int | None:
    mode = veto.mode(conn)
    if mode == "off":
        return None
    return memory.record(conn, mode=mode, rule=RULE, action=action, verdict=verdict, reason=f"{reason}. {veto.SHADOW_DONE_HE}",
                         evidence=evidence, entity=("machine", mac), outcome=veto.SHADOW_DONE_HE)


def note_resend(conn, mac: str, age_s: float, typical_s: float, failed: str | None) -> int | None:
    """שורת צל: השרת שלח שוב מוקדם (או ניסה ונכשל, ``failed``)."""
    try:
        return _note(conn, mac, RESEND, "FAILED" if failed else "RESEND",
                     f"שליחה חוזרת אחרי {int(age_s)} ש', פי {EARLY_FACTOR} מהטיפוסי ({int(typical_s)} ש')",
                     [f"age_s={int(age_s)}", f"typical_s={int(typical_s)}", f"factor={EARLY_FACTOR}"] + ([f"failed={failed}"] if failed else []))
    except Exception:                          # noqa: BLE001 -- המוח אינו מפיל את שעון החדר
        log.exception("brain: the WoL resend of %s was not recorded", mac)
        return None


def note_no_wake(conn, mac: str, streak: int) -> int | None:
    """שורת צל: השרת התריע על רצף של ``streak`` הערות בלי תשובה."""
    try:
        return _note(conn, mac, NO_WAKE, "ALERT", f"{streak} הערות אחרונות בלי תשובה (סף {FAIL_STREAK})",
                     [f"streak={streak}", f"threshold={FAIL_STREAK}"])
    except Exception:                          # noqa: BLE001
        log.exception("brain: the WoL no-wake alert of %s was not recorded", mac)
        return None
