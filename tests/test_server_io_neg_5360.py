"""#5360 -- `server/learn/server_io.py`: the library disk on the server during a wave, and what the learning may blame on the network.

`test_server_io_1884.py`, `test_server_io_chunk_wave_3064.py` and `test_server_io_sender_3508.py` cover the feature (a wave measured from two
snapshots, the verdict by the library disk alone, the sender's wait as the evidence). What is asserted here is the module on inputs made
here, at the edges: which /proc line is the library's and which field is which, what is "not measured" (None) and what is zero, the two
thresholds and the sender's share exactly on and a step off their lines, the clocks (wall for `util`, the stream for the rest), what is
written to the table and to the journal (and with which round), and the health row's five states.

Mutation check (#5360, 105 curated one-line mutants of `server_io.py`, each run alone against this file): 104 are killed. One is
equivalent and stays alive, and is written down here instead of being tested around: the early `if device is None: return out` in
`_diskstats` replaced by `if False`. With no device the loop below it compares each line's name with `None`, never matches, and returns the
same all-None dict.
"""

from __future__ import annotations

import json
import logging
import os
from types import SimpleNamespace

import pytest

from server import db
from server.learn import server_io


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _snap(at, dev="nvme0n1p2", r=0, w=0, io=0, rios=0, wios=0, ios_ms=0, some=0, full=0):
    return {"at": at, "device": dev, "read_sectors": r, "write_sectors": w, "io_ms": io,
            "read_ios": rios, "write_ios": wios, "ios_ms": ios_ms, "psi_some_us": some, "psi_full_us": full}


# --- /proc: which line, which field ------------------------------------------------------------------------------------------------------


def _write_stats(proc, *lines):
    proc.mkdir(parents=True, exist_ok=True)
    (proc / "diskstats").write_text("\n".join(lines) + "\n", encoding="ascii")
    return proc


def test_the_device_of_the_library_is_the_line_with_the_major_and_minor_of_its_root(tmp_path):
    dev = os.stat(tmp_path).st_dev
    ma, mi = os.major(dev), os.minor(dev)
    proc = _write_stats(tmp_path / "proc", f"{ma} {mi + 1} other 1 2 3", f"{ma + 1} {mi} elsewhere 1 2 3", f"{ma} {mi} mine 1 2 3")
    assert server_io._device_of(tmp_path, proc) == "mine"


def test_a_short_line_is_skipped_and_a_line_of_exactly_three_fields_is_enough(tmp_path):
    dev = os.stat(tmp_path).st_dev
    ma, mi = os.major(dev), os.minor(dev)
    assert server_io._device_of(tmp_path, _write_stats(tmp_path / "p1", f"{ma} {mi}", "", f"{ma} {mi} three")) == "three"
    assert server_io._device_of(tmp_path, _write_stats(tmp_path / "p2", f"{ma} {mi}")) is None


def test_a_library_with_no_line_or_no_file_or_no_root_has_no_device_and_nothing_is_raised(tmp_path):
    assert server_io._device_of(tmp_path, _write_stats(tmp_path / "p", "1 2 nope")) is None
    assert server_io._device_of(tmp_path, tmp_path / "missing") is None
    dev = os.stat(tmp_path).st_dev
    assert server_io._device_of(tmp_path / "no-such-root", _write_stats(tmp_path / "q", f"{os.major(dev)} {os.minor(dev)} x")) is None


STATS = "8 0 dev 11 22 33 44 55 66 77 88 99 1010"


def test_every_counter_is_read_from_its_own_field(tmp_path):
    proc = _write_stats(tmp_path / "proc", "8 0 other 1 1 1 1 1 1 1 1 1 1", STATS, "8 0 dev 9 9 9 9 9 9 9 9 9 9")
    assert server_io._diskstats(proc, "dev") == {"read_sectors": 33, "write_sectors": 77, "io_ms": 1010,
                                                 "read_ios": 11, "write_ios": 55, "ios_ms": 44 + 88}


def test_a_line_of_twelve_fields_is_not_a_full_line_and_a_name_that_only_starts_like_it_is_not_the_device(tmp_path):
    empty = {"read_sectors": None, "write_sectors": None, "io_ms": None, "read_ios": None, "write_ios": None, "ios_ms": None}
    assert server_io._diskstats(_write_stats(tmp_path / "a", "8 0 dev 11 22 33 44 55 66 77 88 99"), "dev") == empty
    assert server_io._diskstats(_write_stats(tmp_path / "b", "8 0 dev1 11 22 33 44 55 66 77 88 99 1010"), "dev") == empty
    assert server_io._diskstats(_write_stats(tmp_path / "c", STATS), None) == empty
    assert server_io._diskstats(tmp_path / "missing", "dev") == empty
    assert server_io._diskstats(_write_stats(tmp_path / "d", "8 0 dev 11 22 x 44 55 66 77 88 99 1010"), "dev") == empty


