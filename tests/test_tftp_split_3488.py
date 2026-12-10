"""#3488 -- TFTP ב-`imagesrv-tftp`, באינסטנס dnsmasq משלו, נפרד מה-DHCP. תמיד (אין דגל ואין מסלול ישן).

אותו דפוס כמו ה-proxy (#36): קובץ משלו מחוץ ל-/etc/dnsmasq.d ויחידה משלה. הטענה שנבדקת כאן: קפיאה של
האינסטנס הראשי (DHCP) אינה אמורה להוריד את 69, ולהפך -- ולכן כל אחד משלושת הקבצים נכתב ומוחל בנפרד,
וכשל באחד אינו מסתיר את האחרים. כל ה-dnsmasq וה-systemctl מוזרקים: שום בדיקה אינה נוגעת במכונה.

חמש קבוצות: הרינדור הטהור, `apply_tftp` וניקוי קובץ המתקין מול רשם פקודות, ההחלה דרך הקונסולה
(`apply_dnsmasq`) ועלייה (`sync_main_conf`) עם hooks, הבריאות וה-DCUI, והחיווט (יחידה, מתקין).
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

import server.main
from server.console import dhcp as console_dhcp
from server.net import deploy_net, dhcp, dhcp_host, ports
from server.net.dhcp import InterfaceConfig

REPO = Path(__file__).resolve().parent.parent
GOOD = dict(
    enabled=True, range_start="10.44.9.50", range_end="10.44.9.200",
    netmask="255.255.255.0", gateway="10.44.9.1", dns=["10.44.0.5"],
    lease="12h", server_ip="10.44.9.10",
)


def _active(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln and not ln.startswith("#")]


# --- 1. הרינדור הטהור ---------------------------------------------------------


def test_the_main_file_never_serves_tftp_and_says_where_it_went():
    """בלי `enable-tftp` ובלי `tftp-root` בקובץ הראשי -- אחרת שני התהליכים נלחמים על 69. ה-DHCP עצמו
    נשאר (`dhcp-range`, `dhcp-boot`), וההערה אומרת שזו הפרדה ולא כיבוי."""
    for deploy_if in (None, "eth0"):
        text = dhcp.render([InterfaceConfig("eth0", **GOOD)], deploy_interface=deploy_if)
        assert "enable-tftp" not in _active(text)
        assert not any(ln.startswith("tftp-root=") for ln in _active(text))
        assert "interface=lo" not in _active(text)
        assert "imagesrv-tftp" in text and "TFTP off" not in text
        assert "dhcp-range=set:if-eth0," in text
        assert "dhcp-boot=tag:if-eth0,tag:efi-x86_64" in text


def test_the_tftp_file_is_a_standalone_instance_with_no_dhcp():
    text = dhcp.render_tftp("/srv/tftp", ["eth0", "eth1.700"])
    active = _active(text)
    assert {"port=0", "bind-interfaces", "enable-tftp", "tftp-root=/srv/tftp",
            "interface=eth0", "interface=eth1.700"} <= set(active)
    assert not any(ln.startswith(("dhcp-", "pxe-", "except-interface")) for ln in active)
    assert "interface=lo" not in active


def test_the_tftp_file_names_loopback_when_no_interface_offers_tftp():
    """בלי `interface=` dnsmasq מאזין על כל הכרטיסים (#1078): loopback, לא כולם."""
    text = dhcp.render_tftp("/srv/tftp", [])
    assert "interface=lo" in _active(text) and "bind-interfaces" in _active(text)


def test_the_tftp_file_when_switched_off_has_only_a_comment():
    text = dhcp.render_tftp(None, ["eth0"])
    assert _active(text) == []
    assert "TFTP off" in text


def test_the_tftp_file_refuses_an_interface_name_that_is_a_directive():
    """השם נכתב כטקסט חופשי לקובץ ש-dnsmasq קורא כ-root (#102)."""
    with pytest.raises(ValueError):
        dhcp.render_tftp("/srv/tftp", ["eth0\ninterface=eth9"])


def test_tftp_interfaces_are_the_ones_the_main_file_used_to_name():
    """אותה החלטה שהקובץ הראשי קיבל: כרטיסים שמחלקים כתובות + כרטיס ההפצה; proxy בחוץ."""
    main = InterfaceConfig("eth0", **GOOD)
    other = InterfaceConfig("eth2", **{**GOOD, "range_start": "10.44.3.50",
                                       "range_end": "10.44.3.200", "server_ip": "10.44.3.10"})
    proxy = InterfaceConfig("eth1", proxy=True, server_ip="10.44.1.10")
    assert dhcp.tftp_interfaces([main, other, proxy], "eth0") == ["eth0", "eth2"]
    assert dhcp.tftp_interfaces([], "eth1") == ["eth1"]
    assert dhcp.tftp_interfaces([], None) == []
    # ה-proxy גובר: ה-TFTP שלו באינסטנס ה-proxy, ושני תהליכים לא תופסים 69 על אותו כרטיס
    assert dhcp.tftp_interfaces([proxy], "eth1") == []
    # אתחול מהרשת לכל כרטיס (#705): בדיוק הכרטיסים שבהם הוא דלוק
    assert dhcp.tftp_interfaces([main, other], "eth0", netboot=["eth2", "eth3"]) == ["eth2", "eth3"]
    assert dhcp.tftp_interfaces([main], "eth0", netboot=[]) == []


# --- 2. apply_tftp, וניקוי קובץ המתקין ---------------------------------------


class _Done:
    def __init__(self, rc: int):
        self.returncode, self.stdout, self.stderr = rc, "", "bad option"


@pytest.fixture()
def machine(monkeypatch):
    """תשובות לפי הסדר לכל פקודה; הקריאות נרשמות. אין dnsmasq ו-systemctl אמיתיים."""
    calls: list[list[str]] = []
    script: dict[str, list] = {"dnsmasq": [], "systemctl": []}

    def run(cmd, *a, **k):
        calls.append(list(cmd))
        answers = script[cmd[0]]
        return _Done(answers.pop(0) if answers else 0)

    monkeypatch.setattr(dhcp_host.subprocess, "run", run)
    return {"calls": calls, "script": script}


OLD = "port=0\ninterface=eth0\nenable-tftp\ntftp-root=/srv/tftp\n"
NEW = "port=0\ninterface=eth1\nenable-tftp\ntftp-root=/srv/tftp\n"


def test_apply_tftp_tests_the_file_restarts_and_enables_the_unit(tmp_path, machine):
    conf = tmp_path / "dnsmasq-tftp.conf"
    assert dhcp_host.apply_tftp(NEW, True, conf) is None
    assert conf.read_text(encoding="utf-8") == NEW
    assert machine["calls"] == [
        ["dnsmasq", "--test", f"--conf-file={conf}"],
        ["systemctl", "restart", "imagesrv-tftp"],
        ["systemctl", "enable", "imagesrv-tftp"],
    ]


def test_apply_tftp_off_disables_and_stops_the_unit_without_a_test(tmp_path, machine):
    conf = tmp_path / "dnsmasq-tftp.conf"
    assert dhcp_host.apply_tftp(dhcp.render_tftp(None, []), False, conf) is None
    assert machine["calls"] == [["systemctl", "disable", "--now", "imagesrv-tftp"]]


def test_a_tftp_file_dnsmasq_rejects_never_reaches_the_unit_and_the_old_one_returns(tmp_path, machine):
    conf = tmp_path / "dnsmasq-tftp.conf"
    conf.write_text(OLD, encoding="utf-8")
    machine["script"]["dnsmasq"] = [1]
    error = dhcp_host.apply_tftp(NEW, True, conf)
    assert error is not None and "dnsmasq --test" in error
    assert conf.read_text(encoding="utf-8") == OLD
    assert [c[0] for c in machine["calls"]] == ["dnsmasq"]        # בלי restart ובלי enable


def test_a_failed_enable_is_reported_not_swallowed(tmp_path, machine):
    """ההפעלה הצליחה אבל `enable` נכשל: אחרי אתחול ה-TFTP לא יחזור -- זה כשל."""
    conf = tmp_path / "dnsmasq-tftp.conf"
    machine["script"]["systemctl"] = [0, 1]
    error = dhcp_host.apply_tftp(NEW, True, conf)
    assert error is not None and "imagesrv-tftp" in error


def test_the_installer_file_loses_its_active_tftp_lines_and_keeps_everything_else(tmp_path):
    """שרת ישן: קובץ המתקין כתב `enable-tftp`. dnsmasq קורא את /etc/dnsmasq.d במצטבר, ובלי ניקוי הראשי
    ממשיך לתפוס את 69. הערות ושאר השורות נשארות."""
    conf = tmp_path / "imagesrv.conf"
    old = ("port=0\ninterface=eth0\nbind-interfaces\n# enable-tftp moved (#1013)\n"
           "enable-tftp\ntftp-root=/srv/tftp   # x\n  tftp-root = /a\ndhcp-hostsfile=/etc/imagesrv/known-macs\n")
    conf.write_text(old, encoding="utf-8")
    assert dhcp_host.clean_installer_conf(conf) == (True, None)
    text = conf.read_text(encoding="utf-8")
    assert not dhcp.installer_serves_tftp(text) and "tftp-root" not in "".join(_active(text))
    assert text == ("port=0\ninterface=eth0\nbind-interfaces\n# enable-tftp moved (#1013)\n"
                    "dhcp-hostsfile=/etc/imagesrv/known-macs\n")
    assert dhcp_host.clean_installer_conf(conf) == (False, None)          # שני: אין מה לנקות


def test_no_installer_file_is_nothing_to_clean_and_an_unreadable_one_is_an_error(tmp_path):
    """אין קובץ = ראיה חיובית שאין מה לנקות; קובץ שלא נקרא = שגיאה בשם, לא "נקי" (עיקרון 5)."""
    assert dhcp_host.clean_installer_conf(tmp_path / "imagesrv.conf") == (False, None)
    changed, error = dhcp_host.clean_installer_conf(tmp_path)              # תיקייה: OSError שאינו "אין"
    assert changed is False and error is not None and "enable-tftp" in error


# --- 3. דרך הקונסולה: apply_dnsmasq ו-sync_main_conf --------------------------


def _deploy(source: str = "cli") -> deploy_net.DeployContext:
    return deploy_net.DeployContext(
        state=deploy_net.DeployState(source, "eth0", "http://10.44.9.10:8080"),
        agent_port=8080, tftp_root=Path("/srv/tftp"), repo_dir=REPO)


@pytest.fixture()
def rig(tmp_path, images_root, clock):
    """runtime אמיתי (DB), עם hooks שרושמים: מה נכתב לכל אחד משלושת האינסטנסים."""
    from server.app import create_app
    from server.db import set_setting

    seen = {"main": [], "proxy": [], "tftp": [], "order": [], "cleaned": 0, "clean_result": (False, None),
            "main_error": None, "tftp_error": None,
            "main_on_disk": None, "tftp_on_disk": None, "unit_active": True}

    def apply(text):
        seen["order"].append("main"); seen["main"].append(text)
        return seen["main_error"]

    def apply_proxy(text, active):
        seen["order"].append("proxy"); seen["proxy"].append((text, active))
        return None

    def apply_tftp(text, active):
        seen["order"].append("tftp"); seen["tftp"].append((text, active))
        return seen["tftp_error"]

    def clean():
        seen["cleaned"] += 1
        seen["order"].append("clean")
        return seen["clean_result"]

    hooks = {
        "interfaces": lambda: [], "probe": lambda name: dhcp.ProbeResult(True, ()),
        "apply": apply, "apply_proxy": apply_proxy, "apply_tftp": apply_tftp,
        "clean_installer_conf": clean,
        "read_active_conf": lambda: seen["main_on_disk"],
        "read_tftp_conf": lambda: seen["tftp_on_disk"],
        "service_active": lambda unit: seen["unit_active"],
        "dnsmasq_version": lambda: "Dnsmasq version 2.91\n",
    }
    app = create_app(tmp_path / "data", images_root, "http://127.0.0.1:8080", now_fn=clock,
                     dhcp_hooks=hooks)
    ctx = app.state.ctx
    set_setting(ctx.conn, dhcp.SETTING_PREFIX + "eth0",
                InterfaceConfig("eth0", **GOOD).to_json())
    merged = {**console_dhcp.default_hooks(), **hooks}
    yield {"ctx": ctx, "hooks": merged, "seen": seen}
    ctx.conn.close()


def _events(ctx) -> list[str]:
    return [r["event"] for r in ctx.conn.execute("SELECT event FROM journal").fetchall()]


def test_three_files_are_applied_main_first(rig):
    """הראשי קודם: הוא משחרר את 69 לפני שהאינסטנס הנפרד תופס אותו."""
    assert console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], _deploy(), "test", "noc") is None
    seen = rig["seen"]
    assert seen["order"] == ["main", "proxy", "tftp"]
    assert "enable-tftp" not in _active(seen["main"][-1])
    assert "dhcp-range=set:if-eth0," in seen["main"][-1]
    tftp_text, tftp_on = seen["tftp"][-1]
    assert tftp_on is True
    assert {"enable-tftp", "tftp-root=/srv/tftp", "interface=eth0"} <= set(_active(tftp_text))
    assert "dhcp-range" not in tftp_text


