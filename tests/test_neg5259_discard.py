"""#5259 (child of #5179) -- discard.sh: the TRIM of a whole SSD before the restore, by what it logs, returns and waits for.

The existing tests (test_discard_1969) cover the four decisions (SSD with discard, a failing TRIM, a rotating disk, no
discard). This file adds the words each refusal says, the odd values of the two sysfs files, a TRIM that takes longer
than a second and one that does not end, and a drawer that a gate already failed. Mutation survivors of the existing
tests are the reason this file exists: each test below fails on a value when the line it names is neutralised (negative
control: see the PR body).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import AGENT, BASH, posix
from test_discard_1969 import _blkdiscard, _disks
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH))


def _go(tmp_path: Path, disk: str, body: str = "exit 0", extra: str = "", **env: str) -> tuple[str, list[str], str]:
    root = tmp_path / "root"
    bindir = _blkdiscard(tmp_path, body)
    log = tmp_path / "agent.log"
    calls = tmp_path / "trim.calls"
    calls.unlink(missing_ok=True)
    exports = " ".join(f"{k}={v}" for k, v in env.items())
    out = run_sh(
        f"export PATH={posix(bindir)!r}:$PATH SYSROOT={posix(root)!r} DEVROOT={posix(tmp_path / 'dev')!r} "
        f"RUN_DIR={posix(tmp_path)!r} LOG_FILE={posix(log)!r} {exports}; "
        f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/waits.sh; . {posix(AGENT)}/lib/restore/discard.sh; "
        + agent_sources("sysinfo", "diskinfo", "progress", "failmark")
        + f'target_bind {disk}; {extra} discard_before_restore {disk}; echo "rc=$?"')
    return (out.strip().splitlines()[-1],
            calls.read_text(encoding="utf-8").splitlines() if calls.exists() else [],
            log.read_text(encoding="utf-8") if log.exists() else "")


def test_the_ceiling_of_a_trim_is_three_minutes_unless_the_run_says_other(tmp_path):
    out = run_sh(f". {posix(AGENT)}/lib/restore/discard.sh; echo \"max=$DISCARD_MAX_S\"; DISCARD_MAX_S=7; . {posix(AGENT)}/lib/restore/discard.sh; echo \"max=$DISCARD_MAX_S\"")
    assert out.split() == ["max=180", "max=7"], out


def test_a_drawer_that_a_gate_already_failed_is_not_trimmed_and_the_answer_is_two(tmp_path):
    _disks(tmp_path / "root", sda=("0", "2147450880"))
    rc, calls, log = _go(tmp_path, "sda", extra="assert_target() { return 1; };")
    assert rc == "rc=2" and calls == [] and "TRIM" not in log, (rc, calls, log)


@pytest.mark.parametrize("rot", ["2", "x", "01"])
def test_a_disk_whose_rotational_flag_is_anything_but_zero_is_not_trimmed_and_the_log_says_what_it_said(tmp_path, rot):
    _disks(tmp_path / "root", sda=(rot, "2147450880"))
    rc, calls, log = _go(tmp_path, "sda")
    assert rc == "rc=0" and calls == [], (rc, calls)
    assert f"sda: not trimmed -- rotational={rot}" in log, log


def test_the_log_names_a_flag_that_could_not_be_read(tmp_path):
    _disks(tmp_path / "root", sda=("", "2147450880"))
    rc, calls, log = _go(tmp_path, "sda")
    assert rc == "rc=0" and calls == [] and "sda: not trimmed -- rotational=unreadable" in log, log


@pytest.mark.parametrize("dmax, said", [("abc", "abc"), ("12x", "12x"), ("0", "0"), ("", "unreadable")])
def test_a_discard_size_that_is_not_a_positive_number_is_not_trimmed_and_the_log_says_what_it_said(tmp_path, dmax, said):
    _disks(tmp_path / "root", sda=("0", dmax))
    rc, calls, log = _go(tmp_path, "sda")
    assert rc == "rc=0" and calls == [], (rc, calls)
    assert f"sda: not trimmed -- discard_max_bytes={said}" in log, log


def test_a_trim_that_takes_a_couple_of_seconds_is_waited_for_and_its_seconds_are_the_seconds_it_took(tmp_path):
    _disks(tmp_path / "root", sda=("0", "2147450880"))
    rc, calls, log = _go(tmp_path, "sda", "sleep 2")
    assert rc == "rc=0" and calls == ["trim sda"], (rc, calls)
    m = re.search(r"sda: TRIM done in (\d+)s", log)
    assert m and 1 <= int(m.group(1)) <= 4, log


def test_a_trim_that_returns_one_is_a_trim_that_failed(tmp_path):
    _disks(tmp_path / "root", sda=("0", "2147450880"))
    rc, _, log = _go(tmp_path, "sda", "exit 1")
    assert rc == "rc=0" and "sda: TRIM failed (rc=1) -- the restore goes on" in log and "TRIM done" not in log, log


def test_a_trim_that_does_not_end_in_time_fails_the_drawer_by_name_and_says_how_long_it_waited(tmp_path):
    _disks(tmp_path / "root", sda=("0", "2147450880"))
    rc, calls, log = _go(tmp_path, "sda", "sleep 30", DISCARD_MAX_S="1")
    assert rc == "rc=2" and calls == ["trim sda"], (rc, calls)
    assert "sda: TRIM did not end within 1s -- this disk fails" in log and "TRIM failed" not in log and "TRIM done" not in log, log