def test_the_pressure_totals_are_read_by_name_wherever_they_stand_in_the_line(tmp_path):
    proc = tmp_path / "proc"
    (proc / "pressure").mkdir(parents=True)
    (proc / "pressure" / "io").write_text("some total=5 avg10=0.10\nfull avg10=0.00 avg60=0.00 total=9\nother total=77\n", encoding="ascii")
    assert server_io._psi(proc) == {"psi_some_us": 5, "psi_full_us": 9}
    (proc / "pressure" / "io").write_text("some avg10=0.10\nfull avg10=0.00 total=8\n", encoding="ascii")
    assert server_io._psi(proc) == {"psi_some_us": None, "psi_full_us": 8}
    (proc / "pressure" / "io").write_text("some totx=99 total=5\n", encoding="ascii")
    assert server_io._psi(proc)["psi_some_us"] == 5
    (proc / "pressure" / "io").write_text("some avg10=0.10 total=abc\n", encoding="ascii")
    assert server_io._psi(proc) == {"psi_some_us": None, "psi_full_us": None}


def test_a_snapshot_is_the_time_the_device_the_counters_and_the_pressure_together(tmp_path, monkeypatch):
    dev = os.stat(tmp_path).st_dev
    proc = _write_stats(tmp_path / "proc", f"{os.major(dev)} {os.minor(dev)} mine 11 22 33 44 55 66 77 88 99 1010")
    (proc / "pressure").mkdir()
    (proc / "pressure" / "io").write_text("some total=5\nfull total=9\n", encoding="ascii")
    monkeypatch.setattr(server_io.time, "time", lambda: 1234.5)
    assert server_io.snapshot(tmp_path, proc) == {"at": 1234.5, "device": "mine", "read_sectors": 33, "write_sectors": 77, "io_ms": 1010,
                                                  "read_ios": 11, "write_ios": 55, "ios_ms": 132, "psi_some_us": 5, "psi_full_us": 9}


# --- begin -------------------------------------------------------------------------------------------------------------------------------


def test_begin_stores_the_first_snapshot_and_a_second_begin_replaces_it(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(server_io, "snapshot", lambda root, proc=server_io.PROC: _snap(1.0))
    server_io.begin(conn, "wave", "ses_a", tmp_path)
    monkeypatch.setattr(server_io, "snapshot", lambda root, proc=server_io.PROC: _snap(2.0))
    server_io.begin(conn, "wave", "ses_a", tmp_path)
    server_io.begin(conn, "capture", "ses_a", tmp_path)
    rows = conn.execute("SELECT kind, ref, start_json, started_at FROM server_io ORDER BY kind").fetchall()
    assert [(r["kind"], r["ref"], json.loads(r["start_json"])["at"]) for r in rows] == [("capture", "ses_a", 2.0), ("wave", "ses_a", 2.0)]
    assert all(r["started_at"] for r in rows)


def test_begin_never_raises_and_says_so_in_the_log(conn, tmp_path, monkeypatch, caplog):
    def boom(root, proc=server_io.PROC):
        raise RuntimeError("no snapshot")
    monkeypatch.setattr(server_io, "snapshot", boom)
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert server_io.begin(conn, "wave", "ses_a", tmp_path) is None
    assert "server I/O snapshot of wave ses_a failed" in caplog.text
    assert conn.execute("SELECT COUNT(*) FROM server_io").fetchone()[0] == 0


# --- the small readers -------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("a, b, want", [(5, 9, 4), (5, 5, 0), (9, 5, None), (None, 5, None), (5, None, None), (5.0, 9, None),
                                        (5, 9.0, None), ("5", 9, None)])
def test_a_delta_is_the_growth_of_a_counter_and_a_counter_that_went_back_or_was_not_read_is_none(a, b, want):
    assert server_io._delta({"k": a}, {"k": b}, "k") == want
    assert server_io._delta({}, {"k": 1}, "k") is None


@pytest.mark.parametrize("value, want", [(0, True), (7, True), (-1, False), (True, False), (False, False), (1.5, False), ("1", False), (None, False)])
def test_a_count_is_a_whole_number_from_zero_and_not_a_bool(value, want):
    assert bool(server_io._count(value)) is want


@pytest.mark.parametrize("sender, want", [({"first_pass_s": 12}, 12), ({"first_pass_s": 0.5}, 0.5), ({"first_pass_s": 0}, None),
                                          ({"first_pass_s": -3}, None), ({"first_pass_s": True}, None), ({"first_pass_s": "9"}, None),
                                          ({}, None), (None, None), ("x", None), ([("first_pass_s", 5)], None)])