def test_a_frozen_main_instance_does_not_stop_the_tftp_one_from_being_applied(rig):
    """הטענה של ההפרדה, בכיוון אחד: ה-DHCP קפא/נכשל -- ה-TFTP עדיין מוחל ו-69 חי.
    השגיאה של הראשי חוזרת לקונסולה וליומן."""
    rig["seen"]["main_error"] = "dnsmasq לא הגיב ל-restart"
    error = console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], _deploy(), "test", "noc")
    assert error == "dnsmasq לא הגיב ל-restart"
    assert len(rig["seen"]["tftp"]) == 1
    assert "dhcp_apply_failed" in _events(rig["ctx"])


def test_a_frozen_tftp_instance_does_not_hide_or_block_the_dhcp_one(rig):
    """ובכיוון השני: ה-TFTP נכשל -- הראשי כבר הוחל עם ה-DHCP, והשגיאה של ה-TFTP חוזרת."""
    rig["seen"]["tftp_error"] = "imagesrv-tftp לא הגיב ל-restart"
    error = console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], _deploy(), "test", "noc")
    assert error == "imagesrv-tftp לא הגיב ל-restart"
    assert "dhcp-range=set:if-eth0," in rig["seen"]["main"][-1]
    # ושתי השגיאות ביחד, כשהשניים נכשלו
    rig["seen"]["main_error"] = "dnsmasq נכשל"
    both = console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], _deploy(), "test", "noc")
    assert "dnsmasq נכשל" in both and "imagesrv-tftp" in both


