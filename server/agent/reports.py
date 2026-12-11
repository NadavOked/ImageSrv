"""קליטת דיווחי ההתקדמות — ממשק 4.

הדיווח מגיע כל 2 שניות מכל מכונה כותבת. נשמר מצב אחרון לכל חבר סבב,
כדי שהקונסולה תציג התקדמות חיה; מעברים חשובים (done, failed) נרשמים
ביומן פעם אחת, לא כל 2 שניות.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import uuid
from datetime import datetime

from boot.grub_menu import normalize_mac as lenient_mac

from server.library import capture_detail
from server.agent import beeps as beep_report, cloner_cpu, restore_stages
from server.rounds import drawer_cancel
from server.agent import db_update_log
from server.disks import disk_failures, slot_names, slow_write, smart_history
from server.system import steadyclock
from server.db import _settle, _write_lock, journal, now_iso, SqlConnection, update_one, writing
from server.core.tasks import CAPTURE_STAGES, OPEN_STATES, claim_task

log = logging.getLogger("imagesrv.reports")

#: כמה מהמחרוזת הגולמית נכנס ליומן ולפלט. `lenient_mac` מוריד כל תו
#: שאינו הקסה, ולכן גוף עוין יכול לעטוף 12 ספרות בכמה שירצה — היומן
#: מראה את מה שנשלח, לא מאחסן אותו לפי אורכו.
_RAW_SHOWN = 32

#: המצבים שבהם המכונה סיימה את חלקה — יש מה לרשום ביומן, ואין מה לחכות
#: לו יותר (ממשק 4). `partial` הוא השלישי שבהם (#67): חלק מהמגירות
#: נכתבו וחלק נכשלו. הוא מסיים כמו `done` — אחרת גל שלם היה נתקע על
#: מכונה שכבר אמרה את דברה — אבל **אינו** מדליק את `done`, שהוא הראיה
#: החיובית להצלחה מלאה ומכאן הלאה נספר ככזו (עיקרון 5).
TERMINAL = ("done", "failed", "partial")

#: כל מצב שהסוכן מדווח בו על עצמו (`build_progress` ב-`progress.sh`,
#: השדה `state` העליון). מקורם: `waiting` (ברירת המחדל), `writing`,
#: `verifying`, `naming`, `done`, `failed`, `partial` במסלול הסבב/
#: המגירות, ו-`capturing`/`failed` במסלול הקליטה. #772: מצב שאינו כאן
#: נדחה במקום להיכתב בשקט — דיווח בלי `state` (שהופך ל-`""`) או עם ערך
#: שרירותי היה מציב מצב לא-טרמינלי לנצח ותוקע את הגל (עיקרון 5).
#: `sending` (#715) — מחשב הבנייה שמשדר מהדיסק שלו (משימת `direct_send`).
VALID_STATES = frozenset(
    {"waiting", "writing", "verifying", "naming", "staging", "capturing", "sending"} | set(TERMINAL)
)

#: #720: מצבי ה-staging של הדרייברים בדיווח הסיום (`drivers.state`).
#: `skipped` = לא יעד Windows; `no_match` = יש מלאי ואין חבילה; `failed`
#: = ניסינו ולא הצלחנו (הסיבה ב-`error`) — והשחזור עצמו `done` בכל מקרה.
DRIVER_STATES = frozenset({"staged", "no_match", "skipped", "failed"})


def well_formed_drivers(value: object) -> dict | None:
    """השדה `drivers` של הדיווח בצורתו התקנית, או ``None`` — שדה חסר או
    פגום אינו נכתב (ואינו דורס ערך קודם), כמו כל שדה לא ידוע."""
    if not isinstance(value, dict) or value.get("state") not in DRIVER_STATES:
        return None
    packages = value.get("packages")
    if not isinstance(packages, list) or not all(isinstance(p, str) for p in packages):
        return None
    out: dict = {"state": value["state"], "packages": packages[:64]}
    for key in ("error", "reason"):
        if isinstance(value.get(key), str):
            out[key] = value[key][:300]
    boot = _well_formed_boot(value.get("boot"))
    if boot is not None:
        out["boot"] = boot
    linux = _well_formed_linux(value.get("linux"))
    if linux is not None:
        out["linux"] = linux
    return out


#: #3064 (G7, S42/S43): מפתחות אופציונליים של `udp_drops` שמסבירים אובדן, ואינם מונים: `rcvbuf_asked`/`rcvbuf_bytes` =
#: ה-SO_RCVBUF שהתבקש ומה שהקרנל נתן באמת (`chunkcast`, בגל חתיכות); `pass_word` = איך המעבר
#: האחרון של מקלט החתיכות נגמר (`chunkcast`: complete, ended, stalled, no-stream...). **נשמרים כמו שהם**, ואינם מסוננים
#: לפי רשימה סגורה של מילים: מילה חדשה של `chunkcast` נשמרת, ורק צורה פגומה היא "לא נקרא".
_UDP_DROPS_EXTRA = {
    "rcvbuf_asked": lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0,
    "rcvbuf_bytes": lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0,
    "pass_word": lambda v: isinstance(v, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,31}", v) is not None,
}

#: #3168: מה שגל חתיכות מוסיף ל-`udp_drops` מעבר ל-rcvbuf/inerrors
CHUNK_LOSS_FIELDS = ("abandoned", "softnet", "nic")


def well_formed_udp_drops(payload: dict) -> dict | None:
    """`udp_drops` של הדיווח (הכרעת נדב 17/10, `agent/lib/core/waits.sh`):
    `{"rcvbuf", "inerrors"}` — מספר שלם לא שלילי, או null = "לא נקרא".

    None = השדה **חסר** — הערך הקודם נשאר (COALESCE; דיווח לפני המחיצה
    הראשונה). שדה **פגום** אינו נזנח אלא נשמר כ"לא נקרא": הסכום גדל רק
    לאורך הזרם, ודיווח סופי פגום שהיה משאיר את האפס של מחיצה קודמת היה
    נקרא כ"המקלט נקי" (עיקרון 5)."""
    if "udp_drops" not in payload:
        return None
    value = payload["udp_drops"]
    unread = {"rcvbuf": None, "inerrors": None}
    if isinstance(value, dict):
        # #3064 (G7): גל חתיכות מוסיף את החתיכות שהמקלט נטש באמצע (`agent/lib/restore/chunkloss.sh`), ו-#3168
        # את מה שתור הקלט של המעבד (`softnet`) והכרטיס (`nic`, `ethtool -S`) זרקו.
        # סוכן שלא מדד אינו שולח את השדות -- וחסר נשאר חסר, לא "0 נטישות".
        for field_name in CHUNK_LOSS_FIELDS:
            if field_name in value:
                unread[field_name] = None
    if not isinstance(value, dict):
        return unread
    # #3064 (G7): מה שנשלח נשמר; מה שלא נשלח חסר (לא 0 ולא null). שדה כזה שפגום הוא "לא נקרא" **לבדו**: הוא אינו
    # מאבד את המונים (ש-K7 קורא), והמונים הפגומים אינם מוחקים אותו.
    extra = {key: (value[key] if ok(value[key]) or value[key] is None else None)
             for key, ok in _UDP_DROPS_EXTRA.items() if key in value}
    out = {}
    for key in unread:
        got = value.get(key)
        if got is not None and (not isinstance(got, int) or isinstance(got, bool)
                                or got < 0):
            return {**unread, **extra}
        out[key] = got
    return {**out, **extra}


#: #1331: דרייבר האחסון ה-in-box של הדיסק שנכתב (`agent/lib/postdeploy/bootstorage.sh`).
#: `enabled` = נכתב ונקרא חזרה · `already` = כבר boot-start · `skipped` =
#: סוג דיסק שאין לו מיפוי · `failed` = ניסינו ולא הצלחנו (הסיבה ב-`error`).
BOOT_STATES = frozenset({"enabled", "already", "skipped", "failed"})


def _well_formed_boot(value: object) -> dict | None:
    """`drivers.boot` בצורתו התקנית, או ``None``. פגום נזנח לבדו —
    תוצאת ה-staging שסביבו נשמרת."""
    if not isinstance(value, dict) or value.get("state") not in BOOT_STATES:
        return None
    out: dict = {"state": value["state"]}
    for key, cap in (("service", 32), ("error", 300), ("reason", 300)):
        if isinstance(value.get(key), str):
            out[key] = value[key][:cap]
    return out


#: #1331 T8: ה-initramfs של יעד לינוקס (`agent/lib/postdeploy/linuxdrivers.sh`, בדיקה
#: בלבד). `generic` = מודול ה-bus של הדיסק נמצא ב-initrd או מובנה בקרנל ·
#: `hostonly` = לא נמצא — הדיסק עלול לא לעלות על מכונה אחרת · `unsupported`
#: = מבנה שלא נבדק (בלי initrd, /boot נפרד) · `failed` = הבדיקה עצמה נשברה ·
#: `skipped` = סוג דיסק שאין לו מיפוי. רק `generic` הוא ראיה (עיקרון 5).
LINUX_STATES = frozenset({"generic", "hostonly", "unsupported", "failed", "skipped"})


def _well_formed_linux(value: object) -> dict | None:
    """`drivers.linux` בצורתו התקנית, או ``None``. פגום נזנח לבדו."""
    if not isinstance(value, dict) or value.get("state") not in LINUX_STATES:
        return None
    out: dict = {"state": value["state"]}
    for key, cap in (("module", 32), ("kver", 64), ("initrd", 128), ("os", 80),
                     ("error", 300), ("reason", 300)):
        if isinstance(value.get(key), str):
            out[key] = value[key][:cap]
    return out


def _journal_linux(conn: SqlConnection, outcome: dict | None, where: str,
                   named: str = "", *, machine: str | None = None,
                   round_id: str | None = None) -> None:
    """#1331: יעד לינוקס שה-initramfs שלו לא אומת — שורת יומן, פעם אחת, עם
    המעבר הטרמינלי. `generic` ו-`skipped` אינם נרשמים."""
    linux = outcome.get("linux") if outcome else None
    if linux and linux["state"] in ("hostonly", "unsupported", "failed"):
        journal(conn, "linux_initramfs_warning",
                f"{where} — {linux['state']}: {linux.get('error', '?')}{named}",
                machine=machine, round_id=round_id)


def _journal_boot(conn: SqlConnection, outcome: dict | None, where: str,
                  named: str = "", *, machine: str | None = None,
                  round_id: str | None = None) -> None:
    """#1331: דרייבר אחסון שלא הוגדר לעלייה — שורת יומן, פעם אחת, עם
    המעבר הטרמינלי. `enabled`/`already` אינם נרשמים: אין בהם מה לעשות."""
    boot = outcome.get("boot") if outcome else None
    if boot and boot["state"] == "failed":
        journal(conn, "boot_storage_failed",
                f"{where} — {boot.get('service', '?')}: {boot.get('error', '?')}{named}",
                machine=machine, round_id=round_id)

#: `lost` — השרת קבע שחבר לא דיווח כלל מעל הספָּף. **לא** `done` (אין
#: ראיה שכתב) ו**לא** `failed` (הוא מעולם לא דיווח כישלון): פשוט לא ידוע
#: מה קרה לו (#450). זהו מצב ש**השרת** קובע ב-`room.tick`, ולכן הוא
#: **אינו** ב-VALID_STATES — סוכן אינו יכול לטעון אותו על עצמו (#772).
LOST = "lost"

#: החברים שהגל אינו ממתין להם עוד: הטרמינליים שהסוכן מדווח, ועוד `lost`
#: שהשרת קובע. `tick` בודק מול זה, לא מול `TERMINAL` — מכונה שנעלמה
#: לעולם אינה מדווחת מצב סופי, ובלי `lost` הגל היה תקוע לנצח (#450).
FINAL = frozenset({*TERMINAL, LOST})


_NODE_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,32}\Z")


def _target_name(target: dict) -> str:
    """#4671: השם שהדיווח נוקב ליעד: `node` כשהסוכן שלח אותו, ואחרת `dev`.

    `dev` הוא השם שהסבב **בחר** בו את היעד, והוא נשאר המפתח של כל השרת (תוכנית הגל, ה-hello, ה-serial). מגירה שחזרה
    בשם אחר שומרת אותו, ושמה הנוכחי ב-`node`. "sda" שבשורת הכשל היה בינתיים שם של דיסק זר, והמפעיל היה מחליף דיסק תקין.
    `node` שאינו שם התקן תקין (או אינו מחרוזת) לא נקרא: חוזרים ל-`dev`, כמו סוכן ישן שאינו שולח אותו."""
    node = target.get("node")
    if isinstance(node, str) and _NODE_NAME.match(node):
        return node
    return str(target.get("dev", "?"))


def ingest(conn: SqlConnection, payload: dict,
           token: str | None = None) -> dict:
    """`token` — כותרת `X-Imagesrv-Task-Token` של הבקשה, אם נשלחה.
    נבדק **רק** במסלול המשימה (#855); לסבב אין אסימון."""
    session_id = payload.get("session_id")
    task_id = payload.get("task_id")
    raw_mac = payload.get("mac")
    state = payload.get("state", "")
    targets = payload.get("targets")
    if not raw_mac or not isinstance(targets, list) or not (session_id or task_id):
        return {"ok": False, "error": "missing session_id/task_id, mac or targets",
                "code": "bad_report"}

    # #772: המצב מאומת מול הקבוצה המוכרת לפני כל כתיבה. ערך ריק או לא
    # מוכר אינו "התקדמות שלא זיהינו" אלא קלט פגום — הוא נדחה בשמו ואינו
    # נכתב, אחרת מצב החבר נהיה `""`, לעולם אינו טרמינלי, ו-tick נתקע.
    if state not in VALID_STATES:
        return {"ok": False, "error": f"unknown state: {state!r}",
                "code": "bad_state"}

    # MAC מנורמל לפני כל נגיעה ב-DB — אותה פונקציה שבה משתמשים hello
    # ו-pulls, כי הן אלה שיצרו את השורה שאנחנו מחפשים. הצד השני של
    # ההשוואה קנוני לפי הסכימה (`db.py`: "קנוני: lowercase עם נקודתיים"),
    # והשוואה גולמית מולו החזירה "אינה חברה" על מכונה שכן חברה (#108).
    mac = lenient_mac(raw_mac)
    if mac is None:
        # עיקרון 5: "לא הצלחנו לקרוא את המזהה" ו"המכונה אינה חברה" הם
        # שני מצבים שונים. קלט שאינו MAC אינו טענה על חברוּת, ולכן הוא
        # מקבל קוד משלו ואינו נרשם כדיווח-מחוץ-לסבב.
        log.warning("progress report with a malformed mac: %r",
                    # false positive (CodeQL py/log-injection): %r מבריח שורה חדשה ותווי בקרה (#291)
                    str(raw_mac)[:_RAW_SHOWN])
        return {"ok": False, "error": "missing or malformed mac", "code": "bad_mac"}
    sent_as = _sent_as(raw_mac, mac)

    if task_id:
        return _ingest_task(conn, task_id, mac, state, targets, sent_as, token,
                            stage=payload.get("stage"))
    # From here on `session_id` is set: the first check refused a report with neither, and `task_id` returned above (#4294).
    assert session_id is not None   # narrows the type for mypy only: the first check guarantees it (#4294)

    # #557: סבב שנסגר אינו מקבל דיווחים. עד כאן הוא קיבל — והחזיר
    # `200 OK` — ולכן `progress_loop` בסוכן, שלולאתו אינסופית ובולעת
    # את התשובה ב-`|| true`, המשיך לדווח עליו **לנצח**. נמדד 08/09:
    # שתי מכונות דיווחו על `ses_277091d3` במשך 50 דקות אחרי שנסגר,
    # אלפי בקשות — **ולכן לא הצטרפו לגל הבא.**
    #
    # זה בדיוק מה ש-#535 תיקן למשימות; מסלול הסבב לא קיבל את אותו
    # טיפול. אותה תשובה בשם, ואותו רישום ביומן.
    session = conn.execute(
        "SELECT state, failed_reason FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if session is None or session["state"] not in ("open", "running"):
        journal(conn, "report_on_closed_session", f"{mac} for {session_id}{sent_as}",
                machine=mac, round_id=session_id)
        closed = {"ok": False, "error": "this session is no longer open", "code": "not_open"}
        # #1928 (S4): סבב שנכשל אומר למכונה **למה** — "קובץ מחיצה חסר באימג'"
        # ולא רק "השרת סגר את הסבב", כדי שהמפעיל לא ינסה שוב ושוב.
        reason = _closed_reason(conn, session_id, session)
        if reason:
            closed["reason"] = reason
        return closed

    row = conn.execute(
        "SELECT state, done, targets_json FROM session_members"
        " WHERE session_id = ? AND mac = ?",
        (session_id, mac),
    ).fetchone()
    if row is None:
        # מדווח שאינו חבר — לא מפוצצים, אבל גם לא סופרים אותו בשקט.
        # `sent_as` נכנס כדי שהיומן יאבחן ולא יסתיר: הצורה הקנונית היא
        # מה שמחפשים בטבלה, והצורה שנשלחה היא מה שמסביר לקוח חריג.
        journal(conn, "report_from_nonmember", f"{mac} for {session_id}{sent_as}",
                machine=mac, round_id=session_id)
        return {"ok": False, "error": "not a member of this session", "code": "not_member"}

    # #771: מצב טרמינלי הוא בלתי-משתנה. חבר שכבר `done`/`failed`/`partial`
    # סיים את חלקו — יש לו ראיה חיובית להשלמה — ודיווח נוסף idempotent:
    # לא דורסים state ולא targets_json. בלי השומר הזה `done` כפול עם
    # `targets=[]` היה מוחק את targets_json → `_tally` סופר 0 מגירות
    # שהושלמו → גל שיכפול נוסף (re-image!); ו-`writing` מאוחר היה מרגרס
    # את `done` ל-לא-טרמינלי → תוקע את הגל. מחזירים ok בלי לסגת (עיקרון 5).
    if row["state"] in TERMINAL:
        return {"ok": True}

    previous_targets = row["targets_json"]
    was_cancelled = _cancelled_devs(previous_targets)
    _clean_target_drivers(targets)
    restore_stages.clean_targets(targets)   # #1883: marks → durations, or dropped
    targets = stamp_movement(previous_targets, targets)
    targets = stamp_done_serials(conn, mac, previous_targets, targets, session_id)
    from server.brain import evictceil                # noqa: PLC0415 -- #5022 (K-EVICT): how long a drawer stood on its disk, seen in the wave; אינו זורק
    evictceil.observe(session_id, mac, targets)
    bytes_written = sum(_int(t.get("bytes_written")) for t in targets)
    bytes_total = sum(_int(t.get("bytes_total")) for t in targets)
    errors = "; ".join(
        f"{_target_name(t)}: {t['error']}" for t in targets if t.get("error")
    )
    # #720: תוצאת ה-staging — נכתבת כשהגיעה, ונשארת (COALESCE) כשלא.
    drivers = well_formed_drivers(payload.get("drivers"))
    drops = well_formed_udp_drops(payload)
    cpu = cloner_cpu.well_formed(payload.get("cpu"))   # #1885: רק בדיווח הסופי
    beeps = beep_report.well_formed(payload.get("beeps"))   # #3125 (S62): הצלילים של הסבב, בכל דיווח

    previous = row["state"]
    # #2753/#54: ה-UPDATE וה-commit בתוך אותה נעילה (`agent_progress` רץ בתהליכון
    # מהמאגר מאז #2749, ולכן מתחרה בכותבים אחרים). `_settle` לפני הנעילה — סדר
    # הנעילות של #457; ה-`journal` שאחרי הבלוק לוקח את `_write_lock` בעצמו
    # (אינו RLock), ולכן נשאר מחוץ לו.
    _settle(conn)
    with _write_lock, writing(conn):
        # #4680: the terminal check above read the row OUTSIDE this lock. A stale `verifying` that was already past it
        # (the server was slow, 3-10 s per POST, and an old report was processed together with the final one) wrote
        # over a `done` that landed in between: the machine finished and powered off, then was marked `lost`. The
        # state is claimed in the WHERE, as `_ingest_task` does (#535): a member that is terminal by now is not touched.
        claimed = conn.execute(
            "UPDATE session_members SET state = ?, bytes_written = ?, bytes_total = ?,"
            " error = ?, done = ?, targets_json = ?, updated_at = ?,"
            " drivers_json = COALESCE(?, drivers_json),"
            " udp_drops_json = COALESCE(?, udp_drops_json),"
            " cpu_json = COALESCE(?, cpu_json),"
            " beeps_json = COALESCE(?, beeps_json)"
            " WHERE session_id = ? AND mac = ?"
            " AND state NOT IN ('done', 'failed', 'partial')",   # = TERMINAL; the test runs every one of them
            (
                state, bytes_written, bytes_total, errors or None,
                1 if state == "done" else row["done"],
                json.dumps(targets), now_iso(),
                json.dumps(drivers, ensure_ascii=False) if drivers else None,
                json.dumps(drops) if drops else None,
                json.dumps(cpu) if cpu else None,
                json.dumps(beeps) if beeps is not None else None,
                session_id, mac,
            ),
        )
    if claimed.rowcount != 1:
        return {"ok": True}   # #4680: it became terminal while this report waited -- same answer as the #771 guard, nothing else runs

    # #3041/#3125: what the machine itself felt in this chunk wave (S46-S50) -- kept per wave for the brain's learning.
    # Absent = the agent did not measure (an older agent): nothing is written. Never raises.
    from server.brain import wavesense                   # noqa: PLC0415
    senses = wavesense.well_formed(payload.get("wave_senses"))
    wavesense.record(conn, session_id, mac, senses)
    # #3064 (B5, X13): would HTTP in parallel with the stream open for each drawer -- by its write queue. Shadow only
    from server.brain import parallelhttp                # noqa: PLC0415
    parallelhttp.observe(conn, session_id, mac, senses)
    # #3125 (L12, U5, U6): sentences the agent knew and the journal did not -- once each, in the server's journal. Never raises.
    from server.agent import round_notes                 # noqa: PLC0415
    round_notes.record(conn, session_id, mac, payload.get("round_notes"))

    if previous == LOST:
        # #3064 שלב 5: חבר שסומן `lost` דיווח שוב באותו סבב -- תצפית לזיכרון של המוח. לעולם אינו זורק
        from server.brain import recall                  # noqa: PLC0415
        recall.returned(conn, mac, session_id)

    if state != previous and state in TERMINAL:
        target = {"machine": mac, "round_id": session_id}   # #1296
        journal(conn, f"client_{state}", f"{mac} in {session_id}" + (f" — {errors}" if errors else ""),
                **target)
        # #720: "הושלם, דרייברים לא הונחו" הוא מצב שהמפעיל צריך לראות ביומן,
        # לא רק בכרטיס — פעם אחת, עם המעבר הטרמינלי.
        if drivers and drivers["state"] == "failed":
            journal(conn, "drivers_failed",
                    f"{mac} in {session_id} — {drivers.get('error', '?')}", **target)
        elif drivers and drivers["state"] == "staged":
            journal(conn, "drivers_staged",
                    f"{mac} in {session_id} — {', '.join(drivers['packages'])}", **target)
        _journal_boot(conn, drivers, f"{mac} in {session_id}", **target)
        _journal_linux(conn, drivers, f"{mac} in {session_id}", **target)
        cloner_cpu.note_final(conn, mac, session_id, cpu)   # #1885: throttle שעלה — ביומן
        beep_report.note_final(conn, mac, session_id, beeps)   # #3125: מה נשמע ומה לא — שורה אחת
        from server.brain import agentsenses              # noqa: PLC0415 -- #3064: חושי הסוכן והזהות של האימג', בצל; אינו זורק
        agentsenses.note_final(conn, mac, session_id, payload.get("senses"), targets)
        from server.brain import rxlimit                  # noqa: PLC0415 -- B59: מה הגביל את הקצב בצד המקלט, בצל; אינו זורק
        rxlimit.note_final(conn, mac, session_id, payload.get("senses"))
        from server.brain import drawertune               # noqa: PLC0415 -- #3816 (K17): what the agent chose for the drawers, in shadow; אינו זורק
        drawertune.note_final(conn, mac, session_id, payload.get("senses"))
        evictceil.note_final(conn, mac, session_id, targets)   # #5022 (K-EVICT): the ceiling the brain would give, in shadow; אינו זורק
        from server.brain import capability               # noqa: PLC0415 -- #3041: מי עיכב את הגל, המכונה או הדיסק; אינו זורק
        capability.learn(conn, mac, session_id, payload.get("senses"), state)
        # #1883: ציר הזמן של כל מגירה — פעם אחת, במעבר הטרמינלי של המכונה.
        for t in targets:
            if isinstance(t, dict) and isinstance(t.get("dev"), str):
                restore_stages.record(conn, session_id, mac, t,
                                      smart_history.serial_of(conn, mac, t["dev"]))
        # #1269: מגירות של מחשב שיכפול — התוצאה לכל מגירה, פעם אחת, באותו מעבר.
        for t in targets:
            outcome = t.get("drivers") if isinstance(t, dict) else None
            # #704: השם שהמפעיל נתן לחריץ של המגירה (dev → port מה-hello).
            named = (slot_names.journal_suffix(slot_names.label(conn, mac, dev=t.get("dev")))
                     if outcome and (outcome["state"] in ("failed", "staged")
                                     or "linux" in outcome) else "")
            if outcome and outcome["state"] == "failed":
                journal(conn, "drivers_failed", f"{mac} {t.get('dev', '?')} in {session_id}"
                        f" — {outcome.get('error', '?')}{named}", **target)
            elif outcome and outcome["state"] == "staged":
                journal(conn, "drivers_staged", f"{mac} {t.get('dev', '?')} in {session_id}"
                        f" — {', '.join(outcome['packages'])}{named}", **target)
            _journal_boot(conn, outcome, f"{mac} {t.get('dev', '?')} in {session_id}", named, **target)
            _journal_linux(conn, outcome, f"{mac} {t.get('dev', '?')} in {session_id}", named, **target)
        # #3167 (נדב 14/11): הערה על יעד שהושלם -- שם שנכתב לאימג' שלא כובה נקי. הערה, לא כשל (info):
        # המפעיל יודע ללכוד את האימג' מחדש. פעם אחת, במעבר הטרמינלי, עם שם החריץ.
        for t in targets:
            if (isinstance(t, dict) and t.get("state") == "done" and isinstance(t.get("note"), str)
                    and t["note"].strip()):
                journal(conn, "target_note", f"{mac} {t.get('dev', '?')} in {session_id} — {t['note'].strip()}"
                        + slot_names.journal_suffix(slot_names.label(conn, mac, dev=t.get("dev"))),
                        **target)
        # #1907 (נדב 22/10): מגירה שהושלמה ולא אומתה כי רשימת הבדיקה לא הורדה — ביומן, בשמה.
        for t in targets:
            if (isinstance(t, dict) and t.get("state") == "done" and t.get("readback") == "unverified"
                    and t.get("readback_why") == "list_not_fetched"):
                journal(conn, "readback_list_not_fetched", f"{mac} {t.get('dev', '?')} in {session_id}"
                        + slot_names.journal_suffix(slot_names.label(conn, mac, dev=t.get("dev"))),
                        **target)
    # #874: יעד שנכשל בכתיבה נכנס לזיכרון הכשלים (סידורי + חריץ + שורות
    # ה-ATA). פעם אחת ליעד — הדיווח חוזר כל 2 שניות, ו-`record` מתעלם מכפול.
    for t in targets:
        # #1859: החום מיד אחרי הכתיבה, על שורת הסבב של הסידורי (smart_history).
        if isinstance(t.get("temp_c"), int) and isinstance(t.get("dev"), str):
            smart_history.record_temp(conn, smart_history.serial_of(conn, mac, t["dev"]), session_id, t["temp_c"], mac)
        if t.get("state") == "failed":
            disk_failures.record(conn, session_id, mac, _bound_serial(conn, session_id, mac, t))
        # #3112: מגירה שנשלפה וחזרה והושלמה — הרשומה שנפתחה על השליפה נסגרת עכשיו.
        elif t.get("state") == "done" and isinstance(t.get("dev"), str) and t.get("serial"):
            disk_failures.clear_returned(conn, session_id, mac, t["dev"], t["serial"])
        # #1386: "בוטל" נרשם כשהסוכן דיווח אותו — פעם אחת, במעבר. לא disk_failure:
        # ביטול אינו כשל, ובסבב הבא הדיסק ירוק.
        elif t.get("state") == "cancelled" and isinstance(t.get("dev"), str)                 and t["dev"] not in was_cancelled:
            named = slot_names.label(conn, mac, dev=t["dev"]) or t["dev"]
            drawer_cancel.confirmed(conn, session_id, mac, t["dev"], f"{mac} {named}")
    # #2956: דיסק שנפסל כאיטי בבדיקת הכתיבה — ביומן, פעם אחת, במעבר.
    slow_write.journal_new(conn, session_id, mac, previous_targets, targets)
    # #86: עדכון ה-UEFI db בשחזור -- הוחל, סורב (לא נכתב) או נכשל, עם db לפני ואחרי. פעם אחת למצב.
    db_update_log.journal_new(conn, session_id, mac, previous_targets, targets)
    # #2916 §3: בקשת ביטול שהסוכן כבר לא יכול לקיים (המגירה סיימה לכתוב) נסגרת בשמה,
    # לפני ש-`pending` שולח אותה שוב.
    drawer_cancel.close_moot(conn, session_id, mac, targets)
    # #1386: בקשות "בטל דיסק זה" מהקונסולה/מחשב הבנייה נמסרות בתשובה הזו.
    # #2657: `session_id` חוזר **רק כאן** — הדיווח נרשם לחבר פעיל בסבב פתוח.
    # זו הראיה ששער הכתיבה של הסוכן (`opengate.sh`) דורש לפני שהוא נוגע
    # בדיסק; `ok` בלי המזהה (חבר שכבר סיים, למעלה) אינו פותח אותו.
    reply: dict = {"ok": True, "session_id": session_id}
    cancel = drawer_cancel.pending(conn, session_id, mac)
    if cancel:
        reply["cancel"] = cancel
    return reply


def _bound_serial(conn: SqlConnection, session_id: str, mac: str, target: dict) -> dict:
    """#2492: היעד כפי שייזכר ב-`disk_failures` — עם הסידורי רק כשהוא של המכונה
    הזאת: מה שדיווחה ל-`dev` הזה ב-hello האחרון, **או** מה שה-disk_event שלה
    בסבב הזה נשא עליו (נקשר בזמנו, לפני הכתיבה) — דיסק שנפל מהאפיק כבר אינו
    ב-hello שאחריו. אחרת הכשל נשאר על החריץ של המכונה, בלי סידורי שנודד איתו."""
    serial, dev = target.get("serial"), target.get("dev")
    if not isinstance(serial, str) or not serial or not isinstance(dev, str):
        return target
    if smart_history.serial_of(conn, mac, dev) == serial or conn.execute(
            "SELECT 1 FROM disk_events WHERE session_id = ? AND mac = ? AND disk = ? AND serial = ?",
            (session_id, mac, dev, serial)).fetchone() is not None:
        return target
    # false positive (CodeQL py/log-injection): %r מבריח שורה חדשה ותווי בקרה (#291)
    log.warning("progress from %s on %r: serial %r is not what it reported -- kept without it",
                mac, dev[:32], serial[:64])
    return {**target, "serial": None}


#: #4698: הסיבה שהשרת נותן לסבב שנסגר באתחול שלו (reconcile.RESTARTED_SESSION). הסוכן מזהה אותה לפי המילים
#: "השרת עלה מחדש" (`end_orphaned`, endorphan.sh) -- tests/test_orphan_not_held_4698.py נועץ את שני הצדדים.
ORPHANED_REASON = "השרת עלה מחדש — המשדר אבד"


def _closed_reason(conn: SqlConnection, session_id: str,
                   session: sqlite3.Row | None) -> str | None:
    """#1928: למה הסבב כבר אינו פתוח — מה שמגירת המשכפל כותבת אחרי "השרת סגר את הסבב".

    `failed` — ה-`failed_reason` שלו (S4: "קובץ מחיצה חסר באימג'…"). `closed` בידי
    משתמש מחובר (עצירת הסבב מהקונסולה או מחדר השיכפולים — `session_close` ביומן עם
    המשתמש, FI O1 21/10) — "המפעיל ‹משתמש› עצר את הסבב". השרת שסגר בעצמו (גל שהסתיים,
    משיכה שנגמרה — `session_close` בלי משתמש) — None: הנוסח הישן, לא סיבה מומצאת."""
    if session is None:
        return None
    if session["state"] == "failed":
        return session["failed_reason"] or None
    # #4698: גל של חדר שהשרת ירד באמצעו נשאר `closed` (reconcile) ולכן אין לו `failed_reason`; הסוכן מחליט לפי הסיבה
    # הזו אם המגירה נכשלה בגלל אתחול השרת (agent/lib/core/endorphan.sh) -- ועוד אינו מחזיק את המשכפל עד 'כבה'.
    if conn.execute("SELECT 1 FROM journal WHERE event = 'session_orphaned' AND round_id = ? LIMIT 1",
                    (session_id,)).fetchone() is not None:
        return ORPHANED_REASON
    row = conn.execute(
        "SELECT user FROM journal WHERE event = 'session_close' AND detail = ? AND user != ''"
        " ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
    return f"המפעיל {row['user']} עצר את הסבב" if row is not None else None


def _cancelled_devs(previous_json: str | None) -> set[str]:
    try:
        previous = json.loads(previous_json or "[]")
    except (TypeError, ValueError):
        previous = []
    return {t.get("dev") for t in previous
            if isinstance(t, dict) and t.get("state") == "cancelled"}


def _clean_target_drivers(targets: list) -> None:
    """#1269: `drivers` של יעד (מגירה) עובר את אותה `well_formed_drivers`
    כמו השדה העליון. פגום — נזנח מהיעד ואינו נשמר ב-`targets_json`."""
    for t in targets:
        if isinstance(t, dict) and "drivers" in t:
            clean = well_formed_drivers(t["drivers"])
            if clean is None:
                del t["drivers"]
            else:
                t["drivers"] = clean


def stamp_done_serials(conn: SqlConnection, mac: str,
                       previous_json: str | None, targets: list, session_id: str | None = None) -> list:
    """קושר יעד שהושלם למגירה הפיזית שהייתה בו ברגע ההשלמה.

    הסוכן מדווח נתיב התקן; מלאי ה-hello האחרון בשרת הוא מקור האמת ל-serial
    שהיה באותו נתיב. בלי serial החותמת נשארת חסרה; `_tally` שומר תאימות
    לשורות ישנות כאלה וסופר לפי ה-serial הנוכחי אם הוא זמין, אך אינו מנחש
    זהות כשגם המלאי הנוכחי חסר serial.

    #3139: מגירה שחזרה תחת שם התקן חדש (sda -> sdc) מדווחת בשם שהסבב בחר לה (`dev`), אבל המלאי
    מחזיק את הדיסק שלה בשם החדש. הזהות היא הסידורי: רשומת הכשל של (סבב, מכונה, יעד) נושאת אותו,
    והוא מחליף את מה שהמלאי אומר על השם הזה **רק** כשהוא עצמו במלאי של המכונה (תחת שם אחר) --
    ראיה שהמגירה הזו חזרה. בלי הראיה הזו המלאי קובע, כמו קודם.
    """
    row = conn.execute(
        "SELECT disks_json FROM net_devices WHERE mac = ?", (mac,)
    ).fetchone()
    try:
        disks = json.loads(row["disks_json"] or "[]") if row else []
    except (TypeError, ValueError):
        disks = []
    serial_of = {
        disk.get("dev"): disk.get("serial")
        for disk in disks if isinstance(disk, dict)
    }
    try:
        previous = json.loads(previous_json or "[]")
    except (TypeError, ValueError):
        previous = []
    completed = {
        target.get("dev"): target.get("serial")
        for target in previous
        if isinstance(target, dict) and target.get("state") == "done"
    }
    stamped = []
    for target in targets:
        if not isinstance(target, dict):
            stamped.append(target)
            continue
        item = dict(target)
        if item.get("state") == "done":
            item.pop("serial", None)
            dev = item.get("dev")
            serial = completed.get(dev) if dev in completed else serial_of.get(dev)
            if dev not in completed:
                serial = _returned_serial(conn, session_id, mac, dev, serial, serial_of) or serial
            if serial:
                item["serial"] = serial
        stamped.append(item)
    return stamped


def _returned_serial(conn: SqlConnection, session_id: str | None, mac: str, dev: object,
                     inventory_serial: str | None, serial_of: dict) -> str | None:
    """#3139: הסידורי של מגירה שחזרה תחת שם אחר -- או None כשאין ראיה לכך.

    הראיה: רשומת כשל של אותו (סבב, מכונה, יעד) עם סידורי שאינו מה שהמלאי אומר על השם, והסידורי
    הזה עצמו במלאי של המכונה תחת שם **אחר**."""
    if not session_id or not isinstance(dev, str):
        return None
    row = conn.execute("SELECT serial FROM disk_failures WHERE session_id = ? AND mac = ? AND dev = ?"
                       " AND serial IS NOT NULL", (session_id, mac, dev)).fetchone()
    if row is None or row["serial"] == inventory_serial:
        return None
    return row["serial"] if any(d != dev and s == row["serial"] for d, s in serial_of.items()) else None


#: #3769: מזהה התהליך הזה. ערך monotonic תקף רק בתוך התהליך שכתב אותו (אחרי אתחול הוא מתחיל מחדש),
#: ולכן כל חותמת נשמרת עם המזהה, והקורא משתמש בו רק כששני הצדדים נכתבו באותו תהליך.
BOOT_ID = uuid.uuid4().hex


def _stamp_mono(t: dict, name: str) -> dict:
    return {**t, f"{name}_mono": steadyclock.mono(), f"{name}_boot": BOOT_ID}


def stamp_movement(previous_json: str | None, targets: list) -> list:
    """מוסיף לכל יעד `moved_at` — הפעם האחרונה ש**הבייטים שלו גדלו**.

    ⚠️ **`updated_at` אינו התקדמות, וזה נמדד ולא הונח.** בסבב 08/09
    המגירה שמתה הוסיפה לרענן את החותמת שלה כל 5 שניות במשך 32 דקות
    בזמן שהמונה שלה קפא — כלומר סימון "תקוע" שנשען על זמן הדיווח
    **לעולם לא היה נדלק על המגירה היחידה שבאמת הייתה תקועה.**

    לכן החותמת כאן זזה על ראיה חיובית אחת בלבד: מספר שגדל. יעד חדש,
    יעד שהמספר שלו **ירד** (דיווח שחזר אחורה — אין לו פרשנות אחרת
    חוץ מ"התחלנו מחדש"), ויעד שאין לו מספר קודם — כולם מקבלים `now`,
    כי אף אחד מהם אינו ראיה לקיפאון.
    """
    was = {}
    try:
        for t in json.loads(previous_json or "[]"):
            if isinstance(t, dict) and t.get("dev"):
                was[t["dev"]] = t
    except (TypeError, ValueError):
        # `targets_json` פגום אינו "אין תנועה" — הוא "לא ידענו".
        # עיקרון 5: החותמת נדחפת קדימה ולא נשארת ישנה, אחרת שדה שבור
        # במסד היה מדליק אזעקת קיפאון על כל המגירות.
        was = {}
    stamped = []
    for t in targets:
        if not isinstance(t, dict):
            continue
        before = was.get(t.get("dev"))
        # חותמת שדה שהסוכן שלח באותו שם היא לא של השרת (כמו `first_moved_at`).
        t = {k: v for k, v in t.items() if k not in ("moved_mono", "moved_boot")}
        if (before is not None
                and _int(t.get("bytes_written")) == _int(before.get("bytes_written"))
                and before.get("moved_at")):
            t = {**t, "moved_at": before["moved_at"]}
            for k in ("moved_mono", "moved_boot"):    # דיווח ישן בלי monotonic נשאר בלעדיו
                if k in before:
                    t[k] = before[k]
        else:
            t = _stamp_mono({**t, "moved_at": now_iso()}, "moved")
        stamped.append(_stamp_window(before, _stamp_first_movement(before, t)))
    return stamped


#: 17/10: על פני כמה שניות של דיווחים לפחות נמדד הקצב העדכני של מגירה.
RATE_WINDOW_S = 10


def rate_counters(target: dict) -> tuple[int, int] | None:
    """#4658: the (written, total) pair a drawer's rate and ETA are counted in -- `None` = not measured (principle 5).

    A chunk-engine drawer reports `stream_bytes_written` / `stream_bytes_total` (the data stream, what the screen
    shows; null when it does not measure). `bytes_written` stays the COMPRESSED bytes of what is durable, and a stretch
    of the image that compresses to nothing leaves that counter standing while the drawer writes (D25, 20:51-20:53:
    window rate 0, ETA gone). Key present = the stream pair or nothing; key absent (another engine, an older agent)
    = the pair of today."""
    if "stream_bytes_written" not in target:
        return _int(target.get("bytes_written")), _int(target.get("bytes_total"))
    pair = (target.get("stream_bytes_written"), target.get("stream_bytes_total"))
    if all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in pair):
        return pair  # type: ignore[return-value]
    return None


def _stamp_window(before: dict | None, t: dict) -> dict:
    """17/10 (ברזל): `recent_bps` — הבייטים שהמגירה כתבה בחלון האחרון של
    `RATE_WINDOW_S` שניות לפחות, חלקי אורכו. חותמות שרת בלבד.

    הקצב שהמסך הציג היה ממוצע מאז שהגל יצא: `ses_fbd8f9ca` יצא 08:24:11 והבייט
    הראשון זז 08:24:49 (`first_moved_at`), כלומר 38 שניות של המתנה בתוך המכנה —
    ובגל עם שאלת SMART פתוחה ההמתנה היא דקות. `rate_at`/`rate_bytes` הם תחילת
    החלון הנוכחי; כשהוא מלא — הקצב נמדד והחלון מתחיל מחדש. מונה שירד (התחלה
    מחדש) או חותמת פגומה מתחילים חלון בלי קצב: "לא נמדד", לא 0."""
    t = {k: v for k, v in t.items() if k not in ("rate_at", "rate_bytes", "recent_bps", "rate_unit")}
    pair = rate_counters(t)
    if pair is None:                      # #4658: a stream counter that is not measured is no window, and no rate
        return t
    unit = "stream" if "stream_bytes_written" in t else None
    if unit:
        t["rate_unit"] = unit             # a window never mixes the two counters: a change of unit starts a new one
    now, written = now_iso(), pair[0]
    since, base = (before or {}).get("rate_at"), _int((before or {}).get("rate_bytes"))
    try:
        seconds = (datetime.fromisoformat(now) - datetime.fromisoformat(since)).total_seconds()
    except (TypeError, ValueError):
        seconds = None
    if seconds is None or seconds < 0 or written < base or unit != (before or {}).get("rate_unit"):
        return {**t, "rate_at": now, "rate_bytes": written}
    if seconds < RATE_WINDOW_S:
        kept = {"recent_bps": before["recent_bps"]} if "recent_bps" in before else {}
        return {**t, "rate_at": since, "rate_bytes": base, **kept}
    return {**t, "rate_at": now, "rate_bytes": written,
            "recent_bps": int((written - base) / seconds)}


def _stamp_first_movement(before: dict | None, t: dict) -> dict:
    """#447: `first_moved_at` — הפעם הראשונה שהמונה של היעד עלה מאפס.

    יחד עם `moved_at` הוא הזמן שבו המגירה באמת כתבה, בלי ההמתנה למקבלים
    לפני הבייט הראשון (`drive_rates.record_wave`). נשמר כל עוד המונה לא
    ירד; מונה שירד התחיל מחדש, והחותמת מתחילה איתו. חותמת השרת בלבד —
    שדה באותו שם שהגיע מהסוכן נזרק."""
    t = {k: v for k, v in t.items()
         if k not in ("first_moved_at", "first_moved_mono", "first_moved_boot")}
    written = _int(t.get("bytes_written"))
    if (before is not None and before.get("first_moved_at")
            and written >= _int(before.get("bytes_written"))):
        t["first_moved_at"] = before["first_moved_at"]
        for k in ("first_moved_mono", "first_moved_boot"):
            if k in before:
                t[k] = before[k]
    elif written > 0:
        t = _stamp_mono({**t, "first_moved_at": now_iso()}, "first_moved")
    return t


def _close_targets(targets: list, final: str) -> list:
    """#2885: משימת `direct_send` שהגיעה למצב סופי -- כל יעד (דיסק המקור) שעוד אינו במצב סופי
    מקבל את המצב של המשימה. סוכן לפני #2885 השאיר את המקור `waiting` (`target_init` לפני
    `sending`) גם כשכל המחיצות נשלחו, והפס נשאר תקוע. יעד שכבר סופי (כולל `failed`) לא זז."""
    return [{**t, "state": final} if isinstance(t, dict) and t.get("state") not in TERMINAL else t
            for t in targets]


def close_task_targets(conn: SqlConnection, task_id: str, final: str) -> bool:
    """#2885: משימה שהשרת סוגר בעצמו (עצירת UPS, עלייה מחדש) סוגרת גם את היעדים שלה שעוד לא במצב סופי --
    אותו כלל כמו `_close_targets` לדיווח סופי של סוכן. בלי זה הדוק מציג פס של יעד שנשאר `waiting`/`writing` מתחת
    להורה שכבר נסגר. היעד הסופי אינו זז. מחזיר True כשנכתב. `targets_json` חסר או פגום נשאר כמות שהוא
    (אין מה לסגור, ואין להמציא). **הקורא מחזיק את מנעול הכתיבה** (`_write_lock`, `writing`), כמו ב-`UPDATE` של ההורה."""
    row = conn.execute("SELECT targets_json FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None or not row["targets_json"]:
        return False
    try:
        targets = json.loads(row["targets_json"])
    except ValueError:
        return False
    if not isinstance(targets, list):
        return False
    closed = _close_targets(targets, final)
    if closed == targets:
        return False
    conn.execute("UPDATE tasks SET targets_json = ? WHERE id = ?", (json.dumps(closed), task_id))
    return True


def _ingest_task(conn: SqlConnection, task_id: str, mac: str,
                 state: str, targets: list, sent_as: str = "",
                 token: str | None = None, stage: object = None) -> dict:
    """דיווח קליטה: יעד אחד — דיסק המקור — ומצב על המשימה עצמה.

    `mac` כאן כבר קנוני (`ingest` מנרמל): `tasks.mac` נכתב דרך
    `registry.normalize_mac` בפתיחת המשימה, והשוואה גולמית מולו נשברת
    בדיוק כמו ב-`session_members` (#108).
    """
    row = conn.execute(
        "SELECT state, type FROM tasks WHERE id = ? AND mac = ?", (task_id, mac)
    ).fetchone()
    if row is None:
        journal(conn, "report_from_nonmember", f"{mac} for {task_id}{sent_as}", machine=mac)
        return {"ok": False, "error": "not this machine's task", "code": "not_member"}
    # #855: משימה **פתוחה** משתנה רק בידי מי שמחזיק את האסימון שלה —
    # אותו אסימון שההעלאה דורשת (`capture.task_for`). עד כאן `task_id`
    # (65,536 ניחושים) ו-MAC (מתפרסם ב-ARP) הספיקו לדיווח `failed`
    # שהרג קליטה חיה. הסדר מכוון: משימה שכבר נסגרה עונה `not_open`
    # כמו היום, גם בלי אסימון — זה מה ש-`report_final` של הסוכן מקבל
    # אחרי שהמניפסט סגר את המשימה (#127), ואסור שייהפך ל-403.
    if row["state"] in OPEN_STATES and claim_task(conn, task_id, token) is None:
        journal(conn, "task_token_refused", f"{task_id} progress from {mac}{sent_as}",
                machine=mac)
        return {"ok": False, "error": "this is not your task", "code": "bad_token"}

    known_stage = stage if isinstance(stage, str) and stage in CAPTURE_STAGES else None
    capture_detail.sanitize(targets)   # #1505: טבלת המחיצות — תקינה או נזרקת בשלמותה
    now = now_iso()
    written = sum(_int(t.get("bytes_written")) for t in targets)
    total = sum(_int(t.get("bytes_total")) for t in targets)
    errors = "; ".join(f"{t.get('dev', '?')}: {t['error']}"
                       for t in targets if t.get("error"))
    # מצב 'done' נקבע בשרת כשהמניפסט מתקבל ומאומת, לא לפי הצהרת הסוכן.
    # #715: במשימת `direct_send` אין מניפסט שסוגר — הבייטים לא עברו בשרת
    # — והדיווח הסופי של המקור (`done`, אחרי שכל מחיצה שודרה ונחתמה שווה
    # למניפסט) הוא הראיה החיובית היחידה שיש, ולכן הוא מה שסוגר.
    new_state = "failed" if state == "failed" else (
        "done" if state == "done" and row["type"] == "direct_send" else
        "running" if row["state"] == "pending" else row["state"]
    )
    if row["type"] == "direct_send" and new_state in ("done", "failed"):
        targets = _close_targets(targets, new_state)   # #2885
    # #535: תביעת מצב ב-`WHERE`. עד כאן דיווח `failed` הפך משימה
    # ל-`failed` **בלי קשר למצבה** — גם `done`, גם `cancelled` —
    # ובלי אימות מי הדווח. מכאן, משימה שאינה פתוחה אינה משתנה,
    # והדיווח מקבל תשובה שאומרת את זה בשמה.
    if not update_one(
        conn,
        # COALESCE: דיווח failed של הסוכן בלי שגיאות-יעד לא דורס סיבה
        # שהשרת כבר רשם (דחיית מניפסט, למשל) — error נשאר עם ההסבר.
        # #980 §4: השלב — רק ערך מהרשימה; חסר/לא מוכר משאיר את הקודם (סוכן ישן
        # אינו מוחק שלב, וקלט פגום אינו ממציא שלב). `stage_started_at` זז רק
        # כשהשלב **השתנה** — זה "כמה זמן בשלב הזה" שהקונסולה מציגה.
        "UPDATE tasks SET state = ?, bytes_written = ?, bytes_total = ?,"
        " error = COALESCE(?, error), targets_json = ?, updated_at = ?,"
        # #1843: הדיווח הראשון — תחילת המשימה, לזמן הצפוי (`learn_eta.capture`)
        " started_at = COALESCE(started_at, ?),"
        " stage_started_at = CASE WHEN ? IS NOT NULL AND stage IS NOT ?"
        " THEN ? ELSE stage_started_at END,"
        " stage = COALESCE(?, stage)"
        " WHERE id = ? AND state IN ('pending', 'running')",
        (new_state, written, total, errors or None, json.dumps(targets),
         now, now, known_stage, known_stage, now, known_stage, task_id),
    ):
        journal(conn, "report_on_closed_task", f"{mac} for {task_id}{sent_as}", machine=mac)
        return {"ok": False, "error": "the task is no longer open",
                "code": "not_open"}
    conn.commit()
    capture_detail.record(task_id, targets, written)   # #1505: דגימה לקצב ול-ETA
    if state == "failed" and row["state"] != "failed":
        journal(conn, "capture_failed", f"{task_id} {errors or 'agent reported failure'}",
                machine=mac)
    if new_state == "done":
        journal(conn, "direct_done", task_id, machine=mac)
    return {"ok": True}


def _sent_as(raw: object, mac: str) -> str:
    """הצורה שנשלחה, רק כשהיא נבדלת מהקנונית — אחרת מחרוזת ריקה.

    `_MAC` ב-`journal_he` מתרגם רק את הצורה הקנונית לשם המחשב, ולכן
    הצורה הגולמית נשארת קריאה כפי שהיא לצד השם.
    """
    text = raw if isinstance(raw, str) else str(raw)
    return "" if text == mac else f" (sent as {text[:_RAW_SHOWN]})"


def _int(value: object) -> int:
    return value if isinstance(value, int) and value >= 0 else 0