def test_the_length_of_the_first_pass_is_a_positive_number(sender, want):
    assert server_io._seconds(sender) == want


# --- sender_asleep -----------------------------------------------------------------------------------------------------------------------


def _paced(wire, disk, seconds=100):
    return {"paced_ms": {"wire": wire, "disk": disk}, "first_pass_s": seconds}


def test_a_sender_asleep_exactly_a_quarter_of_the_first_pass_is_not_paced_and_one_millisecond_more_is():
    assert server_io.SENDER_ASLEEP_MAX == 0.25
    assert server_io.sender_asleep(_paced(15_000, 10_000)) is None
    assert server_io.sender_asleep(_paced(15_000, 10_001)) == "sender_paced"
    assert server_io.sender_asleep(_paced(0, 0)) is None


@pytest.mark.parametrize("sender", [None, {}, "x", {"first_pass_s": 100}, {"paced_ms": {"wire": 1, "disk": 1}}, {"paced_ms": {"wire": 1}, "first_pass_s": 100},
                                    {"paced_ms": {"disk": 1}, "first_pass_s": 100}, {"paced_ms": [1, 1], "first_pass_s": 100},
                                    {"paced_ms": {"wire": True, "disk": 1}, "first_pass_s": 100},
                                    {"paced_ms": {"wire": 1, "disk": -1}, "first_pass_s": 100},
                                    {"paced_ms": {"wire": 1, "disk": 1.5}, "first_pass_s": 100},
                                    {"paced_ms": {"wire": 1, "disk": 1}, "first_pass_s": 0}])
def test_a_sender_with_a_missing_or_unreadable_sleep_or_pass_is_not_measured_and_not_awake(sender):
    assert server_io.sender_asleep(sender) == "sender_not_measured"


# --- library_wait ------------------------------------------------------------------------------------------------------------------------


def test_an_inline_reader_waits_in_its_reads_and_a_reader_thread_in_its_empty_queue():
    stats = {"read_ms": 25_000, "readq_empty_ms": 10_000}
    assert server_io.library_wait({"first_pass_s": 100, "sendstats": {"reader": "inline", **stats}}) == 0.25
    assert server_io.library_wait({"first_pass_s": 100, "sendstats": {"reader": "thread", **stats}}) == 0.1
    assert server_io.library_wait({"first_pass_s": 50, "sendstats": {"reader": "thread", "readq_empty_ms": 0}}) == 0.0


@pytest.mark.parametrize("sender", [None, {}, {"first_pass_s": 100}, {"first_pass_s": 100, "sendstats": "x"},
                                    {"first_pass_s": 100, "sendstats": {"read_ms": 5}},
                                    {"first_pass_s": 100, "sendstats": {"reader": 7, "read_ms": 5}},
                                    {"first_pass_s": 100, "sendstats": {"reader": "other", "read_ms": 5}},
                                    {"first_pass_s": 100, "sendstats": {"reader": "inline"}},
                                    {"first_pass_s": 100, "sendstats": {"reader": "inline", "read_ms": True}},
                                    {"first_pass_s": 100, "sendstats": {"reader": "inline", "read_ms": -1}},
                                    {"first_pass_s": 100, "sendstats": {"reader": "thread", "read_ms": 5}},
                                    {"first_pass_s": 0, "sendstats": {"reader": "inline", "read_ms": 5}},
                                    {"sendstats": {"reader": "inline", "read_ms": 5}}])
def test_a_wait_that_was_not_read_is_none_and_not_zero(sender):
    assert server_io.library_wait(sender) is None


# --- measure: the clocks and the null ---------------------------------------------------------------------------------------------------


def test_the_rates_and_the_pressure_are_per_second_of_the_stream_and_the_util_per_second_of_the_wall():
    got = server_io.measure(_snap(0), _snap(100, r=1_000_000, w=2_000_000, io=50_000, some=5 * 10 ** 6, full=2 * 10 ** 6), seconds=10)
    assert (got["seconds"], got["read_mbps"], got["write_mbps"]) == (10, 51.2, 102.4)
    assert (got["util"], got["psi_some"], got["psi_full"]) == (0.5, 0.5, 0.2)


@pytest.mark.parametrize("seconds", [None, 0, -5, True, "10", float("-inf")])
def test_a_stream_time_that_is_not_a_positive_number_falls_back_to_the_wall(seconds):
    got = server_io.measure(_snap(0), _snap(100, r=1_000_000, some=5 * 10 ** 6), seconds=seconds)
    assert got["seconds"] == 100 and got["read_mbps"] == 5.1 and got["psi_some"] == 0.05


