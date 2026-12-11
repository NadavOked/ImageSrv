"""ההגדרות הניתנות לכתיבה בקונסולה ואימות הערכים שלהן (#2594, פרוסה: `console/api.py`).

הגופים הועברו מ-`api.py` כפי שהם, בלי שינוי התנהגות. `api.py` מייבא את כל השמות בחזרה, ולכן `api.WRITE_SETTINGS`,
`api.BOOLEAN_SETTINGS`, `api.IDLE_REFUSAL_HE` ו-`api._validate_write_settings` ממשיכים לעבוד לכל קורא קיים.
המודול הוא עלה ביחס ל-`api`: הוא אינו מייבא אותו.
"""

from __future__ import annotations

import re

from fastapi import HTTPException

from server import auto_reboot
from server.agent import identity, readbackhash, timing as agent_timing, unknown_screen
from server.brain import budget as brain_budget, busy as brain_busy, completing as brain_completing, cpucap as brain_cpucap
from server.brain import drawerhold as brain_drawerhold, rateinputs as brain_rateinputs, scheduled_cast
from server.brain import shadowgate as brain_shadowgate, veto as brain_veto
from server.console import mfa as console_mfa
from server.console import remote_mode   # #3066
from server.interserver import source_routing, transfer_cap, transfer_parallel
from server.learn import netrate, server_cap, tuning as learn_tuning
from server.library import minfree
from server.net import igmp_querier
from server.usbstick import defaults as usb_defaults   # #3676
from server.system import community_models, model_share   # #2057: learning from other servers
from server.rounds import drive_rates, interrupt, room_names

#: נדב 18/10: ניתוק אוטומטי בחוסר פעילות. השדה נשאר בשניות (#1243, ברירת מחדל 600);
#: 0 = כבוי (אין ניתוק — העוגייה עדיין פגה ב-auth.TTL_SECONDS, ו-logout עובד), אחרת
#: דקות שלמות 1–1440. הקונסולה מציגה ושולחת דקות × 60 — בשום מקום בממשק לא שניות.
IDLE_SETTING = "console_idle_seconds"
IDLE_MAX_MINUTES = 1440
IDLE_REFUSAL_HE = (f"ניתוק בחוסר פעילות: 0 (כבוי) או מספר שלם של דקות 1–{IDLE_MAX_MINUTES}"
                   f" (בשניות: 60–{IDLE_MAX_MINUTES * 60}, כפולה של 60)")


def _idle_seconds(raw) -> int | None:
    """הערך שנשמר, או None לסירוב: 0, או כפולה של 60 בין 60 ל-1440×60."""
    if isinstance(raw, bool):
        return None
    try:
        n = int(str(raw).strip())
    except ValueError:
        return None
    if n == 0 or (60 <= n <= IDLE_MAX_MINUTES * 60 and n % 60 == 0):
        return n
    return None