def test_the_ports_page_switch_stops_the_tftp_unit(rig):
    """כיבוי 69 בדף הפורטים (#1013): הקובץ של `imagesrv-tftp` נכתב כהערה בלבד והיחידה נעצרת."""
    ports.set_enabled(rig["ctx"].conn, "tftp", False)
    assert console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], _deploy(), "tftp off", "noc") is None
    text, active = rig["seen"]["tftp"][-1]
    assert active is False and _active(text) == []
    assert "enable-tftp" not in _active(rig["seen"]["main"][-1])      # ובראשי גם לא חוזר


def test_a_proxy_nic_is_not_in_the_tftp_instance(rig):
    from server.db import set_setting
    set_setting(rig["ctx"].conn, dhcp.SETTING_PREFIX + "eth1",
                InterfaceConfig("eth1", proxy=True, server_ip="10.44.1.10").to_json())
    deploy = deploy_net.DeployContext(
        state=deploy_net.DeployState("cli", "eth1", "http://10.44.1.10:8080"),
        agent_port=8080, tftp_root=Path("/srv/tftp"), repo_dir=REPO)
    console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], deploy, "test", "noc")
    names = [ln for ln in _active(rig["seen"]["tftp"][-1][0]) if ln.startswith("interface=")]
    assert names == ["interface=eth0"]


