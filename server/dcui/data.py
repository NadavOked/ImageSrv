"""Read-only data collection for the physical console.

The renderer consumes :class:`Snapshot` and never reads the host itself.  This
keeps every 80x25 screen deterministic and lets tests replace all operating
system commands.
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from server.console import tls as console_tls
from server.net import deploy_net, ifaddr, netcfg, netcfg_host, netcfg_rollback
from server.interserver import storage_nodes
from server.db import connect, get_setting
from server.system import backup_job
from server.core import ports as product_ports   # #3871

DATA_DIR = Path("/var/lib/imagesrv")
STATUS_FILE = Path("/etc/imagesrv/firstboot.status")
ISO_MANIFEST = Path("/etc/imagesrv/iso-release.json")
PREINSTALL_REPO = Path("/opt/imagesrv-src")
SERVER_OVERRIDE = Path("/etc/systemd/system/imagesrv-server.service.d/override.conf")
SYS_NET = Path("/sys/class/net")
#: #2516: the card the installer configured (state=/mac=) -- the one card the
#: first-boot wizard guard (deploy/nftables-wizard.sh, #2490) opens 443 on.
INSTALLER_NIC = Path("/etc/imagesrv/installer-nic")


@dataclass(frozen=True)
class CommandResult:
    returncode: int | None
    stdout: str = ""
    stderr: str = ""


Runner = Callable[[list[str]], CommandResult]


def run_argv(argv: list[str]) -> CommandResult:
    """Run one argv-only command; inability to run is a named result."""
    started = time.monotonic()
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, stdin=subprocess.DEVNULL,
            timeout=15, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        # #3127 (A-SYS-06): the caller gets rc=None and shows "unknown"; the journal says which
        # command it was, after how long, and why -- a 15 s timeout and a missing binary look the same on screen.
        print(f"imagesrv-dcui: {' '.join(argv[:2])}: could not run (after {time.monotonic() - started:.1f}s): {exc}",
              file=sys.stderr, flush=True)
        return CommandResult(None, stderr=str(exc))
    return CommandResult(done.returncode, done.stdout, done.stderr)


@dataclass(frozen=True)
class ServiceState:
    active: str = "unknown"
    enabled: str = "unknown"

    def text(self) -> str:
        active = self.active or "unknown"
        if self.enabled == "enabled":
            return active
        if self.enabled in {"disabled", "masked", "static"}:
            return f"{active} ({self.enabled})"
        return f"{active} (enablement unknown)"


@dataclass(frozen=True)
class NicInfo:
    name: str
    address: str = ""
    mode: str = "unknown"
    link: str = "unknown"
    speed: str = "unknown"
    mac: str = ""
    model: str = ""
    address_checked: bool = True


@dataclass(frozen=True)
class DeployRound:
    round_id: str
    label: str
    state: str
    writing: int
    targets: int
    started: str = ""


@dataclass(frozen=True)
class Snapshot:
    hostname: str
    version: str
    console_url: str
    no_address: bool
    fingerprint: str
    version_verified: bool = True
    address_lookup_failed: bool = False
    certificate_sans: tuple[str, ...] = ()
    certificate_not_after: str = "unknown"
    management: NicInfo = field(default_factory=lambda: NicInfo("unknown"))
    interfaces: tuple[NicInfo, ...] = ()
    deploy: NicInfo | None = None
    services: dict[str, ServiceState] = field(default_factory=dict)
    storage_role: str = "standalone"
    secondary_count: int = 0
    deploy_round: DeployRound | None = None
    refreshed: str = "00:00:00"
    rollback_interface: str = ""
    rollback_seconds: int = 0
    pre_install: bool = False
    system_updates: str = ""      # #1411: YYYY-MM-DD of the Debian packages; "" = not known
    first_boot_running: bool = False   # #2155: state=installing, within FIRST_BOOT_GRACE_S
    #: #2144: chrony's answer -- CLOCK_SYNCED / CLOCK_UNSYNCED / CLOCK_UNCHECKED;
    #: #2765: or CLOCK_MANUAL (chosen by the operator, no chrony measurement at all).
    #: "" only on a frame that carries no clock (pre-install, hand-made samples):
    #: collect_snapshot always sets one of the four.
    clock: str = ""
    clock_server: str = ""        # the configured source, as the operator chose it
    clock_why: str = ""           # #2869: why the clock cannot sync, when the server can see it ("" = unknown)
    #: #1412: the installing ISO's lab_overlay -- LAB_ISO_LAB / LAB_ISO_CLEAN /
    #: LAB_ISO_UNCHECKED; "" = no ISO manifest (not installed from an ISO)
    lab_iso: str = ""
    #: #2865: the console's "גיבוי אוטומטי" is off (setting backup:enabled=false) -- an orange bar
    #: above the hero; the server stays "תקין"
    backup_off: bool = False
    #: #2516 (pre-install only): the installer card by name, as the wizard guard finds it
    #: (by MAC); "" = undecidable -- the guard keeps 443 on loopback only
    installer_nic: str = ""


def _command_text(result: CommandResult) -> str:
    return (result.stdout or result.stderr or "").strip().splitlines()[0] \
        if (result.stdout or result.stderr).strip() else ""


def service_state(name: str, runner: Runner = run_argv) -> ServiceState:
    active_result = runner(["systemctl", "is-active", name])
    enabled_result = runner(["systemctl", "is-enabled", name])
    active = _command_text(active_result) or "unknown"
    enabled = _command_text(enabled_result) or "unknown"
    return ServiceState(active=active, enabled=enabled)


def _read_key_values(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in lines:
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def _override_interface(path: Path = SERVER_OVERRIDE) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    match = re.search(r"(?:^|\s)--console-host\s+([A-Za-z0-9._-]+)", text)
    return match.group(1) if match else ""


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return default


def _interface_rows(sys_net: Path, runner: Runner) -> list[dict]:
    """List real interfaces from sysfs; ``ip -j`` only enriches them."""
    if not sys_net.is_dir():
        return []
    result = runner(["ip", "-j", "address", "show"])
    by_name: dict[str, dict] = {}
    address_checked = False
    if result.returncode == 0:
        try:
            parsed = json.loads(result.stdout)
            if isinstance(parsed, list):
                by_name = {str(row.get("ifname")): row for row in parsed
                           if isinstance(row, dict) and row.get("ifname")}
                address_checked = True
        except (json.JSONDecodeError, TypeError):
            by_name = {}
    rows = []
    for entry in sorted(sys_net.iterdir(), key=lambda item: item.name):
        if entry.name == "lo" or not re.fullmatch(r"[A-Za-z0-9._-]+", entry.name):
            continue
        live = by_name.get(entry.name, {})
        addresses = [
            f"{addr.get('local')}/{addr.get('prefixlen')}"
            for addr in live.get("addr_info", [])
            if addr.get("family") == "inet" and addr.get("local")
        ]
        device = entry / "device"
        model = _read(device / "model") or _read(device / "product")
        rows.append({
            "name": entry.name,
            "addresses": addresses,
            "mac": _read(entry / "address"),
            "link": _read(entry / "operstate", str(live.get("operstate", "unknown"))).lower(),
            "speed": _read(entry / "speed", "unknown"),
            "model": model,
            "address_checked": address_checked,
        })
    return rows


def _mode(conn, name: str, address: str) -> str:
    raw = get_setting(conn, netcfg.SETTING_PREFIX + name)
    try:
        configured = netcfg.NetConfig.from_json(name, raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        configured = netcfg.NetConfig(name)
    if configured.mode in (netcfg.MODE_DHCP, netcfg.MODE_STATIC):
        return configured.mode
    host_conf = netcfg_host.read_conf(name) or ""
    if re.search(rf"^\s*iface\s+{re.escape(name)}\s+inet\s+dhcp\s*$",
                 host_conf, re.MULTILINE):
        return "dhcp"
    if re.search(rf"^\s*iface\s+{re.escape(name)}\s+inet\s+static\s*$",
                 host_conf, re.MULTILINE):
        return "static"
    lease = ifaddr.dhclient_lease(name)
    return "dhcp" if lease is not None and lease.address == address.split("/")[0] else "static"


def _management_name(conn, rows: list[dict], status_file: Path,
                     override_file: Path, deploy_name: str) -> str:
    names = {row["name"] for row in rows}
    candidates = [
        get_setting(conn, "dcui:management_interface") or "",
        _read_key_values(status_file).get("servers_if", ""),
        _override_interface(override_file),
    ]
    for candidate in candidates:
        if candidate in names:
            return candidate
    for row in rows:
        raw = get_setting(conn, netcfg.SETTING_PREFIX + row["name"])
        if row["name"] != deploy_name and raw:
            return row["name"]
    return next((row["name"] for row in rows if row["name"] != deploy_name),
                rows[0]["name"] if rows else "unknown")


def _nic(conn, row: dict | None) -> NicInfo:
    if not row:
        return NicInfo("unknown", address_checked=False)
    address = row["addresses"][0] if row["addresses"] else ""
    return NicInfo(
        name=row["name"], address=address, mode=_mode(conn, row["name"], address),
        link=row["link"], speed=row["speed"], mac=row["mac"], model=row["model"],
        address_checked=bool(row.get("address_checked")),
    )


def _round(conn) -> DeployRound | None:
    row = conn.execute(
        "SELECT id, prefix, state, expected_clients, started_at, created_at "
        "FROM sessions WHERE state IN ('open', 'running') "
        "ORDER BY CASE state WHEN 'running' THEN 0 ELSE 1 END, created_at DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    writing = conn.execute(
        "SELECT COUNT(*) AS n FROM session_members "
        "WHERE session_id = ? AND state = 'writing'", (row["id"],)
    ).fetchone()["n"]
    return DeployRound(
        round_id=row["id"], label=row["prefix"] or row["id"], state=row["state"],
        writing=writing, targets=row["expected_clients"],
        started=(row["started_at"] or row["created_at"] or ""),
    )


_VERSION_CACHE: dict[tuple[str, str], tuple[str, bool]] = {}


def _version(runner: Runner, repo_dir: Path,
             manifest_file: Path = ISO_MANIFEST) -> tuple[str, bool]:
    head_result = runner(["git", "-C", str(repo_dir), "rev-parse", "HEAD"])
    head = _command_text(head_result) if head_result.returncode == 0 else ""
    cache_key = (str(repo_dir), head)
    if head and cache_key in _VERSION_CACHE:
        return _VERSION_CACHE[cache_key]
    tags = runner(["git", "-C", str(repo_dir), "tag", "--points-at", "HEAD"])
    candidates = []
    if tags.returncode == 0:
        from server.update import semver_key
        candidates = sorted((tag for tag in tags.stdout.splitlines() if semver_key(tag)),
                            key=semver_key, reverse=True)
    for tag in candidates:
        checked = runner([
            sys.executable, "-I", str(repo_dir / "tools" / "verify-release-tag.py"),
            str(repo_dir), tag, str(repo_dir / "deploy" / "release-signers"),
        ])
        if checked.returncode == 0 and checked.stdout.startswith("signed: "):
            value = (tag, True)
            if head:
                _VERSION_CACHE[cache_key] = value
            return value
    result = runner(["git", "-C", str(repo_dir), "describe", "--tags", "--always"])
    if result.returncode == 0 and _command_text(result):
        value = (_command_text(result), False)
        if head:
            _VERSION_CACHE[cache_key] = value
        return value
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError):
        return "unknown", False
    return str(manifest.get("imagesrv_tag") or "unknown"), False


def system_updates_date(data_dir: Path = DATA_DIR,
                        manifest_file: Path = ISO_MANIFEST) -> str:
    """Return the latest date from the existing security and ISO pool files.

    Return "" if neither exists or any existing file cannot be read, is not a
    JSON object, or lacks a valid YYYY-MM-DD date (principle 5).
    """
    dates = []
    for path, key in ((data_dir / "security-pool.json", "date"), (manifest_file, "pool_date")):
        try:
            if not path.exists():
                continue
            value = json.loads(path.read_text(encoding="utf-8")).get(key)
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                return ""
            datetime.strptime(value, "%Y-%m-%d")
        except (OSError, ValueError, AttributeError):
            return ""
        dates.append(value)
    return max(dates, default="")


LAB_ISO_LAB, LAB_ISO_CLEAN, LAB_ISO_UNCHECKED = "lab", "clean", "unchecked"


def lab_iso_state(manifest_file: Path = ISO_MANIFEST) -> str:
    """#1412: was this server installed from a lab ISO (``build-iso.sh --lab``)?

    The ISO's own manifest, copied by the installer, answers with a JSON
    boolean ``lab_overlay``.  Anything else -- unreadable, not JSON, not an
    object, no key (an ISO from before the field), not a boolean -- is
    "unchecked", never "clean" (principle 5).  No manifest at all is "": the
    server was not installed from an ISO (``setup-boot-server.sh``), so there
    is no ISO to ask about.
    """
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ""
    except (OSError, ValueError):
        return LAB_ISO_UNCHECKED
    value = manifest.get("lab_overlay") if isinstance(manifest, dict) else None
    if not isinstance(value, bool):
        return LAB_ISO_UNCHECKED
    return LAB_ISO_LAB if value else LAB_ISO_CLEAN


CLOCK_SYNCED, CLOCK_UNSYNCED, CLOCK_UNCHECKED = "synced", "unsynced", "unchecked"
#: #2765: the operator chose "no time server" (no internet) -- his time, not a problem
CLOCK_MANUAL = "manual"
#: what chrony uses when the setting is empty ("automatic", timesync.DEBIAN_POOLS)
AUTO_TIME_SOURCE = "debian.pool.ntp.org"


def clock_state(runner: Runner, conn) -> tuple[str, str]:
    """#2144: (state, source). The console's own verdict (timesync.status:
    "Leap status: Normal" and a selected ``^*`` source) through this
    screen's runner. chronyc that does not answer is "unchecked", never
    "synced" (principle 5); an unreadable setting is shown as "unknown"."""
    from server.system import timesync

    def read(argv: list[str]) -> str:
        result = runner(argv)
        if result.returncode != 0:
            raise RuntimeError(result.stderr or f"exit {result.returncode}")
        return result.stdout

    hooks = {"tracking": lambda: read(["chronyc", "-n", "tracking"]),
             "sources": lambda: read(["chronyc", "-n", "sources"]),
             "now": lambda: ""}
    try:
        manual = timesync.is_manual(conn)
    except Exception:  # noqa: BLE001 -- an unreadable flag is not "manual": the measurement below decides
        manual = False
    if manual:
        return CLOCK_MANUAL, ""
    answer = timesync.status(hooks)["synchronized"]
    state = (CLOCK_UNCHECKED if answer is None
             else CLOCK_SYNCED if answer else CLOCK_UNSYNCED)
    try:
        source = timesync.configured(conn) or AUTO_TIME_SOURCE
    except Exception:  # noqa: BLE001 -- an invalid or unreadable setting
        source = "unknown"
    return state, source


def clock_unsynced_why() -> str:
    """#2869: the cause of an unsynchronised clock the server can see (no gateway / no DNS), or ""."""
    from server.system import health, timesync
    return health.UNSYNC_WHY.get(timesync.default_hooks()["network_reason"](), "")


