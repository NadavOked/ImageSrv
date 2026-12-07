"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 3): חלוקת המקום בין המחיצות (A11) בערוץ האחיד.

דיסק יעד גדול מהמקור, ומחיצה שכווצה בקליטה לפני זו שגדלה (C: לפני שורש לינוקס) חוזרת לגודלה במקור (#1897): המשכפל מציג את החלוקה שייכתב
(``share_plan``) ושואל "לכתוב עם החלוקה הזו / לדלג על הדיסק" (#1898). **זה נשאר:** ברירת המחדל הבטוחה היא "לדלג" -- שום דבר לא נכתב על דיסק
בלי אדם שאמר כן. אין כאן אפשרות הרסנית: הדיסק ייכתב בכל מקרה אם יאושר, ולכן הכפתור כחול (מוקאפ מאושר).

מה נוסף: אותה שאלה גם ב"שאלות המוח", עם טבלת "מה ייכתב" (מחיצה / עכשיו באימג' / אחרי), **ותשובה אחת סוגרת את שני המקומות**. הסוכן שואל
בתוך ``attended`` (``drawergate.sh``, hello עם ``prompt = SHAREPLAN: <שניות>|<פורט>:<מחיצה>:<MiB עכשיו>:<MiB אחרי>,... -- <טקסט למפעיל>``) --
שאלה **אחת** לכל הדיסקים שהחלוקה חלה עליהם, כמו במסך. תשובה מהקונסולה מגיעה לסוכן ב-hello (``asks``) והוא מבצע אותה כאילו נלחצה במסך;
תשובה במסך המכונה נשלחת לשרת וסוגרת את השאלה בקונסולה. המסך הנייטיבי (``share``) לא משתנה.

**ההודעה חייבת להסתיים ב-" -- "**: ה-hello מקצץ את ה-prompt ל-200 תווים, ושורה שנקטעה באמצע אינה שורה. בלי המפריד ההודעה אינה שאלה (המסך שואל
לבדו, כמו היום), והסוכן שולח לכל היותר ``MAX_ROWS`` שורות. **אף פונקציה כאן אינה זורקת אל ה-hello.**
"""

from __future__ import annotations

import json
import logging

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (A11 במיפוי של #3653; ``RAID-META`` היא חצי ה-RAID שלו).
POINT = "DR-SHARE"
#: מה ש-``drawer_share_gate`` כותב בתחילת ה-prompt של ה-hello.
PREFIX = "SHAREPLAN:"
EPISODE = "shareask.episode."
#: כמה שורות הסוכן שולח (200 התווים של ה-prompt: כותרת, שורות ופסיקים, ועוד " -- " למפריד); בטבלה עצמה ``ask.MAX_ROW_LINES``.
MAX_ROWS = 8
MIB = 1048576

OPTIONS_ONE = (
    ask.Option("skip", "לדלג על הדיסק", outcome_he="הדיסק לא ייכתב"),
    ask.Option("split", "לכתוב עם החלוקה הזו", outcome_he="הדיסק ייכתב עם החלוקה הזו"),
)
OPTIONS_MANY = (
    ask.Option("skip", "לדלג על הדיסקים", outcome_he="הדיסקים לא ייכתבו"),
    ask.Option("split", "לכתוב עם החלוקה הזו", outcome_he="הדיסקים ייכתבו עם החלוקה הזו"),
)


def parse(prompt: str | None) -> dict | None:
    """``SHAREPLAN: <שניות>|<פורט>:<מחיצה>:<MiB>:<MiB>,...`` + ``" -- "`` -> שדות, או ``None`` (לא השאלה הזו, צורה לא מוכרת, או הודעה שנקטעה)."""
    if not isinstance(prompt, str) or not prompt.lstrip().startswith(PREFIX):
        return None
    body, sep, _ = prompt.lstrip()[len(PREFIX):].partition(" -- ")
    if not sep:                                          # נקטעה: אין שאלה בחצי
        return None
    head, bar, raw = body.strip().partition("|")
    if not bar or not head.isdigit() or not raw:
        return None
    rows = []
    for item in raw.split(","):
        parts = item.split(":")
        if len(parts) != 4 or not all(p.isdigit() for p in parts):
            return None
        port, idx, now, after = (int(p) for p in parts)
        if idx < 1 or now < 1 or after <= now:           # מחיצה שאינה גדלה אינה בחלוקה (כמו ``gui_ask_choice share``)
            return None
        rows.append((port, idx, now * MIB, after * MIB))
    if not 1 <= len(rows) <= MAX_ROWS:
        return None
    return {"secs": min(max(int(head), ask.MIN_TTL_S), ask.MAX_TTL_S), "rows": rows, "key": raw}


def _size(nbytes: int) -> str:
    return f"{round(nbytes / 1e9)} GB" if nbytes >= 1e9 else f"{max(round(nbytes / 1e6), 1)} MB"


def _disk_gb(conn, mac: str, port: int) -> str:
    """גודל הדיסק במגירה מהמלאי שהמכונה דיווחה; חסר = ריק (לא ניחוש)."""
    try:
        row = conn.execute("SELECT disks_json FROM net_devices WHERE mac = ?", (mac,)).fetchone()
        for d in json.loads(row["disks_json"]) if row is not None and row["disks_json"] else []:
            size = d.get("size_bytes") if isinstance(d, dict) and d.get("port") == port else None
            if isinstance(size, int) and not isinstance(size, bool) and size > 0:
                return _size(size)
    except (ValueError, TypeError, KeyError):
        log.exception("brain: the disk inventory of %s is not readable -- the split question is shown without the disk size", mac)
    return ""


def _rows(conn, mac: str, found: dict) -> ask.Rows:
    many = len({r[0] for r in found["rows"]}) > 1
    shown = found["rows"][:ask.MAX_ROW_LINES]
    cols = (("מגירה",) if many else ()) + ("מחיצה", "עכשיו (באימג')", "אחרי")
    lines = tuple(((ask.Cell(str(p), style="mono"),) if many else ())
                  + (ask.Cell(str(i), style="mono"), ask.Cell(_size(n), style="ltr"), ask.Cell(_size(a), style="ltr", arrow=True))
                  for p, i, n, a in shown)
    notes = ["המחיצות הקודמות נשארות כפי שהן"]
    if not many and (disk := _disk_gb(conn, mac, shown[0][0])):
        notes[0] += f". הדיסק: {disk}"
    if len(found["rows"]) > len(shown):
        notes.append(f"ועוד {len(found['rows']) - len(shown)} מחיצות")
    return ask.Rows("מה ייכתב", cols, lines, more_he=" · ".join(notes))


def _episode(conn, mac: str) -> tuple[int, str] | None:
    raw = get_setting(conn, EPISODE + mac)
    head, _, key = (raw or "").partition("|")
    return (int(head), key) if head.isdigit() and key else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, prompt: str | None) -> None:
    """hello של מכונה רשומה: ``SHAREPLAN:`` פותח שאלה אחת לכל חלוקה; hello אחר סוגר את האירוע. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        found = parse(prompt)
        key = found["key"] if found else None
        if seen is not None and seen[1] == key:
            return                                     # אותה חלוקה, עוד פעימה
        if seen is not None:                           # נענתה / הסבב נסגר / חלוקה אחרת: אם עוד פתוחה -- נמשכת
            ask.cancel(conn, seen[0], "המשכפל כבר לא שואל על חלוקת המקום הזו")
            _forget(conn, mac)
        if found is None:
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        ports = sorted({r[0] for r in found["rows"]})
        many = len(ports) > 1
        spec = ask.Spec(POINT, "חלוקת המקום בין המחיצות בדיסק החדש" if not many else "חלוקת המקום בין המחיצות בדיסקים החדשים",
                        OPTIONS_MANY if many else OPTIONS_ONE, "skip", found["secs"], who=(ask.ADMIN, ask.MACHINE))
        where = ("מגירות " + ", ".join(str(p) for p in ports)) if many else (f"מגירה {ports[0]}" if ports[0] else "")   # פורט 0 = לא ידוע
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode, rows=_rows(conn, mac, found),
                              detail_he=f"{name}{' · ' + where if where else ''}. הדיסק גדול מהמקור, ומחיצה שכווצה בקליטה תחזור לגודלה במקור. "
                                        "המקום שנשאר יינתן למחיצה האחרונה.")
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, f"{ask_id}|{key}")
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the space-split question of %s was not handled", mac)
