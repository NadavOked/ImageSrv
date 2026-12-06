"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 5, B9): כיווץ המקור בקליטה בערוץ האחיד.

קליטה של דיסק שהאימג' שלו לא ייכנס ליעדים קטנים שואלת (``shrink_ask``, #928) שלוש שאלות בגואי של מחשב הבנייה: "לכווץ ולקלוט / לקלוט בלי
כיווץ / לבטל את הקליטה". **זה נשאר:** ברירת המחדל היא "לבטל את הקליטה" -- שום דבר לא מכווץ בלי אדם שאמר כן (עיקרון 1) -- ושלושת האפשרויות
**אינן הרסניות** (הכיווץ רץ על עותק בזיכרון והמקור לא נכתב, #1466; הכפתור כחול במוקאפ).

מה נוסף: אותה שאלה גם ב"שאלות המוח" בקונסולה, עם טבלת "מה יכווץ" (מחיצה / עכשיו / אחרי הכיווץ), **ותשובה אחת סוגרת את שני המקומות**. הסוכן שואל
בתוך ``attended`` (``shrinkplan.sh``, hello עם ``prompt = SHRINKASK: <דיסק>|<שניות>|<מחיצה>:<MiB עכשיו>:<MiB אחרי>,... -- <טקסט למפעיל>``); תשובה
מהקונסולה מגיעה ב-hello (``asks``) והגשר של הכיווץ (``shrinkgui.sh``) מבצע אותה כאילו נלחצה במסך; תשובה במסך נשלחת לשרת. המסך הנייטיבי לא משתנה.

שידור ישיר (``CAPTURE_SINK=discard``) שואל באותן מילים אחרות ואינו בפרוסה הזו. **ההודעה חייבת להסתיים ב-" -- "** (ה-hello מקצץ ל-200 תווים: שורה
שנקטעה אינה שורה); בלי המפריד, עם שורה שאינה מתכווצת, או עם יותר מ-``MAX_ROWS`` שורות -- אין שאלה בערוץ והמסך שואל לבדו.
**אף פונקציה כאן אינה זורקת אל ה-hello.**
"""

from __future__ import annotations

import logging
import re

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (B9 במיפוי של #3653).
POINT = "SHRINK-ASK"
#: מה ש-``shrink_ask_channel`` כותב בתחילת ה-prompt של ה-hello.
PREFIX = "SHRINKASK:"
EPISODE = "shrinkask.episode."
MAX_ROWS = 8
MIB = 1048576
_DISK = re.compile(r"[a-z][a-z0-9]{0,15}")

#: הסדר כמו במוקאפ: ברירת המחדל ראשונה. שלוש האפשרויות אינן הרסניות (המקור לא נכתב).
OPTIONS = (
    ask.Option("cancel", "לבטל את הקליטה", outcome_he="שום דבר לא יכווץ והקליטה תיעצר"),
    ask.Option("continue", "לכווץ ולקלוט", outcome_he="הכיווץ ייעשה בעותק בזיכרון והקליטה תימשך"),
    ask.Option("plain", "לקלוט בלי כיווץ", outcome_he="הקליטה תימשך בגודל המלא, בלי כיווץ"),
)


def parse(prompt: str | None) -> dict | None:
    """``SHRINKASK: <דיסק>|<שניות>|<מחיצה>:<MiB>:<MiB>,...`` + ``" -- "`` -> שדות, או ``None`` (לא השאלה הזו, צורה לא מוכרת, או הודעה שנקטעה)."""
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
        idx, now, after = (int(c) for c in cols)
        if idx < 1 or after < 1 or now <= after:         # מחיצה שאינה מתכווצת אינה בתוכנית (כמו ``gui_shrink_choice``)
            return None
        rows.append((idx, now * MIB, after * MIB))
    if not 1 <= len(rows) <= MAX_ROWS or len({r[0] for r in rows}) != len(rows):
        return None
    return {"disk": parts[0], "secs": min(max(int(parts[1]), ask.MIN_TTL_S), ask.MAX_TTL_S), "rows": rows, "key": f"{parts[0]}|{parts[2]}"}


def _size(nbytes: int) -> str:
    return f"{round(nbytes / 1e9)} GB" if nbytes >= 1e9 else f"{max(round(nbytes / 1e6), 1)} MB"


def _rows(found: dict) -> ask.Rows:
    shown = found["rows"][:ask.MAX_ROW_LINES]
    lines = tuple((ask.Cell(str(i), style="mono"), ask.Cell(_size(n), style="ltr"), ask.Cell(_size(a), style="ltr", arrow=True))
                  for i, n, a in shown)
    more = f"ועוד {len(found['rows']) - len(shown)} מחיצות" if len(found["rows"]) > len(shown) else ""
    return ask.Rows("מה יכווץ", ("מחיצה", "עכשיו", "אחרי הכיווץ"), lines, more_he=more)


def _episode(conn, mac: str) -> tuple[int, str] | None:
    raw = get_setting(conn, EPISODE + mac)
    head, _, key = (raw or "").partition("|")
    return (int(head), key) if head.isdigit() and key else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, prompt: str | None) -> None:
    """hello של מכונה רשומה: ``SHRINKASK:`` פותח שאלה אחת לכל קליטה; hello אחר סוגר את האירוע. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        found = parse(prompt)
        key = found["key"] if found else None
        if seen is not None and seen[1] == key:
            return                                     # אותה קליטה, עוד פעימה
        if seen is not None:                           # נענתה / הסוכן עבר הלאה / תוכנית אחרת: אם עוד פתוחה -- נמשכת
            ask.cancel(conn, seen[0], "המחשב כבר לא שואל על הכיווץ")
            _forget(conn, mac)
        if found is None:
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        many = len(found["rows"]) > 1
        spec = ask.Spec(POINT, "הקליטה תכווץ מחיצות במחשב הזה" if many else "הקליטה תכווץ מחיצה במחשב הזה",
                        OPTIONS, "cancel", found["secs"], who=(ask.ADMIN, ask.MACHINE))
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode, rows=_rows(found),
                              detail_he=f"{name} · דיסק {found['disk']}. הכיווץ נעשה על עותק בזיכרון, והמקור לא נכתב והמחשב עולה כרגיל. "
                                        "בלי כיווץ האימג' לא ייכנס לדיסקים קטנים מהמקור.")
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, f"{ask_id}|{key}")
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the shrink question of %s was not handled", mac)
