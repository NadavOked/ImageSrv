"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 2): מידע RAID ישן על דיסק יעד (A11) בערוץ האחיד.

מגירה במשכפל שעליה נשאר מידע של מערך RAID (``raid_member_probe``, #1808) לא נכתבת בשקט: המפעיל נשאל "לדלג על הדיסק / למחוק את המידע
הישן ולכתוב". **זה נשאר:** ברירת המחדל הבטוחה היא "לדלג", ו"למחוק" היא האפשרות ההרסנית היחידה -- **אינה נבחרת לבד**, רק תשובה של
אדם מבצעת אותה. בלי תשובה (פקיעה) הדיסק לא נכתב, ובקרה: פקיעה אינה תשובה.

מה נוסף: אותה שאלה גם ב"שאלות המוח" בקונסולה, עם טבלת "מה נמצא" (מגירה / דיסק / סוג המידע), **ותשובה אחת סוגרת את שני המקומות**.
הסוכן שואל בתוך ``attended`` (``drawergate.sh``, hello עם ``prompt = RAIDMETA: <פורט>|<סוג>|<שניות> -- <טקסט למפעיל>``), והשרת פותח
את השאלה; תשובה מהקונסולה מגיעה לסוכן ב-hello (``asks``, ``agent/lib/core/ask.sh``) והוא מבצע אותה כאילו נלחצה במסך; תשובה במסך
המכונה נשלחת לשרת (``ask_answer``) וסוגרת את השאלה בקונסולה. המסך הנייטיבי (``raid``) לא משתנה.

**התקרה** היא התקרה של היום (``WAIT_SMART_GUI_S``, 1800 שניות): מה שהסוכן ממתין הוא מה שהשרת סופר. מגירה אחרת על אותה מכונה = אירוע חדש
(השאלה הישנה נמשכת, ``CANCELLED``); hello בלי ההודעה (נענתה, או שהסבב נסגר) סוגר את האירוע.

**אף פונקציה כאן אינה זורקת אל ה-hello.**
"""

from __future__ import annotations

import json
import logging
import re

from server.brain import ask, veto
from server.db import _settle, _write_lock, get_setting, set_setting, writing

log = logging.getLogger("imagesrv.brain")

#: מזהה השאלה בקטלוג (A11 במיפוי של #3653 הוא גם חלוקת המקום; כאן RAID, ושם ``DR-SHARE``).
POINT = "RAID-META"
#: מה ש-``drawer_raid_gate`` כותב בתחילת ה-prompt של ה-hello.
PREFIX = "RAIDMETA:"
EPISODE = "raidask.episode."
_TYPE = re.compile(r"[a-z][a-z_]{0,31}")

#: מה שהמפעיל קורא: ``blkid`` נותן ``isw_raid_member`` וכו'. סוג שאינו ברשימה מוצג כמו שהוא (לטיני, מבודד), לא מוסתר.
TYPE_HE = {
    "isw_raid_member": ("Intel RAID (IMSM)", "מערך RAID של Intel"),
    "linux_raid_member": ("Linux RAID (md)", "מערך RAID של לינוקס"),
    "ddf_raid_member": ("RAID (DDF)", "מערך RAID"),
}

OPTIONS = (
    ask.Option("skip", "לדלג על הדיסק", outcome_he="הדיסק לא ייכתב"),
    ask.Option("wipe", "למחוק את המידע הישן ולכתוב את הדיסק", destructive=True, verb_he="מחיקת המידע",
               consequence_he="המידע הישן יימחק ולא יהיה אפשר לשחזר אותו",
               outcome_he="המידע הישן נמחק והדיסק ייכתב"),
)


def parse(prompt: str | None) -> dict | None:
    """``RAIDMETA: <פורט>|<סוג>|<שניות>`` -> שדות, או ``None`` (לא השאלה הזו, או שאינה בצורה המוכרת: אין שאלה בחצי)."""
    if not isinstance(prompt, str) or not prompt.lstrip().startswith(PREFIX):
        return None
    parts = prompt.lstrip()[len(PREFIX):].split(" -- ")[0].strip().split("|")      # אחרי " -- " בא הטקסט שהמפעיל רואה בקונסולה
    if len(parts) != 3 or not (parts[0].isdigit() and parts[2].isdigit()) or not _TYPE.fullmatch(parts[1]):
        return None
    port, secs = int(parts[0]), int(parts[2])
    if port < 1:
        return None
    return {"port": port, "type": parts[1], "secs": min(max(secs, ask.MIN_TTL_S), ask.MAX_TTL_S)}


def _disk(conn, mac: str, port: int) -> tuple[str, str]:
    """הדגם והגודל של הדיסק במגירה, מהמלאי שהמכונה דיווחה. חסר = ריק (השורה אומרת "דיסק N"), לא ניחוש."""
    try:
        row = conn.execute("SELECT disks_json FROM net_devices WHERE mac = ?", (mac,)).fetchone()
        for d in json.loads(row["disks_json"]) if row is not None and row["disks_json"] else []:
            if isinstance(d, dict) and d.get("port") == port:
                size = d.get("size_bytes")
                gb = f"{round(size / 1e9)} GB" if isinstance(size, int) and not isinstance(size, bool) and size > 0 else ""
                return str(d.get("model") or "").strip()[:ask.MAX_CELL], gb
    except (ValueError, TypeError, KeyError):
        log.exception("brain: the disk inventory of %s is not readable -- the RAID question is shown without the model", mac)
    return "", ""


def _rows(conn, mac: str, found: dict) -> ask.Rows:
    model, size = _disk(conn, mac, found["port"])
    kind = TYPE_HE.get(found["type"], (found["type"], "מערך RAID"))[0]
    return ask.Rows("מה נמצא", ("מגירה", "דיסק", "סוג המידע"),
                    ((ask.Cell(str(found["port"]), style="mono"),
                      ask.Cell(model or f"דיסק {found['port']}", style="ltr" if model else "", sub=size, sub_style="ltr"),
                      ask.Cell(kind, style="ltr")),))


def _episode(conn, mac: str) -> tuple[int, str] | None:
    raw = get_setting(conn, EPISODE + mac)
    head, _, key = (raw or "").partition("|")
    return (int(head), key) if head.isdigit() and key else None


def _forget(conn, mac: str) -> None:
    _settle(conn)
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (EPISODE + mac,))


def sync(conn, mac: str, name: str, prompt: str | None) -> None:
    """hello של מכונה רשומה: ``RAIDMETA:`` פותח שאלה אחת לכל מגירה; hello אחר סוגר את האירוע. לעולם אינו זורק."""
    try:
        seen = _episode(conn, mac)
        found = parse(prompt)
        key = f"{found['port']}|{found['type']}" if found else None
        if seen is not None and seen[1] == key:
            return                                     # אותה מגירה, עוד פעימה
        if seen is not None:                           # נענתה / הסבב נסגר / מגירה אחרת: אם עוד פתוחה -- נמשכת
            ask.cancel(conn, seen[0], "המשכפל כבר לא שואל על מידע ה-RAID של המגירה הזו")
            _forget(conn, mac)
        if found is None:
            return
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        spec = ask.Spec(POINT, "נמצא על הדיסק מידע של מערך RAID ישן", OPTIONS, "skip", found["secs"], who=(ask.ADMIN, ask.MACHINE))
        what = TYPE_HE.get(found["type"], (found["type"], "מערך RAID"))[1]
        ask_id = ask.open_ask(conn, spec, entity=("machine", mac), mode=mode, rows=_rows(conn, mac, found),
                              detail_he=f"{name} · מגירה {found['port']}. הדיסק היה פעם חלק מ{what}. "
                                        "כתיבה תמחק את המידע הזה, והדיסק ייכתב כדיסק רגיל.")
        if ask_id is not None:
            set_setting(conn, EPISODE + mac, f"{ask_id}|{key}")
    except Exception:                                  # noqa: BLE001 -- ה-hello אינו נופל בגלל שאלה
        log.exception("brain: the RAID question of %s was not handled", mac)
