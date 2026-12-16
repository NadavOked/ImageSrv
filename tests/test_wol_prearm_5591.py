"""#5591: an exit that skips safe_poweroff (kill -9 of the agent, the watchdog, die_local) arms Wake-on-LAN first.

kill -9 of the agent reaches init's fail() and `reboot -f`; the watchdog's lease reaches `reboot -f` in its own shell.
Neither went through arm_wol, and a cloner that came down powered off never woke from the console.
Real functions, fake NICs, harmless stop commands: nothing here reboots anything.
"""

import shlex
import subprocess

import pytest

from native import requires_native
from test_agent import AGENT, BASH, REPO, posix

pytestmark = requires_native(("bash", BASH))

CORE = AGENT / "lib/core"

# eth0 cannot wake, eth1 can: the same fake NICs test_arm_wol.py uses.
NICS = r"""
SYSROOT=%(root)s
mode=%(mode)s
ethtool() {
    if [ "$1" = -s ]; then
        echo "SET $2 $3 $4"
        [ "$mode" != set-fails ] || return 1
        : > "$SYSROOT/armed-$2"
        return 0
    fi
    if [ "$1" = eth0 ]; then echo 'Supports Wake-on: d'; echo 'Wake-on: d'; return 0; fi
    [ "$1" = eth1 ] || return 99
    echo 'Supports Wake-on: pumbg'
    if [ -e "$SYSROOT/armed-$1" ]; then echo 'Wake-on: g'; return 0; fi
    echo 'Wake-on: d'
}
sleep() { :; }
sync() { echo SYNC; }
reboot() { echo "REBOOT $*"; }
"""


def run(tmp_path, body, mode="ok", timeout=15):
    net = tmp_path / "sys/class/net"
    for name in ("lo", "eth0", "eth1"):
        (net / name).mkdir(parents=True, exist_ok=True)
    script = "set -u\n" + NICS % {"root": shlex.quote(posix(tmp_path)), "mode": mode} + body
    res = subprocess.run([BASH, "-c", script], cwd=REPO, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    assert res.returncode == 0, res.stdout
    return res.stdout   # one stream: the order of the lines is the order of events


def init_fail(tmp_path, mode="ok", lib=None):
    """The real fail() out of agent/init, with the lib dir init would have."""
    text = (AGENT / "init").read_text(encoding="utf-8")
    fn = text[text.index("fail() {"):text.index("\n}\n", text.index("fail() {")) + 3]
    lib = posix(CORE) if lib is None else lib
    return run(tmp_path, f"LIB_DIR={shlex.quote(lib)}\n{fn}\nfail 'agent exited'\necho DONE\n", mode)


def test_init_fail_arms_before_the_reboot(tmp_path):
    out = init_fail(tmp_path)
    assert "wol: eth1 armed" in out, out
    assert "agent exited: wake-on-LAN armed ahead of the exit" in out, out
    assert out.index("wol: eth1 armed") < out.index("REBOOT -f"), out
    assert "eth0 armed" not in out
    assert "DONE" in out


def test_init_fail_reboots_even_when_arming_fails(tmp_path):
    out = init_fail(tmp_path, mode="set-fails")
    assert "NOT armed ahead of the exit" in out, out
    assert "REBOOT -f" in out and "DONE" in out, out


def test_init_fail_without_the_lib_still_reboots(tmp_path):
    out = init_fail(tmp_path, lib="/nonexistent")
    assert "armed" not in out, out
    assert "REBOOT -f" in out and "DONE" in out, out


def watchdog(tmp_path, wd_lib, mode="ok"):
    # The supervisor's own shell: it sources watchdog.sh and nothing else, WD_LIB tells it where the rest is.
    return run(tmp_path, f"""
RUN_DIR={shlex.quote(posix(tmp_path))}
. {shlex.quote(posix(CORE / 'watchdog.sh'))}
WD_LIB={shlex.quote(wd_lib)}
watchdog_screen() {{ :; }}; watchdog_log_send() {{ :; }}
reboot() {{ echo "REBOOT $*"; exit 0; }}
watchdog_reboot 'no agent progress for 600s'
""", mode)


def test_watchdog_reboot_arms_first(tmp_path):
    out = watchdog(tmp_path, posix(CORE))
    assert "wol: eth1 armed" in out, out
    assert "watchdog: wake-on-LAN armed ahead of the exit" in out, out
    assert out.index("wol: eth1 armed") < out.index("REBOOT -f"), out


def test_watchdog_reboot_still_reboots_when_arming_is_impossible(tmp_path):
    out = watchdog(tmp_path, "/nonexistent")
    assert "rebooting without arming wake-on-LAN" in out, out
    assert "REBOOT -f" in out, out


def test_watchdog_start_arms_as_the_cloner_watchdog_starts(tmp_path):
    out = run(tmp_path, f"""
RUN_DIR={shlex.quote(posix(tmp_path))}; LIB_DIR={shlex.quote(posix(CORE))}
WATCHDOG_UPTIME="$RUN_DIR/uptime"; echo '100.0 0' > "$WATCHDOG_UPTIME"
. {shlex.quote(posix(CORE / 'common.sh'))}
. {shlex.quote(posix(CORE / 'watchdog.sh'))}
setsid() {{ echo SETSID; }}
D_ROLE=cloner D_SCHEMA=1 D_KNOWN=true D_MODE=run IMAGESRV_TEST=0
watchdog_start
wait
echo "STARTED:$?"
""")
    assert "wol: eth1 armed" in out and "agent start: wake-on-LAN armed" in out, out
    assert out.count("agent start: wake-on-LAN armed") == 1, out


def test_die_local_arms_before_its_reboot(tmp_path):
    out = run(tmp_path, f"""
RUN_DIR={shlex.quote(posix(tmp_path))}; LIB_DIR={shlex.quote(posix(CORE))}
. {shlex.quote(posix(CORE / 'common.sh'))}
unset IMAGESRV_TEST
die_local 'no work for this machine'
echo DONE
""")
    assert "fatal: wake-on-LAN armed ahead of the exit" in out, out
    assert out.index("wol: eth1 armed") < out.index("REBOOT -f"), out


@pytest.mark.parametrize("role", ["student", "classroom"])
def test_watchdog_start_does_not_arm_a_classroom_machine(tmp_path, role):
    # Gated exactly as the watchdog is: recovery menus and classroom machines wait for a human.
    out = run(tmp_path, f"""
RUN_DIR={shlex.quote(posix(tmp_path))}; LIB_DIR={shlex.quote(posix(CORE))}
. {shlex.quote(posix(CORE / 'common.sh'))}
. {shlex.quote(posix(CORE / 'watchdog.sh'))}
setsid() {{ echo SETSID; }}
D_ROLE={role} D_SCHEMA=1 D_KNOWN=true D_MODE=run IMAGESRV_TEST=0
watchdog_start
echo "RC:$?"
""")
    assert "armed" not in out and "RC:0" in out, out
