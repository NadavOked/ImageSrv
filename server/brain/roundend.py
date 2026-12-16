"""#3064, כלל 6 (K10), #3276: סוף סבב וכיבוי -- בצל.

**המקרים.** 4 מתוך 27 סבבים ב-DB של LabRoot (12-14/11) נשארו פתוחים, הארוך 7:21 שעות. משכפל "דלוק ומחכה ל'כבה'"
(#2031) נספר ב-`room._unseen` כמי שהגל ממתין לו: `_rewake` שולח לו WoL שש פעמים (הוא דלוק -- WoL לא יעשה דבר),
והסבב נכשל רק אחרי ``REWAKE_MAX × REWAKE_SECONDS + REWAKE_BOOT_SECONDS``. וב-#1721 (ברזל 18/10) ה-WoL של פתיחת הגל
נשלח בשנייה שבה המשכפל עוד היה בספירת הכיבוי, ונבלע.

**מה הכלל אומר** (על גל פתוח של סבב חדר עם בחירת משכפלים):

- ``ROUND_END`` / ``CLOSE`` -- **אין עבודה פתוחה**: כל משכפל שעוד יש לו מגירה לכתוב דלוק ומחכה ל"כבה". הוא לא
  יצטרף לפני לחיצה, ולכן הסבב היה נסגר בשם המשכפל. התוצאה: מה הקוד הקיים עשה ואחרי כמה זמן -- או שהעבודה
  נפתחה מחדש (המשכפל הצטרף). **#5213: לא לפני שעבר החלון שהקוד הקיים נותן למוחזק** (`silence.rewake_limit_s`, אותו
  ערך שמכשיל את הסבב ב-`judge_rewake`, #3912): "כבה" של מפעיל מחזיר את המשכפל, ובריצה l1 (10/12) הוא שוחרר 323ש' אחרי
  פתיחת הגל והסבב הצליח. עד שהחלון עובר K10 שותק (אין החלטה): ``HELD_WAVE/START_WITHOUT`` היה ממליץ להתחיל גל ריק,
  ואין מי שיצטרף אליו. גיל גל שלא נקרא אינו ראיה: אין סגירה.
- ``WAKE`` / ``DEFER`` -- ה-WoL של פתיחת הגל נשלח למשכפל **בתוך ספירת הכיבוי שלו** (`gui_end_poweroff_seconds`,
  ברירת מחדל 20ש'), כלומר נבלע: היה ממתין שהמשכפל יכבה. התוצאה: אחרי כמה זמן מהפתיחה הוא הצטרף (14ש' טיפוסי מול 32ש',
  ברזל 13/11) -- או מה קרה לגל.

- ``HELD_WAVE`` / ``WAIT`` או ``START_WITHOUT`` (#4064, הכרעת נדב 30/11: "משכפל תקוע על מסך כישלון מהגל הקודם: המוח מחליט ומציג הסבר, לא עוצר
  בשקט") -- משכפל שדלוק ומחכה ל"כבה" **והגל פתוח ויש לו עוד עבודה** (משכפל אחר לא מוחזק, עם מגירה לכתוב). בלי הכלל הזה הגל נראה "פתוח" ולא תקוע
  עד שתקרת ה-WoL החוזר מכשילה אותו בשם המשכפל (9 דקות ב-VM, 23/11). המוח אומר **בשמו** מי המשכפל, אילו דיסקים בעיה בו ולמה הוא לא יצטרף, ומה הוא
  ממליץ: ``WAIT`` כשיש עוד משכפל לא מוחזק שלא הצטרף (עוד מחכים לו), ``START_WITHOUT`` כשכל השאר כבר הצטרפו (להתחיל בלעדיו, או ללחוץ "כבה"
  ולפתוח סבב חדש). **המוח מציע ואינו פוסל** (נדב 16/11): ההחלטה היא של המפעיל. כשכל מי שנשאר מוחזק, ההחלטה היא ``ROUND_END/CLOSE`` שלמעלה,
  והסיבה שלה נושאת עכשיו גם את הדיסקים הבעייתיים. **המסך** שיציג את ההסבר במקום ברשימת ההחלטות עוד לא נבנה (צריך מוקאפ).

**מה לא משתנה** (נדב): המסך במשכפל. כשהכול ירוק -- צפצוף וכיבוי אחרי 20ש'; דיסק שנכשל -- אדום, המכונה לא נכבית
ומאפשרת להשלים. הכלל נוגע רק במה שהשרת עושה עם הסבב.

**צל בלבד.** סגירה וכיבוי בפועל הם שלב 5 ב-`server/brain/README.md` ("פעולות הרסניות"), ולכן גם ב-``enforce`` הכלל
רק רושם. המתג הוא ``brain_veto_mode``: ``off`` = לא מחושב ולא נרשם. **הכלל לעולם אינו זורק** אל `room.tick`.

**לא נמדד:** כמה זמן המשכפל נכבה אחרי שהספירה נגמרה. WoL באותו חלון אולי נבלע גם הוא; הכלל בודק את הספירה בלבד.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

from server.brain import memory, silence

log = logging.getLogger("imagesrv.brain")

RULE = "K10"
ROUND_END, WAKE = "ROUND_END", "WAKE"
CLOSE, DEFER = "CLOSE", "DEFER"
HELD_WAVE, WAIT, START_WITHOUT = "HELD_WAVE", "WAIT", "START_WITHOUT"       # #4064
OFF, ENFORCE = "off", "enforce"
SAY = "צל: הסבב לא נסגר ושום WoL לא נדחה -- הקוד הקיים ממשיך כרגיל"
SAY_HELD = "המוח מסביר ומציע, ואינו פוסל: הגל לא התחיל ולא נעצר בגללו, והקוד הקיים ממשיך כרגיל"   # #4064

#: #3321 (הגדרת "התאמה" ל-K10): מה **הקוד הקיים עשה** בסבב אחרי ההחלטה. נקבע ממצב הסבב ב-`room_rounds` (נכתב ב-`room.py`, לא במוח) ומהצטרפות המשכפל
#: (דיווח מהמכונה), ולא משדה שהמוח כתב. ``OLD_ENDED``: הסבב נסגר או נכשל (`failed`/`closing`/`closed`). ``OLD_WAITED``: הקוד הקיים המשיך להמתין והעבודה
#: חזרה (המשכפל הוחזק והצטרף). ``OLD_STARTED``: הגל יצא לדרך בלי שהמשכפל המוחזק הצטרף. ``OLD_CARRIED_ON``: הסבב נשאר פעיל בגל אחר. ``None`` = לא נקרא.
OLD_ENDED, OLD_WAITED, OLD_STARTED, OLD_CARRIED_ON = "ENDED", "WAITED", "STARTED", "CARRIED_ON"
_ROUND_ENDED = ("failed", "closing", "closed")


def old_match(action: str, verdict: str, old: str | None) -> bool | None:
    """#3321: פסק K10 מול מה שהקוד הקיים עשה בסבב -> ``True`` (התאים) / ``False`` (לא התאים) / ``None`` (לא נמדד). טהור, לעולם אינו זורק.

    - ``ROUND_END/CLOSE`` ("אין עבודה פתוחה, היה סוגר עכשיו"): התאים כשהקוד הקיים סגר או הכשיל את הסבב (`ENDED`); לא התאים כשהמשיך (עבודה חזרה,
      הגל יצא לדרך, או גל אחר נפתח).
    - ``HELD_WAVE/WAIT`` ("המשכפל המוחזק לא יצטרף, ועוד מחכים לאחרים"): התאים כשהקוד הקיים המשיך להמתין (`WAITED`); לא התאים כשהכשיל את הסבב (`ENDED`).
      גל שיצא לדרך הוא 'לא נמדד': ייתכן שהאחרים הצטרפו והמלצת ההמתנה הייתה נכונה בזמנה.
    - ``HELD_WAVE/START_WITHOUT`` ("כולם הצטרפו חוץ ממנו, מומלץ להתחיל בלעדיו"): התאים כשהגל יצא לדרך בלעדיו (`STARTED`); לא התאים כשהקוד הקיים המתין
      (`WAITED`) או הכשיל את הסבב (`ENDED`).
    - ``WAKE/DEFER``: **אין הגדרה.** הקוד הקיים שולח WoL ואינו רושם אם נבלע; ההצטרפות המאוחרת היא ניחוש לסף ("14ש' מול 32ש'" הוא מדידת ברזל של
      מקרה אחד), ולכן 'לא נמדד' (עיקרון 5ב: אין מספר בלי מקור).
    ``independent=True``: מצב הסבב וההצטרפות נכתבים בקוד הקיים ולא נקראים אל הפסק."""
    if old not in (OLD_ENDED, OLD_WAITED, OLD_STARTED, OLD_CARRIED_ON):
        return None
    if (action, verdict) == (ROUND_END, CLOSE):
        return old == OLD_ENDED
    if (action, verdict) == (HELD_WAVE, WAIT):
        return {OLD_WAITED: True, OLD_ENDED: False}.get(old)
    if (action, verdict) == (HELD_WAVE, START_WITHOUT):
        return old == OLD_STARTED
    return None


@dataclass(frozen=True)
class Cloner:
    """משכפל שנבחר לסבב, כפי שהגל הפתוח רואה אותו."""
    mac: str
    name: str                       # מה שהמפעיל רואה ("משכפל 2")
    fresh: bool                     # יש לו מגירה נבחרת שעוד לא נכתבה
    held: bool                      # דלוק ומחכה ל"כבה" (#2031)
    joined: bool                    # הצטרף לגל הפתוח
    done_gap_s: float | None = None     # כמה שניות אחרי הדיווח הסופי האחרון שלו נפתח הגל; None = אין דיווח כזה
    why: str = ""                   # #4064: הדיסקים שבגללם הוא מוחזק ("sdb: הכתיבה נכשלה"); ריק = לא נקרא או אין פירוט


@dataclass(frozen=True)
class Finding:
    action: str
    verdict: str
    target: str                     # MAC ב-WAKE; "round" ב-ROUND_END
    reason: str
    evidence: tuple[str, ...] = ()


def _why(held: list[Cloner]) -> str:
    """הדיסקים הבעייתיים של המוחזקים, לשילוב בסיבה: ``": sdb: הכתיבה נכשלה"``; ריק כשאין פירוט."""
    parts = [f"{c.name} {c.why}" if len(held) > 1 else c.why for c in held if c.why]
    return f": {'; '.join(parts)}" if parts else ""


def _held_wave(c: Cloner, later: list[Cloner]) -> Finding:
    """#4064: משכפל מוחזק בגל פתוח שיש בו עוד עבודה. ``WAIT`` כשעוד מחכים למשכפל שלא הצטרף, אחרת ``START_WITHOUT``."""
    problem = f" ({c.why})" if c.why else ""
    head = (f"{c.name} דלוק ומחכה ללחיצה על 'כבה'{problem} -- דיסק עם בעיה מהסבב הקודם. הוא לא יצטרף לגל לבד, ו-WoL לא יעיר אותו.")
    if later:
        names = ", ".join(x.name for x in later)
        return Finding(HELD_WAVE, WAIT, c.mac,
                       f"{head} הגל ממתין עוד ל{names}, ואינו נעצר בשקט. כשיצטרפו אפשר להתחיל בלי {c.name} ('התחל בכל זאת'),"
                       f" או ללחוץ 'כבה' בו (במחשב או בקונסולה). אם לא יוכרע, הקוד הקיים יכשיל את הסבב בשם {c.name} אחרי תקרת ה-WoL החוזר",
                       (f"held={c.name}", f"waiting_for={len(later)}", *([f"problems={c.why}"] if c.why else [])))
    return Finding(HELD_WAVE, START_WITHOUT, c.mac,
                   f"{head} כל שאר המשכפלים של הגל כבר הצטרפו. ממליץ להתחיל את הגל בלי {c.name} ('התחל בכל זאת'),"
                   f" או ללחוץ 'כבה' בו (במחשב או בקונסולה) ולפתוח סבב חדש. ההחלטה של המפעיל: המוח מציע ואינו פוסל."
                   f" אם לא יוכרע, הקוד הקיים יכשיל את הסבב בשם {c.name} אחרי תקרת ה-WoL החוזר",
                   (f"held={c.name}", "waiting_for=0", *([f"problems={c.why}"] if c.why else [])))


