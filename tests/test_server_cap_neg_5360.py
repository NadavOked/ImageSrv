"""#5360 -- `server/learn/server_cap.py`: the read ceiling of the library disk, learned from evidence only.

`test_server_cap_3464.py` and `test_server_cap_saturated_3525.py` cover the rule through the brain (a ceiling from saturated waves, a
last wave that contradicts it, the K8 shadow). What is asserted here is the module on rows made here, at the edges: the switch reads
exactly `true`, what counts as saturated (0.90 and a real number), how many waves are looked at (a scan of fifty rows, a window of five
of the current device), how many are needed (two), the median and its rounding, the order of the waves, and the contradiction rule: only
a newest wave that is not itself a proof of the ceiling and read more than it.
"""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.learn import server_cap

_seq = iter(range(1, 10 ** 6))


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def wave(conn, read, *, basis="server_disk", device="sdb", util=0.95, ended=None, kind="wave", raw=None, extra=None):
    """A `server_io` row. Later calls are newer (by `ended_at`, then by row order). Returns its ref."""
    n = next(_seq)
    ref = f"ses_{n:05d}"
    stamp = ended or f"2026-11-15T10:{n // 60:02d}:{n % 60:02d}+00:00"
    result = {"device": device, "read_mbps": read, "util": util, "basis": basis}
    result.update(extra or {})
    for key in [k for k, v in result.items() if v is None and k != "basis"]:
        del result[key]
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, ended_at, result_json, basis) VALUES (?,?,?,?,?,?,?)",
                 (kind, ref, stamp, "{}", stamp, json.dumps(result) if raw is None else raw, basis))
    conn.commit()
    return ref


def setting(conn, value):
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (server_cap.SETTING, value))
    conn.commit()


# --- the switch ---------------------------------------------------------------------------------------------------------------------


def test_the_switch_is_on_only_for_the_exact_text_true(conn):
    assert server_cap.enabled(conn) is False
    for value, want in (("true", True), ("True", False), ("1", False), ("", False), ("false", False), (" true", False)):
        setting(conn, value)
        assert server_cap.enabled(conn) is want, value


def test_a_switch_that_cannot_be_read_is_off_and_is_logged(conn, caplog):
    conn.execute("DROP TABLE settings")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_cap"):
        assert server_cap.enabled(conn) is False
    assert "brain_server_cap unreadable" in caplog.text


# --- saturated ----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("util, want", [(0.90, True), (0.9, True), (0.899, False), (1.0, True), (1, True), (0.95, True), (0, False),
                                        (-1.0, False), (None, False), ("0.95", False), (True, False), ([0.95], False)])
def test_the_disk_is_saturated_from_ninety_percent_and_only_when_util_is_a_real_number(util, want):
    assert server_cap.saturated({"util": util}) is want
    assert server_cap.SATURATED_UTIL == 0.90


def test_a_wave_without_util_is_no_proof_of_saturation():
    assert server_cap.saturated({}) is False


# --- learn --------------------------------------------------------------------------------------------------------------------------


def test_nothing_measured_is_no_ceiling(conn):
    assert server_cap.learn(conn) is None


def test_two_saturated_waves_are_a_ceiling_and_one_is_not(conn):
    wave(conn, 30.0)
    assert server_cap.learn(conn) is None
    ref2 = wave(conn, 40.0)
    cap = server_cap.learn(conn)
    assert cap is not None and cap.read_mbps == 35.0 and cap.device == "sdb" and ref2 in cap.waves
    assert server_cap.MIN_WAVES == 2


def test_the_ceiling_is_the_median_rounded_to_a_tenth_and_its_waves_are_listed_newest_first(conn):
    refs = [wave(conn, v) for v in (30.0, 50.0, 40.0)]
    cap = server_cap.learn(conn)
    assert cap.read_mbps == 40.0 and cap.waves == tuple(reversed(refs))


def test_the_median_is_shown_to_one_digit(conn):
    wave(conn, 10.01)
    wave(conn, 10.02)
    assert server_cap.learn(conn).read_mbps == 10.0                          # a median of 10.015


def test_an_unsaturated_wave_and_an_ok_wave_are_not_a_proof_of_the_ceiling(conn):
    wave(conn, 20.0, util=0.5)
    wave(conn, 20.0, basis="ok")
    wave(conn, 20.0, util=None)
    assert server_cap.learn(conn) is None
    a, b = wave(conn, 30.0), wave(conn, 32.0)
    assert set(server_cap.learn(conn).waves) == {a, b}


@pytest.mark.parametrize("read", [None, 0, -4.0, True, "30", [30]])
def test_a_wave_with_no_usable_counter_is_not_counted(conn, read):
    wave(conn, 30.0)
    wave(conn, read, extra={"read_mbps": read} if read is not None else None)
    assert server_cap.learn(conn) is None


def test_only_the_current_device_counts_and_the_current_one_is_that_of_the_newest_measured_wave(conn):
    wave(conn, 30.0, device="sda")
    wave(conn, 31.0, device="sda")
    wave(conn, 99.0, device="sdb")
    assert server_cap.learn(conn) is None                                    # sdb is current, and has one wave
    b2 = wave(conn, 98.0, device="sdb")
    cap = server_cap.learn(conn)
    assert cap.device == "sdb" and cap.read_mbps == 98.5 and b2 in cap.waves


def test_the_window_is_the_five_newest_waves_of_the_device_and_an_older_saturated_one_is_out(conn):
    wave(conn, 10.0)
    wave(conn, 10.0)                                                         # two old saturated waves
    for _ in range(5):
        wave(conn, 80.0, basis="ok", util=0.1)                               # five newer waves that prove nothing
    assert server_cap.WINDOW == 5 and server_cap.learn(conn) is None


