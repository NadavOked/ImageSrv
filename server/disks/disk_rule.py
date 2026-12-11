"""הכלל האחד של צבע הדיסק והאם מותר להעתיק ממנו: הטבלה והשיפוט ב-`disk_judge` (עלה, #2531), וכאן מה שקורא את ה-DB ואת המוח --
`machine_failures` ו-`source_refusal`. כל השמות של `disk_judge` נשארים כאן."""

from __future__ import annotations

from server.brain import diskcolor
from server.disks import disk_failures
from server.disks.disk_judge import (  # noqa: F401  (every name stays importable from here)
    CAUTION,
    COLUMNS,
    REASON_HE,
    REASON_SHORT_HE,
    RED,
    ROWS,
    TABLE,
    YELLOW,
    _holds,
    _load,
    facts_of,
    failures_of,
    judge,
    judge_disk,
)


def machine_failures(conn, mac: str, disks: list) -> list[dict]:
    """רשומות הכשל הפתוחות שה-hello של המכונה עונה עליהן (`disk_failures.open_for`) —
    אותן רשומות שמהן הסוכן מציב `failed_last`."""
    return disk_failures.open_for(conn, mac, [d for d in disks or [] if isinstance(d, dict)])


def source_refusal(conn, mac: str, dev: str) -> str | None:
    """למה הדיסק `dev` של המכונה אינו מקור (קליטה, הפצה ישירה) — None = מותר, או שהדיסק לא
    דווח (הקורא כבר מסרב לדיסק שלא דווח, או שהסוכן מכריע לפי הסידורי; לא נוחש כאן)."""
    from server.rounds import room_state   # noqa: PLC0415 -- #2531: the leaf `room` re-exports; importing `room` itself closed a cycle (room imports this module)
    disks = [d for d in room_state._disks(conn, mac) if isinstance(d, dict)]
    disk = next((d for d in disks if isinstance(d.get("dev"), str)
                 and d["dev"].removeprefix("/dev/") == dev.removeprefix("/dev/")), None)
    if disk is None:
        return None
    return diskcolor.decide(conn, disk, machine_failures(conn, mac, disks), point="source_refusal", mac=mac)["source_reason_he"]
