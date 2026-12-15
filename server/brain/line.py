"""#3064: המוח של פס הייצור -- מי נשאר דלוק (B24), מה המטרה (B38), ואיך עונים על משכפל שכבה (B42). **בצל.**

**B24 (G13), נדב 14/11:** "אם פתחתי סבב של 20 דיסקים, ויש לי 6 משכפלים עם 3 מגירות, השרת צריך להבין שאחד
המשכפלים צריך להישאר דלוק לעוד סיבוב, ואת השאר לכבות." ואיזה: "לפי השם שלו", כלומר לפי המספר. אחרי כל גל
של פס ייצור (`prodline.line_of`) שהיעד שלו עוד לא הושג, `power` אומר מי נשאר דלוק: המשכפלים לפי המספר, מהנמוך,
עד שהמגירות שלהם מכסות את מה שנשאר. משכפל מוחזק (#2031, דלוק ומחכה ל"כבה") אינו מועמד: הוא לא ייכבה וגם
לא יקבל דיסקים לפני לחיצה. מגירות שלא נקראו (0 או `None`) = **לא הוכרע**, בשם המשכפל -- לא "אפס מגירות".
התוצאה (בגל הבא): מי הצטרף לגל בפועל, מול מה שהמוח אמר.

**B38, נדב 14/11:** "המטרה ... הוא לא בוחר. השרת מחליט לבד, לפי כמות הדיסקים והמחשבים." `objective`: הסבב
נכנס בגל אחד (היעד לא גדול מהמגירות) = ``FASTEST_DISK`` -- אין גל הבא לחכות לו, וכל דיסק נכתב הכי מהר שהוא
יכול. יותר מגל אחד = ``MOST_PER_HOUR`` -- הגל בקצב של המהירים והאיטי משלים (#3295 ב'), ומשכפל שלא צריך נכבה
(B24). נרשם פעם אחת לסבב, כשהגל הראשון פתוח. **אף קוד עוד אינו צורך את המטרה**: היא נרשמת בלבד.

**B42:** בפס ייצור אין שאלות (D33 מוחלף בהחלטה). כשמשכפל שכבה באמצע הסבב חזר (`interrupt.on_rejoin`), המוח
אומר ``REWRITE``: הסבב ממשיך, ומה שלא הושלם נכתב שוב (K11, #3291, מחליט אם להמשיך מהנקודה או מההתחלה).
התוצאה: מה שהמפעיל ענה בפועל (`interrupt.answer`).

**צל בלבד** (שלב 5 ב-`server/brain/README.md`: כיבוי וסגירה הם פעולות הרסניות). גם ב-``enforce`` רק נרשם.
המתג הוא ``brain_veto_mode``; ``off`` = לא מחושב ולא נרשם. **אף פונקציה כאן אינה זורקת** אל הסבב.
"""

from __future__ import annotations

import json
import logging
import math
import sqlite3
import time
from collections.abc import Sequence
from dataclasses import dataclass

from server.brain import memory

log = logging.getLogger("imagesrv.brain")

RULE_POWER, RULE_LINE = "K10", "LINE"
POWER, OBJECTIVE, ANSWER = "LINE_POWER", "OBJECTIVE", "AUTO_ANSWER"
RELIGHT, WOL = "LINE_RELIGHT", "WOL"
KEEP, UNDECIDED = "KEEP", "UNDECIDED"
FASTEST_DISK, MOST_PER_HOUR = "FASTEST_DISK", "MOST_PER_HOUR"
REWRITE = "REWRITE"
OFF, ENFORCE = "off", "enforce"
SAY = "צל: אף משכפל לא נשאר דלוק ואף שאלה לא נענתה -- הקוד הקיים ממשיך כרגיל"


@dataclass(frozen=True)
class Cloner:
    mac: str
    name: str                       # מה שהמפעיל רואה ("משכפל 2")
    number: int | None              # המספר שלו (`machines.suffix`); None = אין מספר
    drawers: int | None             # כמה מגירות יש לו; None = לא נקרא
    held: bool = False              # דלוק ומחכה ל"כבה" (#2031)


@dataclass(frozen=True)
class Finding:
    verdict: str
    reason: str
    keep: tuple[str, ...] = ()      # MAC-ים
    evidence: tuple[str, ...] = ()


# --- הטהור --------------------------------------------------------------------------------------------------


