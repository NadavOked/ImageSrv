"""ערכים ומאמתים טהורים של `console/api.py` (#2594, פרוסה: `console/api.py`).

הגופים הועברו מ-`api.py` כפי שהם, בלי שינוי התנהגות. `api.py` מייבא את כל השמות בחזרה.
המודול הוא עלה ביחס ל-`api`: הוא אינו מייבא אותו.
"""

from __future__ import annotations

import json

from fastapi import HTTPException

from server.agent import registry

#: #1127: שדה טקסט חופשי (שם קבוצה/מכונה) — תקרת אורך, כי הוא נכנס ליומן,
#: לתפריט GRUB ולמסך; בלי תקרה שורה של מגה-בייט היא DoS שקט על הקונסולה.
TEXT_FIELD_MAX = 100


def _text_field_ok(value: str, what: str) -> None:
    if len(value) > TEXT_FIELD_MAX:
        raise HTTPException(400, f"{what} ארוך מדי ({len(value)} תווים, המקסימום {TEXT_FIELD_MAX})")


def _csv_cell(value):
    """#1008: תא בייצוא היומן. טקסט שמתחיל ב-``= + - @`` (או טאב/CR) מקבל
    ``'`` בראשו, כדי שגיליון אלקטרוני לא יריץ אותו כנוסחה — ``login_failed``
    נושא את השם שהוקלד במסך הכניסה, כלומר טקסט של מי שלא נכנס."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _drawer_count(raw):
    """#695: מאמת את מספר המגירות שהוגדר למחשב שכפול (1..8). None = לא
    נשלח (משאירים את ברירת המחדל בסכמה)."""
    if raw is None:
        return None
    try:
        n = int(raw)
    except (TypeError, ValueError):
        raise HTTPException(400, "מספר המגירות חייב להיות מספר")
    if not 1 <= n <= 8:
        raise HTTPException(400, "מספר המגירות חייב להיות בין 1 ל־8")
    return n


def _reported_drawer_count(conn, mac: str) -> int | None:
    """Use the last positive hello inventory as a registration default."""
    canonical = registry.normalize_mac(mac)
    if canonical is None:
        return None
    row = conn.execute("SELECT disks_json FROM net_devices WHERE mac = ?", (canonical,)).fetchone()
    if row is None or row["disks_json"] is None:
        return None
    try:
        disks = json.loads(row["disks_json"])
    except (TypeError, ValueError):
        return None
    if not isinstance(disks, list):
        return None
    ports = {disk.get("port") for disk in disks
             if isinstance(disk, dict) and isinstance(disk.get("port"), int)}
    count = len(ports) if ports else len(disks)
    return count if 1 <= count <= 8 else None
