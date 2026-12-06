"""#4427 (אפיק #3653): "מגירה תקועה" לפי הקצב העדכני (`recent_bps`) -- המוח מחליט **בצל**, והקוד הישן ממשיך להחליט.

**מה הקוד הישן עושה היום.** `rounds/room._pace` קורא את `recent_bps` ואת `rate_at` של כל מגירה כותבת: קצב חיובי מחלון טרי =
`rate_bps` מספר (המסך מצייר "זזה"), וכל השאר (קצב 0, חלון שהתיישן, בלי חותמת) = `None`. `None` אינו מבדיל בין "עצרה" ל"לא נמדד",
ואין לו סף: 1 B/s נחשב "זזה". אף החלטה של המוח לא קראה את `recent_bps` (502 מ-532 דגימות ב-LabRoot, 01/12).

**מה הכלל אומר.** מגירה שכותבת, בגל שיצא לדרך, עם חלון טרי (`RATE_STALE_S`) שקצבו מתחת ל-`STUCK_BPS` = ``STUCK``; מעל = ``MOVING``.
כל מה שאינו חלון טרי של מגירה כותבת = ``NOT_MEASURED`` (עיקרון 5): לא "תקועה" ולא "זזה".

**השוואה לקוד הישן** (`matched`): הקוד הישן אומר "זזה" כש-`rate_bps` אינו `None`. הפסק ``MOVING`` מתאים לו, ``STUCK`` מתאים ל-`None`.
הם נבדלים בדיוק במגירה שכותבת פחות מ-`STUCK_BPS` אך יותר מאפס: הקוד הישן מציג לה קצב, והמוח אומר "תקועה". זה מה שהצל בא ללמוד.
פסק ``NOT_MEASURED`` אינו מושווה (`matched=None`).

**⚠️ הסף הוא הערכה (catalog `T-STUCK`, `source=estimate`), לא מדידה על ברזל.** הוא אינו משנה דבר בקוד הישן: `room._pace` לא נגע.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from server.brain import memory

log = logging.getLogger("imagesrv.brain")

RULE, POINT, ACTION = "K-STUCK", "4427", "DRAWER_STUCK"
STUCK, MOVING, NOT_MEASURED = "STUCK", "MOVING", "NOT_MEASURED"
#: מתחת לקצב הזה (בייט לשנייה, בחלון של 10 ש' לפחות) מגירה כותבת נחשבת תקועה. דיסק איטי אך חי כותב עשרות MB/s, ולכן 1MB/s הוא "כמעט לא
#: זז". הערכה, לא מדידה על ברזל.
STUCK_BPS = 1_000_000
#: חלון שהתיישן מעבר לזה אינו מדידה. **אותו ערך כמו `room.RATE_STALE_S`** כדי שההשוואה תהיה על אותו חלון (טסט שומר על השוויון).
RATE_STALE_S = 30
_SHADOW = "צל: הקוד הישן (rounds/room._pace) הוא שהחליט. אין מוציא לפועל"
MEMO_MAX = 512
_seen: dict[tuple[str, str, str], str] = {}
_lock = threading.Lock()


@dataclass(frozen=True)
class Call:
    verdict: str
    reason: str
    evidence: tuple[str, ...]


def _whole(value) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _age_s(stamp, now: datetime) -> float | None:
    try:
        at = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    return None if at.tzinfo is None else (now - at).total_seconds()


def judge(target: dict, started_at: str | None, now: datetime | None = None) -> Call:
    """הפסק של מגירה אחת. טהור, ואינו זורק. ``NOT_MEASURED`` תמיד עם הסיבה."""
    now = now or datetime.now(timezone.utc)
    bps = _whole(target.get("recent_bps"))
    evidence: tuple[str, ...] = (f"recent_bps={bps if bps is not None else 'unmeasured'}", f"stuck_bps={STUCK_BPS}", f"stale_s={RATE_STALE_S}")
    if target.get("state") != "writing":
        return Call(NOT_MEASURED, "המגירה אינה כותבת: אין קצב עדכני לשפוט", evidence)
    if not isinstance(started_at, str) or _age_s(started_at, now) is None:
        return Call(NOT_MEASURED, "הגל לא יצא לדרך (אין חותמת התחלה תקינה)", evidence)
    if bps is None:
        return Call(NOT_MEASURED, "אין קצב עדכני: החלון הראשון טרם נסגר", evidence)
    age = _age_s(target.get("rate_at"), now)
    if age is None or age < 0 or age > RATE_STALE_S:
        return Call(NOT_MEASURED, f"חלון הקצב אינו טרי (גיל {'לא ידוע' if age is None else int(age)} ש', מעל {RATE_STALE_S}): לא מדידה",
                    evidence + (f"age_s={'unmeasured' if age is None else int(age)}",))
    evidence += (f"age_s={int(age)}",)
    if bps < STUCK_BPS:
        return Call(STUCK, f"המגירה כותבת {bps} B/s, מתחת ל-{STUCK_BPS}: תקועה", evidence)
    return Call(MOVING, f"המגירה כותבת {bps} B/s: זזה", evidence)


def matches(call: Call, old_rate_bps) -> bool | None:
    """הפסק מול מה שהקוד הישן הציג (`rate_bps` של `room._pace`): ``None`` = לא נמדד, לא התאמה ולא אי-התאמה."""
    if call.verdict not in (STUCK, MOVING):
        return None
    return (call.verdict == MOVING) == (old_rate_bps is not None)


def watch(conn, round_id: str | None, mac: str, target: dict, started_at: str | None, old_rate_bps) -> Call | None:
    """נקרא מ-`room.drawer_list` לכל מגירה, והוא נרשם רק כשהפסק של המגירה **משתנה** (המסך נקרא בלי הרף). אינו זורק, ואינו משנה דבר
    בקוד הישן. בלי חיבור או סבב -- רק מחליט. מתג `off` = מחליט ולא רושם."""
    try:
        call = judge(target, started_at)
        if conn is None or not round_id or call.verdict == NOT_MEASURED:
            return call
        from server.brain import veto
        mode = veto.mode(conn)
        if mode == "off":
            return call
        key = (round_id, mac, str(target.get("dev") or ""))
        with _lock:
            if _seen.get(key) == call.verdict:
                return call
            _seen[key] = call.verdict
            for old in list(_seen)[:max(len(_seen) - MEMO_MAX, 0)]:
                del _seen[old]                  # הרשם אינו גדל לנצח
        memory.record(conn, mode=mode, rule=RULE, point=POINT, round_id=round_id, entity=("round", round_id), action=ACTION,
                      verdict=call.verdict, reason=call.reason,
                      evidence=call.evidence + (f"mac={mac}", f"dev={target.get('dev')}", f"old_rate_bps={old_rate_bps}"),
                      outcome=_SHADOW, matched=matches(call, old_rate_bps))
        return call
    except Exception:  # noqa: BLE001 -- המסך נקרא בלי הרף, והמוח אינו מפיל אותו
        log.exception("brain: %s was not judged", RULE)
        return None
