"""#2231 -- רשומות האתחול (Boot####) של מכונה, ובקשת מחיקה של המתות מביניהן.

**מה הסוכן מדווח.** ב-hello השדה ``boot_entries`` (``agent/lib/postdeploy/bootlist.sh``): כל הרשומות,
הסדר, ולכל רשומה ``dead`` -- ``true`` (ראיה חיובית: ה-PARTUUID שלה אינו על אף מחיצה, ואחרי שכולן נקראו) ·
``false`` · ``None`` (לא כל המחיצות נקראו -- לא יודעים, ואינו "חיה" ואינו "מתה"). נשמר רק של מכונה **רשומה**
(hello של MAC זר לא כותב), ורק כשהתוכן השתנה, ב-``settings`` תחת ``boot_entries:<mac>`` -- בלי טבלה חדשה.

**הערוץ לסוכן** -- כמו כיבוי החדר (``rounds/room_console.py``): השרת רושם בקשה, והיא נוסעת בתשובת ה-hello
הבא (``boot_clean``: ``{"id", "nums"}``). **האישור הוא הרשימה**: הסוכן מוחק רק מספרים שנקבו בבקשה, וקורא
שוב את הטבלה -- רשומה שהתחיה בינתיים אינה נמחקת (``revived``). התוצאה חוזרת ב-hello (``boot_clean_done``).
בניגוד לכיבוי, הבקשה נמסרת **בכל hello עד שהתוצאה חזרה** (או ``REQUEST_TTL_SECONDS``): תשובה שלא הגיעה לא
תבטל מחיקה שאושרה, והסוכן מריץ כל ``id`` פעם אחת.

הבקשה והתוצאה נשמרות ב-``settings`` תחת ``boot_clean_req:<mac>`` / ``boot_clean_res:<mac>`` (כמו
``net:*``): שורה אחת למכונה, בלי העלאת ``SCHEMA_VERSION``.
"""

from __future__ import annotations

import json
import re
import secrets
import time

from server.db import SqlConnection, get_setting, journal, set_setting, set_settings

REPORT_KEY = "boot_entries:"
REQ_KEY = "boot_clean_req:"
RES_KEY = "boot_clean_res:"
#: כמה זמן בקשה ממתינה לסוכן. מכונה שלא ענתה בזמן -- המפעיל מבקש שוב, ולא מוחקים "אחר כך" משהו שאושר מזמן.
REQUEST_TTL_SECONDS = 300
MAX_NUMS = 40
_NUM = re.compile(r"[0-9A-F]{4}\Z")
_ID = re.compile(r"[A-Za-z0-9_-]{1,40}\Z")
#: ``none`` = אף אחת מהרשומות שנתבקשו אינה מתה עכשיו; ``partial`` = חלק נמחק וחלק התחייה.
STATES = ("cleaned", "partial", "none", "refused", "failed")


class Refused(Exception):
    """הבקשה לא נרשמה. ``code`` יציב לקונסולה, ``text`` בעברית למפעיל."""

    def __init__(self, code: str, text: str, status: int = 409):
        super().__init__(text)
        self.code, self.text, self.status = code, text, status


def _json(raw: str | None) -> dict | None:
    try:
        value = json.loads(raw) if raw else None
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _str(value: object, limit: int = 200) -> str:
    return value[:limit] if isinstance(value, str) else ""


def clean_report(value: object) -> dict | None:
    """``boot_entries`` של ה-hello בצורה שהשרת שומר, או ``None`` (חסר/פגום -- הגרסה הקודמת נשארת)."""
    if not isinstance(value, dict) or value.get("state") not in ("ok", "unchecked", "skipped"):
        return None
    out: dict = {"state": value["state"]}
    if isinstance(value.get("reason"), str):
        out["reason"] = _str(value["reason"])
    if value["state"] != "ok":
        return out
    if not isinstance(value.get("entries"), list) or not isinstance(value.get("order", []), list):
        return None                      # "ok" without a table is a malformed report, not an empty NVRAM
    order = [n.upper() for n in value.get("order", []) if isinstance(n, str) and _NUM.match(n.upper())]
    entries = []
    for item in value["entries"]:
        if not isinstance(item, dict) or not isinstance(item.get("num"), str) or not _NUM.match(item["num"].upper()):
            continue
        dead = item.get("dead")
        entries.append({
            "num": item["num"].upper(), "label": _str(item.get("label")),
            "active": item.get("active") is True, "kind": _str(item.get("kind"), 20) or "other",
            "partuuid": _str(item.get("partuuid"), 40) or None,
            "dead": dead if isinstance(dead, bool) else None,   # "not known" stays "not known"
        })
        if len(entries) >= MAX_NUMS:
            break
    out.update(order=order, entries=entries)
    return out


def note_report(conn: SqlConnection, mac: str, value: object) -> None:
    """שומר את ``boot_entries`` של hello של מכונה **רשומה**; כתיבה רק כשהתוכן השתנה. חסר/פגום -- הקודם נשאר."""
    report = clean_report(value)
    if report is None:
        return
    stored = _json(get_setting(conn, REPORT_KEY + mac))
    if stored is not None and stored.get("report") == report:
        return
    set_setting(conn, REPORT_KEY + mac, json.dumps({"report": report, "at": time.time()}))


def reported(conn: SqlConnection, mac: str) -> dict | None:
    """הדיווח האחרון (``state``, ``order``, ``entries``) ו-``changed_at`` (מתי הטבלה השתנתה), או ``None``
    (סוכן ישן / לא דיווחה)."""
    stored = _json(get_setting(conn, REPORT_KEY + mac))
    if stored is None or not isinstance(stored.get("report"), dict):
        return None
    return {**stored["report"], "changed_at": stored.get("at")}