WRITE_SETTINGS = {"recovery_require_login", "session_wait_seconds",
                  # נדב 18/10: חיוב MFA למנהלים — כבוי כברירת מחדל.
                  console_mfa.SETTING,
                  remote_mode.SETTING,   # #3066 (נדב 01/12): מצב שלט, כבוי כברירת מחדל
                  "console_idle_seconds", "class_deploy_enabled", "cloner_beep", "hdd_support",
                  "smart_check_enabled", "email_alerts_enabled",   # #3039 (נדב 01/12)
                  "secure_boot_db_update",   # #86: עדכון ה-UEFI db בשחזור -- דלוק, ואפשר לכבות
                  # #748: כפתור "עדכן" — כבוי כברירת מחדל (נדב, 16/09).
                  "update_enabled",
                  # #855: שומר הזהות (MAC + חכירת DHCP). חסר = דלוק; "false"
                  # מפורש בלבד מכבה, ו-`setting_change` רושם מי.
                  identity.SETTING,
                  # #447: תקרת הקצב הנלמדת. "false" — התקרה הקבועה בלבד.
                  drive_rates.SETTING,
                  # #2028 (נדב 23/10): למידה אוטומטית — כבוי כברירת מחדל.
                  learn_tuning.SETTING,
                  # #1354: מינימום GB פנויים במחיצת המערכת אחרי שחזור (0–500).
                  minfree.SETTING,
                  # סף מהירות הכתיבה (`writecheck_min_mbps`) יצא מההגדרות (נדב 14/11 בערב): הלמידה (LR5) היא שכותבת אותו.
                  interrupt.SETTING,   # #2528 (נדב 12/11): כמה דקות שאלה על משכפל שכבה באמצע סבב מחכה
                  # #3064 (שלב 2, נדב 14/11): המוח — מתג הווטו (off/shadow/enforce) והספים, עם ברירת מחדל כמו הגדרות הרשת.
                  *brain_veto.KEYS,
                  *brain_shadowgate.KEYS,   # #3563: ספי השער מצל לאכיפה (מינימום דגימות, אחוז הסכמה)
                  brain_budget.SETTING,   # #3064 (שלב 3, נדב 14/11): הגבול העליון של תקציב הרשת. 0 = נמדד מהכרטיס
                  brain_completing.SETTING,   # #3064 (B30): מתג, כבוי כברירת מחדל -- הורדה של חתיכות שלא תאמו בלבד. on/off
                  brain_drawerhold.SETTING,   # #2023 (נדב 15/11): השלמה מעכבת רק את המגירה שנפגעה. slow (ברירת המחדל, #3605) = מבצע רק דיסק שהמוח סימן איטי; off = רק רישום בצל
                  # #3977 (נדב 21/11): שני קלטי הקצב של מנוע החתיכות -- off / shadow (ברירת המחדל) / enforce; בלי שורה בקונסולה
                  brain_rateinputs.SETTING,
                  brain_busy.SETTING,   # #3668: הפסק של "עסוק" -- off / shadow (ברירת המחדל) / enforce; בלי שורה בקונסולה
                  scheduled_cast.SETTING,
                  brain_cpucap.SETTING,   # #3064 (K12, נדב 15/11): מחזיק פתיחת סבב כשהשרת עמוס. כבוי; בלעדיו ההכרעה רק נרשמת
                  # #1802 (נדב 04/11): מחשב UEFI לא רשום עולה מהדיסק אחרי N שניות (0 = כבוי). BIOS — לעולם לא (#345).
                  unknown_screen.SETTING,
                  # #1473: תקרת קצב להעברות בין אתרים, Mb/s (0 = ללא הגבלה).
                  transfer_cap.SETTING,
                  transfer_parallel.SETTING,   # #1233: כמה שרתי משנה מקבלים אימג' בו-זמנית (0 = בלי תור)
                  source_routing.ENABLED, source_routing.PRIMARY_LOCATION,   # #1233: ניתוב לפי מיקום
                  # #1864 (נדב 20/10): אימות מלא אחרי הכתיבה; כבוי = מדגם.
                  readbackhash.SETTING,
                  # #1972 (נדב 22/10): השרת כ-IGMP querier ברשת ההפצה. חסר = דלוק.
                  igmp_querier.SETTING,
                  model_share.SETTING,   # #2057: שיתוף דגמים מרצון, כבוי כברירת מחדל
                  community_models.SETTING,   # #2057: משיכה יומית של קובץ הקהילה, כבויה כברירת מחדל
                  # #2056/#2059 (מוקאפ 05, נדב 24/10): זמני ההמתנה והכיבוי האוטומטי.
                  *agent_timing.KEYS,
                  agent_timing.TAIL_SHRINK,   # #3262 (נדב 14/11): מתג, כבוי; בלי שורה בקונסולה
                  server_cap.SETTING,   # #3464: מתג, כבוי; בלי שורה בקונסולה. בלעדיו תקרת הדיסק רק נרשמת בצל
                  netrate.MARGIN_SETTING,   # #3600 (זאוס 18/11): פי כמה מהיר מהיציאה צריך להיות הרשת כדי להמליץ על יציאה אחרת. 1.1; בלי שורה בקונסולה
                  # #2786 (נדב 09/11): תבנית שמות המחשב בשיכפול — ריפוד וסיומת המרצה.
                  room_names.PAD_SETTING, room_names.INSTRUCTOR_SETTING,
                  *usb_defaults.KEYS,   # #3676 (m3676, scene 3): the clone stick's defaults when there is no server
                  auto_reboot.MODE, auto_reboot.TIME, auto_reboot.WEEKDAY}