def power(remaining: int, cloners: list[Cloner]) -> Finding:
    """B24: מי נשאר דלוק לגל הבא. לפי המספר מהנמוך (בלי מספר -- אחרונים, לפי השם), עד שהמגירות מכסות."""
    held = [c for c in cloners if c.held]
    ready = sorted((c for c in cloners if not c.held),
                   key=lambda c: (c.number is None, c.number if c.number is not None else 0, c.name, c.mac))
    evidence = [f"remaining={remaining}"] + [f"{c.name}:drawers={c.drawers if c.drawers else 'unread'}"
                                               for c in ready] + [f"held={c.name}" for c in held]
    keep, room = [], 0
    for c in ready:
        if room >= remaining:
            break
        if not c.drawers:
            return Finding(UNDECIDED, f"לא הוכרע: מספר המגירות של {c.name} לא נקרא, ולכן אי אפשר לדעת כמה"
                                      " משכפלים צריך", evidence=tuple(evidence))
        keep.append(c)
        room += c.drawers
    off = [c for c in ready if c not in keep]
    names = ", ".join(c.name for c in keep) or "אף אחד"
    short = f" -- גם כולם יחד ({room}) לא מכסים, ויידרש עוד גל" if room < remaining else ""
    reason = (f"נשארו {remaining} דיסקים: {names} נשאר דלוק ({room} מגירות){short}"
              + (f"; {', '.join(c.name for c in off)} היה נכבה" if off else "")
              + (f". {', '.join(c.name for c in held)} מוחזק (דיסק עם בעיה) ואינו נספר" if held else ""))
    return Finding(KEEP, reason, tuple(c.mac for c in keep), tuple(evidence))


def objective(target: int, drawers: int | None, cloners: int) -> Finding:
    """B38: המטרה של הסבב, לפי כמה דיסקים, כמה מגירות וכמה משכפלים."""
    evidence = (f"target={target}", f"drawers={drawers if drawers else 'unread'}", f"cloners={cloners}")
    if not drawers:
        return Finding(UNDECIDED, "לא הוכרע: מספר המגירות במשכפלים שנבחרו לא נקרא", evidence=evidence)
    waves = math.ceil(target / drawers)
    if waves <= 1:
        return Finding(FASTEST_DISK, f"{target} דיסקים נכנסים ב-{drawers} מגירות, בגל אחד: אין גל הבא לחכות לו,"
                                     " וכל דיסק נכתב הכי מהר שהוא יכול", evidence=evidence + ("waves=1",))
    return Finding(MOST_PER_HOUR, f"{target} דיסקים ב-{drawers} מגירות של {cloners} משכפלים = לפחות {waves} גלים:"
                                  " הכי הרבה דיסקים בשעה -- הגל בקצב המהירים והאיטי משלים (#3295 ב'),"
                                  " ומשכפל שלא צריך נכבה (B24)", evidence=evidence + (f"waves={waves}",))


# --- הרישום -------------------------------------------------------------------------------------------------


def _mode(conn) -> str:
    from server.brain import veto                # כמו ב-`roundend._mode`: המתג מגיע מהווטו
    return veto.mode(conn)


def _log(mode: str, rule: str, action: str, round_id: str, f: Finding) -> None:
    say = SAY + (" (לפס הייצור אין אכיפה לפני שלב 5)" if mode == ENFORCE else "")
    log.info("brain %s", json.dumps({"mode": mode, "rule": rule, "action": action, "verdict": f.verdict,
                                      "round": round_id, "keep": list(f.keep), "say": say, "reason": f.reason,
                                      "evidence": list(f.evidence)}, ensure_ascii=False))


def _open(conn, round_id: str, rule: str, action: str) -> list[dict]:
    return [d for d in memory.decisions(conn, kind="round", key=round_id, rule=rule, limit=64)
            if d["action"] == action and d["outcome_state"] == "open"]


def power_matches(verdict: str, said: list[str], joined_names: set[str]) -> bool | None:
    """#3321 (B24): מי שהמוח אמר שנשאר דלוק (``said``, בשמות) מול מי שהצטרף לגל הבא **בפועל** (`joined_names`, מה שהקוד הישן הדליק ואיפשר
    להצטרף): אותה קבוצה = התאים, קבוצה אחרת = לא התאים. ``UNDECIDED`` אינו קבוצה ("אף אחד") אלא "לא הוכרע", ולכן ``None``: לא נמדד."""
    if verdict != KEEP:
        return None
    return set(said) == set(joined_names)