# --- הבקשה -------------------------------------------------------------------


def _request(conn: SqlConnection, mac: str) -> dict | None:
    req = _json(get_setting(conn, REQ_KEY + mac))
    if req is None or not isinstance(req.get("id"), str) or not isinstance(req.get("nums"), list):
        return None
    return req


def _expired(req: dict, now: float | None = None) -> bool:
    at = req.get("at")
    return not isinstance(at, (int, float)) or (now or time.time()) - at > REQUEST_TTL_SECONDS


def request_clean(conn: SqlConnection, mac: str, nums: object, user: str) -> dict:
    """רושם בקשת מחיקה. ``nums`` חייב להיות רשימה של רשומות שהדיווח האחרון אומר שהן **מתות** -- אחרת ``Refused``.
    הסוכן יבדוק שוב; כאן רק מונעים בקשה ש-API עיוור שלח על רשומה חיה, על PXE, או על מספר שאינו בטבלה."""
    if not isinstance(nums, list) or not nums or len(nums) > MAX_NUMS:
        raise Refused("bad_nums", "יש לשלוח רשימה של רשומות למחיקה", 400)
    wanted: list[str] = []
    for n in nums:
        if not isinstance(n, str) or not _NUM.match(n.upper()):
            raise Refused("bad_nums", "מספר רשומה אינו תקין", 400)
        if n.upper() not in wanted:
            wanted.append(n.upper())
    report = reported(conn, mac)
    if report is None or report.get("state") != "ok":
        raise Refused("not_reported", "המכונה לא דיווחה את רשומות האתחול שלה — אי אפשר למחוק מה שלא נקרא")
    dead = {e["num"] for e in report["entries"] if e["dead"] is True}
    not_dead = [n for n in wanted if n not in dead]
    if not_dead:
        raise Refused("not_dead", "רשומה שאינה מתה לפי הדיווח האחרון: " + ", ".join("Boot" + n for n in not_dead))
    pending = _request(conn, mac)
    if pending is not None and not _expired(pending):
        raise Refused("pending", "בקשה קודמת עדיין ממתינה למכונה")
    rid = "bc_" + secrets.token_hex(4)
    set_setting(conn, REQ_KEY + mac, json.dumps({"id": rid, "nums": wanted, "at": time.time(), "by": user}))
    journal(conn, "boot_clean_requested", f"{mac} " + ", ".join("Boot" + n for n in wanted), user, machine=mac)
    return {"id": rid, "nums": wanted, "ttl_s": REQUEST_TTL_SECONDS}


def take_clean(conn: SqlConnection, mac: str) -> dict | None:
    """מה שה-hello של ``mac`` נושא ב-``boot_clean``, או ``None``. בקשה שפגה נמחקת ונרשמת."""
    req = _request(conn, mac)
    if req is None:
        return None
    if _expired(req):
        set_settings(conn, {}, remove=[REQ_KEY + mac])
        journal(conn, "boot_clean_expired", f"{mac} " + ", ".join("Boot" + n for n in req["nums"]), machine=mac)
        return None
    return {"id": req["id"], "nums": req["nums"]}


def note_done(conn: SqlConnection, mac: str, done: object) -> None:
    """התוצאה שהסוכן מדווח ב-hello (``boot_clean_done``). רק של הבקשה הממתינה, פעם אחת: hello שחוזר עם אותה
    תוצאה, או תוצאה של בקשה שאינה הנוכחית (סוכן ישן, בקשה שפגה), אינם משנים דבר."""
    if not isinstance(done, dict) or not isinstance(done.get("id"), str) or not _ID.match(done["id"]):
        return
    req = _request(conn, mac)
    if req is None or req["id"] != done["id"]:
        return
    state = done.get("state")
    if state not in STATES:
        return
    lists = {}
    for k in ("deleted", "revived"):
        raw = done.get(k, [])
        if not isinstance(raw, list):
            return
        lists[k] = [n.upper() for n in raw if isinstance(n, str) and _NUM.match(n.upper())]
    result = {"id": done["id"], "state": state, **lists, "reason": _str(done.get("reason")),
              "at": time.time(), "by": req.get("by", ""), "nums": req["nums"]}
    set_setting(conn, RES_KEY + mac, json.dumps(result))
    set_settings(conn, {}, remove=[REQ_KEY + mac])
    journal(conn, "boot_clean_done",
            f"{mac} {state}: " + (", ".join("Boot" + n for n in lists["deleted"]) or "—")
            + (f" · הוחיו: {', '.join('Boot' + n for n in lists['revived'])}" if lists["revived"] else "")
            + (f" · {result['reason']}" if result["reason"] else ""),
            req.get("by", ""), machine=mac)


def view(conn: SqlConnection, mac: str) -> dict:
    """מה שהקונסולה מציגה: הדיווח, מי מתה, בקשה ממתינה, והתוצאה האחרונה."""
    report = reported(conn, mac)
    req = _request(conn, mac)
    pending = None if req is None or _expired(req) else {"id": req["id"], "nums": req["nums"]}
    last = _json(get_setting(conn, RES_KEY + mac))
    out: dict = {"reported": report is not None, "state": report["state"] if report else None,
                 "reason": report.get("reason") if report else None,
                 "changed_at": report["changed_at"] if report else None,
                 "order": report.get("order", []) if report else [],
                 "entries": report.get("entries", []) if report else [],
                 "pending": pending, "last": last}
    out["dead"] = [e["num"] for e in out["entries"] if e["dead"] is True]
    return out