def test_the_five_waves_of_the_window_are_all_used_for_the_median(conn):
    for v in (10.0, 20.0, 30.0, 40.0, 50.0):
        wave(conn, v)
    assert server_cap.learn(conn).read_mbps == 30.0
    wave(conn, 1000.0)                                                       # the oldest of six is out: 20, 30, 40, 50, 1000
    assert server_cap.learn(conn).read_mbps == 40.0


def test_only_the_fifty_newest_rows_are_scanned(conn):
    wave(conn, 30.0)
    wave(conn, 31.0)
    for _ in range(server_cap.SCAN - 1):
        wave(conn, 30.0, device="sda", basis="network")                      # not measured: skipped, but they fill the scan
    wave(conn, 10.0, basis="ok", util=0.1)                                   # the newest measured wave: device sdb, below the ceiling
    assert server_cap.SCAN == 50 and server_cap.learn(conn) is None


def test_rows_that_are_not_waves_or_have_no_readable_result_are_skipped_without_stopping_the_scan(conn):
    a, b = wave(conn, 30.0), wave(conn, 40.0)
    wave(conn, 99.0, kind="send")
    wave(conn, 99.0, raw="{not json")
    wave(conn, 99.0, raw="[1, 2]")
    wave(conn, 99.0, raw=json.dumps({"basis": "server_disk", "device": 7, "read_mbps": 99.0, "util": 0.95}))
    wave(conn, 99.0, raw=json.dumps({"basis": "network", "device": "sdb", "read_mbps": 99.0, "util": 0.95}))
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, ended_at, result_json, basis) VALUES"
                 " ('wave', 'ses_null', 't', '{}', '2030-01-01T00:00:00+00:00', NULL, NULL)")
    conn.commit()
    cap = server_cap.learn(conn)
    assert set(cap.waves) == {a, b} and cap.read_mbps == 35.0


def test_the_newest_wave_is_by_end_time_and_not_by_the_order_it_was_written(conn):
    old = wave(conn, 80.0, device="sda", ended="2026-11-01T00:00:00+00:00")
    wave(conn, 30.0, ended="2026-11-10T00:00:00+00:00")
    wave(conn, 31.0, ended="2026-11-11T00:00:00+00:00")
    cap = server_cap.learn(conn)
    assert cap.device == "sdb" and old not in cap.waves


# --- a newest wave that contradicts the ceiling ----------------------------------------------------------------------------------------


def test_a_newest_wave_that_is_no_proof_and_read_more_than_the_ceiling_cancels_it(conn):
    wave(conn, 30.0)
    wave(conn, 32.0)
    assert server_cap.learn(conn).read_mbps == 31.0
    wave(conn, 31.1, basis="ok", util=0.2)
    assert server_cap.learn(conn) is None


def test_a_newest_wave_that_read_exactly_the_ceiling_or_less_keeps_it(conn):
    wave(conn, 30.0)
    wave(conn, 32.0)
    wave(conn, 31.0, basis="ok", util=0.2)
    assert server_cap.learn(conn).read_mbps == 31.0
    wave(conn, 12.0, basis="ok", util=0.2)
    assert server_cap.learn(conn).read_mbps == 31.0


def test_a_newest_wave_that_is_itself_a_proof_never_cancels_the_ceiling_even_above_the_median(conn):
    wave(conn, 20.0)
    wave(conn, 30.0)
    top = wave(conn, 60.0)                                                   # saturated: part of the ceiling it is above
    cap = server_cap.learn(conn)
    assert top in cap.waves and cap.read_mbps == 30.0


def test_a_newest_wave_with_no_counter_cannot_cancel_the_ceiling(conn):
    wave(conn, 30.0)
    wave(conn, 32.0)
    wave(conn, None, basis="ok", util=0.2)
    assert server_cap.learn(conn).read_mbps == 31.0


def test_a_failure_while_learning_is_none_and_is_logged(conn, caplog):
    conn.execute("DROP TABLE server_io")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.server_cap"):
        assert server_cap.learn(conn) is None
    assert "the library disk cap could not be learned" in caplog.text


# --- Cap ----------------------------------------------------------------------------------------------------------------------------


def test_the_cap_in_bits_per_second_and_in_words():
    cap = server_cap.Cap("sdb", 27.5, ("a", "b", "c"))
    assert cap.bps == 220_000_000
    assert cap.text_he() == "דיסק הספרייה מוגבל ל-28 MB/s — זה הגבול של הסבב (נלמד מ-3 גלים, sdb)"
    assert server_cap.Cap("sda", 0.0000001, ()).bps == 0


def test_waves_that_ended_in_the_same_second_are_ordered_by_the_order_they_were_written_newest_last_written(conn):
    stamp = "2026-11-15T10:00:00+00:00"
    for device, read in (("sda", 100.0), ("sda", 100.0), ("sdb", 50.0), ("sdb", 50.0)):
        wave(conn, read, device=device, ended=stamp)
    cap = server_cap.learn(conn)
    assert (cap.device, cap.read_mbps) == ("sdb", 50.0)


@pytest.mark.parametrize("junk", ["500", [500], {"v": 500}, True])
def test_a_newest_wave_with_a_read_rate_that_is_not_a_number_does_not_contradict_the_ceiling_and_does_not_break_it(conn, junk):
    for read in (40.0, 40.0):
        wave(conn, read)
    wave(conn, junk, basis="ok", util=0.2)
    cap = server_cap.learn(conn)
    assert cap is not None and cap.read_mbps == 40.0
