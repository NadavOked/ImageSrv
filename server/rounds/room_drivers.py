"""#1269 — דרייברים לפי דגם מחשב, לכל דיסק יעד בסבב החדר.

המגירות של מחשב שיכפול הולכות למכונות אחרות, ולכן המלאי של המשכפל אינו
אומר דבר עליהן (interfaces.md סעיף 17) — אין כאן "אוטומטי". המפעיל בוחר
**דגם** מתוך מה שיש בספרייה (`drivers.models`), לכל `(mac, port)` שנבחר
כיעד. הבחירה נשמרת ברמת ה-round (`room_rounds.driver_models_json`), כמו
`target_slots`: היא חלה על כל גלי הסבב.

```json
[{"mac": "aa:bb:cc:00:00:21", "port": 2, "vendor": "LENOVO", "model": "ThinkCentre M70q Gen 3"}]
```

#3561 (נדב 01/12: "NVMe ו-SAS/SCSI הם מגירה, בדיוק כמו SATA"): מגירת NVMe/SAS נבחרת לפי מפתח החיבור שלה במקום `port` --
``{"mac": ..., "key": "nvme:0000:03:00.0", "vendor": ..., "model": ...}``. "החריץ" כאן הוא ה-`port` (מספר) או ה-`key` (מחרוזת).

חסר / ``null`` / ``[]`` = בלי דרייברים — הסבב בדיוק כמו לפני ה-Issue.
"""

from __future__ import annotations

import json
import sqlite3

from server.library import drivers
from server.agent import registry
from server.disks import drawer_slots


def validate(raw, selected: list[dict] | None, packages: list[dict]) -> list[dict] | None:
    """הבחירה בצורתה הקנונית, ``None`` כשאין בחירה, או ``ValueError`` בשמו.

    כל פריט: MAC קנוני, חריץ שנמצא ב-`target_slots` (`selected` — כבר
    מאומת), ודגם **שיש לו חבילה בספרייה עכשיו**. השם שנשמר הוא זה של
    הספרייה, לא מה שהוקלד. אין "כל הדיסקים": בלי בחירת דיסקים אין למה
    לקשור דגם — ונכשלים בקול במקום לנחש.
    """
    if raw is None or raw == []:
        return None
    if not isinstance(raw, list):
        raise ValueError("בחירת הדרייברים אינה תקינה")
    if selected is None:
        raise ValueError("דרייברים לפי דיסק דורשים בחירת דיסקי יעד")
    targets = {(item["mac"], slot) for item in selected for slot in drawer_slots.item_slots(item)}
    known = {drivers.model_key(m["vendor"], m["model"]): m for m in drivers.models(packages)}
    chosen: dict[tuple[str, int | str], dict] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("בחירת הדרייברים אינה תקינה")
        mac = registry.normalize_mac(str(item.get("mac", "")))
        slot = drawer_slots.slot_of(item)      # #3561: `port` (SATA), or `key` (NVMe/SAS)
        if mac is None or slot is None:
            raise ValueError("בחירת הדרייברים אינה תקינה")
        if (mac, slot) in chosen:
            raise ValueError(f"דיסק {drawer_slots.slot_text(slot)} ב־{mac} נבחר פעמיים לדרייברים")
        if (mac, slot) not in targets:
            raise ValueError(f"דרייברים לדיסק {drawer_slots.slot_text(slot)} ב־{mac}, שאינו בין דיסקי היעד")
        model = known.get(drivers.model_key(item.get("vendor"), item.get("model")))
        if model is None:
            raise ValueError(
                f"אין בשרת חבילת דרייברים לדגם {item.get('vendor')} {item.get('model')}")
        chosen[(mac, slot)] = {"mac": mac, ("key" if isinstance(slot, str) else "port"): slot,
                               "vendor": model["vendor"], "model": model["model"]}
    return [chosen[key] for key in sorted(chosen, key=lambda k: (k[0], drawer_slots.slot_order(k[1])))]


def _loaded(round_row: sqlite3.Row | None) -> list[dict] | None:
    if round_row is None or round_row["driver_models_json"] is None:
        return None
    return json.loads(round_row["driver_models_json"])


def view(round_row: sqlite3.Row) -> list[dict] | None:
    return _loaded(round_row)


def ports_for(round_row: sqlite3.Row | None, mac: str) -> list[int] | None:
    """החריצים (SATA, לפי פורט) של המכונה הזו שנבחר להם דגם. ``None`` = הסבב בלי דרייברים."""
    chosen = _loaded(round_row)
    if chosen is None:
        return None
    return sorted(item["port"] for item in chosen if item["mac"] == mac and "port" in item)


def keys_for(round_row: sqlite3.Row | None, mac: str) -> list[str]:
    """#3561: מגירות ה-NVMe/SAS של המכונה הזו שנבחר להן דגם (`session.driver_keys`). ריק = אין."""
    return sorted(item["key"] for item in _loaded(round_row) or [] if item["mac"] == mac and "key" in item)


def choice(round_row: sqlite3.Row, mac: str, slot: int | str) -> dict | None:
    """הדגם שנבחר לחריץ הזה (`port`, או מפתח חיבור של NVMe/SAS), או ``None`` — "לא נבחר", לא "אין התאמה"."""
    for item in _loaded(round_row) or []:
        if item["mac"] == mac and drawer_slots.slot_of(item) == slot:
            return {"vendor": item["vendor"], "model": item["model"]}
    return None