def test_a_stream_time_of_a_fraction_is_accepted_and_shown_to_one_digit():
    got = server_io.measure(_snap(0), _snap(100, r=1_000_000), seconds=10.26)
    assert got["seconds"] == 10.3 and got["read_mbps"] == round(512_000_000 / 10.26 / 1e6, 1)


def test_no_time_at_all_measures_nothing_and_a_negative_wall_measures_nothing():
    for end_at in (0, -3):
        got = server_io.measure(_snap(0), _snap(end_at, r=1_000_000, w=1_000_000, io=500, some=5, full=5))
        assert (got["seconds"], got["read_mbps"], got["write_mbps"], got["util"], got["psi_some"], got["psi_full"]) == (None,) * 6
        assert got["basis"] is None


def test_the_util_and_the_pressure_are_a_share_that_stops_at_one():
    got = server_io.measure(_snap(0), _snap(100, io=500_000, some=500 * 10 ** 6, full=500 * 10 ** 6), seconds=10)
    assert got["util"] == 1.0 and got["psi_some"] == 1.0 and got["psi_full"] == 1.0


def test_the_util_is_cut_to_three_digits_and_the_await_to_one():
    got = server_io.measure(_snap(0), _snap(3, io=1_000, rios=3, ios_ms=100), seconds=3)
    assert got["util"] == 0.333 and got["await_ms"] == 33.3


def test_the_await_is_the_time_of_the_reads_and_the_writes_over_the_number_of_both():
    got = server_io.measure(_snap(0), _snap(100, rios=3, wios=2, ios_ms=50), seconds=100)
    assert got["await_ms"] == 10.0
    one_side = server_io.measure(_snap(0, rios=None), _snap(100, rios=3, wios=2, ios_ms=50), seconds=100)
    assert one_side["await_ms"] is None and one_side["basis"] is None                       # half of the requests are not known


def test_a_counter_that_was_not_read_is_none_in_its_own_field_and_does_not_take_the_others_with_it():
    got = server_io.measure(_snap(0, r=None), _snap(100, r=5, w=1_000_000, io=1_000, rios=1, ios_ms=1), seconds=100)
    assert got["read_mbps"] is None and got["write_mbps"] == 5.1 and got["util"] == 0.01
    got = server_io.measure(_snap(0, w=None), _snap(100, r=1_000_000, io=1_000, rios=1, ios_ms=1), seconds=100)
    assert got["write_mbps"] is None and got["read_mbps"] == 5.1
    got = server_io.measure(_snap(0, some=None), _snap(100, r=1_000_000, full=10 ** 6), seconds=100)
    assert got["psi_some"] is None and got["psi_full"] == 0.01


def test_two_snapshots_of_no_device_are_not_the_same_device():
    got = server_io.measure(_snap(0, dev=None, r=0), _snap(100, dev=None, r=1_000_000), seconds=100)
    assert got["device"] is None and got["read_mbps"] is None and got["basis"] is None
    same = server_io.measure(_snap(0), _snap(100), seconds=100)
    assert same["device"] == "nvme0n1p2"


# --- measure: the two thresholds --------------------------------------------------------------------------------------------------------


def _busy(util_io_ms, rios, ios_ms):
    return server_io.measure(_snap(0), _snap(100, io=util_io_ms, rios=rios, ios_ms=ios_ms), seconds=100)


def test_each_threshold_is_met_exactly_on_its_line_and_missed_a_step_below():
    assert (server_io.SERVER_DISK_UTIL, server_io.SERVER_DISK_AWAIT_MS) == (0.20, 10.0)
    assert _busy(20_000, 10, 100)["basis"] == "server_disk"                  # util 0.2 and await 10.0 exactly
    assert _busy(19_900, 10, 100)["basis"] == "ok"                           # util 0.199
    assert _busy(20_000, 10, 99)["basis"] == "ok"                            # await 9.9
    assert _busy(20_000, 0, 100)["basis"] == "ok"                            # no request finished: no await, so no slow
    assert _busy(100_000, 10, 100)["basis"] == "server_disk"


def test_no_basis_without_a_util_or_the_requests_or_their_time():
    assert server_io.measure(_snap(0, io=None), _snap(100, io=None, rios=10, ios_ms=100), seconds=100)["basis"] is None
    assert server_io.measure(_snap(0, rios=None), _snap(100, io=20_000, rios=10, ios_ms=100), seconds=100)["basis"] is None
    assert server_io.measure(_snap(0, wios=None), _snap(100, io=20_000, rios=10, ios_ms=100), seconds=100)["basis"] is None
    assert server_io.measure(_snap(0, ios_ms=None), _snap(100, io=20_000, rios=10, ios_ms=100), seconds=100)["basis"] is None


# --- measure: the sender's evidence ------------------------------------------------------------------------------------------------------


