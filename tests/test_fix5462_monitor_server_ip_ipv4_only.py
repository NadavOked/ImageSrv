"""#5462 -- `_monitor_server_ip` (agent/lib/core/monitor.sh): only a real IPv4 address passes; "anything with three dots" does not.

The comment says "IPv4 only ... unparseable = do not start (fail closed)". The old pattern `*.*.*.*` let `srv.lan.example.com` through, `monitor_start` handed it to `--allow-from`, the
binary refuses it (`inet_pton`) and the supervisor restarted it every 5 seconds for ever. The real function runs in bash; `monitor_start` is run with a stand-in for the spawn.

Negative control: on the code before the fix the rows that are not an address print what they were given (the rows with a good address are the same on both).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _ip(server: str) -> tuple[str, int]:
    script = f". {posix(AGENT)}/lib/core/monitor.sh; IMAGESRV_SERVER={server!r}; _monitor_server_ip; echo \"|rc=$?\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out, _, rc = proc.stdout.rpartition("|rc=")
    assert proc.stderr == ""
    return out, int(rc)


@pytest.mark.parametrize(
    ("server", "ip"),
    [
        ("http://10.0.0.1:7712", "10.0.0.1"),
        ("https://192.168.68.58/x", "192.168.68.58"),
        ("10.0.0.1:7712", "10.0.0.1"),
        ("10.0.0.1", "10.0.0.1"),
        ("0.0.0.0", "0.0.0.0"),
        ("255.255.255.255", "255.255.255.255"),
        ("1.2.3.4", "1.2.3.4"),
        ("100.200.250.9", "100.200.250.9"),
        ("1.20.3.40", "1.20.3.40"),
    ],
)
def test_a_real_ipv4_address_is_printed_whole(server, ip):
    assert _ip(server) == (ip, 0)


@pytest.mark.parametrize(
    "server",
    [
        "http://srv.lan.example.com:7712", "srv.lan.example.com", "a.b.c.d", "1.2.3.999", "256.1.1.1", "1.256.1.1", "1.1.256.1", "1.1.1.256", "300.1.1.1",
        "1.2.3", "1.2.3.4.5", "1..2.3", ".1.2.3", "1.2.3.", "1.2.3.4.", "01.2.3.4", "1.2.3.04", "1.2.3.0004", "1.2.3.1000", "-1.2.3.4", "1.2.3.4a", "1.2.3.a",
        "1 .2.3.4", "::1", "[::1]:80", "", "http://", "http://:7712", "localhost", "...", "1...",
    ],
)
def test_anything_that_is_not_an_ipv4_address_prints_nothing_and_fails(server):
    assert _ip(server) == ("", 1)


def test_a_missing_server_is_not_an_address():
    script = f". {posix(AGENT)}/lib/core/monitor.sh; unset IMAGESRV_SERVER; _monitor_server_ip; echo \"|rc=$?\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout == "|rc=1\n" and proc.stderr == ""


def test_a_server_name_does_not_start_the_monitor_and_nothing_is_spawned(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "monitor.secret").write_text("00112233445566778899aabbccddeeff\n", encoding="utf-8", newline="\n")
    out = tmp_path / "spawn"
    script = (
        f"export IMAGESRV_MONITOR=1 IMAGESRV_SERVER=http://srv.lan.example.com:7712 RUN_DIR={posix(run)!r} D_ROLE=cloner IP=10.0.0.9 MONITOR_BIN=/bin/sh FB_DEV=/dev/null MONITOR_MIRROR_WAIT_S=0; "
        f"log() {{ printf '%s\\n' \"$*\" >> {posix(tmp_path)}/log; }}; . {posix(AGENT)}/lib/core/monitor.sh; "
        f"_monitor_spawn() {{ echo \"$@\" > {posix(out)}; _monitor_pid=4242; }}; monitor_start; echo \"|rc=$?\""
    )
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert not out.exists(), "no spawn, so no restart loop"
    assert proc.stdout.rpartition("|rc=")[2].strip() != "0"