def test_startup_cleans_the_installer_file_then_writes_main_then_the_tftp_unit(rig):
    """שרת שהותקן לפני #3488: קובץ המתקין נושא `enable-tftp`. מנקים אותו, הראשי עולה מחדש **גם אם
    הקובץ שהשרת מרנדר לא השתנה** (אחרת הוא ממשיך לתפוס את 69), ואז היחידה הנפרדת עולה."""
    deploy = _deploy()
    console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], deploy, "test", "noc")
    seen = rig["seen"]
    seen["main_on_disk"] = seen["main"][-1]                    # הקובץ הראשי כבר נכון
    seen["order"].clear()
    seen["clean_result"] = (True, None)
    assert console_dhcp.sync_main_conf(rig["ctx"], rig["hooks"], deploy) is None
    assert seen["order"] == ["clean", "main", "tftp"]
    assert "dhcp_synced_at_startup" in _events(rig["ctx"])


def test_startup_touches_nothing_when_everything_matches_and_the_unit_is_up(rig):
    deploy = _deploy()
    console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], deploy, "test", "noc")
    seen = rig["seen"]
    seen["main_on_disk"], seen["tftp_on_disk"] = seen["main"][-1], seen["tftp"][-1][0]
    seen["order"].clear()
    assert console_dhcp.sync_main_conf(rig["ctx"], rig["hooks"], deploy) is None
    assert seen["order"] == ["clean"]                          # רק בדיקת הניקוי: בלי כתיבה ובלי restart