def _slow(sender, **kw):
    return server_io.measure(_snap(0), _snap(100, io=40_000, rios=10, ios_ms=200), seconds=100, sender=sender, need_sender=True, **kw)


def _inline(read_ms):
    return {"first_pass_s": 100, "sendstats": {"reader": "inline", "read_ms": read_ms}}


def test_a_busy_disk_the_sender_waited_for_a_quarter_of_the_pass_or_less_is_ok_and_more_is_server_disk():
    assert server_io.LIBRARY_WAIT_MAX == 0.25
    at_line = _slow(_inline(25_000))
    assert at_line["basis"] == "ok" and at_line["looked"] == "server_disk" and at_line["library_wait"] == 0.25
    over = _slow(_inline(25_001))
    assert over["basis"] == "server_disk" and "looked" not in over and "undecided" not in over
    assert _slow(_inline(0))["basis"] == "ok"


def test_the_wait_is_shown_to_three_digits_and_a_wait_nobody_reported_leaves_the_wave_undecided():
    assert _slow(_inline(12_345))["library_wait"] == 0.123
    got = _slow(None)
    assert (got["basis"], got["looked"], got["undecided"], got["library_wait"]) == (None, "server_disk", "sender_not_measured", None)
    assert _slow({"first_pass_s": 100})["undecided"] == "sender_not_measured"


def test_a_quiet_disk_is_ok_with_the_wait_recorded_and_nothing_more_and_an_unread_one_has_no_wait_key():
    quiet = server_io.measure(_snap(0), _snap(100, io=1_000, rios=10, ios_ms=100), seconds=100, sender=_inline(50_000), need_sender=True)
    assert quiet["basis"] == "ok" and quiet["library_wait"] == 0.5 and "looked" not in quiet and "undecided" not in quiet
    nobody = server_io.measure(_snap(0), _snap(100, io=1_000, rios=10, ios_ms=100), seconds=100, sender=None, need_sender=True)
    assert nobody["basis"] == "ok" and nobody["library_wait"] is None and "undecided" not in nobody     # nothing to decide on a quiet disk
    unread = server_io.measure(_snap(0, io=None), _snap(100, io=None, rios=10, ios_ms=100), seconds=100, sender=_inline(1), need_sender=True)
    assert unread["basis"] is None and "library_wait" not in unread


def test_the_sender_is_not_asked_when_the_wave_does_not_need_it():
    got = server_io.measure(_snap(0), _snap(100, io=40_000, rios=10, ios_ms=200), seconds=100, sender=_inline(0))
    assert got["basis"] == "server_disk" and "library_wait" not in got


# --- end ---------------------------------------------------------------------------------------------------------------------------------


def _seed(conn, kind, ref, start=None):
    conn.execute("INSERT OR REPLACE INTO server_io (kind, ref, started_at, start_json) VALUES (?,?,'x',?)",
                 (kind, ref, json.dumps(start or _snap(0))))
    conn.commit()


def _finish(conn, tmp_path, monkeypatch, kind, ref, end_snap, **kw):
    monkeypatch.setattr(server_io, "snapshot", lambda root, proc=server_io.PROC: end_snap)
    return server_io.end(conn, kind, ref, tmp_path, **kw)


SLOW_END = _snap(100, r=1_000_000, io=40_000, rios=10, ios_ms=200)


def _journal(conn):
    return [(r["event"], r["detail"], r["round_id"]) for r in conn.execute("SELECT event, detail, round_id FROM journal ORDER BY id")]


def test_a_wave_without_a_first_snapshot_has_no_result_writes_nothing_and_is_not_an_error(conn, tmp_path, monkeypatch, caplog):
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert _finish(conn, tmp_path, monkeypatch, "wave", "ses_none", SLOW_END, seconds=100) is None
        _seed(conn, "capture", "ses_none")
        assert _finish(conn, tmp_path, monkeypatch, "wave", "ses_none", SLOW_END, seconds=100) is None      # the other kind's row is not its row
    assert _journal(conn) == [] and caplog.text == ""                          # a wave that was never begun is normal, not a failure


def test_the_end_of_a_wave_does_not_touch_the_capture_of_the_same_name(conn, tmp_path, monkeypatch):
    _seed(conn, "wave", "ses_same")
    _seed(conn, "capture", "ses_same")
    _finish(conn, tmp_path, monkeypatch, "wave", "ses_same", SLOW_END, seconds=100)
    rows = {r["kind"]: r for r in conn.execute("SELECT kind, ended_at, result_json, basis FROM server_io WHERE ref = 'ses_same'")}
    assert rows["wave"]["ended_at"] and rows["wave"]["basis"] == "server_disk"
    assert rows["capture"]["ended_at"] is None and rows["capture"]["result_json"] is None and rows["capture"]["basis"] is None


