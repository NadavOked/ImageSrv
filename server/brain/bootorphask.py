"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 6, A40): רשומות Boot יתומות -- ערוץ האישור.

אחרי שחזור או שיכפול, ב-NVRAM של הלוח נשארות רשומות ``Boot####`` של הדיסק שהיה שם (#2231; ``bootorphans.sh``). הסוכן **מוצא** אותן (קריאה בלבד) ו**מוחק**
רק מספרים שקיבל, אבל עד עכשיו לא היה מי שמאשר: "מנגנון האישור (כרטיס המכונה, הקונסולה) ממתין למוקאפ". זה המנגנון.

**ההכרעה הטכנית (01/12), והיא שונה משאר הפרוסות של #3673:** השאלה **אינה חוסמת**. הסבב ופס הייצור נסגרים כרגיל; הסוכן לא ממתין לאדם ולא שולח ``prompt``
(שנועל גל שמחכה לאדם, ``prompt_hold``). במקום זה ה-hello נושא שדה ``boot_orphans`` ("מצאתי אלה") כל עוד הסוכן חי והרשומות עוד שם, והשאלה פתוחה בערוץ.
* ברירת המחדל היא **להשאיר** (שום דבר לא נמחק בלי אדם שאמר כן), ואחרי 30 דקות בלי תשובה מוחל "להשאיר": פקיעה אינה תשובה.
* "למחוק" היא האפשרות ההרסנית היחידה, ונבחרת רק בתשובה של אדם. הסוכן מבצע אותה **רק כשהוא עוד זמין** (חי, ב-hello) ורק על המספרים שבשאלה, אחרי סריקה
  טרייה (``bootorphans_clean``). מכונה שכבר כבתה לא מוחקת דבר; הרשומות נשארות, והסריקה של האתחול הבא שואלת שוב (שאלה חדשה, לא הרשאה שנשמרה).
* hello בלי השדה (הסוכן מחק, ויתר, או נאספו כבר) סוגר את האירוע. מכונה שכבתה אינה שולחת hello, ולכן השאלה נשארת פתוחה עד שהיא פוקעת.

**הודעה:** ``boot_orphans = <שניות>|<מספר>:<PARTUUID 8 תווים>:<שם>,...`` (שדה של ה-hello, עד ``MAX_FIELD`` תווים; שם ללא ``|:,``). צורה לא מוכרת = אין שאלה.
**אף פונקציה כאן אינה זורקת אל ה-hello.**
"""

from __future__ import annotations

import logging
import re

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (A40 במיפוי של #3653).
POINT = "BOOT-ORPHANS"
EPISODE = "bootorphask.episode."
MAX_ENTRIES = 8
MAX_FIELD = 480
_NUM = re.compile(r"[0-9A-F]{4}")
_UUID = re.compile(r"[0-9a-f]{8}")
MORE_HE = "רשומות USB ו-PXE לא נמחקות, וסדר האתחול נשמר."


def parse(field: object) -> dict | None:
    """``<שניות>|<מספר>:<uuid8>:<שם>,...`` -> שדות, או ``None`` (לא מחרוזת, צורה לא מוכרת או ארוכה מדי)."""
    if not isinstance(field, str) or not field or len(field) > MAX_FIELD:
        return None
    head, sep, body = field.partition("|")
    if not sep or not head.isdigit() or not body:
        return None
    entries = []
    for item in body.split(","):
        cols = item.split(":")
        if len(cols) != 3 or not _NUM.fullmatch(cols[0]) or not _UUID.fullmatch(cols[1]) or not cols[2].strip() or len(cols[2]) > ask.MAX_CELL:
            return None
        entries.append((cols[0], cols[1], cols[2].strip()))
    if not 1 <= len(entries) <= MAX_ENTRIES or len({e[0] for e in entries}) != len(entries):
        return None
    return {"secs": min(max(int(head), ask.MIN_TTL_S), ask.MAX_TTL_S), "entries": entries,
            "key": ",".join(f"{n}:{u}" for n, u, _ in entries)}


def _rows(found: dict) -> ask.Rows:
    shown = found["entries"][:ask.MAX_ROW_LINES]
    lines = tuple((ask.Cell(f"Boot{n}", style="mono"), ask.Cell(label),
                   ask.Cell("אינו במחשב", tone="bad", sub=f"{u}–…", sub_style="mono")) for n, u, label in shown)
    extra = len(found["entries"]) - len(shown)
    return ask.Rows("הרשומות שיימחקו", ("רשומה", "שם", "הדיסק שלה"), lines,
                    more_he=(f"ועוד {extra} רשומות. " if extra else "") + MORE_HE)


def _episode(conn, mac: str) -> tuple[int, str] | None:
    raw = get_setting(conn, EPISODE + mac)
    head, _, key = (raw or "").partition("|")
    return (int(head), key) if head.isdigit() and key else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, field: object) -> None:
    """hello של מכונה רשומה: ``boot_orphans`` פותח שאלה אחת לכל אוסף רשומות; hello בלי השדה (או עם אוסף אחר) סוגר את האירוע. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        found = parse(field)
        key = found["key"] if found else None
        if seen is not None and seen[1] == key:
            return                                     # אותן רשומות, עוד פעימה
        if seen is not None:                           # נמחקו / הסוכן ויתר / אוסף אחר: אם עוד פתוחה -- נמשכת
            ask.cancel(conn, seen[0], "המחשב כבר לא מדווח על הרשומות האלה")
            _forget(conn, mac)
        if found is None:
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        n = len(found["entries"])
        delete = ask.Option("delete", f"למחוק {n} רשומות" if n > 1 else "למחוק את הרשומה", destructive=True, verb_he="מחיקת הרשומות",
                            consequence_he="הרשומות יימחקו מהקושחה של המחשב הזה ולא יחזרו",
                            outcome_he="הרשומות נמחקות אם המחשב עוד דולק; אחרת הן נבדקות שוב באתחול הבא")
        leave = ask.Option("leave", "להשאיר את הרשומות" if n > 1 else "להשאיר את הרשומה", outcome_he="הרשומות נשארות והאתחול ממשיך להתעכב")
        spec = ask.Spec(POINT, f"נמצאו {n} רשומות אתחול של דיסק שכבר לא קיים" if n > 1 else "נמצאה רשומת אתחול של דיסק שכבר לא קיים",
                        (leave, delete), "leave", found["secs"], who=(ask.ADMIN, ask.MACHINE))
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode, rows=_rows(found),
                              detail_he="הקושחה עדיין מנסה לעלות מהן, וזה מעכב את האתחול. מחיקה משנה את הגדרות הקושחה (NVRAM) "
                                        "של המחשב הזה ואינה נוגעת בדיסקים.")
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, f"{ask_id}|{key}")
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the boot-orphans question of %s was not handled", mac)