def test_startup_restarts_a_tftp_unit_that_is_down_even_when_the_files_match(rig):
    """אתחול/קפיאה: הקבצים זהים אבל היחידה לא פעילה -- מעלים אותה, בלי לגעת ב-DHCP."""
    deploy = _deploy()
    console_dhcp.apply_dnsmasq(rig["ctx"], rig["hooks"], deploy, "test", "noc")
    seen = rig["seen"]
    seen["main_on_disk"], seen["tftp_on_disk"] = seen["main"][-1], seen["tftp"][-1][0]
    for state in (False, None):                       # "לא הצלחנו לבדוק" אינו "פעיל"
        seen["unit_active"] = state
        seen["order"].clear()
        assert console_dhcp.sync_main_conf(rig["ctx"], rig["hooks"], deploy) is None
        assert seen["order"] == ["clean", "tftp"], state


def test_startup_reports_a_cleaning_that_failed_and_still_applies_the_rest(rig):
    rig["seen"]["clean_result"] = (False, "לא ניתן לכתוב את קובץ המתקין")
    error = console_dhcp.sync_main_conf(rig["ctx"], rig["hooks"], _deploy())
    assert error is not None and "קובץ המתקין" in error
    assert len(rig["seen"]["tftp"]) == 1 and "dhcp_apply_failed" in _events(rig["ctx"])


