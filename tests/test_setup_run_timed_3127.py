"""#3127 (C-SYS-09/10/11): `run` in setup-boot-server.sh says how long a command took and how it ended.

apt-get (with -qq) and `systemctl enable --now` ran with no word on duration or result. A line on stderr
when a command took 2 s or more or ended non-zero; a quick success stays quiet. The exit code is kept.
"""
from __future__ import annotations

import re

from test_installer_1131 import BASH, HELPERS, bindir, fake_tool, run_bash  # noqa: F401
from native import requires_native

pytestmark = requires_native(("bash", BASH), why="the installer functions are bash")

SCRIPT = HELPERS + "DRY_RUN=0\nset -e\nrun CMD\necho after-ok\n"


def test_a_slow_command_says_its_seconds(tmp_path, bindir):
    fake_tool(bindir, "slowtool", "sleep 2")
    proc = run_bash(SCRIPT.replace("CMD", "slowtool --enable now"), tmp_path, bindir)
    assert proc.returncode == 0 and "after-ok" in proc.stdout
    assert re.search(r"setup: slowtool --enable now took [2-5] s, rc=0", proc.stderr), proc.stderr


def test_a_failing_command_says_its_rc_and_still_stops_the_installer(tmp_path, bindir):
    fake_tool(bindir, "badtool", "exit 7")
    proc = run_bash(SCRIPT.replace("CMD", "badtool x"), tmp_path, bindir)
    assert proc.returncode == 7 and "after-ok" not in proc.stdout
    assert re.search(r"setup: badtool x took \d+ s, rc=7", proc.stderr), proc.stderr


def test_a_quick_success_stays_quiet(tmp_path, bindir):
    fake_tool(bindir, "quicktool", "exit 0")
    proc = run_bash(SCRIPT.replace("CMD", "quicktool"), tmp_path, bindir)
    assert proc.returncode == 0 and "setup:" not in proc.stderr