def test_an_undecided_capture_is_journaled_without_a_round(conn, tmp_path, monkeypatch):
    _seed(conn, "capture", "ses_cu")
    _finish(conn, tmp_path, monkeypatch, "capture", "ses_cu", SLOW_END, seconds=100, sender=None, need_sender=True)
    ((event, detail, round_id),) = _journal(conn)
    assert event == "server_disk_undecided" and detail.startswith("capture ses_cu ") and round_id is None


def test_a_slow_wave_is_stored_and_journaled_with_the_numbers_and_its_round(conn, tmp_path, monkeypatch):
    _seed(conn, "wave", "ses_a")
    got = _finish(conn, tmp_path, monkeypatch, "wave", "ses_a", SLOW_END, seconds=100)
    row = conn.execute("SELECT * FROM server_io WHERE kind = 'wave' AND ref = 'ses_a'").fetchone()
    assert got["basis"] == "server_disk" and row["basis"] == "server_disk" and row["ended_at"] and json.loads(row["result_json"]) == got
    assert _journal(conn) == [("server_disk_slow", "wave ses_a read=5.1MB/s write=0.0MB/s util=40% await=20.0ms device=nvme0n1p2", "ses_a")]


def test_a_slow_capture_is_journaled_without_a_round(conn, tmp_path, monkeypatch):
    _seed(conn, "capture", "ses_c")
    _finish(conn, tmp_path, monkeypatch, "capture", "ses_c", SLOW_END, seconds=100)
    ((event, detail, round_id),) = _journal(conn)
    assert event == "server_disk_slow" and detail.startswith("capture ses_c read=") and round_id is None


def test_an_undecided_wave_is_journaled_with_its_reason_and_the_wait_that_was_not_measured(conn, tmp_path, monkeypatch):
    _seed(conn, "wave", "ses_u")
    got = _finish(conn, tmp_path, monkeypatch, "wave", "ses_u", SLOW_END, seconds=100, sender=None, need_sender=True)
    assert got["basis"] is None
    ((event, detail, round_id),) = _journal(conn)
    assert event == "server_disk_undecided" and round_id == "ses_u"
    assert detail.startswith("wave ses_u read=5.1MB/s write=0.0MB/s util=40% await=20.0ms device=nvme0n1p2 libwait=לא נמדד")
    assert detail.endswith(" why=sender_not_measured")
    assert conn.execute("SELECT basis FROM server_io WHERE ref = 'ses_u'").fetchone()["basis"] is None


def test_an_ok_wave_writes_no_journal_line_and_a_slow_one_with_a_wait_shows_it(conn, tmp_path, monkeypatch):
    _seed(conn, "wave", "ses_ok")
    got = _finish(conn, tmp_path, monkeypatch, "wave", "ses_ok", _snap(100, io=1_000, rios=10, ios_ms=100), seconds=100)
    assert got["basis"] == "ok" and _journal(conn) == []
    _seed(conn, "wave", "ses_w")
    _finish(conn, tmp_path, monkeypatch, "wave", "ses_w", SLOW_END, seconds=100, sender=_inline(30_000), need_sender=True)
    ((_event, detail, _round),) = _journal(conn)
    assert detail.endswith(" libwait=30%")


def test_an_end_that_fails_is_none_and_is_logged(conn, tmp_path, monkeypatch, caplog):
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json) VALUES ('wave', 'ses_bad', 'x', '{not json')")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert _finish(conn, tmp_path, monkeypatch, "wave", "ses_bad", SLOW_END) is None
    assert "server I/O result of wave ses_bad failed" in caplog.text


# --- _numbers ----------------------------------------------------------------------------------------------------------------------------


def test_the_numbers_line_says_not_measured_for_each_field_that_is_none():
    nothing = {"read_mbps": None, "write_mbps": None, "util": None, "await_ms": None, "device": None}
    line = server_io._numbers(nothing)
    assert line.startswith("read=לא נמדד") and " write=לא נמדד" in line and " util=לא נמדד" in line and " await=לא נמדד" in line
    assert line.endswith(" device=לא נקרא") and "libwait" not in line
    full = {"read_mbps": 40.04, "write_mbps": 2.0, "util": 0.456, "await_ms": 12.34, "device": "sda", "library_wait": 0.126}
    assert server_io._numbers(full) == "read=40.0MB/s write=2.0MB/s util=46% await=12.3ms device=sda libwait=13%"
    assert server_io._numbers({**full, "library_wait": None}).rsplit(" libwait=", 1)[1].startswith("לא נמדד")
    assert "libwait" not in server_io._numbers({k: v for k, v in full.items() if k != "library_wait"})