def judge(cloners: list[Cloner], end_s: int, wave_age_s: float | None = None) -> list[Finding]:
    """טהור. מה K10 אומר על גל פתוח. ``wave_age_s`` = כמה שניות עברו מאז שהגל נפתח (#5213); ``None`` = לא נקרא, ואין סגירה."""
    out = []
    work = [c for c in cloners if c.fresh and not c.held]
    held = [c for c in cloners if c.fresh and c.held and not c.joined]
    window = silence.rewake_limit_s()          # #5213: אותו חלון שהקוד הקיים נותן למוחזק לפני שהוא מכשיל את הסבב
    if held and not work:
        if wave_age_s is not None and wave_age_s >= window:
            names = ", ".join(c.name for c in held)
            out.append(Finding(ROUND_END, CLOSE, "round",
                               f"אין עבודה פתוחה: {names} דלוק ומחכה ללחיצה על 'כבה' (דיסק עם בעיה{_why(held)}) ולא יצטרף לגל."
                               f" עברו {wave_age_s:.0f}ש' מאז פתיחת הגל, מעבר לחלון של {window}ש' שהקוד הקיים נותן למוחזק."
                               " היה סוגר את הסבב עכשיו, בשם המשכפל -- לא שולח לו WoL שוב ושוב",
                               (*(f"held={c.name}" for c in held), f"wave_age_s={wave_age_s:.0f}", f"window_s={window}")))
    elif held:
        # #4064: יש עוד עבודה בגל, ולכן הוא לא נסגר -- אבל הוא גם לא "סתם פתוח": אומרים למה הוא ממתין, ומה מציעים
        later = [c for c in work if not c.joined]
        for c in held:
            out.append(_held_wave(c, later))
    for c in cloners:
        if c.joined or c.held or not c.fresh or c.done_gap_s is None or not 0 <= c.done_gap_s < end_s:
            continue
        out.append(Finding(WAKE, DEFER, c.mac,
                           f"ה-WoL של פתיחת הגל נשלח ל{c.name} {c.done_gap_s:.0f}ש' אחרי שסיים, בתוך ספירת הכיבוי"
                           f" ({end_s}ש'), ולכן נבלע. היה ממתין שהמשכפל יכבה ורק אז מעיר אותו",
                           (f"machine={c.name}", f"done_gap_s={c.done_gap_s:.0f}", f"end_poweroff_s={end_s}")))
    return out