def is_pre_install(data_dir: Path = DATA_DIR,
                   status_file: Path = STATUS_FILE) -> bool:
    """The wizard status alone is insufficient once the real DB exists."""
    return (_read_key_values(status_file).get("state") == "wizard-running"
            and not (data_dir / "imagesrv.db").exists())


def _preinstall_snapshot(rows: list[dict], runner: Runner, sys_net: Path,
                         repo_dir: Path, manifest_file: Path,
                         current: datetime, installer_fact: Path = INSTALLER_NIC) -> Snapshot:
    interfaces = []
    for row in rows:
        address = row["addresses"][0] if row["addresses"] else ""
        carrier = _read(sys_net / row["name"] / "carrier")
        link = "up" if carrier == "1" else "no carrier"
        interfaces.append(NicInfo(
            name=row["name"], address=address, mode="dhcp", link=link,
            speed=row["speed"], mac=row["mac"], model=row["model"],
            address_checked=bool(row.get("address_checked")),
        ))
    addressed = next((nic for nic in interfaces if nic.address), None)
    # #2516: the browser address is the installer card's -- the only card the wizard
    # guard opens 443 on. The first card with an address (the deploy card, 06/11)
    # was a URL the guard drops: the operator who did what the screen said got a timeout.
    installer = _installer_nic(installer_fact, interfaces)
    address = installer.address.split("/")[0] if installer and installer.address else ""
    version, version_verified = _version(runner, repo_dir, manifest_file)
    return Snapshot(
        hostname=socket.gethostname(),
        version=version, version_verified=version_verified,
        console_url=product_ports.console_url(address) if address else "",
        no_address=not bool(address), fingerprint="not created",
        management=installer or addressed or (interfaces[0] if interfaces else NicInfo("unknown")),
        interfaces=tuple(interfaces), refreshed=current.strftime("%H:%M:%S"),
        pre_install=True, installer_nic=installer.name if installer else "",
    )


