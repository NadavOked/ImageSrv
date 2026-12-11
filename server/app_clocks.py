"""#3003/#2594: the background clocks of the server — the room clock, the brain budget and senses clocks, the
storage heartbeat — and `_install_room_clock`, which hangs them on the app's `lifespan`.

Moved out of `server/app.py` as is, with no change in behaviour (#3003/#2594, Nadav 30/11); `server.app` still exports every name.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from . import auto_reboot
from server.paths import REPO_ROOT
from server.runtime import ServerRuntime
from server.rounds import pulls
from server.brain import ask as brain_ask
from server.learn import wol_sweep as learn_wol_sweep
from server.learn import server_senses
from server.net import pxe_log
from server.system import email_alerts
from server.storage import locations as storage_locations
from server.interserver import storage_heartbeat
from server.system import housekeeping
from server.system import community_pull   # #2057
from server.system import clockstep, silent_tasks
from server.brain import budget as brain_budget
from .update import default_hooks as default_update_hooks, reconcile_interrupted
from server.rounds import room

log = logging.getLogger("imagesrv.app")   # the same logger as before the split (#3003)


async def _room_clock(rt: ServerRuntime, interval: float) -> None:
    """לולאת הרקע שמריצה את הדופק של חדר השיכפולים בקצב קבוע — #456.

    **גל שאיש אינו צופה בו חייב להתקדם.** בלי הלולאה הזו `tick` רץ רק
    מ-hello של משכפל או מ-GET `/overview`; חדר שכל מכונותיו נעלמו אינו
    מייצר אף אחד מהם, ו-`_mark_lost` לעולם אינו מפקיע את החברים השקטים
    (#456, והזנב של #659). היא המקור ה**בלתי-תלוי-בצופה** ל-tick.

    `tick` עושה I/O סינכרוני מול sqlite; מריצים אותו ב-worker thread כדי
    לא לחסום את לולאת האירועים המשותפת לשלושת השרתים. `db.Database` נותן
    חיבור לכל תהליכון (WAL) — אותו מודל בדיוק כמו מסלול ה-hello של uvicorn,
    שגם הוא רץ בתהליכון מהמאגר. `room.sweep` לעולם אינו זורק, ולכן דגימה
    שנכשלה נרשמת ביומן וממשיכה — הלולאה אינה מתה על תקלה חולפת.

    #1066: באותו תהליכון, כל `storage_check_interval` (ברירת מחדל 60ש')
    נבדקים מיקומי האחסון המחוברים/לא-נגישים. disconnected לא נבדק.

    #1737: ובאותו תהליכון, פעם ביום (`housekeeping.Schedule`), התקרה לכל מה
    שאינו אימג' — טבלאות שגדלות ואזורי עבודה נטושים. `housekeeping.run` לעולם
    אינו זורק.
    """
    pxe_elapsed = 0.0   # #1887
    storage_every = rt.storage_check_interval or storage_locations.CHECK_INTERVAL
    # #2123: מיקום שסומן "לא נבדק" בעלייה נבדק כבר בפעימה הראשונה, לא אחרי דקה.
    elapsed = storage_every if await asyncio.to_thread(storage_locations.has_unchecked, rt.conn) else 0.0   # #2750
    chores = housekeeping.Schedule(rt.housekeeping_first, rt.housekeeping_every)
    up_since = clockstep._mono()   # #2905: שקט של השרת עצמו אינו שקט של המכונה
    while True:
        await asyncio.sleep(interval)
        if rt.retry_chunk_failures is not None:
            await asyncio.to_thread(rt.retry_chunk_failures)
        await asyncio.to_thread(room.sweep, rt.conn, rt.store)
        # #3654: שאלה למשתמש שהגיע זמנה נסגרת `expired` וחוזרת לברירת המחדל הבטוחה גם כשאיש אינו שואל עליה. לעולם אינו זורק.
        await asyncio.to_thread(brain_ask.expire_due, rt.conn)
        # #1573: משיכה שנכשלה או שתקה נסגרת גם כשאיש אינו צופה.
        await asyncio.to_thread(pulls.background_sweep, rt.store)
        # #2905: משימה `running` שהמכונה שלה שקטה (קליטה שנעזבה, מקור של סבב ישיר שנסגר)
        # נסגרת `failed` בשמה — אחרת היא מחזיקה את השרת "עסוק" לנצח (busy_db).
        await asyncio.to_thread(silent_tasks.background_sweep, rt.conn, rt.store,
                                rt.library.root, up_since)
        # #1847: שליחה חוזרת מוקדמת להערה שעברה פי 2 מהזמן הטיפוסי, והתראה על רצף.
        await asyncio.to_thread(learn_wol_sweep.sweep, rt.conn, rt.wol_send)
        # #1887: מה ש-dnsmasq ראה (קריאת journal בלבד) — כל `pxe_log.EVERY_S`. לעולם אינו זורק.
        pxe_elapsed += interval
        if pxe_elapsed >= pxe_log.EVERY_S:
            pxe_elapsed = 0.0
            await asyncio.to_thread(pxe_log.sweep, rt.conn)
        elapsed += interval
        if elapsed >= storage_every:
            elapsed = 0.0
            hooks = rt.storage_hooks or storage_locations.default_hooks()
            await asyncio.to_thread(
                storage_locations.poll, rt.conn, rt.library, hooks)
        if chores.due(interval):
            await asyncio.to_thread(housekeeping.run, rt.conn,
                                    lambda: _library_roots(rt))
            # #2057: the daily pull of the community file -- only with `learn_from_community` on; a failure is a journal row. Never raises.
            await asyncio.to_thread(community_pull.pull_if_enabled, rt.conn)


def _library_roots(rt: ServerRuntime) -> list[Path]:
    """#1737: השורשים שהסחיפה היומית עוברת עליהם — המקומי, ומיקום אחסון רק
    כשהוא מחובר עכשיו (על מיקום שנפל אין מה לקרוא, וזה לא "ריק")."""
    roots = [Path(rt.library.root)]
    for loc in storage_locations.library_roots(rt.conn, rt.library.root):
        if loc.get("available"):
            roots.append(Path(loc["path"]))
    return roots


async def _brain_budget_clock(budget, interval: float) -> None:
    """#3064 (K7): מחזור תקציב הרשת של המוח, כל ``interval`` שניות. הקריאות (sysfs, DB) בתהליכון, לא בלולאת
    האירועים שמגישה את ההורדות. `Budget.tick` לעולם אינו זורק; המשימה מתבטלת ב-shutdown."""
    while True:
        await asyncio.to_thread(budget.tick)
        await asyncio.sleep(interval)


async def _server_senses_clock(senses, interval: float) -> None:
    """#3125: חלון של החושים של השרת לגל שמשדר עכשיו, כל ``interval`` שניות. הקריאות (proc, sysfs, DB) בתהליכון.
    `Senses.tick` לעולם אינו זורק; המשימה מתבטלת ב-shutdown."""
    while True:
        await asyncio.sleep(interval)
        await asyncio.to_thread(senses.tick)


async def _storage_heartbeat(rt: ServerRuntime, interval: float) -> None:
    """#1564: הדופק למשניים המצומדים, כל ``interval`` שניות.

    משימה **נפרדת** משעון החדר, באותו `lifespan`: משני שלא עונה מעכב רק
    את הדופק (עד ``storage_heartbeat.TIMEOUT_SECONDS`` לכל משני), לעולם
    לא את `room.sweep`. כשל של משני נרשם על השורה שלו בתוך ``beat``; חריגה
    שמגיעה לכאן (DB) נרשמת ביומן והלולאה ממשיכה לדופק הבא."""
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(storage_heartbeat.beat, rt.conn, rt.data_dir)
        except Exception:                                    # noqa: BLE001
            log.exception("הדופק לשרתי המשנה נכשל — ממשיכים לדופק הבא")


def _install_room_clock(app: FastAPI, rt: ServerRuntime) -> None:
    """מתקין את שעון-הרקע של החדר על מחזור-החיים (`lifespan`) של האפליקציה.

    מותקן על **אפליקציה אחת בלבד בכל תהליך** — הקונסולה בייצור, והמעטפת
    המשולבת בבדיקות/e2e — אחרת שלוש האפליקציות שחולקות runtime היו מריצות
    שלושה שעונים על אותו DB. `lifespan` (ולא תשתית תזמון חדשה) הוא ההכרעה
    ב-#456: המשימה עולה ב-startup ומבוטלת ב-shutdown, בלי מודול scheduler.
    """
    interval = rt.room_clock_interval

    # הקונסולה מוגשת ב-uvicorn.Server אחד **לכל כתובת** (loopback + כרטיס
    # השרתים), וכל אחד מריץ את ה-lifespan: שני שעונים, שני מתזמני ריסטרט
    # ושתי סגירות שולח. כולם על לולאה אחת (ports.py) — ולכן מונה: הראשון
    # שנכנס מפעיל, האחרון שיוצא עוצר. מאזין בודד שנסגר (#996) אינו עוצר.
    live: dict[str, Any] = {"n": 0, "tasks": ()}

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        live["n"] += 1
        if live["n"] == 1:
            if rt.vmupdate is not None:
                # #1649: שמירת VM שנקטעה באתחול משאירה עותק dm ושני loop
                await asyncio.to_thread(rt.vmupdate.clear_leftovers)
            # #1893: `running` בלי סמן שחזור ובלי יחידה חיה — חשמל שנפל לפני `stage fetch`.
            try:
                await asyncio.to_thread(
                    reconcile_interrupted, rt.conn,
                    {**default_update_hooks(), **(rt.update_hooks or {})},
                    rt.repo_dir or REPO_ROOT, rt.data_dir)
            except Exception:                            # noqa: BLE001 -- השרת עולה; הכשל בשמו
                log.warning("update: interrupted-upgrade reconcile failed", exc_info=True)
            task = asyncio.create_task(_room_clock(rt, interval))
            reboot_task = asyncio.create_task(
                auto_reboot.run(rt, rt.auto_reboot_hook, rt.auto_reboot_interval))
            rt.ctx.auto_reboot_task = reboot_task
            heartbeat_task = asyncio.create_task(
                _storage_heartbeat(rt, rt.heartbeat_interval))
            budget = getattr(rt.ctx, "budget", None)
            brain_tasks: tuple[asyncio.Task[None], ...] = ((asyncio.create_task(_brain_budget_clock(budget, brain_budget.TICK_S)),)
                           if budget is not None else ())
            senses = getattr(rt.ctx, "senses", None)
            if senses is not None:
                brain_tasks += (asyncio.create_task(_server_senses_clock(senses, server_senses.WINDOW_S)),)
            live["tasks"] = (task, reboot_task, heartbeat_task, *brain_tasks)
            # #1751: התראות במייל — תהליכון משלו (SMTP איטי אינו נוגע בלולאה),
            # וגם הדופק לדיסק שממנו "הייתי למטה מ-X עד Y" נגזר.
            watcher = email_alerts.Watcher(rt.conn, rt.data_dir)
            rt.ctx.email_alerts = watcher
            watcher.start()
        try:
            yield
        finally:
            live["n"] -= 1
            if live["n"] == 0:
                for running in live["tasks"]:
                    running.cancel()
                for running in live["tasks"]:
                    with suppress(asyncio.CancelledError):
                        _ = await running
                live["tasks"] = ()
                alerts = getattr(rt.ctx, "email_alerts", None)
                if alerts is not None:
                    await asyncio.to_thread(alerts.stop)
                # #1426: המנוע יושב על ctx; ל-ServerRuntime אין שדה משלו
                if rt.ctx.chunk is not None:
                    await asyncio.to_thread(rt.ctx.chunk.close)

    app.router.lifespan_context = lifespan