def after_wave(conn, *, round_id: str, wave_id: str, remaining: int, cloners: list[Cloner],
               joined: set[str]) -> Finding | None:
    """גל של פס ייצור הסתיים. סוגר את ההחלטה של הגל הקודם (מי הצטרף לגל הזה בפועל), ואם נשאר מה לכתוב --
    מחליט מי נשאר דלוק לגל הבא. פעם אחת לגל (``point`` = הגל). לעולם אינו זורק."""
    try:
        mode = _mode(conn)
        if mode == OFF:
            return None
        names = {c.mac: c.name for c in cloners}
        came = ", ".join(sorted(names.get(m, m) for m in joined)) or "אף משכפל"
        for d in _open(conn, round_id, RULE_POWER, POWER):
            if d.get("point") == wave_id:
                continue
            said = [e[len("keep="):] for e in d.get("evidence") or [] if isinstance(e, str) and e.startswith("keep=")]
            came_names = {names.get(m, m) for m in joined}
            ok = power_matches(d.get("verdict") or "", said, came_names)
            match = "תואם" if set(said) == came_names else "לא תואם"
            memory.resolve(conn, [d["id"]], f"בגל הבא הצטרפו: {came} ({match} למה שהמוח אמר)", matched=ok)
        if remaining <= 0:
            return None
        if any(d.get("point") == wave_id for d in memory.decisions(conn, kind="round", key=round_id,
                                                                   rule=RULE_POWER, limit=64)):
            return None
        f = power(remaining, cloners)
        memory.record(conn, mode=mode, rule=RULE_POWER, action=POWER, verdict=f.verdict, reason=f.reason,
                      evidence=f.evidence + tuple(f"keep={names[m]}" for m in f.keep), point=wave_id,
                      round_id=round_id, entity=("round", round_id))
        _log(mode, RULE_POWER, POWER, round_id, f)
        return f
    except Exception:                           # noqa: BLE001 -- הסבב ממשיך גם כשהמוח נכשל
        log.exception("brain: B24 after %s failed", wave_id)
        return None


#: סבבים שהמטרה שלהם כבר נרשמה בתהליך הזה -- כדי לא לקרוא את ה-DB בכל דופק. אחרי אתחול נבדק שוב פעם אחת.
_decided: set[str] = set()


def forget() -> None:
    """לבדיקות: התהליך מתחיל בלי סבבים שהוכרעו."""
    _decided.clear()
    _settled.clear()
    _lit.clear()
    _refused.clear()


def decide_objective(conn, *, round_id: str, target: int, drawers: int | None, cloners: int) -> Finding | None:
    """B38: פעם אחת לסבב, כשהגל הראשון פתוח. לעולם אינו זורק."""
    if round_id in _decided:
        return None
    try:
        mode = _mode(conn)
        if mode == OFF:
            return None
        _decided.add(round_id)
        if any(d["action"] == OBJECTIVE
               for d in memory.decisions(conn, kind="round", key=round_id, rule=RULE_LINE, limit=64)):
            return None
        f = objective(target, drawers, cloners)
        memory.record(conn, mode=mode, rule=RULE_LINE, action=OBJECTIVE, verdict=f.verdict, reason=f.reason,
                      evidence=f.evidence, round_id=round_id, entity=("round", round_id),
                      outcome="נרשם בלבד: אף קוד עוד אינו צורך את המטרה")
        _log(mode, RULE_LINE, OBJECTIVE, round_id, f)
        return f
    except Exception:                           # noqa: BLE001
        log.exception("brain: B38 on %s failed", round_id)
        return None


def objective_match(verdict: str | None, waves) -> bool | None:
    """#3321 (B38): ``matched`` של המטרה. אף קוד ישן אינו צורך את המטרה, ולכן ההחלטה של הקוד הישן היא **כמה גלים הסבב ריץ בפועל**
    (`room_rounds.wave_number`, נכתב רק על ידי `room`): ``FASTEST_DISK`` ("גל אחד") התאים כשהסבב נגמר בגל אחד, ``MOST_PER_HOUR`` ("יותר מגל
    אחד") כשנגמר ביותר מאחד. ``UNDECIDED``, פסק זר או מספר גלים שאינו שלם חיובי = ``None``, לא נמדד. טהור, לעולם אינו זורק."""
    if isinstance(waves, bool) or not isinstance(waves, int) or waves < 1:
        return None
    if verdict == FASTEST_DISK:
        return waves == 1
    if verdict == MOST_PER_HOUR:
        return waves > 1
    return None


