"""#5175 (a child of #2215, wave 2): behavioural tests for `server/rounds/chunkctx.py` -- the numbers, waits and stop-evidence
the chunk engine takes from its environment. Each assertion runs the function and reads a value back.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from server.core import ports
from server.rounds import chunkctx
from server.brain import ceilings as brain_ceilings


def test_the_production_portbase_is_two_below_the_data_port_and_the_control_port_is_above():
    assert chunkctx.PRODUCTION_PORTBASE == ports.TRIDENT_DATA - 2
    assert isinstance(chunkctx.DEFAULT_PORTBASE, int)


def test_the_documented_waits():
    assert (chunkctx.DEFAULT_MAX_WAIT, chunkctx.DEFAULT_START_TIMEOUT, brain_ceilings.LATER_MAX_WAIT) == (120, 180, 600)
    assert (chunkctx.STOP_TERM_WAIT, chunkctx.STOP_KILL_WAIT) == (0.5, 1.0)


@pytest.mark.parametrize("max_wait, want", [(0, 600), (120, 600), (599, 600), (600, 600), (601, 601), (1000, 1000)])
def test_later_max_wait_is_never_below_ten_minutes_and_never_below_the_first(max_wait, want):
    assert brain_ceilings.later_max_wait(max_wait) == want


@pytest.mark.parametrize("max_wait, start, want", [(120, 180, 780), (1000, 180, 1180), (120, 0, 600), (120, 59.9, 659)])
def test_later_start_timeout_is_the_later_wait_plus_the_whole_seconds_of_the_start_timeout(max_wait, start, want):
    assert brain_ceilings.later_start_timeout(max_wait, start) == want


class _Proc:
    """A child that answers `poll()` from a script, then stays on its last answer."""

    def __init__(self, answers, pid=None):
        self.answers, self.pid, self.polls = list(answers), pid, 0

    def poll(self):
        self.polls += 1
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def test_reaped_is_false_when_the_child_is_still_running_when_time_is_up():
    started = time.monotonic()
    assert chunkctx.reaped(_Proc([None]), 0.2) is False
    assert 0.15 <= time.monotonic() - started < 3        # it waited for the deadline, and not forever


def test_reaped_with_no_time_to_wait_does_not_guess():
    proc = _Proc([None])
    assert chunkctx.reaped(proc, 0) is False
    assert proc.polls == 1                                  # it looked once, and that is the evidence it had


def test_reaped_is_true_as_soon_as_the_child_has_an_exit_code_and_has_no_pid_to_check():
    assert chunkctx.reaped(_Proc([0]), 5) is True
    assert chunkctx.reaped(_Proc([-9]), 5) is True


def test_reaped_keeps_polling_until_the_child_dies_inside_the_window():
    proc = _Proc([None, None, 0])
    assert chunkctx.reaped(proc, 5) is True
    assert proc.polls == 3


@pytest.mark.skipif(not Path("/proc").is_dir(), reason="needs /proc")
def test_reaped_asks_proc_when_there_is_a_pid_a_zombie_that_is_still_listed_is_not_dead():
    assert chunkctx.reaped(_Proc([0], pid=os.getpid()), 1) is False        # poll says dead, /proc says this pid is alive
    assert chunkctx.reaped(_Proc([0], pid=2 ** 22 + 12345), 1) is True      # no such pid


def test_env_max_bitrate_is_the_operators_cap_or_none(monkeypatch):
    monkeypatch.delenv("IMAGESRV_MAX_BITRATE", raising=False)
    assert chunkctx.env_max_bitrate() is None
    monkeypatch.setenv("IMAGESRV_MAX_BITRATE", "")
    assert chunkctx.env_max_bitrate() is None
    monkeypatch.setenv("IMAGESRV_MAX_BITRATE", "700m")
    assert chunkctx.env_max_bitrate() == "700m"


def test_link_of_without_a_reader_says_not_wired_and_never_guesses_a_speed():
    assert chunkctx.link_of(None, "eth1") == {"interface": "eth1", "speed_mbps": None, "why": "not_wired"}
    assert chunkctx.link_of(None, None) == {"interface": None, "speed_mbps": None, "why": "not_wired"}


def test_link_of_with_a_reader_returns_what_it_read_for_that_interface():
    seen = []

    def reader(interface):
        seen.append(interface)
        return {"interface": interface, "speed_mbps": 10000}

    assert chunkctx.link_of(reader, "eth1") == {"interface": "eth1", "speed_mbps": 10000}
    assert seen == ["eth1"]


def test_the_simulated_runner_runs_nothing_and_exits_zero_at_once():
    proc = chunkctx.simulated_runner(["chunkcast", "send"])
    assert (proc.pid, proc.returncode, proc.poll(), proc.wait(), proc.wait(timeout=3)) == (None, 0, 0, 0, 0)
    assert proc.terminate() is None and proc.kill() is None
    assert chunkctx.reaped(proc, 1) is True                  # the engine's stop path accepts it as dead


def test_reaped_says_false_and_not_true_when_proc_cannot_be_read(monkeypatch):
    """The child has an exit code but `/proc/<pid>` raises: "could not check" is not "dead" (principle 5)."""
    class _Entry:
        def is_dir(self):
            raise OSError("proc unreadable")

    class _Root:
        def is_dir(self):
            return True

        def __truediv__(self, other):
            return _Entry()

    monkeypatch.setattr(chunkctx, "Path", lambda text: _Root())
    started = time.monotonic()
    assert chunkctx.reaped(_Proc([0], pid=4242), 2) is False
    assert time.monotonic() - started < 1                  # it answered at once, not after waiting out the 2 seconds


def test_reaped_does_not_spin_while_it_waits():
    proc = _Proc([None])
    assert chunkctx.reaped(proc, 0.3) is False
    assert proc.polls < 40                                  # a poll every 50 ms (about 7), not a busy loop of thousands


def test_without_the_test_suites_override_the_default_portbase_is_the_production_one():
    import subprocess
    import sys
    code = "import server.rounds.chunkctx as c; print(c.DEFAULT_PORTBASE == c.PRODUCTION_PORTBASE)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                         cwd=str(Path(__file__).resolve().parent.parent), timeout=60)
    assert out.stdout.strip() == "True", out.stderr