BOOLEAN_SETTINGS = {
    scheduled_cast.SETTING: "המתנה למשכפלים לפני שידור",
    "recovery_require_login": "שחזור מהשרת בלי סבב דורש כניסה",
    console_mfa.SETTING: "חיוב אימות דו-שלבי למנהלים",
    remote_mode.SETTING: remote_mode.LABEL_HE,   # #3066
    "class_deploy_enabled": "הפצה לכיתה ממסך התחנה",
    "cloner_beep": "צלילי המשכפל ומחשב הבנייה",
    "smart_check_enabled": "בדיקת SMART לכל דיסק",   # #3039
    "email_alerts_enabled": "התראות במייל",   # #3039
    "hdd_support": "תמיכה ב-HDD",   # #3268 (נדב 14/11): כבוי = HDD רק כמקור, וכיעד "איטי" כבר בבדיקה בהכנסה
    "secure_boot_db_update": "הכשרת המחשב לאימג' בשחזור (עדכון UEFI db)",   # #86
    "update_enabled": "עדכון גרסה מהקונסולה",
    identity.SETTING: "אימות מחשבים לפי כתובת ה-DHCP",
    drive_rates.SETTING: "קצב שידור אוטומטי לפי הכוננים בחדר",
    learn_tuning.SETTING: "למידה אוטומטית של הרשת והמחשבים",
    server_cap.SETTING: server_cap.LABEL_HE,   # #3464
    agent_timing.TAIL_SHRINK: "הקטנת המחיצה האחרונה ביעד קטן עד 64MB",   # #3262
    brain_cpucap.SETTING: brain_cpucap.LABEL_HE,   # #3064 (K12)
}


def _setting_integer(raw: object, label: str, minimum: int,
                     maximum: int | None = None) -> str:
    """Canonical decimal integer accepted by the console's number controls."""
    if isinstance(raw, bool):
        value = None
    elif isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and re.fullmatch(r"0|-?[1-9][0-9]*", raw):
        value = int(raw)
    else:
        value = None
    if value is None or value < minimum or (maximum is not None and value > maximum):
        limit = f"{minimum}–{maximum}" if maximum is not None else f"{minimum} לפחות"
        raise HTTPException(400, f"{label}: מספר שלם, {limit}")
    return str(value)