#: סבבים שהמטרה שלהם כבר נסגרה (נמדדה, או הוכרע שאינה נמדדת) בתהליך הזה.
_settled: set[str] = set()


def settle_objectives(conn) -> int:
    """#3321 (B38): לכל סבב שהמטרה שלו נרשמה בתהליך הזה, ושהסתיים -- ``matched`` לפי מספר הגלים שהוא ריץ. סבב שעוד פעיל נשאר לדופק הבא.
    **נמדד רק סבב שנסגר מעצמו** (יש לו ``room_done`` ביומן) **בלי מגירות שדולגו או בוטלו**: סבב שהמפעיל סגר מוקדם, שנכשל, או שמגירה
    שלו דולגה, נגמר במספר גלים שאינו מה שהמטרה חזתה, ולכן אינו ראיה (נשאר NULL). מחזיר כמה שורות התמלאו; לעולם אינו זורק."""
    filled = 0
    try:
        for round_id in [r for r in _decided if r not in _settled]:
            row = conn.execute("SELECT state, wave_number, skipped_serials, cancelled_serials FROM room_rounds WHERE id = ?",
                               (round_id,)).fetchone()
            if row is None or row["state"] in ("active", "closing"):
                continue                                    # עוד לא נקרא / עוד לא נגמר: הדופק הבא
            _settled.add(round_id)
            if row["state"] != "closed":
                continue
            done = conn.execute("SELECT 1 FROM journal WHERE round_id = ? AND event = 'room_done' LIMIT 1", (round_id,)).fetchone()
            if done is None or json.loads(row["skipped_serials"] or "[]") or json.loads(row["cancelled_serials"] or "[]"):
                continue
            def decide(rule: str, action: str, verdict: str, waves=row["wave_number"]) -> bool | None:   # waves bound now: the loop moves on
                return objective_match(verdict, waves) if (rule, action) == (RULE_LINE, OBJECTIVE) else None
            filled += memory.fill_matched(conn, round_id, decide)
    except Exception:                           # noqa: BLE001 -- הדופק ממשיך גם כשהמוח נכשל
        log.exception("brain: the B38 match was not written")
    return filled


def on_ask(conn, *, round_id: str, mac: str, name: str, incomplete: int) -> Finding | None:
    """B42: נרשמה שאלה על משכפל שכבה באמצע סבב של פס ייצור. המוח היה עונה לבד. לעולם אינו זורק."""
    try:
        mode = _mode(conn)
        if mode == OFF:
            return None
        f = Finding(REWRITE, f"בפס ייצור אין שאלות: {name} חזר, והסבב ממשיך -- {incomplete} דיסקים שלא הושלמו"
                             " נכתבים שוב (K11 מחליט אם מהנקודה או מההתחלה)",
                    evidence=(f"machine={name}", f"incomplete={incomplete}"))
        memory.record(conn, mode=mode, rule=RULE_LINE, action=ANSWER, verdict=f.verdict, reason=f.reason,
                      evidence=f.evidence, round_id=round_id, entity=("machine", mac))
        _log(mode, RULE_LINE, ANSWER, round_id, f)
        return f
    except Exception:                           # noqa: BLE001
        log.exception("brain: B42 on %s failed", round_id)
        return None


def on_answer(conn, *, round_id: str, choice: str, origin: str) -> None:
    """B42: המפעיל ענה. כל החלטה פתוחה של B42 בסבב מקבלת את התשובה בפועל. לעולם אינו זורק."""
    try:
        rows = [d["id"] for d in memory.decisions(conn, round_id=round_id, rule=RULE_LINE, limit=64)
                if d["action"] == ANSWER and d["outcome_state"] == "open"]
        if rows:
            same = "תואם" if choice == "rewrite" else "לא תואם"
            memory.resolve(conn, rows, f"המפעיל ענה {choice} ({origin}) -- {same} למה שהמוח היה עונה")
    except Exception:                           # noqa: BLE001
        log.exception("brain: B42 outcome on %s was not recorded", round_id)


# --- #3661 (B22): מי מקבל שם -- ההחלטה כאן, `rounds/prodline.py` מבצע -------------------------------------------------------

