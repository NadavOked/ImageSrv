"""מחיקת אזור עבודה, ושורת יומן כשהוא נשאר (עיקרון 5; מפת המגע A-DSK-17/18/22/23).

``shutil.rmtree(..., ignore_errors=True)`` לבדו הופך "לא הצלחנו למחוק" ל"נמחק":
מה שנשאר (staging של קליטה, ``disk.raw`` של עדכון VM) כבר אינו אימג', אבל
הוא תופס מקום בדיסק הספרייה, שמשותף לסבבים, עד שמישהו יידע עליו. זו
אותה צורה של ``archive._clear``, במקום אחד לכל האתרים.

"נמחק" נקבע בקריאה חוזרת (``os.path.lexists``), לא בהיעדר חריגה.

**מפת המגע (A-DSK-17/18/22/23, #3118):** כל מחיקה נמדדת -- כמה בייטים וכמה קבצים
היו שם לפני, וכמה זמן נמשכה -- ונרשמת בשורת ``touch cleanup`` אחת. "כמה היה"
נקרא **לפני** המחיקה, כי אחריה אין מה לקרוא; מה שלא נקרא נרשם ``unknown``.
"""

from __future__ import annotations

import logging
import os
import shutil
import time
from pathlib import Path

from server.core import touch
from server.core.logtext import one_line

log = logging.getLogger("imagesrv.cleanup")


def _size_before(path: str | Path) -> tuple[int | str, int | str]:
    """(בייטים, קבצים) של מה שעומד להימחק. מה שלא נקרא -- ``"unknown"``, לא 0."""
    if not os.path.lexists(path):
        return 0, 0                                   # כבר איננו: זו ראיה, לא "לא נקרא"
    try:
        if os.path.islink(path) or os.path.isfile(path):
            return os.lstat(path).st_size, 1
        total = files = 0
        for top, _dirs, names in os.walk(path, onerror=_raise):
            for name in names:
                total += os.lstat(os.path.join(top, name)).st_size
                files += 1
        return total, files
    except OSError:
        return "unknown", "unknown"


def _raise(exc: OSError) -> None:
    raise exc


size_before = _size_before   # #3125 (A-DSK-25): the image delete reads the same numbers before it removes


def remove_tree(path: str | Path, what: str) -> bool:
    """מוחק את ``path`` ואינו זורק. True = הנתיב איננו (נקרא בחזרה). False =
    משהו נשאר, ושורת warning אומרת מה, איפה ולמה."""
    errors: list[str] = []
    started = time.monotonic()
    size, files = _size_before(path)

    def _note(_func, failed, exc: BaseException) -> None:
        if not isinstance(exc, FileNotFoundError):   # נמחק בינתיים = מה שרצינו
            errors.append(f"{failed}: {exc}")

    shutil.rmtree(path, onexc=_note)
    gone = not os.path.lexists(path)
    touch.note("cleanup", started, bytes=size, files=files, removed=str(gone).lower(), what=what)
    if gone:
        return True
    log.warning("%s left behind at %s: %s", one_line(what), one_line(path),
                one_line("; ".join(errors[:3]) or "no error was reported"))
    return False
