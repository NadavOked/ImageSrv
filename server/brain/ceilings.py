"""#3817 (F2, F3), #3687 (S32; אפיק #3653): תקרות זמן בשרת הסבבים -- הכנת האינדקס של אימג', וההמתנה למחשב הבנייה בהפצה ישירה (בקשת חתיכות בודדות, ושתיקת המקור). **בצל.**

שתיהן היו קבועים בקוד בלי שורה בקטלוג ובלי החלטה במוח; חריגה מהן מכשילה סבב או בקשה בשם, ולכן זו החלטה. עכשיו כל אחת נרשמת
ב-``brain_decisions`` (``mode=shadow``, ``outcome`` = "צל") עם הראיה והמקור שלה. ``brain_veto_mode=off`` = לא נקרא ולא נרשם.

**הערכים נשארים בקוד, כנקודת התחלה** (`indexprep.CEILING_BASE_S` / `CEILING_FLOOR_BPS`, `directchunk.RELAY_TIMEOUT_S`): המוח אינו מחזיק
עותק מקביל שיכול להיסחף, והקוד הקיים מעביר אליו את מה שהוא עצמו מחיל. ההתנהגות זהה להיום. מעבר ל-enforce, כלומר שהקוד יקבל את התקרה
מהמוח, הוא אחרי הוכחה על ברזל ובשער #3563.

| תקרה | ערך | מה היא קובעת | מקור הערך |
|---|---|---|---|
| הכנת אימג' (``B3817a``) | 300 ש' + בייטים דחוסים / 10MB/s | כמה זמן גל או משיכה ממתינים לגזירת האינדקס לפני שהם נכשלים בשם | הערכה: img_4f8a23 (1.7GB) נגזר ב-43 ש' בשרת מעבדת ה-VM, 14/11 (#3137), כ-40MB/s; התקרה מניחה קצב איטי פי 4, ועוד 5 דקות |
| העברת חתיכות (``B3817b``) | 30 ש' | כמה השרת ממתין למחשב הבנייה בבקשת חתיכות בודדות: חיבור, ושתיקה בין שני חלקים | הערכה מ-#3209; לא נמדד. לא אומת אם #3161 משנה אותה |
| שתיקת המקור (``B3687``) | ``lost_wait_seconds`` + 150 ש' באמצע מעבר; 120 ש' אחרי שהסבב נסגר | מתי מחשב בנייה ששתק נכשל: מעבר שנקטע, ומשימת המקור של סבב שנסגר בלי דיווח סיום. **אותה שתיקה, ולכן שורה אחת** | ערכי קוד (`SILENCE_GRACE_S`, `SOURCE_SILENT_S`), לא נמדדו |

**#3687, שתיקת המקור: המוח מחזיק את שתי התקרות והקוד של הסבבים מקבל אותן ממנו.** באמצע מעבר: `directchunk` מקבל את `source_silence_s`; ה-`SILENCE_GRACE_S` (150) עבר לכאן
מ-`directchunk.py`, אין לו עותק שם. אחרי שהסבב נסגר: `direct_settle` מקבל את `source_settle_s`; ה-`SOURCE_SILENT_S` (120) עבר לכאן מ-`direct_settle.py`, אין לו עותק שם. הערכים לא השתנו
("אין שינוי סף", הכרעת נדב 18/11). אימות הערכים על ברזל (needs:metal) עדיין פתוח.

**מה שאינו כאן:** ``MAX_UPLOADS`` (2) הוא הגנה על משאבים (בלעדיו 32 העלאות של 63MiB מחזיקות 2GiB): מנגנון, קבוצה ג', ולא החלטה.
**לעולם אינו זורק** אל הכנת האימג' או אל פתיחת הסבב: מוח שנפל הוא שורת לוג.
"""

from __future__ import annotations

import logging

from server.brain import memory, veto

log = logging.getLogger("imagesrv.brain")

