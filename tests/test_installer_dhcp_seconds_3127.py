"""#3127 (B-SYS-14) -- the live installer's DHCP note says how long udhcpc ran and how it ended.

`installer_dhcp_one` ran `udhcpc` and only knew pass or fail: "no dhcp offer" for a 12 s
timeout, a missing binary and a refused lease alike, and a lease with no time. The state file
(`state=lease` / `state=no-offer`) is unchanged; the note on the console gains the exit code and
the seconds.

Breaks when: the note loses the exit code or the seconds, or a failed udhcpc stops being
`state=no-offer`.
"""

from __future__ import annotations

import subprocess

import pytest

from native import requires_native
from test_agent import AGENT, BASH

pytestmark = requires_native(("bash", BASH))

SCRIPT = AGENT / "lib" / "core" / "installer_boot.sh"


def _run(tmp_path, udhcpc_body: str):
    harness = f"""
set -e
. "{SCRIPT.as_posix()}"
DHCP_DIR="{(tmp_path / 'dhcp').as_posix()}"; mkdir -p "$DHCP_DIR"
ip() {{ case "$*" in *"addr show"*) echo "2: eth0 inet 10.0.0.7/24 scope global eth0";; esac; return 0; }}
cat() {{ echo 1; }}
sleep() {{ :; }}
udhcpc() {{ {udhcpc_body}; }}
installer_dhcp_one eth0
command cat "$DHCP_DIR/eth0"
"""
    return subprocess.run([BASH, "-c", harness], capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL)


def test_a_udhcpc_that_failed_names_its_exit_code_and_seconds(tmp_path):
    done = _run(tmp_path, "return 7")
    assert done.returncode == 0, done.stderr
    assert "nic eth0: no dhcp offer (udhcpc rc=7, " in done.stdout and "s)" in done.stdout
    assert "state=no-offer" in done.stdout                           # the state the screens read is unchanged


def test_a_lease_says_its_seconds(tmp_path):
    done = _run(tmp_path, "return 0")
    assert done.returncode == 0, done.stderr
    assert "nic eth0: 10.0.0.7/24 (dhcp, " in done.stdout
    assert "state=lease" in done.stdout and "address=10.0.0.7/24" in done.stdout


@pytest.mark.parametrize("rc", [1, 2, 127])
def test_any_non_zero_exit_is_no_offer(tmp_path, rc):
    assert "state=no-offer" in _run(tmp_path, f"return {rc}").stdout
