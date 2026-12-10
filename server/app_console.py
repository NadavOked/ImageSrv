"""#3003/#2594 (slice 2): the console side's routes, moved out of `server/app.py` as they were -- no change of behaviour.

`_add_console_routes(app, rt)` mounts the management routes the console uses (`/api/v1/*`, the room, the update, the health page)
on the console app. It is still importable from `server.app`, which calls it from `create_console_app` and `create_app`.
`tests/test_storage_params_2468.py` patches `create_storage_locations_router` here, where it is looked up.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from server.console import auth, session_renewal
from server.brain import shadowgate as brain_shadowgate   # #3563: measurement for shadow -> enforce; moves nothing
from server.brain import stage as brain_stage   # #3563: the stage of every rule, read-only
from server.brain import ask_api as brain_ask_api   # #3654 (K14): the brain's one channel to the user -- expiry runs on the room clock; its console and machine answers
from server.net import deploy_net
from server.console.api import create_console_router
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
from server.console.community_models import create_community_models_router   # #2057
from server.console.grubpw import create_grub_password_router, reminder as grub_reminder   # #2450, #2454
from server.console.storage import create_storage_router
from server.console.backup_target import create_backup_target_router
from server.console.storage_locations import create_storage_locations_router
from server.system import grub_lock_state   # #2452
from server.brain import cpucap as brain_cpucap, services as brain_services   # #3064 (K12, K13): the server's CPU and the services a round needs, explained
from server.console.library import create_library_router
from server.console.isos import create_iso_router
from server.core.ports import BOOT as DEFAULT_BOOT_PORT
from server.console.drivers import create_drivers_router   # #720
from server.console.tools import create_tools_router   # #649 שלב 1
from server.console.usb import create_usb_router   # #1914: the clone stick download
from server.console.usb_stick import create_usb_stick_router   # #1920: the stick plugged into the server
from server.library.capture import create_console_capture_router
from server.console.net import create_net_router
from server.net.nic_services import create_nic_services_router
from server.console import dhcp as console_dhcp
from server.console.dhcp import create_dhcp_router
from server.console.netcfg import create_netcfg_router
from server.system.health import create_health_router, _dhcp_flags as health_dhcp_flags
from server.system.health_rows import check as health_check
from server.system.health import default_hooks as health_default_hooks
from server.restart_blocker import restart_blocker
from server.update import PUBLIC_UPDATE_URL, create_update_router, display_version, default_hooks as default_update_hooks, read_version, VersionRead
from server.rounds import room_console, suggest
from server.rounds.room import create_room_router
from server.rounds.room_console import create_room_console_router
from server.console.wake_api import create_wake_router
from server.console.boot_entries_api import create_boot_entries_router   # #2231
from server.console.monitor import create_monitor_router
from server.vm.vmupdate_api import create_vmupdate_router, create_vmupdate_viewer_router
from server.library import image_versions
from server.paths import REPO_ROOT, STATIC_DIR
from server.runtime import ServerRuntime   # noqa: F401
from server.app_http import ConsoleNoStaleCache, _kiosk_room_wake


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
        ctx, rt.usb_hooks, version=lambda: display_version(update_hooks, repo_dir).version or "",
        data_dir=rt.data_dir))   # #1920: הדיסק-און-קי בשרת; #2219: התוכנה שהשרת כותב אליו (usb/slot)
    include(create_net_router(ctx))
    # #1013: מתג ה-TFTP בדף הפורטים מחיל את אותם קובצי dnsmasq, דרך אותם
    # hooks, כמו לשונית ה-DHCP — מקום אחד שכותב את הקובץ.
    dhcp_hooks = {**console_dhcp.default_hooks(), **(rt.dhcp_hooks or {})}
    dhcp_router = create_dhcp_router(ctx, dhcp_hooks, deploy=rt.deploy)
    include(dhcp_router)
    include(create_netcfg_router(ctx, rt.netcfg_dir, rt.netcfg_hooks,
                                 dhcp_steps=getattr(dhcp_router, "dhcp_steps")))   # #1263
    include(create_nic_services_router(ctx))   # #705
    include(brain_ask_api.create_console_router(ctx))   # #3654: the brain's questions to the user, and the answer
    include(brain_shadowgate.create_console_router(ctx))   # #3563: per rule, samples/agreement/state; read-only
    include(brain_stage.create_console_router(ctx))   # #3563: the stage of every rule; read-only, nothing here moves a rule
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
        busy_source=rt, blocker_of=restart_blocker))   # #1891, #2531
    include(create_hostcfg_router(ctx, rt.data_dir, rt.console_tls, rt.host_hooks,
                                  busy_source=rt))   # #153, #1891
    include(create_server_power_router(
        ctx, (rt.host_hooks or {}).get("power"), busy_source=rt))   # #2843
    include(create_timezone_router(ctx, rt.host_hooks))   # #1447
    include(create_timesync_router(ctx, rt.host_hooks))   # #1773
    include(create_ups_router(ctx, (rt.host_hooks or {}).get("ups")))   # #1973
    include(create_email_router(ctx))   # #1751
    include(create_model_share_router(ctx))   # #2057
    include(create_community_models_router(ctx))   # #2057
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
    include(create_room_router(ctx, wake=_kiosk_room_wake(rt), suggest=suggest, console=room_console))
    # #3066: מצב שלט -- לא דרך `include` (`no_deploy` חוסם deploy); שער המתג והתפקיד יושב בראוטר עצמו.
    app.include_router(remote_api.create_remote_router(ctx, wake=_kiosk_room_wake(rt), tls=rt.console_tls))
    # #984: מכונה בודדת / grp_BUILD — אותו שולח מוזרק כמו בחדר.
    include(create_wake_router(ctx, rt.wol_send, rt.boot_dir))
    include(create_boot_entries_router(ctx))   # #2231: רשומות Boot#### בכרטיס המכונה
    # #980: כיבוי החדר + היסטוריית סבבים — קונסולה בלבד, לא בסוכן.
    include(create_room_console_router(ctx))
    # #4041: index/monitor עם ?v= = גרסת המוצר; לפני ה-mount כדי שיגיעו קודם.
    app.include_router(create_static_pages_router(lambda: running_version().version, conn=ctx.conn))
    app.mount("/console", StaticFiles(directory=STATIC_DIR, html=True), name="console")
    app.add_middleware(ConsoleNoStaleCache)
    # #2757: חידוש עוגיית הקונסולה בשימוש פעיל -- רק כאן, כי רק כאן ה-middleware שמוסר
    # את העוגייה החדשה. פורט הסוכן אינו מחדש.
    app.add_middleware(session_renewal.SessionRenewal, conn=ctx.conn, tls=rt.console_tls)
    auth.set_renewal(lambda *args: session_renewal.propose(*args))   # #2531: `auth` אינו מייבא את `session_renewal`

    @app.get("/")
    def root() -> RedirectResponse:
        return RedirectResponse("/console/")
