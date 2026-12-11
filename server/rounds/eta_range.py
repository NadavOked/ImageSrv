"""#3638/#3667: the range around a wave's `eta_s` -- a leaf module (imports nothing), so `rounds.room` and `library.capture_detail`
share one pair of factors without an import cycle (#2531)."""
from __future__ import annotations

#: #3638/#3667 (נדב 01/12, מוקאפ ב' פריט 4): זמן הסיום מוצג כטווח ולא כמספר חד. הטווח הוא `eta_s` כפול שני מקדמים: הכי מהר והכי איטי
#: שהגל יכול להיגמר ביחס למה שהמסך אמר. נגזרים מהמדידה היחידה על ברזל אחרי התיקון (R2, 18/11, משכפל 2, גל אחד, 21 דגימות): היחס
#: "הוצג / בפועל" נע בין 0.61 ל-1.29, כלומר בפועל בין 1/1.29 = 0.78 ל-1/0.61 = 1.64 ממה שהוצג. n=1 -- הערכה, לא מדידה; המוח מכייל כשיהיו עוד גלים.
ETA_RANGE_FAST = 0.78
ETA_RANGE_SLOW = 1.64


def eta_range(eta_s: int | None) -> dict | None:
    """#3638/#3667: `{low_s, high_s}` מסביב ל-`eta_s` של הגל (`ETA_RANGE_FAST`..`ETA_RANGE_SLOW`), או None כש-`eta_s` לא נמדד --
    אין טווח סביב "לא נמדד" (עיקרון 5), ולעולם לא טווח של 0."""
    if not isinstance(eta_s, int) or isinstance(eta_s, bool) or eta_s <= 0:
        return None
    return {"low_s": int(eta_s * ETA_RANGE_FAST), "high_s": int(eta_s * ETA_RANGE_SLOW) + 1}