#: ההחלטות הפתוחות של התהליך הזה: גל -> {"round", "rows": {(action, target): (מספר שורה, שעון מונוטוני, פסק)}}.
#: שרת שהופעל מחדש סוגר אותן כ"לא ידוע" (`memory._close_orphans`), ולכן אין צורך לשחזר אותן מה-DB.
_open: dict[str, dict] = {}


def _mode(conn) -> str:
    from server.brain import veto                # כמו ב-`budget.production`: המתג מגיע מהווטו
    return veto.mode(conn)


def forget() -> None:
    """לבדיקות: התהליך מתחיל בלי החלטות פתוחות."""
    _open.clear()


def _close(conn, wave_id: str, key: tuple[str, str], outcome: str, old: str | None = None) -> None:
    """התוצאה של החלטה פתוחה -- רק אם השורה באמת של K10 ושל הגל הזה ב-DB הזה (מספר שורה לבדו אינו ראיה).
    ``old`` = מה שהקוד הקיים עשה (`OLD_*`), וממנו ``matched`` (`old_match`); ``None`` = לא נמדד."""
    entry = _open.get(wave_id)
    if entry is None or key not in entry["rows"]:
        return
    row, at, verdict = entry["rows"].pop(key)
    if not entry["rows"]:
        _open.pop(wave_id, None)
    if row in {d["id"] for d in memory.decisions(conn, round_id=wave_id, rule=RULE, limit=64)}:
        memory.resolve(conn, [row], f"{outcome} ({max(time.monotonic() - at, 0):.0f}ש' אחרי ההחלטה)",
                       matched=old_match(key[0], verdict, old))


