"""עזרי הקריאה של מזהה חי ושל מניפסט חי (#2531: עלה ללא ייבוא של `direct`; `direct` מייבא אותם בחזרה, אותם אובייקטים)."""

from __future__ import annotations

import json
import re
from typing import TypeGuard

from server.db import SqlConnection

BUILD_DISK = "build_disk"
LIVE_ID = re.compile(r"live_[0-9a-f]{8}")
#: #2531: upload ceiling of one chunk index, here and not in `directchunk` so that `indexsegments` can read it without a cycle
#: (`directchunk` imports it back: the same name). 36 bytes a chunk or so: 64MiB is a partition of about 7TB.
INDEX_MAX = 64 << 20


def is_live_id(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and LIVE_ID.fullmatch(value) is not None


def live_manifest(conn: SqlConnection, image_id: str) -> dict | None:
    """המניפסט שמחשב הבנייה דיווח עבור מזהה חי — או `None` (טרם / לא כזה)."""
    if not is_live_id(image_id):
        return None
    row = conn.execute(
        "SELECT live_manifest_json FROM room_rounds WHERE image_id = ?"
        " ORDER BY created_at DESC LIMIT 1", (image_id,),
    ).fetchone()
    if row is None or not row["live_manifest_json"]:
        return None
    return json.loads(row["live_manifest_json"])


def is_direct_wave(conn: SqlConnection, session_id: str) -> bool:
    """האם הגל הזה שייך לסבב שהמקור שלו הוא מחשב בנייה — ואז השרת מתזמר את
    הגל ומחשב הבנייה משדר (app.py)."""
    return conn.execute(
        "SELECT 1 FROM room_rounds WHERE wave_session_id = ? AND source_kind = ?",
        (session_id, BUILD_DISK),
    ).fetchone() is not None
