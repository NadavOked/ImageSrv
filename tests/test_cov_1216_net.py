"""כיסוי ענפי שגיאה והחלטה של החלפת פורט הקונסולה (#5039): מבצע, יחידת החזרה, מצב בדיסק, `Listeners` ו-`server.main`.

הכול על מאזינים מדומים או על `Listeners` בלולאה אמיתית בלי סוקטים; כל בדיקה מאמתת את מה שנשאר בדיסק, ביומן ובמצב המאזינים.
"""

from __future__ import annotations

import argparse
import asyncio
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.net import console_port_exec, console_port_rollback, console_port_swap, console_port_swap_state, ports

SWAP = console_port_swap.Swap


class FakeListeners:
    def __init__(self, port: int = 443, *, add_error=None, promote_error=None, drop_error=None):
        self.port, self.calls = port, []
        self.add_error, self.promote_error, self.drop_error = add_error, promote_error, drop_error

    def spec(self, port_id):
        return {"port": self.port, "hosts": ["127.0.0.1"]}

    def request_add_open(self, port_id, factories, *, port, hosts):
        self.calls.append(("add", port_id, port))
        if self.add_error:
            raise self.add_error

    def request_promote(self, port_id, from_id):
        self.calls.append(("promote", port_id, from_id))
        if self.promote_error:
            raise self.promote_error

    def request_drop(self, port_id):
        self.calls.append(("drop", port_id))
        if self.drop_error:
            raise self.drop_error


def make(tmp_path, listeners=None, **kw):
    rows, clock = [], {"t": 100.0}
    swap = console_port_exec.ConsolePortSwap(
        listeners or FakeListeners(), tmp_path / "netcfg",
        factories_for=lambda p: ([lambda: None], ["127.0.0.1"]), round_active=lambda: False,
        in_use=lambda p: False, journal=lambda e, d: rows.append((e, d)),
        mono=lambda: clock["t"], boot=lambda: "b1", **kw)
    return swap, rows, clock


