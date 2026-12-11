"""#5022 (K-EVICT, A29, אפיק #3653, #3671): תקרת הפינוי של מגירה שלא כותבת -- מה שהמוח היה נותן, מול ההגדרה של המשתמש. **בצל בלבד.**

היום התקרה היא ``drawer_disk_wait_seconds`` (120, קלט של המשתמש, #3675). השרת מוסר אותה בתשובת ה-hello, והסוכן מעביר אותה ל-``chunkcast recv`` ול-
``chunkcast apply`` כ-``--evict-ms`` (#5004; ``agent/lib/restore/chunkrecv.sh``, ``chunkfetch.sh``). כלל בלי מקור לערך הוא שורה בלי החלטה, ולכן
**המקור כאן הוא מדידה**: הזמן ש**המגירה לא כתבה** (``stall=waiting_disk``, ``stall_s`` בדיווחי ההתקדמות של הסוכן, ``stall.sh``), כפי שהשרת ראה אותו
במהלך הגל, ומה קרה למגירה אחריו: חזרה וסיימה (``done``), או נכשלה (``failed``).

**מה המוח נותן.** ``would_give_s = max(ההגדרה, הזמן הארוך ביותר שמגירה נראתה עומדת וחזרה לכתוב)``: תקרה שנמוכה מעמידה שמגירה כבר **שרדה** אינה תקרה
שהמוח יכול לתת. זה כל מה שהמדידה מצדיקה, וזה **לא** נוסחה שמקצרת: מגירה שפונתה נחתכה בתקרה, ולא ידוע אם הייתה חוזרת אחרי עוד זמן (מדידה נקטעת).
לכן פינוי אינו ראיה להאריך ואינו ראיה לקצר; הוא נרשם (``evicted``) ולא נשפט. **שני הפסקים:** ``AGREES`` (המוח נותן את ההגדרה), ``WOULD_RAISE`` (מגירה שרדה
עמידה ארוכה מההגדרה; קורה כשהסוכן החזיק תקרה אחרת מההגדרה, למשל הגדרה שהוקטנה באמצע גל). ``NO_STALL_SEEN``: אף מגירה לא נראתה עומדת על הכונן, ואין
מה לשפוט -- זה "לא נראה", לא "התקרה נכונה" (דיווח מדגם: עמידה קצרה מהמרווח בין דיווחים אינה נראית).

**המדידה היחידה הקודמת:** R20 (08/09/2026, סבב אחד, Samsung MZ7LN256): מגירה בריאה שחזרה אחרי 120 ש', ואחרת שקפאה 31 דקות ולא חזרה. מדגם אחד, כונן
אחד. הוא לא נכנס לנוסחה; הוא הסיבה לכך ש-120 הוא הערך שיושב על הקצה, ולמה כאן רק נאספת ראיה. **לא נבדק על ברזל** (needs:metal): מגירה איטית (MZ7TD512)
מפונה בערך שהמוח נתן; ``enforce`` (העברת התקרה לתשובת ה-hello מהמוח עצמו, והוצאת ההגדרה מהמשתמש, #5023) אחרי שיש מדידות והכרעה לפי המדורג.

**נרשם** במעבר הטרמינלי של המכונה (שורה אחת, ``K-EVICT``/``EVICT_CEILING``, ``mode=shadow``, ``outcome='n/a: shadow'``); ``off`` אינו רושם. הצבירה בזיכרון
התהליך (מגירה בגל), חסומה; שרת שהופעל מחדש באמצע גל מאבד אותה, והשורה אז ``NO_STALL_SEEN`` ולא פסק על מה שלא נראה. **אינו זורק.**
"""

from __future__ import annotations

import logging
import threading

log = logging.getLogger("imagesrv.brain")

RULE, POINT, ACTION = "K-EVICT", "A29", "EVICT_CEILING"
AGREES, WOULD_RAISE, NO_STALL_SEEN = "AGREES", "WOULD_RAISE", "NO_STALL_SEEN"
MAX_KEPT = 2048
SOURCE = "source=measured: stall_s in the agent's progress reports (stall.sh), this wave"

_lock = threading.Lock()
_seen: dict[tuple[str, str, str], int] = {}     # (סבב, MAC, התקן) -> הזמן הארוך ביותר שנראה `waiting_disk`, בשניות


def forget() -> None:
    """לבדיקות: הזיכרון של התהליך."""
    with _lock:
        _seen.clear()


