"""#5172 (wave 2 of #2215), part C: `server/system/serverlog.py`, `bootsplash.py`.

`serverlog`: a one-line mutation scan against `test_serverlog_3157.py` and `test_touch_map_wave2_server.py` left 24
survivors. They are every number and comparison of the flood guard (the 300 s quiet window, the 3600 s group cap, the
30 s flush, the 120-rows-an-hour budget), what the writer thread does when it is told to stop, and a handful of
one-line calls (`handleError`, `super().close()`, `log.exception`). The bridge was built with an injected clock and
`start=False` for exactly this, so each test here drives `take` / `flush_counts` / `_run` with a clock it moves by hand
and reads the journal rows the operator would see.

**Negative control:** see the PR body (`--mutate-base`: the production files are not changed in this PR).
"""

from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

from server import db
from server.system import bootsplash, serverlog

BASE = 5000.0
KEY = ("imagesrv.mod", False, "same message")
DETAIL = "mod: same message"
EVENTS = (serverlog.WARNING_EVENT, serverlog.ERROR_EVENT, serverlog.FLOOD_EVENT)


class Clock:
    def __init__(self, t: float = BASE):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def rig(tmp_path):
    conn = db.connect(tmp_path / "bridge.db")
    clock = Clock()
    return SimpleNamespace(conn=conn, clock=clock, bridge=serverlog.JournalBridge(conn, clock=clock, start=False))


def _rows(conn):
    marks = ",".join("?" * len(EVENTS))
    return [(r["event"], r["detail"]) for r in
            conn.execute(f"SELECT event, detail FROM journal WHERE event IN ({marks}) ORDER BY id", EVENTS)]


def _record(msg="boom", args=(), exc_info=None, name="imagesrv.mod"):
    return logging.LogRecord(name, logging.WARNING, __file__, 1, msg, args, exc_info)


# --- the text of a row ------------------------------------------------------------------------------------------

def test_the_detail_names_the_exception_even_when_there_is_no_traceback():
    exc = ValueError("bad value")
    assert serverlog._detail(_record("failed", exc_info=(ValueError, exc, None))) == "mod: failed -- ValueError: bad value"
    assert serverlog._detail(_record("failed", exc_info=(None, None, None))) == "mod: failed"


def test_a_detail_of_exactly_the_cap_is_kept_whole():
    msg = "x" * (serverlog.DETAIL_MAX - len("mod: "))
    assert serverlog._detail(_record(msg)) == "mod: " + msg


def test_a_detail_one_character_over_the_cap_is_cut_to_the_cap_with_an_ellipsis():
    msg = "x" * (serverlog.DETAIL_MAX - len("mod: ") + 1)
    cut = serverlog._detail(_record(msg))
    assert cut == ("mod: " + msg)[:serverlog.DETAIL_MAX - 1] + "…" and len(cut) == serverlog.DETAIL_MAX


# --- the handler: the stderr one, and the bridge's own start, close and failure path ----------------------------

@pytest.fixture
def clean_root():
    root = logging.getLogger()
    saved, level = list(root.handlers), root.level
    root.handlers[:] = [h for h in saved if not isinstance(h, (serverlog._LiveStderr, serverlog.JournalBridge))]
    yield root
    root.handlers[:] = saved
    root.setLevel(level)


def test_configure_adds_one_handler_that_writes_to_the_live_stderr_and_is_idempotent(clean_root, capsys):
    serverlog.configure()
    serverlog.configure()
    assert len([h for h in clean_root.handlers if isinstance(h, serverlog._LiveStderr)]) == 1
    assert clean_root.level == logging.INFO
    logging.getLogger("imagesrv.neg5172").warning("hello %s", "there")
    assert "WARNING imagesrv.neg5172: hello there" in capsys.readouterr().err


def test_a_started_bridge_runs_a_daemon_thread_named_for_it_and_close_stops_it(tmp_path):
    bridge = serverlog.JournalBridge(db.connect(tmp_path / "started.db"))
    try:
        assert bridge._thread.daemon is True and bridge._thread.name == "journal-bridge"
    finally:
        bridge.close()
    assert not bridge._thread.is_alive()


def test_close_of_a_bridge_that_never_started_a_thread_is_quiet(rig):
    rig.bridge.close()


def test_close_tells_a_live_thread_to_stop_and_waits_five_seconds_for_it(rig):
    class Thread:
        joined: list = []

        def is_alive(self):
            return True

        def join(self, timeout=None):
            self.joined.append(timeout)

    rig.bridge._thread = thread = Thread()
    rig.bridge.close()
    assert thread.joined == [5] and rig.bridge._queue.get_nowait() is None


def test_close_also_runs_the_base_handlers_close(rig):
    rig.bridge.set_name("bridge-5172")
    assert logging.getHandlerByName("bridge-5172") is rig.bridge
    rig.bridge.close()
    assert logging.getHandlerByName("bridge-5172") is None


