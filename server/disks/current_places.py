"""איפה כל דיסק עכשיו (#2531: עלה, כדי ש-`f1_marks` לא ייבא את `disk_sets`, שקורא את הסימונים)."""

from __future__ import annotations

import json

from server.db import SqlConnection


def current_places(conn: SqlConnection) -> dict[str, tuple[str, int | None]]:
    """איפה כל דיסק **עכשיו** -- מה-hello האחרון של כל מכונה: ``{serial: (mac, port)}``."""
    out: dict[str, tuple[str, int | None]] = {}
    for r in conn.execute("SELECT mac, disks_json FROM net_devices WHERE disks_json IS NOT NULL"):
        try:
            disks = json.loads(r["disks_json"])
        except ValueError:
            continue
        for d in disks if isinstance(disks, list) else []:
            if isinstance(d, dict) and isinstance(d.get("serial"), str):
                out[d["serial"]] = (r["mac"], d.get("port") if isinstance(d.get("port"), int) else None)
    return out