# --- bound / result_of -------------------------------------------------------------------------------------------------------------------


def _row(conn, kind, ref, result, basis, ended="2026-11-20T10:00:00+00:00"):
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, ended_at, result_json, basis) VALUES (?,?,?,?,?,?,?)",
                 (kind, ref, "x", "{}", ended, None if result is None else json.dumps(result), basis))
    conn.commit()


def test_only_a_wave_that_the_library_disk_limited_is_bound(conn):
    _row(conn, "wave", "slow", {"basis": "server_disk"}, "server_disk")
    _row(conn, "wave", "fine", {"basis": "ok"}, "ok")
    _row(conn, "wave", "unknown", {"basis": None}, None)
    _row(conn, "capture", "cap_slow", {"basis": "server_disk"}, "server_disk")
    assert [server_io.bound(conn, s) for s in ("slow", "fine", "unknown", "cap_slow", "absent")] == [True, False, False, False, False]


def test_a_bound_that_cannot_be_read_is_false_and_is_logged(conn, caplog):
    conn.execute("DROP TABLE server_io")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert server_io.bound(conn, "x") is False
    assert "server I/O basis of x unreadable" in caplog.text


def test_the_result_of_a_wave_is_its_dict_and_nothing_else_is_a_result(conn, caplog):
    _row(conn, "wave", "w", {"read_mbps": 3.0}, "ok")
    _row(conn, "capture", "c", {"read_mbps": 9.0}, "ok")
    _row(conn, "wave", "open", None, None)
    _row(conn, "wave", "list", None, None)
    conn.execute("UPDATE server_io SET result_json = '[1, 2]' WHERE ref = 'list'")
    conn.commit()
    assert server_io.result_of(conn, "w") == {"read_mbps": 3.0}
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert [server_io.result_of(conn, r) for r in ("c", "open", "list", "absent")] == [None] * 4
    assert caplog.text == ""                                                   # not measured yet is normal, not a failure
    conn.execute("UPDATE server_io SET result_json = '{broken' WHERE ref = 'w'")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert server_io.result_of(conn, "w") is None
    assert "server I/O result of w unreadable" in caplog.text


# --- health_checks -----------------------------------------------------------------------------------------------------------------------


def _health(conn):
    return server_io.health_checks(conn)


def _res(basis, **kw):
    return {"read_mbps": 40.4, "util": 0.456, "await_ms": 12.34, "basis": basis, **kw}


def test_no_measured_wave_is_no_row_and_an_unfinished_or_captured_one_does_not_count(conn):
    assert _health(conn) == []
    _row(conn, "wave", "open", None, None)
    _row(conn, "capture", "cap", _res("ok"), "ok")
    assert _health(conn) == []


def test_the_row_is_of_the_wave_that_ended_last_and_of_the_later_row_when_they_ended_together(conn):
    _row(conn, "wave", "old", _res("ok"), "ok", ended="2026-11-20T10:00:00+00:00")
    _row(conn, "wave", "new", _res("server_disk"), "server_disk", ended="2026-11-20T11:00:00+00:00")
    _row(conn, "wave", "older", _res("ok"), "ok", ended="2026-11-20T09:00:00+00:00")
    (row,) = _health(conn)
    assert row["state"] == "warn" and "(new)" in row["detail"]
    _row(conn, "wave", "tie", _res("ok"), "ok", ended="2026-11-20T11:00:00+00:00")
    assert _health(conn)[0]["state"] == "ok"


def test_a_slow_disk_is_orange_with_the_numbers_and_says_the_wave_was_not_learned_from(conn):
    _row(conn, "wave", "w1", _res("server_disk"), "server_disk")
    assert _health(conn) == [{"id": "server_disk", "label": "דיסק הספרייה", "state": "warn",
                              "detail": "דיסק הספרייה איטי — 40 MB/s בגל האחרון; עסוק 46% מהזמן, 12.3ms לבקשה (w1). הגל הזה לא נכנס ללמידת הקצב"}]


def test_a_healthy_disk_is_green_and_a_busy_one_nobody_waited_for_says_how_little_the_sender_waited(conn):
    _row(conn, "wave", "w1", _res("ok"), "ok")
    assert _health(conn) == [{"id": "server_disk", "label": "דיסק הספרייה", "state": "ok",
                              "detail": "40 MB/s בגל האחרון; עסוק 46% מהזמן, 12.3ms לבקשה"}]
    conn.execute("UPDATE server_io SET result_json = ?", (json.dumps(_res("ok", looked="server_disk", library_wait=0.126)),))
    assert _health(conn)[0]["detail"] == ("40 MB/s בגל האחרון; עסוק 46% מהזמן, 12.3ms לבקשה"
                                          " -- הדיסק נראה עסוק, אבל השולח חיכה לקובץ רק 13% מהמעבר הראשון")
    for extra in ({"looked": "server_disk", "library_wait": None}, {"library_wait": 0.126}, {"looked": "ok", "library_wait": 0.126}):
        conn.execute("UPDATE server_io SET result_json = ?", (json.dumps(_res("ok", **extra)),))
        (row,) = _health(conn)
        assert row["state"] == "ok" and "השולח חיכה" not in row["detail"]


