"""#3674 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3674`` מאושר): שאלת "סבב נקטע" (D33 בקטלוג, A37 במיפוי) עוברת לערוץ האחיד.

**מה השתנה:** השאלה על משכפל שכבה באמצע סבב (``interrupt``) נפתחת גם ב-``brain.ask`` -- ב"שאלות המוח" בקונסולה, עם טבלת
פירוט הדיסקים שלא הושלמו, ו"לכתוב מחדש" כאפשרות רגילה (לא הרסנית, לא אדומה). ברירת המחדל הבטוחה היא "לסגור את הסבב בלי
לכתוב": זה מה שקורה היום בלי תשובה.

**מה לא השתנה (במכוון):**

- ``round_interrupts`` הוא עדיין מצב השאלה שהסבב קורא (``settle``), והכרטיס של הסבב וקיוסק מחשב הבנייה עונים דרך
  ``/api/console/room/interrupt`` כמו קודם. תשובה במקום אחד **סוגרת את השאלה בשני המקומות**: בערוץ היא נרשמת כ-``ANSWERED``
  (מי ענה, מתי), ובכרטיס היא מיושמת דרך ``interrupt.answer``.
- המשכפל עצמו **לא נשאל** (מוקאפ: "הבנתי", מסך קיים): ``who`` הוא ``admin`` בלבד.
- בזמן שהגל שבו המכונה כבתה עוד רץ השעון לא התחיל, והשאלה נפתחת בערוץ כשהגל נגמר (``settle``), עם מה שנשאר מהתקרה.
  עד אז היא בכרטיס הסבב בלבד.

**התקרה היא החלטה של המוח, בצל** (המלצה 7: הזמן עצמו נשאר מדיניות בהגדרות -- ``interrupt_ask_minutes``). בכל פתיחה נרשמת
שורה ``D33`` / ``CEILING`` ב-``brain_decisions`` עם הדקות שחלות על השאלה הזו; הקוד הקיים הוא שמבצע. אין החלטה = אותה תקרה
שהייתה.

**הסגירה בפקיעה** נרשמת כ-``EXPIRED`` ("פקעה בלי תשובה"), לא כתשובה של משתמש: ``settle`` שסוגר את הסבב בשעון שלו מפקיע
גם את השאלה בערוץ (``ask.expire_open``). ``veto`` ב-``off`` = השאלה לא נפתחת בערוץ, והכרטיס עובד לבד כמו קודם.

**אף פונקציה כאן אינה זורקת אל ``settle`` או אל ``answer``** (הסבב ממשיך גם כשהערוץ נכשל); ``carry_out`` זורק, כי תשובה
שנרשמה ולא יושמה אסור שתיראה כהצלחה.
"""

from __future__ import annotations

import logging
import sqlite3

from server.brain import ask, memory, veto
from server.rounds import interrupt, ledger

log = logging.getLogger("imagesrv.interrupt")

#: מזהה השאלה בקטלוג הכללים (D33: "שאלת משכפל שכבה"); A37 הוא שמה במיפוי של #3653.
POINT = "D33"
#: מה שנרשם כ"מאיפה" התשובה ב-``round_interrupts.answered_from`` כשהיא באה מהערוץ.
ORIGIN = "brain-channel"
CEILING = "CEILING"
OPTIONS = (
    ask.Option("close", "לסגור את הסבב בלי לכתוב", outcome_he="שום דבר לא נכתב, והסבב נסגר"),
    ask.Option("rewrite", "לכתוב מחדש את הדיסקים שלא הושלמו", outcome_he="הדיסקים שלא הושלמו ייכתבו מחדש"),
)
_ONE_GB = 10 ** 9


def _rows(conn, round_row: sqlite3.Row, mac: str, name: str) -> ask.Rows | None:
    """מה לא הושלם, כפי שהיומן אומר: מגירה, דיסק, ומצב. פירוט הוא תצוגה בלבד -- שגיאה בבנייתו אינה עוצרת את השאלה."""
    try:
        disks = ledger.incomplete(conn, round_row, mac)
        if not disks:
            return None
        lines = []
        for d in disks[:ask.MAX_ROW_LINES]:
            was, now = d["was_port"], d["port"]
            size = f"{round(d['size_bytes'] / _ONE_GB)} GB" if d["size_bytes"] else ""
            sub = " · ".join(x for x in (str(d["serial"] or ""), size) if x)
            if now is None:
                state = ask.Cell("לא נמצא במשכפל עכשיו", tone="bad")
            elif now != was:
                state = ask.Cell("לא הושלם", tone="warn", sub=f"יושב עכשיו במגירה {now}")
            else:
                state = ask.Cell("לא הושלם", tone="warn")
            lines.append((ask.Cell(str(was) if was is not None else "—", style="mono"),
                          ask.Cell((d["model"] or d["serial"] or "דיסק")[:ask.MAX_CELL], style="ltr",
                                   sub=sub[:ask.MAX_CELL], sub_style="ltr"), state))
        extra = len(disks) - len(lines)
        return ask.Rows(f"הדיסקים של {name}"[:ask.MAX_ROWS_TITLE], ("מגירה", "דיסק", "מצב"), tuple(lines),
                        more_he=f"ועוד {extra} דיסקים" if extra else "")
    except Exception:                                  # noqa: BLE001 -- פירוט שלא נבנה: השאלה עולה בלעדיו
        log.exception("the details of the interrupt question of %s were not built", mac)
        return None