#: מצבי השורה בטבלת `prodline_disks` שההחלטה קוראת (התאומים של `prodline.QUEUED` / `RESERVED` / `FAILED`; טסט משווה).
QUEUED_ROW, RESERVED_ROW, FAILED_ROW = "queued", "reserved", "failed"
NAME = "NAME"
#: ``RESERVED_NAME``: השם ששמור למגירה הזו (דיסק שהוצא ממנה). ``NEXT_IN_QUEUE``: הראשון הפנוי בתור. ``UNNAMED``: אין שם פנוי, אבל
#: דיסק שנכשל (ושומר את שמו) השאיר מקום ביעד -- שורה חדשה **בלי שם** (נדב 15/11). ``NO_ROOM``: אין שם ואין מקום; הדיסק לא נכתב.
RESERVED_NAME, NEXT_IN_QUEUE, UNNAMED, NO_ROOM = "RESERVED_NAME", "NEXT_IN_QUEUE", "UNNAMED", "NO_ROOM"


@dataclass(frozen=True)
class Pick:
    verdict: str
    row: sqlite3.Row | None = None        # השורה שנבחרה (RESERVED_NAME, NEXT_IN_QUEUE); None ב-UNNAMED ו-NO_ROOM


def next_in_queue(rows: Sequence[sqlite3.Row]) -> sqlite3.Row | None:
    """הראשון הפנוי בתור: שם שעוד לא ניתן. דיסק שנכשל שומר את שלו, ולכן אינו חוזר לכאן."""
    return next((r for r in rows if r["state"] == QUEUED_ROW), None)


def pick_name(rows: Sequence[sqlite3.Row], mac: str, port: int | str, target: int | None) -> Pick:
    """B22: מה שם הדיסק שנכנס עכשיו לחריץ (``mac``, ``port``). קודם השם השמור לחריץ הזה, אחריו הראשון בתור; אין -- אם השורות שלא נכשלו
    עוד לא מכסות את ``target``, הדיסק נכתב בלי שם (ובמקום דיסק שנכשל), ואחרת נדחה. טהורה ולא זורקת על שורות תקינות; **מחליטה בכל מצב**
    (גם ``off``: המתג רק מכבה את הרישום), כי השם אינו פעולה הרסנית וההכרעה (נדב 15/11) קיימת."""
    for row in rows:
        if row["state"] == RESERVED_ROW and row["mac"] == mac and row["port"] == port:
            return Pick(RESERVED_NAME, row)
    queued = next_in_queue(rows)
    if queued is not None:
        return Pick(NEXT_IN_QUEUE, queued)
    if target is not None and sum(1 for r in rows if r["state"] != FAILED_ROW) < target:
        return Pick(UNNAMED)
    return Pick(NO_ROOM)


_NAME_SAY = {RESERVED_NAME: "השם ששמור למגירה הזו", NEXT_IN_QUEUE: "הראשון הפנוי בתור",
             UNNAMED: "אין שם פנוי, ודיסק שנכשל שומר את שמו והשאיר מקום ביעד: נכתב בלי שם (השם שבאימג' נשאר)",
             NO_ROOM: "אין שם פנוי ואין מקום ביעד: הדיסק לא נכתב"}


#: (סבב, serial) שנדחו ונרשמו כבר בתהליך הזה: הסוכן מדווח כל 2 שניות, ושורת "נדחה" לכל דיווח הייתה מציפה (כמו `prodline._TOLD_FULL`).
_refused: set[tuple[str, str]] = set()


def record_name(conn, *, round_id: str, mac: str, port: int | str, serial: str, pick: Pick) -> None:
    """שורה ב-``brain_decisions`` לכל דיסק שנכנס באמצע הסבב (B22): מי קיבל איזה שם ולמה; דיסק שנדחה -- פעם אחת. ``off`` אינו רושם. לעולם אינו זורק."""
    try:
        mode = _mode(conn)
        if mode == OFF:
            return
        if pick.verdict == NO_ROOM:
            if (round_id, serial) in _refused:
                return
            if len(_refused) >= 1024:
                _refused.clear()
            _refused.add((round_id, serial))
        name = pick.row["name"] if pick.row is not None else None
        reason = f"{_NAME_SAY[pick.verdict]}" + (f": {name}" if name else "")
        memory.record(conn, mode=mode, rule=RULE_LINE, point="B22", action=NAME, verdict=pick.verdict, reason=reason,
                      evidence=(f"machine={mac}", f"port={port}", f"serial={serial}", f"name={name if name else 'none'}"),
                      round_id=round_id, entity=("disk", serial), outcome="פס הייצור ביצע את ההכרעה (השם נקשר, או הדיסק נדחה)")
    except Exception:                           # noqa: BLE001 -- הסבב ממשיך גם כשהרישום נכשל
        log.exception("brain: B22 on %s was not recorded", round_id)