def test_an_undecided_wave_is_unchecked_and_names_the_reason_in_words_and_an_unknown_reason_as_it_is(conn):
    _row(conn, "wave", "w1", _res("x", undecided="sender_not_measured"), None)
    base = "לא נקבע — הדיסק נראה עסוק (40 MB/s; 46% מהזמן, 12.3ms לבקשה) אבל אין ראיה שהשולח חיכה לו ({})"
    assert _health(conn) == [{"id": "server_disk", "label": "דיסק הספרייה", "state": "off",
                              "detail": base.format(server_io.UNDECIDED_HE["sender_not_measured"])}]
    conn.execute("UPDATE server_io SET result_json = ?", (json.dumps(_res(None, undecided="sender_paced")),))
    assert _health(conn)[0]["detail"] == base.format("השולח ישן לקצב שלו רוב הזמן")
    conn.execute("UPDATE server_io SET result_json = ?", (json.dumps(_res(None, undecided="new_reason")),))
    assert _health(conn)[0]["detail"] == base.format("new_reason")


def test_a_disk_that_was_not_measured_is_unchecked_and_not_green_and_shows_the_read_rate_or_that_it_has_none(conn):
    _row(conn, "wave", "w1", {"read_mbps": 12.6, "util": None, "await_ms": None, "basis": None}, None)
    (row,) = _health(conn)
    assert row["state"] == "off" and row["detail"] == ("לא נבדק — דיסק הספרייה לא נמדד (ההתקן לא זוהה, או ש-/proc/diskstats לא נקרא); קריאה 13 MB/s")
    conn.execute("UPDATE server_io SET result_json = ?", (json.dumps({"read_mbps": None, "util": None, "await_ms": None, "basis": None}),))
    assert _health(conn)[0]["detail"].endswith("קריאה לא נמדד")


def test_a_wave_with_no_rate_or_wait_says_not_measured_in_the_sentence(conn):
    _row(conn, "wave", "w1", {"read_mbps": None, "util": 0.5, "await_ms": None, "basis": "ok"}, "ok")
    assert _health(conn)[0]["detail"] == "לא נמדד בגל האחרון; עסוק 50% מהזמן, לא נמדד לבקשה"


def test_the_ceiling_the_server_learned_is_added_to_the_slow_and_the_ok_and_the_undecided_rows_and_not_when_there_is_none(conn, monkeypatch):
    monkeypatch.setattr(server_io.server_cap, "learn", lambda c: SimpleNamespace(text_he=lambda: "תקרה 700 MB/s"))
    for basis, extra in (("server_disk", {}), ("ok", {}), (None, {"undecided": "sender_paced"})):
        conn.execute("DELETE FROM server_io")
        _row(conn, "wave", "w1", _res(basis, **extra), basis)
        assert _health(conn)[0]["detail"].endswith(". תקרה 700 MB/s")
    conn.execute("DELETE FROM server_io")
    _row(conn, "wave", "w1", _res(None), None)
    assert "תקרה" not in _health(conn)[0]["detail"]                            # an unmeasured disk says nothing about a ceiling
    monkeypatch.setattr(server_io.server_cap, "learn", lambda c: None)
    conn.execute("DELETE FROM server_io")
    _row(conn, "wave", "w1", _res("ok"), "ok")
    assert _health(conn)[0]["detail"] == "40 MB/s בגל האחרון; עסוק 46% מהזמן, 12.3ms לבקשה"


def test_a_failure_to_read_is_an_unchecked_row_and_not_an_empty_list_and_is_logged(conn, caplog):
    conn.execute("DROP TABLE server_io")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_io"):
        assert _health(conn) == [{"id": "server_disk", "label": "דיסק הספרייה", "state": "off", "detail": "לא נבדק — הקריאה נכשלה"}]
    assert "server I/O health failed" in caplog.text


def test_a_rate_or_a_wait_of_zero_is_shown_as_zero_and_not_as_not_measured(conn):
    _row(conn, "wave", "w1", {"read_mbps": 0.0, "util": 0.0, "await_ms": 0.0, "basis": "ok"}, "ok")
    assert _health(conn)[0]["detail"] == "0 MB/s בגל האחרון; עסוק 0% מהזמן, 0.0ms לבקשה"