def _existing(conn, round_id: str, mac: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM brain_asks WHERE point = ? AND round_id = ? AND entity_key = ?"
                        " ORDER BY id DESC LIMIT 1", (POINT, round_id, mac)).fetchone()


def sync(conn, round_row: sqlite3.Row, waiting: list[sqlite3.Row], waited: list[float | None], minutes: int) -> None:
    """``settle``: לכל מכונה שעדיין ממתינה להכרעה -- שאלה בערוץ, אם עוד אין (גם סגורה: שאלה שפקעה אינה נפתחת מחדש).
    ה-TTL הוא מה שנשאר מהתקרה. לעולם אינו זורק."""
    try:
        mode = veto.mode(conn)
        if mode not in ("shadow", "enforce"):
            return
        for a, w in zip(waiting, waited):
            if w is None or _existing(conn, round_row["id"], a["mac"]) is not None:
                continue
            name = interrupt._name(conn, a["mac"])
            rows = _rows(conn, round_row, a["mac"], name)
            left = len(ledger.incomplete(conn, round_row, a["mac"]))
            ttl = max(ask.MIN_TTL_S, int(minutes * 60 - w))
            spec = ask.Spec(POINT, interrupt._what_he([{"name": name}]), OPTIONS, "close", ttl, who=(ask.ADMIN,))
            ask_id = ask.open_ask(conn, spec, entity=("machine", a["mac"]), round_id=round_row["id"], mode=mode, rows=rows,
                                  detail_he=f"{name} כבה או אותחל וחזר. {interrupt._left_he(left)} לא נכתבו עד הסוף,"
                                            " והם לא שמישים עד שייכתבו מחדש.")
            if ask_id is not None:
                memory.record(conn, mode=mode, rule=POINT, action=CEILING, verdict="WAIT", round_id=round_row["id"],
                              entity=("machine", a["mac"]), evidence=[ask_id, minutes, interrupt.SETTING],
                              reason=f"תקרת ההמתנה להכרעה על {name}: {minutes} דקות, ואז הסבב נסגר בלי לכתוב. הזמן הוא מדיניות"
                                     " בהגדרות (interrupt_ask_minutes); המוח רושם בצל והקוד הקיים מבצע",
                              outcome="הקוד הקיים מבצע לפי ההגדרה")
    except Exception:                                  # noqa: BLE001
        log.exception("the interrupt question of %s did not reach the channel", round_row["id"])


def answered(conn, round_id: str, macs: list[str], choice: str, user: str) -> None:
    """התשובה באה מהכרטיס של הסבב או מהקיוסק (``interrupt.answer``): השאלה בערוץ נסגרת כנענתה, עם מי ענה. שאלה שכבר נסגרה
    (התשובה באה מהערוץ) אינה נדרסת. לעולם אינו זורק."""
    try:
        for mac in macs:
            row = _existing(conn, round_id, mac)
            if row is None or row["state"] != ask.OPEN:
                continue
            try:
                ask.answer(conn, row["id"], choice, by=user, role=ask.ADMIN)
            except ask.AskError as exc:                # נסגרה בינתיים: מי שמאחר אינו דורס
                log.info("the channel question %s was closed before the card's answer: %s", row["id"], exc.code)
    except Exception:                                  # noqa: BLE001
        log.exception("the answer on %s was not recorded in the channel", round_id)


def unanswered(conn, round_id: str) -> None:
    """``settle`` סגר את הסבב בשעון שלו: השאלות הפתוחות פוקעות (``EXPIRED``). לעולם אינו זורק."""
    try:
        for row in conn.execute("SELECT id FROM brain_asks WHERE point = ? AND round_id = ? AND state = 'open'",
                                (POINT, round_id)).fetchall():
            ask.expire_open(conn, row["id"])
    except Exception:                                  # noqa: BLE001
        log.exception("the open questions of %s were not expired", round_id)


def carry_out(conn, done: dict) -> int:
    """תשובה שנקלטה בערוץ מיושמת על הסבב. מחזיר על כמה מכונות היא חלה (0 = השאלה בכרטיס כבר נענתה או שהסבב נסגר). **זורק**
    כשהיישום נכשל: ההכרעה נרשמה, וההודעה למפעיל אומרת שהיא לא יושמה."""
    round_row = conn.execute("SELECT * FROM room_rounds WHERE id = ?", (done["round_id"],)).fetchone()
    if round_row is None or done["state"] != ask.ANSWERED or not done["entity"]:
        return 0
    return interrupt.answer(conn, round_row, done["answer"], done["answered_by"], ORIGIN, [done["entity"]["key"]])
