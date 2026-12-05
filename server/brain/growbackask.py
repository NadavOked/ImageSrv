"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 4): החזרת מחיצה שכווצה בקליטה (A39, ``growback``) בערוץ האחיד.

קליטה שכווצה את המקור ונקטעה לפני שהמחיצה חזרה (#926): באתחול הבא של מחשב הבנייה הוא שואל (``shrink_restore_ask``, בגואי) "להחזיר לגודלה במקור /
להשאיר כמו שהיא". **זה נשאר:** ברירת המחדל הבטוחה היא "להשאיר" -- שום דבר לא נכתב על דיסק בלי אדם שאמר כן (עיקרון 1), וווינדוס עולה גם בלי
ההחזרה. "להחזיר" אינה הרסנית במוקאפ המאושר (הכפתור כחול): היא מחזירה מחיצה לגודל שהיה לה.

מה נוסף: אותה שאלה גם ב"שאלות המוח" בקונסולה, עם טבלת "מה כווץ" (מחיצה / עכשיו / גודלה במקור), **ותשובה אחת סוגרת את שני המקומות**. הסוכן שואל
בתוך ``attended`` (``shrinkoffer.sh``, hello עם ``prompt = SHRINKBACK: <דיסק>|<שניות>|<מחיצה>:<MiB עכשיו>:<MiB במקור>,... -- <טקסט למפעיל>``);
תשובה מהקונסולה מגיעה לסוכן ב-hello (``asks``) והוא מבצע אותה כאילו נלחצה במסך; תשובה במסך נשלחת לשרת. המסך הנייטיבי (``growback``) לא משתנה.

**ההודעה חייבת להסתיים ב-" -- "** (ה-hello מקצץ ל-200 תווים: שורה שנקטעה אינה שורה). בלי המפריד, עם שורה שאינה גדלה, או עם יותר מ-``MAX_ROWS``
שורות -- אין שאלה בערוץ והמסך שואל לבדו. **אף פונקציה כאן אינה זורקת אל ה-hello.**
"""

from __future__ import annotations

import logging
import re

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (A39 במיפוי של #3653; ``SHRINK-ASK`` -- כיווץ בקליטה -- אינו בפרוסה הזו).
POINT = "SHRINK-BACK"
#: מה ש-``shrink_offer_disk`` כותב בתחילת ה-prompt של ה-hello.
PREFIX = "SHRINKBACK:"
EPISODE = "growbackask.episode."
MAX_ROWS = 8
MIB = 1048576
_DISK = re.compile(r"[a-z][a-z0-9]{0,15}")

OPTIONS_ONE = (
    ask.Option("leave", "להשאיר כמו שהיא", outcome_he="שום דבר לא נכתב על הדיסק"),
    ask.Option("restore", "להחזיר לגודלה במקור", outcome_he="המחיצה תוחזר לגודלה במקור"),
)
OPTIONS_MANY = (
    ask.Option("leave", "להשאיר כמו שהן", outcome_he="שום דבר לא נכתב על הדיסק"),
    ask.Option("restore", "להחזיר לגודלן במקור", outcome_he="המחיצות יוחזרו לגודלן במקור"),
)


def parse(prompt: str | None) -> dict | None:
    """``SHRINKBACK: <דיסק>|<שניות>|<מחיצה>:<MiB>:<MiB>,...`` + ``" -- "`` -> שדות, או ``None`` (לא השאלה הזו, צורה לא מוכרת, או הודעה שנקטעה)."""
    if not isinstance(prompt, str) or not prompt.lstrip().startswith(PREFIX):
        return None
    body, sep, _ = prompt.lstrip()[len(PREFIX):].partition(" -- ")
    if not sep:                                          # נקטעה: אין שאלה בחצי
        return None
    parts = body.strip().split("|")
    if len(parts) != 3 or not _DISK.fullmatch(parts[0]) or not parts[1].isdigit() or not parts[2]:
        return None
    rows = []
    for item in parts[2].split(","):
        cols = item.split(":")
        if len(cols) != 3 or not all(c.isdigit() for c in cols):
            return None
        idx, now, orig = (int(c) for c in cols)
        if idx < 1 or now < 1 or orig <= now:            # מחיצה שאינה קטנה מגודלה אינה בהחזרה (כמו ``gui_ask_choice growback``)
            return None
        rows.append((idx, now * MIB, orig * MIB))
    if not 1 <= len(rows) <= MAX_ROWS:
        return None
    return {"disk": parts[0], "secs": min(max(int(parts[1]), ask.MIN_TTL_S), ask.MAX_TTL_S), "rows": rows, "key": f"{parts[0]}|{parts[2]}"}


def _size(nbytes: int) -> str:
    return f"{round(nbytes / 1e9)} GB" if nbytes >= 1e9 else f"{max(round(nbytes / 1e6), 1)} MB"


def _rows(found: dict) -> ask.Rows:
    shown = found["rows"][:ask.MAX_ROW_LINES]
    lines = tuple((ask.Cell(str(i), style="mono"), ask.Cell(_size(n), style="ltr"), ask.Cell(_size(o), style="ltr", arrow=True))
                  for i, n, o in shown)
    more = f"ועוד {len(found['rows']) - len(shown)} מחיצות" if len(found["rows"]) > len(shown) else ""
    return ask.Rows("מה כווץ", ("מחיצה", "עכשיו", "גודלה במקור"), lines, more_he=more)


def _episode(conn, mac: str) -> tuple[int, str] | None:
    raw = get_setting(conn, EPISODE + mac)
    head, _, key = (raw or "").partition("|")
    return (int(head), key) if head.isdigit() and key else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, prompt: str | None) -> None:
    """hello של מכונה רשומה: ``SHRINKBACK:`` פותח שאלה אחת לכל דיסק מכווץ; hello אחר סוגר את האירוע. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        found = parse(prompt)
        key = found["key"] if found else None
        if seen is not None and seen[1] == key:
            return                                     # אותו דיסק, עוד פעימה
        if seen is not None:                           # נענתה / הסוכן עבר הלאה / דיסק אחר: אם עוד פתוחה -- נמשכת
            ask.cancel(conn, seen[0], "המחשב כבר לא שואל על החזרת המחיצה")
            _forget(conn, mac)
        if found is None:
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        many = len(found["rows"]) > 1
        listed = ", ".join(str(r[0]) for r in found["rows"])
        spec = ask.Spec(POINT, f"מחיצות {listed} כווצו בקליטה ולא הוחזרו לגודלן" if many else f"מחיצה {listed} כווצה בקליטה ולא הוחזרה לגודלה",
                        OPTIONS_MANY if many else OPTIONS_ONE, "leave", found["secs"], who=(ask.ADMIN, ask.MACHINE))
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode, rows=_rows(found),
                              detail_he=f"{name} · דיסק {found['disk']}. הקליטה שכווצה נקטעה לפני שהמחיצה חזרה. "
                                        "בלי החזרה ווינדוס עולה, אבל המקום שהתפנה נשאר מחוץ למחיצה.")
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, f"{ask_id}|{key}")
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the grow-back question of %s was not handled", mac)
