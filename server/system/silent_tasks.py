"""#2905 — משימה `running` שהמכונה שלה הפסיקה לדווח נסגרת `failed`, בשמה.

עד כאן היציאות מ-`running` היו דיווח של הסוכן, המניפסט, ביטול ידני, UPS ועליית
השרת (`reconcile`). **שום דבר לא מדד שקט.** שני מקרים נשארו `running` לנצח:

* **קליטה שמחשב הבנייה עזב באמצעה** (כובה, עלה ל-Windows). `busy_db.reason`
  אמר "קליטת אימג' רצה" — ולכן הגיבוי היומי, האתחול המתוזמן ו"החל עדכון" חיכו
  בשקט, ובלי האתחול גם `reconcile_on_start` לא הגיע. `order_capture` ענה 409.
* **משימת המקור של סבב ישיר שהגל שלו נגמר.** `room._finish_wave` סוגר את הסבב
  ומשאיר את המשימה, **במכוון**, לדיווח הסופי של המקור (גל שנגמר אינו ראיה
  שהמקור סיים — `test_direct_server`). מקור שלא ידווח עוד השאיר אותה `running`,
  וכל משימה חדשה לאותו מחשב בנייה סורבה.

**הראיה לחיים:** `tasks.updated_at` — זז בכל דיווח של הסוכן (`progress_loop`, כל
~2ש' לכל אורך המשימה, גם בזמן שאלת הכיווץ) ובסוף כל העלאה — ובקליטה גם ה-mtime של
קבצי אזור הביניים, שזז עם כל בייט שמגיע (העלאה של מחיצה גדולה נמשכת דקות). אף
קורא אינו כותב `updated_at` של משימה. חותמת שאינה נקראת אינה "שקט": לא נמדד, ולא
מכריזים (אותה הכרעה כמו K-SILENT של המשיכות ו-K-LOST של הגל, `brain.silence`).

**מה לא נסגר כאן:** `pending` (מפעיל רשאי להזמין קליטה ממחשב כבוי — #1576),
`verifying` (האימות של השרת עצמו), ומשימה שמכונה אותחלה באמצעה וחזרה בתוך
תקרת השקט (`silence.SILENT_S`, 600 ש') — `active_task` מחזיר לה אותה כרגיל. וקפיצת שעון קיר אינה שקט:
`clockstep.rebase` מזיז גם את `updated_at` של משימות `running` (#1947).

**ושקט של השרת אינו שקט של המכונה.** שרת שהיה למטה עשר דקות (עדכון, אתחול) לא
שמע איש — וקליטה או מקור חיים ידווחו שוב שניות אחרי שהוא עונה. לכן השקט נמדד
מ-`max(updated_at, עליית השרת)`: עד תקרת השקט אחרי העלייה שום משימה אינה
נסגרת כאן. העלייה נמדדת בשעון שאינו קופץ (`clockstep._mono`), ולכן גם קפיצת שעון
אינה מקצרת אותה.

רץ משעון החדר (`app._room_clock`), כמו `pulls.background_sweep`.
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from server.brain import silence
from server.core import touch
from server.core.cleanup import size_before
from server.core.tasks import staging_dir
from server.library import capture_resume
from server.db import _write_lock, journal, now_iso, SqlConnection, update_one, writing
from server.system import clockstep

log = logging.getLogger("imagesrv.silent_tasks")

#: #2905, #3657: מעל כמה שניות בלי דיווח ובלי בייט חדש משימה `running` נסגרת `failed` -- 600 ש', ההשוואה וחסד העלייה של השרת --
#: הוא החלטה של המוח (`brain.silence.judge_task`, כלל K-SILENT). כאן נאסף הרגע האחרון שהמכונה הראתה חיים, ומתבצעת התוצאה.


def _parse(stamp: object) -> datetime | None:
    try:
        value = datetime.fromisoformat(stamp) if isinstance(stamp, str) and stamp else None
    except ValueError:
        return None
    return value if value is not None and value.tzinfo is not None else None


def _last_sign_of_life(row: sqlite3.Row, library_root: Path) -> datetime | None:
    """הרגע האחרון שבו המכונה הראתה שהיא חיה, או `None` כשאי-אפשר לדעת."""
    last = _parse(row["updated_at"])
    if last is None or row["type"] != "capture":
        return last
    try:
        folder = staging_dir(library_root, row["id"])
        newest = folder.stat().st_mtime
        with os.scandir(folder) as entries:
            for entry in entries:
                try:
                    newest = max(newest, entry.stat().st_mtime)
                except FileNotFoundError:          # removed between the listing and the stat
                    continue
    except FileNotFoundError:                      # nothing uploaded yet (shrink, first partition)
        return last
    except (OSError, ValueError):                  # cannot read it: not measured, not silence
        return None
    return max(last, datetime.fromtimestamp(newest, timezone.utc))


def _keep_complete_partitions(conn: SqlConnection, root: Path, row: sqlite3.Row) -> None:
    """#5001: a capture that went silent (cable, power) keeps the partitions that were fully uploaded and verified,
    bound to the machine and the disk serial, for `capture_resume.RESUME_TTL_S`. Never blocks the failing: a
    keep that could not be done is a line in the journal, and the area is deleted as before."""
    try:
        kept = capture_resume.keep(root, staging_dir(root, row["id"]), row["mac"], row["disk_serial"])
    except (OSError, ValueError) as exc:
        journal(conn, "capture_resume_keep_failed",
                f'{row["id"]} {type(exc).__name__}: {" ".join(str(exc).split())[:150]}', machine=row["mac"])
        return
    if kept:
        journal(conn, "capture_resume_kept", f'{row["id"]} {" ".join(kept)}', machine=row["mac"])


def _drop_staging(conn: SqlConnection, root: Path, row: sqlite3.Row) -> None:
    """#3695: מחיקת אזור הביניים של קליטה שנכשלה נשארת אוטומטית (CG-S30 בקטלוג, הכרעת נדב 18/11: אין שם מה להציל), אבל
    כשל במחיקה נרשם ביומן. "לא הצלחנו למחוק" אינו "נמחק" (עיקרון 5). אזור שאינו קיים (עוד לא עלה בייט) אינו כשל."""
    folder = staging_dir(root, row["id"])
    what = f'silent capture staging of {row["id"]}'
    started = time.monotonic()
    size, files = size_before(folder)               # read BEFORE: after the delete there is nothing to read (#3125, A-DSK-23)
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return
    except OSError as exc:
        touch.note("cleanup", started, bytes=size, files=files, removed=str(not os.path.lexists(folder)).lower(), what=what)
        log.warning("silent capture %s: staging area %s was not deleted: %s", row["id"], folder, exc)
        journal(conn, "capture_staging_delete_failed",
                f'{row["id"]} {folder} {type(exc).__name__}: {" ".join(str(exc).split())[:150]}', machine=row["mac"])
        return
    touch.note("cleanup", started, bytes=size, files=files, removed=str(not os.path.lexists(folder)).lower(), what=what)


def sweep(conn: SqlConnection, store, library_root: str | Path, up_since: float,
          now: datetime | None = None) -> list[str]:
    """סוגר כל משימה `running` ששקטה. מחזיר את המזהים שנסגרו.

    **#3657: ההחלטה (התקרה, ההשוואה וחסד העלייה של השרת) היא של המוח** --
    `brain.silence.judge_task`, K-SILENT -- נרשמת ב-`brain_decisions` עם הראיות
    לפני הסגירה והתוצאה אחריה. כאן נאסף הרגע האחרון שהמכונה הראתה חיים, ומתבצעת
    התוצאה. אין החלטה מהמוח = המשימה לא נסגרת (עיקרון 5).

    `up_since` — מתי השרת התחיל לענות, בשעון של `clockstep._mono`."""
    now = now or datetime.now(timezone.utc)
    clockstep.guard(conn, store, now)              # #1947: before any stamp is read
    if silence.silent_task_grace(clockstep._mono() - up_since):
        return []                                  # the server was the silent one
    root = Path(library_root)
    closed: list[str] = []
    for row in conn.execute(
            "SELECT id, mac, type, updated_at, disk_serial FROM tasks WHERE state = 'running'").fetchall():
        call = silence.decide_task(conn, task_id=row["id"], mac=row["mac"], task_type=row["type"],
                                   last=_last_sign_of_life(row, root), now=now)
        if call is None or call.verdict != silence.FAIL_SILENT:
            continue
        reason = call.reason
        rows = silence.record(conn, [call], round_id=row["id"], entity_kind="machine")
        # מותנה בחותמת שנקראה: דיווח שהגיע בינתיים מנצח (#54: update_one משחרר נעילה).
        with _write_lock, writing(conn):
            changed = update_one(
                conn,
                "UPDATE tasks SET state = 'failed', error = ?, updated_at = ?"
                " WHERE id = ? AND state = 'running' AND updated_at = ?",
                (reason, now_iso(), row["id"], row["updated_at"]),
            )
        if not changed:
            silence.settle(conn, rows.get(row["mac"]), "דיווח הגיע בין ההחלטה לסגירה: המשימה לא נסגרה")
            continue
        silence.settle(conn, rows.get(row["mac"]), "השרת הכשיל את המשימה")
        capture = row["type"] == "capture"
        if capture:                                # #1915: like `capture._fail`
            _keep_complete_partitions(conn, root, row)   # #5001: before the delete -- what finished and was verified stays
            _drop_staging(conn, root, row)
        journal(conn, "capture_failed" if capture else "direct_failed",
                f'{row["id"]} {reason}', machine=row["mac"])
        closed.append(row["id"])
    return closed


def background_sweep(conn: SqlConnection, store, library_root: str | Path,
                     up_since: float) -> bool:
    """`sweep` משעון הרקע: לעולם אינו זורק, אבל כשל נרשם ביומן ולא נבלע."""
    try:
        sweep(conn, store, library_root, up_since)
        return True
    except Exception as exc:      # noqa: BLE001 — לא מפיל את לולאת הרקע
        log.exception("silent task sweep failed")
        try:
            journal(conn, "task_sweep_failed",
                    " ".join(f"{type(exc).__name__}: {exc}".split())[:200])
        except Exception:         # noqa: BLE001 — גם היומן לא מפיל את הלולאה
            log.exception("silent task sweep failure was not journaled")
        return False
