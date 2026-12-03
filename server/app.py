"""הרכבת האפליקציה — כאן כל החלקים מתחברים.

זה הקובץ שסוגר את הלולאה: אותו resolver שעונה ל-hello מוזרק גם ל-endpoint
של תפריט ה-GRUB (boot/http.py). אין שאילתה שנייה ואין ממשק שני.

#731 (tracer 1 של #703): המצב המשותף — DB, ספרייה, שולח, משימות-רקע
והאתחול החד-פעמי — יושב ב-`ServerRuntime` **אחד** ש-`create_runtime`
בונה פעם אחת. שתי האפליקציות (`create_agent_app` לסוכן, `create_console_app`
לקונסולה) נבנות מאותו runtime, ולכן אין שני DB, אין שני sweep ואין שני
תהליכי-רקע. `create_app` נשאר כמעטפת דקה שמרכיבה את שתיהן על אפליקציה
אחת — התנהגות זהה למה שהיה, בשביל הבדיקות וה-e2e.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from sqlite3 import OperationalError

from fastapi import Depends, FastAPI
from fastapi import Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from boot import iso_serve
from boot.grub_menu import GrubConfig, ISO as GRUB_ISO, decide as grub_decide, normalize_mac
from boot.http import ca_initrd_path, create_boot_asgi, gui_initrd_path

from server.console import auth, session_renewal
from . import auto_reboot
from server.agent import boottrace, hello_eta, registry   # hello_eta: #2684
from server.rounds import chunk_rate, drive_rates, pulls
from server.brain import shadowgate as brain_shadowgate   # #3563: measurement for shadow -> enforce; moves nothing
from server.brain import ask as brain_ask, ask_api as brain_ask_api   # #3654 (K14): the brain's one channel to the user -- expiry runs on the room clock; its console and machine answers
from server.brain import carousel as brain_carousel   # #3064 (B7, B12, B47): one more full pass, in shadow; executed only behind `brain_carousel`
from server.brain import waveeta as brain_waveeta   # #3295 (ב'): the ETA of a wave whose slow drive completes, and the actual
from server.brain import capability as brain_capability   # #3041 (LR24): the capability the brain learns of each cloner, from every wave
from server.brain import wavesplit as brain_wavesplit   # #1445 (B48): one wave or waves by the cloners' capacity, shadow
from server.brain import drawerhold as brain_drawerhold   # #2023 (K3): does a slow drive's completion go on, or is it written again in the next wave -- shadow
from server.net import deploy_net, dhcp
from server.learn import netloss as learn_netloss, wol_sweep as learn_wol_sweep   # #1846, #1847
from server.learn import server_io   # #1884
from server.learn import server_senses   # #3125
from server.learn import boot_marks   # #2830
from server.learn import tuning as learn_tuning   # #2028
from server.net import pxe_log   # #1887
from server.agent import timing as agent_timing   # #2056
from server.system import timezone, timesync   # #1447, #1773
from server.system import dnsmasq_dropin as dnsmasq_dropin_mod   # #2174
from server.agent.api import ServerContext, boot_identity_ok, boot_journal_unknown, create_agent_router
from server.agent import body as agent_body   # #2410
from server.core.ports import BOOT as DEFAULT_BOOT_PORT
from server.core.logtext import one_line   # CodeQL py/log-injection: mac/step come from a query string
from server.agent import deploy_gate   # נדב 14/11: רק רשומים ברשת ההפצה
from server.console.api import create_console_router
from server.console.fetch_guard import ConsoleFetchGuard   # #1633
from server.console.data import create_console_data_router   # #1882-#1889
from server.console.hostcfg import create_hostcfg_router
from server.console.server_power import create_server_power_router
from server.console.timezone import create_timezone_router
from server.console.timesync import create_timesync_router
from server.console import remote_api   # #3066
from server.console.static_pages import create_static_pages_router
from server.console.ups import create_ups_router
from server.console.email_alerts import create_email_router   # #1751
from server.console.model_share import create_model_share_router   # #2057
from server.console.grubpw import create_grub_password_router, reminder as grub_reminder   # #2450, #2454
from server.system import email_alerts   # #1751
from server.console.tls import ConsoleTLS
from server.console.storage import create_storage_router
from server.console.backup_target import create_backup_target_router
from server.console.storage_locations import create_storage_locations_router
from server.storage import locations as storage_locations
from server.interserver import storage_heartbeat
from server.system import housekeeping   # #1737
from server.system import clockstep, silent_tasks   # #2905
from server.system import grub_password   # #2437
from server.system import grub_lock_state   # #2452
from server.system import accesslog   # #3184
from .db import journal, SqlConnection
from server.net import wol
from server.rounds import direct
from server.rounds import prompt_hold
from server.rounds import chunksend   # #2533: the chunk engine, behind its experimental switch
from server.rounds import indexprep   # #3137: a chunk wave waits for its image's index
from server.brain import budget as brain_budget, cause as brain_cause, ceilings as brain_ceilings, grace as brain_grace, recording as brain_recording, served as brain_served, veto as brain_veto   # #3064: the brain's veto, network budget and failure cause (K9), shadow by default
from server.brain import wavesense as brain_wavesense   # #3064 (K9): the kernel lines of a drawer, from the wave's senses
from server.brain import route as brain_route   # #3064 (K5): HTTP or a multicast pass in the completion, shadow only
from server.brain import cpucap as brain_cpucap, services as brain_services   # #3064 (K12, K13): the server's CPU and the services a round needs, explained
from server.rounds import directchunk   # #3161: a direct send through it -- the build machine sends
from server.disks import hdd_policy   # X16: numeric sender floor plus per-disk repair policy
from server.rounds import chunkctx
from server.console.library import create_library_router
from server.console.isos import create_iso_router
from server.console.drivers import create_agent_drivers_router, create_drivers_router   # #720
from server.disks.write_backup import create_write_backup_router   # #3268
from server.console.tools import create_tools_router   # #649 שלב 1
from server.console.usb import create_usb_router   # #1914: the clone stick download
from server.console.usb_stick import create_usb_stick_router   # #1920: the stick plugged into the server
from server.library.drivers import DriverLibrary
from server.library.capture import (create_agent_capture_router, create_console_capture_router,
                                    start_verification)
from server.console.net import create_net_router
from server.net.nic_services import create_nic_services_router
from server.console import dhcp as console_dhcp
from server.console.dhcp import create_dhcp_router
from server.console.netcfg import create_netcfg_router, drain_crumbs
from .db import connect
from server.system.health import create_health_router, _dhcp_flags as health_dhcp_flags
from server.system.health_rows import check as health_check
from server.system.health import default_hooks as health_default_hooks
from .update import (PUBLIC_UPDATE_URL, create_update_router, current_version, display_version,
                     default_hooks as default_update_hooks, read_version,
                     reconcile_interrupted, VersionRead)
from server.agent.hello import make_resolver, off_deploy_vlan, self_probe, server_source
from server.library.images import ImageLibrary
from server.library import iso_boot, isos   # #404
from server.agent.kiosk import create_kiosk_router, mark_build_gui
from server.rounds.cloner_round import create_cloner_round_router
from server.rounds import room
from server.library import usedbackfill
from server.agent import readbackhash
from server.rounds.room import CLONERS_GROUP, create_room_router
from server.rounds.room_console import create_room_console_router
from server.console.wake_api import create_wake_router
from server.rounds.sessions import CLASS_ROUND_V2, SessionStore
from server.console.users import ensure_admin
from server.interserver import storage_nodes
from server.console import monitor
from server.console.monitor import create_monitor_router
from server.vm.vmhost import VmHost
from server.vm.vmupdate import VmUpdate
from server.vm.vmupdate_api import create_vmupdate_router, create_vmupdate_viewer_router
from server.library import image_versions
from server.rounds.reconcile import reconcile_on_start
from server.library.work_areas import sweep as sweep_work_areas

log = logging.getLogger("imagesrv.app")

from server.paths import REPO_ROOT, STATIC_DIR

#: כל כמה שניות שעון-הרקע מריץ את הדופק של חדר השיכפולים (#456). זהו רק
#: רשת-הביטחון לחדר **שקט לגמרי**: כשמכונות מדברות, ה-hello שלהן מקדם את
#: ה-tick בקצב ~2ש' ממילא. סף האובדן בפועל הוא הקלט להחלטת K-LOST,
#: ולכן דגימה כל 5ש' מכריזה אובד תוך ~5ש' אחרי שהסף חלף — מספיק דק.
ROOM_CLOCK_SECONDS = 5.0


def _off_vlan_decline(mac: str, step: str) -> bool:
    """רושם שאינו רושם: פירור אתחול (#400) שהתקבל מחוץ לווילן ההפצה (#584).

    `GET /boot/step?mac=&s=` לוקח את ה-MAC מהשאילתה, וזה אינו זהות;
    מחוץ לווילן ההפצה אין ראיה שהפונה הוא המכונה. מחזיר False —
    **ראיה חיובית** שהפירור לא נרשם, לא היעדר חריגה — ורושם ביומן מי
    ניסה ומה. `record_step` מחזיר ל-GRUB 200 בכל מקרה (שקט כלפי מסך
    האתחול, רועש ביומן), ולכן האבחון נשאר אמין בלי להפיל אתחול."""
    log.warning("boot step %s for %s not recorded — off deployment vlan (#584)",
                one_line(step), one_line(mac))
    return False


def _fail_wave_too(conn, session_id: str, detail: str) -> Callable[[], None]:
    """`SessionStore.fail(related=...)` רץ בשביל השפעתו; מה ש-`room.fail_wave` מחזיר אינו נקרא."""
    def related() -> None:
        room.fail_wave(conn, session_id, detail, commit=False)
    return related


def _record_verified(rt: ServerRuntime, scope: Scope, mac: str, step: str) -> bool:
    """#2411: פירור אתחול (#400) על וילן ההפצה נרשם רק כשה-`?mac=` תואם את
    החכירה — אותה בדיקה כמו בתפריט (`api.boot_identity_ok`, אותו יומן ואותו
    ריסון של #1949). אחרת מכונה אחרת בוילן הייתה כותבת שביל מומצא ("הגיע עד
    agent-hello") למכונה כבויה, ומאפסת את `first_at` של שביל אמיתי. בקשה של
    השרת עצמו (`server_source`, הסימולציה על loopback) נרשמת כמו היום.
    False — ראיה חיובית שלא נרשם; GRUB מקבל 200 בכל מקרה (`record_step`)."""
    client = scope.get("client")
    client_ip = client[0] if client else None
    if not server_source(scope) and not boot_identity_ok(rt.ctx, mac, client_ip):
        log.warning("boot step %s for %s from %s not recorded — identity not verified (#2411)",
                    one_line(step), one_line(mac), one_line(client_ip))
        return False
    return boottrace.record(rt.conn, mac, step)


def _probe_decline(mac: str, step: str) -> bool:
    """רושם שאינו רושם: הפירור `menu` של הבדיקה העצמית של השרת (#976).

    אותה צורה כמו `_off_vlan_decline`, ומאותו טעם: הפונה אינו המכונה.
    בלי זה כל כניסה לקונסולה איפסה את שביל הפירורים של מכונה רשומה
    ל-"תפריט האתחול נמסר (1/9)" — גם כשהיא הייתה ב-`agent-hello` רגע
    קודם. info ולא warning: זה המצב הרגיל, פעם בכל מסך בריאות."""
    log.info("boot step %s for %s not recorded — server's own probe (#976)",
             one_line(step), one_line(mac))
    return False


class ConsoleNoStaleCache:
    """קבצי הקונסולה מתעדכנים עם השרת. בלי revalidation, עדכון גרסה
    משאיר אצל המשתמשים JS ישן מול API חדש — באגים בלתי ניתנים לשחזור.

    middleware גולמי ולא @app.middleware: העטיפה של Starlette בונה כל
    תשובה מחדש וממקטינה את שמות הכותרות — כולל של /boot, שם GRUB חייב
    "Content-Length" באותיות גדולות (ראו boot/http.py). כאן נוגעים אך
    ורק בתשובות הקונסולה; כל השאר עובר כמות שהוא."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/console"):
            await self.inner(scope, receive, send)
            return

        async def send_no_cache(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() != b"cache-control"]
                headers.append((b"Cache-Control", b"no-cache"))
                message = {**message, "headers": headers}
            await send(message)

        await self.inner(scope, receive, send_no_cache)


@dataclass
class ServerRuntime:
    """המצב המשותף לשתי האפליקציות — בעל יחיד (#731/#703).

    `create_runtime` בונה אותו **פעם אחת** ומריץ בו את האתחול החד-פעמי
    (`sweep_work_areas`, `drain_crumbs`, `ensure_admin`); `create_agent_app`
    ו-`create_console_app` מקבלים אותו כמות שהוא. שני runtime = שני DB,
    שני sweep, שני תהליכי-רקע — וזה בדיוק מה שהפיצול הזה מונע."""

    ctx: ServerContext
    conn: SqlConnection
    library: ImageLibrary
    store: SessionStore
    server_base: str
    data_dir: Path
    netcfg_dir: Path
    wol_send: object | None = None
    boot_dir: str | Path | None = None
    extra_cmdline: tuple[str, ...] = ()
    dhcp_hooks: dict | None = None
    health_hooks: dict | None = None
    storage_hooks: dict | None = None
    storage_check_interval: float = storage_locations.CHECK_INTERVAL
    netcfg_hooks: dict | None = None
    known_macs_hooks: dict | None = None
    #: #748: תיקיית עץ השרת (ל-``git describe``/``fetch``/``checkout``)
    #: וה-hooks של בדיקת/הרצת העדכון. ברירת המחדל בפועל נקבעת ב-main.py.
    repo_dir: str | Path | None = None
    update_hooks: dict | None = None
    #: הקצב של שעון-הרקע של החדר (#456). ברירת המחדל היא הייצור; בדיקות
    #: מעבירות ערך קצר כדי שהלולאה תדגום מהר בלי להמתין 5ש'.
    room_clock_interval: float = ROOM_CLOCK_SECONDS
    retry_chunk_failures: Callable[[], None] | None = None
    #: #1564: קצב הדופק למשניים המצומדים. בדיקות מעבירות ערך קצר.
    heartbeat_interval: float = storage_heartbeat.HEARTBEAT_SECONDS
    # #703 (tracer 5): זהות ה-TLS של הקונסולה, כשהיא מוגשת ב-HTTPS. ``None``
    # = ``--console-tls off`` (loopback) או בדיקות — ואז העוגייה בלי
    # ``Secure`` ו-``/me`` מדווח ``tls: null``. main מעביר ערך אמיתי.
    console_tls: ConsoleTLS | None = None
    # #1088: רשת ההפצה — מקורה (יחידה/קונסולה/לא הוגדרה) ומה שהקונסולה
    # צריכה כדי להשלים את ההתקנה בהדלקת DHCP. ``None`` = בדיקות/קוד ישן:
    # ההדלקה מתנהגת כמו קודם, בלי השלמה.
    deploy: "deploy_net.DeployContext | None" = None
    #: #153: hooks של לשונית התעודה/שם המארח (``console_hostcfg``) —
    #: ``None`` = ברירות המחדל האמיתיות; בדיקות מזריקות, כמו ``dhcp_hooks``.
    host_hooks: dict | None = None
    #: #1920: הדיסק-און-קי שמחובר לשרת — ``{"scan", "open"}`` של ``server.usbstick.device``. ``None`` = ההתקן האמיתי;
    #: בדיקות מזריקות תיקייה במקום התקן (לעולם לא נוגעים בדיסק של המכונה שהן רצות עליה).
    usb_hooks: dict | None = None
    #: #1334: עדכון אימג' ב-VM — מנוע אחד לתהליך (VM אחד בכל פעם).
    vmupdate: "VmUpdate | None" = None
    #: #1372: המארח של עדכון ה-VM — אזהרה בסטטוס העדכון ובבריאות, וההכנה
    #: בעלייה. None = לא הודלק (בדיקות); main מדליק.
    vm_host: "VmHost | None" = None
    auto_reboot_hook: object = auto_reboot.default_reboot
    auto_reboot_interval: float = auto_reboot.CHECK_SECONDS
    #: #2407: זמן ההפעלה מחדש המתוזמנת שהעלייה הזו באה ממנה (``consume_marker``);
    #: המתזמן קורא אותו כדי לא לבצע את אותו מופע שוב. None = עלייה רגילה.
    auto_reboot_last: "datetime | None" = None
    #: #1737: הסיבוב היומי (`housekeeping`) — מתי הראשון ובאיזה קצב. בדיקות מקצרות.
    housekeeping_first: float = housekeeping.FIRST_RUN_S
    housekeeping_every: float = housekeeping.EVERY_S
    #: #2437: ה-hash של סיסמת עורך ה-GRUB לכל grub.cfg שמוגש. ריק = נעול בלי
    #: סיסמה (בדיקות, תחנת פיתוח, או סיסמה שלא נקראה).
    grub_password_hash: str = ""
    #: #2450: הקובץ עצמו — למנהל שרואה את הסיסמה בהגדרות. None = אין כזה.
    grub_password_file: "str | Path | None" = None
    #: #3486: פורט מאזין ה-/boot של GRUB והקושחה. ``main`` מעביר תמיד: ה-/boot מוגש
    #: **רק** משם, ופורט הסוכן אינו מגיש אותו. None = המעטפת המשולבת של הבדיקות
    #: (``create_app``), שבה הכול על אפליקציה אחת: התפריט מפנה את GRUB לפורט הסוכן.
    boot_port: int | None = None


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
    elapsed = storage_every if storage_locations.has_unchecked(rt.conn) else 0.0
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
    live = {"n": 0, "tasks": ()}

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
                watcher = getattr(rt.ctx, "email_alerts", None)
                if watcher is not None:
                    await asyncio.to_thread(watcher.stop)
                # #1426: המנוע יושב על ctx; ל-ServerRuntime אין שדה משלו
                if rt.ctx.chunk is not None:
                    await asyncio.to_thread(rt.ctx.chunk.close)

    app.router.lifespan_context = lifespan


def _backfill_used_bytes(conn: SqlConnection, library: ImageLibrary) -> None:
    """#1494: שורת יומן לכל אימג' שנוסתה בו השלמה — מה נכתב, ומה לא ולמה."""
    def report(result: dict) -> None:
        written = ", ".join(f"p{i}={b}" for i, b in sorted(result["written"].items()))
        if written:
            journal(conn, "image_used_bytes_derived",
                    f"{result['image_id']}: used_bytes מכותרת partclone — {written}")
        if result["problems"]:
            journal(conn, "image_used_bytes_underived",
                    f"{result['image_id']}: לא הושלם — {'; '.join(result['problems'])}")
    try:
        usedbackfill.backfill(library, report=report)
    except Exception:                       # תהליכון רקע: חריגה אינה נבלעת בשקט
        log.exception("used_bytes backfill failed")
        journal(conn, "image_used_bytes_underived", "ההשלמה נכשלה — ראו יומן השרת")


def _readback_reporter(conn: SqlConnection):
    """#1805: שורת יומן לכל אימג' שנוסה — מה גובב לקריאה חוזרת, ומה לא ולמה."""
    def report(result: dict) -> None:
        # #3192: `written` הוא מה ש-`record_index` נגע בו, וגם `{"error": …}` נרשם שם
        # (`index_error`) — מחיצה שהגזירה שלה נכשלה. "גובב" רק עם אינדקס שנכתב בפועל.
        written = ", ".join(f"p{i}" for i, value in sorted(result["written"].items())
                            if isinstance(value, dict) and not value.get("error"))
        if written:
            journal(conn, "image_readback_derived",
                    f"{result['image_id']}: גיבוב לקריאה חוזרת — {written}")
        if result["problems"]:
            journal(conn, "image_readback_underived",
                    f"{result['image_id']}: לא גובב — {'; '.join(result['problems'])}")
    return report


def create_runtime(
    data_dir: str | Path,
    images_root: str | Path,
    server_base: str,
    *,
    now_fn=None,
    sender_runner=None,
    sender_portbase: int | None = None,
    # שרת שאסור לו לשדר (`tools/restore-drill.sh`): תהליך-דמה במקום `chunkcast send` (`chunkctx.simulated_runner`).
    sender_simulate: bool = False,
    auto_reboot_hook=None,
    auto_reboot_interval: float = auto_reboot.CHECK_SECONDS,
    # שתי תקרות ההמתנה של השידור. None = ברירת המחדל של `chunkctx`
    # (כמו `sender_portbase`): הערך בייצור אינו זז, ומי שצריך תקרה קצרה —
    # מעבדה, טסט, e2e — מעביר אותה כאן במקום לחכות דקות (#341).
    sender_max_wait: int | None = None,
    sender_start_timeout: float | None = None,
    wol_send=None,
    interface: str | None = None,
    multicast_interface_override: str | None = None,
    dhcp_hooks: dict | None = None,
    health_hooks: dict | None = None,
    storage_hooks: dict | None = None,
    storage_check_interval: float = storage_locations.CHECK_INTERVAL,
    netcfg_hooks: dict | None = None,
    known_macs_hooks: dict | None = None,
    # #855: `{"leases": identity.LeaseFile(...)}` — מקור חכירות ה-DHCP
    # לשומר הזהות של hello/progress. `None` = השומר אינו מותקן (בדיקות
    # יחידה, כמו `dhcp_hooks`); `server.main` מעביר תמיד, ו-e2e מעביר
    # קובץ משלו. אין ברירת מחדל אמיתית כאן בכוונה: קובץ dnsmasq של המכונה
    # שהטסטים רצים עליה אינו ראיה על מכונות מדומות.
    identity_hooks: dict | None = None,
    # #748: ברירת המחדל None משאירה את ``repo_dir`` כתיקיית העבודה של
    # ``server/update.py`` בזמן הריצה (main.py הוא היחיד שמעביר ערך אמיתי).
    repo_dir: str | Path | None = None,
    update_hooks: dict | None = None,
    netcfg_state_dir: str | Path | None = None,
    boot_dir: str | Path | None = None,
    extra_cmdline: tuple[str, ...] = (),
    # #3486: ראו ``ServerRuntime.boot_port``.
    boot_port: int | None = None,
    # Storage Nodes (#655/#723): תפקיד ההתקנה. None = לא הועבר (בדיקות,
    # וקוד ישן) ואז ההגדרה נשארת כפי שהיא — התפקיד נקרא ממילא fail-closed
    # (storage_nodes.role). main מעביר תמיד את הערך מהדגל (ברירת מחדל
    # standalone), וזו הכתיבה בהפעלה.
    storage_role: str | None = None,
    primary_url: str | None = None,
    # #456: הקצב של שעון-הרקע של החדר. ברירת המחדל היא הייצור; בדיקות
    # מעבירות ערך קצר כדי שהלולאה תדגום מהר.
    room_clock_interval: float = ROOM_CLOCK_SECONDS,
    # #1564: ראו ``ServerRuntime.heartbeat_interval``.
    heartbeat_interval: float = storage_heartbeat.HEARTBEAT_SECONDS,
    # #1737: ראו ``ServerRuntime.housekeeping_first``.
    housekeeping_first: float = housekeeping.FIRST_RUN_S,
    housekeeping_every: float = housekeeping.EVERY_S,
    # #703 (tracer 5): ``None`` = הקונסולה בלי TLS (loopback/בדיקות).
    console_tls: ConsoleTLS | None = None,
    # #1088: ראו ``ServerRuntime.deploy``.
    deploy: "deploy_net.DeployContext | None" = None,
    # #153: ראו ``ServerRuntime.host_hooks``.
    host_hooks: dict | None = None,
    # #1920: ראו ``ServerRuntime.usb_hooks``.
    usb_hooks: dict | None = None,
    # #1013: בעלייה, לכתוב את קובץ ה-dnsmasq הראשי מה-DB אם הוא שונה ממה
    # שעל הדיסק (`console_dhcp.sync_main_conf`). False כברירת מחדל מאותו
    # טעם כמו ``known_macs_hooks``: רק ``main`` מדליק; בדיקות לא נוגעות
    # ב-dnsmasq של המכונה שהן רצות עליה.
    sync_dnsmasq: bool = False,
    # #2174: בעלייה, הניסיון החוזר של dnsmasq (#1816) ב-dnsmasq.service.d מותאם
    # למקור שבעץ, ו-daemon-reload כשצריך. False כברירת מחדל מאותו טעם כמו
    # ``sync_dnsmasq``: רק ``main`` מדליק, ורק על לינוקס.
    dnsmasq_dropin: bool = False,
    # #705: שלבי האכיפה של השירותים לכל כרטיס (`nic_services.NicServices`)
    # ועוד hooks שלו — בדיקות מזריקות; `main` מוסיף את המאזינים אחרי שהם קיימים.
    nic_hooks: dict | None = None,
    # #1334: מנוע עדכון ה-VM. None = המנוע האמיתי מול המארח; בדיקות
    # מזריקות מנוע עם זיופים (כמו ``dhcp_hooks``).
    vmupdate_engine: "VmUpdate | None" = None,
    # #1372: ראו ``ServerRuntime.vm_host``. False כברירת מחדל מאותו טעם כמו
    # ``sync_dnsmasq``: רק ``main`` שואל את המארח שהוא רץ עליו.
    vm_host: bool = False,
    # הכרעת נדב 15/10: `drive_rates.read_link` — מהירות כרטיס ההפצה, הגג
    # והפתיחה של הקצב לפיה. None כברירת מחדל מאותו טעם כמו ``sync_dnsmasq``:
    # רק ``main`` קורא את /sys של המכונה; בלעדיו — 600m/900m של היום.
    link_speed=None,
    # #1494: השלמת `used_bytes` לאימג'ים ישנים מכותרת partclone, ברקע, פעם
    # אחת בעלייה. False כברירת מחדל מאותו טעם כמו ``sync_dnsmasq``: רק
    # ``main`` מדליק; בבדיקות תהליכון רקע שמריץ zstd על ספריית tmp היה כותב
    # ליומן בזמן לא צפוי.
    backfill_used_bytes: bool = False,
    # #1805: הגיבוב לקריאה החוזרת (readbackhash.py) — תהליכון רקע שעובר על
    # הספרייה בעלייה, כשאימג' נכנס (`kick`), ופעם בעשר דקות. False כמו למעלה:
    # רק ``main`` מדליק.
    backfill_readback: bool = False,
    # #1447: אזור הזמן של המערכת מיושר להגדרה בעלייה (``timedatectl``).
    # False כברירת מחדל מאותו טעם כמו ``sync_dnsmasq``: רק ``main`` מדליק —
    # בבדיקות ברירת המחדל הייתה משנה את אזור הזמן של מכונת הבדיקות.
    apply_timezone: bool = False,
    apply_timesync: bool = False,
    # #2437: קובץ סיסמת עורך ה-GRUB (`grub_password.PASSWORD_FILE`). None =
    # לא נוגעים בו — מאותו טעם כמו ``sync_dnsmasq``: רק ``main`` מעביר, ורק על
    # לינוקס. אז הסיסמה נוצרת אם חסרה (התקנה חדשה ושדרוג), וה-bootstrap על
    # ה-TFTP ננעל אם הוא נכתב לפני #2437.
    grub_password_file: str | Path | None = None,
) -> ServerRuntime:
    """בונה את המצב המשותף פעם אחת ומריץ את האתחול החד-פעמי.

    כל מה שהיה בראש `create_app` עד בניית ה-ctx יושב כאן עכשיו: פתיחת
    ה-DB, ה-sweep, ה-drain, יצירת המנהל. שתי האפליקציות נבנות ממנו."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    conn = connect(data_dir / "imagesrv.db")
    auto_reboot_last = auto_reboot.consume_marker(conn, data_dir)

    # #655/#723: תצורת ה-Storage Node נכתבת בהפעלה כשהיא הועברה (main).
    # None = לא הועבר — משאירים את ההגדרה הקיימת; התפקיד נקרא ממילא
    # fail-closed. הוולידציה (משני מחייב כתובת-אב) נעשתה כבר ב-main.
    if storage_role is not None:
        storage_nodes.persist_config(conn, storage_role, primary_url)

    library = ImageLibrary(images_root)
    library.bind_invalid_reporter(
        lambda path, reason: journal(
            conn, "image_manifest_rejected",
            f"המניפסט {path} הוצא מהספרייה: {reason}", ""))
    storage_locations.ensure_local(conn, library.root)
    storage_locations.mark_unchecked_after_start(conn)   # #2123
    library.bind_locations(
        lambda: storage_locations.library_roots(conn, library.root))
    # #1334: ברירת המחדל לכל שושלת גרסאות — מה שמחשב בנייה מקבל לסבב חדש.
    library.bind_defaults(lambda: image_versions.pointers(conn))

    # #88: מה שקליטה שהשרת מת באמצעה השאירה בשורש הספרייה נסחף כאן —
    # אבל רק מה שטבלת המשימות מוכיחה שהוא יתום. ההנמקה המלאה, כולל למה
    # אוטומטי ולא דיווח-והמפעיל-ימחק, בראש work_areas.py. עולה מיד אחרי
    # פתיחת ה-DB: זה מקור הראיה, ואין מה לסחוף בלעדיו.
    sweep_work_areas(conn, library.root)

    # #1494: אימג' שנקלט לפני #1368 נושא `used_bytes: null`, וכלל המקום הפנוי
    # (#1354) מסרב לו בכל מגירה. ברקע: קריאת כותרת למחיצה מהירה, אבל מיקום
    # רשת שנפל לא יעכב את עליית השרת; כל קריאה תחומה בטיימר משלה.
    if apply_timezone:
        timezone.apply_on_start(conn, {**timezone.default_hooks(), **(host_hooks or {})})
    if apply_timesync:
        timesync.apply_on_start(conn, {**timesync.default_hooks(), **(host_hooks or {})})

    if backfill_used_bytes:
        threading.Thread(target=_backfill_used_bytes, args=(conn, library),
                         name="used-bytes-backfill", daemon=True).start()

    # #56: זרוע ההחזרה (`imagesrv-netrollback`) רצה כשהשרת **לא** רץ —
    # זו כל מטרתה — ולכן אין לה חיבור ל-DB. היא משאירה פירור על הדיסק,
    # והוא הופך לשורת יומן כאן, בהפעלה שאחריה, עם זמן ההחזרה האמיתי.
    # מיד אחרי פתיחת ה-DB ולפני שהקונסולה יכולה לענות: מי שפותח את
    # היומן אחרי אתחול חייב לראות שם ששינוי הרשת שלו לא נתפס.
    #
    # ברירת המחדל של התיקייה נגזרת מ-`--data-dir`, וביחידה זה בדיוק
    # `netcfg_host.STATE_DIR` — שני הצדדים חייבים להסכים, אחרת הסמן
    # נכתב במקום אחד ונקרא באחר, וההגנה פשוט לא קיימת.
    netcfg_dir = Path(netcfg_state_dir) if netcfg_state_dir else data_dir / "netcfg"
    netcfg_dir.mkdir(parents=True, exist_ok=True)

    # WoL יוצא על **וילן ההפצה בלבד**. בלי הכפייה הזו השידור הולך לפי
    # טבלת הניתוב — ובשרת דו-כרטיסי ברירת המחדל היא הרשת הרגילה של
    # המכללה. אז מחשבי השיכפול לא מתעוררים (הם בוילן ההפצה), והמכללה
    # מקבלת ברודקאסט שאין לה מה לעשות איתו. נמדד במעבדה (בדיקה 7.2,
    # 2026-08-29): 12 חבילות על eth1 ואפס על eth0.
    #
    # #44 הוסיף את היכולת לכפות ממשק ואת הטסטים סביבה — אבל הטסטים
    # מזריקים שולח, ואיש לא בנה אחד למסלול האמיתי: `wol_send` נשאר
    # `None` וכל שידור נפל לברירת המחדל חסרת-הממשק. יכולת שקיימת ואינה
    # מחוברת נראית בדיוק כמו יכולת שעובדת (עיקרון 5).
    # #2428: וכשאין כרטיס הפצה (לא הוגדרה) — שולח שמסרב, לא ברירת המחדל.
    if wol_send is None:
        wol_send = wol.broadcast_sender(interface) if interface else wol.unpinned_sender

    # מנוע השידור מחובר למעברי המצב של הסבב: running מתחיל לשדר,
    # סגירה עוצרת. ניהול הסבב עצמו אינו יודע דבר על המנוע.
    #
    # תהליכון השידור כותב ליומן, ופעם היה צריך לשם כך חיבור משלו:
    # sqlite לא סובל שני תהליכונים שמנהלים טרנזאקציות על אותו חיבור.
    # היום ההפרדה הזאת נמצאת ב-db.Database, שנותן חיבור לכל תהליכון —
    # לא רק לתהליכון השידור אלא גם לתהליכוני המאגר של uvicorn, שמריצים
    # כל endpoint סינכרוני וכל dependency סינכרוני של הקונסולה.
    # #201: `sender_portbase` הוא הפורט שהשידור **באמת** יתפוס. הוא נשאר
    # `None` בייצור, ואז נופלים על `DEFAULT_PORTBASE` (הייצור: Trident, #3871) — ברירת המחדל
    # לא זזה. מי שמעביר ערך הוא מי שאסור לו להתנגש בהפצה אמיתית: ה-e2e,
    # שמריץ שרת אמיתי בתת-תהליך ולכן אין לאן להזריק לו שולח מזויף. הגנה
    # שאינה תלויה בכך שמישהו יזכור לנקות — פורט שאינו יכול להתנגש (#156).
    def wave_bitrate(session, link=None, adjust=None):
        if direct.is_direct_wave(conn, session["id"]):
            # #3161: גל ישיר -- מחשב הבנייה משדר, והקצב שלו נבחר כאן
            return drive_rates.decide(conn, session["id"], lambda: room.wave_drives(conn, session["id"]),
                                      chunk.max_bitrate, direct=True)
        server_io.begin(conn, "wave", session["id"], library.root)
        wave_senses.begin(session["id"])          # #3125: the first reading of the server's senses. Never raises.
        return drive_rates.decide(
            conn, session["id"], lambda: room.wave_drives(conn, session["id"]),
            chunk.max_bitrate, link=link or chunk.link, adjust=adjust)

    def chunk_wave_bitrate(session):
        # #3073: the card the chunk wave goes out on (`chunk.select_interface`, chosen just before
        # this call in chunksend `_send`)
        # #3163: and the rate the last chunk waves taught, inside the network budget (`chunk_rate.adjust`)
        return wave_bitrate(session, link=lambda: chunk.link_of(chunk.interface),
                            adjust=lambda chosen, wave: chunk_rate.adjust(conn, chosen, wave, session["id"]))

    # #3064 (K5): HTTP מול multicast בהשלמה -- צל בלבד. המנוע ותקציב הרשת מחוברים אליו כשהם נבנים, למטה.
    route_tracker = brain_route.Tracker(conn)

    pending_chunk_failures: dict[str, str] = {}
    chunk_failure_lock = threading.Lock()

    def persist_chunk_failure(session_id: str, detail: str) -> None:
        try:
            store.fail(session_id, detail, related=_fail_wave_too(conn, session_id, detail))
        except OperationalError:
            log.exception("chunksend: could not persist failure of %s: %s", session_id, detail)
            with chunk_failure_lock:
                pending_chunk_failures[session_id] = detail
        else:
            with chunk_failure_lock:
                pending_chunk_failures.pop(session_id, None)

    def retry_chunk_failures() -> None:
        with chunk_failure_lock:
            pending = list(pending_chunk_failures.items())
        for session_id, detail in pending:
            persist_chunk_failure(session_id, detail)

    def on_chunk_event(event: str, detail: str, session_id: str) -> None:
        # #2533: ביומן; כישלון של המנוע הוא כישלון הסבב, בשמו. קצב הרשת שלו נלמד ב-`chunk_rate` (#3163), למטה.
        if event == "send_failed":
            persist_chunk_failure(session_id, detail)
        try:
            journal(conn, event, detail, round_id=session_id)
        except OperationalError:
            if event != "send_failed":
                raise
            log.exception("chunksend: could not journal failure of %s: %s", session_id, detail)
        route_tracker.on_event(event, detail, session_id)      # לעולם אינו זורק
        if event in ("send_done", "send_failed", "send_stopped"):
            # #3064 (G4): דיסק הספרייה בגל — `begin` כבר רץ ב-`wave_bitrate`.
            # למנוע הזה אין `wall_s`: המשך הוא השעון בין שני הצילומים. לעולם אינו זורק.
            # #3508: `server_disk` needs the sender's own evidence (`paced`) that it was not asleep for its own pacing
            outcome = chunk.rate_outcome(session_id)
            server_io.end(conn, "wave", session_id, library.root, sender=outcome, need_sender=True)
            wave_senses.end(session_id)           # #3125: the last window, and the whole wave as the server saw it. Never raises.
            # #3163: what the wave showed of the network's rate -- after `server_io.end`, which it reads. Never raises.
            chunk_rate.record(conn, session_id, {**outcome, "ended": event})
            # #2028: a learning run is open, and the room may have closed the wave already -- the second of the two
            # counts it (`tuning.record_wave`). After `chunk_rate.record`, which writes the sender's end. Never raises.
            learn_tuning.record_wave(conn, session_id)
        if event == "send_done":
            # #3164: אבדן הגל מול הבסיס של כרטיס ההפצה. ה-`drops` נרשם כשהחדר סוגר את הגל (`room`), וה-`send_done` נרשם
            # כאן: מי שמגיע אחרון רואה את שניהם, ושורה אחת ביומן גם כששניהם מעריכים. לעולם אינו זורק.
            learn_netloss.evaluate_chunk(conn, session_id)
        wave_eta.on_event(event, detail, session_id)           # #3295 (ב'): לעולם אינו זורק
        if event in ("send_done", "send_failed", "send_stopped"):
            carousel.forget(session_id)                         # #3064 (B7)
        drawer_hold.on_event(event, detail, session_id)        # #2023: סוגר את ההחלטות הפתוחות של הגל, ורושם את התקורה שלו

    def chunk_wave(session_id: str) -> bool:
        # #2533/#3173: גל של חדר השיכפול שהמקור שלו הוא הספרייה. המקלט כותב למגירות (`chunkrecv.sh`); לתחנה בודדת
        # (סבב כיתה) אין מקלט, ולכן אין לה גל (`sessions.CLASS_ROUND_V2`). hello ו-`on_running` שואלים את אותה
        # שאלה, כדי שהסוכן והשולח לא יענו עליה אחרת.
        row = conn.execute("SELECT prefix FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return row is not None and row["prefix"] == "ROOM" and not direct.is_direct_wave(conn, session_id)

    # #3161: הפצה ישירה. `chunk_wave` למעלה הוא של הספרייה בלבד; גל שהמקור שלו הוא מחשב בנייה נשאל כאן
    # (`live.wants`): המקור העלה אינדקס לכל מחיצה לפני המניפסט.
    live = directchunk.DirectChunks(
        conn, data_dir / "direct",
        engine_on=lambda: True,                  # #3173: המנוע היחיד
        silence=lambda: agent_timing.lost_seconds(conn) + directchunk.SILENCE_GRACE_S)
    chunk_library = directchunk.LiveLibrary(library, conn, live.store)

    chunk = chunksend.ChunkEngine(
        chunk_library,
        interface=interface,
        source=chunksend.source_of(server_base),   # #1079/#2485: מקלטים מקבלים רק ממנה, והשולח נקשר אליה
        on_event=on_chunk_event,
        wants=lambda session_id: chunk_wave(session_id) or live.wants(session_id),
        sender_elsewhere=live.wants,             # #4452: בהפצה ישירה השולח הוא מחשב הבנייה, לא השרת: אין `source`
        ledger=chunksend.DbLedger(conn, chunk_library),    # ההשלמה נשענת על `chunk_ledger`, לא על הזיכרון
        # "השולח מותקן ורץ" נשאל לפני כל גל ולפני הדלקת המתג; מי שהזריק שולח משלו (בדיקות) אינו נשאל
        binary_check=None if sender_runner or sender_simulate else chunksend.binary_problem,
        # מי שעוד יכול לקבל — אותה הגדרה של `store.live_count` (#1430).
        live_members=lambda session_id: [
            m["mac"] for m in store.members(session_id)
            if m["state"] not in ("done", "failed", "partial", "lost")],
        lost_wait=lambda: agent_timing.effective_lost_seconds(conn),
        write_floor=lambda: hdd_policy.RepairFloor(conn),
        wave_bitrate=chunk_wave_bitrate,         # הקצב נקבע כמו היום (הכרעה 9, 12/11), מהכרטיס של הגל (#3073)
        link_speed=link_speed,                   # #3173: מהירות הקישור של כרטיס ההפצה, כאן ולא בשולח הישן
        pending_prompts=lambda session_id: prompt_hold.waiting_in_wave(conn, session_id),
        # פקודה על אימג' חי היא הזמנה למחשב הבנייה, לא תהליך כאן
        runner=live.runner(sender_runner or (chunkctx.simulated_runner if sender_simulate else None)),
        portbase=sender_portbase,
        max_wait=chunkctx.DEFAULT_MAX_WAIT if sender_max_wait is None else sender_max_wait,
        start_timeout=chunkctx.DEFAULT_START_TIMEOUT if sender_start_timeout is None else sender_start_timeout,
    )
    live.engine = chunk
    chunk.say = lambda: chunksend.say_ms(conn)   # #3532: --lead-ms / --tail-ms of every send
    chunk.order = lambda: chunksend.chunk_order(conn)   # #3522: --order of every send (mixed unless the setting says seq)
    chunk.no_file = lambda session_id: direct.is_direct_wave(conn, session_id)
    # #3269: בסיס נלמד ישן או לא תואם מוחלף בבדיקת הכתיבה של הגל (עד התקרה), אחרי שהמגירות התייצבו. לעולם אינו זורק.
    # #3295 (ב'): אחרי שקצב ההתחלה נקבע -- המוח חוזה את ה-ETA, כולל ההשלמה של כונן שפיגר. רושם בלבד, ומחזיר את הקצב כמו שהוא
    # #3041 (LR24): what the brain learned of each cloner's capacity -- the ETA is also predicted at it (shadow: the wave itself keeps its rate)
    wave_eta = brain_waveeta.WaveEta(conn, library=chunk_library, chunk=chunk,
                                     learned_rate=lambda session_id, bits, macs: brain_capability.wave_rate(conn, session_id, bits, macs))
    # #1445 (B48): and then whether splitting the round into waves by the cloners' capacity would be shorter. Shadow only
    wave_split = brain_wavesplit.WaveSplit(conn, image=wave_eta._image, learned=lambda mac: brain_capability.learned(conn, mac))
    chunk.wave_start = lambda session_id, bits, probes: wave_split.started(session_id, wave_eta.started(
        session_id, chunk_rate.start(conn, session_id, bits, probes), probes), probes)
    # #2023 (Nadav 15/11): a slow drive's completion -- goes on, or it is written again in the next wave. The brain decides, in
    # shadow while `brain_drawer_hold` is off (the default): it records `DRAWER_HOLD` (K3) and moves nothing. On: the engine holds the drawer
    # that completes (the others go on to the next partition) or fails it, once the brain said DROP twice in a row.
    drawer_hold = brain_drawerhold.DrawerHold(conn)
    chunk.drawer_hold = drawer_hold.evaluate
    chunk.part_gap = drawer_hold.gap
    chunk.drawer_held = drawer_hold.executed       # #2023: the engine did what the brain decided (`brain_drawer_hold` = on)
    # #3295 (Nadav 15/11): `--write-kbps` at the pace of the fast drives -- a drive that was behind in a past wave is left out
    chunk.write_history = lambda serial: chunk_rate.write_history(conn, serial)
    chunk.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)      # #3828: K-WRITE's base uses each drive's own floor (an HDD: its expectation)
    # #3506 (K8): `--write-kbps` as a loop between the waves -- up when the drives kept up and the cap held the sender, down when
    # one fell behind; the write check is only the start. In `enforce`, with every decision in `brain_decisions`
    chunk.write_rate = lambda session_id, part, base, serials: chunk_rate.write_rate(conn, session_id, part, base, serials)
    # #3511/#3512: the in-wave feedback's `--rate-max` is the most those drives were proven to write; none = 2 x the start
    chunk.write_ceiling = lambda serials: chunk_rate.write_ceiling(conn, serials)
    chunk.brain_conn = conn      # #3655 (S3, S4, K-WRITE, K-RATE-BOUNDS): `--write-kbps` and the feedback's room are the brain's decisions, recorded in `brain_decisions`
    # #3064 (B7, B12, B47): after each pass, one more full multicast pass weighed against the plan -- recorded in
    # `brain_decisions`; in place of the plan only when `brain_carousel` = on (off by default). Never raises
    carousel = brain_carousel.Carousel(conn)
    chunk.carousel, chunk.carousel_cut = carousel.consider, carousel.cut
    chunk.veto = lambda **kw: brain_veto.check(conn, **kw).proceed   # #3064 (K2): `brain_veto_mode`, shadow
    chunk.veto_settle = lambda **kw: brain_veto.settle(conn, **kw)
    chunk.cause = lambda **kw: brain_cause.judge(conn, **kw)          # #3064 (K9): the cause of a disk it fails, recorded only
    chunk.kernel_of = lambda sid, mac, serial: brain_wavesense.kernel_lines(conn, sid, mac, serial)   # #3064 (K9): the kernel lines of the wave
    chunk.passlog.conn = conn      # #3125: the pass fields (`chunk_pass_rates`, `chunk_pass_counters`); never raises
    # #3064 (V6, שלב 2): בייטים שהשרת הגיש ב-HTTP של קובצי האימג' = ראיית חיים; ה-MAC נגזר מקובץ החכירות ברגע ההחלטה
    served_bytes = brain_served.Served()
    _leases = (identity_hooks or {}).get("leases")

    def _lease_macs(ip: str) -> tuple[str, ...] | None:
        if _leases is None:                                 # `attach` below passes this only when there are leases
            return None
        holders = _leases.holders(ip)
        return holders.macs if holders.read else None       # None = הקובץ לא נקרא: "לא ידוע", לא "אין חכירה"

    brain_grace.attach(conn, time.time())      # #3330 (KT5): 300 ש' אחרי העלייה בלי פעולה הרסנית שנשענת על שתיקה
    brain_veto.attach(conn, lambda now, window: served_bytes.attribute(
        now, window, _lease_macs if _leases is not None else None))
    # #3320 (R14): הקלטה של כל גל -- הצילום המלא שכל החלטה נשענה עליו, לסימולציה חוזרת (`recording.replay`)
    brain_recording.attach(conn, brain_recording.Recorder(data_dir / "brain" / "waves"))
    chunksend.note_retired(conn, journal)       # #3173: `stream_engine` שמור בערך של המנוע שהוסר -- שורת יומן אחת, והערך נשאר
    brain_veto.note_retired(conn)               # KT2 (נדב 14/11 בערב): סף שיצא מההגדרות וערך שמור -- מתעלמים, לא מוחקים, ורושמים ביומן
    # #3064 (K7, שלב 3): תקציב הרשת של ההגשה ב-HTTP -- מה שנשאר מהגבול העליון אחרי השידור; ב-`shadow` נרשם ולא נאכף
    net_budget = brain_budget.production(conn, served=served_bytes, chunk=chunk, interface=interface)
    route_tracker.chunk, route_tracker.budget = chunk, net_budget

    # #3125 (V2, V6-V10, R8): what the server itself sees in a wave -- at its start (`wave_bitrate`), every
    # `server_senses.WINDOW_S` (`_server_senses_clock`), and at its end (the two `on_*_event`), next to the wave in
    # `server_io`. Measurement only: nothing decides on it yet.
    def _senses_read(session_id: str) -> dict:
        got = chunk.status()
        state = got if got and got.get("session_id") == session_id else None
        return server_senses.reading(root=library.root, interface=chunk.interface or interface, served=served_bytes,
                                     conn=conn, session_id=session_id, engine=lambda: state)

    def _live_wave() -> str | None:
        got = chunk.status()
        return got["session_id"] if got and got.get("state") in ("starting", "sending", "repairing") else None

    wave_senses = server_senses.Senses(conn, _senses_read, _live_wave)

    def wake_class(group_id: str, opener_mac: str | None,
                   roster: list[str] | None = None) -> None:
        # סבב שנפתח — מכל מקור — מעיר את מחשבי הכיתה, חוץ מזה שפתח.
        # סבב עם בחירת מחשבים מעיר רק את הנבחרים.
        woken = wol.wake_group(conn, group_id, exclude_mac=opener_mac,
                               only=set(roster) if roster else None,
                               **({"send": wol_send} if wol_send else {}))
        if woken:
            journal(conn, "wol_sent", f"{group_id} count={woken}")

    def on_running(session: dict) -> None:
        # #715: גל שהמקור שלו הוא מחשב בנייה — המנוע של השרת **אינו**
        # משדר; מחשב הבנייה רואה `running` ב-hello הבא ומשדר בעצמו.
        # ביומן, כדי שגל שלא יצא ייראה כמה שהוא ולא כ"המנוע לא התחיל".
        is_direct = direct.is_direct_wave(conn, session["id"])
        unindexed = live.refusal(session["id"]) if is_direct else None
        if unindexed:
            # #3161: המקור לא העלה אינדקסים -- הגל נכשל בשמו
            if store.fail(session["id"], unindexed, related=_fail_wave_too(conn, session["id"], unindexed)):
                journal(conn, "send_failed", unindexed, round_id=session["id"])
            return
        # #3173: גל שאינו של חדר השיכפול ואינו הפצה ישירה -- סבב כיתה שנפתח לפני השדרוג. אין לו מקלט ואין לו שולח:
        # הוא נכשל בשמו ואינו נשאר `running` בלי משדר (עיקרון 5).
        refused = None if is_direct or chunk_wave(session["id"]) else CLASS_ROUND_V2
        if refused is None:
            if is_direct:                           # #3161: המנוע מתזמר, ומחשב הבנייה משדר
                journal(conn, "send_delegated", f'{session["id"]} {session["image_id"]} engine=chunk',
                        round_id=session["id"])
            # #2427: שידור שלא הופעל אינו `running` שקט — הסבב נכשל בשמו. `fail` הוא CAS על open/running: סבב שכבר
            # נסגר (הסגירה הקדימה את ההתחלה) אינו משתנה. המנוע עצמו מסרב לסבב שני בזמן שהוא משדר.
            refused = chunk.start(session)
        if refused and store.fail(
                session["id"], refused,
                related=_fail_wave_too(conn, session["id"], refused)):
            journal(conn, "send_failed", refused, round_id=session["id"])

    store = SessionStore(
        conn,
        on_running=on_running,
        on_closed=lambda session_id: chunk.stop(session_id),
        on_opened=wake_class,
        **({"now_fn": now_fn} if now_fn else {}),
    )
    # #3137: a wave does not leave before the index its engine checks is beside every file -- derived now,
    # while the cloners boot.
    def on_index_event(event: str, detail: str, wave_id: str) -> None:
        journal(conn, event, detail, round_id=None if wave_id.startswith(indexprep.PULL_KEY) else wave_id)   # #3231: a pull's key is no session

    prep = indexprep.IndexPrep(library, on_event=on_index_event,
        on_ceiling=lambda wave_id, image_id, size, ceiling: brain_ceilings.prep_shadow(
            conn, wave_id, image_id, size, ceiling, base_s=indexprep.CEILING_BASE_S,
            floor_bps=indexprep.CEILING_FLOOR_BPS))   # #3817 (F2): the ceiling is a brain row, in shadow
    store.start_gate = lambda session_id, image_id, start=True: (
        prep.gate(session_id, image_id, start=start) if chunk_wave(session_id) else None)
    # #3277: the image size for the brain's link ETA (`linkwarn.image_bytes`) -- the pulse has no library of its own.
    store.image_bytes = lambda image_id: (library.get(image_id) or {}).get("total_compressed_bytes")
    # #411: מה שנשאר `running` מהריצה הקודמת — משימת קליטה, סבב שידור —
    # מסומן כישלון **בשם** לפני שהקונסולה עונה (הכרעת נדב 06/09, אפשרות
    # 1). `chunk.status()` הוא הראיה החיובית היחידה שסבב עדיין משודר;
    # מנוע שזה עתה נבנה אינו משדר דבר. אחרי ה-sweep (שמשאיר `running`
    # במכוון) ולפני שמישהו יכול לקרוא את הסבב "פעיל" ב-hello.
    reconciled = reconcile_on_start(conn, library.root, chunk.status())
    # #1470: קליטה שהאימות שלה נקטע באתחול — האימות רץ מחדש מההתחלה, ברקע;
    # האימג' נשאר מחוץ לספרייה עד שהוא עובר.
    for task_id in reconciled["tasks_reverify"]:
        start_verification(conn, library.root, task_id)
    # #720: ספריית חבילות הדרייברים — תיקייה ליד ה-DB, לא בספריית האימג'ים.
    ctx = ServerContext(conn=conn, library=library, store=store, chunk=chunk, direct_chunk=live,
                        drivers=DriverLibrary(data_dir / "drivers"),
                        leases=(identity_hooks or {}).get("leases"),
                        data_dir=data_dir, served=served_bytes, budget=net_budget, index_prep=prep,
                        route=route_tracker, senses=wave_senses)
    # #2684: ראיה אחת לשעון השרת (chrony) -- למשכפל ב-hello ולקונסולה ב-forecasts.
    ctx.clock_trust = hello_eta.ClockTrust(
        {**health_default_hooks(), **(health_hooks or {})}["timesync_status"])
    drain_crumbs(ctx, netcfg_dir)
    # #705: השירותים לכל כרטיס — **לפני** ה-render של dnsmasq בעלייה, כי הוא
    # קורא אותם; `startup` מחזיר שינוי שפג בזמן שהשרת לא רץ.
    ctx.nic_services = _nic_services(ctx, interface, deploy, dhcp_hooks, sync_dnsmasq,
                                     nic_hooks, netcfg_hooks, health_hooks,
                                     apply_timesync=apply_timesync)
    ctx.nic_services.startup()
    # #2533: השער והבחירה של כל גל; בלעדיהם המנוע שידר על הכרטיס מזמן הבנייה.
    chunk.gate = ctx.nic_services.multicast_refused
    wave_interface = lambda session: ctx.nic_services.multicast_interface(   # noqa: E731
        lambda: _multicast_addresses(ctx, session["id"]), multicast_interface_override,
        default=interface)
    # #3161: גל ישיר יוצא מהכרטיס של מחשב הבנייה, לא של השרת: אין כרטיס לבחור ואין שער לשאול
    chunk.select_interface = lambda session: (
        None if direct.is_direct_wave(conn, session["id"]) else wave_interface(session))

    # בהתקנה טרייה: admin/admin עם החלפה כפויה (#1085). אם כבר יש מנהל — לא נוגעים.
    password = ensure_admin(conn)
    if password:
        print("\n  כניסה ראשונה: admin / admin — הקונסולה תדרוש החלפת סיסמה\n",
              flush=True)

    # #141: KNOWN_MACS_CONF הוא נגזרת של טבלת המכונות, לא מקור — קובץ
    # שנמחק או לא נכתב מעולם משאיר **כל** מכונה בלי dhcp-boot (עיקרון 5).
    # נכתב מחדש כאן, בעליית השרת, ולא רק כשמישהו עורך מכונה מהקונסולה
    # (console_api._sync_known_macs, אותם hooks בדיוק). `known_macs_hooks`
    # הוא `None` כברירת מחדל בכוונה: main.py הוא היחיד שמדליק אותו
    # במפורש — בלעדיו זו הרצת בדיקות, ואסור לה לגעת בדיסק/ב-dnsmasq.
    # #3871: שדרוג שמריץ סקריפט של לפני 77xx יחזיר את התג הקודם; עד אז לא נכתב מה שנשאר אחרי החזרה.
    upgrade_hold = deploy_net.upgrade_hold(data_dir)
    if known_macs_hooks is not None:
        error = known_macs_hooks["apply"](dhcp.render_known_macs(registry.all_macs(conn)))
        if error:
            journal(conn, "known_macs_apply_failed", error)
        # הכרעת נדב 14/11 (#1079/#2485): המחשבים הרשומים בחומת האש של כרטיס ההפצה.
        if "firewall" in known_macs_hooks:
            _rewrite_stale_firewall(ctx, conn, known_macs_hooks, upgrade_hold)      # #3224 -- לפני הטעינה
            fw_error = known_macs_hooks["firewall"](registry.all_macs(conn))
            if fw_error:
                journal(conn, "known_macs_firewall_failed", fw_error)
    if sync_dnsmasq:
        console_dhcp.sync_main_conf(
            ctx, {**console_dhcp.default_hooks(), **(dhcp_hooks or {})}, deploy)
    if dnsmasq_dropin:
        dnsmasq_dropin_mod.apply_on_start(
            conn, {**dnsmasq_dropin_mod.default_hooks(), **(host_hooks or {})}, repo_dir)
    grub_hash = _grub_lock(conn, grub_password_file, deploy, upgrade_hold)

    engine = vmupdate_engine or VmUpdate(
        conn, library,
        # ה-VM לעולם אינו יוצא לאינטרנט דרך כרטיס ההפצה (docs/guides/vm-update.md).
        deploy_interface=lambda: deploy.state.interface if deploy else None)
    host = (VmHost(engine.host_problem, repo_dir or REPO_ROOT)
            if vm_host else None)
    if host is not None:
        health_hooks = {**(health_hooks or {}), "vm_host": host.health}
    if backfill_readback:
        # #1864 (ברזל 20/10): אחרי שהשולח קיים — הגיבוב מפנה לו את הדרך (`server_busy`),
        # ואימג' שנפתח לו סבב קודם לאימג' גדול שאיש לא פורס (`last_use`, `kick`).
        threading.Thread(target=readbackhash.run_forever, args=(library,),
                         kwargs={"report": _readback_reporter(conn),
                                 "busy": readbackhash.server_busy(conn, chunk),
                                 "rank": readbackhash.last_use(conn)},
                         name="readback-digest", daemon=True).start()
    return ServerRuntime(
        ctx=ctx, conn=conn, library=library, store=store,
        server_base=server_base, data_dir=data_dir, netcfg_dir=netcfg_dir,
        wol_send=wol_send, boot_dir=boot_dir, extra_cmdline=extra_cmdline,
        dhcp_hooks=dhcp_hooks, health_hooks=health_hooks,
        storage_hooks=storage_hooks,
        storage_check_interval=storage_check_interval,
        netcfg_hooks=netcfg_hooks,
        known_macs_hooks=known_macs_hooks,
        repo_dir=repo_dir, update_hooks=update_hooks,
        room_clock_interval=room_clock_interval,
        retry_chunk_failures=retry_chunk_failures,
        heartbeat_interval=heartbeat_interval,
        housekeeping_first=housekeeping_first, housekeeping_every=housekeeping_every,
        console_tls=console_tls, deploy=deploy, host_hooks=host_hooks, usb_hooks=usb_hooks,
        vmupdate=engine, vm_host=host,
        auto_reboot_hook=auto_reboot_hook or auto_reboot.default_reboot,
        auto_reboot_interval=auto_reboot_interval,
        auto_reboot_last=auto_reboot_last,
        grub_password_hash=grub_hash,
        grub_password_file=grub_password_file,
        boot_port=boot_port,
    )


def _grub_lock(conn, password_file, deploy, upgrade_hold: str | None = None) -> str:
    """#2437: הסיסמה של עורך ה-GRUB — נוצרת אם חסרה — וה-hash שלה.

    כשל אינו עוצר את השרת: התפריטים ננעלים בלי סיסמה (איש אינו עורך), והסיבה
    ביומן. אותו hash עובר ל-`DeployContext`, כדי שה-bootstrap שהקונסולה כותבת
    בהדלקת DHCP יהיה נעול באותה סיסמה.

    #3871: הפורט שב-bootstrap הולך אחרי פורט הסוכן של העלייה הזו (`refresh_grub_cfg`), חוץ מבשדרוג שסקריפט
    של לפני 77xx מריץ (`upgrade_hold`): שם הקובץ נשאר על הפורט שלו, כי התג הקודם עומד לחזור."""
    if password_file is None:
        return ""
    password_hash, created, error = grub_password.ensure(Path(password_file))
    if error:
        journal(conn, "grub_password_failed",
                f"סיסמת עורך ה-GRUB לא נקראה — התפריטים נעולים בלי סיסמה: {error}")
    elif created:
        journal(conn, "grub_password_created",
                f"נוצרה סיסמה לעורך ה-GRUB של התחנות ב-{password_file} (\u200f0600, \u200f#2437)")
    if deploy is not None:
        deploy.grub_password_hash = password_hash
        # #3486: הפורט ש-GRUB פונה אליו הוא מה שהשרת הזה מאזין עליו עכשיו
        # (פורט ה-/boot אם יש), ולא מה שהקובץ נשא בהרצה הקודמת.
        problem = deploy_net.refresh_grub_cfg(deploy.tftp_root, password_hash,
                                              agent_port=None if upgrade_hold else deploy.grub_port)
        if problem:
            journal(conn, "grub_cfg_lock_failed", f"ה-bootstrap על ה-TFTP לא ננעל: {problem}")
    return password_hash


def _multicast_addresses(ctx, session_id: str) -> list[str | None]:
    """Current DHCP leases, or observed hello addresses without a lease source.

    A configured lease source that cannot verify a member stays unknown; an
    old hello address must not hide missing/unreadable DHCP evidence.
    """
    rows = ctx.conn.execute(
        "SELECT m.mac, d.ip FROM session_members m"
        " LEFT JOIN net_devices d ON d.mac = m.mac WHERE m.session_id = ?"
        " AND m.state NOT IN ('done', 'failed', 'partial', 'lost')", (session_id,)).fetchall()
    if ctx.leases is None:
        return [row["ip"] or None for row in rows]
    addresses = []
    for row in rows:
        lease = ctx.leases.lookup(row["mac"])
        addresses.append(lease.ip if lease.read else None)
    return addresses


def _rewrite_stale_firewall(ctx, conn, known_macs_hooks, upgrade_hold: str | None = None) -> None:
    """#3224: שדרוג שומר את `/etc/nftables.conf` הישן -- בלי הקבוצה `known_macs`
    (#1079/#2485), ופורטי השידור נשארים פתוחים לכל מחשב. כאן, בעליית השרת שאחרי
    השדרוג, הכללים נכתבים מחדש בדיוק כמו בשינוי שירותי כרטיס מהקונסולה (אותו
    `firewall` של `NicServices`: `nft -c` לפני הטעינה, והחזרה לקודם בכישלון, #1121).

    רק כשהקובץ ישן (`known_macs_hooks["firewall_stale"]`): עלייה רגילה אינה נוגעת
    בחומת האש. כשל נכתב ליומן בשמו, והשדרוג עצמו מאמת את הקבוצה ונכשל בגלוי
    (`tools/server-upgrade.sh`, שלב `firewall`)."""
    stale = known_macs_hooks.get("firewall_stale")
    reason = stale() if stale is not None else None
    if reason is None:
        return
    if upgrade_hold:                                                      # #3871: the previous tag is about to come back
        journal(conn, "firewall_rewrite_held", f"{reason} — {upgrade_hold}")
        return
    step = ctx.nic_services.hooks.get("firewall")
    try:
        error = step(ctx.nic_services) if step is not None else "אין מנגנון אכיפה לחומת האש בתהליך הזה"
    except Exception as exc:                                              # noqa: BLE001
        error = str(exc) or type(exc).__name__
    if error:
        journal(conn, "firewall_rewrite_failed", f"{reason} — {error}")
    else:
        journal(conn, "firewall_rewritten", reason)


def _nic_services(ctx, interface, deploy, dhcp_hooks, sync_dnsmasq, nic_hooks,
                  netcfg_hooks=None, health_hooks=None, apply_timesync=False):
    """#705: `NicServices` עם הבסיס של היום (כרטיס הניהול מה-`DeployContext`,
    כרטיס ההפצה של השולח) ושני שלבי אכיפה שחיים כאן — dnsmasq וחומת האש.
    dnsmasq מחובר רק כשיש hooks מפורשים או `sync_dnsmasq` (main): ברירות
    המחדל האמיתיות כותבות ל-/etc ומפעילות שירות, ובדיקה אסור לה."""
    from server.net import nic_services
    from server.system import timesync

    hooks = dict(nic_hooks or {})
    # #113: אותה רשימת כרטיסים שהוזרקה לשאר הלשוניות — בדיקה לא קוראת את המכונה
    injected = next((h["interfaces"] for h in (dhcp_hooks, netcfg_hooks, health_hooks)
                     if h and "interfaces" in h), None)
    if "interfaces" not in hooks and injected is not None:
        hooks["interfaces"] = injected
    if (deploy is not None and "interfaces" not in (deploy.hooks or {})
            and injected is not None):
        deploy.hooks = {**(deploy.hooks or {}), "interfaces": injected}
    if "dnsmasq" not in hooks and (dhcp_hooks is not None or sync_dnsmasq):
        merged = {**console_dhcp.default_hooks(), **(dhcp_hooks or {})}

        def dnsmasq_step(_nic):
            # רשת הפצה שטרם הוגדרה (#1088): dnsmasq כבוי — אין מה לשער.
            if deploy is None or not deploy.state.configured:
                return None
            return console_dhcp.apply_dnsmasq(ctx, merged, deploy, "nic services", "")
        hooks["dnsmasq"] = dnsmasq_step
    if "firewall" not in hooks and deploy is not None:
        def firewall_step(nic):
            if deploy.primary_ip_error:      # #2160: לא פותחים 7700 לכל הכרטיס בשקט
                return deploy.primary_ip_error
            regenerate = (deploy.hooks or {}).get("firewall", deploy_net.regenerate_firewall)
            per = nic.firewall_services()
            proxy = deploy_net.firewall_proxy_interfaces(ctx.conn)
            fw_extra = {"proxy_interfaces": proxy} if proxy else {}
            # --sender-portbase: the multicast rule must follow the port the chunk engine really takes.
            # Only a non-default value is passed, so a production server calls the generator with its own defaults.
            port = getattr(getattr(ctx, "chunk", None), "port", None)
            portbase = None if port is None else port - chunksend.PORT_OFFSET
            if portbase is not None and portbase != chunkctx.DEFAULT_PORTBASE:
                fw_extra["sender_portbase"] = portbase
            if deploy.boot_port:      # #3486: כלל משלו למאזין ה-/boot
                fw_extra["boot_port"] = deploy.boot_port
            if per is None:      # חזרנו ל"היום" — הכללים לפי שני התפקידים
                if deploy.state.interface:
                    error = deploy_net.missing_nic(deploy.state.interface, nic.interfaces())
                    if error:
                        return error
                error = regenerate(deploy.repo_dir, deploy_if=deploy.state.interface,
                                   servers_if=deploy.servers_interface,
                                   primary_ip=deploy.primary_ip, **fw_extra)
            else:
                error = regenerate(deploy.repo_dir, deploy_if=None, servers_if=None,
                                   primary_ip=deploy.primary_ip, services=per, **fw_extra)
            if error == deploy_net.NO_FIREWALL:
                # #2440: שרת בלי חומת אש — שינוי השירותים אינו מוחזר בגללה, אבל
                # היומן אומר שאין כלל שנכתב (ומסך הבריאות: "לא נטענה").
                from .db import journal as journal_line   # `journal` מקומי בפונקציה הזו
                journal_line(ctx.conn, "firewall_not_installed", error)
                return None
            return error
        hooks["firewall"] = firewall_step
    if "timesync" not in hooks and apply_timesync:
        chrony_hooks = timesync.default_hooks()

        def timesync_step(nic):
            interfaces, effective = nic.state()
            present = {row["name"]: row for row in interfaces}
            networks = []
            for name, services in effective.items():
                if "ntp" not in services:
                    continue
                for cidr in present.get(name, {}).get("addresses") or []:
                    try:
                        networks.append(str(__import__("ipaddress").ip_interface(cidr).network))
                    except ValueError:
                        continue
            timesync.apply_server(networks, chrony_hooks)
            return None
        hooks["timesync"] = timesync_step
    base = nic_services.Baseline(
        console=deploy.servers_interface if deploy is not None else None,
        deploy=interface or (deploy.state.interface if deploy is not None else None))
    service = nic_services.NicServices(ctx.conn, base, hooks)
    if apply_timesync and hooks.get("timesync"):
        # startup default is explicit port 0. A server without chrony (or its
        # chrony.conf) still comes up: the failure is a named journal line,
        # not a server that never answers (enforce() catches the same way).
        try:
            hooks["timesync"](service)
        except Exception as exc:                              # noqa: BLE001
            from .db import journal
            # #3021: הטקסט הגולמי ליומן השרת; ליומן האירועים — משפט שלנו.
            log.warning("timesync apply on start failed: %s", exc or type(exc).__name__)
            journal(ctx.conn, "timesync_apply_failed",
                    "שרת NTP לפי כרטיס לא הוחל — הפרטים ביומן השרת")
    return service


#: #1266: הדגל שאינו מוגש לתחנות מ-PXE, גם כשהועבר ב-`--extra-cmdline`.
#: הסוכן כבר אינו מכיר אותו (#1303); ההסרה נשארת בשביל initramfs ישן.
STRIPPED_CMDLINE = "imagesrv.debug"


def _boot_asgi(rt: ServerRuntime):
    """אפליקציית ה-ASGI הגולמית של /boot, בנויה מ-runtime משותף.

    כל מה ש-GRUB נוגע בו — התפריט, הקרנל וה-initramfs — מוגש מכאן:
    ה-HTTP של GRUB מזהה Content-Length רק באותיות גדולות, ו-Starlette
    ממקטין כותרות. ההסבר המלא ב-boot/http.py (issue #12). extra_cmdline:
    תוספות מפעיל לשורת הקרנל דרך הגדרה — לא בעריכת קוד על השרת (#18).

    התצורה נבנית **בכל בקשה**, כי `imagesrv.monitor` אינו תוספת מפעיל
    אלא מתג בקונסולה (#690), שצריך לתפוס בלי להפעיל מחדש.
    `imagesrv.debug` (מעטפת הניפוי המקומית של הסוכן) **מוסר** מתוספות
    המפעיל תמיד: עד #1266 רק מתג ה-SSH בקונסולה הכניס אותו, והמתג יצא
    מהמוצר — אז הדגל אינו מוגש מ-PXE לעולם (`STRIPPED_CMDLINE`)."""
    conn = rt.conn
    iso_store = isos.IsoStore(rt.library.root)
    iso_handler = iso_serve.make_handler(
        armed=lambda mac: iso_boot.armed_iso(conn, mac),
        path_of=lambda iso_id: iso_store.path_of(iso_id),
        normalize_mac=normalize_mac,
        on_script=lambda mac, iso_id: journal(conn, "iso_boot_script", f"{iso_id} {mac}", machine=mac))
    resolve = make_resolver(
        conn, rt.library, rt.store, rt.server_base,
        identity_ok=lambda mac, client_ip: boot_identity_ok(rt.ctx, mac, client_ip),
        # #2498: שורת `unknown_mac` של התפריט — מרוסנת, כמו ב-hello (#2487).
        unknown_journal=lambda mac, client_ip, lease_matched: boot_journal_unknown(
            rt.ctx, mac, client_ip, lease_matched),
        iso_boot=lambda mac, answer: iso_boot.claim(     # #404: בקשת אתחול חד-פעמית מ-ISO
            conn, mac, answer, boot_dir=rt.boot_dir, boot_port=rt.boot_port or DEFAULT_BOOT_PORT,
            iso_ok=lambda i: iso_boot.iso_problem(iso_store, i),
            would_boot=lambda c: grub_decide(c).action == GRUB_ISO))

    async def boot_asgi(scope, receive, send):
        # #584: שביל הפירורים (#400) נרשם רק אם הבקשה התקבלה על וילן
        # ההפצה — אותה הכרעה בדיוק כמו הספירה של #536, ומאותו טעם:
        # ה-MAC שבשאילתה אינו זהות, ומחוץ לווילן אין ראיה שהפונה הוא
        # המכונה. פירור זר היה הופך "לא ידוע" ל"בדקנו, הגיע" (עיקרון 5)
        # ומאפס את `first_at` של שביל אמיתי. ההכרעה המודעת (#584): פירור
        # מחוץ לווילן **אינו נרשם**; המחיר המוצהר הוא שתחנת תרחיש-3 (#39)
        # שמאתחלת מחוץ לווילן מאבדת את שביל האבחון שלה. boot/ אינו מכיר
        # טופולוגיית רשת, ולכן ההחלטה יושבת כאן, בדיוק כמו ה-resolver.
        off_vlan = off_deploy_vlan(scope, rt.server_base)
        # #976: הבדיקה העצמית של השרת מסומנת, ומכובדת רק כשהפונה הוא
        # השרת עצמו (`self_probe`). היא מקבלת את התפריט האמיתי ואינה
        # רושמת דבר — לא `net_seen`, לא פירור ולא ספירת אתחול.
        probe = self_probe(scope)
        await create_boot_asgi(
            # #536: הסקופ של **הבקשה הזו** נכנס ל-resolver, שרק ממנו
            # אפשר לדעת על איזו מכתובות השרת היא התקבלה. הספירה של
            # `bootguard` תלויה בזה, ולכן ה-resolver נקשר כאן ולא פעם
            # אחת למעלה. `boot/` אינו מכיר טופולוגיית רשת ואינו צריך.
            resolve=lambda mac, ip: resolve(mac, ip, scope),
            config=GrubConfig(
                server_base=rt.server_base,
                # #32: נבדק בכל בקשה, ומאותה סיבה שהתצורה כולה נבנית
                # בכל בקשה — initramfs גרפי שנוסף או הוסר מתיקיית האתחול
                # תופס מיד, בלי הפעלה מחדש של השרת. הבדיקה זולה (stat
                # אחד), ובקשת אתחול היא ממילא אירוע נדיר לכל מכונה.
                gui_initrd_path=gui_initrd_path(rt.boot_dir),
                ca_initrd_path=ca_initrd_path(rt.boot_dir),   # #2966: stat per request, like the GUI one
                # #690: the monitor flag has one source of truth, the console
                # switch; #1266: imagesrv.debug is never served from PXE.
                extra_cmdline=monitor.station_cmdline(
                    tuple(p for p in rt.extra_cmdline
                          if not p.startswith(STRIPPED_CMDLINE)),
                    monitor.stations_enabled(conn)),
                # #2437: `e`/`c` נעולים בסיסמה; כל ערך `--unrestricted`.
                password_hash=rt.grub_password_hash,
                boot_port=rt.boot_port,   # #3486
            ),
            boot_dir=rt.boot_dir,
            iso=iso_handler,   # #404
            # #400: שביל הפירורים. מוזרק כמו ה-resolver — `boot/` אינו
            # מכיר DB, והשרת אינו מכיר את תחביר ה-GRUB. #584: מחוץ לווילן
            # ההפצה הרושם דוחה את הפירור בגלוי במקום לכתוב אותו.
            record=(_probe_decline if probe
                    else _off_vlan_decline if off_vlan
                    else lambda mac, step: _record_verified(rt, scope, mac, step)),
            # #2830: סמני `up=` נשמרים רק אחרי שהפירור עצמו נרשם (`record_step`), כלומר רק
            # אחרי שהזהות אומתה — פירור שנדחה (#584/#976/#2411) אינו משאיר גם סמנים.
            marks_record=lambda mac, marks: boot_marks.record(rt.conn, mac, marks),
        )(scope, receive, send)

    return boot_asgi


def _add_agent_routes(app: FastAPI, rt: ServerRuntime, *, gui_channel: bool = True,
                      boot: bool = True) -> None:
    """הצד שהסוכן (initramfs) והקושחה רואים: /api/v1 (hello/login/pulls/
    progress/disk-event/images), capture הסוכן, מסך התחנה, ומאזין ה-/boot.

    #824: `create_station_router` (`/api/v1/agent/{state,groups,sessions}`)
    הוא גם ה-API שהסוכן על המכונה צורך — guistate.sh/guibridge.sh/
    guiparent.sh/classround.sh קוראים אותו דרך `$SERVER`, שהוא פורט הסוכן.
    הנתיבים האלה מחזירים את מה ש-hello מחזיר ממילא למכונה (ראה ה-docstring
    של `station_state`), ואין ביניהם נתיב ניהול — הפעולה היחידה, פתיחת סבב,
    דורשת שם וסיסמה. ולכן הם חיים כאן ולא על הקונסולה (#703: הגבול הוא
    ה-socket). #1247: מסך התחנה בדפדפן והמאזין של הקיוסק הוסרו; הגואי הנייטיב
    הוא הצרכן היחיד."""
    app.include_router(create_agent_router(
        rt.ctx, rt.server_base, rt.data_dir,
        clock_status={**health_default_hooks(), **(rt.health_hooks or {})}["timesync_status"]))   # #1843
    @app.get("/api/v1/agent/boot-step")
    def agent_boot_step(request: Request, mac: str, s: str, up: str | None = None):
        from boot.http import record_step
        if not off_deploy_vlan(request.scope, rt.server_base):
            record_step(lambda m, step: _record_verified(rt, request.scope, m, step),
                        mac, s, request.client.host if request.client else None, raw_up=up,
                        marks_record=lambda m, marks: boot_marks.record(rt.conn, m, marks))
        return Response(status_code=204)

    app.include_router(create_agent_drivers_router(rt.ctx))   # #720
    app.include_router(create_write_backup_router(rt.ctx))   # #3268: the waiting-screen write check's copy
    app.include_router(brain_ask_api.create_agent_router(rt.ctx))   # #3654: the person at a machine's screen answers the brain's question
    app.include_router(create_cloner_round_router(rt.ctx))   # 16/10: a cloner opens a round on its own drawers
    app.include_router(create_agent_capture_router(rt.ctx))
    app.include_router(direct.create_direct_router(rt.ctx))   # #715
    # 17/09 (מדוד על השרת החי): הכניסה במסך מחשב הבנייה קיבלה 404 —
    # buildmenu.sh/roomflow.sh קוראים `$SERVER/api/console/{login,folders,
    # images,tasks/capture,room…}` על פורט הסוכן. אותה משפחה כמו #824:
    # allowlist מחשב הבנייה (בלי שום נתיב ניהול); `create_station_router` כלול בו.
    # #1576: מה שנכנס כאן הוא ערוץ הגואי של מחשב הבנייה -- השרת מסמן, לא הגוף.
    app.include_router(create_kiosk_router(rt.ctx, room_wake=_kiosk_room_wake(rt),
                                           version=_server_version(rt)),
                       dependencies=[Depends(mark_build_gui)] if gui_channel else [])
    # #3486: בייצור ה-/boot יושב במאזין משלו (`create_boot_app`), לא באפליקציית הסוכן.
    # `boot=True` רק במעטפת המשולבת של הבדיקות (`create_app`).
    if boot:
        app.mount("/boot", _boot_asgi(rt))


def _server_version(rt: ServerRuntime):
    """#1252: תג ה-git של השרת לכותרת הגואי (`/agent/state`) — אותו מקור
    כמו `/me.version` (#915) ואותה ברירת מחדל לתיקיית העץ (#748)."""
    repo_dir = rt.repo_dir or REPO_ROOT
    hooks = {**default_update_hooks(), **(rt.update_hooks or {})}
    return lambda: current_version(hooks, repo_dir)


def _kiosk_room_wake(rt: ServerRuntime):
    """שליחת ה-WoL של חדר השיכפולים — אותה פונקציה בקונסולה ובסוכן.
    `only` (נדב 17/10) — רק מחשבי השיכפול שנבחרו, כל אחד לפי ה-MAC שלו (הם כבר
    אומתו כמחשבי שיכפול רשומים, בכל קבוצת שיכפול); None = כל החדר."""
    conn = rt.conn
    kw = {"send": rt.wol_send} if rt.wol_send else {}

    def wake(only=None):
        if only is None:
            return wol.wake_group(conn, CLONERS_GROUP, **kw)
        each = [wol.wake_machine(conn, mac, **kw) for mac in sorted(only)]
        return wol.WakeResult(sum(int(r) for r in each), [m for r in each for m in r.failed],
                              [x for r in each for x in r.reasons])
    return wake


def _add_console_routes(app: FastAPI, rt: ServerRuntime) -> None:
    """הצד של הקונסולה/הניהול: נתיבי הניהול שהקונסולה צורכת (כולל room,
    שהוא גם מסך ניהול). ה-API `/api/v1/agent/*` חי על הסוכן (#824)."""
    ctx = rt.ctx
    health_hooks = dict(rt.health_hooks or {})
    # #2454: שורת "סיסמת GRUB" — צהובה עד "שמרתי"; אין קובץ (בדיקות, פיתוח) = אין שורה.
    health_hooks.setdefault("grub_password", lambda: grub_reminder(ctx.conn, rt.grub_password_file))
    # #2452: ואם ה-GRUB של השרת עצמו נעול — אותו תנאי: בלי קובץ סיסמה (בדיקות, פיתוח) אין GRUB של השרת ואין שורה.
    if rt.grub_password_file is not None:
        health_hooks.setdefault("grub_server_lock", grub_lock_state.lock_status)
    # #748: תיקיית העץ נופלת לתיקיית הקוד עצמה כשאין ``--repo-dir``
    # מפורש (בדיקות/הרצה ישירה) — ראו ``main.py``.
    repo_dir = rt.repo_dir or REPO_ROOT
    # #915/#1297: הגרסה שמוצגת בקונסולה נקראת מאותו מקור כמו כפתור
    # "עדכן". ההכרעה נשמרת לפי HEAD, ולכן בקשות /me אינן מריצות שוב את
    # המאמת; checkout מחליף את מפתח המטמון.
    update_hooks = {**default_update_hooks(), **(rt.update_hooks or {})}
    # #1297: warm the per-HEAD cache at application startup.  Requests reuse
    # it; a checkout changes HEAD and therefore computes a fresh value.
    started_with = display_version(update_hooks, repo_dir)
    # #1546: `/health/live` היא הראיה של server-upgrade.sh ש"החדש רץ" — ולכן
    # היא הגרסה שהתהליך **טען**, לא מה שעל הדיסק עכשיו (שרת חיפה, 17/10: העץ
    # על v0.75.0, תהליך של v0.74.2, ו-live אמר v0.75.0). הקריאה בעלייה היא
    # זו שכבר חיממה את המטמון למעלה — לא קריאה שנייה ל-`describe`: גרסה
    # ש"לא זמינה" נשמרת במטמון הזה פעם אחת, ו-`/agent/state` (#1252) חולק
    # אותו. קריאה שנכשלה בעלייה אינה ננעלת — `read_version` רץ שוב בבקשה
    # עד שהיא מצליחה (וכך גם הקטגוריה של `version_error`), ואז היא ננעלת.
    live_version = [VersionRead(started_with.version, None, None)
                    if started_with.version else None]

    def running_version():
        if live_version[0] is None:
            read = read_version(update_hooks, repo_dir)
            if read.version is None:
                return read
            live_version[0] = read
        return live_version[0]
    # #1073: למשתמש הפצה אין קונסולה — `deploy` מקבל 403 על **כל** נתיב
    # ניהול, גם עם עוגייה שפורט הסוכן הנפיק (אותו סוד). ה-dependency נוסף
    # כאן, בהרכבה, ולא בתוך הראוטרים: `kiosk.py` בונה מהם עותקים משלו
    # לפורט הסוכן, ושם deploy מותר — מחשב הבנייה נכנס משם.
    # HTTP בלבד (`Request`): ה-WebSocket של המוניטור סוגר deploy ב-4403
    # **אחרי** accept (#904) כדי שהסיבה תגיע לדפדפן, ולכן נשאר מחוץ לזה.
    no_deploy = [Depends(auth.console_only(ctx.conn))]

    def include(router) -> None:
        app.include_router(router, dependencies=no_deploy)

    # #968: uptime מאותו מנגנון הזרקה של מסך הבריאות (health_hooks);
    # deploy_ip מ-server_base — null כשרשת ההפצה טרם הוגדרה (#1088), כי
    # אז server_base הוא 127.0.0.1 ולא כתובת שתחנה רואה.
    _health = {**health_default_hooks(), **(rt.health_hooks or {})}
    uptime_hook = _health["uptime"]
    include(create_console_router(
        ctx, rt.known_macs_hooks,
        version=lambda: display_version(update_hooks, repo_dir),
        tls=rt.console_tls,
        uptime=uptime_hook,
        clock_status=_health["timesync_status"],   # #1814: הודעת MFA על שעון סוטה
        deploy_ip=lambda: deploy_net.deploy_ip(
            rt.server_base, rt.deploy.state if rt.deploy else None)))
    include(create_storage_router(ctx, rt.data_dir))   # #727/#740
    include(create_storage_locations_router(
        ctx, rt.storage_hooks, rt.data_dir, rt.server_base,   # #1066
        boot_trees=tuple(str(t) for t in (
            rt.boot_dir, rt.deploy.tftp_root if rt.deploy else None) if t)))   # #2462
    include(create_backup_target_router(ctx, rt.storage_hooks, rt.data_dir))   # #1956
    include(create_library_router(ctx))
    include(create_iso_router(ctx, rt.boot_dir, rt.boot_port or DEFAULT_BOOT_PORT))   # #404: לשונית ISO -- העלאה, רשימה, מחיקה, אתחול חד-פעמי
    include(create_console_data_router(ctx))   # #1882-#1889: מה שנאסף על מכונה
    include(create_drivers_router(ctx))   # #720
    include(create_tools_router(ctx, rt.data_dir))   # #649: ארגז הכלים — קטלוג + בחירה
    include(create_usb_router(ctx, rt.data_dir))   # #1914: הדיסק-און-קי לשיכפול — הורדה למנהל
    include(create_usb_stick_router(
        ctx, rt.usb_hooks, version=lambda: display_version(update_hooks, repo_dir).version or ""))   # #1920: הדיסק-און-קי בשרת
    include(create_net_router(ctx))
    # #1013: מתג ה-TFTP בדף הפורטים מחיל את אותם קובצי dnsmasq, דרך אותם
    # hooks, כמו לשונית ה-DHCP — מקום אחד שכותב את הקובץ.
    dhcp_hooks = {**console_dhcp.default_hooks(), **(rt.dhcp_hooks or {})}
    dhcp_router = create_dhcp_router(ctx, dhcp_hooks, deploy=rt.deploy)
    include(dhcp_router)
    include(create_netcfg_router(ctx, rt.netcfg_dir, rt.netcfg_hooks,
                                 dhcp_steps=dhcp_router.dhcp_steps))   # #1263
    include(create_nic_services_router(ctx))   # #705
    include(brain_ask_api.create_console_router(ctx))   # #3654: the brain's questions to the user, and the answer
    include(brain_shadowgate.create_console_router(ctx))   # #3563: per rule, samples/agreement/state; read-only
    # #3064 (K12, K13): המוח מסביר את כוח העיבוד ואת השירותים שהסבב צריך -- שורות בבריאות, וכפתור "להדליק" לרשימה סגורה.
    # מדליק רק main.py (`brain_host`), כמו `known_macs_hooks`: בלעדיו בדיקות לא קוראות systemctl ו-ss ולא נוגעות ב-dnsmasq.
    if health_hooks.get("brain_host"):
        _full = {**health_default_hooks(), **health_hooks}
        _listeners = _full.get("port_listeners")
        _svc = {"ss": _full["ss"], "ss_tcp": _full["ss_tcp"],
                "unit": _full.get("brain_unit", brain_services.default_unit),
                "dhcp_on": lambda: any(f["enabled"] or f["proxy"] for f in health_dhcp_flags(ctx)),
                "http_port": lambda: (_listeners.spec("http_boot")["port"]
                                      if _listeners is not None and "http_boot" in _listeners.ids() else None)}
        read_services = lambda: brain_services.read(_svc)       # noqa: E731
        brain_services.attach(ctx.conn, read_services)
        health_hooks["brain_cpu"] = lambda: health_check("brain_cpu", "כוח העיבוד של השרת (המוח)",
                                                         *brain_cpucap.summary(ctx.conn))
        health_hooks["brain_services"] = lambda: brain_services.health_check(read_services(), brain_services.busy_reason(ctx))
        include(brain_services.create_router(ctx, read_services, {
            "tftp": lambda user_id: console_dhcp.apply_dnsmasq(ctx, dhcp_hooks, rt.deploy, "tftp on", user_id),
            "http_boot": brain_services.listener_apply(_listeners, "http_boot")},
            busy=lambda: brain_services.busy_reason(ctx)))
    include(create_health_router(
        ctx, rt.server_base, health_hooks,
        dnsmasq_apply=lambda what, user_id: console_dhcp.apply_dnsmasq(
            ctx, dhcp_hooks, rt.deploy, what, user_id),
        version=running_version))   # #1159, #1546
    include(create_update_router(
        ctx, repo_dir, rt.server_base, rt.update_hooks,
        public_url=PUBLIC_UPDATE_URL,
        vm_warning=rt.vm_host.warning if rt.vm_host else None,   # #1372
        busy_source=rt))   # #1891
    include(create_hostcfg_router(ctx, rt.data_dir, rt.console_tls, rt.host_hooks,
                                  busy_source=rt))   # #153, #1891
    include(create_server_power_router(
        ctx, (rt.host_hooks or {}).get("power"), busy_source=rt))   # #2843
    include(create_timezone_router(ctx, rt.host_hooks))   # #1447
    include(create_timesync_router(ctx, rt.host_hooks))   # #1773
    include(create_ups_router(ctx, (rt.host_hooks or {}).get("ups")))   # #1973
    include(create_email_router(ctx))   # #1751
    include(create_model_share_router(ctx))   # #2057
    include(create_grub_password_router(ctx, rt.grub_password_file))   # #2450
    # #690: admin RFB proxy + settings — ה-HTTP שלו admin_only ממילא.
    app.include_router(create_monitor_router(ctx))
    # #1334: ה-HTTP דרך include (console_only: deploy מקבל את הסירוב של #1073),
    # וה-WebSocket — כמו המוניטור — מחוץ לו, וסוגר בעצמו כל מי שאינו admin.
    if rt.vmupdate is not None:
        include(create_vmupdate_router(ctx, rt.vmupdate))
        app.include_router(create_vmupdate_viewer_router(ctx, rt.vmupdate))
    include(image_versions.create_versions_router(ctx))   # #1334: גרסאות + ברירת מחדל
    include(create_console_capture_router(ctx))
    include(create_room_router(ctx, wake=_kiosk_room_wake(rt)))
    # #3066: מצב שלט -- לא דרך `include` (`no_deploy` חוסם deploy); שער המתג והתפקיד יושב בראוטר עצמו.
    app.include_router(remote_api.create_remote_router(ctx, wake=_kiosk_room_wake(rt)))
    # #984: מכונה בודדת / grp_BUILD — אותו שולח מוזרק כמו בחדר.
    include(create_wake_router(ctx, rt.wol_send))
    # #980: כיבוי החדר + היסטוריית סבבים — קונסולה בלבד, לא בסוכן.
    include(create_room_console_router(ctx))
    # #4041: index/monitor עם ?v= = גרסת המוצר; לפני ה-mount כדי שיגיעו קודם.
    app.include_router(create_static_pages_router(lambda: running_version().version, conn=ctx.conn))
    app.mount("/console", StaticFiles(directory=STATIC_DIR, html=True), name="console")
    app.add_middleware(ConsoleNoStaleCache)
    # #2757: חידוש עוגיית הקונסולה בשימוש פעיל -- רק כאן, כי רק כאן ה-middleware שמוסר
    # את העוגייה החדשה. פורט הסוכן אינו מחדש.
    app.add_middleware(session_renewal.SessionRenewal, conn=ctx.conn, tls=rt.console_tls)

    @app.get("/")
    def root() -> RedirectResponse:
        return RedirectResponse("/console/")


def create_agent_app(rt: ServerRuntime) -> FastAPI:
    """האפליקציה שהסוכן והקושחה מדברים איתה (:7712 בייצור)."""
    app = FastAPI(title="ImageSrv agent", docs_url=None, redoc_url=None)
    setattr(app.state, auth.KIOSK_APP_FLAG, True)   # #1340
    app.state.ctx = rt.ctx
    app.state.runtime = rt
    app.state.data_dir = rt.data_dir
    _add_agent_routes(app, rt, boot=False)   # #3486: /boot במאזין משלו (create_boot_app)
    # #2410: תקרת גוף לכל נתיבי הכתיבה בפורט הסוכן, חוץ מהעלאת נתוני האימג'.
    app.add_middleware(agent_body.BodyCap)
    accesslog.install(app)   # #3184: שורות הגישה -- חריגים בלבד
    # הכרעת נדב 14/11 (#1079/#2485): ברשת ההפצה רק מחשב רשום מגיע לשירותי השיכפול.
    # נוסף אחרון = עוטף ראשון: הסירוב קודם גם לקריאת הגוף.
    app.add_middleware(deploy_gate.RegisteredOnly, ctx=rt.ctx, server_base=rt.server_base)
    return app


def create_boot_app(rt: ServerRuntime) -> FastAPI:
    """#3486: מאזין ה-/boot של GRUB והקושחה (``--boot-port``) -- `/boot/*` ושום דבר
    אחר: אין hello, אין API ואין תמונות. כל נתיב אחר מחזיר 404.

    זה השירות היחיד שפתוח למחשב לא רשום (פורט הסוכן סגור לו חוץ מ-hello, `deploy_gate`), ולכן אין כאן
    שער זהות: התפריט עצמו מכריע לפי המכונה (`boot_identity_ok`, "לא רשום" ברשת
    ההפצה בלבד). אותו runtime ואותה אפליקציית ASGI גולמית (`_boot_asgi`)
    -- רק מאזין אחר."""
    app = FastAPI(title="ImageSrv boot", docs_url=None, redoc_url=None)
    app.state.ctx = rt.ctx
    app.state.runtime = rt
    app.state.data_dir = rt.data_dir
    app.mount("/boot", _boot_asgi(rt))
    accesslog.install(app)
    return app


def create_console_app(rt: ServerRuntime) -> FastAPI:
    """אפליקציית הקונסולה/הניהול (:443 בייצור)."""
    app = FastAPI(title="ImageSrv console", docs_url=None, redoc_url=None)
    setattr(app.state, auth.CONSOLE_APP_FLAG, True)   # #1340
    app.state.ctx = rt.ctx
    app.state.runtime = rt
    app.state.data_dir = rt.data_dir
    _add_console_routes(app, rt)
    # #1633: X-Frame-Options + Fetch Metadata + סוג גוף — על 443 בלבד. לא
    # ב-`_add_console_routes`: במעטפת המשולבת (`create_app`) יושבים גם נתיבי
    # הסוכן והקיוסק, ושם הלקוח הוא sh/curl ולא דפדפן.
    app.add_middleware(ConsoleFetchGuard)
    # #456: שעון-הרקע של החדר יושב על הקונסולה — היא האפליקציה שרצה תמיד
    # בייצור, והחדר הוא ממילא מסך ניהול. אפליקציה **אחת** בכל תהליך.
    _install_room_clock(app, rt)
    accesslog.install(app)   # #3184
    return app


def create_alive_app(rt: ServerRuntime, fingerprint: str) -> FastAPI:
    """#1310: המאזין "אתה שם?" של הראשי על 7700 — אפליקציה **נפרדת**, בלי
    אף ראוטר של הקונסולה או הסוכן. השם הוא השם שהקונסולה מציגה בראש העץ,
    והגרסה מאותו מקור כמו `/me` (`_server_version`)."""
    from server.net import ports
    from server.interserver import primary_alive
    return primary_alive.create_alive_app(
        name=lambda: ports.server_name(rt.conn), version=_server_version(rt),
        fingerprint=fingerprint)


def create_app(
    data_dir: str | Path,
    images_root: str | Path,
    server_base: str,
    **kwargs,
) -> FastAPI:
    """מעטפת דקה: runtime אחד + שני צדי הראוטרים על אפליקציה אחת.

    זו ההתנהגות הישנה בדיוק (הכול על פורט אחד), והיא נשמרת בשביל בדיקות
    היחידה וה-TestClient שמדברים עם שני הצדדים דרך לקוח אחד. הייצור
    (`main.py`) מריץ את `create_agent_app`/`create_console_app` על שני
    פורטים; הפיצול עצמו נבדק ב-`tests/test_app_split.py`.

    הפרמטרים הם של `create_runtime` (ראה שם); מועברים דרך `**kwargs`
    כדי שמקור אמת אחד יגדיר אותם."""
    rt = create_runtime(data_dir, images_root, server_base, **kwargs)
    app = FastAPI(title="ImageSrv", docs_url=None, redoc_url=None)
    app.state.ctx = rt.ctx
    app.state.runtime = rt
    app.state.data_dir = rt.data_dir
    # allowlist הסוכן לפני הקונסולה: שניהם מגדירים POST /api/console/login,
    # והראשון מנצח. בבדיקות המשולבות (#1073) deploy נכנס דרך הסוכן (allowlist)
    # ומסורב על נתיבי ניהול (`console_only`). MFA והחלפה כפויה (#1085)
    # נבדקים על `create_console_app`, לא כאן — בייצור הם על שני פורטים.
    # #1576: בלי סימון ערוץ הגואי -- כאן נתיבי הקיוסק מאפילים על אותם נתיבי
    # קונסולה, וכל קליטה "מהקונסולה" בבדיקות הייתה מסומנת build_gui. הסימון
    # נבדק על הפיצול האמיתי (`create_agent_app` + `create_console_app`).
    _add_agent_routes(app, rt, gui_channel=False)
    _add_console_routes(app, rt)
    # #824: נתיבי התחנה (`create_station_router`) מגיעים מ-`_add_agent_routes`
    # — לא נוספים כאן בנפרד. תוספת מפורשת למעטפת בלבד היא בדיוק מה שהסתיר
    # את ה-404 של הסוכן בייצור אחרי #738.
    # #456: המעטפת המשולבת (בדיקות/e2e) מריצה גם את שעון-הרקע של החדר,
    # כדי שההתנהגות תהיה זהה לייצור. אפליקציה אחת → שעון אחד.
    _install_room_clock(app, rt)
    accesslog.install(app)   # #3184
    return app