def _installer_nic(fact: Path, interfaces: list[NicInfo]) -> NicInfo | None:
    """#2516: the card deploy/nftables-wizard.sh opens the wizard port on -- the same
    rule: ``state=configured`` and the ``mac=`` of a card here (the name in the
    installer is not necessarily the name here). None = the guard keeps 443 on
    loopback only (no file, not configured, a MAC on no card, a file not read)."""
    values = _read_key_values(fact)
    mac = values.get("mac", "").strip().lower()
    if values.get("state") != "configured" or not mac:
        return None
    return next((nic for nic in interfaces if nic.mac.strip().lower() == mac), None)


#: #2148: where the DCUI asks the console which certificate it presents
#: (the console always listens on loopback too, #904).
CONSOLE_LOCAL = ("127.0.0.1", product_ports.CONSOLE)
#: the fingerprint while first boot still runs: none, rather than one that the
#: end of first boot replaces (the server is restarted there, #2095).
FIRST_BOOT_PENDING = "pending (first boot still running)"
#: #2155: the console's listener comes up seconds after systemd reports the
#: server active -- every boot of rc5 (Hyper-V, 25/10) showed "could not read
#: the certificate" in red for ~5 s. A read that fails within this window of
#: the first failed one is "starting" (neutral); only after it is it red.
CONSOLE_START_GRACE_S = 60
CONSOLE_STARTING = "starting (the console is not answering yet)"
_monotonic = time.monotonic
#: monotonic time of the first failed read since the last one that worked.
_cert_unread_since: list[float] = []
#: #2155 (2): setup-boot-server starts the DCUI before the management NIC is up
#: and before the firewall; rc5's first frame showed both red, the next one
#: green (Hyper-V 01:09:06 -> 01:09:11, 25/10). While first boot runs they are
#: "starting" -- for this long from the first time the DCUI saw it running.
#: A first boot that systemd killed never writes `fail`, and stays "installing".
FIRST_BOOT_GRACE_S = 300
_installing_since: list[float] = []


