"""#5450 (child of #5173) -- ports.sh: the one place the agent names a port of its own.

The file is data: sourcing it must set exactly one variable, IMAGESRV_MONITOR_PORT, to the port the server's side (server/core/ports.py) and `monitor.c`'s
DEFAULT_PORT name, and must print nothing. Run in a clean shell, so what is asserted is what the file makes and not what the test's environment brought.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _source(extra: str = "") -> subprocess.CompletedProcess:
    script = f"{extra}. {posix(AGENT)}/lib/core/ports.sh; echo rc=$?; set"
    return subprocess.run([BASH, "--norc", "--noprofile", "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False,
                          env={"PATH": "/usr/bin:/bin"})


def test_sourcing_sets_the_monitor_port_and_says_nothing():
    out = _source().stdout.splitlines()
    assert out[0] == "rc=0"
    assert "IMAGESRV_MONITOR_PORT=7710" in out


def test_the_file_names_the_monitor_port_and_nothing_else():
    names = [ln.split("=", 1)[0] for ln in _source().stdout.splitlines() if ln.startswith("IMAGESRV_")]
    assert names == ["IMAGESRV_MONITOR_PORT"]
