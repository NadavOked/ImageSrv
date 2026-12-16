"""#3655 (אפיק #3653, הכרעת נדב 18/11): הקצב שהדיסקים נדרשים לכתוב (S3) וגבולות הבקר של השולח (S4). המוח מחליט, והמנוע מבצע.

עד כאן שני החישובים ישבו ב-`chunksend.py` (`_write_base`, `feedback_bounds`, `feedback_grow_cap`), ולצידם שלישי ב-`chunk_rate.py`
(K8) שבנה את הקצב מעל מה שהם חישבו: "מקום אחד מחליט" (נדב: "לא להשאיר חישוב קצב מקביל 'כגיבוי'"). עכשיו המרווח, מי נספר ומה
הגבולות כאן, ובמנוע נשארו **איסוף העובדות** (מה כל דיסק מדד בבדיקת הכתיבה, מה ההיסטוריה שלו) ו**ביצוע התוצאה** (הדגלים של
`chunkcast send`). אין בשרת עותק של המרווח ושל מכפיל הגג.

| נקודה (מיפוי 18/11) | כלל | מה מוחלט | מי מבצע |
|---|---|---|---|
| S3 `ChunkEngine._write_base` | ``K-WRITE`` | `--write-kbps`: האיטי שנמדד × ``MARGIN``, לא פחות מהרצפה; דיסק שפיגר בגל קודם לא נספר (כל עוד יש דיסק בלי היסטוריה) | `_write_base`: מעביר ל-K8 (`chunk_rate.write_rate`) ולשולח |
| S4 `feedback_bounds`, `feedback_grow_cap` | ``K-RATE-BOUNDS`` | `--rate-min` / `--rate-max` / `--rate-cap` של הבקר בתוך הגל | `_command`: כותב את הדגלים |

**מצב.** כמו שאר כללי "המוח מחליט, השרת מבצע" (`silence.py`): ``shadow`` (ברירת המחדל) ו-``enforce`` רושמים כל החלטה ב-
``brain_decisions`` עם הראיות; ``off`` מחליט ואינו רושם. **הספים לא השתנו** (0.9, פי 2, אותן השוואות), ולכן ההתנהגות זהה לזו של
לפני #3655. K8 (`chunk_rate.write_rate`) ממשיך להחליט על ה-`--write-kbps` הסופי, מעל הבסיס שכאן: זו השרשרת "חוש -> כלל -> `--write-kbps`
-> ביצוע" בלי חישוב בצד.

**אין החלטה = הרצפה** (עיקרון 1 ו-5): כלל שנפל מחזיר ``None``, והמנוע שם את הרצפה (המהירות המינימלית לכונן, הערך שהגל כבר מחויב
אליו) ואינו מחשב דבר בעצמו. הכשל נרשם בלוג, ושורת ``brain_decisions`` אחת לכל (כלל, גל) בתהליך.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace

from server.brain import memory, silence
from server.brain.silence import Call

log = logging.getLogger("imagesrv.brain")

RULE_BASE, RULE_BOUNDS = "K-WRITE", "K-RATE-BOUNDS"
POINT_BASE, POINT_BOUNDS = "S3", "S4"
ACTION_BASE, ACTION_BOUNDS = "WRITE_BASE", "FEEDBACK_BOUNDS"
#: ``PACE``: בדיקה קבעה את הקצב; ``FLOOR``: רצפה של דיסק בלי בדיקה קבעה את הקצב, או שאין דיסקים; ``SET``: הגבולות נקבעו.
PACE, FLOOR, SET = "PACE", "FLOOR", "SET"

#: S3, T4: המרווח מתחת למה שדיסק נמדד. נגזר מ-`drive_rates.MARGIN` (אותם 10% של סף הקצב); הערכה, לא מדידה. K8
#: (`chunk_rate`) מחיל אותו על מה שדיסק כתב בגל שפיגר בו, ולכן הערך כאן ולא עותק שני.
MARGIN = 0.9
#: S4, #3512: פי כמה מהבסיס הבקר רשאי להעלות את קצב הכתיבה בתוך הגל. הבקר עצמו הוא השומר (מאט כשהתור של מקלט גדל), ו-`--kbps`
#: נשאר תקרת החוט. #3520 (ברזל 16/11): המקסימום ש-K8 למד רק מרחיב את החדר ואינו מצמצם אותו. נגזר: ניחוש מנומק, לא נמדד.
RATE_MAX_FACTOR = 2
#: kbit/s לכל MB/s של `--write-kbps` (8 × 1000).
KBPS_PER_MBS = 8000
#: #3803: המקסימום ש-`chunkcast` מקבל ב-`--rate-min`/`--rate-max`/`--rate-cap` (`cc_num(v, 1, 100000000, ...)` ב-`agent/chunkcast.c`).
#: מעליו השולח מסרב ביציאה 2 והגל נכשל, ולכן ההחלטה אינה מוציאה מספר גדול ממנו. הערך הוא עותק של הקבוע ב-C; טסט קורא אותו משם.
CHUNKCAST_RATE_LIMIT = 100_000_000


@dataclass(frozen=True)
class BaseCall(Call):
    """``kbps``: ה-`--write-kbps` (בסיס, לפני הלולאה של K8). ``counted``: ה-serial שהבדיקה שלהם קבעה אותו. ``left_out``: מי שלא
    נספר, serial -> (בדיקת הכתיבה שלו ב-MB/s, מה שכתב בגל שפיגר בו ב-MB/s, הגל)."""
    kbps: int = 0
    counted: tuple[str, ...] = ()
    left_out: tuple = ()
    #: כל הדיסקים פיגרו בעבר, ולכן כולם נספרו (האיטי קובע) -- ולא הוחרגו.
    all_behind: bool = False
    #: #3822: הרצפה גברה על המדידה (האיטי × ``MARGIN`` נמוך ממנה). ``measured_mbs``: מה שהמדידה הייתה נותנת (MB/s), או ``None``.
    clamped: bool = False
    measured_mbs: int | None = None
    floor_mbs: int = 0
    #: #3321: מספר שורת ה-``brain_decisions`` של ההחלטה (``None`` = לא נרשמה), בשביל `settle_match` אחרי שהמנוע מחיל את הקצב הסופי.
    row: int | None = None


@dataclass(frozen=True)
class BoundsCall(Call):
    """``low``/``high``: `--rate-min` / `--rate-max`. ``cap``: `--rate-cap`, או ``None`` (לא נשלח)."""
    low: int = 0
    high: int = 0
    cap: int | None = None


# --- S3 ----------------------------------------------------------------------------------------------------------------


def probe_kbps(probes: Sequence[int | None], floor_mbs: int) -> int:
    """טהור. `--write-kbps` מבדיקת הכתיבה לבדה: הבדיקה האיטית × ``MARGIN``, לא מתחת לרצפה (MB/s); בדיקה שלא נמדדה (``None``)
    או שאין בדיקה כלל = הרצפה. `ChunkEngine._write_base` והחיזוי של K3 (`brain.waveeta`, #3599: `--rate-max` הוא פי ``RATE_MAX_FACTOR``
    מזה) קוראים את אותו מספר מכאן."""
    measured = [v for v in probes if v is not None]
    if not probes or len(measured) != len(probes):
        return floor_mbs * KBPS_PER_MBS
    return max(floor_mbs, int(min(measured) * MARGIN)) * KBPS_PER_MBS


def pace_kbps(measured: list[tuple[str, int | None]], floor_mbs: int, floors: dict[str, int] | None = None) -> tuple[int, int]:
    """טהור. #3828: `--write-kbps` מבדיקות הכתיבה כשלכל דיסק רצפה משלו (``floors``: serial -> MB/s, ל-HDD: ציפיית K-FLOOR). כל דיסק נותן
    max(הרצפה שלו, בדיקתו × ``MARGIN``) והאיטי קובע. בלי ``floors`` (או דיסק שאינו בהם) הרצפה היא ``floor_mbs``, וזה בדיוק `probe_kbps`
    (מינימום של מקסימום = מקסימום של מינימום, כי שניהם מונוטוניים). מחזיר (kbps, הרצפה של הדיסק שקבע).
    דיסק בלי בדיקה תורם רק את הרצפה שלו; כשאין דיסקים, ``floor_mbs`` קובע."""
    mbps, floor, _probe = _pace(measured, floor_mbs, floors)
    return mbps * KBPS_PER_MBS, floor


def _pace(measured: list[tuple[str, int | None]], floor_mbs: int,
          floors: dict[str, int] | None) -> tuple[int, int, int | None]:
    floors = floors or {}
    candidates = []
    for serial, check in measured:
        floor = floors.get(serial, floor_mbs)
        probe = int(check * MARGIN) if check is not None else None
        candidates.append((floor if probe is None else max(floor, probe), floor, probe))
    return min(candidates, key=lambda c: (c[0], c[1], c[2] if c[2] is not None else -1), default=(floor_mbs, floor_mbs, None))


def left_out(measured: list[tuple[str, int | None]], history: dict[str, tuple[int, str]],
             floor_mbs: int) -> dict[str, tuple[int | None, tuple[int, str]]]:
    """טהור. הדיסקים של ``measured`` (זוגות serial, MB/s של הבדיקה) שאינם קובעים את הקצב של הגל -> {serial: (הבדיקה שלו, ההיסטוריה
    שלו)}. ``history``: serial -> (ה-MB/s שכתב בגל חתיכות קודם שפיגר בו, אותו גל), רק לדיסק שיש לו.

    דיסק עם היסטוריה אינו נספר (נדב 15/11, #3295: "ההפצה בקצב של הדיסקים המהירים. האיטי מפספס חתיכות ומשלים אותן אחר כך") -- כל עוד
    נשאר דיסק בלי היסטוריה שקובע את הקצב. כשלכל דיסק יש היסטוריה, "כולם פיגרו: האיטי קובע" טועה כשפיגור פעם אחת אינו איטיות
    (ברזל 18/11, R1: APS שכתב 48MB/s ו-Samsung שכתב 248MB/s בגל ישן שפספס בו שיהוק): דיסק שהתקרה שלו (מה שכתב × ``MARGIN``) לא
    מתחת לקצב של הבדיקה האיטית בגל עומד בו וסופר, ורק מי שמתחתיו מוחרג. כשאין כזה, כולם מוחזרים: החיתוך האמיתי כשכולם פיגרו נשאר."""
    got = {s: history[s] for s, _v in measured if s in history}
    if not got or any(s not in got for s, _v in measured):
        return {s: (v, got[s]) for s, v in measured if s in got}
    pace = probe_kbps([v for _s, v in measured], floor_mbs)
    return {s: (v, got[s]) for s, v in measured if int(got[s][0] * KBPS_PER_MBS * MARGIN) < pace}


def judge_base(measured: list[tuple[str, int | None]], history: dict[str, tuple[int, str]], floor_mbs: int, *,
               round_id: str = "", floors: dict[str, int] | None = None) -> BaseCall:
    """טהור. הבסיס של `--write-kbps` לשיכפול של מחיצה: ``PACE`` אם בדיקה קבעה, או ``FLOOR`` אם הרצפה קבעה בהיעדר בדיקה."""
    base = (RULE_BASE, POINT_BASE, ACTION_BASE)
    # #3828: ``floor`` הוא הגלובלי; ``floor[serial]`` הוא של הדיסק (ל-HDD: הציפייה שלו, K-FLOOR) -- רק מי ששונה מהגלובלי נרשם
    floors = {s: f for s, f in (floors or {}).items() if any(s == m for m, _v in measured)}
    evidence = [f"floor={floor_mbs}MB/s", f"margin={MARGIN:g}",
                *(f"floor[{s}]={f}MB/s" for s, f in floors.items() if f != floor_mbs),
                *(f"check[{s}]={'?' if v is None else v}MB/s" for s, v in measured)]
    complete = all(v is not None for _s, v in measured)
    behind = left_out(measured, history, floor_mbs) if complete else {}
    fast = [(s, v) for s, v in measured if s not in behind]
    eligible = fast or measured
    mbps, pace_floor, measured_mbs = _pace(eligible, floor_mbs, floors)
    kbps = mbps * KBPS_PER_MBS
    if measured_mbs is None:
        why = "אין בדיקת כתיבה שנמדדה" if not measured else "בדיקת כתיבה אחת לפחות לא נמדדה: לא מנחשים לה מספר"
        return BaseCall(*base, FLOOR, round_id, f"{why}: הרצפה ({pace_floor}MB/s)", tuple(evidence), kbps=kbps, floor_mbs=pace_floor)
    evidence += [f"behind[{s}]=check {v}MB/s, wrote {h[0]}MB/s in {h[1]}" for s, (v, h) in behind.items()]
    who = f"{len(eligible)} מתוך {len(measured)} דיסקים נספרו" + (", כולם פיגרו בעבר (האיטי קובע)" if behind and not fast else "")
    probe_disk = "בדיקת הדיסק שקבע את הקצב" if any(f != floor_mbs for f in floors.values()) else "הדיסק האיטי שנספר"
    clamped = measured_mbs < pace_floor
    if clamped:
        evidence += ["clamped=floor", f"measured={measured_mbs}MB/s"]
        how = f"הרצפה ({pace_floor}MB/s) גברה על המדידה ({probe_disk} × {MARGIN:g} = {measured_mbs}MB/s)"
    else:
        how = f"{probe_disk} × {MARGIN:g}, לא מתחת לרצפה ({pace_floor}MB/s)"
    return BaseCall(*base, PACE, round_id, f"{kbps / KBPS_PER_MBS:g}MB/s: {how}; {who}",
                    tuple(evidence), kbps=kbps, counted=tuple(sorted(s for s, _v in eligible)) if complete else (),
                    left_out=tuple((s, v, h[0], h[1]) for s, (v, h) in behind.items()), all_behind=bool(behind) and not fast,
                    clamped=clamped, measured_mbs=measured_mbs if clamped else None, floor_mbs=pace_floor)


def decide_base(conn, measured, history, floor_mbs: int, *, round_id: str, part: int,
                floors: dict[str, int] | None = None) -> BaseCall | None:
    """S3. נרשם ב-``brain_decisions`` לפני הביצוע. ``None`` = המוח נכשל: אין החלטה, והמנוע שם את הרצפה. לעולם אינו זורק."""
    try:
        call = judge_base(measured, history, floor_mbs, round_id=round_id, floors=floors)
    except Exception as exc:                    # noqa: BLE001 -- לא ידוע אינו "תקין": הרצפה, והכשל נרשם
        log.exception("brain: %s of %s failed", RULE_BASE, round_id)
        if conn is not None:
            silence.undecided(conn, RULE_BASE, POINT_BASE, ACTION_BASE, round_id, f"{type(exc).__name__}: {exc}")
        return None
    if conn is not None:
        rows = silence.record(conn, [Call(call.rule, call.point, call.action, call.verdict, round_id, f"מחיצה {part}: {call.reason}",
                                          (*call.evidence, f"part={part}"))], round_id=round_id, entity_kind="round")
        # #3750: הבסיס נמסר למנוע (`_write_base` מחזיר אותו מיד); K8 רשאי לשנות אותו אחר כך, ולכן "נמסר" ולא "נכתב לפקודה"
        silence.settle(conn, rows.get(round_id), f"הבסיס נמסר למנוע השליחה: --write-kbps {call.kbps} (K8 רשאי לשנות אותו אחר כך)")
        call = replace(call, row=rows.get(round_id))
    return call


def old_match(base_kbps: object, applied_kbps: object, ruled: object) -> bool | None:
    """#3321: ההתאמה של K-WRITE לקוד הישן -- **ההחלטה הסופית של המנוע על ה-`--write-kbps` של המחיצה** מול הבסיס שהמוח אמר.

    החישוב הישן של הבסיס (`_write_base` לפני #3655) הוצא מהשרת באפס שינוי התנהגות, ולכן אין בשרת ערך ישן שמחושב לבסיס. מה שהקוד הישן
    **כן** מחליט הוא הקצב שיוצא לשולח: K8 (`chunk_rate.write_rate`, enforce) קורא את הבסיס ומחזיר את הקצב הסופי (`ruled`: התווית שלו).
    ``True`` = הקצב שהמנוע החיל שווה לבסיס של המוח (K8 השאיר אותו); ``False`` = K8 החיל קצב אחר (הבסיס של המוח לא היה הקצב שיצא).

    **לא נמדד (``None``):** ``ruled`` ריק -- K8 לא ענה (למידה כבויה, גל ישיר, אין דיסק שבדיקתו קבעה, או שנפל; הקצב הסופי הוא הבסיס
    **מעצם הבנייה**, וזה לא ראיה), וערך שאינו מספר שלם חיובי באחד הצדדים. K8 שענה `PROBE` על אותו קצב נושא תווית ריקה ולכן גם הוא
    `None`: אי אפשר להבדיל אותו מנפילה, והעדיף הוא לא לספור הסכמה שלא הוכחה (עיקרון 5).
    """
    def whole(v: object) -> bool:
        return isinstance(v, int) and not isinstance(v, bool) and v > 0

    if not whole(base_kbps) or not whole(applied_kbps) or not isinstance(ruled, str) or not ruled:
        return None
    return base_kbps == applied_kbps


def settle_match(conn, call: BaseCall | None, applied_kbps: object, ruled: object) -> bool | None:
    """#3321: כותב ``matched`` לשורת K-WRITE של המחיצה, אחרי שהמנוע החיל את הקצב הסופי. ``None`` = לא נמדד: השורה נשארת NULL. שורה שיש לה
    כבר ``matched`` אינה נדרסת. לעולם אינו זורק, ואינו משנה דבר בהחלטת הקצב."""
    try:
        if conn is None or call is None or call.row is None:
            return None
        got = old_match(call.kbps, applied_kbps, ruled)
        if got is not None:
            memory.fill_matched_row(conn, call.row, RULE_BASE, got)
        return got
    except Exception:                           # noqa: BLE001 -- ההשוואה אינה עוצרת גל
        log.exception("brain: %s match of %s was not written", RULE_BASE, getattr(call, "row", None))
        return None


# --- S4 ----------------------------------------------------------------------------------------------------------------


def bounds(kbps: int, write_kbps: int, floor_mbs: int, learned_max: int | None = None) -> tuple[int, int]:
    """טהור. (`--rate-min`, `--rate-max`) של `chunkcast send` (#3512): עם קצב כתיבה, הבקר יורד עד הרצפה (#3170, MB/s), לא מעל
    ההתחלה, ולפחות 1, ועולה עד ``RATE_MAX_FACTOR`` פעמים ההתחלה -- או למקסימום ש-K8 למד (``learned_max``, #3511), כשהוא גבוה
    יותר (#3520: המקסימום שנלמד אינו מוריד לעולם). בלי קצב כתיבה, הקצב הוא תקציב הרשת: min = max = ההתחלה."""
    if write_kbps:
        high = write_kbps * RATE_MAX_FACTOR
        if learned_max and learned_max > high:
            high = learned_max
        return max(1, min(floor_mbs * KBPS_PER_MBS, write_kbps)), high
    return kbps, kbps


def grow_cap(kbps: int, learned_max: int | None, file_bytes: int | None, chunks: int | None, chunk_bytes: int) -> int | None:
    """טהור. `--rate-cap` (#3599): הגג שאליו `--rate-max` רשאי **לגדול** כל עוד כל המקלטים בריאים -- תקרת החוט `--kbps` (דחוסה) כקצב של
    נתונים לא דחוסים (חתיכות המחיצה × גודל חתיכה, מול הבייטים של הקובץ), קיבולת הרשת שנמדדה. ``None`` = לא גדל: מקסימום ש-K8 למד
    לדיסקים של הגל הוא כל מה שהם הוכחו לכתוב, ובלי חוט, גודל או מספר חתיכות אין במה להמיר אותו. #3803: חסום ב-
    ``CHUNKCAST_RATE_LIMIT`` -- קובץ זעיר ביחס לחתיכות (ESP כמעט ריקה) נותן יחס עצום, ו-`chunkcast` מסרב למספר גדול ממנו."""
    if learned_max or not kbps or not file_bytes or not chunks or file_bytes <= 0 or chunks <= 0:
        return None
    return min(kbps * chunks * chunk_bytes // file_bytes, CHUNKCAST_RATE_LIMIT)


def judge_bounds(kbps: int, write_kbps: int, floor_mbs: int, learned_max: int | None = None, *, file_bytes: int | None = None,
                 chunks: int | None = None, full_pass: bool = False, chunk_bytes: int = 4 * 1024 * 1024,
                 round_id: str = "") -> BoundsCall:
    """טהור. כל הדגלים של הבקר בתוך הגל: ``--rate-min``, ``--rate-max``, ו-``--rate-cap`` (רק במעבר מלא של מחיצה, כשהוא מעל
    ``--rate-max``; מעבר השלמה קצר ואינו מרחיב)."""
    low, high = bounds(kbps, write_kbps, floor_mbs, learned_max)
    cap = grow_cap(kbps, learned_max, file_bytes, chunks, chunk_bytes) if full_pass else None
    clamped = cap == CHUNKCAST_RATE_LIMIT                       # #3803: הנוסחה חרגה מהתקרה של chunkcast והמוח חסם אותה
    if not (write_kbps and cap is not None and cap > high):
        cap = None
    evidence = (f"kbps={kbps}", f"write_kbps={write_kbps}", f"floor={floor_mbs}MB/s", f"factor={RATE_MAX_FACTOR}",
                f"learned_max={learned_max if learned_max else 'none'}", f"full_pass={int(full_pass)}",
                *((f"cap_limit={CHUNKCAST_RATE_LIMIT}",) if clamped and cap is not None else ()))
    return BoundsCall(RULE_BOUNDS, POINT_BOUNDS, ACTION_BOUNDS, SET, round_id,
                      f"--rate-min {low} --rate-max {high}" + (f" --rate-cap {cap}" if cap is not None else ""), evidence,
                      low=low, high=high, cap=cap)


def decide_bounds(conn, kbps: int, write_kbps: int, floor_mbs: int, learned_max: int | None, *, round_id: str, part: int,
                  file_bytes: int | None, chunks: int | None, full_pass: bool, chunk_bytes: int) -> BoundsCall | None:
    """S4. נרשם ב-``brain_decisions``. ``None`` = המוח נכשל: אין החלטה, והמנוע מקבע את הקצב (min = max = מה שהתבקש), בלי חדר לבקר."""
    try:
        call = judge_bounds(kbps, write_kbps, floor_mbs, learned_max, file_bytes=file_bytes, chunks=chunks, full_pass=full_pass,
                            chunk_bytes=chunk_bytes, round_id=round_id)
    except Exception as exc:                    # noqa: BLE001
        log.exception("brain: %s of %s failed", RULE_BOUNDS, round_id)
        if conn is not None:
            silence.undecided(conn, RULE_BOUNDS, POINT_BOUNDS, ACTION_BOUNDS, round_id, f"{type(exc).__name__}: {exc}")
        return None
    if conn is not None:
        rows = silence.record(conn, [Call(call.rule, call.point, call.action, call.verdict, round_id, f"מחיצה {part}: {call.reason}",
                                          (*call.evidence, f"part={part}"))], round_id=round_id, entity_kind="round")
        # #3750: `_command` מוסיף את הדגלים לפקודה מיד אחרי הקריאה הזו
        silence.settle(conn, rows.get(round_id), f"הגבולות נמסרו לבניית הפקודה: {call.reason}")
    return call