def first_boot_running(status_file: Path = STATUS_FILE) -> bool:
    """firstboot.status says installing, and the cap has not passed."""
    if _read_key_values(status_file).get("state") != "installing":
        _installing_since.clear()
        return False
    now = _monotonic()
    if not _installing_since:
        _installing_since.append(now)
    return now - _installing_since[0] < FIRST_BOOT_GRACE_S


def _console_certificate(status_file: Path) -> tuple[str, tuple[str, ...], str]:
    """#2148: (fingerprint, SANs, notAfter) of the certificate the console
    presents now -- the one the browser sees. The copy in serving/ outlived a
    restart, and first boot replaces the certificate it issued before the NIC
    had its address: the operator compared the screen with the browser and
    saw a mismatch (rc4, ESXi and Hyper-V, 24/10)."""
    if _read_key_values(status_file).get("state") == "installing":
        return FIRST_BOOT_PENDING, (), "unknown (first boot still running)"
    try:
        details = console_tls.cert_details(console_tls.presented_console_cert(CONSOLE_LOCAL))
    except (console_tls.ConsoleTLSError, OSError, ValueError, ImportError):
        # A broken certificate is shown as unavailable; it must not remove the
        # physical password-reset/reboot recovery path along with the web UI.
        now = _monotonic()
        if not _cert_unread_since:
            _cert_unread_since.append(now)
        if now - _cert_unread_since[0] < CONSOLE_START_GRACE_S:
            return CONSOLE_STARTING, (), "unknown (the console is not answering yet)"
        return ("unavailable (the console did not present a certificate)", (),
                "unknown (certificate read failed)")
    _cert_unread_since.clear()
    not_after = datetime.fromisoformat(details["not_after"]).strftime("%b %d %H:%M:%S %Y GMT")
    return details["fingerprint_sha256"], tuple(details["sans"]), not_after