# --- #3916: משכפל שנכבה ועוד צריך אותו ---------------------------------------------------------------------------

#: WoL חוזר לאותו משכפל באותו גל: אותם ערכים של K-REWAKE (`silence.REWAKE_S` / `REWAKE_MAX`), ולא רשת שמוצפת.
RELIGHT_S, RELIGHT_MAX = 60, 6
RELIGHT_SAY = "צל: לא נשלח WoL -- הקוד הקיים ממשיך כרגיל"
#: (גל, MAC) -> שעון מונוטוני של ההדלקה האחרונה. בזיכרון בלבד: אחרי אתחול השרת ההמתנה מתחילה מחדש (הספירה ב-DB).
_lit: dict[tuple[str, str], float] = {}


def relight(conn, *, round_id: str, wave_id: str, remaining: int, cloners: list[Cloner], off: set[str],
            now: float | None = None) -> list[str]:
    """#3916 (נדב 20/11, #3897 הכרעה 2): בפס ייצור המשכפלים נשארים דולקים, ומי שנכבה **ועוד יש לו סבב** מודלק מחדש.
    "יש לו עוד סבב" = הוא ב-``keep`` של `power` (B24). משכפל שאינו ב-``keep`` לא מודלק, וגם לא מוחזק (#2031) ולא מי
    שלא נראה את מספר המגירות שלו (`UNDECIDED`: לא הוכרע, לא "אין לו").

    ``off`` = מי מהרשימה לא נראה מאז שהגל נפתח. מחזיר את מי ששולחים לו WoL **עכשיו**. ב-``shadow`` ההחלטה נרשמת
    פעם אחת למשכפל בגל, והרשימה ריקה: שום WoL לא יוצא. רק ב-``enforce`` יוצא WoL, עד ``RELIGHT_MAX`` לגל, אחת ל-
    ``RELIGHT_S`` שניות. לעולם אינו זורק."""
    try:
        mode = _mode(conn)
        if mode == OFF or remaining <= 0 or not off:
            return []
        f = power(remaining, cloners)
        if f.verdict != KEEP:
            return []
        names = {c.mac: c.name for c in cloners}
        at = time.monotonic() if now is None else now
        send = []
        for mac in f.keep:
            if mac not in off:
                continue
            sent = [d for d in memory.decisions(conn, kind="machine", key=mac, rule=RULE_LINE, limit=64)
                    if d["action"] == RELIGHT and d.get("point") == wave_id]
            if mode != ENFORCE and sent:
                continue
            if mode == ENFORCE and (len(sent) >= RELIGHT_MAX or at - _lit.get((wave_id, mac), -RELIGHT_S) < RELIGHT_S):
                continue
            reason = (f"{names[mac]} לא נראה מאז שהגל נפתח, והוא ב-keep של B24 (נשארו {remaining} דיסקים):"
                      f" עוד יש לו סבב, ולכן {'שולח' if mode == ENFORCE else 'היה שולח'} לו WoL")
            memory.record(conn, mode=mode, rule=RULE_LINE, action=RELIGHT, verdict=WOL, reason=reason,
                                evidence=(f"remaining={remaining}", f"machine={names[mac]}", f"attempt={len(sent) + 1}",
                                          *(f"keep={names[m]}" for m in f.keep)),
                                point=wave_id, round_id=round_id, entity=("machine", mac),
                                outcome="נשלח WoL" if mode == ENFORCE else RELIGHT_SAY)
            _log(mode, RULE_LINE, RELIGHT, round_id, Finding(WOL, reason, (mac,), f.evidence))
            if mode == ENFORCE:
                _lit[(wave_id, mac)] = at
                send.append(mac)
        return send
    except Exception:                           # noqa: BLE001 -- הסבב ממשיך גם כשהמוח נכשל
        log.exception("brain: relight on %s failed", wave_id)
        return []