RULE_PREP, RULE_RELAY, RULE_SOURCE, RULE_WAVE = "B3817a", "B3817b", "B3687", "B3656"
ACTION_PREP, ACTION_RELAY, ACTION_SOURCE = "IMAGE_PREP_CEILING", "DIRECT_RELAY_TIMEOUT", "DIRECT_SOURCE_SILENCE"
ACTION_WAVE = "WAVE_FAIL_CEILINGS"
WAIT = "WAIT"
SHADOW_HE = "צל: רק נרשם, הקוד הקיים החליט"
#: המקור של כל ערך (עיקרון 5ב): הערכה ולא מדידה, ומאיפה.
PREP_SOURCE = "estimate:img_4f8a23-1.7GB-43s-vmlab-1114-#3137,4x-slower+300s"
RELAY_SOURCE = "estimate:#3209,unmeasured"
SOURCE_SOURCE = "code:SILENCE_GRACE_S+SOURCE_SILENT_S,unmeasured"
WAVE_SOURCE = "code:ENDED_GRACE_S+FETCH_SLOW_S+LATER_MAX_WAIT,#3656,values moved unchanged from chunksend/chunkctx"
#: #3687: כמה מחכים למחשב בנייה ששתק באמצע מעבר, מעל `lost_wait_seconds` ("המתנה למחשב שהתנתק"). היה `directchunk.SILENCE_GRACE_S`. הערכה, לא נמדד.
SILENCE_GRACE_S = 150
#: #3687 (הסעיף השני בגמור): כמה שניות אחרי שסבב ישיר נסגר (`closed` או `failed`) ממתינים לדיווח של מחשב הבנייה לפני שסוגרים את משימת המקור שלו.
#: המקבלים מדווחים לפני המקור לעיתים קרובות, והמקור שמתבשר על כשל הגל מדווח בעצמו; אחרי התקרה הוא לא יגיע. היה `direct_settle.SOURCE_SILENT_S` (#3791). לא נמדד.
SOURCE_SILENT_S = 120


def image_prep_s(compressed_bytes: int, base_s: float, floor_bps: int) -> float:
    """התקרה להכנת אימג' בגודל הזה: ``base_s`` ועוד שנייה לכל ``floor_bps`` בייטים דחוסים."""
    return base_s + max(0, compressed_bytes) / floor_bps


def source_silence_s(lost_s: float) -> float:
    """#3687: התקרה לשתיקת מחשב הבנייה באמצע מעבר: ``lost_s`` (``lost_wait_seconds``) ועוד ``SILENCE_GRACE_S``. מעבר שהמקור שלו שתק מעבר לה נכשל בשם
    (``directchunk.wait``); אין נפילה שקטה למנוע אחר (קבוצה ג'). הקוד של `app.py` מוסר אותה ל-`DirectChunks` כ-`silence`."""
    return lost_s + SILENCE_GRACE_S


def source_settle_s() -> float:
    """#3687: כמה שניות אחרי שסבב ישיר נסגר ממתינים לדיווח הסיום של מחשב הבנייה לפני שמשימת המקור שלו נסגרת בשם (``direct_settle``): ``SOURCE_SILENT_S``.
    הצד השני של אותה שתיקה ש-``source_silence_s`` מחזיקה: אותו מקום, בלי עותק בשרת הסבבים."""
    return SOURCE_SILENT_S


def prep_shadow(conn, wave_id: str, image_id: str, compressed_bytes: int, applied_s: float, *, base_s: float,
                floor_bps: int) -> None:
    """שורה אחת להכנת אימג' (גל או משיכה) בפתיחתה: התקרה שהמוח היה קובע מול התקרה שהקוד הקיים החיל. לא משנה דבר, ולעולם אינו זורק."""
    try:
        if veto.mode(conn) == veto.OFF:
            return
        brain_s = image_prep_s(compressed_bytes, base_s, floor_bps)
        memory.record(conn, mode="shadow", rule=RULE_PREP, point="index_prep", action=ACTION_PREP, verdict=WAIT,
                      reason=f"הכנת האימג' ממתינה עד {brain_s:.0f} ש' ({compressed_bytes / 1e9:.1f}GB דחוסים) ואז נכשלת בשם",
                      evidence=[f"key={wave_id}", f"image={image_id}", f"bytes={compressed_bytes}", f"base_s={base_s:g}",
                                f"floor_bps={floor_bps}", f"ceiling_s={brain_s:.0f}", f"applied_s={applied_s:.0f}",
                                f"agree={int(round(brain_s) == round(applied_s))}", f"source={PREP_SOURCE}"],
                      entity=("image", image_id), outcome=SHADOW_HE)
    except Exception:                                   # noqa: BLE001 -- מוח שנפל אינו מפיל הכנת אימג'
        log.exception("brain: the index preparation ceiling of %s was not recorded", image_id)


