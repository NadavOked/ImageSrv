"""#3674 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3674`` מאושר): מסך הכשל (A38) כשאלה בלי שעון בערוץ האחיד.

מחשב שנעצר על מסך כשל (``ui_error_hold``: "הסבב נכשל", "הדיסק דולג") **נשאר דלוק עד שאדם בא** -- הכרעת נדב 16/11, והיא לא
משתנה כאן. מה שנוסף: הקונסולה רואה שהמחשב ממתין, וגם מי שאינו ליד המסך יכול להחליט -- לאתחל, לאתחל ל-Windows או לכבות --
באותו ערוץ שבו המוח שואל על כל דבר אחר, והבחירה נרשמת (מי, מתי).

**המסך הנייטיבי של הכשל אינו משתנה** (מוקאפ מאושר 17/10 ו-24/10): כפתורי המסך ממשיכים לעבוד כמו שהיו, ושאלה בערוץ נסגרת
כשהמחשב עוזב את המסך הזה. **הערוץ אינו מצייר אותו מחדש.**

**איך השרת יודע:** ה-hello של מחשב שממתין לאדם נושא ``prompt`` (#906), ומסך הכשל כותב ``FAILED: <ההודעה>``. hello כזה פותח
שאלה אחת לכל "אירוע כשל"; hello בלי ההודעה הזו סוגר את האירוע (השאלה נמשכת, ``CANCELLED``: "המחשב עזב את מסך הכשל").

**בלי שעון** (ממתין לאדם): ``ttl_s = None``. אין פקיעה, ולכן אין "פקעה" בהיסטוריה של השאלה הזו; בלי תשובה לא קורה דבר
-- ברירת המחדל היא "להשאיר דלוק על מסך הכשל", מה שהמחשב עושה גם בלי השאלה. **"ניסיון חוזר" ו"אתחול" הם אפשרות אחת**
(בקוד הסוכן היום: ``retry|reboot) sync; reboot -f``).

**התשובה מיושמת בערוץ הכוח הקיים** (``room_console.request_power``, נמסר בתשובת ה-hello הבא ומתבצע ב-``power_check``), לא
בערוץ חדש. ``keep`` אינו עושה דבר. **אף פונקציה כאן אינה זורקת אל ה-hello**; ``carry_out`` זורק.
"""

from __future__ import annotations

import logging

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing
from server.rounds import room_console

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (A38 במיפוי של #3653).
POINT = "A38"
#: מה ש-``ui_error_hold`` כותב בתחילת ה-prompt של ה-hello (``agent/lib/gui/ui.sh``).
PREFIX = "FAILED:"
#: איפה נרשם שנשאל על אירוע הכשל הנוכחי של המכונה (מזהה השאלה). נמחק כשהמכונה עוזבת את המסך.
EPISODE = "failask.episode."
_DETAIL_MAX = 160

OPTIONS = (
    ask.Option("keep", "להשאיר דלוק על מסך הכשל", outcome_he="המחשב נשאר דלוק ואיש לא מפעיל אותו לבד"),
    ask.Option("reboot", "לאתחל את המחשב", outcome_he="המחשב יאותחל"),
    ask.Option("windows", "לאתחל ל-Windows", outcome_he="המחשב יאותחל לדיסק המקומי"),
    ask.Option("poweroff", "לכבות את המחשב", outcome_he="המחשב יכבה"),
)
#: איזו אפשרות מבצעת איזו בקשת כוח (``keep`` = שום בקשה).
POWER = {"reboot": room_console.REBOOT, "windows": room_console.WINDOWS, "poweroff": room_console.POWEROFF}


def failing(prompt: str | None) -> bool:
    return isinstance(prompt, str) and prompt.lstrip().startswith(PREFIX)


def _episode(conn, mac: str) -> int | None:
    raw = get_setting(conn, EPISODE + mac)
    return int(raw) if raw and raw.isdigit() else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, prompt: str | None) -> None:
    """hello של מכונה רשומה: על מסך כשל -- שאלה אחת לאירוע; אחרת האירוע נסגר. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        if not failing(prompt):
            if seen is not None:                       # עזבה את מסך הכשל: השאלה (אם עוד פתוחה) נמשכת
                ask.cancel(conn, seen, "המחשב עזב את מסך הכשל")
                _forget(conn, mac)
            return
        if seen is not None:                           # כבר נשאלנו על האירוע הזה (גם אם נענתה: לא שואלים שוב על אותו מסך)
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        what = (prompt or "").lstrip()[len(PREFIX):].strip()[:_DETAIL_MAX]
        spec = ask.Spec(POINT, "השיכפול נכשל והמחשב ממתין לאדם", OPTIONS, "keep", None, who=(ask.ADMIN,))
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode,
                              detail_he=f"{name} נשאר דלוק על מסך הכשל, וכל פעולה כאן זהה לכפתור באותו מסך."
                                        + (f" ההודעה במסך: {what}" if what else ""))
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, str(ask_id))
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the failure-screen question of %s was not handled", mac)


def carry_out(conn, done: dict) -> str | None:
    """תשובה שנקלטה בערוץ מיושמת על המכונה: בקשת כוח שנמסרת ב-hello הבא. ``keep`` = ``None`` (אין מה לעשות). **זורק** אם
    הבקשה לא נרשמה: ההכרעה נרשמה, וההודעה למפעיל אומרת שהיא לא יושמה."""
    action = POWER.get(done["answer"])
    if action is None or done["state"] != ask.ANSWERED or not done["entity"]:
        return None
    mac = done["entity"]["key"]
    if action == room_console.WINDOWS:
        room_console.request_windows(conn, mac, done["answered_by"])
    else:
        room_console.request_power(conn, [mac], action, done["answered_by"])
    return action
