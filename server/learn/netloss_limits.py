"""הספים של LR16 (#2531: עלה, כדי ש-`brain.sendlimit` יקרא אותם בלי לייבא את `learn.netloss`, שקורא למוח)."""

from __future__ import annotations

from server.brain import learnrules

#: בלי לפחות כמה גלים כאלה אין בסיס — "N" של ה-Issue. ⚠️ ניחוש מנומק: שלושה הם
#: המינימום שבו חציון אינו גל בודד.
MIN_WAVES = 3
#: פי כמה מהבסיס נחשב קפיצה — ההגדרה ב-Issue.
JUMP = learnrules.NET_JUMP   # #3667 (S40): the number is the brain's (`learnrules`, LR16)

#: #3164 (הכרעת נדב 30/11): "קפץ" מוצג רק מעל סף. גל עם `chunk_net_gap` (ניתוק, או אבדן חבילות -- חתיכה היא אלפי חבילות, ולכן
#: אבדן קטן מפיל חלק גדול מהחתיכות) נשאר `net_gap` ("לא נבדק") כל עוד חתיכות שלא הגיעו **בשידור הראשון** (`loss_permille`
#: של `chunk_rate`, באלפית מהחתיכות) אינן מעל הסף; מעליו הוא `jump`. הסף הוא **של המוח** (פריט `T-NET-JUMP` בקטלוג), לא
#: הגדרה למפעיל (הכרעה 14/11). ⚠️ הערכה, **לא נמדד על ברזל**: בין שני גלי VM של 23/11 (אבדן חבילות 0.01% -- הגל הושלם;
#: 0.05% -- נכשל במעבר 6) ולא כויל; הקטלוג מפרט.
NET_JUMP_PERMILLE = learnrules.NET_JUMP_PERMILLE   # #3667 (S40): the number is the brain's (`learnrules`, LR16)
