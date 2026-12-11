"""C-SYS-13 (#3127): the network rollback arm says how long a run took.

The timer (`imagesrv-netrollback.timer`) fires `server.net.netcfg_rollback` every ten seconds and at boot. The touch map
(14/11) found that nothing measured a run: the journal had systemd's "Started/Finished" and nothing about how long the
run itself took, so a stalled disk or a slow `ifup` was invisible. A run that rolled back says how long it took; an idle
run says so only when it was slow, because a line per ten-second tick would bury the journal.

The clock and `run_once` are replaced, so the test runs no `ifup` and touches no file.
"""

from __future__ import annotations

import types

import pytest

from server.net import netcfg_rollback


def _main(monkeypatch, capsys, *, reason, seconds):
    """Run `main` with a `run_once` that returns `reason` and a clock that says the run took `seconds`."""
    ticks = iter([100.0, 100.0 + seconds])
    monkeypatch.setattr(netcfg_rollback, "run_once", lambda state_dir: reason)
    monkeypatch.setattr(netcfg_rollback, "time", types.SimpleNamespace(monotonic=lambda: next(ticks)))
    assert netcfg_rollback.main(["--state-dir", "/nonexistent"]) == 0
    return capsys.readouterr().out


def test_a_rollback_says_why_and_how_long_it_took(monkeypatch, capsys):
    out = _main(monkeypatch, capsys, reason=netcfg_rollback.REASON_EXPIRED, seconds=3.5)
    assert out == "imagesrv: network configuration rolled back (expired) in 3.5 s\n"


def test_a_rollback_that_was_quick_still_says_how_long_it_took(monkeypatch, capsys):
    out = _main(monkeypatch, capsys, reason=netcfg_rollback.REASON_BOOT, seconds=0.2)
    assert "rolled back (boot) in 0.2 s" in out


def test_an_idle_tick_that_was_quick_says_nothing(monkeypatch, capsys):
    assert _main(monkeypatch, capsys, reason=None, seconds=0.3) == ""


@pytest.mark.parametrize("seconds", [2.0, 7.25])
def test_an_idle_tick_that_was_slow_says_how_long_it_took(monkeypatch, capsys, seconds):
    out = _main(monkeypatch, capsys, reason=None, seconds=seconds)
    assert out == f"imagesrv: netrollback tick took {seconds:.1f} s, nothing to roll back\n"

