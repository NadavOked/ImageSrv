"""מה שקליטה וההפצה הישירה קוראות על דיסק (#2531: עלה; `direct` לא מייבא את `capture`, שמייבא את `agent.api`)."""

from __future__ import annotations

import json
import re

SAFE_FILE = re.compile(r"^p\d+\.[a-z]+\.pcl\.zst$")


def _reported_serial(conn, mac: str, disk: str) -> str | None:
    """#1901: המספר הסידורי של `disk` כפי שה-hello האחרון של המכונה דיווח —
    מה שהמפעיל ראה כשבחר. ``None`` = לא ידוע (הדיסק לא דווח, או דווח בלי
    serial); הסוכן מכריע אז לפי מספר הדיסקים, ולא לפי השם לבדו."""
    row = conn.execute("SELECT disks_json FROM net_devices WHERE mac = ?", (mac,)).fetchone()
    try:
        disks = json.loads(row["disks_json"]) if row is not None and row["disks_json"] else []
    except (TypeError, ValueError):
        return None
    for entry in disks if isinstance(disks, list) else []:
        if isinstance(entry, dict) and isinstance(entry.get("dev"), str) \
                and entry["dev"].removeprefix("/dev/") == disk:
            serial = entry.get("serial")
            return serial if isinstance(serial, str) and serial else None
    return None
