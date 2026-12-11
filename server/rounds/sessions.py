"""סבבי הפצה — הסבב חי בשרת, לא במחשב שפתח אותו.

עקרונות מהאפיון (סעיף 13.3):
- לעולם לא יותר מ**שידור** פעיל אחד בו-זמנית — נאכף כאן, לא בקונסולה.
- hello של מכונה מהקבוצה בזמן סבב פתוח הוא ההצטרפות; אין endpoint נפרד.
- השידור מתחיל כשהגיע המספר שהוצהר, או שעברו X שניות מהמצטרף האחרון
  (כל מצטרף מאפס את הטיימר), או "התחל עכשיו" בקונסולה.
- מי שדיווח done לא מקבל את הסבב שוב — אחרת ישחזר בלולאה אחרי אתחול.

שני זרמים, שני כללים (#60). המגבלה "אחד בכל המערכת" נובעת מהשולח
היחיד, ולכן היא חלה על מה שמשתמש בו — סבב כיתה וגל חדר שיכפולים. משיכת
יוניקאסט של תחנה בודדת (HTTP מול `/api/v1/images/...`) אינה נוגעת בו
ואינה מתחרה על כתובת המולטיקאסט: כמה כאלה רצות יחד, וגם בזמן שידור.
היא בכל זאת session — כדי שדיווחי ההתקדמות, המסך והיומן יראו אותה
בדיוק כמו כל עבודה אחרת. שרת שעובד לא ייראה פנוי.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from typing import Callable

from server.db import _settle, _write_lock, get_setting, journal, now_iso, SqlConnection, update_one, writing
from server.agent import readbackhash
from server.rounds import wave_slots
from server.core.hostname_rule import HOSTNAME_MAX

#: ``HOSTNAME_MAX`` — התקרה של NetBIOS, מ-`hostname_rule` (#1997: כלל אחד לשם
#: מחשב). שם מחשב ארוך ממנה אינו נכתב, ו-`hostname.sh` דוחה אותו — אבל שם,
#: בקצה, אחרי שהאימג' כבר נכתב על הדיסק (#98).

#: הסיומת הקצרה ביותר ש-`registry.normalize_suffix` מייצרת: "5" → "05".
#: היא הרצפה, ולכן קידומת שאינה מותירה לה מקום פסולה בוודאות — גם
#: כשהקבוצה עדיין ריקה ואי אפשר למדוד את הסיומת הארוכה בפועל.
SUFFIX_MIN = 2

#: הקידומת של גל חדר השיכפולים — היחיד מסלולי הסבב שאינם כיתה, וגם
#: הקידומת הארוכה ביותר האפשרית לשם לא-כיתתי. room.py פותח תמיד עם
#: המחרוזת הזו; היא כאן כדי שהגבול למטה ייגזר ממנה ולא ייכתב כמספר קסם.
ROOM_PREFIX = "ROOM"
#: #3173: סבב כיתה (שידור לתחנות של כיתה) רץ רק בשולח הישן שהוסר, ולמחשב תלמיד אין מקלט חתיכות. כיתות הן
#: גרסה 2. ב-v1 הסבב נדחה **בגלוי**, בשמו, בשני הנתיבים שפותחים אותו (הקונסולה והתחנה, `capabilities.class_rounds`),
#: ואינו נפתח כדי להיכשל אחר כך; סבב כזה שכבר קיים ומגיע ל-`running` נכשל באותו שם (`app.on_running`). עיקרון 5.
CLASS_ROUND_V2 = "סבב כיתה יגיע בגרסה 2"

#: אורך השם המרבי למכונה שאינה כיתתית: מה שנשאר תחת HOSTNAME_MAX אחרי
#: הקידומת הארוכה ביותר והמקף. `registry.normalize_name` אוכף אותו
#: **ברישום**, כדי ששם שאינו יכול להפוך לשם מחשב יידחה מיד — ולא
#: בפתיחת הסבב, מאוחר ועל כל הקבוצה (#405).
NONCLASSROOM_NAME_MAX = HOSTNAME_MAX - len(ROOM_PREFIX) - 1

#: מה ששם מחשב מורכב ממנו. `_` **אינו** כאן, והוא בדיוק התו שנולד
#: מ-`label.replace(" ", "_")` ב-`console/api.py` ושורד לתוך מזהה הקבוצה.
_PREFIX_OK = re.compile(r"[A-Z0-9-]+")


from server.rounds.session_kinds import KINDS, MULTICAST, UNICAST   # noqa: E402,F401 -- #2531: a leaf module

#: קידומת שם המחשב אינה רלוונטית למשיכה בודדת (אין סבב לגזור ממנו שם),
#: אבל השדה אינו יכול להיות ריק — הוא מזהה את הסבב ביומן ובמסך.
PULL_PREFIX = "PULL"

#: מה שהמפעיל רואה כשהחריץ כבר תפוס. אותה הודעה בדיוק לשני המסלולים —
#: הבדיקה המקדימה שתפסה את המצב, והאינדקס הייחודי שתפס את מי שחמק
#: מהבדיקה (#103, #104). מבחינת מי שקורא את המסך זה אותו מצב, ולכן
#: המחרוזת אחת ולא שתיים שהתיישנו זו מול זו.
TAKEN = {
    MULTICAST: "כבר יש סבב פעיל — לעולם לא יותר מאחד בו-זמנית",
    UNICAST: "התחנה הזו כבר מושכת אימג' — יש לחכות לסיום",
}


#: #5025: האם מותרים כמה גלים חיים. `room` מחווט את זה ל-`room.PARALLEL_ROUNDS` (כבוי עד שהמסלול כולו מוכן) ברגע הייבוא שלו:
#: `room` מייבא את המודול הזה, ולכן ייבוא בכיוון ההפוך (גם מאוחר) סוגר מעגל (#2531). עד אז: כבוי, כמו הדגל.
def _parallel_off() -> bool:
    return False


parallel_rounds_hook: Callable[[], bool] = _parallel_off


def _parallel_rounds() -> bool:
    return bool(parallel_rounds_hook())


class SessionError(ValueError):
    """סירוב של סבב, בטקסט שלנו שנכתב למפעיל. `message` הוא מה שהתשובה נושאת."""

    def __init__(self, message: str = "") -> None:
        super().__init__(message)
        self.message = message   # #3891: התשובה קוראת את השדה, לא str(exc) (CodeQL py/stack-trace-exposure)


class SessionSuperseded(SessionError):
    """הסבב שביקשנו להחליף כבר אינו פעיל — תהליכון אחר הקדים אותנו.

    זה **אינו** כישלון אלא התוצאה המכוונת של האטומיות: שני תהליכונים
    שהגיעו לאותו גל גמור, ורק אחד מהם ממשיך אותו (#177). מי שצריך
    להבחין תופס אותו במפורש; מי שלא — יורש מ-`SessionError`, ולכן
    הקונסולה וה-API מתייחסים אליו כאל כל שגיאת סבב אחרת.
    """



def _iso(ts: str | None) -> datetime | None:
    """חותמת ISO עם אזור זמן, או None — "לא נמדד" (#1430)."""
    try:
        got = datetime.fromisoformat(ts) if ts else None
    except (TypeError, ValueError):
        return None
    return got if got is not None and got.tzinfo is not None else None

class SessionStore:
    def __init__(
        self,
        conn: SqlConnection,
        now_fn: Callable[[], float] = time.time,
        on_running: Callable[[dict], None] | None = None,
        on_closed: Callable[[str], None] | None = None,
        on_opened: Callable[[str, str | None, list[str] | None], None] | None = None,
    ):
        """`on_running` / `on_closed` הם החיבור למנוע השידור, ו-`on_opened`
        ל-Wake-on-LAN (מקבל את הקבוצה ואת המכונה שפתחה, אם ידועה).

        הם מוזרקים ולא מיובאים, כדי שניהול הסבב יישאר לוגיקה טהורה שאפשר
        לבדוק בלי שולח או רשת.
        """
        self.conn = conn
        self.now = now_fn
        self.on_running = on_running or (lambda session: None)
        self.on_closed = on_closed or (lambda session_id: None)
        self.on_opened = on_opened or (lambda group_id, opener_mac, roster: None)
        #: #3137: `start_gate(session_id, image_id, start=True)` — למה הגל עוד אינו יוצא, או None.
        #: `{"state": "preparing", "he": …}` (מכין את האימג') או `{"state": "failed", "error": …}`.
        #: `server.app` מחבר אותו להכנת האינדקס של מנוע החתיכות (`indexprep`); None = אין שער.
        self.start_gate: Callable[..., dict | None] | None = None
        #: #3277: `image_id` -> גודל האימג' בבתים, לצורך אזהרת הקישור של המוח (`linkwarn.image_bytes`). `server.app` מחבר אותו; None = לא ידוע.
        self.image_bytes: Callable[[str], object] | None = None

    # --- פתיחה וסגירה --------------------------------------------------------

    def open(
        self,
        group_id: str,
        image_id: str,
        prefix: str,
        expected_clients: int,
        opened_by: str,
        wait_seconds: int | None = None,
        opener_mac: str | None = None,
        roster: list[str] | None = None,
        kind: str = MULTICAST,
        replaces: str | None = None,
        expand_partition: str | None = None,
    ) -> str:
        """`roster` — בחירת מחשבים מתוך הקבוצה. None = כל הקבוצה.
        רק מי שברשימה מוער ומצטרף; השאר עולים מהדיסק (עיקרון 1).

        `expand_partition` — בחירת ההרחבה מהקונסולה (#59), כבר מנורמלת
        על ידי `imagefit.validate_expand_choice`. `None` פירושו שהקורא
        לא עודכן בשביל #59 (pulls.py, station.py) — נשמר כ-`NULL`,
        וה-hello עצמו נופל בו חזרה ל-"auto" (עיקרון 1).

        `kind` — הזרם. מולטיקאסט תופס את החריץ היחיד; יוניקאסט לא (#60),
        והוא נפתח כבר רץ: אין למי לחכות, התחנה מושכת בעצמה.

        `replaces` — הסבב שהפתיחה הזו באה **במקומו**. סגירה ואז פתיחה
        הן שתי כתיבות, ובין שתיהן החריץ פנוי — וזה שורש #177 בשני
        מובנים. שני תהליכונים שסגרו את אותו גל ניסו שניהם לפתוח את הבא,
        והשני קיבל `TAKEN`: החריגה ברחה מ-`tick` ומסלול ה-hello שהריץ
        אותו החזיר 500. **הגל הבא כן נפתח** באותו מקרה — הפותח שניצח
        פתח אותו — אבל אותו חלון פתוח גם ל**פותח שלישי**: סבב כיתה
        שנפתח מהקונסולה בין הסגירה לפתיחה תופס את החריץ, ואז הגל הבא
        באמת אינו נפתח והחדר נתקע. כאן שתי הכתיבות הן טרנזאקציה אחת,
        ולכן אין רגע כזה בכלל.

        הסגירה מותנית במצב, והיא **התביעה**: סבב שכבר אינו פעיל פירושו
        שתהליכון אחר הקדים אותנו והוא זה שפותח את הבא — `SessionSuperseded`.
        ראיה חיובית מי ממשיך, ולא היעדר סימן (עיקרון 5).
        """
        if kind not in KINDS:
            raise SessionError(f"סוג זרם לא מוכר: {kind}")
        if replaces is not None and kind != MULTICAST:
            raise SessionError("החלפת סבב קיימת בשידור בלבד")
        if kind == MULTICAST and replaces is None:
            self._free_spent_broadcasts(opened_by)
        if roster is not None:
            # 17/10: גל של חדר השיכפולים (קבוצה בתפקיד `cloner`) מקבל בבחירה כל מחשב
            # שיכפול, מכל קבוצת שיכפול — הבחירה של הסבב היא `target_slots` (#1555);
            # כל קבוצה אחרת — רק את המחשבים שלה, כמו קודם.
            registered = {
                row["mac"] for row in self.conn.execute(
                    "SELECT m.mac FROM machines m JOIN groups g ON g.id = m.group_id"
                    " WHERE m.group_id = ? OR (g.role = 'cloner' AND"
                    " (SELECT role FROM groups WHERE id = ?) = 'cloner')", (group_id, group_id)
                )
            }
            roster = sorted(set(roster))
            unknown = [m for m in roster if m not in registered]
            if unknown:
                raise SessionError(f"מחשב שאינו רשום בקבוצה: {unknown[0]}")
            if not roster:
                raise SessionError("לא נבחר אף מחשב")
        if expected_clients < 1:
            raise SessionError("מספר המחשבים חייב להיות חיובי")
        prefix = prefix.strip().upper()
        if not prefix:
            raise SessionError("קידומת ריקה")
        # הבדיקה כאן ולא ב-`hostname.sh` בלבד: זה המקום היחיד שכל
        # הפותחים עוברים דרכו, והוא **לפני** שהאימג' נכתב. בקצה הכשל
        # שקט — `name_this_machine` אינה קטלנית, דיווח ההתקדמות אינו
        # נושא את תוצאת השם, והקונסולה מציגה `done` על כיתה שלמה
        # שעלתה עם השם שהיה באימג' (#98, אותה צורה כמו #62 ו-#89).
        if not _PREFIX_OK.fullmatch(prefix):
            raise SessionError(
                f"קידומת {prefix!r} אינה יכולה להיות שם מחשב — "
                "מותרים אותיות אנגליות, ספרות ומקף בלבד")
        # המכונה עם השם הארוך ביותר בקבוצה, לא רק אורכו: משם התיקון של
        # #405 — כשהשם כבר במרשם (נרשם לפני שהאכיפה עברה לרישום) ההודעה
        # נוקבת ב**מכונה** ולא רק במספר, כדי שמי שפותח את הסבב ידע איזו
        # מכונה בקבוצה חוסמת את כולה.
        worst = self.conn.execute(
            "SELECT suffix FROM machines WHERE group_id = ?"
            " ORDER BY LENGTH(suffix) DESC, suffix LIMIT 1",
            (group_id,),
        ).fetchone()
        # קבוצה ריקה: אין מה למדוד, ולכן נמדדת הרצפה. זה אינו "לא בדקנו
        # ולכן עבר" — קידומת שאינה מותירה מקום גם לסיומת הקצרה ביותר
        # פסולה בכל מקרה, וארוכה יותר תיתפס כשהמכונה תירשם.
        room = len(worst["suffix"]) if worst else SUFFIX_MIN
        if len(prefix) + 1 + room > HOSTNAME_MAX:
            if worst:
                raise SessionError(
                    f"שם המכונה {worst['suffix']!r} ({room} תווים) עם הקידומת "
                    f"{prefix!r} חורג מ-{HOSTNAME_MAX} התווים של שם מחשב")
            raise SessionError(
                f"קידומת {prefix!r} ארוכה מדי: עם מקף וסיומת בת {room} תווים "
                f"היא חורגת מ-{HOSTNAME_MAX} התווים של שם מחשב")
        if wait_seconds is None:
            wait_seconds = int(get_setting(self.conn, "session_wait_seconds") or 300)
        session_id = "ses_" + secrets.token_hex(4)
        state, started = ("open", None) if kind == MULTICAST else ("running", now_iso())
        try:
            # #3706: `_settle` → `_write_lock` → `writing`, כמו כל כותב חם (#457, #272).
            # ה-`BEGIN IMMEDIATE` שבפנים נלקח רק אחרי הנעילה שלנו, ולא לפניה.
            _settle(self.conn)
            with _write_lock, writing(self.conn):
                if replaces is not None:
                    # BEGIN IMMEDIATE תופס את נעילת הכתיבה **לפני** הקריאה־
                    # כתיבה, ולכן הסגירה וה-INSERT הם פעולה אחת מבחינת כל
                    # תהליכון אחר — ומי שהפסיד ממתין ב-`busy_timeout` ואז
                    # מגלה שהגל כבר נסגר, במקום לפתוח גל שני.
                    self.conn.execute("BEGIN IMMEDIATE")
                    # `update_one` הוא אותו דפוס בדיוק כמו ב-`_transition`,
                    # והוא גם זה שמשחרר את נעילת הכתיבה כשלא תאמה שורה (#54).
                    if not update_one(
                        self.conn,
                        "UPDATE sessions SET state = 'closed', closed_at = ?"
                        " WHERE id = ? AND state != 'closed'",
                        (now_iso(), replaces),
                    ):
                        raise SessionSuperseded(
                            f"הסבב {replaces} כבר נסגר — תהליכון אחר ממשיך אותו")
                if kind == MULTICAST and not _parallel_rounds():
                    # #5025 (S3b): one wave at a time is decided HERE, in the transaction of the INSERT -- the index that
                    # decided it (`one_active_broadcast`) is gone. `BEGIN IMMEDIATE` takes the write lock first, so two
                    # openers cannot both see "no wave"; the loser gets `TAKEN` by name, as it did from the index.
                    if replaces is None:
                        self.conn.execute("BEGIN IMMEDIATE")
                    if self.conn.execute("SELECT 1 FROM sessions WHERE kind = ? AND state IN ('open', 'running') LIMIT 1",
                                         (MULTICAST,)).fetchone() is not None:
                        raise SessionError(TAKEN[kind])
                self.conn.execute(
                    "INSERT INTO sessions (id, group_id, image_id, prefix,"
                    " expected_clients, wait_seconds, state, opened_by, created_at,"
                    " last_join_at, roster_json, kind, started_at, expand_partition)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        session_id, group_id, image_id, prefix, expected_clients,
                        wait_seconds, state, opened_by, now_iso(), self.now(),
                        json.dumps(roster) if roster is not None else None, kind, started,
                        expand_partition,
                    ),
                )
                if kind == MULTICAST:
                    wave_slots.allocate(self.conn, session_id)      # #3898 (S3): the wave's slot, in the same transaction
        except sqlite3.IntegrityError as exc:
            # משיכה לאותה תחנה (#104): האינדקס החלקי הייחודי ב-`db.py` הוא שמכריע, וה-rollback
            # משחרר את נעילת הכתיבה של ה-INSERT שנדחה — בדיוק מהסיבה של `db.update_one` (#54).
            # שידור (#103) כבר אינו מוכרע כאן: ראו `_parallel_rounds` למעלה (#5025).
            self.conn.rollback()
            raise SessionError(TAKEN[kind]) from exc
        except wave_slots.NoWavePort as exc:         # #3898 (S4): no UDP port pair left for one more wave
            self.conn.rollback()
            raise SessionError(str(exc)) from exc
        except Exception:     # noqa: BLE001 — לא בולעים, רק משחררים
            # כל כשל אחר בתוך הטרנזאקציה המפורשת היה משאיר **נעילת
            # כתיבה יתומה**, וזה בדיוק #54: השאר ממתינים `busy_timeout`
            # שלם ומקבלים "database is locked", כשל שנראה כמו עומס.
            # השחרור כאן, ולא כשורה שצריך לזכור בכל אתר קריאה.
            self.conn.rollback()
            raise
        if replaces is not None:
            # אחרי ה-commit, ובאותו נוסח של `close`: הסגירה נרשמת ביומן
            # ומנוע השידור מקבל את ההודעה. `replaces` הוא מולטיקאסט
            # בהגדרה, ולכן אין כאן את התנאי של `close`.
            journal(self.conn, "session_close", replaces, opened_by, round_id=replaces)
            self.on_closed(replaces)
        readbackhash.kick(image_id)   # #1864: a round's image goes to the head of the read-back digest queue
        if kind == UNICAST:
            journal(self.conn, "pull_open",
                    f"{session_id} {group_id} {image_id} mac={roster[0]}", opened_by,
                    machine=roster[0], round_id=session_id)
            return session_id
        journal(self.conn, "session_open",
                f"{session_id} {group_id} {image_id} prefix={prefix}"
                + (f" machines={len(roster)}" if roster is not None else "")
                # #59: כיבוי ההרחבה או בחירה ידנית נרשמים ביומן —
                # "auto" הוא ברירת המחדל השקטה מלפני ה-Issue, ולכן אינו
                # נרשם (אחרת כל סבב, כולל אלה שלא נגעו בהרחבה, היה
                # נראה כמו החלטה שמישהו קיבל).
                + (f" expand={expand_partition}"
                   if expand_partition and expand_partition != "auto" else ""),
                opened_by, round_id=session_id)
        # ההערה נשלחת בפתיחה ולא בהתחלה: המחשבים צריכים לעלות ולהצטרף
        # לפני שהשידור מתחיל, לא אחריו. משיכה בודדת מעירה רק את עצמה,
        # והיא כבר ערה — היא זו שביקשה.
        self.on_opened(group_id, opener_mac, roster)
        return session_id

    def _free_spent_broadcasts(self, opened_by: str) -> None:
        """#5025 (S3b): פינוי שידורים **גמורים** לפני פתיחת הבא, ובמצב של גל אחד -- הודעה מסודרת כשיש גל חי.

        משיכת יוניקאסט אינה עוברת כאן — היא לא נוגעת בו (#60).

        סבב גמור נשאר "רץ" רק כדי שהסיכום יוצג — הוא לא חוסם את הבא לנצח (#35), והוא גם מחזיק חריץ ב-`broadcast_slots`
        כל עוד הוא `running`; הפתיחה החדשה היא הרגע הטבעי לפנות אותו. גל חי אינו נסגר כאן.

        זו אינה האכיפה אלא הבדיקה המקדימה: ההכרעה "גל אחד בכל רגע" (כש-`PARALLEL_ROUNDS` כבוי) היא ב-`open`, באותה
        טרנזאקציה של ה-INSERT (#103). כשהוא דלוק מותרים כמה גלים חיים, וחריג הפורטים הוא `wave_slots.NoWavePort` (#5011).
        """
        live = False
        for current in self.active_broadcasts():
            if self._spent(current):
                self.close(current["id"], opened_by, event="session_autoclose")
            else:
                live = True
        if live and not _parallel_rounds():
            raise SessionError(TAKEN[MULTICAST])

    @staticmethod
    def in_roster(session: sqlite3.Row, mac: str) -> bool:
        """האם הסבב מיועד למכונה הזו. סבב בלי רשימה מיועד לכל הקבוצה."""
        raw = session["roster_json"]
        return raw is None or mac in json.loads(raw)

    def start_now(self, session_id: str, user: str,
                  event: str = "session_start_manual") -> None:
        """התחלה ידנית מהקונסולה. נדחית כשאיש עוד לא הצטרף (#843).

        `record_hello` מצרף רק לסבב `open`, ולכן סבב שהותחל ריק הוא גל
        שאיש אינו יכול להצטרף אליו: השולח ממתין `start_timeout`,
        רושם `send_failed`, והסבב נשאר `running` בלי חברים — מצב שנמדד
        במעבדה 15/09. הבדיקה כאן ולא בקונסולה: ה-API הוא הגבול.
        ההתחלה האוטומטית (`maybe_start`, `room.tick`) אינה עוברת כאן —
        שם התנאי כבר דורש מצטרף.
        """
        if self.joined_count(session_id) == 0:
            raise SessionError("אין מכונות בסבב — המתן שיצטרפו")
        # #3137: גל שהאימג' שלו עוד מוכן לשידור אינו יוצא גם ב"התחל עכשיו" — הוא יוצא מעצמו כשיסתיים
        row = self.conn.execute("SELECT image_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
        held = (self.start_gate(session_id, row["image_id"])
                if self.start_gate is not None and row is not None else None)
        if held is not None:
            raise SessionError(held["he"] + " — הגל ייצא מעצמו כשההכנה תסתיים"
                               if held["state"] == "preparing" else held["error"])
        self._transition(session_id, "open", "running", user, event)

    def start_auto(self, session_id: str) -> None:
        """התחלה אוטומטית — מ-hello, ממבט-על של הקונסולה או מ-tick של
        חדר השיכפולים. שלושת המסלולים חיים בתהליכונים שונים ויכולים
        להגיע לאותו סבב באותו רגע; המעבר עצמו הוא UPDATE מותנה, ולכן
        אחד מנצח והשני מקבל rowcount=0.

        המפסיד אינו כישלון — אבל גם לא מניחים לו. הוא קורא את השורה
        וממשיך רק אם היא באמת running: ראיה חיובית שהמעבר קרה, ולא
        היעדר סימן. מעבר שלא קרה, ושהסבב עדיין אינו רץ, נכשל כרגיל.
        """
        try:
            self._transition(session_id, "open", "running", "", "session_start_auto")
        except SessionError:
            row = self.conn.execute(
                "SELECT state FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row is None or row["state"] != "running":
                raise

    def close(self, session_id: str, user: str,
              event: str = "session_close") -> bool:
        """סוגר סבב, ומחזיר **האם הקריאה הזו היא שסגרה אותו**.

        ה-UPDATE מותנה במצב, ולכן שני תהליכונים שהגיעו לאותו סבב באותו
        רגע מקבלים תשובות שונות: אחד `True` והשני `False`. זו ראיה
        חיובית מי מהם ממשיך — ובחדר השיכפולים היא מה שמונע שני סיומי
        סבב שכל אחד מהם כותב את השורה התחתונה (#177). מי שרק רוצה
        שהסבב ייסגר מתעלם מהערך, כמו קודם.
        """
        row = self.conn.execute(
            "SELECT state, kind FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise SessionError("סבב לא קיים")
        _settle(self.conn)                          # #3706
        with _write_lock, writing(self.conn):
            closed = update_one(
                self.conn,
                "UPDATE sessions SET state = 'closed', closed_at = ?"
                " WHERE id = ? AND state != 'closed'",
                (now_iso(), session_id),
            )
        if not closed:
            return False
        journal(self.conn, event, session_id, user, round_id=session_id)
        # רק שידור מודיע למנוע: סגירת משיכת יוניקאסט אינה עוצרת שידור של סבב
        # שאין לו שום קשר אליה.
        if row["kind"] == MULTICAST:
            self.on_closed(session_id)
        return True

    def fail(self, session_id: str, reason: str,
             related: Callable[[], None] | None = None) -> bool:
        """מסיים סבב שהמשדר שלו נכשל, בלי לקפל אותו ל-``closed`` (#854).

        התביעה היא CAS על ``open/running``. החברים שלא כבר סיימו מקבלים
        מצב טרמינלי באותה טרנזאקציה, כך שאין רגע שבו hello רואה סבב
        שנכשל אבל חבר שעדיין ממתין לזרם שאיננו.
        """
        stamp = now_iso()
        _settle(self.conn)                          # #3706; `related` כותב בלי `_write_lock` (commit=False)
        with _write_lock, writing(self.conn):
            changed = self.conn.execute(
                "UPDATE sessions SET state = 'failed', failed_reason = ?, closed_at = ?"
                " WHERE id = ? AND state IN ('open', 'running')",
                (reason, stamp, session_id),
            ).rowcount
            if changed != 1:
                return False
            self.conn.execute(
                "UPDATE session_members SET state = 'failed', error = ?, updated_at = ?"
                " WHERE session_id = ?"
                " AND state NOT IN ('done', 'failed', 'partial', 'lost')",
                (reason, stamp, session_id),
            )
            if related is not None:
                related()
        return True

    def _spent(self, session: sqlite3.Row) -> bool:
        """סבב שהתחיל וכל מי שהצטרף סיים או נכשל — תצוגת סיכום בלבד (#35).
        גלי חדר השיכפולים מוחרגים: room.py מנהל את מחזורם בעצמו, ופינוי
        מבחוץ היה שומט את חשבון הכוננים של הסבב המצטבר."""
        if session["state"] != "running":
            return False
        group = self.conn.execute(
            "SELECT role FROM groups WHERE id = ?", (session["group_id"],)
        ).fetchone()
        if group is not None and group["role"] == "cloner":
            return False
        members = self.members(session["id"])
        return bool(members) and all(
            m["done"] or m["state"] == "failed" for m in members
        )

    def _transition(self, session_id: str, from_state: str, to_state: str, user: str, event: str) -> None:
        _settle(self.conn)                          # #3706
        with _write_lock, writing(self.conn):
            changed = update_one(
                self.conn,
                "UPDATE sessions SET state = ?, started_at = ? WHERE id = ? AND state = ?",
                (to_state, now_iso(), session_id, from_state),
            )
        if not changed:
            raise SessionError(f"הסבב אינו במצב {from_state}")
        journal(self.conn, event, session_id, user, round_id=session_id)
        if to_state == "running":
            row = self.conn.execute(
                "SELECT id, image_id, kind, prefix FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row["kind"] != MULTICAST:
                return          # משיכת יוניקאסט אינה מפעילה שולח
            if row["prefix"] == ROOM_PREFIX:
                from server.brain import scheduled_cast
                scheduled_cast.started(self.conn, session_id, event)
            self.on_running({
                "id": row["id"],
                "image_id": row["image_id"],
                "joined": self.joined_count(session_id),
            })

    # --- שליפות --------------------------------------------------------------

    def active_broadcasts(self) -> list[sqlite3.Row]:
        """#3898 (S3): **כל** השידורים הפעילים (open/running), הישן ראשון. היום `one_active_broadcast` מרשה אחד, ולכן הרשימה
        באורך 0 או 1; ביום שהאינדקס יורד (גלים במקביל) מי ששואל "האם יש גל חי" חייב לראות את כולם, לא רק את הראשון."""
        return self.conn.execute(
            "SELECT * FROM sessions WHERE state IN ('open', 'running')"
            " AND kind = ? ORDER BY created_at", (MULTICAST,)
        ).fetchall()

    def active_for_group(self, group_id: str, mac: str | None = None) -> sqlite3.Row | None:
        """#5025 (S3b): הגל הפעיל של הקבוצה. כשיש כמה גלים (`PARALLEL_ROUNDS`) ו-`mac` ידוע -- הגל שהמכונה הזו
        **הוזמנה** אליו (`in_roster`); בלי הוזמנה, או בלי `mac`, הוותיק של הקבוצה (כמו קודם)."""
        rows = [row for row in self.active_broadcasts() if row["group_id"] == group_id]
        if mac is not None:
            for row in rows:
                if self.in_roster(row, mac):
                    return row
        return rows[0] if rows else None

    def active_broadcast(self) -> sqlite3.Row | None:
        """השידור הפעיל — החריץ היחיד במערכת (open/running), אם יש."""
        rows = self.active_broadcasts()
        return rows[0] if rows else None

    def latest_failed_broadcast(self) -> sqlite3.Row | None:
        """השידור האחרון, אם נכשל — לתצוגה בלבד ואינו תופס את החריץ."""
        row = self.conn.execute(
            "SELECT * FROM sessions WHERE kind = ?"
            " ORDER BY created_at DESC LIMIT 1", (MULTICAST,)
        ).fetchone()
        return row if row is not None and row["state"] == "failed" else None

    def active(self) -> sqlite3.Row | None:
        """"הסבב" שהמסכים מציגים ושמכונה מצטרפת אליו — זה השידור.

        משיכת יוניקאסט אינה "הסבב" של אף אחד: היא של תחנה אחת, ואין
        למה להצטרף אליה. מי שרוצה אותה שואל `active_pulls` במפורש.
        """
        return self.active_broadcast()

    def active_pulls(self) -> list[sqlite3.Row]:
        """המשיכות שרצות עכשיו. אין תקרה — ואם תהיה, היא תוצהר (#60)."""
        return self.conn.execute(
            "SELECT * FROM sessions WHERE state IN ('open', 'running')"
            " AND kind = ? ORDER BY created_at", (UNICAST,)
        ).fetchall()

    def joined_count(self, session_id: str) -> int:
        return self.conn.execute(
            "SELECT COUNT(*) AS n FROM session_members WHERE session_id = ?",
            (session_id,),
        ).fetchone()["n"]

    def live_count(self, session_id: str) -> int:
        """#1430: חברים שעוד יכולים לקבל זרם — כל מי שאינו במצב סופי.

        מכונה שמגירה אחת שלה נכשלה עדיין `writing` ונספרת; מכונה שכל
        המגירות שלה נכשלו מדווחת `failed` ואינה מתחברת עוד לשולח."""
        return self.conn.execute(
            "SELECT COUNT(*) AS n FROM session_members WHERE session_id = ?"
            " AND state NOT IN ('done', 'failed', 'partial', 'lost')",
            (session_id,),
        ).fetchone()["n"]

    def quiet_ips(self, session_id: str, seconds: int) -> list[str | None]:
        """#1430: הכתובת האחרונה שנראתה (`net_devices`, מה-hello; None כשאינה
        ידועה) של כל חבר שאינו במצב סופי ולא דיווח `seconds` שניות — מהדיווח
        האחרון (`updated_at`) או מתחילת הגל, המאוחר מביניהם (כמו
        `room._mark_lost`, שנותן לכל חבר גרייס מתחילת הגל). חותמת שאינה
        נקראת אינה "שקט" — לא נמדד; חותמת בעתיד (קפיצת שעון, #1947) — לא שקט.
        השולח מצליב אותן מול מי שקיבל את המחיצה הקודמת עד סופה, כמו `lost_ips`."""
        rows = self.conn.execute(
            "SELECT m.updated_at, s.started_at, d.ip FROM session_members m"
            " JOIN sessions s ON s.id = m.session_id"
            " LEFT JOIN net_devices d ON d.mac = m.mac WHERE m.session_id = ?"
            " AND m.state NOT IN ('done', 'failed', 'partial', 'lost')",
            (session_id,),
        ).fetchall()
        now = datetime.now(timezone.utc)
        quiet: list[str | None] = []
        for row in rows:
            refs = [t for t in (_iso(row["updated_at"]), _iso(row["started_at"]))
                    if t is not None]
            if refs and (now - max(refs)).total_seconds() > seconds:
                quiet.append(row["ip"] or None)
        return quiet

    def lost_ips(self, session_id: str) -> list[str | None]:
        """#1950: הכתובת האחרונה שנראתה (`net_devices`, מה-hello) של כל חבר
        `lost` בגל — None כשאינה ידועה. השולח מצליב אותן מול מי שקיבל את
        המחיצה הקודמת עד סופה (`sender.finished_receivers`)."""
        return [row["ip"] or None for row in self.conn.execute(
            "SELECT d.ip FROM session_members m LEFT JOIN net_devices d ON d.mac = m.mac"
            " WHERE m.session_id = ? AND m.state = 'lost'",
            (session_id,),
        ).fetchall()]

    def has_open_membership(self, mac: str, image_id: str) -> bool:
        """#2657: האם המכונה חברה בסבב פתוח (`open`/`running`) של האימג' הזה.
        משיכה (`pulls.open_pull`) היא סבב עם חבר אחד, ולכן נספרת כאן גם היא.
        זה מה ש-`api.source_gate` דורש לפני שהוא מגיש מניפסט, קבצים או רשימת אימות."""
        return self.conn.execute(
            "SELECT 1 FROM session_members m JOIN sessions s ON s.id = m.session_id"
            " WHERE m.mac = ? AND s.image_id = ? AND s.state IN ('open', 'running') LIMIT 1",
            (mac, image_id),
        ).fetchone() is not None

    def is_member(self, session_id: str, mac: str) -> bool:
        return (
            self.conn.execute(
                "SELECT 1 FROM session_members WHERE session_id = ? AND mac = ?",
                (session_id, mac),
            ).fetchone()
            is not None
        )

    def member_done(self, session_id: str, mac: str) -> bool:
        row = self.conn.execute(
            "SELECT done FROM session_members WHERE session_id = ? AND mac = ?",
            (session_id, mac),
        ).fetchone()
        return bool(row and row["done"])

    def members(self, session_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM session_members WHERE session_id = ? ORDER BY mac",
            (session_id,),
        ).fetchall()

    # --- הצטרפות והבשלה ------------------------------------------------------

    def record_hello(self, session: sqlite3.Row, mac: str) -> bool:
        """hello בזמן סבב פתוח = הצטרפות CAS. מחזיר אם המכונה חברה.

        השורה שקיבלנו נקראה לפני הטרנזאקציה ועלולה להיות ישנה. לכן מצב
        ``open`` נבדק בתוך ה-INSERT עצמו; גל שכבר יצא אינו מקבל מאחר.
        """
        if session["state"] != "open":
            return self.is_member(session["id"], mac)
        # שתי הכתיבות הן טרנזאקציה אחת: הצטרפות שנרשמה בלי לאפס את
        # הטיימר היא סבב שיוצא מוקדם מדי. `writing` מוודא שכישלון של
        # השנייה אינו משאיר את הנעילה של הראשונה יתומה (#290).
        _settle(self.conn)                          # #3706: `_settle` → `_write_lock` → `writing`
        with _write_lock, writing(self.conn):
            inserted = self.conn.execute(
                "INSERT INTO session_members (session_id, mac, updated_at)"
                " SELECT id, ?, ? FROM sessions"
                " WHERE id = ? AND state = 'open'"
                " ON CONFLICT (session_id, mac) DO NOTHING",
                (mac, now_iso(), session["id"]),
            ).rowcount
            if inserted != 1:
                return self.is_member(session["id"], mac)
            self.conn.execute(
                "UPDATE sessions SET last_join_at = ?"
                " WHERE id = ? AND state = 'open'",
                (self.now(), session["id"]),
            )
        return True

    def starts_in_seconds(self, session: sqlite3.Row) -> int:
        now = self.now()
        last_join = session["last_join_at"]
        # A wall-clock correction must not pin an open session until a
        # persisted future epoch catches up.  Treat a future anchor as an
        # already-expired wait; normal past anchors retain the old deadline.
        if last_join > now:
            return 0
        deadline = last_join + session["wait_seconds"]
        return max(0, int(deadline - now))

    def view(self, session: sqlite3.Row, library) -> dict:
        """הסבב כפי שהמסך מציג אותו. המימוש ב-`session_view.py`."""
        from server.rounds import session_view      # noqa: PLC0415 — נמנע ממעגל ייבוא
        return session_view.build(self, session, library)

    def would_start(self, session: sqlite3.Row) -> bool:
        """האם תנאי ההתחלה הכפול מתקיים עכשיו. **קריאה בלבד** — `maybe_start`
        מיישם אותו, והתצוגה של מה שמחשב יקבל באתחול (#2550) שואלת אותו בלי
        להתחיל דבר: אותה הכרעה, בלי מקום שבו שתיים יכולות להיפרד.

        המספר שהוצהר הושג, או שהטיימר מהמצטרף האחרון פקע (ובתנאי שיש
        לפחות מצטרף אחד — סבב ריק לא מתחיל מעצמו, הוא נסגר מהקונסולה).
        """
        if session["state"] != "open":
            return False
        group = self.conn.execute(
            "SELECT role FROM groups WHERE id = ?", (session["group_id"],)
        ).fetchone()
        if group is not None and group["role"] == "cloner":
            # גל של חדר השיכפולים: המוכנות נמדדת בכוננים, לא במחשבים,
            # ואין טיימר. room.py מחליט מתי הוא יוצא.
            return False
        joined = self.joined_count(session["id"])
        return joined >= session["expected_clients"] or (
            joined > 0 and self.starts_in_seconds(session) == 0
        )

    def maybe_start(self, session: sqlite3.Row) -> sqlite3.Row:
        """מיישם את תנאי ההתחלה הכפול (`would_start`). מוחזרת השורה העדכנית."""
        if self.would_start(session):
            self.start_auto(session["id"])
            return self.conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session["id"],)
            ).fetchone()
        return session
