"""#2232 (פרוסה 1): בדיקת זיכרון (memtest86+) באתחול הבא של מכונה רשומה -- **פעם אחת**, בלי כפתור עדיין.

הכרעת נדב 01/12: להחזיר את memtest; השרת מזהה לבד אם המחשב UEFI או BIOS. ההכרעה בקוד: **GRUB מזהה** (`$grub_platform`), כי השרת אינו יודע
איזו קושחה בקשת התפריט באה ממנה ואינו צריך לנחש; קובץ התפריט מכיל את שני המסלולים (`boot/grub_menu._entry_memtest`).

* **הבקשה** היא שורה ב-`settings` (`memtest_next:<mac>`, זמן הבקשה). אין טבלה חדשה.
* **פעם אחת:** `offer` מוריד את השורה **לפני** שהוא נותן את הדגל, ונותן אותו רק אם ההורדה נקראה בחזרה. הדגל שניתן בלי שהשורה ירדה היה
  memtest בכל אתחול, לצמיתות -- ולכן ספק = בלי דגל (עיקרון 5).
* **הבקשה פוקעת** אחרי שעה (`TTL_S`): בקשה שלא נאספה לא תפתיע מכונה שתעלה ביום אחר.
* **עבודה קודמת:** מכונה שיש לה משימה או סבב עובר עולה לסוכן, והבקשה נשארת עד שתתפנה.
* **הבינארי הוא ראיה חיובית:** `memtest.efi` ו-`memtest.bin` בתיקיית האתחול **ו**-`memtest.sha256` (פורמט `sha256sum`) שהם תואמים לו.
  חסר, שונה או לא נקרא = אין דגל, והבקשה יורדת עם שורת יומן. כך שרת בלי memtest לעולם אינו מפנה מכונה לקובץ שאינו שם (404 = מכונה שלא עולה).

עוד לא כאן: הכפתור והביטול בכרטיס המכונה (מוקאף 01/12), האריזה (`memtest.sha256` נכתב בבניית ה-payload), והשורה "בדיקת זיכרון אחרונה".
"""

from __future__ import annotations

import hashlib
import logging
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from boot.grub_menu import MEMTEST_FLAG, _is_actionable_task, _is_joinable_session, normalize_mac
from server.db import get_setting, now_iso, set_setting, set_settings, SqlConnection
from server.core.logtext import one_line   # CodeQL py/log-injection: a request MAC opens no new log line

log = logging.getLogger("imagesrv.memtest")

PREFIX = "memtest_next:"
#: שעה: מספיק כדי שמכונה תאותחל, לא מספיק כדי להפתיע מחר.
TTL_S = 3600
FILES = ("memtest.efi", "memtest.bin")
SUMS = "memtest.sha256"
_SUM_LINE = re.compile(r"^([0-9a-f]{64}) [ *]([A-Za-z0-9._-]+)$")


def _key(mac: str) -> str | None:
    canonical = normalize_mac(mac)
    return None if canonical is None else PREFIX + canonical


def unavailable(boot_dir: str | Path | None) -> str | None:
    """None = שני הקבצים שם ותואמים ל-`memtest.sha256`. אחרת הסיבה, באנגלית ליומן."""
    if boot_dir is None:
        return "no boot directory"
    root = Path(boot_dir)
    try:
        sums = {}
        for line in (root / SUMS).read_text(encoding="ascii").splitlines():
            if line.strip():
                match = _SUM_LINE.match(line.strip())
                if match is None:
                    return f"{SUMS} has a line that is not sha256sum format"
                sums[match.group(2)] = match.group(1)
        for name in FILES:
            if name not in sums:
                return f"{SUMS} does not list {name}"
            if hashlib.sha256((root / name).read_bytes()).hexdigest() != sums[name]:
                return f"sha256 of {name} does not match {SUMS}"
    except (OSError, UnicodeDecodeError) as exc:
        return f"could not read the memtest files: {exc}"
    return None