def until(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


# --- console_port_exec -------------------------------------------------------------------------------------------


def test_default_journal_is_a_silent_noop(tmp_path):
    assert console_port_exec._noop("ev", "detail") is None
    swap = console_port_exec.ConsolePortSwap(FakeListeners(), tmp_path, factories_for=lambda p: ([], []),
                                             round_active=lambda: False, in_use=lambda p: False,
                                             boot=lambda: "b1")
    assert swap.start(8444).ok                      # the default journal swallows the row instead of raising
    swap._finish(None)


def test_a_listener_that_fails_to_open_clears_the_marker_and_says_why(tmp_path):
    fake = FakeListeners(add_error=RuntimeError("bind failed"))
    swap, rows, _ = make(tmp_path, fake)
    verdict = swap.start(8444)
    assert not verdict.ok and "8444" in verdict.reason and "bind failed" in verdict.reason
    assert not console_port_swap_state.swap_exists(tmp_path / "netcfg") and swap.pending() is None
    assert rows == [("console_port_swap_refused", verdict.reason)]


def test_a_listener_error_that_carries_a_message_is_shown_as_is(tmp_path):
    err = ports.ListenerError("הפורט תפוס")
    swap, _, _ = make(tmp_path, FakeListeners(add_error=err))
    verdict = swap.start(8444)
    assert not verdict.ok and verdict.reason == "הפורט תפוס"


def test_confirm_without_a_pending_swap_keeps_and_does_nothing(tmp_path):
    swap, rows, _ = make(tmp_path)
    decision = swap.confirm(8444)
    assert decision.action == console_port_swap.KEEP and rows == [] and swap.pending() is None


def test_tick_without_a_pending_swap_is_a_noop(tmp_path):
    fake = FakeListeners()
    swap, rows, _ = make(tmp_path, fake)
    swap.tick()
    assert fake.calls == [] and rows == []


def test_a_promote_failure_restores_the_old_port_and_rolls_back(tmp_path):
    fake = FakeListeners(promote_error=RuntimeError("boom"))
    swap, rows, _ = make(tmp_path, fake)
    assert swap.start(8444).ok
    decision = swap.confirm(8444)
    assert decision.action == console_port_swap.ROLLBACK and decision.reason == "promote_failed"
    until(lambda: swap.pending() is None)
    state = tmp_path / "netcfg"
    assert console_port_swap_state.read_port(state) == 443          # the saved port went back to the old one
    assert not console_port_swap_state.swap_exists(state)
    assert ("drop", "http_console_swap") in fake.calls
    assert rows[-1][0] == "console_port_swap_rollback" and "reason=promote_failed boom" in rows[-1][1]


def test_closing_the_second_listener_failing_is_reported_but_the_marker_is_still_removed(tmp_path):
    fake = FakeListeners(drop_error=RuntimeError("stuck"))
    swap, rows, clock = make(tmp_path, fake)
    assert swap.start(8444).ok
    clock["t"] += console_port_swap.WINDOW_S + 1
    swap.tick()
    assert swap.pending() is None and not console_port_swap_state.swap_exists(tmp_path / "netcfg")
    event, detail = rows[-1]
    assert event == "console_port_swap_rollback" and "reason=expired" in detail and "stuck" in detail


def test_a_late_background_rollback_of_a_swap_that_already_finished_does_nothing(tmp_path):
    fake = FakeListeners()
    swap, rows, _ = make(tmp_path, fake)
    assert swap.start(8444).ok
    stale = swap._swap
    swap._finish(stale)                      # the swap was settled by someone else in the meantime
    swap._rollback_locked(stale, "expired")
    assert ("drop", "http_console_swap") not in fake.calls
    assert [e for e, _ in rows] == ["console_port_swap_begin"]


def test_recover_on_boot_reports_a_marker_that_cannot_be_removed(tmp_path, monkeypatch):
    assert console_port_swap_state.write_swap(tmp_path, SWAP(443, 8444, 10.0, "b0")) is None
    monkeypatch.setattr(console_port_swap_state, "clear_swap", lambda d: False)
    rows = []
    console_port_exec.recover_on_boot(tmp_path, lambda e, d: rows.append((e, d)))
    assert rows == [("console_port_swap_rollback", "443<-8444 reason=restart (marker not removed)")]


def test_recover_on_boot_with_nothing_on_disk_journals_nothing(tmp_path):
    rows = []
    console_port_exec.recover_on_boot(tmp_path, lambda e, d: rows.append((e, d)))
    assert rows == []


# --- console_port_swap_state ------------------------------------------------------------------------------------


def test_a_missing_swap_marker_reads_as_none_and_a_marker_that_is_a_directory_too(tmp_path):
    assert console_port_swap_state.read_swap(tmp_path) is None
    (tmp_path / console_port_swap_state.SWAP_NAME).mkdir()          # exists but cannot be read as text
    assert console_port_swap_state.swap_exists(tmp_path)
    assert console_port_swap_state.read_swap(tmp_path) is None


def test_clear_swap_that_cannot_remove_the_marker_says_false(tmp_path):
    (tmp_path / console_port_swap_state.SWAP_NAME).mkdir()          # unlink on a directory raises OSError
    assert console_port_swap_state.clear_swap(tmp_path) is False
    assert console_port_swap_state.swap_exists(tmp_path)


def test_clear_swap_on_a_missing_marker_is_true(tmp_path):
    assert console_port_swap_state.clear_swap(tmp_path) is True


def test_take_crumb_turns_a_non_object_or_garbage_into_unreadable_and_removes_it(tmp_path):
    path = tmp_path / console_port_swap_state.CRUMB_NAME
    path.write_text("[1, 2]")
    assert console_port_swap_state.take_crumb(tmp_path) == {"reason": "unreadable"} and not path.exists()
    path.write_text("{garbage")
    assert console_port_swap_state.take_crumb(tmp_path) == {"reason": "unreadable"} and not path.exists()
    assert console_port_swap_state.take_crumb(tmp_path) is None


def test_take_crumb_still_returns_the_data_when_the_file_cannot_be_deleted(tmp_path, monkeypatch):
    console_port_swap_state.write_crumb(tmp_path, reason="boot", old=443, new=8444)
    real_unlink = Path.unlink

    def deny(self, *a, **k):
        if self.name == console_port_swap_state.CRUMB_NAME:
            raise PermissionError("denied")
        return real_unlink(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", deny)
    crumb = console_port_swap_state.take_crumb(tmp_path)
    assert crumb["reason"] == "boot" and crumb["old"] == 443 and crumb["new"] == 8444


def test_writes_into_a_path_blocked_by_a_file_return_an_error_string(tmp_path):
    blocker = tmp_path / "netcfg"
    blocker.write_text("a file, not a directory")
    assert "לא ניתן לכתוב" in console_port_swap_state.write_port(blocker, 8444)
    assert "לא ניתן לכתוב" in console_port_swap_state.write_crumb(blocker, reason="x", old=1, new=2)


def test_read_port_rejects_wrong_schema_and_non_numbers(tmp_path):
    f = tmp_path / console_port_swap_state.PORT_NAME
    for body in ('{"schema": 2, "port": 8444}', '{"schema": 1, "port": "8444"}', '{"schema": 1}', "[]", "nope"):
        f.write_text(body)
        assert console_port_swap_state.read_port(tmp_path) is None, body


# --- console_port_rollback --------------------------------------------------------------------------------------


def test_systemctl_try_restart_maps_the_exit_code_and_every_failure_to_a_bool(monkeypatch):
    seen = {}

    def ok(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(subprocess, "run", ok)
    assert console_port_rollback.systemctl_try_restart() is True
    assert seen["cmd"] == ["systemctl", "try-restart", console_port_rollback.SERVER_UNIT]

    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 5))
    assert console_port_rollback.systemctl_try_restart() is False

    def missing(cmd, **kw):
        raise FileNotFoundError("systemctl")
    monkeypatch.setattr(subprocess, "run", missing)
    assert console_port_rollback.systemctl_try_restart() is False

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 60)
    monkeypatch.setattr(subprocess, "run", slow)
    assert console_port_rollback.systemctl_try_restart() is False


