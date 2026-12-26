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

import logging
import threading
from pathlib import Path

from fastapi import FastAPI


from server.console import auth
from . import auto_reboot
from server.agent import hello_eta, registry   # hello_eta: #2684
from server.net import deploy_net, dhcp
from server.system import timezone, timesync   # #1447, #1773
from server.system import dnsmasq_dropin as dnsmasq_dropin_mod   # #2174
from server.agent.api import ServerContext
from server.agent import body as agent_body   # #2410
from server.agent import deploy_gate   # נדב 14/11: רק רשומים ברשת ההפצה
from server.console.fetch_guard import ConsoleFetchGuard   # #1633
from server.console.tls import ConsoleTLS
from server.storage import locations as storage_locations
from server.interserver import storage_heartbeat
from server.system import housekeeping   # #1737
from server.system import accesslog   # #3184
from .db import journal
from server.net import wol
from server.rounds import direct
from server.rounds import indexprep   # #3137: a chunk wave waits for its image's index
from server.brain import ceilings as brain_ceilings   # #3817 (F2): the index ceiling is a brain row, in shadow
from server.brain import image_memory as brain_image_memory   # #3185: what the brain keeps of deleted images and of the time to prepare one
from server.library.drivers import DriverLibrary
from server.library.capture import start_verification
from server.console import dhcp as console_dhcp
from server.console.netcfg import drain_crumbs
from .db import connect
from server.system.health import default_hooks as health_default_hooks
from server.library.images import ImageLibrary
from server.agent import readbackhash
from server.rounds.sessions import CLASS_ROUND_V2, SessionStore
from server.console.users import ADMIN_PASSWORD_REQUIRED, AdminPasswordRequired, ensure_admin, has_admin
from server.interserver import storage_nodes
from server.vm.vmhost import VmHost
from server.vm.vmupdate import VmUpdate
from server.library import image_versions
from server.rounds.reconcile import reconcile_on_start
from server.library.work_areas import sweep as sweep_work_areas

log = logging.getLogger("imagesrv.app")

from server.paths import REPO_ROOT

# #3003/#2594: the pieces that moved out, kept importable from here. `create_runtime` and the four
# `create_*_app` stay in this file because a hundred tests patch them by name.
from server.runtime import ROOM_CLOCK_SECONDS, ServerRuntime   # noqa: F401
from server.app_clocks import (_install_room_clock, _library_roots, _room_clock, _brain_budget_clock,   # noqa: F401
                               _server_senses_clock, _storage_heartbeat)
from server.app_net import _grub_lock, _multicast_addresses, _nic_services, _rewrite_stale_firewall
from server.app_http import ConsoleNoStaleCache, _kiosk_room_wake, _server_version   # noqa: F401
from server.app_console import _add_console_routes   # #3003 slice 2: the console routes, kept importable from here
# #3003 slice 3: the boot side (the recorders of a boot step, the raw /boot ASGI app) and the agent routes, kept importable from here
from server.app_boot import (STRIPPED_CMDLINE, _UKI_FAIL_EVERY_S, _UKI_FAILED_MAX, _boot_asgi, _journal_uki_failed,   # noqa: F401
                             _off_vlan_decline, _probe_decline, _record_verified, _uki_failed_at, _uki_failed_decline)
