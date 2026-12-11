"""#2885 (חבילת 01/12 פריט 3): מה קרה לכל מגירה אחרי סבב ישיר -- הנתון שדוק המשימות מצייר מתחת לשורת הסבב.

סבב שנגמר (``closed`` / ``failed``) לא אומר אילו מגירות נכתבו. כאן, לכל מגירה שבחירת הסבב כללה: ``written`` (נכתבה ואומתה: ה-serial שלה ב-
``written_serials``), ``failed`` (דולגה כאדומה, או שהסוכן דיווח כישלון ליעד שלה -- עם הסיבה), ``cancelled`` (מפעיל ביטל) או ``silent`` (המשכפל
הפסיק לדווח: לא נכתבה, ואיש לא אמר למה). **אין "בסדר" בלי ראיה:** מגירה בלי serial שנבחר היא ``unknown``, לא ``written``. סבב פעיל = ``None``
(הדוק מראה אז את ההתקדמות, לא תוצאה).
"""

from __future__ import annotations

import json

from server.disks import drawer_slots
from server.core import machine_names, unreadable

WRITTEN, FAILED, CANCELLED, SILENT, UNKNOWN = "written", "failed", "cancelled", "silent", "unknown"
SKIPPED_HE = "המגירה דולגה כאדומה ולא נכתבה"
SILENT_HE = "המשכפל הפסיק לדווח לפני שהאימות הסתיים"


def _list(raw, where: str) -> list:
    try:
        got = json.loads(raw or "[]")
    except (TypeError, ValueError):
        unreadable.said(where, raw)     # #3129: עמודה פגומה נאמרת פעם אחת; התשובה הבטוחה (רשימה ריקה) נשארת
        return []
    return got if isinstance(got, list) else []


def _failures(conn, wave_id: str | None, mac: str) -> dict[str, str]:
    """serial -> סיבת הכישלון שהסוכן דיווח ליעד הזה (``session_members.targets_json``). חסר או פגום = ריק."""
    if not wave_id:
        return {}
    row = conn.execute("SELECT targets_json FROM session_members WHERE session_id = ? AND mac = ?", (wave_id, mac)).fetchone()
    out = {}
    for t in _list(row["targets_json"] if row else None, "session_members.targets_json"):
        if isinstance(t, dict) and t.get("state") == "failed" and isinstance(t.get("serial"), str):
            out[t["serial"]] = str(t.get("error") or "").strip()
    return out


def _slots(m) -> list[str]:
    """מפת המגירות של המכונה. ``drawer_slots`` נשמר כמחרוזת JSON ו-``effective`` מקבל מחרוזת; פגום = ברירת המחדל, לא חריגה."""
    if m is None:
        return []
    try:
        return drawer_slots.effective(m["drawer_count"] or 0, m["drawer_slots"] or None, None)
    except (TypeError, ValueError):
        return drawer_slots.effective(m["drawer_count"] or 0, None, None)


def drawers(conn, round_row) -> list[dict] | None:
    """``[{machine, drawer, state, reason}]`` לכל מגירה שנבחרה, בסדר הבחירה; ``None`` = הסבב עוד פעיל או שאין בחירה שמורה."""
    if round_row is None or round_row["state"] not in ("closed", "failed") or not round_row["target_slots_json"]:
        return None
    written = set(_list(round_row["written_serials"], "room_rounds.written_serials"))
    skipped = set(_list(round_row["skipped_serials"], "room_rounds.skipped_serials"))
    cancelled = set(_list(round_row["cancelled_serials"], "room_rounds.cancelled_serials"))
    out = []
    for item in _list(round_row["target_slots_json"], "room_rounds.target_slots_json"):
        if not isinstance(item, dict) or not isinstance(item.get("mac"), str):
            continue
        mac = item["mac"]
        m = conn.execute("SELECT suffix, drawer_count, drawer_slots FROM machines WHERE mac = ?", (mac,)).fetchone()
        name = (machine_names.label("cloner", m["suffix"]) or m["suffix"]) if m else mac
        slots = _slots(m)
        expect: dict = item["expect"] if isinstance(item.get("expect"), dict) else {}
        failed = _failures(conn, round_row["wave_session_id"], mac)
        for port in drawer_slots.item_slots(item):      # #3561: the NVMe/SAS drawers (`keys`) are drawers like the SATA `ports`
            serial = expect.get(str(port))
            drawer = slots.index(port) + 1 if isinstance(port, str) and port in slots else (
                drawer_slots.drawer_of(slots, {"port": port}) if isinstance(port, int) else None)
            if not isinstance(serial, str) or not serial:
                state, reason = UNKNOWN, ""
            elif serial in written:
                state, reason = WRITTEN, ""
            elif serial in cancelled:
                state, reason = CANCELLED, ""
            elif serial in skipped:
                state, reason = FAILED, SKIPPED_HE
            elif serial in failed:
                state, reason = FAILED, failed[serial]
            else:
                state, reason = SILENT, SILENT_HE
            out.append({"machine": name, "drawer": drawer if drawer is not None else port, "state": state, "reason": reason})
    return out
