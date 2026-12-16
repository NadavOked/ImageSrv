"""הסף של "איטי לפי הדגם" (#2531: עלה, כדי ש-`brain.community` לא ייבא את `learn.models`)."""

from server.brain import learnrules

#: מתחת לאיזה חלק מבסיס הדגם הדיסק כתום. ⚠️ ניחוש מנומק, לא מדידה — לכייל
#: על ברזל: הסוכן כבר פוסל (אדום) מגירה מתחת ל**חצי** מחציון שאר המגירות
#: באותה מכונה (#1366), ולכן הכתום מתחיל לפני האדום — ב-70%.
SLOW_RATIO = learnrules.MODEL_SLOW_RATIO   # #3667 (S40): the number is the brain's (`learnrules`, LR7); only the name stays here