def observe(session_id: str, mac: str, targets: object) -> None:
    """דיווח התקדמות: מגירה שכותבת ועומדת על הכונן שלה (``waiting_disk``) עם מספר שניות שלם -- הארוך ביותר נשמר. כל דבר אחר אינו נרשם. **אינו זורק.**"""
    try:
        if not isinstance(targets, list):
            return
        with _lock:
            for t in targets:
                if not isinstance(t, dict):
                    continue
                dev, secs = t.get("dev"), t.get("stall_s")
                if t.get("state") != "writing" or t.get("stall") != "waiting_disk" or not isinstance(dev, str) or type(secs) is not int or secs < 0:
                    continue
                key = (session_id, mac, dev)
                if key not in _seen and len(_seen) >= MAX_KEPT:
                    _seen.pop(next(iter(_seen)), None)
                if secs > _seen.get(key, -1):
                    _seen[key] = secs
    except Exception:                           # noqa: BLE001 -- המוח אינו מפיל דיווח
        log.exception("brain: the stall of %s in %s was not observed", mac, session_id)


def verdict(setting_s: int, drawers: list[tuple[str, str, int | None]]) -> tuple[str, str, tuple[str, ...]]:
    """(פסק, סיבה, ראיות). טהורה. ``drawers`` = (התקן, מצב סופי, הזמן הארוך ביותר שנראה עומד או ``None``)."""
    stalled = [(dev, state, s) for dev, state, s in drawers if s is not None]
    base = (f"setting_s={setting_s}", f"drawers={len(drawers)}", f"stalled={len(stalled)}")
    if not stalled:
        return NO_STALL_SEEN, (f"אף מגירה לא נראתה עומדת על הכונן שלה בדיווחי הגל: אין מדידה של זמן ללא כתיבה, והמוח אינו שופט את התקרה "
                               f"(ההגדרה {setting_s} ש')"), (*base, SOURCE)
    survived = [s for _, state, s in stalled if state == "done"]
    evicted = [s for _, state, s in stalled if state == "failed"]
    longest = max(survived, default=None)
    give = max(setting_s, longest or 0)
    ev = (*base, f"would_give_s={give}", f"longest_survived_s={'none' if longest is None else longest}", f"survived={len(survived)}",
          f"evicted={len(evicted)}", *((f"evicted_stall_s={','.join(map(str, sorted(evicted)))}",) if evicted else ()), SOURCE)
    longest_he = "" if longest is None else f" (הארוכה ביותר {longest} ש')"
    said = f"{len(stalled)} מגירות נראו עומדות על הכונן: {len(survived)} חזרו וסיימו{longest_he}, {len(evicted)} נכשלו. ההגדרה {setting_s} ש'"
    if evicted:
        said += "; מי שנכשלה נחתכה בתקרה, ולא ידוע אם הייתה חוזרת: זו אינה ראיה להאריך או לקצר"
    if give == setting_s:
        return AGREES, f"{said}. המוח נותן את ההגדרה", ev
    return WOULD_RAISE, f"{said}. המוח היה נותן {give} ש': מגירה כבר שרדה עמידה ארוכה מההגדרה", ev


def note_final(conn, mac: str, session_id: str, targets: object) -> int | None:
    """המעבר הטרמינלי של מכונה בגל: שורה אחת, בצל. ``targets`` = המגירות בדיווח הסופי. מחזיר את מספר השורה (``None``: כבוי, או לא נרשם). **אינו זורק.**"""
    try:
        from server.agent import timing                 # noqa: PLC0415 -- נטען כשצריך
        from server.brain import memory, veto           # noqa: PLC0415 -- כמו שאר כללי הדיווח הסופי
        with _lock:
            kept = {dev: _seen.pop((sid, m, dev)) for (sid, m, dev) in [k for k in _seen if k[:2] == (session_id, mac)]}
        if veto.mode(conn) == veto.OFF:
            return None
        drawers = [(t["dev"], str(t.get("state")), kept.get(t["dev"])) for t in targets if isinstance(t, dict) and isinstance(t.get("dev"), str)] \
            if isinstance(targets, list) else []
        v, reason, evidence = verdict(timing.seconds(conn, timing.DISK_WAIT), drawers)
        return memory.record(conn, mode="shadow", rule=RULE, point=POINT, action=ACTION, round_id=session_id, entity=("machine", mac),
                             verdict=v, reason=reason, evidence=evidence, outcome=memory.na("shadow"))
    except Exception:                                   # noqa: BLE001 -- המוח אינו מפיל דיווח
        log.exception("brain: the evict ceiling of %s in %s was not recorded", mac, session_id)
        return None
