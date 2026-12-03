"""#4546 (המשך #3879): טבלת חושי הרשת N4/N6/N8 לכל משכפל -- מה שהקונסולה מציגה בכרטיס "מצב הרשת / מנוע החתיכות".

**המקור:** השורה האחרונה של כל חוש (`l2sense.record`, ``action=SENSE``) לכל משכפל ב-``brain_decisions``. אין כאן חישוב חדש
ואין שיפוט: הפסק והסיבה הם מה ש-`l2sense` כתב. הקריאה בלבד.

**מה לא נאמר:** "הודלקה לפני X" (המוקאפ) -- השרת לא יודע מתי המכונה הודלקה. מה שהוא יודע הוא מתי המצב **נרשם** (`since_s`), והמסך
אומר בדיוק את זה.

**משכפל שנעלם:** משכפל שלא נראה ב-``FRESH_S`` שניות אינו בטבלה (חוש ישן על מכונה כבויה היה נראה כמצב נוכחי). `seen_s` ``None`` =
`net_devices` לא אמר מתי נראה: המשכפל נשאר בטבלה, ולא מוסתר.
"""

from __future__ import annotations

import time

from server.brain import gate_core, memory, observe, say

#: (מזהה חוש, מה נבדק) -- הנוסח של מוקאפ 14 (חבילת 01/12)
SENSES = (("N4", "שאילת IGMP מגיעה למשכפל"),
          ("N6", "הצפת מולטיקאסט לפורט שלא ביקש"),
          ("N8", "תעבורה אחרת ברשת ההפצה"))

#: המילה שהמפעיל קורא לכל פסק של `l2sense` (`say.VERDICT_HE` מחזיק רק שניים מהם, והשאר היו מוצגים כקוד)
STATE_HE = {"pending": say.VERDICT_HE["pending"], "not_checked": say.VERDICT_HE["not_checked"], "unmeasured": "לא נמדד",
            "found": "נמצא", "none_found": "לא נמצא", "not_flooded": "אין הצפה", "flooded": "יש הצפה",
            "quiet": "שקט", "foreign_seen": "נראתה תעבורה אחרת"}

#: איך המצב נצבע: `info` = כחול ("עוד לא נמדד"), `muted` = אפור ("לא נבדק"), `ok` = שמענו את מה שצריך/לא שמענו הצפה, `warn` = ראיה חיובית לבעיה
TONE = {"pending": "info", "not_checked": "muted", "unmeasured": "muted",
        "found": "ok", "none_found": "warn", "not_flooded": "ok", "flooded": "warn", "quiet": "ok", "foreign_seen": "warn"}

#: משכפל שלא נראה יותר מזה (שניות) אינו מוצג
FRESH_S = 900
SAME_AS_N4 = "כמו N4"


def _seen_s(conn, mac: str, now: float) -> float | None:
    row = conn.execute("SELECT last_seen FROM net_devices WHERE mac = ?", (mac,)).fetchone()
    at = observe.epoch(row["last_seen"]) if row is not None else None
    return None if at is None else max(now - at, 0.0)


def table(conn, now: float | None = None) -> dict:
    """``{"machines": [{"mac", "name", "since_s", "seen_s", "senses": [{"id", "what", "state", "state_he", "tone", "why", "same_as_n4"}]}]}``.

    ``since_s`` = כמה זמן עבר מאז שהמצב של N4 נרשם. חוש שלא נרשם למשכפל: ``state`` = ``None``, "לא נרשם" (לא נבדק אינו נעלם)."""
    clock = time.time() if now is None else now
    machines = []
    for reg in conn.execute("SELECT mac FROM machines").fetchall():
        mac = reg["mac"]
        # the one reader of brain_decisions is `memory` (tests/test_brain_memory_3185.py): the newest row of each sense, per machine
        senses = {rule: next(iter(memory.decisions(conn, kind="machine", key=mac, rule=rule, limit=1)), None) for rule, _ in SENSES}
        senses = {rule: row for rule, row in senses.items() if row is not None and row.get("action") == "SENSE"}
        if not senses:
            continue
        seen = _seen_s(conn, mac, clock)
        if seen is not None and seen > FRESH_S:
            continue
        n4 = senses.get("N4")
        n4_at = observe.epoch(n4["at"]) if n4 else None
        out = []
        for rule, what in SENSES:
            got = senses.get(rule)
            if got is None:
                out.append({"id": rule, "what": what, "state": None, "state_he": "לא נרשם", "tone": "muted",
                            "why": "החוש הזה עוד לא נרשם למשכפל.", "same_as_n4": False})
                continue
            state, why = got["verdict"], got["reason"] or ""
            same = rule != "N4" and state == "not_checked" and n4 is not None and n4["verdict"] == "not_checked" and why == (n4["reason"] or "")
            out.append({"id": rule, "what": what, "state": state, "state_he": STATE_HE.get(state, "לא מוכר"),
                        "tone": TONE.get(state, "muted"), "why": SAME_AS_N4 if same else why, "same_as_n4": same})
        machines.append({"mac": mac, "name": gate_core.name_of(conn, mac),
                         "since_s": None if n4_at is None else int(max(clock - n4_at, 0)),
                         "seen_s": None if seen is None else int(seen), "senses": out})
    machines.sort(key=lambda m: (m["name"], m["mac"]))
    return {"machines": machines, "fresh_s": FRESH_S}
