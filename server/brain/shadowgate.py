"""#3563: שער המעבר מצל לאכיפה -- **כלי מדידה בלבד**. לכל כלל בצל: כמה דגימות, כמה הסכמה, והאם עומד בשער.

**המוח מציע, לא פוסל** (הכרעת נדב 16/11, ו-18/11: "כל ההחלטות למוח"). לכן הכלי הזה **אינו מעביר שום כלל**:
``READY`` אומר "מוכן ל-canary" והוא המלצה. המעבר ל-enforce נשאר החלטה של אדם; אין כאן כתיבה, מתג או מעבר אוטומטי.

**ההסכמה היא ``matched`` ב-``brain_decisions``** (``memory.resolve``; ההגדרה לכל כלל ב-`forecast.py`): החלטה שנסגרה
בתוצאה שנמדדה, מול מה שהיא חזתה. ``matched = NULL`` -- "לא נמדד", כולל החלטה בלי ``outcome`` (#3750) -- **אינה הסכמה**:
היא לא נספרת לא במונה ולא במכנה, ונספרת בנפרד (``unmeasured``). כלל שאין לו שורה אחת שנמדדה אינו עובר את השער ואינו
"נכשל" בו: ``NOT_MEASURED``, כי "לא נמדד" ו"נמדד והסכים" הם שני מצבים שונים (עיקרון 5).

**שני ספים בהגדרות** (לא קבועים בקוד; ערך התחלה כשלא נקבע או שהשמור פגום):
``brain_gate_min_samples`` ו-``brain_gate_min_agreement`` (אחוזים). **ערכי ההתחלה הם הכרעת נדב, 23/11 (#3321):** כלל עובר מצל
לאכיפה אחרי N=10 ובהתאמה של 90%, ורק באישור נדב לכל כלל. 10 ו-90 אינם מדידה אלא הכרעה (מקור: ההכרעה, לא ניסוי). דגימה = אירוע
בלתי תלוי (גל), לא שורה (``memory.rule_tally``). השער אינו יודע אם הגל היה על ברזל או ב-VM: "10 סבבי ברזל" של נדב נשאר
תנאי של מי שמאשר, לא של הכלי.

**כלל שאינו מבחין נפסל** (``indistinct``): כשיש מספיק דגימות והפסק היה אותו פסק בכולן (B58: 27 מתוך 27), ההסכמה אינה אומרת דבר
-- כלל שאומר תמיד אותו דבר "מסכים" עם המציאות גם כשהיא אינה משתנה. ``verdicts`` = כמה פסקים שונים נמדדו. פחות דגימות מהסף: לא
נקבע (``few_samples`` אומר את זה כבר), ולא "מבחין".

**מדיניות לפי סוג כלל (#4636, `evalpolicy.py`):** ``judge`` נותן את שער הכניסה האחיד (10/90 ו-``indistinct``), ו-``report`` מעביר כל שורה
דרך המדיניות של סוג הכלל: מספרי מקבל גם הטיה/MAE/P90; בינארי נפסל כשההתאמה שלו אינה ממקור עצמאי (``not_independent``); הרסני אינו עובד
לפי שיעור כלל (הזרקת תקלות, אפס טעויות מזיקות, אישור אדם וקבוצת canary); חיווי אינו מקודם לעולם (``ADVISORY``). ``opportunities`` = מונה ההזדמנויות
הנפרד (`memory.opportunity`), ו-``None`` = המונה אינו מחובר לכלל.

**מה שאין כאן:** ה-replay על ההיסטוריה (#3563). **ולא נבדק כאן** (זה שער הכניסה): בלי הרעה בזמן גל ובשיעור כשל -- הוא ב-`harm.py` וב-`stage.check`.
כלל שעומד בשער הזה **לא הוכח בטוח** -- רק שהתחזית שלו תאמה את המציאות מספיק פעמים.
"""

from __future__ import annotations

import logging

from server.brain import evalpolicy, memory
from server.db import get_setting

log = logging.getLogger("imagesrv.brain")

SAMPLES_SETTING = "brain_gate_min_samples"
AGREEMENT_SETTING = "brain_gate_min_agreement"
#: הכרעת נדב 23/11 (#3321): N=10 ו-90%. ראו את תיאור המודול.
SAMPLES_DEFAULT, SAMPLES_RANGE = 10, (1, 100_000)
AGREEMENT_DEFAULT, AGREEMENT_RANGE = 90, (1, 100)
KEYS = (SAMPLES_SETTING, AGREEMENT_SETTING)
LABELS_HE = {SAMPLES_SETTING: "המוח: שער מצל לאכיפה, מינימום דגימות",
             AGREEMENT_SETTING: "המוח: שער מצל לאכיפה, מינימום הסכמה (%)"}

#: מצבי הכלל. ``ENFORCE`` = כבר אוכף (השער אינו חל). ``READY`` = מוכן ל-canary (המלצה בלבד).
ENFORCE, READY, NOT_READY, NOT_MEASURED = "ENFORCE", "READY", "NOT_READY", "NOT_MEASURED"


