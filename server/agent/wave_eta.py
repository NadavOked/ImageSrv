"""#5042 (נדב 01/12, "זמן הסיום המשוער מוצג כטווח"): הטווח של השרת לזמן שנותר לגל, בתשובת ה-progress של משכפל.

הקונסולה ומסך החדר מציגים את `round.eta_range_s` (`room._wave_pace`): `eta_s` של הגל כפול שני מקדמים. מסך המשכפל הרגיל
(מגירות) הציג עד כה ממוצע מקומי בלי טווח, כי למשכפל אין מקור לטווח של השרת. כאן השרת אומר אותו בתשובה שהמשכפל כבר קורא
כל כמה שניות (`eta_range_s` בגוף תשובת `POST /agent/progress`, כמו `production_line`), והמסך רק מנסח אותו.

הטווח נגזר מתצוגת החדר (`status_view`), שנבנית ממכונות הגל כולן -- יקרה מכדי לבנות אותה בכל דיווח של כל משכפל. לכן
הכנה אחת לכל `TTL_S` שניות לכל השרת (הקונסולה בונה אותה בכל מחזור בכל מקרה), והיא משותפת לכל המשכפלים. אין טווח
(גל שאינו רץ, `eta_s` שלא נמדד, תצוגה שלא נבנתה) = השדה חסר בתשובה, לעולם לא `{0, 0}` וכשל בדיווח.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger("imagesrv.wave_eta")

#: כמה שניות תצוגת החדר שנבנתה לטווח תקפה. דיווחי המשכפלים מגיעים כל ~2 ש' ממספר מכונות; הטווח זז לאט (דקות).
TTL_S = 3.0


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


class WaveEtaRange:
    """הטווח האחרון שנבנה, בזיכרון. תהליכון אחד בונה, האחרים (דיווחים באותו רגע) מחכים לאותה תוצאה ולא בונים שוב."""

    def __init__(self, now: Callable[[], float] = time.monotonic):
        self._now = now
        self._lock = threading.Lock()
        self._at: float | None = None
        self._round: dict | None = None

    def range_of(self, ctx, wave_session_id: str) -> dict | None:
        """`{low_s, high_s}` של הגל `wave_session_id` כשהוא **רץ** ויש לו `eta_s` נמדד, אחרת `None`. לעולם אינו זורק."""
        try:
            round_ = self._room_round(ctx)
        except Exception:                      # noqa: BLE001 -- מספר על מסך משכפל, לעולם לא 500 למכונה שכותבת
            log.exception("wave eta range: the room view could not be built")
            return None
        if not isinstance(round_, dict) or round_.get("wave_session_id") != wave_session_id or round_.get("wave_state") != "running":
            return None
        got = round_.get("eta_range_s")
        if not isinstance(got, dict) or not (_count(got.get("low_s")) and _count(got.get("high_s")) and got["high_s"] >= got["low_s"]):
            return None
        return {"low_s": got["low_s"], "high_s": got["high_s"]}

    def _room_round(self, ctx) -> dict | None:
        with self._lock:
            now = self._now()
            if self._at is None or now - self._at >= TTL_S:
                from server.rounds import room          # noqa: PLC0415 -- room.py טוען את הסוכן; ייבוא עצל שובר מעגל
                self._round = room.status_view(ctx)["round"]
                self._at = now
            return self._round
