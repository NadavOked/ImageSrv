"""#4641 (F7): ה-`blockdev --flushbufs` של הקריאה החוזרת בהשלמה ממגירה שכנה רץ תחת שעון.

הוא כותב מחדש את כל הדפים המלוכלכים של התקן הבלוקים וממתין. בלי `capped_run` דיסק תקוע החזיק את ההשלמה
(ואיתה את `drawer_back all`) בלי סוף. עכשיו: אחרי `WAIT_DRAWER_S` ההשלמה נכשלת **בשם** ("לא חזר"), כלום אינו
נספר ככתוב, והחסר נשאר לשרת. "לא חזר" אינו "נכשל", ושניהם אינם "נכתב".

הרתמה היא של `test_neighborfill_3181.py` (chunkcast, curl ו-neighborfill.sh האמיתיים; מזויף רק `blockdev`),
וה-`blockdev` המזויף כאן ישן `BLOCKDEV_HANG` שניות לפני שהוא עונה.
"""

from __future__ import annotations

import pytest

import test_neighborfill_3181 as nf
from test_neighborfill_3181 import cc, chunkcut, pcl  # noqa: F401 -- fixtures of the harness

HANGING_BLOCKDEV = """#!/bin/sh
echo "blockdev $*" >> "$RUN_DIR/trace"
[ -z "${BLOCKDEV_HANG:-}" ] || sleep "$BLOCKDEV_HANG"
exit 0
"""


def test_a_flush_that_does_not_return_fails_the_completion_by_name_and_nothing_counts_as_written(
        tmp_path, cc, pcl, monkeypatch):  # noqa: F811
    """`blockdev` ישן 25 שניות, התקרה 3. ההשלמה חוזרת תוך שניות עם `rc` שאינו 0, והשורה אומרת שה-flush לא חזר.
    לפני התיקון היא חיכתה את כל 25 השניות ואז הצהירה על הכול ככתוב וקרוא (rc=0)."""
    monkeypatch.setattr(nf, "FAKE_BLOCKDEV", HANGING_BLOCKDEV)
    got = nf.fill(tmp_path, cc, pcl, {"sdb": {"ledger": ["0-4"]}}, env={"BLOCKDEV_HANG": "25", "WAIT_DRAWER_S": "3"})
    assert got["took"] < 15, f"the completion waited {got['took']:.1f}s for a flush with a 3s ceiling\n{got['log']}"
    assert got["rc"] != "rc=0", got["out"] + got["log"]
    assert "blockdev --flushbufs" in got["trace"], got["trace"]
    assert "did not end within 3s" in got["log"] + got["out"], got["out"] + got["log"]
    assert got["left"] != [], "the missing list was emptied although no chunk was read back"