def test_a_tftp_unit_that_will_not_start_does_not_stop_the_server_or_the_local_disk_default(
        tmp_path, images_root, clock):
    """עיקרון 1: ברירת המחדל היא דיסק מקומי. `imagesrv-tftp` לא עולה בעליית השרת (גם הראשי נכשל): השרת
    עולה בכל זאת, הכשל נרשם ביומן בשם, והמחשב שהשרת לא מכיר מקבל "לא מוכר" -- כלומר דיסק מקומי, לא המתנה.
    (מה שהקושחה עושה כשאין TFTP -- עוברת להתקן הבא -- אינו נבדק כאן: זה ברזל.)"""
    from conftest import hello_body
    from fastapi.testclient import TestClient

    from server.app import create_app

    applied = []

    def apply_main(text):
        applied.append("main")
        return "dnsmasq לא הגיב ל-restart"

    def apply_tftp(text, active):
        applied.append("tftp")
        return "imagesrv-tftp לא הגיב ל-restart"

    hooks = {
        "interfaces": lambda: [], "probe": lambda name: dhcp.ProbeResult(True, ()),
        "apply": apply_main, "apply_proxy": lambda text, active: None, "apply_tftp": apply_tftp,
        "clean_installer_conf": lambda: (False, None),
        "read_active_conf": lambda: None, "read_tftp_conf": lambda: None,
        "service_active": lambda unit: False,
        "dnsmasq_version": lambda: "Dnsmasq version 2.91\n",
    }
    app = create_app(tmp_path / "data", images_root, "http://127.0.0.1:8080", now_fn=clock,
                     dhcp_hooks=hooks, deploy=_deploy(), sync_dnsmasq=True)
    ctx = app.state.ctx
    try:
        assert applied == ["main", "tftp"]                      # שניהם נוסו; כשל הראשי לא מנע את ה-TFTP
        failed = ctx.conn.execute(
            "SELECT detail FROM journal WHERE event = 'dhcp_apply_failed'").fetchall()
        assert len(failed) == 1 and "imagesrv-tftp" in failed[0]["detail"]
        stranger = TestClient(app).post("/api/v1/agent/hello", json=hello_body("aa:bb:cc:11:22:33"))
        assert stranger.status_code == 200
        assert stranger.json()["known"] is False and stranger.json()["task"] is None
    finally:
        ctx.conn.close()


def test_the_tftp_unit_is_coupled_to_nothing_that_its_failure_could_take_down():
    """יחידה שנכשלת אינה מורידה אחרים: ל-`imagesrv-tftp` אין Requires/BindsTo/PartOf, והיחידות של השרת
    והראשי אינן דורשות אותה. היא מנסה שוב לבד (`Restart=on-failure`), בלי הגבלת ניסיונות."""
    def directives(name):
        text = (REPO / "deploy" / name).read_text(encoding="utf-8")
        return [ln.split("=", 1) for ln in text.splitlines()
                if "=" in ln and not ln.lstrip().startswith("#")]

    tftp = directives("imagesrv-tftp.service")
    assert [k for k, _ in tftp if k in ("Requires", "BindsTo", "PartOf", "Requisite", "Conflicts")] == []
    assert ["Restart", "on-failure"] in tftp and ["StartLimitIntervalSec", "0"] in tftp
    for other in ("imagesrv-server.service", "imagesrv-proxy.service"):
        assert not any("imagesrv-tftp" in v for k, v in directives(other)
                       if k in ("Requires", "BindsTo", "PartOf", "Requisite", "Wants", "After", "Before")), other


# --- 4. בריאות, ובקרה: שתי היחידות נראות -------------------------------------


@pytest.mark.parametrize("active,fragment", [
    ("active", "imagesrv-tftp: פועל"),
    ("failed", "imagesrv-tftp: לא פועל (failed)"),
    ("", "imagesrv-tftp: לא נבדק"),
])
def test_the_health_text_names_the_tftp_unit_in_three_states(active, fragment):
    from server.system import health
    assert health._tftp_unit_he({"unit_active": lambda name: active}) == fragment


def test_a_health_check_that_could_not_run_says_not_checked_never_running():
    from server.system import health

    def boom(name):
        raise OSError("no systemctl")
    assert health._tftp_unit_he({"unit_active": boom}) == "imagesrv-tftp: לא נבדק"
    assert health._tftp_unit_he({}) == "imagesrv-tftp: לא נבדק"


