"""#4426 (אפיק #3653, #3321), פרוסה א: מה "התאמה לקוד הישן" אומר לכל כלל -- **הטבלה והשופט הטהור, בלי כתיבה ל-DB**.

**למה:** `brain_decisions.matched` מלא בכ-27 מתוך 24,391 שורות (LabRoot, 01/12), כולן של K3. לכל שאר הכללים הקוד הישן כבר כותב ביומן
את "מי אשם" (`chunk_net_gap`, `chunk_drive_behind`, `chunk_disk_slow`, `chunk_disk_held`, `client_failed`, `client_partial`), ואף כלל לא
משווה את עצמו אליו.

**מה "התאמה" אומרת כאן:** המוח **טען תקלה** (פסק מ-`fault`) והקוד הישן כתב באותו גל אירוע מ-`events` = התאים; המוח **טען שקט**
(פסק מ-`clear`) והקוד הישן לא כתב אף אחד מהם = התאים; אחרת לא התאים. כל פסק אחר (`UNCHECKED`, `NOT_MEASURED`, פסק שאינו על אותה שאלה)
הוא **לא נמדד** -- `None`, לא התאמה ולא אי-התאמה (עיקרון 5). יומן שלא נקרא (`events=None`) הוא גם `None`, ואינו "אין אירועים".

**פרוסה ב (כאן, `events_of` ו-`settle`):** בסוף הגל קוראים מהיומן את האירועים של הטבלה, ו-`memory.fill_matched` כותב `matched` לכל החלטה
של הגל שעוד אין לה, לפי `judge`. גל שהיומן שלו אינו מראה `send_done` אינו נסגר (עוד אין ראיה שהוא נגמר, ושתיקה של הקוד הישן אינה
"אין אירועים"); הוא ינסה שוב בקריאה הבאה. **שורה שנכתבה כבר אינה נדרסת.** מה שמגיע ליומן אחרי הקריאה (למשל `client_*` של מחשב שמסיים
באיחור) אינו נספר: זו מגבלה ידועה, והברזל מאמת כמה פעמים היא קורית.

**⚠️ זו הצעה, לא הכרעה.** מה נחשב התאמה לכל כלל הוא הכרעת נדב (#3321 סעיף 3); הטבלה נרשמת בקטלוג כ-`estimate`, ו-`PAIRS` מתעדכן
בהכרעתו. הטבלה **אינה מחוברת עדיין** לכתיבת `matched` (פרוסה ב).

**#3321 (10/12): `AT_SITE`.** כלל שהערך הישן שלו בידיים בנקודת הרישום או הסגירה (K10, K-REPAIR, K11, K-WRITE, K5, B3669b, B43, B1, B24, B38) מוגדר
בפונקציה שלצד הכלל ונכתב ל-`matched` שם, לא כאן. **`K-REPAIR` יצא מ-`PAIRS`:** הזוג שלו (`client_failed`) היה `independent=False`.

**#5103: K-WAIT, K-FILL ו-B3669c (`AT_SITE`).** הערך הישן שלהם הוא קבועי הסוכן, והסוכן **מדווח** אותו בשדה בדיווח הקיים (`applied_wait` ב-hello,
`fill_applied` בדיווח ההתקדמות של היעד, `applied_direct` ב-hello של מחשב הבנייה). השרת משווה את פסק המוח לערך **שהסוכן דיווח** (`reported`), לא לטבלה שהמוח
עצמו החזיר. **אין ערך מדווח = `NULL`** (לא נמדד), לעולם לא התאמה.

**`independent=False`:** האירוע הישן הוא גם הקלט של הפסק של המוח (`netloss.assess` נותן `NET_GAP` בדיוק כשיש `chunk_net_gap`
בגל), ולכן ההתאמה נכונה **מעצם הבנייה** והיא מודדת חיווט, לא שיקול דעת. שיעור התאמה מזוג כזה אינו ראיה לשער מצל לאכיפה.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from server.brain import memory

log = logging.getLogger("imagesrv.brain")


@dataclass(frozen=True)
class Pair:
    rule: str
    action: str
    fault: frozenset[str]          #: פסקים שבהם המוח טוען תקלה
    clear: frozenset[str]          #: פסקים שבהם המוח טוען שקט
    events: frozenset[str]         #: אירועי היומן הישנים שאומרים אותו דבר
    independent: bool              #: False = האירוע הוא קלט של הפסק (ראו את ראש המודול)
    note: str


def _p(rule, action, fault, clear, events, independent, note) -> Pair:
    return Pair(rule, action, frozenset(fault), frozenset(clear), frozenset(events), independent, note)


PAIRS: tuple[Pair, ...] = (
    _p("B58", "SEND_LIMIT", ("SLOW_CLONER",), ("NO_LIMIT_SEEN",),
       ("chunk_drive_behind", "chunk_disk_slow", "chunk_disk_held"), True,
       "המוח: משכפל כתב מתחת לחצי מחציון השאר (MB/s מה-ledger). הקוד הישן: הדיסק פיגר או הושלם ברקע, לפי מה שהמקלט אמר. מקורות שונים"),
    _p("B58", "NET_LOSS", ("NET_GAP",), ("OK",), ("chunk_net_gap",), False,
       "`netloss.assess` נותן net_gap בדיוק כשיש chunk_net_gap בגל: ההתאמה מעצם הבנייה, בודקת חיווט"),
    # K-REPAIR אינו כאן עוד (#3321, 10/12): זוג עם `independent=False` נקבע מעצם הבנייה. ההגדרה שלו ב-`repairrule.old_match` (`AT_SITE`).
    # --- #3321: עוד הגדרות. **רק צד התקלה**: `clear` ריק. מבחינת היומן, "אף אירוע" אינו אומר שהמשכפל או הדיסק הזה היו תקינים, כי האירועים
    # של הטבלה הם של הגל כולו ולא של ישות. פסק "תקין" של כלל לכל-ישות נשאר `None` (ראו `QUESTIONS`), ולא "אי-התאמה" מזויפת.
    _p("K1", "LIVENESS", ("LOST",), (), ("client_lost",), True,
       "המוח: משכפל לא דיווח מעל הסף שמכויל לו (KT2). הקוד הישן: `room._mark_lost` כתב client_lost מעל הסף הקבוע. אותם דיווחים, ספים שונים: "
       "אי-התאמה היא פער בסף, וזה מה שהכיול נועד למדוד. ALIVE ו-SUSPECT נשארים None: לא אומרים שאף משכפל לא אבד"),
    _p("K4", "INTEGRITY", ("HALF_WRITTEN", "DISK_FAILURE", "SOURCE_FAILURE"), (),
       ("client_failed", "client_partial", "chunk_disk_failed"), False,
       "המוח קורא את דיווח היעד של הסוכן (done/failed, readback); הקוד הישן כותב client_failed/client_partial מאותו דיווח, ו-chunk_disk_failed "
       "כשהמנוע הכשיל דיסק: התאמה מעצם הבנייה, בודקת חיווט. VERIFIED_OK/SAMPLED_OK/COULD_NOT_VERIFY נשארים None"),
)
#: K9 (`FAIL_CAUSE`) אינו כאן בכוונה: הוא נרשם באותה נקודה שבה הקוד הישן מכשיל דיסק, ולקוד הישן אין סיבה להשוות אליה.
BY_KEY = {(p.rule, p.action): p for p in PAIRS}

#: #3321 (10/12): כללים ש"התאמה" שלהם נקבעת **במקום שבו הערך של הקוד הישן בידיים** (פסק שהוא החזיר, מצב סבב שהוא כתב, דרך שהמנוע אמר שהריץ),
#: ולא מיומן הגל (`PAIRS`): כלל -> {action: איפה ההגדרה}. כולן `independent=True`: הערך הישן נכתב בקוד הישן ואינו קלט של הפסק, ושורה שהוא אינו
#: מעיד עליה נשארת `NULL` ("לא נמדד"). **הגדרה היא הצעה של הכותב** (נדב 10/12: המוח מציע), וכל מה שהיא לא מודדת כתוב בפונקציה עצמה.
AT_SITE: dict[str, dict[str, str]] = {
    "K10": {"ROUND_END": "roundend.old_match", "HELD_WAVE": "roundend.old_match", "LINE_POWER": "line.power_matches"},
    "K-REPAIR": {"REPAIR_PLAN": "repairrule.old_match"},
    "K11": {"RESUME_OR_RESTART": "resume.old_match"},
    "K-WRITE": {"WRITE_BASE": "writerate.old_match"},
    "K5": {"COMPLETE_ROUTE": "route.route_matches", "FETCH_LEASE": "route.lease_matches"},
    "B3669b": {"CAPTURE_SPACE": "ingest.space_matches"},
    "B43": {"SUCCESS_PROOF": "integrity.success_proof"},
    "B1": {"ACCEPT_DISK": "joiner.old_match"},
    "LINE": {"OBJECTIVE": "line.objective_match"},
    # #5103: הערך הישן מדווח בידי הסוכן (`reported`), ולא נקרא מהטבלה של המוח
    "K-WAIT": {"WAIT_CEILINGS": "waitceil.old_match"},
    "K-FILL": {"FILL_LIMITS": "fill.old_match"},
    "B3669c": {"DIRECT_SILENCE": "ingest.silence_matches"},
}
#: פעולה של כלל שיש לו הגדרה ב-`AT_SITE`, שאין לה: (כלל, פעולה) -> למה. ``None`` תמיד.
UNDEFINED_ACTIONS: dict[tuple[str, str], str] = {
    ("K10", "WAKE"): "WoL שנבלע: הקוד הישן אינו רושם אם ה-WoL נבלע, וסף ההצטרפות ('14ש' מול 32ש'') הוא מדידת ברזל של מקרה אחד, לא מקור",
    ("LINE", "AUTO_ANSWER"): "תשובה אוטומטית של הקו (B42): אין מה שהקוד הישן החליט עליו להשוות אליו",
}
#: כללים שההשוואה שלהם דורשת ערך שהקוד הישן **אינו מוסר לשרת**, ולכן אין להם הגדרה ואף אחת לא תומצא: כלל -> מה חסר.
#: (K-WAIT, K-FILL ו-B3669c יצאו מכאן ב-#5103: הסוכן מדווח עכשיו מה החיל.)
BLOCKED: dict[str, str] = {
    "B22": "שמות הקו עוברים למוח כ-`decides` ב-#5052 (`Closes #3661`): אין קוד ישן להשוות אליו, ובצל אין רישום",
}

#: #3321 סעיף 3: כלל שאין לו הגדרה בטבלה (ולא `K3`, שהגדרתו ב-`forecast.TOLERANCE`) -> למה, כשאלה לנדב. ``judge`` עליו מחזיר ``None``: לא נמדד.
#: **אין כאן הגדרה.** זה רישום של מה שלא הוכרע, כדי שכלל חדש ב-`forecast.PREDICTS` לא יישאר בלי הגדרה ובלי שאלה בלי שאף אחד שם לב.
_NO_EVENT = "לא נמצא אירוע ישן ביומן שאומר אותו דבר ברמת הגל. מה נחשב התאמה? (שאלה לנדב)"
_NO_OLD = "אין קוד ישן: המוח הוא שמחליט והשרת רק מבצע (#3657, #3663), ולכן אין עם מה להשוות. מה נחשב התאמה? (שאלה לנדב)"
_PER_ENTITY = ("הפסק הוא של ישות (דיסק, מגירה או משכפל) והיומן של הטבלה הוא של הגל כולו: שפסק 'תקין' ייפסל בגלל כשל של ישות אחרת. "
               "נדרשת השוואה לפי ישות (`journal.machine`). מה נחשב התאמה? (שאלה לנדב)")
QUESTIONS: dict[str, str] = {
    **{r: _NO_OLD for r in ("K-QUERIER", "K-LOST", "K-STALL", "K-SILENT", "K-REWAKE", "K-COMMUNITY")},
    **{r: _NO_EVENT for r in ("K-CABLE", "K-NICBANNER", "K6", "K7", "K-RATE-BOUNDS", "K-FLOOR", "K-LEARN", "K-IDLE", "K-PLANES", "B5", "B23",
                              "S-AGENT")},
    **{r: _PER_ENTITY for r in ("B31", "D29", "K-STUCK")},   # K-STUCK (#4427): a drawer's verdict
    "K9": "נרשם באותה נקודה שבה הקוד הישן מכשיל דיסק (chunk_disk_failed), ולכן השוואה אליו מעגלית; והפסק הוא של דיסק. מה נחשב התאמה? (שאלה לנדב)",
    "K2": "וטו על פעולה הרסנית: הקריטריון הוא אפס מקרים (נדב 23/11), לא שיעור התאמה; אין זוג בטבלה",
    "K8": "כלל אכיפה (enforce) שכבר מחליט; ההחלטה עליו (למפרע או לא) פתוחה לנדב (#3321 שאלה 4)",
}


def whole(value: object) -> bool:
    """מספר שלם חיובי (לא ``bool``): מה שהסוכן שולח בדיווח שהחיל. כל דבר אחר הוא "לא דווח"."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def reported(raw: object) -> tuple[int, int, str] | None:
    """#5103: ערך אחד מדיווח הסוכן, ``[own, applied, src]`` -- ``own`` הקבוע של הסוכן (הקוד הישן), ``applied`` מה שהחיל בפועל, ``src`` ``"b"`` (המוח
    אמר) או ``"o"`` (הקבוע שלו). ``None`` = לא דווח כראוי (לא רשימה של שלושה, מספר שאינו שלם חיובי, מקור זר): לא נמדד, ואינו אפס."""
    if not isinstance(raw, (list, tuple)) or len(raw) != 3 or not whole(raw[0]) or not whole(raw[1]) or raw[2] not in ("b", "o"):
        return None
    return raw[0], raw[1], raw[2]