from server.app_agent import _add_agent_routes
# #3003 slice 4: the three small helpers of `create_runtime`, kept importable from here
from server.runtime_helpers import _backfill_used_bytes, _fail_wave_too, _readback_reporter
from server.runtime_wave import RuntimeWave   # #3003 slice 5: the wave section of `create_runtime`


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
    # #2817: סיסמת המנהל הראשון. אין עוד admin/admin: על DB בלי מנהל נוצר `admin`
    # רק בסיסמה הזו. `require_admin=True` (main) עוצר בקול כשאין מנהל וגם אין סיסמה;
    # בלעדיו (בדיקות) לא נוצר שום משתמש ברירת מחדל.
    admin_password: str | None = None,
    require_admin: bool = False,
) -> ServerRuntime:
    """בונה את המצב המשותף פעם אחת ומריץ את האתחול החד-פעמי.

    כל מה שהיה בראש `create_app` עד בניית ה-ctx יושב כאן עכשיו: פתיחת
    ה-DB, ה-sweep, ה-drain, יצירת המנהל. שתי האפליקציות נבנות ממנו."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    conn = connect(data_dir / "imagesrv.db")
    if require_admin and not admin_password and not has_admin(conn):
        conn.close()
        raise AdminPasswordRequired(ADMIN_PASSWORD_REQUIRED)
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
    # #3003 slice 5: the wave section -- the engine, the brain around it and the closures they shared -- is the
    # fields of one `RuntimeWave` (server/runtime_wave.py), built here, where it always was.
    wave = RuntimeWave(conn, library, data_dir, server_base, interface=interface, link_speed=link_speed,
                       identity_hooks=identity_hooks, sender_runner=sender_runner, sender_simulate=sender_simulate,
                       sender_portbase=sender_portbase, sender_max_wait=sender_max_wait,
                       sender_start_timeout=sender_start_timeout)
    chunk, live, route_tracker, chunk_wave = wave.chunk, wave.live, wave.route_tracker, wave.chunk_wave
    served_bytes, net_budget, wave_senses = wave.served_bytes, wave.net_budget, wave.wave_senses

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
    wave.store = store      # #3003 slice 5: the engine's callbacks reach the store through the wave, as the closures did
    # #3137: a wave does not leave before the index its engine checks is beside every file -- derived now,
    # while the cloners boot.
    def on_index_event(event: str, detail: str, wave_id: str) -> None:
        journal(conn, event, detail, round_id=None if wave_id.startswith(indexprep.PULL_KEY) else wave_id)   # #3231: a pull's key is no session

    def _remember_prep(image_id: str, seconds: float, size: int) -> None:   # IndexPrep wants None; remember_prep answers bool
        brain_image_memory.remember_prep(conn, image_id, seconds, size)

    prep = indexprep.IndexPrep(library, on_event=on_index_event,
        on_ceiling=lambda wave_id, image_id, size, ceiling: brain_ceilings.prep_shadow(
            conn, wave_id, image_id, size, ceiling, base_s=indexprep.CEILING_BASE_S,
            floor_bps=indexprep.CEILING_FLOOR_BPS),   # #3817 (F2): the ceiling is a brain row, in shadow
        on_prepared=_remember_prep)   # #3185 §7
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
                        route=route_tracker, senses=wave_senses,
                        hello_fw=(known_macs_hooks or {}).get("hello_fw"))      # #2220: None = בדיקות, לא נוגעים ב-nft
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

    # #2817: מנהל נוצר רק בסיסמה שנבחרה (אין admin/admin). אם כבר יש מנהל — לא נוגעים.
    if admin_password:
        ensure_admin(conn, admin_password)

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
        for said in known_macs_hooks["shadowed"](registry.all_macs(conn)) if "shadowed" in known_macs_hooks else []:   # #5597
            journal(conn, "known_macs_address_hidden", said)
        # הכרעת נדב 14/11 (#1079/#2485): המחשבים הרשומים בחומת האש של כרטיס ההפצה.
        if "firewall" in known_macs_hooks:
            _rewrite_stale_firewall(ctx, conn, known_macs_hooks, upgrade_hold)      # #3224 -- לפני הטעינה
            fw_error = known_macs_hooks["firewall"](registry.all_macs(conn))
            if fw_error:
                journal(conn, "known_macs_firewall_failed", fw_error)
        # #2220 (נדב 01/12): מחשבי הבנייה לחומת האש -- קבוצה משלהם, כי `known_macs` אינה מבחינה בתפקיד.
        if "build_firewall" in known_macs_hooks:
            build_error = known_macs_hooks["build_firewall"](conn)
            if build_error:
                journal(conn, "build_macs_firewall_failed", build_error)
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
        retry_chunk_failures=wave.retry_chunk_failures, wave=wave,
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
