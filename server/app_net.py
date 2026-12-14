"""#3003/#2594: the network and boot-lock helpers `create_runtime` calls — the GRUB editor password, the
multicast addresses of a wave, the firewall rewrite after an upgrade, and the `NicServices` wiring.

Moved out of `server/app.py` as is, with no change in behaviour (#3003/#2594, Nadav 30/11); `server.app` still exports every name.
"""

from __future__ import annotations

import logging
from pathlib import Path

from server.net import deploy_net
from server.system import grub_password
from .db import journal
from server.rounds import chunksend
from server.rounds import chunkctx
from server.console import dhcp as console_dhcp

log = logging.getLogger("imagesrv.app")   # the same logger as before the split (#3003)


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
        log.warning("firewall rewrite after upgrade failed: %s: %s", type(exc).__name__, exc)
        error = f"{type(exc).__name__}. הפרטים ביומן השרת"                 # #4919: not the raw text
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
            fw_extra.update(deploy.console_ports())      # #5040: הפורט שרץ, ובהחלפה שממתינה גם השני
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
            # #2220: `flush ruleset` מרוקן את `hello_macs`. גם אחרי כשל: ההחזרה לכללים הקודמים טוענת קובץ, והרענון הבא
            # חייב להגיע לשם. רענון מיותר עולה פקודת nft אחת; רענון שדולג משאיר מחשב בנייה חסום.
            if getattr(ctx, "hello_fw", None) is not None:
                ctx.hello_fw.forget()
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