NOTE_MAX = 1200          # #5291: the longest note an agent's report may add to a decision's evidence (17 ceilings of three numbers are ~800)
SHOWN_INT_MAX = 10**9    # #5291: a number above this is not a value the agent holds (the largest ceiling is 86,400 s)


def shown_int(value: object) -> str:
    """#5291: ``value`` as the evidence of a decision shows it -- a whole positive number up to ``SHOWN_INT_MAX``, else ``?``.
    What the agent sent that is not that is never written, not even as text: the comparison is not changed, only what is kept."""
    return str(value) if whole(value) and isinstance(value, int) and value <= SHOWN_INT_MAX else "?"


def shown(value: object) -> str:
    """#5291: ``own/applied/src`` of one reported ceiling (``reported``'s three), each number by ``shown_int``; ``?`` for any other shape."""
    got = reported(value)
    if got is None or max(got[0], got[1]) > SHOWN_INT_MAX:
        return "?"
    return f"{got[0]}/{got[1]}/{got[2]}"


def note_of(label: str, parts: Iterable[str]) -> str:
    """#5291: the note a report adds to a decision's evidence: ``label``, then ``parts`` (each built by ``shown``/``shown_int`` from a
    field of a closed list), cut to ``NOTE_MAX``. The only way an agent's report reaches ``evidence_json``."""
    return f"{label}: {' '.join(parts)}"[:NOTE_MAX]