def test_the_dcui_shows_both_units_and_a_dead_tftp_unit_is_its_own_red_card():
    """"אין DHCP" אינו "TFTP כבוי": שורה לכל יחידה, וכרטיס אדום ל-`imagesrv-tftp` גם כש-dnsmasq תקין."""
    from server.dcui import view
    from server.dcui.data import NicInfo, ServiceState, demo_snapshot
    snap = demo_snapshot()
    deploy = NicInfo("eth1", "10.44.9.10/24", "static", "up", "1000", "aa:bb", "x")
    services = {name: ServiceState("active", "enabled") for name in
                ("imagesrv-server", "dnsmasq", "nftables")}
    services["imagesrv-tftp"] = ServiceState("failed", "enabled")
    snap = replace(snap, deploy=deploy, services=services)
    today = datetime(2026, 11, 15)
    titles = [p.title for p in view.problems(snap, view.Extras(), today)]
    assert any("imagesrv-tftp" in t for t in titles) and not any("dnsmasq" in t for t in titles)
    assert view.service_row("dnsmasq", services["dnsmasq"], snap, view.Extras()).value == "DHCP לרשת ההפצה"
    assert view.service_row("imagesrv-tftp", services["imagesrv-tftp"], snap,
                            view.Extras()).pill_kind == "bad"
    # בלי היחידה בתמונה (דוגמאות, שרת ישן) -- כמו קודם: אין כרטיס ואין שורה
    old = replace(snap, services={k: v for k, v in services.items() if k != "imagesrv-tftp"})
    assert not any("imagesrv-tftp" in p.title for p in view.problems(old, view.Extras(), today))


def test_the_pxe_diagnosis_reads_the_journal_of_the_tftp_unit_too(monkeypatch):
    """אחרת שורות `sent <קובץ> to <IP>` יושבות ביומן של imagesrv-tftp ואבחון ה-PXE (#1887) היה אומר
    "קיבל DHCP ולא טען את קובץ האתחול" על כל מחשב."""
    from server.net import pxe_log

    class Done:
        returncode, stdout, stderr = 0, "", ""

    seen: list[list[str]] = []
    monkeypatch.setattr(pxe_log.subprocess, "run", lambda cmd, **k: seen.append(cmd) or Done())
    pxe_log.journal_reader(None)
    units = [seen[0][i + 1] for i, word in enumerate(seen[0]) if word == "-u"]
    assert units == ["dnsmasq", dhcp_host.TFTP_UNIT]


# --- 5. חיווט: היחידה והמתקין -------------------------------------------------


def test_there_is_no_tftp_flag_any_more():
    """אין שרתי ייצור ולכן אין תאימות לאחור (נדב 15/11): ההפרדה קבועה, והדגל נמחק."""
    with pytest.raises(SystemExit):
        server.main.build_parser().parse_args(["--tftp-split"])
    assert "tftp_split" not in {f.name for f in fields(deploy_net.DeployContext)}


def test_the_unit_runs_the_file_the_server_writes():
    unit = (REPO / "deploy" / "imagesrv-tftp.service").read_text(encoding="utf-8")
    exec_lines = [ln for ln in unit.splitlines() if ln.startswith(("ExecStartPre=", "ExecStart="))]
    assert len(exec_lines) == 2
    assert all(f"--conf-file={dhcp_host.TFTP_CONF}" in ln for ln in exec_lines)
    assert dhcp_host.TFTP_UNIT == "imagesrv-tftp"
    assert "WantedBy=multi-user.target" in unit                 # בניגוד ל-proxy: עולה באתחול
    assert Path(dhcp_host.TFTP_CONF).parent == Path(dhcp_host.PROXY_CONF).parent
    assert not str(dhcp_host.TFTP_CONF).startswith("/etc/dnsmasq.d")   # הראשי לא יטען אותו


def test_the_installer_installs_the_unit_and_has_no_flag_for_it():
    sh = (REPO / "deploy" / "setup-boot-server.sh").read_text(encoding="utf-8")
    assert "deploy/imagesrv-tftp.service" in sh
    assert "tftp-split" not in sh and "TFTP_SPLIT" not in sh
    assert not any(ln.strip() in ("enable-tftp", "tftp-root=$TFTP_ROOT") for ln in sh.splitlines())
    backup = (REPO / "tools" / "backup-server.sh").read_text(encoding="utf-8")
    assert "imagesrv-tftp.service" in backup
