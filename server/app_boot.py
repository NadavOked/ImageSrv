"""#3003/#2594 (slice 3): the boot side of the server, moved out of `server/app.py` as it was -- no change of behaviour.

The recorders that decide whether a boot step (#400) is written (`_record_verified`, `_off_vlan_decline`, `_probe_decline`,
`_journal_uki_failed`) and the raw ASGI application of `/boot` that GRUB talks to (`_boot_asgi`). All of them are still
importable from `server.app`, which calls `_boot_asgi` from `create_boot_app` and, through `server/app_agent.py`, from the agent routes.
`tests/test_codeql_pr95_logs.py` patches `server_source` and `boot_identity_ok` here, where they are looked up.
"""

from __future__ import annotations

import logging
import time

from starlette.concurrency import run_in_threadpool
from starlette.types import Scope

from boot import iso_serve
from boot.grub_menu import GrubConfig, ISO as GRUB_ISO, decide as grub_decide, normalize_mac
from boot.http import ca_initrd_path, create_boot_asgi, gui_initrd_path

from server.agent import boottrace, memtest, registry   # #2232
from server.agent.api import boot_identity_ok, boot_journal_unknown
from server.agent.hello import make_resolver, off_deploy_vlan, self_probe, server_source
from server.console import monitor
from server.core.logtext import one_line   # CodeQL py/log-injection: mac/step come from a query string
from server.core.ports import BOOT as DEFAULT_BOOT_PORT
from server.library import iso_boot, isos   # #404
from server.learn import boot_marks   # #2830
from server.runtime import ServerRuntime
from .db import journal

log = logging.getLogger("imagesrv.app")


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


#: #2442: עד כמה פעמים ביומן אותה מכונה מדווחת ש-ה-UKI לא עלה (GRUB מנסה שלוש פעמים וחוזר בכל אתחול).
_UKI_FAIL_EVERY_S = 600
#: #4635: כמה מכונות זוכרים לריסון. ה-MAC בא מהשאילתה, ולכן המפתחות אינם מוגבלים בפני עצמם; הישן ביותר יוצא.
_UKI_FAILED_MAX = 1024
_uki_failed_at: dict[str, float] = {}


def _journal_uki_failed(rt: ServerRuntime, scope: Scope, mac: str, client_ip: str | None) -> None:
    """#2442: שורה ביומן כש-GRUB לא הצליח לאתחל מה-UKI ויורד לנתיב של היום. כמו פירור: רק פונה שהזהות שלו אומתה
    מול החכירה (#2411), ופעם בכמה דקות לכל מכונה -- הפורט פתוח גם למי שאינו רשום.

    #4635: ורק עבור מכונה **רשומה** -- UKI מוצע רק למכונה שהתפריט הכיר, ו-`boot_identity_ok` עונה True גם כשאין
    בכלל מנגנון חכירות (`ctx.leases is None`). בלי זה כל MAC שהפונה בחר היה שורה ביומן ורשומה בזיכרון."""
    if not server_source(scope) and not boot_identity_ok(rt.ctx, mac, client_ip):
        log.warning("UKI failure of %s from %s not journaled -- identity not verified", one_line(mac), one_line(client_ip))
        return
    if registry.lookup(rt.conn, mac) is None:
        log.warning("UKI failure of %s from %s not journaled -- not a registered machine (#4635)",
                    one_line(mac), one_line(client_ip))
        return
    now = time.monotonic()
    if now - _uki_failed_at.get(mac, -_UKI_FAIL_EVERY_S) < _UKI_FAIL_EVERY_S:
        return
    _uki_failed_at.pop(mac, None)   # נכנס מחדש בסוף: הישן ביותר הוא הראשון ב-dict
    _uki_failed_at[mac] = now
    while len(_uki_failed_at) > _UKI_FAILED_MAX:
        _uki_failed_at.pop(next(iter(_uki_failed_at)))
    journal(rt.conn, "uki_boot_failed",
            "the signed UKI did not start; the machine continued with the kernel and initrd", machine=mac)


def _uki_failed_decline(mac: str, client_ip: str | None) -> None:
    """#4635: רושם שאינו רושם, כמו `_probe_decline` ו-`_off_vlan_decline` של הפירורים: הפונה אינו המכונה
    (הבדיקה העצמית של השרת, או בקשה מחוץ לווילן ההפצה), ולכן אין ראיה שה-UKI של המכונה נפל."""
    log.warning("UKI failure of %s from %s not journaled -- probe or off the deployment vlan (#4635)",
                one_line(mac), one_line(client_ip))


def _probe_decline(mac: str, step: str) -> bool:
    """רושם שאינו רושם: הפירור `menu` של הבדיקה העצמית של השרת (#976).

    אותה צורה כמו `_off_vlan_decline`, ומאותו טעם: הפונה אינו המכונה.
    בלי זה כל כניסה לקונסולה איפסה את שביל הפירורים של מכונה רשומה
    ל-"תפריט האתחול נמסר (1/9)" — גם כשהיא הייתה ב-`agent-hello` רגע
    קודם. info ולא warning: זה המצב הרגיל, פעם בכל מסך בריאות."""
    log.info("boot step %s for %s not recorded — server's own probe (#976)",
             one_line(step), one_line(mac))
    return False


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
    def iso_script_served(mac: str, iso_id: str) -> None:
        journal(conn, "iso_boot_script", f"{iso_id} {mac}", machine=mac)
    iso_handler = iso_serve.make_handler(
        armed=lambda mac: iso_boot.armed_iso(conn, mac),
        path_of=lambda iso_id: iso_store.path_of(iso_id),
        normalize_mac=normalize_mac,
        on_script=iso_script_served)
    resolve = make_resolver(
        conn, rt.library, rt.store, rt.server_base,
        identity_ok=lambda mac, client_ip: boot_identity_ok(rt.ctx, mac, client_ip),
        # #2498: שורת `unknown_mac` של התפריט — מרוסנת, כמו ב-hello (#2487).
        unknown_journal=lambda mac, client_ip, lease_matched: boot_journal_unknown(
            rt.ctx, mac, client_ip, lease_matched),
        # #2232: בדיקת זיכרון באתחול הבא, פעם אחת (בקשה בקונסולה — עוד לא כאן).
        memtest_offer=lambda c, mac, answer: memtest.offer(c, mac, answer, rt.boot_dir),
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
        # #2750: a read of the settings table, per boot request: off the event loop (which also answers the agents).
        stations = await run_in_threadpool(monitor.stations_enabled, conn)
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
                    stations),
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
            # #2442; #4635: אותה הכרעה כמו `record` למעלה -- בדיקה עצמית ובקשה מחוץ לווילן אינן רושמות.
            uki_failed=(_uki_failed_decline if probe or off_vlan
                        else lambda mac, ip: _journal_uki_failed(rt, scope, mac, ip)),
        )(scope, receive, send)

    return boot_asgi