def test_a_record_that_cannot_be_formatted_goes_to_handle_error_and_is_not_queued(rig, monkeypatch):
    seen = []
    monkeypatch.setattr(rig.bridge, "handleError", seen.append)
    record = _record("needs %s and %s", ("one",))
    rig.bridge.emit(record)
    assert seen == [record] and rig.bridge._queue.empty()


# --- the writer thread's loop, driven by a queue that says what it returns ---------------------------------------

class ScriptedQueue:
    def __init__(self, *script, on_get=None):
        self.script, self.timeouts, self.on_get = list(script), [], on_get

    def get(self, timeout=None):
        self.timeouts.append(timeout)
        if self.on_get:
            self.on_get(len(self.timeouts))
        step = self.script.pop(0)
        if step is queue.Empty:
            raise queue.Empty
        return step


def test_the_loop_waits_a_third_of_the_flush_interval_for_the_next_record(rig):
    rig.bridge._queue = scripted = ScriptedQueue(None)
    rig.bridge._run()
    assert scripted.timeouts == [serverlog.FLUSH_S / 3]


def test_the_stop_signal_writes_the_pending_counter_and_closes_the_group(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 10
    rig.bridge.take(KEY, DETAIL)
    assert _rows(rig.conn) == [("server_warning", DETAIL)]
    rig.bridge._queue = ScriptedQueue(None)
    rig.bridge._run()
    assert _rows(rig.conn) == [("server_warning", DETAIL + " [+1 identical in 10s]")]
    assert rig.bridge._groups == {}


def test_a_quiet_loop_still_flushes_the_counters_every_round(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 31
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 31
    seen = []
    rig.bridge._queue = ScriptedQueue(queue.Empty, None, on_get=lambda n: seen.append(_rows(rig.conn)) if n == 2 else None)
    rig.bridge._run()
    assert seen == [[("server_warning", DETAIL + " [+1 identical in 31s]")]]


def test_a_record_taken_in_the_loop_is_flushed_in_the_same_round(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 31
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 31
    seen = []
    rig.bridge._queue = ScriptedQueue((("imagesrv.other", False, "m"), "mod: other"), None,
                                      on_get=lambda n: seen.append(_rows(rig.conn)) if n == 2 else None)
    rig.bridge._run()
    assert seen[0][0] == ("server_warning", DETAIL + " [+1 identical in 31s]")
    assert seen[0][1] == ("server_warning", "mod: other")


def test_a_failed_write_is_logged_with_its_traceback_and_the_loop_goes_on(rig, monkeypatch, caplog):
    def broken(key, detail):
        raise RuntimeError("disk full")

    monkeypatch.setattr(rig.bridge, "take", broken)
    rig.bridge._queue = ScriptedQueue((KEY, DETAIL), None)
    with caplog.at_level(logging.ERROR, logger="imagesrv.serverlog"):
        rig.bridge._run()
    (record,) = [r for r in caplog.records if r.name == "imagesrv.serverlog"]
    assert record.getMessage() == "journal bridge: write failed" and record.exc_info[0] is RuntimeError


def test_bridge_to_journal_puts_one_bridge_on_the_root_and_hands_the_same_one_back(clean_root, tmp_path):
    conn = db.connect(tmp_path / "root.db")
    decoy = logging.NullHandler()
    clean_root.addHandler(decoy)
    first = serverlog.bridge_to_journal(conn)
    try:
        assert isinstance(first, serverlog.JournalBridge) and first in clean_root.handlers
        assert serverlog.bridge_to_journal(conn) is first
        assert [h for h in clean_root.handlers if isinstance(h, serverlog.JournalBridge)] == [first]
    finally:
        clean_root.removeHandler(first)
        clean_root.removeHandler(decoy)
        first.close()


# --- which records enter the queue, and what is counted when it is full -------------------------------------------

@pytest.mark.parametrize("name, ours", [
    ("imagesrv", True), ("imagesrv.mod", True), ("server.system.x", True), ("server.", True),
    ("imagesrvx", False), ("serverx", False), ("other.mod", False), ("", False)])
def test_ours_is_the_imagesrv_logger_and_whatever_is_under_imagesrv_or_server(name, ours):
    assert serverlog.ours(name) is ours


def test_a_started_bridge_thread_is_alive_until_it_is_closed(tmp_path):
    bridge = serverlog.JournalBridge(db.connect(tmp_path / "alive.db"))
    try:
        assert bridge._thread.is_alive()
    finally:
        bridge.close()


def test_a_record_from_a_module_that_is_not_the_servers_is_not_queued(rig):
    rig.bridge.emit(_record("boom", name="other.module"))
    assert rig.bridge._queue.empty()


def test_a_record_written_by_the_bridges_own_thread_is_not_queued_again(rig):
    rig.bridge._thread = threading.current_thread()
    rig.bridge.emit(_record("boom"))
    assert rig.bridge._queue.empty()


@pytest.mark.parametrize("level, is_error", [(logging.WARNING, False), (logging.ERROR, True), (logging.CRITICAL, True)])
def test_error_and_above_is_queued_as_an_error_and_a_warning_as_a_warning(rig, level, is_error):
    record = _record("boom")
    record.levelno = level
    rig.bridge.emit(record)
    assert rig.bridge._queue.get_nowait() == (("imagesrv.mod", is_error, "boom"), "mod: boom")


def test_a_full_queue_counts_each_lost_record_once_and_says_so_at_the_next_flush(rig, monkeypatch, tmp_path):
    monkeypatch.setattr(serverlog, "QUEUE_MAX", 1)
    bridge = serverlog.JournalBridge(rig.conn, clock=rig.clock, start=False)
    bridge.emit(_record("first"))
    bridge.emit(_record("second"))
    bridge.emit(_record("third"))
    assert bridge._lost == 2
    bridge.flush_counts()
    assert _rows(rig.conn) == [("journal_flood", "server_warning: +2 lost, the queue was full")]
    assert bridge._lost == 0
    bridge.flush_counts()
    assert len(_rows(rig.conn)) == 1


# --- take: one row, then a counter, until the quiet window or the group cap ---------------------------------------

def test_the_same_warning_exactly_one_quiet_window_later_is_a_new_row(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += serverlog.GROUP_QUIET_S
    rig.bridge.take(KEY, DETAIL)
    assert _rows(rig.conn) == [("server_warning", DETAIL), ("server_warning", DETAIL)]


def test_the_same_warning_one_second_inside_the_quiet_window_is_only_counted(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += serverlog.GROUP_QUIET_S - 1
    rig.bridge.take(KEY, DETAIL)
    assert _rows(rig.conn) == [("server_warning", DETAIL)] and rig.bridge._groups[KEY].count == 1


def test_a_flood_that_never_goes_quiet_still_starts_a_new_row_at_the_group_cap(rig):
    rig.bridge.take(KEY, DETAIL)
    for _ in range(12):
        rig.clock.t += 299
        rig.bridge.take(KEY, DETAIL)
    assert _rows(rig.conn) == [("server_warning", DETAIL)]
    rig.clock.t = BASE + serverlog.GROUP_MAX_S - 1
    rig.bridge.take(KEY, DETAIL)
    assert len(_rows(rig.conn)) == 1
    rig.clock.t = BASE + serverlog.GROUP_MAX_S
    rig.bridge.take(KEY, DETAIL)
    assert _rows(rig.conn) == [("server_warning", DETAIL + " [+13 identical in 3599s]"), ("server_warning", DETAIL)]


def test_a_group_that_went_quiet_gets_its_final_count_when_the_next_one_starts(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 100
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 400
    rig.bridge.take(KEY, DETAIL)
    assert _rows(rig.conn) == [("server_warning", DETAIL + " [+1 identical in 100s]"), ("server_warning", DETAIL)]


def test_an_error_is_its_own_event(rig):
    rig.bridge.take(("imagesrv.mod", True, "bad"), "mod: bad")
    assert _rows(rig.conn) == [("server_error", "mod: bad")]


# --- the budget: 120 different rows an hour, the rest counted ---------------------------------------------------

def test_the_budget_of_new_rows_resets_after_an_hour_and_says_how_many_it_dropped(rig):
    for i in range(serverlog.NEW_ROWS_PER_HOUR):
        rig.bridge.take((f"imagesrv.m{i}", False, "m"), f"mod: {i}")
    assert len(_rows(rig.conn)) == 120
    rig.clock.t = BASE + 10
    flood = ("journal_flood", "server_warning: over 120 different in 3600s -- the rest are counted, not journaled one by one")
    rig.bridge.take(("imagesrv.over1", False, "m"), "mod: over1")
    assert _rows(rig.conn)[120:] == [flood]              # said at the first drop...
    rig.bridge.take(("imagesrv.over2", False, "m"), "mod: over2")
    assert _rows(rig.conn)[120:] == [flood]              # ...and only then
    rig.clock.t = BASE + serverlog.BUDGET_WINDOW_S - 1
    rig.bridge.take(("imagesrv.over3", False, "m"), "mod: over3")
    assert _rows(rig.conn)[120:] == [flood]
    rig.clock.t = BASE + serverlog.BUDGET_WINDOW_S
    rig.bridge.take(("imagesrv.fresh", False, "m"), "mod: fresh")
    assert _rows(rig.conn)[120:] == [
        flood,
        ("journal_flood", "server_warning: +3 more different not journaled one by one in the last 3600s"),
        ("server_warning", "mod: fresh")]
    # the new hour starts with an empty budget: 119 more rows fit (120 with `fresh`), the 121st is the first drop again
    for i in range(serverlog.NEW_ROWS_PER_HOUR - 1):
        rig.bridge.take((f"imagesrv.n{i}", False, "m"), f"mod: n{i}")
    assert len([r for r in _rows(rig.conn) if r[0] == "server_warning"]) == 2 * serverlog.NEW_ROWS_PER_HOUR
    rig.bridge.take(("imagesrv.late", False, "m"), "mod: late")
    assert _rows(rig.conn)[-1] == flood


def _over_the_budget(rig, dropped):
    for i in range(serverlog.NEW_ROWS_PER_HOUR + dropped):
        rig.bridge.take((f"imagesrv.m{i}", False, "m"), f"mod: {i}")
    return len(_rows(rig.conn))


def test_the_periodic_flush_says_how_many_were_dropped_once_the_hour_is_over_without_a_new_record(rig):
    before = _over_the_budget(rig, 3)
    rig.clock.t = BASE + serverlog.BUDGET_WINDOW_S - 1
    rig.bridge.flush_counts()
    assert len(_rows(rig.conn)) == before                    # still inside the hour: nothing said
    rig.clock.t = BASE + serverlog.BUDGET_WINDOW_S
    rig.bridge.flush_counts()
    assert _rows(rig.conn)[before:] == [
        ("journal_flood", "server_warning: +3 more different not journaled one by one in the last 3600s")]
    rig.bridge.flush_counts()
    assert len(_rows(rig.conn)) == before + 1                # said once


def test_the_final_flush_says_how_many_were_dropped_even_inside_the_hour(rig):
    before = _over_the_budget(rig, 2)
    rig.clock.t = BASE + 100
    rig.bridge.flush_counts(final=True)
    assert _rows(rig.conn)[before:] == [
        ("journal_flood", "server_warning: +2 more different not journaled one by one in the last 100s")]


# --- flush_counts: when a counter is written and when a group is closed ------------------------------------------

def test_a_group_stays_open_while_it_is_young_and_active(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 10
    rig.bridge.flush_counts()
    assert list(rig.bridge._groups) == [KEY]


def test_a_counter_is_written_at_most_every_flush_interval(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 1
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 1
    rig.bridge.flush_counts()
    assert _rows(rig.conn) == [("server_warning", DETAIL)]
    rig.clock.t = BASE + serverlog.FLUSH_S - 1
    rig.bridge.flush_counts()
    assert _rows(rig.conn) == [("server_warning", DETAIL)]
    rig.clock.t = BASE + serverlog.FLUSH_S
    rig.bridge.flush_counts()
    assert _rows(rig.conn) == [("server_warning", DETAIL + " [+1 identical in 1s]")]


def test_a_group_is_closed_exactly_one_quiet_window_after_its_last_repeat(rig):
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += 10
    rig.bridge.take(KEY, DETAIL)
    rig.clock.t += serverlog.GROUP_QUIET_S
    rig.bridge.flush_counts()
    assert rig.bridge._groups == {}
    assert _rows(rig.conn) == [("server_warning", DETAIL + " [+1 identical in 10s]")]


def test_a_group_is_closed_exactly_at_the_group_cap_even_while_it_is_still_repeating(rig):
    rig.bridge.take(KEY, DETAIL)
    for _ in range(12):
        rig.clock.t += 299
        rig.bridge.take(KEY, DETAIL)
    rig.clock.t = BASE + serverlog.GROUP_MAX_S - 1
    rig.bridge.flush_counts()
    assert list(rig.bridge._groups) == [KEY]
    rig.clock.t = BASE + serverlog.GROUP_MAX_S
    rig.bridge.flush_counts()
    assert rig.bridge._groups == {}


# --- bootsplash: the block, the frame, the write, the tty mode ---------------------------------------------------

def _block(w: int, h: int) -> bytes:
    """w x h XRGB8888 pixels, every one different."""
    return b"".join(bytes([r * 16 + c + 1, 7, 9, 0]) for r in range(h) for c in range(w))


def _expected_frame(block: bytes, bw: int, bh: int, w: int, h: int, stride: int) -> bytes:
    background, frame, top = block[:4], bytearray(), (h - bh) // 2
    for r in range(h):
        row = bytearray((background * (stride // 4 + 1))[:stride])
        if top <= r < top + bh:
            left = (w - bw) // 2 * 4
            row[left:left + bw * 4] = block[(r - top) * bw * 4:(r - top + 1) * bw * 4]
        frame += row
    return bytes(frame)


def test_log_prints_one_line_with_the_service_name_and_flushes_it(monkeypatch):
    seen = []
    monkeypatch.setattr(bootsplash, "print", lambda *a, **k: seen.append((a, k)), raising=False)
    bootsplash.log("hi")
    assert seen == [(("imagesrv-boot-splash: hi",), {"flush": True})]


def test_find_block_takes_the_first_block_by_name_with_its_size(tmp_path):
    (tmp_path / "splash-2x1.raw").write_bytes(bytes(8))
    (tmp_path / "splash-3x3.raw").write_bytes(bytes(36))
    assert bootsplash.find_block(tmp_path) == (tmp_path / "splash-2x1.raw", 2, 1)


def test_a_block_one_pixel_by_one_pixel_is_a_block(tmp_path):
    (tmp_path / "splash-1x1.raw").write_bytes(bytes(4))
    assert bootsplash.find_block(tmp_path) == (tmp_path / "splash-1x1.raw", 1, 1)


@pytest.mark.parametrize("name", ["splash-0x4.raw", "splash-4x0.raw"])
def test_a_block_with_a_zero_side_is_refused_even_though_its_size_adds_up(tmp_path, name):
    (tmp_path / name).write_bytes(b"")
    with pytest.raises(bootsplash.SplashError, match="is 0 bytes, not"):
        bootsplash.find_block(tmp_path)


def test_a_block_of_the_wrong_size_names_itself_and_the_size_it_has(tmp_path):
    (tmp_path / "splash-2x2.raw").write_bytes(bytes(15))
    (tmp_path / "splash-3x3.raw").write_bytes(bytes(36))
    with pytest.raises(bootsplash.SplashError) as raised:
        bootsplash.find_block(tmp_path)
    assert str(raised.value) == f"{tmp_path / 'splash-2x2.raw'} is 15 bytes, not 2x2 XRGB8888"


def test_a_block_name_that_is_not_two_numbers_names_the_first_block(tmp_path):
    (tmp_path / "splash-abxcd.raw").write_bytes(bytes(4))
    (tmp_path / "splash-zzxzz.raw").write_bytes(bytes(4))
    with pytest.raises(bootsplash.SplashError) as raised:
        bootsplash.find_block(tmp_path)
    assert str(raised.value) == "unreadable block name splash-abxcd.raw"


def test_a_directory_without_a_block_is_refused(tmp_path):
    with pytest.raises(bootsplash.SplashError, match="no prebuilt screen in"):
        bootsplash.find_block(tmp_path)


@pytest.mark.parametrize("w, h, stride", [(6, 4, 24), (7, 5, 30), (9, 6, 40)])
def test_the_block_is_centred_on_a_frame_filled_with_its_corner_pixel(w, h, stride):
    block = _block(2, 2)
    assert bootsplash.build_frame(block, 2, 2, w, h, stride) == _expected_frame(block, 2, 2, w, h, stride)


def test_a_block_as_big_as_the_screen_is_the_whole_frame():
    block = _block(3, 2)
    assert bootsplash.build_frame(block, 3, 2, 3, 2, 12) == block


@pytest.mark.parametrize("bw, bh, w, h, stride", [(4, 2, 3, 2, 12), (3, 3, 3, 2, 12), (3, 2, 3, 2, 11)])
def test_a_block_that_does_not_fit_the_screen_or_the_stride_is_refused(bw, bh, w, h, stride):
    with pytest.raises(bootsplash.SplashError, match="does not fit"):
        bootsplash.build_frame(_block(bw, bh), bw, bh, w, h, stride)


def test_paint_writes_the_whole_frame_through_an_unbuffered_file(tmp_path, monkeypatch):
    fb, blk, block = tmp_path / "fb0", tmp_path / "b.raw", _block(2, 2)
    fb.write_bytes(bytes(24 * 4))
    blk.write_bytes(block)
    opened, real_open = [], open

    def spy(path, mode, buffering=-1):
        opened.append((path, mode, buffering))
        return real_open(path, mode, buffering=buffering)

    monkeypatch.setattr(bootsplash, "open", spy, raising=False)
    bootsplash.paint(fb, (6, 4, 24, 32, "x"), blk, 2, 2)
    assert fb.read_bytes() == _expected_frame(block, 2, 2, 6, 4, 24)
    assert opened == [(fb, "r+b", 0)]


def test_paint_draws_xrgb8888_only(tmp_path):
    with pytest.raises(bootsplash.SplashError, match="16bpp framebuffer, only 32 is drawn"):
        bootsplash.paint(tmp_path / "fb0", (6, 4, 12, 16, "x"), tmp_path / "b.raw", 2, 2)


def test_paint_says_how_much_was_written_when_it_wrote_less_than_the_frame(tmp_path, monkeypatch):
    blk = tmp_path / "b.raw"
    blk.write_bytes(_block(2, 2))

    class Short:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def write(self, data):
            return len(data) - 1

    monkeypatch.setattr(bootsplash, "open", lambda *a, **k: Short(), raising=False)
    fb = tmp_path / "fb0"
    with pytest.raises(bootsplash.SplashError) as raised:
        bootsplash.paint(fb, (6, 4, 24, 32, "x"), blk, 2, 2)
    assert str(raised.value) == f"wrote 95 of 96 bytes to {fb}"


def test_paint_turns_a_framebuffer_that_cannot_be_opened_into_a_splash_error(tmp_path):
    blk = tmp_path / "b.raw"
    blk.write_bytes(_block(2, 2))
    with pytest.raises(bootsplash.SplashError, match="writing .*fb0 failed: "):
        bootsplash.paint(tmp_path / "missing" / "fb0", (6, 4, 24, 32, "x"), blk, 2, 2)


@pytest.mark.parametrize("value, graphics", [(1, True), (0, False), (2, False)])
def test_the_tty_is_in_graphics_mode_only_when_kdgetmode_says_one(tmp_path, monkeypatch, value, graphics):
    fcntl = pytest.importorskip("fcntl")
    tty, requests = tmp_path / "tty1", []
    tty.write_bytes(b"")

    def ioctl(fd, request, buf):
        requests.append(request)
        buf[:] = value.to_bytes(4, sys.byteorder)
        return 0

    monkeypatch.setattr(fcntl, "ioctl", ioctl)
    assert bootsplash.tty_is_graphics(tty) is graphics
    assert requests == [0x4B3B]


def test_a_tty_that_cannot_be_opened_is_unknown_and_says_so(tmp_path, capsys):
    tty = tmp_path / "no-tty"
    assert bootsplash.tty_is_graphics(tty) is None
    assert f"cannot open {tty} to read its mode" in capsys.readouterr().out


def test_a_tty_whose_mode_cannot_be_read_is_unknown_and_says_so(tmp_path, monkeypatch, capsys):
    fcntl = pytest.importorskip("fcntl")
    tty = tmp_path / "tty1"
    tty.write_bytes(b"")

    def ioctl(fd, request, buf):
        raise OSError("not a tty")

    monkeypatch.setattr(fcntl, "ioctl", ioctl)
    assert bootsplash.tty_is_graphics(tty) is None
    assert f"cannot read the mode of {tty}: not a tty" in capsys.readouterr().out


# --- bootsplash.run: the wait for the framebuffer, the first paint, the watch ------------------------------------

class Ticker:
    """A clock that only moves when `sleep` is called, and that refuses to be asked forever (a loop whose `sleep` was
    removed would otherwise hang the run instead of failing it)."""

    def __init__(self, start: float = 100.0):
        self.t, self.sleeps, self.asked, self.on_sleep = start, [], 0, []

    def __call__(self) -> float:
        self.asked += 1
        if self.asked > 5000:
            raise AssertionError("the loop never ended")
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds
        for hook in self.on_sleep:
            hook(len(self.sleeps))


class Splash:
    def __init__(self, tmp_path, monkeypatch):
        self.dir, self.root, self.fb, self.tty = tmp_path / "usr", tmp_path / "root", tmp_path / "fb0", tmp_path / "tty1"
        self.marker, self.block, self.ticker = tmp_path / "boot-splash.on", _block(2, 2), Ticker()
        self.dir.mkdir()
        (self.dir / "splash-2x2.raw").write_bytes(self.block)
        self.fb.write_bytes(b"")
        self.tty.write_bytes(b"")
        self.tty_answers: list = []          # what `tty_is_graphics` answers, in order; then False
        for name, value in (("SPLASH_DIR", self.dir), ("SYSROOT", self.root), ("FB_DEV", self.fb), ("TTY", self.tty),
                            ("MARKER", self.marker), ("FB_WAIT_S", 2.0), ("WATCH_S", 2.0), ("POLL_S", 0.5)):
            monkeypatch.setattr(bootsplash, name, value)
        monkeypatch.setattr(bootsplash, "tty_is_graphics",
                            lambda tty: self.tty_answers.pop(0) if self.tty_answers else False)

    def set_mode(self, w=6, h=4, stride=24, bpp=32, name="testfb"):
        sysdir = self.root / "sys/class/graphics/fb0"
        sysdir.mkdir(parents=True, exist_ok=True)
        (sysdir / "virtual_size").write_text(f"{w},{h}\n")
        (sysdir / "stride").write_text(f"{stride}\n")
        (sysdir / "bits_per_pixel").write_text(f"{bpp}\n")
        (sysdir / "name").write_text(f"{name}\n")

    def run(self) -> int:
        return bootsplash.run(clock=self.ticker, sleep=self.ticker.sleep)


@pytest.fixture
def splash(tmp_path, monkeypatch):
    return Splash(tmp_path, monkeypatch)


def _said(capsys):
    return capsys.readouterr().out.splitlines()


def test_without_a_framebuffer_it_polls_until_the_wait_is_over_and_leaves_the_text_console(splash, capsys):
    assert splash.run() == 0
    assert splash.ticker.sleeps == [0.5] * 4
    assert _said(capsys) == [f"imagesrv-boot-splash: no framebuffer at {splash.fb} after 2s -- the text console stays (nothing to paint on)"]


def test_a_framebuffer_that_appears_while_it_waits_is_painted(splash, capsys, monkeypatch):
    monkeypatch.setattr(bootsplash, "WATCH_S", 0.0)
    splash.ticker.on_sleep.append(lambda n: splash.set_mode() if n == 3 else None)
    assert splash.run() == 0
    assert splash.ticker.sleeps == [0.5] * 3
    assert splash.fb.read_bytes() == _expected_frame(splash.block, 2, 2, 6, 4, 24)


def test_a_framebuffer_that_is_already_there_is_not_waited_for(splash, monkeypatch):
    monkeypatch.setattr(bootsplash, "WATCH_S", 0.0)
    splash.set_mode()
    splash.run()
    assert splash.ticker.sleeps == []


def test_the_first_paint_is_the_frame_the_marker_the_hidden_cursor_and_one_line(splash, capsys, monkeypatch):
    monkeypatch.setattr(bootsplash, "WATCH_S", 0.0)
    splash.set_mode(name="vmwgfx")
    assert splash.run() == 0
    assert splash.fb.read_bytes() == _expected_frame(splash.block, 2, 2, 6, 4, 24)
    assert splash.marker.read_bytes() == b""
    assert splash.tty.read_bytes() == bootsplash.HIDE_CURSOR
    assert "imagesrv-boot-splash: the boot screen is up (6x4, vmwgfx) after 0.0s" in _said(capsys)


def test_a_framebuffer_without_a_name_is_called_by_its_device_name(splash, capsys, monkeypatch):
    monkeypatch.setattr(bootsplash, "WATCH_S", 0.0)
    splash.set_mode(name="")
    splash.run()
    assert "imagesrv-boot-splash: the boot screen is up (6x4, fb0) after 0.0s" in _said(capsys)


def test_when_the_dcui_already_has_tty1_nothing_is_painted(splash, capsys):
    splash.set_mode()
    splash.tty_answers = [True]
    assert splash.run() == 0
    assert splash.fb.read_bytes() == b"" and not splash.marker.exists()
    assert _said(capsys) == ["imagesrv-boot-splash: tty1 is already in graphics mode -- the DCUI has it, nothing painted"]


def test_a_marker_that_cannot_be_written_is_said_and_the_picture_stays(splash, capsys, monkeypatch):
    monkeypatch.setattr(bootsplash, "WATCH_S", 0.0)
    monkeypatch.setattr(bootsplash, "MARKER", splash.marker.parent / "missing" / "on")
    splash.set_mode()
    assert splash.run() == 0
    lines = _said(capsys)
    assert [line for line in lines if line.startswith(f"imagesrv-boot-splash: cannot write {bootsplash.MARKER} -- firstboot will print over the picture: ")]
    assert [line for line in lines if line.startswith("imagesrv-boot-splash: the boot screen is up (6x4, testfb)")]
    assert splash.fb.read_bytes() == _expected_frame(splash.block, 2, 2, 6, 4, 24)


def test_the_watch_polls_every_half_second_until_the_watch_time_is_over(splash, capsys):
    splash.set_mode()
    assert splash.run() == 0
    assert splash.ticker.sleeps == [0.5] * 4
    assert _said(capsys)[-1] == ("imagesrv-boot-splash: the watch ended after 2.0s and the DCUI never took tty1 -- "
                                 "the boot screen stays (#3127, A-SYS-13)")


def test_the_watch_stops_when_the_mode_of_tty1_becomes_unknown(splash, capsys):
    splash.set_mode()
    splash.tty_answers = [False, None]
    assert splash.run() == 0
    assert _said(capsys)[-1] == ("imagesrv-boot-splash: tty1's mode is unknown -- the watch stops rather than paint over "
                                 "the DCUI (after 0.5s)")


def test_the_watch_stops_when_the_dcui_takes_tty1(splash, capsys):
    splash.set_mode()
    splash.tty_answers = [False, False, True]
    assert splash.run() == 0
    assert _said(capsys)[-1] == "imagesrv-boot-splash: the DCUI has tty1 -- done, the boot screen was up 1.0s"


def test_a_framebuffer_that_changes_mode_is_painted_again_at_its_new_size(splash, capsys):
    splash.set_mode()
    def change(n):
        if n == 1:
            splash.tty.write_bytes(b"x")                 # whatever the console wrote since the first paint
            splash.set_mode(8, 6, 32, name="hyperv_drm")

    splash.ticker.on_sleep.append(change)
    assert splash.run() == 0
    assert splash.tty.read_bytes() == bootsplash.HIDE_CURSOR          # the new picture hides the cursor again
    assert splash.fb.read_bytes()[:8 * 6 * 4] == _expected_frame(splash.block, 2, 2, 8, 6, 32)[:8 * 6 * 4]
    assert "imagesrv-boot-splash: the framebuffer changed -- painted again (8x6, hyperv_drm)" in _said(capsys)


def test_an_unchanged_mode_is_not_painted_again(splash, capsys):
    splash.set_mode()
    splash.run()
    assert not [line for line in _said(capsys) if "painted again" in line]


def test_a_framebuffer_that_disappears_during_the_watch_is_not_painted_over_nothing(splash, capsys):
    import shutil
    splash.set_mode()
    splash.ticker.on_sleep.append(lambda n: shutil.rmtree(splash.root / "sys/class/graphics/fb0") if n == 1 else None)
    assert splash.run() == 0
    assert splash.fb.read_bytes() == _expected_frame(splash.block, 2, 2, 6, 4, 24)
    assert not [line for line in _said(capsys) if "painted again" in line or "FAILED" in line]


def test_main_returns_one_and_says_why_when_it_should_have_painted_and_could_not(splash, capsys):
    (splash.dir / "splash-2x2.raw").unlink()
    assert bootsplash.main() == 1
    assert _said(capsys) == [f"imagesrv-boot-splash: FAILED: no prebuilt screen in {splash.dir}"]


def test_main_returns_what_run_returned(splash, monkeypatch):
    monkeypatch.setattr(bootsplash, "WATCH_S", 0.0)
    splash.set_mode()
    monkeypatch.setattr(bootsplash, "run", lambda: 0)
    assert bootsplash.main() == 0


def _as_a_script(tmp_path, *, with_block: bool):
    splash_dir = tmp_path / "usr"
    splash_dir.mkdir()
    if with_block:
        (splash_dir / "splash-2x2.raw").write_bytes(_block(2, 2))
    env = {"PATH": "/usr/bin:/bin", "IMAGESRV_SPLASH_DIR": str(splash_dir), "IMAGESRV_SYSROOT": str(tmp_path / "root"),
           "IMAGESRV_FB_DEV": str(tmp_path / "fb0"), "IMAGESRV_SPLASH_TTY": str(tmp_path / "tty1"),
           "IMAGESRV_SPLASH_MARKER": str(tmp_path / "on"), "IMAGESRV_SPLASH_FB_WAIT_S": "0"}
    return subprocess.run([sys.executable, bootsplash.__file__], env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)


def test_run_as_a_script_exits_one_when_it_should_have_painted_and_could_not(tmp_path):
    done = _as_a_script(tmp_path, with_block=False)
    assert done.returncode == 1
    assert done.stdout.splitlines() == [f"imagesrv-boot-splash: FAILED: no prebuilt screen in {tmp_path / 'usr'}"]


def test_run_as_a_script_exits_zero_when_there_is_nothing_to_paint_on(tmp_path):
    done = _as_a_script(tmp_path, with_block=True)
    assert done.returncode == 0
    assert "no framebuffer at" in done.stdout and "the text console stays" in done.stdout


def test_hide_cursor_stops_the_blink_and_hides_the_cursor_through_unbuffered_files(tmp_path, monkeypatch):
    blink, tty = tmp_path / "sys/class/graphics/fbcon/cursor_blink", tmp_path / "tty1"
    blink.parent.mkdir(parents=True)
    blink.write_bytes(b"1")
    tty.write_bytes(b"")
    opened, real_open = [], open

    def spy(path, mode, buffering=-1):
        opened.append((path, mode, buffering))
        return real_open(path, mode, buffering=buffering)

    monkeypatch.setattr(bootsplash, "open", spy, raising=False)
    bootsplash.hide_cursor(tty, tmp_path)
    assert (blink.read_bytes(), tty.read_bytes()) == (b"0", bootsplash.HIDE_CURSOR)
    assert opened == [(blink, "wb", 0), (tty, "wb", 0)]


def test_hide_cursor_says_what_it_could_not_write_and_still_hides_the_cursor(tmp_path, capsys):
    tty = tmp_path / "tty1"
    tty.write_bytes(b"")
    bootsplash.hide_cursor(tty, tmp_path)
    blink = tmp_path / "sys/class/graphics/fbcon/cursor_blink"
    (line,) = _said(capsys)
    assert line.startswith(f"imagesrv-boot-splash: the cursor may stay visible: {blink}: ")
    assert tty.read_bytes() == bootsplash.HIDE_CURSOR


def test_the_tty_is_closed_after_its_mode_was_asked(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    import os as real_os
    tty, opened, closed = tmp_path / "tty1", [], []
    tty.write_bytes(b"")
    real_open, real_close = real_os.open, real_os.close

    def spy_open(path, *args, **kwargs):
        fd = real_open(path, *args, **kwargs)
        if str(path) == str(tty):
            opened.append(fd)
        return fd

    def spy_close(fd):
        closed.append(fd)
        real_close(fd)

    monkeypatch.setattr(fcntl, "ioctl", lambda fd, request, buf: 0)
    monkeypatch.setattr(real_os, "open", spy_open)
    monkeypatch.setattr(real_os, "close", spy_close)
    assert bootsplash.tty_is_graphics(tty) is False
    monkeypatch.undo()
    assert len(opened) == 1 and opened[0] in closed
