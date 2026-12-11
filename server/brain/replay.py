"""#4636: replay על ההיסטוריה -- כלל טהור מול הצילומים הקפואים (`memory.snapshots`) שההחלטות שלו התקבלו מהם.

שלב REPLAY (`stage.py`) אוכף 0%: הוא רק שואל "אם הכלל החדש היה רץ על מה שכבר קרה, האם היה אומר אותו דבר?". `replay` מקבל פונקציה טהורה
``judge(snapshot) -> verdict`` (לכל כלל משלו) ועובר על החלטותיו האחרונות: הצילום של כל החלטה נקרא (`memory.snapshot_of`), ופסק הפונקציה
מושווה לפסק שנרשם. **צילום שנמחק או פגום, והחלטה בלי צילום, אינם "אותו פסק"**: הם נספרים בנפרד (``unreadable``) ואינם במונה ובמכנה
(עיקרון 5). מעט מדי מדוגם = ``NOT_MEASURED``, לא "עבר". לא כותב דבר.
"""

from __future__ import annotations

import logging
from typing import Callable

from server.brain import memory

log = logging.getLogger("imagesrv.brain")

#: ⚠️ אומדן, כמו שאר ספי השלבים: כמה החלטות עם צילום קריא נדרשות כדי לשפוט, והאחוז שמותר שיסטה.
MIN_SAMPLES, MAX_DIFFER_PCT = 10, 5
OK, DIVERGES, NOT_MEASURED = "OK", "DIVERGES", "NOT_MEASURED"


def replay(conn, rule: str, judge: Callable[[dict], str], *, limit: int = 500) -> dict:
    same = differ = unreadable = 0
    examples: list[dict] = []
    for d in memory.decisions(conn, rule=rule, limit=limit):
        snap = memory.snapshot_of(conn, d)
        if snap is None or snap.get("missing") or snap.get("unreadable"):
            unreadable += 1
            continue
        try:
            got = judge(snap)
        except Exception:  # noqa: BLE001 -- a rule that cannot judge a snapshot has not said the same thing
            log.exception("brain: replay of %s on %s failed", rule, snap.get("id"))
            unreadable += 1
            continue
        if got == d["verdict"]:
            same += 1
        else:
            differ += 1
            if len(examples) < 5:
                examples.append({"decision": d["id"], "snapshot": snap.get("id"), "was": d["verdict"], "now": got})
    n = same + differ
    state = NOT_MEASURED if n < MIN_SAMPLES else DIVERGES if differ * 100 > MAX_DIFFER_PCT * n else OK
    return {"rule": rule, "state": state, "measured": n, "same": same, "differ": differ, "unreadable": unreadable, "examples": examples}