def arm(conn: SqlConnection, mac: str, now: str | None = None) -> str | None:
    """מבקש בדיקת זיכרון באתחול הבא. None = נרשם **ונקרא בחזרה**; אחרת הסיבה, בעברית."""
    key = _key(mac)
    if key is None:
        return "כתובת MAC לא תקינה"
    stamp = now or now_iso()
    try:
        set_setting(conn, key, stamp)
        if get_setting(conn, key) != stamp:
            return "הבקשה לא נקראה בחזרה"
    except sqlite3.Error:
        log.exception("memtest request for %s was not written", one_line(mac))
        return "הבקשה לא נשמרה"
    return None


def cancel(conn: SqlConnection, mac: str) -> bool:
    """מבטל בקשה. True = הייתה בקשה והיא ירדה (נקרא בחזרה)."""
    key = _key(mac)
    if key is None:
        return False
    try:
        existed = get_setting(conn, key) is not None
        set_settings(conn, {}, remove=(key,))
        return existed and get_setting(conn, key) is None
    except sqlite3.Error:
        log.exception("memtest request for %s was not removed", one_line(mac))
        return False


def armed(conn: SqlConnection, mac: str, now: str | None = None) -> bool:
    key = _key(mac)
    if key is None:
        return False
    try:
        stamp = get_setting(conn, key)
    except sqlite3.Error:
        return False
    if stamp is None:
        return False
    try:
        cutoff = datetime.fromisoformat(now or now_iso()) - timedelta(seconds=TTL_S)
        return datetime.fromisoformat(stamp) >= cutoff
    except ValueError:
        return False


def pending(conn: SqlConnection, now: str | None = None) -> dict[str, str] | None:
    """כל הבקשות שעוד לא פגו: {MAC: זמן הבקשה}, בקריאה אחת. `None` = לא נקרא (עיקרון 5): הקונסולה לא מציירת "אין בקשה" על קריאה שנכשלה."""
    try:
        rows = conn.execute("SELECT key, value FROM settings WHERE key LIKE ?", (PREFIX + "%",)).fetchall()
        cutoff = datetime.fromisoformat(now or now_iso()) - timedelta(seconds=TTL_S)
        out = {}
        for row in rows:
            try:
                if datetime.fromisoformat(row["value"]) >= cutoff:
                    out[row["key"][len(PREFIX):]] = row["value"]
            except ValueError:
                continue                       # בקשה שהזמן שלה אינו קריא אינה בקשה שתיענה: `armed` אומר לה False
        return out
    except sqlite3.Error:
        log.exception("memtest requests were not read")
        return None


def offer(conn: SqlConnection, mac: str, answer: dict, boot_dir: str | Path | None,
          now: str | None = None) -> dict:
    """תשובת תפריט של מכונה רשומה -> עם `MEMTEST_FLAG`, או כמו שהיא. הבקשה יורדת כשהדגל ניתן."""
    key = _key(mac)
    if key is None or answer.get("known") is not True:
        return answer
    try:
        if get_setting(conn, key) is None:
            return answer
    except sqlite3.Error:
        return answer
    if _is_actionable_task(answer.get("task")) or _is_joinable_session(answer.get("session")):
        return answer
    if not armed(conn, mac, now):
        cancel(conn, mac)
        log.info("memtest request for %s expired -- removed", mac)
        return answer
    reason = unavailable(boot_dir)
    if reason is not None:
        cancel(conn, mac)
        log.warning("memtest requested for %s but not served (%s) -- request removed", mac, reason)
        return answer
    if not cancel(conn, mac):
        log.error("memtest request for %s could not be removed -- not served, or it would repeat on every boot", mac)
        return answer
    log.info("memtest for %s: the next boot is the memory test (one time)", mac)
    return {**answer, MEMTEST_FLAG: True}


__all__ = ["FILES", "PREFIX", "SUMS", "TTL_S", "arm", "armed", "cancel", "offer", "pending", "unavailable"]
