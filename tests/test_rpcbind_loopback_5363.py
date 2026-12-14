"""#5363: rpcbind in the installed server listens on loopback only.

rpcbind comes with nfs-common (a Depends), and Debian's rpcbind.socket opens port 111 on every address. Nothing in the
product needs it from the network: the NFS client defaults to 4.1, which has no portmapper (server/storage/mount_opts.py),
and only an operator's choice of NFS 3 needs a local one. The firewall (input policy drop) is the second layer, not the
first: a service that listens without a need is attack surface even when something drops its packets.

Two things are judged, and neither runs systemd: the drop-in's effective listen list, and that the installer writes
it from the one source file and reloads before it restarts the socket.
"""
from pathlib import Path
import subprocess

from native import requires_native
from test_installer_1131 import BASH, HELPERS, posix

REPO = Path(__file__).resolve().parents[1]
DROPIN = REPO / "deploy" / "rpcbind-socket-loopback.conf"
DEST = "/etc/systemd/system/rpcbind.socket.d/imagesrv-loopback.conf"
pytestmark = requires_native(("bash", BASH), why="execute the rpcbind section of the installer")

LOOPBACK = ("127.0.0.1", "[::1]")


def effective_listen(text: str, base: list[str] | None = None) -> list[str]:
    """What systemd ends with: an empty `ListenStream=`/`ListenDatagram=` clears that list, the rest add to it."""
    kept = {"ListenStream": [], "ListenDatagram": []}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key in kept:
            kept[key] = [] if not value else kept[key] + [value]
    return kept["ListenStream"] + kept["ListenDatagram"]


def test_debians_own_socket_listens_on_every_address_so_the_dropin_has_something_to_clear():
    """The control for the test below: the same reader, on the unit Debian ships (rpcbind 1.2.7-1), finds wildcards."""
    shipped = ("[Socket]\nListenStream=/run/rpcbind.sock\nBindIPv6Only=ipv6-only\nListenStream=0.0.0.0:111\n"
               "ListenDatagram=0.0.0.0:111\nListenStream=[::]:111\nListenDatagram=[::]:111\n")
    assert [a for a in effective_listen(shipped) if not a.startswith("/")][0].startswith("0.0.0.0")
    assert effective_listen(shipped + "ListenStream=\n") == ["0.0.0.0:111", "[::]:111"]   # clears one list, not both


def test_the_dropin_leaves_only_loopback_and_the_unix_socket_on_both_lists():
    text = DROPIN.read_text(encoding="utf-8")
    cleared = effective_listen("[Socket]\nListenStream=0.0.0.0:111\nListenDatagram=0.0.0.0:111\n" + text)
    assert cleared, "the drop-in leaves rpcbind with no socket at all: NFS 3 needs a local portmapper"
    for addr in cleared:
        assert addr.startswith("/") or addr.startswith(LOOPBACK), f"rpcbind would listen on {addr!r}, not loopback"
    assert "127.0.0.1:111" in cleared and "[::1]:111" in cleared and "/run/rpcbind.sock" in cleared
    # both lists were cleared: a datagram wildcard left behind would still be reachable
    assert not [a for a in cleared if a.startswith(("0.0.0.0", "[::]"))]


def run_section(tmp_path: Path, *, restart_rc: int = 0):
    text = (REPO / "deploy/setup-boot-server.sh").read_text(encoding="utf-8")
    start = text.find('say "מגביל את rpcbind')
    assert start >= 0, "setup-boot-server.sh has no rpcbind section (#5363)"
    end = text.index("\n# ------", start)
    script = "set -euo pipefail\n" + HELPERS + r'''
OUT="$PWD/out"
DRY_RUN=0
write_file() {
    printf 'write %s\n' "$1" >> calls.log
    mkdir -p "$(dirname "$OUT$1")"
    cat > "$OUT$1"
}
systemctl() {
    printf 'systemctl %s\n' "$*" >> calls.log
    if [[ "$*" == "restart rpcbind.socket" ]]; then return "$RESTART_RC"; fi
}
'''
    script += f"APP_DIR='{posix(REPO)}'\nRESTART_RC={restart_rc}\n" + text[start:end]
    result = subprocess.run([BASH, "-c", script], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
                            timeout=15, stdin=subprocess.DEVNULL)
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines() if (tmp_path / "calls.log").exists() else []
    return result, calls, tmp_path / "out"


def test_the_installer_writes_the_one_source_file_then_reloads_then_restarts_the_socket(tmp_path):
    result, calls, out = run_section(tmp_path)
    assert result.returncode == 0, result.stderr
    assert (out / DEST.lstrip("/")).read_text(encoding="utf-8") == DROPIN.read_text(encoding="utf-8")
    assert calls == [f"write {DEST}", "systemctl daemon-reload", "systemctl restart rpcbind.socket"], calls


def test_a_restart_that_failed_is_a_visible_warning_and_does_not_stop_the_install(tmp_path):
    result, calls, _out = run_section(tmp_path, restart_rc=1)
    assert result.returncode == 0, result.stderr
    assert "rpcbind" in result.stderr and "#5363" in result.stderr, result.stderr
