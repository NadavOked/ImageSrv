"""#4636: ground-truth עצמאי ל-K1 `LOST` -- אות שהמוח לא קרא כשהחליט.

המוח הכריז `LOST` מ**שתיקה** (אין ראיה בתוך הסף). `oldmatch` משווה אותו ל-`client_lost`, אבל זה אותו דיווח ואותה שתיקה: התאמה
מעצם הבנייה. האות העצמאי הוא **מה שהמשכפל עצמו דיווח אחר כך**: ``client_done`` ליומן באותו גל (דיווח היעד שלו) = הוא לא היה אבוד
(``FALSE_ALARM``); גל שנגמר (`send_done`) בלי אף דיווח סיום של המשכפל = השתיקה הייתה אמיתית (``CONFIRMED``); גל שעוד לא נגמר, או יומן שלא
נקרא = ``None`` (לא נמדד, לא אישור ולא הפרכה: עיקרון 5). ``client_failed``/``client_partial`` הם דיווח של המשכפל, ולכן גם הם "חי".
"""

from __future__ import annotations

import logging

log = logging.getLogger("imagesrv.brain")

CONFIRMED, FALSE_ALARM = "CONFIRMED", "FALSE_ALARM"
#: דיווחי סיום של המשכפל עצמו (לא של השרת על שתיקתו)
REPORTS = ("client_done", "client_failed", "client_partial")
WAVE_END = "send_done"


def lost_truth(conn, wave_id: str, mac: str) -> str | None:
    """``CONFIRMED`` / ``FALSE_ALARM`` / ``None`` (הגל לא נגמר, או היומן לא נקרא). לעולם אינו זורק."""
    try:
        rows = conn.execute("SELECT event, machine FROM journal WHERE round_id = ? AND event IN (?,?,?,?)",
                            (wave_id, WAVE_END, *REPORTS)).fetchall()
    except Exception:  # noqa: BLE001 -- the brain does not stop the end of a wave
        log.exception("brain: the journal of %s was not read for the LOST truth", wave_id)
        return None
    if any(r["event"] in REPORTS and r["machine"] == mac for r in rows):
        return FALSE_ALARM
    return CONFIRMED if any(r["event"] == WAVE_END for r in rows) else None


def settle_lost(conn, wave_id: str) -> int:
    """``matched`` להחלטות K1 `LOST` של הגל שעוד אין להן: ``True`` = אושר, ``False`` = אזעקת שווא. ``None`` נשאר NULL. כמה שורות התמלאו."""
    try:
        rows = conn.execute("SELECT id, entity_key FROM brain_decisions WHERE round_id = ? AND rule = 'K1' AND action = 'LIVENESS'"
                            " AND verdict = 'LOST' AND matched IS NULL AND entity_kind = 'machine'", (wave_id,)).fetchall()
        filled = 0
        for row in rows:
            got = lost_truth(conn, wave_id, row["entity_key"])
            if got is not None:
                filled += conn.execute("UPDATE brain_decisions SET matched = ? WHERE id = ? AND matched IS NULL",
                                       (int(got == CONFIRMED), row["id"])).rowcount
        conn.commit()
        return filled
    except Exception:  # noqa: BLE001
        log.exception("brain: the LOST truth of %s was not written", wave_id)
        return 0