def observe(conn, *, round_id: str, wave_id: str, cloners: list[Cloner], end_s: int,
            wave_age_s: float | None = None) -> list[Finding]:
    """גל פתוח: שופט, רושם החלטה חדשה פעם אחת לגל, וסוגר את מה שהשתנה. לעולם אינו זורק."""
    try:
        mode = _mode(conn)
        if mode == OFF:
            return []
        found = judge(cloners, end_s, wave_age_s)
        keys = {(f.action, f.target) for f in found}
        verdicts = {(f.action, f.target): f.verdict for f in found}
        by_mac = {c.mac: c for c in cloners}
        for (action, target), (_row, _at, verdict) in list((_open.get(wave_id) or {}).get("rows", {}).items()):
            if action == ROUND_END and (action, target) not in keys:
                _close(conn, wave_id, (action, target), "העבודה נפתחה מחדש: משכפל הצטרף או סיים להחזיק", OLD_WAITED)
            elif action == WAKE and target in by_mac and by_mac[target].joined:
                _close(conn, wave_id, (action, target), f"{by_mac[target].name} הצטרף לגל")      # WAKE: אין הגדרה (`old_match`)
            elif action == HELD_WAVE and verdicts.get((action, target)) != verdict:
                c = by_mac.get(target)
                # הקוד הקיים רק ממתין: משכפל שהצטרף, או המלצה שהשתנתה כי האחרים הצטרפו, הם המתנה שהצליחה. "כבר אינו מוחזק" אינו החלטה שלו: לא נמדד
                old: str | None = OLD_WAITED
                if c is not None and c.joined:
                    what = f"{c.name} הצטרף לגל"
                elif (action, target) in verdicts:
                    what = f"ההמלצה השתנתה: {verdicts[(action, target)]}"
                else:
                    what, old = "המשכפל כבר אינו מוחזק בגל הזה", None
                _close(conn, wave_id, (action, target), what, old)
        # #4064: ל-HELD_WAVE החלטה לכל (משכפל, פסק): ההמלצה משתנה כשהאחרים מצטרפים (WAIT -> START_WITHOUT)
        recorded = {(d["action"], d["entity_key"] if d["action"] in (WAKE, HELD_WAVE) else "round",
                     d["verdict"] if d["action"] == HELD_WAVE else None)
                    for d in memory.decisions(conn, round_id=wave_id, rule=RULE, limit=64)} if found else set()
        for f in found:
            if (f.action, f.target, f.verdict if f.action == HELD_WAVE else None) in recorded:
                continue
            entity = ("machine", f.target) if f.action in (WAKE, HELD_WAVE) else ("round", round_id)
            row = memory.record(conn, mode=mode, rule=RULE, action=f.action, verdict=f.verdict, reason=f.reason,
                                evidence=f.evidence, round_id=wave_id, entity=entity)
            _open.setdefault(wave_id, {"round": round_id, "rows": {}})["rows"][(f.action, f.target)] = \
                (row, time.monotonic(), f.verdict)
            say = (SAY_HELD if f.action == HELD_WAVE else SAY) + (" (ל-K10 אין אכיפה לפני שלב 5)" if mode == ENFORCE else "")
            log.info("brain %s", json.dumps({"mode": mode, "rule": RULE, "action": f.action, "verdict": f.verdict,
                                              "round": wave_id, "target": f.target, "say": say,
                                              "reason": f.reason, "evidence": list(f.evidence)},
                                             ensure_ascii=False))
        return found
    except Exception:                           # noqa: BLE001 -- הסבב ממשיך גם כשהמוח נכשל
        log.exception("brain: K10 on %s failed", wave_id)
        return []