def _validate_write_settings(body: dict) -> dict[str, str]:
    """Validate and normalize every generic writable setting before any write."""
    normalized: dict[str, str] = {}
    for key, value in body.items():
        if key in BOOLEAN_SETTINGS:
            if isinstance(value, bool):     # JSON true/false מלקוח API -- כמו "true"/"false" של הקונסולה
                value = "true" if value else "false"
            if value not in ("true", "false"):
                raise HTTPException(400, f"{BOOLEAN_SETTINGS[key]}: נדרש true או false")
            normalized[key] = value
        elif key == "session_wait_seconds":
            normalized[key] = _setting_integer(value, "המתנה מהמצטרף האחרון", 30)
        elif key == IDLE_SETTING:
            idle = _idle_seconds(value)
            if idle is None:
                raise HTTPException(400, IDLE_REFUSAL_HE)
            normalized[key] = str(idle)
        elif key == minfree.SETTING:
            gb = minfree.parse_gb(value)
            if gb is None:
                raise HTTPException(
                    400, f"מינימום מקום פנוי: מספר שלם 0–{minfree.MIN_FREE_GB_MAX}")
            normalized[key] = str(gb)
        elif key == unknown_screen.SETTING:
            secs = unknown_screen.parse(value)
            if secs is None:
                # #1802: הנוסח שנדב אישר (04/11), מילה במילה — אותו נוסח בחלון של הקונסולה.
                raise HTTPException(400, f"הערך חייב להיות בין 0 ל-{unknown_screen.MAXIMUM} שניות")
            normalized[key] = str(secs)
        elif key == transfer_cap.SETTING:
            mbps = transfer_cap.parse(value)
            if mbps is None:
                raise HTTPException(
                    400, f"הגבלת קצב בין אתרים: מספר שלם 0–{transfer_cap.MAXIMUM} (Mb/s)")
            normalized[key] = str(mbps)
        elif key == transfer_parallel.SETTING:
            parallel = transfer_parallel.parse(value)
            if parallel is None:
                raise HTTPException(
                    400, f"העברות במקביל: מספר שלם 0–{transfer_parallel.MAXIMUM} (0 = בלי תור)")
            normalized[key] = str(parallel)
        elif key == source_routing.ENABLED:
            on = igmp_querier.parse_setting(value)
            if on is None:
                raise HTTPException(400, "ניתוב לפי מיקום: true או false")
            normalized[key] = on
        elif key == source_routing.PRIMARY_LOCATION:
            place = source_routing.parse_location(value)
            if place is None:
                raise HTTPException(
                    400, f"מיקום: טקסט עד {source_routing.MAX_LOCATION} תווים, בלי תווי בקרה")
            normalized[key] = place
        elif key == netrate.MARGIN_SETTING:
            factor = netrate.parse_margin(value)
            if factor is None:
                raise HTTPException(400, f"{netrate.LABEL_HE}: מספר {netrate.MARGIN_RANGE[0]:g}–{netrate.MARGIN_RANGE[1]:g}, עד שתי ספרות אחרי הנקודה")
            normalized[key] = f"{factor:g}"
        elif key == readbackhash.SETTING:
            full = readbackhash.parse_setting(value)
            if full is None:
                raise HTTPException(400, "אימות מלא אחרי הכתיבה: true או false")
            normalized[key] = full
        elif key == igmp_querier.SETTING:
            querier = igmp_querier.parse_setting(value)
            if querier is None:
                raise HTTPException(400, "IGMP querier: true או false")
            normalized[key] = querier
        elif key == model_share.SETTING:
            shared = igmp_querier.parse_setting(value)
            if shared is None:
                raise HTTPException(400, "שיתוף דגמים מרצון: true או false")
            normalized[key] = shared
        elif key == community_models.SETTING:
            learn = igmp_querier.parse_setting(value)
            if learn is None:
                raise HTTPException(400, "למידה מהקהילה: true או false")
            normalized[key] = learn
        elif key == interrupt.SETTING:
            minutes = interrupt.parse(value)
            if minutes is None:
                raise HTTPException(
                    400, f"{interrupt.LABEL_HE}: מספר שלם של דקות, {interrupt.MINIMUM}–{interrupt.MAXIMUM}")
            normalized[key] = str(minutes)
        elif key == brain_veto.SETTING:
            veto_mode = brain_veto.parse_mode(value)
            if veto_mode is None:
                raise HTTPException(400, f"{brain_veto.LABELS_HE[key]}: off, shadow או enforce")
            normalized[key] = veto_mode
        elif key == brain_busy.SETTING:
            busy_mode = brain_veto.parse_mode(value)   # #3668: אותן שלוש מילים של מתג הווטו
            if busy_mode is None:
                raise HTTPException(400, f"{brain_busy.LABEL_HE}: off, shadow או enforce")
            normalized[key] = busy_mode
        elif key == brain_rateinputs.SETTING:
            inputs_mode = brain_veto.parse_mode(value)   # #3977: אותן שלוש מילים של מתג הווטו
            if inputs_mode is None:
                raise HTTPException(400, f"{brain_rateinputs.LABEL_HE}: off, shadow או enforce")
            normalized[key] = inputs_mode
        elif key == brain_completing.SETTING:
            if value not in ("on", "off"):
                raise HTTPException(400, "אימות והורדה של חתיכות שלא תאמו: on או off")
            normalized[key] = value
        elif key == brain_drawerhold.SETTING:
            hold = brain_drawerhold.parse_mode(value)
            if hold is None:
                raise HTTPException(400, f"{brain_drawerhold.LABEL_HE}: off, slow או on")
            normalized[key] = hold
        elif key in brain_shadowgate.KEYS:
            bounds = (brain_shadowgate.SAMPLES_RANGE if key == brain_shadowgate.SAMPLES_SETTING
                      else brain_shadowgate.AGREEMENT_RANGE)
            number = brain_shadowgate.parse(value, bounds)
            if number is None:
                raise HTTPException(400, f"{brain_shadowgate.LABELS_HE[key]}: מספר שלם {bounds[0]}–{bounds[1]}")
            normalized[key] = str(number)
        elif key == brain_budget.SETTING:
            ceiling = brain_budget.parse_ceiling(value)
            if ceiling is None:
                low, high = brain_budget.CEILING_RANGE
                raise HTTPException(400, f"{brain_budget.LABEL_HE}: מספר שלם של Mbps, {low}–{high}, או 0 לנמדד מהכרטיס")
            normalized[key] = str(ceiling)
        elif key in agent_timing.KEYS:
            seconds = agent_timing.parse(key, value)
            if seconds is None:
                _default, low, high = agent_timing.RANGES[key]
                raise HTTPException(400, f"{agent_timing.LABELS[key]}: מספר שלם של שניות, {low}–{high}")
            normalized[key] = str(seconds)
        elif key in usb_defaults.KEYS:
            usb_value = usb_defaults.parse(key, value)
            if usb_value is None:
                raise HTTPException(400, f"{usb_defaults.LABELS_HE[key]}: ערך לא תקין")
            normalized[key] = str(usb_value)
        elif key == auto_reboot.MODE:
            if not isinstance(value, str) or value not in auto_reboot.MODES:
                raise HTTPException(400, "הפעלה מחדש אוטומטית: מצב לא מוכר")
            normalized[key] = value
        elif key == auto_reboot.TIME:
            if auto_reboot.parse_time(value) is None:
                raise HTTPException(400, "שעת הפעלה מחדש: נדרש HH:MM")
            normalized[key] = value
        elif key == auto_reboot.WEEKDAY:
            day = auto_reboot.parse_weekday(value)
            if day is None:
                raise HTTPException(400, "יום הפעלה מחדש: מספר שלם 0–6")
            normalized[key] = str(day)
        elif key == room_names.PAD_SETTING:
            if room_names.parse_pad(value) is None:
                raise HTTPException(400, f"ריפוד שמות המחשב: מספר שלם {room_names.PAD_MIN}–{room_names.PAD_MAX}")
            normalized[key] = str(room_names.parse_pad(value))
        elif key == room_names.INSTRUCTOR_SETTING:
            if room_names.parse_instructor(value) is None:
                raise HTTPException(400, "סיומת המרצה: רק אותיות באנגלית וספרות, "
                                         f"1–{room_names.INSTRUCTOR_MAX} תווים")
            normalized[key] = value
        else:  # WRITE_SETTINGS and this validator must stay exhaustive together.
            raise RuntimeError(f"missing settings validator: {key}")
    return normalized