def relay_shadow(conn, round_id: str, task_id: str, timeout_s: float) -> None:
    """שורה אחת לסבב ישיר, בפתיחתו: כמה ממתינים למחשב הבנייה בבקשת חתיכות בודדות. הקוד הקיים מחיל את הערך שלו עד #3563."""
    try:
        if veto.mode(conn) == veto.OFF:
            return
        memory.record(conn, mode="shadow", rule=RULE_RELAY, point="direct_open", action=ACTION_RELAY, verdict=WAIT,
                      reason=f"בקשת חתיכות שמועברת למחשב הבנייה נכשלת (502) אחרי {timeout_s:g} ש' בלי תשובה",
                      evidence=[f"task={task_id}", f"timeout_s={timeout_s:g}", f"source={RELAY_SOURCE}"],
                      round_id=round_id, entity=("round", round_id), outcome=SHADOW_HE)
    except Exception:                                   # noqa: BLE001 -- מוח שנפל אינו מפיל פתיחת סבב
        log.exception("brain: the direct relay timeout of %s was not recorded", round_id)


def source_silence_shadow(conn, round_id: str, task_id: str, lost_s: float, grace_s: float, settle_s: float) -> None:
    """שורה אחת לסבב ישיר, בפתיחתו: שתי תקרות השתיקה של מחשב הבנייה יחד (#3687). באמצע מעבר: ``lost_s`` (``lost_wait_seconds``) ועוד
    ``grace_s``; אחרי שהסבב נסגר: ``settle_s``. הקוד הקיים מחיל את הערכים שלו עד #3563, ואין נפילה שקטה למנוע אחר (קבוצה ג')."""
    try:
        if veto.mode(conn) == veto.OFF:
            return
        ceiling = lost_s + grace_s
        memory.record(conn, mode="shadow", rule=RULE_SOURCE, point="direct_open", action=ACTION_SOURCE, verdict=WAIT,
                      reason=(f"מחשב בנייה ששתק באמצע מעבר נכשל אחרי {ceiling:g} ש' בלי דיווח; משימת המקור של סבב שנסגר"
                              f" נסגרת אחרי {settle_s:g} ש' בלי דיווח סיום"),
                      evidence=[f"task={task_id}", f"lost_s={lost_s:g}", f"grace_s={grace_s:g}", f"ceiling_s={ceiling:g}",
                                f"settle_s={settle_s:g}", f"source={SOURCE_SOURCE}"],
                      round_id=round_id, entity=("round", round_id), outcome=SHADOW_HE)
    except Exception:                                   # noqa: BLE001 -- מוח שנפל אינו מפיל פתיחת סבב
        log.exception("brain: the direct source silence ceiling of %s was not recorded", round_id)

#: כמה לחכות לדיווחי ``ended`` מעבר ל"המתנה למחשב שהתנתק" לפני שממשיכים בלעדיו (#3656, S7; היה `chunksend.ENDED_GRACE_S`). הסוכן מחזיק
#: מקלט שהזרם שלו השתתק ``lost + 120`` שניות (``WAIT_STREAM_STALL_S``, ``timing.sh``) ורק אז מדווח: תקרה קצרה מזו סוגרת מחיצה
#: לפני שמקלט שרק איבד את חבילת הסוף הספיק לומר מה יש לו. הערך לא השתנה.
ENDED_GRACE_S = 150
#: הורדה (`fetch`) שהקצב המצטבר שלה נמוך מהמהירות המינימלית לכונן במשך הזמן הזה ברצף נרשמת "איטית" -- **ואינה נכשלת** (#3170 מול #3295,
#: נדב 15/11, אפשרות ב'); והוא גם התקרה העליונה של חלון השתיקה (`stall_window_s`). #3656, S13, S8; היה `chunksend.FETCH_SLOW_S`. הערך לא השתנה.
FETCH_SLOW_S = 600
#: ההמתנה למקבלים **מהמחיצה השנייה והלאה** (#957, #3656 S6; היה `chunkctx.LATER_MAX_WAIT`). בראשונה כל המכונות מגיעות יחד מהרשת; לבאות כל
#: מכונה מגיעה כשסיימה **לכתוב** את הקודמת, ומגירה איטית מסיימת הרבה אחרי המהירה. הערך הוא `max(600, max_wait)`. לא השתנה.
LATER_MAX_WAIT = 600


