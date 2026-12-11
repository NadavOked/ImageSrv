"""#3003/#2594: three small helpers of `create_runtime` -- a wave's failure next to its round's, and the journal
lines of the two background derivations (`used_bytes`, readback).

Moved out of `server/app.py` as is, with no change in behaviour; `server.app` still exports every name.
A test that replaces `journal` for these replaces it here (`server.runtime_helpers.journal`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from .db import journal, SqlConnection
from server.library.images import ImageLibrary
from server.library import usedbackfill
from server.rounds import room

log = logging.getLogger("imagesrv.app")


def _fail_wave_too(conn, session_id: str, detail: str) -> Callable[[], None]:
    """`SessionStore.fail(related=...)` רץ בשביל השפעתו; מה ש-`room.fail_wave` מחזיר אינו נקרא."""
    def related() -> None:
        room.fail_wave(conn, session_id, detail, commit=False)
    return related


def _backfill_used_bytes(conn: SqlConnection, library: ImageLibrary) -> None:
    """#1494: שורת יומן לכל אימג' שנוסתה בו השלמה — מה נכתב, ומה לא ולמה."""
    def report(result: dict) -> None:
        written = ", ".join(f"p{i}={b}" for i, b in sorted(result["written"].items()))
        if written:
            journal(conn, "image_used_bytes_derived",
                    f"{result['image_id']}: used_bytes מכותרת partclone — {written}")
        if result["problems"]:
            journal(conn, "image_used_bytes_underived",
                    f"{result['image_id']}: לא הושלם — {'; '.join(result['problems'])}")
    try:
        usedbackfill.backfill(library, report=report)
    except Exception:                       # תהליכון רקע: חריגה אינה נבלעת בשקט
        log.exception("used_bytes backfill failed")
        journal(conn, "image_used_bytes_underived", "ההשלמה נכשלה — ראו יומן השרת")


def _readback_reporter(conn: SqlConnection):
    """#1805: שורת יומן לכל אימג' שנוסה — מה גובב לקריאה חוזרת, ומה לא ולמה."""
    def report(result: dict) -> None:
        # #3192: `written` הוא מה ש-`record_index` נגע בו, וגם `{"error": …}` נרשם שם
        # (`index_error`) — מחיצה שהגזירה שלה נכשלה. "גובב" רק עם אינדקס שנכתב בפועל.
        written = ", ".join(f"p{i}" for i, value in sorted(result["written"].items())
                            if isinstance(value, dict) and not value.get("error"))
        if written:
            journal(conn, "image_readback_derived",
                    f"{result['image_id']}: גיבוב לקריאה חוזרת — {written}")
        if result["problems"]:
            journal(conn, "image_readback_underived",
                    f"{result['image_id']}: לא גובב — {'; '.join(result['problems'])}")
    return report
