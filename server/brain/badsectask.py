"""#3674 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3674`` מסכים 4 ו-6): סקטור פגום בשיכפול מקומי (L3 במיפוי, `LC-BADSECT` בקטלוג) בערוץ האחיד.

מקור שאינו נקרא גם בהעתקה גולמית (``lcraw.sh``): היום המפעיל נשאל דקה במסך המשכפל ("להמשיך ולהעתיק את מה שנקרא" / "לעצור את
השיכפול"), ובלי תשובה ההעתקה ממשיכת בעצמה (הכרעת נדב 22/10). **זה נשאר:** ברירת המחדל הבטוחה היא "להמשיך", והעצירה היא
האפשרות ההרסנית היחידה -- **אינה נבחרת לבד**, רק תשובה של אדם מבצעת אותה.

מה נוסף: אותה שאלה גם ב"שאלות המוח" בקונסולה, עם טבלת "מה לא נקרא", **ותשובה אחת סוגרת את שני המקומות**. הסוכן שואל בתוך
``attended`` (hello עם ``prompt = BADSECTOR: <פורט>|<מחיצה>|<שניות>|<מערכת קבצים> -- <טקסט למפעיל>``), והשרת פותח את השאלה; תשובה מהקונסולה מגיעה
לסוכן ב-hello (``asks``, ``agent/lib/core/ask.sh``) והוא מבצע אותה כאילו נלחץה במסך; תשובה במסך המכונה נשלחת לשרת (``ask_answer``)
וסוגרת את השאלה בקונסולה. המסך הנייטיבי של המכונה (``badsect``) לא משתנה: השאלה של המוח מצוירת מאחוריו (``brain_ask.h``: "כשאין
שום דבר לפניה").

**התקרה** היא התקרה של היום (``LC_RESCUE_ASK_S``, דקה; לא פחות מ-``ask.MIN_TTL_S``). שאלה שפקעה = ``EXPIRED``, והסוכן ממשיך
בעצמו. hello בלי ההודעה הזו (השאלה נענתה, או שההעתקה הסתיימה) סוגר את האירוע, ושאלה פתוחה נמשכת (``CANCELLED``).

**אף פונקציה כאן אינה זורקת אל ה-hello.**
"""

from __future__ import annotations

import logging

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (L3 במיפוי של #3653; בקטלוג `L3` כבר שם של פריט אחר).
POINT = "LC-BADSECT"
#: מה ש-``lc_rescue_ask`` כותב בתחילת ה-prompt של ה-hello.
PREFIX = "BADSECTOR:"
EPISODE = "badsectask.episode."

OPTIONS = (
    ask.Option("continue", "להמשיך ולהעתיק את מה שנקרא",
               outcome_he="ההעתק יסומן בכתום: לא זהה למקור"),
    ask.Option("stop", "לעצור את השיכפול", destructive=True, verb_he="עצירת השיכפול",
               consequence_he="השיכפול ייעצר וההעתק לא יושלם; המקור לא ישונה",
               outcome_he="השיכפול נעצר"),
)


def parse(prompt: str | None) -> dict | None:
    """``BADSECTOR: <פורט>|<מחיצה>|<שניות>|<מערכת קבצים>`` -> שדות, או ``None`` (לא השאלה הזו, או שאינה בצורה המוכרת: אין שאלה בחצי)."""
    if not isinstance(prompt, str) or not prompt.lstrip().startswith(PREFIX):
        return None
    parts = prompt.lstrip()[len(PREFIX):].split(" -- ")[0].strip().split("|")      # אחרי " -- " בא הטקסט שהמפעיל רואה בקונסולה
    if len(parts) != 4 or not (parts[0].isdigit() and parts[1].isdigit() and parts[2].isdigit()):
        return None
    port, idx, secs, fs = int(parts[0]), int(parts[1]), int(parts[2]), parts[3].strip()
    if idx < 1 or not fs or len(fs) > 24 or not fs.isprintable():
        return None
    return {"port": port, "idx": idx, "secs": min(max(secs, ask.MIN_TTL_S), ask.MAX_TTL_S), "fs": fs}


def _rows(found: dict) -> ask.Rows:
    return ask.Rows("מה לא נקרא", ("מחיצה", "מערכת קבצים", "מצב"),
                    ((ask.Cell(f"{found['idx']}", style="mono"), ask.Cell(found["fs"], style="ltr"),
                      ask.Cell("הקריאה נתקעה", tone="bad")),))


def _episode(conn, mac: str) -> int | None:
    raw = get_setting(conn, EPISODE + mac)
    return int(raw) if raw and raw.isdigit() else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, prompt: str | None) -> None:
    """hello של מכונה רשומה: ``BADSECTOR:`` פותח שאלה אחת לאירוע; hello אחר סוגר אותו. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        found = parse(prompt)
        if found is None:
            if seen is not None:                       # השאלה נענתה, או שההעתקה נגמרה: אם עוד פתוחה -- נמשכת
                ask.cancel(conn, seen, "המשכפל כבר לא שואל על הסקטור הפגום")
                _forget(conn, mac)
            return
        if seen is not None:
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        spec = ask.Spec(POINT, f"מחיצה {found['idx']} במקור לא נקראת במלואה", OPTIONS, "continue", found["secs"],
                        who=(ask.ADMIN, ask.MACHINE))
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode, rows=_rows(found),
                              detail_he=f"{name} · שיכפול מקומי · דיסק {found['port']}. יש בה סקטורים פגומים. אפשר להמשיך להעתיק את מה שנקרא:"
                                        " הסקטורים שלא נקראו יהיו אפסים ביעד, וההעתק לא יהיה זהה למקור.")
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, str(ask_id))
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the bad-sector question of %s was not handled", mac)