def test_the_unit_does_not_delete_the_marker_when_the_crumb_cannot_be_written(tmp_path, monkeypatch):
    assert console_port_swap_state.write_swap(tmp_path, SWAP(443, 8444, 10.0, "b")) is None
    monkeypatch.setattr(console_port_swap_state, "write_crumb", lambda *a, **k: "disk full")
    assert console_port_rollback.run_once(tmp_path, mono=50.0, boot="b", restart=lambda: True) == "failed:disk full"
    assert console_port_swap_state.swap_exists(tmp_path)            # the next run tries again


def test_the_unit_reports_a_marker_that_would_not_go_away(tmp_path, monkeypatch):
    assert console_port_swap_state.write_swap(tmp_path, SWAP(443, 8444, 10.0, "b")) is None
    monkeypatch.setattr(console_port_swap_state, "clear_swap", lambda d: False)
    assert console_port_rollback.run_once(tmp_path, mono=50.0, boot="b", restart=lambda: True) == "failed:marker not removed"


def test_the_unit_default_clock_and_boot_id_are_used_when_not_injected(tmp_path, monkeypatch):
    monkeypatch.setattr(console_port_rollback.netcfg_rollback, "boot_id", lambda: "real-boot")
    assert console_port_swap_state.write_swap(tmp_path, SWAP(443, 8444, 0.0, "older-boot")) is None
    assert console_port_rollback.run_once(tmp_path, restart=lambda: pytest.fail("no restart for another boot")) \
        == "rolled-back:boot"