def collect_snapshot(data_dir: Path = DATA_DIR, *, runner: Runner = run_argv,
                     sys_net: Path = SYS_NET, status_file: Path = STATUS_FILE,
                     override_file: Path = SERVER_OVERRIDE,
                     repo_dir: Path = Path("/opt/imagesrv"),
                     manifest_file: Path = ISO_MANIFEST,
                     now: datetime | None = None, conn=None,
                     installer_fact: Path = INSTALLER_NIC) -> Snapshot:
    rows = _interface_rows(sys_net, runner)
    current = now or datetime.now()
    if is_pre_install(data_dir, status_file):
        source_repo = PREINSTALL_REPO if repo_dir == Path("/opt/imagesrv") else repo_dir
        return _preinstall_snapshot(
            rows, runner, sys_net, source_repo, manifest_file, current, installer_fact)
    conn = conn or connect(data_dir / "imagesrv.db")
    deploy_state = deploy_net.resolve(conn, None, None)
    deploy_name = deploy_state.interface or ""
    management_name = _management_name(
        conn, rows, status_file, override_file, deploy_name)
    all_nics = tuple(_nic(conn, row) for row in rows)
    management = next((nic for nic in all_nics if nic.name == management_name),
                      NicInfo("unknown", address_checked=False))
    deploy = _nic(conn, next((r for r in rows if r["name"] == deploy_name), None)) \
        if deploy_state.configured else None
    address = management.address.split("/")[0] if management.address else ""
    console_url = product_ports.console_url(address or '127.0.0.1')
    # #2095: read, never issue -- this screen re-issued the certificate for
    # whatever address it saw, behind the running server's back.
    fingerprint, certificate_sans, certificate_not_after = _console_certificate(status_file)
    marker = netcfg_rollback.read_pending(data_dir / "netcfg")
    seconds = max(0, int(marker.deadline - current.timestamp())) if marker else 0
    services = {name: service_state(name, runner) for name in (
        "imagesrv-server", "dnsmasq", "nftables")}
    version, version_verified = _version(runner, repo_dir)
    clock, clock_server = clock_state(runner, conn)
    clock_why = clock_unsynced_why() if clock == CLOCK_UNSYNCED else ""
    return Snapshot(
        hostname=socket.gethostname(), version=version,
        version_verified=version_verified,
        console_url=console_url, no_address=not bool(address),
        address_lookup_failed=not management.address_checked,
        fingerprint=fingerprint, certificate_sans=certificate_sans,
        certificate_not_after=certificate_not_after,
        management=management, interfaces=all_nics, deploy=deploy, services=services,
        storage_role=storage_nodes.role(conn),
        secondary_count=conn.execute(
            "SELECT COUNT(*) AS n FROM storage_nodes").fetchone()["n"],
        deploy_round=_round(conn), refreshed=current.strftime("%H:%M:%S"),
        rollback_interface=marker.interface if marker else "",
        rollback_seconds=seconds,
        system_updates=system_updates_date(data_dir, manifest_file),
        first_boot_running=first_boot_running(status_file),
        clock=clock, clock_server=clock_server, clock_why=clock_why,
        lab_iso=lab_iso_state(manifest_file),
        backup_off=not backup_job.parse_enabled(get_setting(conn, backup_job.ENABLED_SETTING)),
    )