def later_max_wait(max_wait: int) -> int:
    """S6: כמה שניות מחכים למקבלים של מחיצה שנייה ואילך: לא פחות מ-``LATER_MAX_WAIT`` ולא פחות מההמתנה של הראשונה."""
    return max(LATER_MAX_WAIT, max_wait)


def later_start_timeout(max_wait: int, start_timeout: float) -> int:
    """S6: ההמתנה של מחיצה שנייה ואילך כפי שההודעה לאדם נוקבת בה: ``later_max_wait`` ועוד זמן ההתחלה (מטל 13/11: 600 + 180 = 780)."""
    return later_max_wait(max_wait) + int(start_timeout)


def ended_ceiling_s(lost_s: float) -> float:
    """S7: כמה מחכים לדיווח ``ended`` של מעבר: ``lost_s`` (``lost_wait_seconds``) ועוד ``ENDED_GRACE_S``."""
    return lost_s + ENDED_GRACE_S


def stall_window_s(ceiling: float, gap: float) -> float:
    """S8 (#3149): כמה זמן בלי התקדמות מחכים להורדה: התקרה הקבועה, או פי שלושה מהפער הארוך ביותר שנמדד בה, הגדול מהם, ולא יותר מ-``FETCH_SLOW_S``."""
    return max(ceiling, min(3 * gap, FETCH_SLOW_S))


def wave_shadow(conn, wave_id: str, *, max_wait: float, start_timeout: float, lost_s: float) -> None:
    """שורה אחת לגל, כשהשידור מתחיל: חמש התקרות שמכריעות "הגל נכשל" (#3656: S6 התייצבות, S7 סוף מעבר, S8 שתיקה, S13 הורדה איטית) כפי
    שהמנוע מחיל אותן עכשיו. הערכים באים מהמוח והמנוע מבצע; מעבר ל-enforce, כלומר שהסף ישתנה, הוא אחרי הוכחה על ברזל ובשער #3563."""
    try:
        if veto.mode(conn) == veto.OFF:
            return
        first, later = int(max_wait) + int(start_timeout), later_start_timeout(int(max_wait), start_timeout)
        ended = ended_ceiling_s(lost_s)
        memory.record(conn, mode="shadow", rule=RULE_WAVE, point="wave_start", action=ACTION_WAVE, verdict=WAIT,
                      reason=(f"הגל נכשל כשאף מחשב לא מתייצב אחרי {first}s (מחיצה ראשונה) או {later}s (שנייה ואילך), כשאף מחשב לא מדווח סוף "
                              f"מעבר אחרי {ended:g}s, ומחשב שתק בהשלמה {FETCH_SLOW_S}s; הורדה איטית רק נרשמת"),
                      evidence=[f"wave={wave_id}", f"max_wait={max_wait:g}", f"start_timeout={start_timeout:g}", f"first_part_s={first}",
                                f"later_part_s={later}", f"lost_s={lost_s:g}", f"ended_grace_s={ENDED_GRACE_S}", f"ended_s={ended:g}",
                                f"fetch_slow_s={FETCH_SLOW_S}", f"source={WAVE_SOURCE}"],
                      round_id=wave_id, entity=("round", wave_id), outcome=SHADOW_HE)
    except Exception:                                   # noqa: BLE001 -- מוח שנפל אינו מפיל שידור
        log.exception("brain: the wave ceilings of %s were not recorded", wave_id)
