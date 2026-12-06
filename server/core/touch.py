"""נקודת מגע שנמדדה: שורה אחת ביומן השרת, עם הערך (מפת המגע, #3118).

"נמדד" כאן הוא ערך שנרשם **במקום שאפשר לקרוא בו** -- משך, בתים, מונה או קוד
יציאה -- ולא קוד יציאה לבדו. הפורמט אחד לכולם, כדי ש-grep על ``touch `` יראה
את כל מה שהשרת נגע בו:

    touch <מה>: ms=<משך> [rc=<קוד>] [מפתח=ערך ...]

* משך שלא נמדד נרשם ``ms=unknown``, ולא 0 (עיקרון 5: "לא נמדד" אינו "מיידי").
* ללא סודות: מי שקורא כאן שולח שם של כלי ומספרים, לא שורת פקודה.

**הלוגר ``imagesrv.touch`` אינו מקבל handler ואינו קובע רמה** (#3157): ``serverlog.configure``
מגדיר את ה-root ל-INFO עם handler אחד ל-stderr (שהיחידה שולחת ל-journal), ו-handler פרטי כאן
היה כותב כל שורה פעמיים (``tests/test_serverlog_3157.py``). השורות כאן הן INFO, ולכן הן
מגיעות ליומן ה-journal ולא ליומן הקונסולה.
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator

log = logging.getLogger("imagesrv.touch")


def _one_line(value: object) -> str:
    """ערך מבקשה (MAC, נתיב) לא פותח שורת לוג חדשה (CodeQL py/log-injection)."""
    return str(value).replace("\r", "\\r").replace("\n", "\\n")


def _fields(fields: dict[str, object]) -> str:
    return "".join(f" {key}={_one_line(value)}" for key, value in fields.items() if value is not None)


def elapsed_ms(started: float | None) -> int | str:
    """מילישניות מאז ``started`` (``time.monotonic()``), או ``"unknown"``."""
    if started is None:
        return "unknown"
    return max(0, int((time.monotonic() - started) * 1000))


def note(what: str, started: float | None, /, **fields: object) -> None:
    """שורה אחת: ``touch <what>: ms=<n> k=v ...``. שדה ``None`` לא נרשם. שני הפרמטרים הראשונים
    ממקום בלבד, כדי ששדה בשם ``what`` (``touch cleanup``) לא יתנגש בהם."""
    log.info("touch %s: ms=%s%s", _one_line(what), elapsed_ms(started), _fields(fields))


@contextmanager
def timed(what: str, /, **fields: object) -> Iterator[dict[str, object]]:
    """מודד גוש קוד. מי שבתוכו יכול להוסיף ערכים (``seen["bytes"] = n``). חריגה
    נרשמת כ-``failed=<סוג החריגה>`` ממשיכה החוצה: המדידה אינה בולעת כלום."""
    extra: dict[str, object] = {}
    started = time.monotonic()
    try:
        yield extra
    except BaseException as exc:
        note(what, started, failed=type(exc).__name__, **fields, **extra)
        raise
    note(what, started, **fields, **extra)


class Meter:
    """מדידה של נתיב חם (נקרא כל כמה שניות): במקום שורה לכל קריאה, שורה אחת לכל ``every_s``
    שנקראה על ידי הקריאה **הבאה** שאחרי החלון -- בלי טיימר ובלי תהליכון. השורה מסכמת את
    הקריאות מאז הקודמת:

        touch <מה>: calls=<n> failed=<n> ms_total=<n> ms_max=<n> window_s=<n> [bytes=<n> open_max=<n>]

    ``bytes`` ו-``open_max`` נרשמים רק למי שמסר אותם (#3126, A-NET-09: הגשת קבצים ב-HTTP): סך הבייטים שנשלחו בחלון,
    והמספר הגבוה ביותר של הורדות פתוחות באותו רגע. מי שלא מסר -- הפורמט כמו שהיה.

    קריאה שנכשלה נספרת ב-``failed`` ואינה נבלעת: מי שקורא עדיין מחליט מה לעשות, וה-Meter
    רק מוסיף את המספר."""

    def __init__(self, what: str, every_s: float = 60.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.what, self.every_s, self._clock = what, every_s, clock
        self._lock = threading.Lock()
        self._since = clock()
        self._reset()

    def _reset(self) -> None:
        self._calls = self._failed = 0
        self._total = self._max = 0.0
        self._bytes: int | None = None        # None = אף קריאה בחלון לא מסרה בייטים: השדה אינו נרשם, ולא 0
        self._open_max: int | None = None

    def add(self, started: float, failed: bool = False, *, nbytes: int | None = None,
            open_now: int | None = None) -> None:
        """``started`` הוא ``clock()`` של תחילת הקריאה. ``nbytes``: כמה בייטים הקריאה שלחה; ``open_now``: כמה
        קריאות פתוחות באותו רגע (כולל זו)."""
        now = self._clock()
        ms = max(0.0, (now - started) * 1000)
        with self._lock:
            self._calls += 1
            self._failed += 1 if failed else 0
            self._total += ms
            self._max = max(self._max, ms)
            if nbytes is not None:
                self._bytes = (self._bytes or 0) + nbytes
            if open_now is not None:
                self._open_max = max(self._open_max or 0, open_now)
            window = now - self._since
            if window < self.every_s:
                return
            line = (self._calls, self._failed, int(self._total), int(self._max), int(window))
            extra = "".join(f" {key}={value}" for key, value in (("bytes", self._bytes), ("open_max", self._open_max))
                            if value is not None)
            self._reset()
            self._since = now
        log.info("touch %s: calls=%d failed=%d ms_total=%d ms_max=%d window_s=%d%s", self.what, *line, extra)