_STATE_HE = {"active": "עדיין פעיל", "closing": "בסגירה", "failed": "נכשל", "closed": "נסגר"}


def settle(conn, open_wave_id: str | None) -> None:
    """כל החלטה של גל שכבר אינו הגל הפתוח מקבלת את התוצאה שלה: מה הקוד הקיים עשה עם הסבב. לעולם אינו זורק."""
    for wave_id in [w for w in _open if w != open_wave_id]:
        try:
            round_id = _open[wave_id]["round"]
            row = conn.execute("SELECT state, failed_reason, wave_session_id FROM room_rounds WHERE id = ?",
                               (round_id,)).fetchone()
            old = None
            if row is None:
                what = "הסבב לא נמצא"
            elif row["state"] == "active" and row["wave_session_id"] == wave_id:
                what, old = "הגל יצא לדרך", OLD_STARTED
            elif row["state"] == "active":
                what, old = "הקוד הקיים פתח גל חדש", OLD_CARRIED_ON
            else:
                what = f"הקוד הקיים: הסבב {_STATE_HE.get(row['state'], row['state'])}" \
                       + (f" -- {row['failed_reason']}" if row["failed_reason"] else "")
                old = OLD_ENDED if row["state"] in _ROUND_ENDED else None
            for key in list(_open[wave_id]["rows"]):
                _close(conn, wave_id, key, what, old)
        except Exception:                       # noqa: BLE001
            log.exception("brain: K10 outcome of %s was not recorded", wave_id)
            _open.pop(wave_id, None)