def parse(raw: object, bounds: tuple[int, int]) -> int | None:
    """שלם בטווח, אחרת ``None`` (הקונסולה דוחה ב-400). ``bool`` אינו מספר, ואפס מוביל וטקסט עשרוני נדחים."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.isascii() and raw.isdigit() and not raw.startswith("0") and len(raw) <= 6:
        value = int(raw)
    else:
        return None
    return value if bounds[0] <= value <= bounds[1] else None


def _stored(conn, key: str, default: int, bounds: tuple[int, int]) -> int:
    try:
        got = parse(get_setting(conn, key), bounds)
    except Exception:                           # noqa: BLE001 -- הגדרה שלא נקראה היא ערך ההתחלה, לא קריסה
        log.exception("brain: %s unreadable, using %s", key, default)
        return default
    return default if got is None else got


def thresholds(conn) -> dict:
    return {"min_samples": _stored(conn, SAMPLES_SETTING, SAMPLES_DEFAULT, SAMPLES_RANGE),
            "min_agreement_pct": _stored(conn, AGREEMENT_SETTING, AGREEMENT_DEFAULT, AGREEMENT_RANGE)}


def effective(conn) -> dict[str, str]:
    """הערכים שבתוקף, לקונסולה: ערך ההתחלה כשלא נקבע -- לא "לא נקבע"."""
    t = thresholds(conn)
    return {SAMPLES_SETTING: str(t["min_samples"]), AGREEMENT_SETTING: str(t["min_agreement_pct"])}


def judge(tally: dict, min_samples: int, min_agreement_pct: int) -> dict:
    """שורת כלל אחת. ההשוואה בשלמים (``agreed * 100 >= pct * measured``): בלי עיגול ששובר סף."""
    measured, agreed, samples = tally["measured"] or 0, tally["agreed"] or 0, tally["samples"] or 0
    verdicts = tally.get("verdicts")
    agreement = round(100 * agreed / measured, 1) if measured else None
    reasons = []
    if tally["mode"] == "enforce":
        state = ENFORCE
    elif measured == 0:
        state, reasons = NOT_MEASURED, ["no_measured_decisions"]
    else:
        if samples < min_samples:
            reasons.append("few_samples")
        if agreed * 100 < min_agreement_pct * measured:
            reasons.append("low_agreement")
        if samples >= min_samples and verdicts == 1:
            reasons.append("indistinct")        # the same verdict in every independent sample (B58: 27 of 27): agreement says nothing
        state = NOT_READY if reasons else READY
    return {"rule": tally["rule"], "mode": tally["mode"], "state": state, "reasons": reasons,
            "shadow_rows": tally["shadow_rows"] or 0, "measured": measured, "unmeasured": tally["unmeasured"] or 0,
            "samples": samples, "verdicts": verdicts, "agreement_pct": agreement, "last_at": tally["last_at"]}


def report(conn) -> dict:
    """הדוח לכל הכללים. קריאה בלבד: אין כתיבה, ואין מעבר. ``ready_for_canary`` = רשימת ההמלצות, והמעבר החלטה של אדם."""
    t = thresholds(conn)
    opportunities = memory.opportunity_counts(conn)
    rules = [evalpolicy.apply(conn, judge(r, t["min_samples"], t["min_agreement_pct"]), opportunities) for r in memory.rule_tally(conn)]
    return {"thresholds": t, "rules": rules, "ready_for_canary": [r["rule"] for r in rules if r["state"] == READY],
            "outcomes": memory.outcome_states(conn)}      # #4636: measured / pending / interrupted / not_applicable / closed_unmeasured


def rule_state(conn, rule: str) -> dict:
    """השורה של כלל אחד, אחרי המדיניות. כלל שאין לו שורה ב-``brain_decisions`` הוא ``NOT_MEASURED``, לא ``READY`` (קריאה בלבד)."""
    for row in report(conn)["rules"]:
        if row["rule"] == rule:
            return row
    return evalpolicy.apply(conn, judge({"rule": rule, "mode": "shadow", "shadow_rows": 0, "measured": 0, "agreed": 0, "unmeasured": 0,
                                         "samples": 0, "verdicts": 0, "last_at": None}, 1, 1), memory.opportunity_counts(conn))


def create_console_router(ctx):
    from fastapi import APIRouter, Depends                 # noqa: PLC0415 -- ייבוא עצל, כמו `ask_api`
    from fastapi.concurrency import run_in_threadpool      # noqa: PLC0415
    from server.console import auth                        # noqa: PLC0415
    router = APIRouter(prefix="/api/console/brain")
    _current_user, admin_only = auth.dependencies(ctx.conn)

    @router.get("/shadow-gate")
    async def shadow_gate(user=Depends(admin_only)):
        """לכל כלל: דגימות, הסכמה ומצב. קריאה בלבד -- המעבר ל-enforce אינו כאן."""
        return await run_in_threadpool(report, ctx.conn)

    return router