def judge(rule: str, action: str, verdict: str | None, old_events) -> bool | None:
    """החלטה אחת מול מה שהקוד הישן כתב באותו גל -> ``True`` (התאים) / ``False`` (לא התאים) / ``None`` (לא נמדד).
    ``old_events`` = קבוצת שמות האירועים של הגל, או ``None`` כשהיומן לא נקרא. טהור, לעולם אינו זורק."""
    pair = BY_KEY.get((rule, action))
    if pair is None or not isinstance(verdict, str) or old_events is None:
        return None
    try:
        old_says = bool(pair.events & set(old_events))
    except TypeError:                               # not an iterable of names: not read
        return None
    if verdict in pair.fault:
        return old_says
    if verdict in pair.clear:
        return not old_says
    return None


#: האירועים שהטבלה שואלת עליהם, ו-`send_done` (הראיה שהגל נגמר).
WAVE_END = "send_done"
EVENTS = frozenset().union(*(p.events for p in PAIRS)) | {WAVE_END}


def events_of(conn, session_id: str) -> frozenset[str] | None:
    """האירועים של הטבלה שנכתבו ליומן לגל הזה (`journal.round_id`), או ``None`` כשהיומן לא נקרא או שהגל עוד לא נגמר (אין `send_done`).
    ``frozenset()`` הוא "נקרא, ואף אחד מהם לא נכתב" -- ורק כשהגל נגמר. לעולם אינו זורק."""
    try:
        marks = ",".join("?" * len(EVENTS))
        got = frozenset(r["event"] for r in conn.execute(
            f"SELECT DISTINCT event FROM journal WHERE round_id = ? AND event IN ({marks})", (session_id, *sorted(EVENTS))))
    except Exception:  # noqa: BLE001 -- the brain does not stop the end of a wave
        log.exception("brain: the journal of %s was not read for the old-code match", session_id)
        return None
    return None if WAVE_END not in got else got - {WAVE_END}


def settle(conn, session_id: str) -> int:
    """בסוף גל: ``matched`` להחלטות שלו שעוד אין להן. כמה שורות התמלאו (0 כשהגל לא נגמר, היומן לא נקרא, או המתג `off`). לעולם אינו זורק."""
    try:
        if conn is None or not session_id:
            return 0
        from server.brain import veto                   # noqa: PLC0415
        if veto.mode(conn) == "off":
            return 0
        events = events_of(conn, session_id)
        if events is None:
            return 0
        from server.brain import truth                  # noqa: PLC0415
        lost = truth.settle_lost(conn, session_id)      # #4636: K1 LOST נשפט לפי ראיה שהמוח לא קרא, לפני הטבלה
        return lost + memory.fill_matched(conn, session_id, lambda rule, action, verdict: judge(rule, action, verdict, events))
    except Exception:  # noqa: BLE001
        log.exception("brain: the old-code match of %s failed", session_id)
        return 0
