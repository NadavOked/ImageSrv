"""מגמת המונים של דיסק מהיסטוריית SMART (#2531: עלה, כדי ש-`brain.memory_view` לא ייבא את `disk_card`, שקורא דרכו)."""

from __future__ import annotations

import json
import sqlite3
from typing import Iterable

from server.brain import memory
from server.db import SqlConnection
from server.disks import smart_history

#: המונים שמגמה נגזרת מהם, לפי סדר חשיבות; שם השדה בסיכום של `memory._smart`.
COUNTERS = (("reallocated", "ata_5"), ("pending", "ata_197"), ("media_errors", "nvme_media_errors"))


def _reading(row: sqlite3.Row) -> dict:
    """סבב אחד של SMART: המונים והטמפרטורה. מאפיין שלא דווח = ``None``."""
    try:
        attrs = json.loads(row["attrs_json"] or "{}")
    except (TypeError, ValueError):
        attrs = {}
    ata = smart_history._rows(attrs)
    nvme = smart_history._nvme(attrs)
    return {"at": row["at"], "session_id": row["session_id"], "mac": row["mac"], "temp": row["temp_after"],
            "reallocated": (ata.get(5) or {}).get("raw"), "pending": (ata.get(197) or {}).get("raw"),
            "media_errors": nvme.get("media_errors")}


def _readings(conn: SqlConnection, serials: Iterable[str] | None = None) -> dict[str, list[dict]]:
    """``{serial: [סבב, ...]}`` מהישן לחדש. ``serials=None`` = כל הדיסקים (דף הרשימה)."""
    out: dict[str, list[dict]] = {}
    sql = "SELECT serial, session_id, mac, at, attrs_json, temp_after FROM smart_history"
    params: tuple = ()
    if serials is not None:
        serials = list(serials)
        sql += f" WHERE serial IN ({','.join('?' * len(serials))})"
        params = tuple(serials)
    for row in conn.execute(sql + " ORDER BY at, rowid", params):
        out.setdefault(row["serial"], []).append(_reading(row))
    return out


def trend_of(rows: list[dict], older: dict | None) -> dict:
    """``{"state": none|stable|rose|fell, "counter", "from", "to", "rounds"}``. ``rows`` = מדידות חיות (ישן ראשון),
    ``older`` = הסיכום של מה שיצא מהחלון (`memory.summary(...)["smart_history"]`) או ``None``."""
    older_n = (older or {}).get("rows", 0)
    rounds = older_n + len(rows)
    best = None
    for name, field in COUNTERS:
        known = [r[name] for r in rows if r[name] is not None]
        old = ((older or {}).get("num") or {}).get(field)
        if (old["n"] if old else 0) + len(known) < 2:
            continue                                   # פחות משתי מדידות של המונה הזה: אין מגמה
        start = old["first"] if old else known[0]
        if known:
            end = known[-1]
        elif old:
            end = old["last"]
        else:
            continue
        state = "rose" if end > start else "fell" if end < start else "stable"
        mine = {"state": state, "counter": name, "from": int(start), "to": int(end), "rounds": rounds}
        if best is None or (state == "rose" and best["state"] != "rose"):
            best = mine
        elif state == "fell" and best["state"] == "stable":
            best = mine
    return best or {"state": "none", "counter": None, "from": None, "to": None, "rounds": rounds}


def trends(conn: SqlConnection, serials: Iterable[str]) -> dict[str, dict]:
    """המגמה של כל סידורי ברשימה (שאילתה אחת ל-SMART, וקריאת סיכום קטנה לכל דיסק)."""
    serials = list(serials)
    live = _readings(conn, serials if len(serials) < 500 else None)
    return {s: trend_of(live.get(s, []), memory.summary(conn, "disk", s).get("smart_history")) for s in serials}