def test_main_prints_the_result_and_exits_nonzero_only_on_failure(tmp_path, capsys):
    assert console_port_rollback.main(["--state-dir", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == "console-port-rollback: none"
    (tmp_path / console_port_swap_state.SWAP_NAME).write_text("garbage")
    (tmp_path / console_port_swap_state.CRUMB_NAME).mkdir()          # the crumb cannot be written: failure
    assert console_port_rollback.main(["--state-dir", str(tmp_path)]) == 1
    assert capsys.readouterr().out.startswith("console-port-rollback: failed:")
    assert (tmp_path / console_port_swap_state.SWAP_NAME).exists()


# --- ports.Listeners (#5039) ------------------------------------------------------------------------------------


def _arm(mgr: ports.Listeners) -> None:
    mgr._lock = asyncio.Lock()


def test_add_open_of_an_id_that_exists_is_refused_and_leaves_the_first_alone():
    mgr = ports.Listeners()
    mgr.add("a", [lambda: None], port=1, hosts=["h"])
    _arm(mgr)
    with pytest.raises(ports.ListenerError, match="כבר רשום"):
        asyncio.run(mgr.add_open("a", [lambda: None], port=2, hosts=["h"]))
    assert mgr.spec("a")["port"] == 1


def test_add_open_whose_open_fails_forgets_the_registration(monkeypatch):
    mgr = ports.Listeners()
    _arm(mgr)

    async def fail(port_id, timeout=None):
        raise ports.ListenerError("no bind")
    monkeypatch.setattr(mgr, "_open", fail)
    with pytest.raises(ports.ListenerError, match="no bind"):
        asyncio.run(mgr.add_open("new", [lambda: None], port=9, hosts=["h"]))
    assert "new" not in mgr.ids() and "new" not in mgr._factories and "new" not in mgr._specs


def test_promote_of_a_listener_that_is_not_open_is_refused_without_closing_the_old_one(monkeypatch):
    mgr = ports.Listeners()
    mgr.add("main", [lambda: None], port=1, hosts=["h"])
    _arm(mgr)
    closed = []

    async def close(port_id, *a, **k):
        closed.append(port_id)
    monkeypatch.setattr(mgr, "_close", close)
    with pytest.raises(ports.ListenerError, match="אינו פתוח"):
        asyncio.run(mgr.promote("main", "never-added"))
    assert closed == [] and mgr.spec("main")["port"] == 1


def test_forget_drops_every_trace_of_a_listener():
    mgr = ports.Listeners()
    mgr.add("x", [lambda: None], port=5, hosts=["h"])
    mgr._wanted.add("x")
    mgr._rebind_down.add("x")
    mgr._forget("x")
    assert mgr.ids() == [] and "x" not in mgr._wanted and "x" not in mgr._rebind_down and "x" not in mgr._factories


def test_a_request_while_the_manager_is_not_running_is_an_error_and_the_coroutine_is_closed():
    mgr = ports.Listeners()
    _arm(mgr)
    for call in (lambda: mgr.request_add_open("p", [], port=1, hosts=[]), lambda: mgr.request_drop("p"),
                 lambda: mgr.request_promote("p", "q")):
        with pytest.raises(ports.ListenerError, match="אינו רץ"):
            call()


def test_a_threaded_listener_that_cannot_bind_is_a_listener_error_with_a_fixed_message():
    mgr = ports.Listeners()

    def start():
        raise OSError(98, "secret detail of the address in use")
    mgr.add_threaded("mtls", start=start, stop=lambda obj: None, port=7712, hosts=["h"])
    with pytest.raises(ports.ListenerError) as info:
        asyncio.run(mgr._open("mtls"))
    assert "secret detail" not in str(info.value) and "mtls" in str(info.value)


# --- server.main (#5039) ----------------------------------------------------------------------------------------


def test_a_console_port_confirmed_from_the_console_overrides_the_flag(tmp_path, capsys):
    from server import main
    state = tmp_path / "netcfg"
    assert console_port_swap_state.write_port(state, 8444) is None
    args = argparse.Namespace(data_dir=str(tmp_path), console_port=443)
    main._apply_saved_console_port(args)
    assert args.console_port == 8444 and "8444" in capsys.readouterr().out


def test_no_saved_port_or_the_same_port_leaves_the_flag_and_prints_nothing(tmp_path, capsys):
    from server import main
    args = argparse.Namespace(data_dir=str(tmp_path), console_port=443)
    main._apply_saved_console_port(args)
    assert args.console_port == 443
    console_port_swap_state.write_port(tmp_path / "netcfg", 443)
    main._apply_saved_console_port(args)
    assert args.console_port == 443 and capsys.readouterr().out == ""


def test_installing_the_swap_recovers_the_previous_run_and_wires_commit_back_to_the_args(tmp_path, monkeypatch):
    from server import main
    from server.net import console_port_api, netcfg_host
    state = tmp_path / "netcfg"
    assert console_port_swap_state.write_swap(state, SWAP(443, 8444, 10.0, "old-boot")) is None
    rows = []
    monkeypatch.setattr("server.db.journal", lambda conn, event, detail="", user="", **kw: rows.append((conn, event, detail)))
    monkeypatch.setattr(console_port_api, "round_active", lambda ctx: ctx == "ctx-busy")
    monkeypatch.setattr(netcfg_host, "timer_active", lambda unit: (True, f"active {unit}"))
    runtime = SimpleNamespace(conn="CONN", ctx="ctx-busy")
    args = SimpleNamespace(data_dir=str(tmp_path), console_port=443)
    holder: dict = {}
    main._install_console_port_swap(runtime, FakeListeners(), args, holder,
                                    lambda port: ([lambda: None], ["127.0.0.1"]))
    assert rows == [("CONN", "console_port_swap_rollback", "443<-8444 reason=restart")]   # the leftover marker became a row
    assert not console_port_swap_state.swap_exists(state)
    swap = holder["swap"]
    assert swap.round_active() is True and swap.guard_active() == (True, f"active {console_port_exec.TIMER}")
    verdict = swap.start(8444)
    assert not verdict.ok and "סבב" in verdict.reason                      # the round check is the real one, not a stub
    assert rows[-1][1] == "console_port_swap_refused"
    swap.on_commit(8444)
    assert args.console_port == 8444