def demo_snapshot() -> Snapshot:
    return Snapshot(
        hostname="imagesrv-ta", version="v0.48.0",
        console_url="https://10.44.9.12", no_address=False,
        fingerprint=("3F:0A:9C:71:E2:5B:88:D4:16:AF:C3:09:7E:B2:44:D1:"
                     "6A:0F:93:C8:25:E7:1B:6C:D9:42:8F:A0:35:7D:1E:96"),
        certificate_sans=("10.44.9.12", "imagesrv-ta"),
        certificate_not_after="Sep 19 12:00:00 2036 GMT",
        management=NicInfo("ens18", "10.44.9.12/24", "dhcp", "up", "1000",
                           "52:54:00:aa:10:01", "Intel I219-LM"),
        interfaces=(
            NicInfo("ens18", "10.44.9.12/24", "dhcp", "up", "1000",
                    "52:54:00:aa:10:01", "Intel I219-LM"),
            NicInfo("ens20", "", "static", "up", "1000",
                    "52:54:00:aa:14:01", "Intel I350"),
            NicInfo("ens21", "", "dhcp", "down", "unknown",
                    "52:54:00:aa:99:01", "Intel I350"),
        ),
        deploy=None,
        services={name: ServiceState("active", "enabled") for name in
                  ("imagesrv-server", "nftables")} | {
                      "dnsmasq": ServiceState("inactive", "disabled")},
        storage_role="standalone", secondary_count=1,
        deploy_round=DeployRound("ses_demo", "LAB303", "running", 2, 3,
                                 "2026-09-19T08:31:00+03:00"),
        refreshed="08:54:12", rollback_interface="ens20", rollback_seconds=47,
    )
