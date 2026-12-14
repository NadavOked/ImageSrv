"""#5360 -- `server/learn/ports.py`: what a SATA connection and its disk teach, wave after wave.

`test_learn_ports_1844.py` covers the feature (a connection that is bad with different disks is the connection, a disk that is bad in
every connection is the disk). What is asserted here is the module on rows made here, field by field: what `record_wave` writes for a
target and which targets it refuses to learn from (no serial, no port, a disk in the slot that is not the one written), what a
failure counts as (a cable failure of THIS session and THIS machine), the three-valued `failed` (not recorded is not "did not fail"),
and `verdict` at its edges: the window of twenty, two different disks (not two rows), the slot's failed/seen counters, and the words.

Mutation check (#5360, 50 curated one-line mutants of `ports.py`, each run alone against this file): 49 are killed. One is equivalent and
stays alive, and is written down here instead of being tested around: `sum(1 for f in seen if f)` -> `sum(seen)` in `verdict`. `failed` is
written only as 0, 1 or NULL (`record_wave`), and NULL is filtered out first, so the sum of the values and the number of truthy values are
the same number for every row the module can produce.
"""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.learn import ports

MAC = "78:ac:c0:9b:11:c2"
OTHER = "78:ac:c0:9b:11:c3"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def hello(conn, mac, disks):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)", (mac, json.dumps(disks)))
    conn.commit()


def member(mac, targets):
    return {"mac": mac, "targets_json": json.dumps(targets)}


def disk(dev="sda", serial="S1", port=2, link=3.0, top=6.0):
    return {"dev": dev, "serial": serial, "port": port, "link_gbps": link, "link_max_gbps": top}


def stored(conn, session="ses_1"):
    return [dict(r) for r in conn.execute(
        "SELECT mac, port, serial, crc_delta, link_gbps, link_max_gbps, cable_fail, failed FROM port_history"
        " WHERE session_id = ? ORDER BY mac, port", (session,))]


def obs(conn, n, mac, port, serial, *, crc=0, cable=0, failed=None, link=None, top=None, session=None):
    """One observation row. `n` orders them in time (the newest has the largest `n`)."""
    conn.execute("INSERT INTO port_history (session_id, mac, port, serial, crc_delta, link_gbps, link_max_gbps, cable_fail, at, failed)"
                 " VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (session or f"s{n}", mac, port, serial, crc, link, top, cable, f"2026-11-01T10:{n // 60:02d}:{n % 60:02d}+00:00", failed))
    conn.commit()


# --- the small coercions ----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value, want", [(0, 0), (3, 3), (1_000, 1_000), (-1, None), (True, None), (False, None), (1.5, None),
                                         ("2", None), (None, None)])
def test_a_port_or_a_counter_is_a_whole_number_from_zero_or_nothing(value, want):
    assert ports._int(value) == want


@pytest.mark.parametrize("value, want", [(1.5, 1.5), (6, 6.0), (0.0001, 0.0001), (0, None), (-3.0, None), (True, None),
                                         ("3.0", None), (None, None)])
def test_a_link_speed_is_a_positive_number_or_nothing(value, want):
    got = ports._gbps(value)
    assert got == want and (got is None or isinstance(got, float))


@pytest.mark.parametrize("crc, cable, want", [(1, 0, True), (0, 1, True), (0, 0, False), (None, 0, False), (None, None, False),
                                              (0, None, False), (5, 1, True), (-1, 0, False)])
def test_a_problem_is_a_crc_that_rose_or_a_cable_failure_and_nothing_else(crc, cable, want):
    assert ports._problem(crc, None, None, cable) is want


def test_a_slow_link_alone_is_not_a_problem_the_old_machine_runs_at_three():
    assert ports._problem(0, 1.5, 6.0, 0) is False and ports._problem(None, 3.0, 6.0, 0) is False


# --- record_wave -------------------------------------------------------------------------------------------------------------------------


def test_a_target_becomes_one_row_with_the_connection_the_link_the_crc_and_the_state(conn):
    hello(conn, MAC, [disk()])
    n = ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda", "serial": "S1", "crc_delta": 4, "state": "failed"}])])
    assert n == 1
    assert stored(conn) == [{"mac": MAC, "port": 2, "serial": "S1", "crc_delta": 4, "link_gbps": 3.0, "link_max_gbps": 6.0,
                             "cable_fail": 0, "failed": 1}]
    assert conn.execute("SELECT at FROM port_history").fetchone()["at"]


def test_the_state_is_failed_one_anything_else_zero_and_not_a_text_is_not_recorded(conn):
    hello(conn, MAC, [disk("sda", "S1", 1), disk("sdb", "S2", 2), disk("sdc", "S3", 3)])
    ports.record_wave(conn, "ses_1", [member(MAC, [
        {"dev": "sda", "serial": "S1", "state": "failed"}, {"dev": "sdb", "serial": "S2", "state": "done"},
        {"dev": "sdc", "serial": "S3"}])])
    assert [r["failed"] for r in stored(conn)] == [1, 0, None]


@pytest.mark.parametrize("state", [1, 0, True, False, ["failed"], {"state": "failed"}])
def test_a_state_that_is_not_a_text_is_not_recorded_whatever_it_is(conn, state):
    hello(conn, MAC, [disk("sda", "S1", 1)])
    ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda", "serial": "S1", "state": state}])])
    assert [r["failed"] for r in stored(conn)] == [None]


def test_a_target_that_is_not_a_dict_does_not_stop_the_targets_after_it(conn):
    hello(conn, MAC, [disk("sda", "S1", 1)])
    assert ports.record_wave(conn, "ses_1", [member(MAC, ["junk", None, 7, {"dev": "sda", "serial": "S1"}])]) == 1


def test_a_disk_with_no_connection_does_not_stop_the_machines_after_it(conn):
    hello(conn, MAC, [{"dev": "sda", "serial": "S1"}])
    hello(conn, OTHER, [disk("sda", "S3", 1)])
    members = [member(MAC, [{"dev": "sda", "serial": "S1"}]), member(OTHER, [{"dev": "sda", "serial": "S3"}])]
    assert ports.record_wave(conn, "ses_1", members) == 1


def test_a_crc_that_is_not_a_whole_number_or_is_negative_is_not_measured(conn):
    hello(conn, MAC, [disk("sda", "S1", 1), disk("sdb", "S2", 2), disk("sdc", "S3", 3)])
    ports.record_wave(conn, "ses_1", [member(MAC, [
        {"dev": "sda", "serial": "S1", "crc_delta": -2}, {"dev": "sdb", "serial": "S2", "crc_delta": "7"},
        {"dev": "sdc", "serial": "S3", "crc_delta": 0}])])
    assert [r["crc_delta"] for r in stored(conn)] == [None, None, 0]


def test_a_link_that_was_not_read_is_null(conn):
    hello(conn, MAC, [{"dev": "sda", "serial": "S1", "port": 1}])
    ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda", "serial": "S1"}])])
    (row,) = stored(conn)
    assert row["link_gbps"] is None and row["link_max_gbps"] is None


def test_a_cable_failure_of_this_wave_on_this_machine_marks_that_port_and_no_other(conn):
    hello(conn, MAC, [disk("sda", "S1", 1), disk("sdb", "S2", 2)])
    for session, mac, port, cause in (("ses_1", MAC, 1, "cable"), ("ses_1", MAC, 2, "disk"), ("ses_old", MAC, 2, "cable"),
                                      ("ses_1", OTHER, 2, "cable")):
        conn.execute("INSERT INTO disk_failures (session_id, mac, dev, serial, port, at, cause) VALUES (?,?,?,?,?,'t',?)",
                     (session, mac, f"d{port}", "X", port, cause))
    conn.commit()
    ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda", "serial": "S1"}, {"dev": "sdb", "serial": "S2"}])])
    assert [(r["port"], r["cable_fail"]) for r in stored(conn)] == [(1, 1), (2, 0)]


def test_a_target_without_a_serial_takes_the_serial_of_the_disk_in_that_slot(conn):
    hello(conn, MAC, [disk("sda", "S1", 1)])
    assert ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda"}])]) == 1
    assert stored(conn)[0]["serial"] == "S1"


@pytest.mark.parametrize("target", [
    {"dev": "sdz", "serial": "S1"},                       # a device the machine did not report: nothing to place it by
    {"dev": "sda", "serial": "OTHER"},                    # the disk in the slot is not the one that was written
    "not a target", None, 5,
])
def test_a_target_with_no_identity_or_no_place_is_not_learned_from(conn, target):
    hello(conn, MAC, [disk("sda", "S1", 1)])
    assert ports.record_wave(conn, "ses_1", [member(MAC, [target])]) == 0
    assert stored(conn) == []


@pytest.mark.parametrize("port", [None, -1, True, "2", 1.5])
def test_a_disk_without_a_usable_connection_is_not_learned_from(conn, port):
    hello(conn, MAC, [{"dev": "sda", "serial": "S1", "port": port}])
    assert ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda", "serial": "S1"}])]) == 0


def test_a_disk_without_a_serial_is_not_learned_from(conn):
    hello(conn, MAC, [{"dev": "sda", "serial": "", "port": 1}])
    assert ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda"}])]) == 0


def test_a_machine_with_no_hello_and_non_dict_disks_teach_nothing_and_do_not_fail(conn):
    assert ports.record_wave(conn, "ses_1", [member(MAC, [{"dev": "sda", "serial": "S1"}])]) == 0
    hello(conn, OTHER, ["junk", None, {"dev": "sda", "serial": "S1", "port": 1}])
    assert ports.record_wave(conn, "ses_1", [member(OTHER, [{"dev": "sda", "serial": "S1"}])]) == 1


def test_a_machine_whose_hello_carried_no_disks_does_not_stop_the_machines_after_it(conn):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, NULL)", (MAC,))        # an old agent: a row, and no disks
    conn.commit()
    hello(conn, OTHER, [disk("sda", "S3", 1)])
    members = [member(MAC, [{"dev": "sda", "serial": "S1"}]), member(OTHER, [{"dev": "sda", "serial": "S3"}])]
    assert ports.record_wave(conn, "ses_1", members) == 1


def test_a_member_with_no_targets_teaches_nothing(conn):
    hello(conn, MAC, [disk()])
    assert ports.record_wave(conn, "ses_1", [{"mac": MAC, "targets_json": None}]) == 0
    assert ports.record_wave(conn, "ses_1", [member(MAC, [])]) == 0
    assert ports.record_wave(conn, "ses_1", []) == 0


def test_the_count_is_every_row_written_over_all_members_and_a_wave_recorded_twice_is_replaced(conn):
    hello(conn, MAC, [disk("sda", "S1", 1), disk("sdb", "S2", 2)])
    hello(conn, OTHER, [disk("sda", "S3", 1)])
    members = [member(MAC, [{"dev": "sda", "serial": "S1"}, {"dev": "sdb", "serial": "S2"}]), member(OTHER, [{"dev": "sda", "serial": "S3"}])]
    assert ports.record_wave(conn, "ses_1", members) == 3
    assert ports.record_wave(conn, "ses_1", members) == 3
    assert conn.execute("SELECT COUNT(*) FROM port_history").fetchone()[0] == 3


def test_a_failure_to_record_is_zero_and_is_logged_with_the_wave(conn, caplog):
    hello(conn, MAC, [disk()])
    conn.execute("DROP TABLE port_history")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_ports"):
        assert ports.record_wave(conn, "ses_9", [member(MAC, [{"dev": "sda", "serial": "S1"}])]) == 0
    assert "recording port history of ses_9 failed" in caplog.text


# --- verdict ----------------------------------------------------------------------------------------------------------------------------


EMPTY = {"port_suspect": None, "port_disks": None, "disk_suspect": None, "disk_ports": None, "slot_failed": None, "slot_seen": None,
         "text_he": None}


def test_with_nothing_to_ask_about_everything_is_none(conn):
    assert ports.verdict(conn, None, None, None) == EMPTY
    assert ports.verdict(conn, MAC, None, None) == EMPTY
    assert ports.verdict(conn, None, 2, None) == EMPTY
    assert ports.verdict(conn, MAC, "2", "") == EMPTY                       # a port that is not a whole number is no port


def test_a_connection_with_no_history_is_checked_and_not_suspect(conn):
    got = ports.verdict(conn, MAC, 2, None)
    assert got["port_disks"] == 0 and got["port_suspect"] is False and got["slot_seen"] == 0 and got["slot_failed"] == 0
    assert got["disk_suspect"] is None and got["text_he"] is None


def test_a_connection_is_suspect_when_two_different_disks_were_bad_in_it_and_not_for_one_disk_twice(conn):
    obs(conn, 1, MAC, 2, "S1", crc=3)
    obs(conn, 2, MAC, 2, "S1", crc=5)
    got = ports.verdict(conn, MAC, 2, None)
    assert got["port_disks"] == 1 and got["port_suspect"] is False
    obs(conn, 3, MAC, 2, "S2", cable=1)
    got = ports.verdict(conn, MAC, 2, None)
    assert got["port_disks"] == 2 and got["port_suspect"] is True
    assert got["text_he"] == ports.PORT_HE.format(n=2) == "כנראה כבל/מחבר, לא הדיסק — 2 דיסקים שונים עם CRC/קישור בחיבור הזה"


def test_a_good_observation_does_not_count_and_neither_does_another_connection_or_machine(conn):
    obs(conn, 1, MAC, 2, "S1", crc=3)
    obs(conn, 2, MAC, 2, "S2", crc=0)                                      # no problem
    obs(conn, 3, MAC, 3, "S3", crc=3)                                      # another port
    obs(conn, 4, OTHER, 2, "S4", crc=3)                                    # another machine
    assert ports.verdict(conn, MAC, 2, None)["port_disks"] == 1


def test_only_the_twenty_latest_observations_of_a_connection_count_the_twentieth_does_and_the_twenty_first_does_not(conn):
    obs(conn, 1, MAC, 2, "OLD", crc=9)                                     # the twenty-first from the newest: out
    obs(conn, 2, MAC, 2, "S2", crc=4)                                      # the twentieth: in
    for n in range(3, 21):
        obs(conn, n, MAC, 2, f"G{n}", crc=0)
    obs(conn, 21, MAC, 2, "S1", crc=4)                                     # the newest
    got = ports.verdict(conn, MAC, 2, None)
    assert ports.WINDOW == 20 and got["port_disks"] == 2 and got["port_suspect"] is True


def test_the_window_is_by_time_newest_first_and_a_tie_is_broken_by_the_row_order(conn):
    for n in range(1, 21):
        obs(conn, n, MAC, 2, f"G{n}", crc=0, failed=0)
    conn.execute("INSERT INTO port_history (session_id, mac, port, serial, crc_delta, cable_fail, at, failed)"
                 " VALUES ('late', ?, 2, 'B1', 5, 0, '2026-11-02T00:00:00+00:00', 1)", (MAC,))
    conn.commit()
    got = ports.verdict(conn, MAC, 2, None)
    assert got["port_disks"] == 1 and got["slot_seen"] == 20 and got["slot_failed"] == 1      # the oldest good one left, the newest bad one is in


def test_the_slot_counts_failed_waves_among_the_waves_that_recorded_a_state_only(conn):
    obs(conn, 1, MAC, 2, "S1", failed=1)
    obs(conn, 2, MAC, 2, "S1", failed=0)
    obs(conn, 3, MAC, 2, "S1", failed=None)                                 # before the column: neither failed nor seen
    obs(conn, 4, MAC, 2, "S2", failed=1)
    got = ports.verdict(conn, MAC, 2, None)
    assert (got["slot_failed"], got["slot_seen"]) == (2, 3)


def test_a_disk_is_suspect_when_it_was_bad_in_two_different_connections(conn):
    obs(conn, 1, MAC, 1, "S1", crc=3)
    obs(conn, 2, MAC, 1, "S1", crc=4)                                       # the same connection again
    got = ports.verdict(conn, None, None, "S1")
    assert got["disk_ports"] == 1 and got["disk_suspect"] is False and got["port_suspect"] is None
    obs(conn, 3, MAC, 2, "S1", crc=1)
    assert ports.verdict(conn, None, None, "S1")["disk_ports"] == 2
    obs(conn, 4, OTHER, 1, "S1", cable=1)                                   # the same port number on another machine is another connection
    got = ports.verdict(conn, None, None, "S1")
    assert got["disk_ports"] == 3 and got["disk_suspect"] is True
    assert got["text_he"] == ports.DISK_HE.format(n=3) == "הדיסק עצמו — בעייתי ב-3 חיבורים שונים"


def test_only_the_twenty_latest_observations_of_a_disk_count(conn):
    obs(conn, 1, MAC, 1, "S1", crc=3)
    obs(conn, 2, MAC, 2, "S1", crc=3)
    for n in range(3, 23):
        obs(conn, n, MAC, 3, "S1", crc=0)                                   # twenty good ones push the two bad ones out
    assert ports.verdict(conn, None, None, "S1")["disk_ports"] == 0


def test_the_connection_and_the_disk_can_both_be_suspect_and_the_text_says_the_disk_first(conn):
    obs(conn, 1, MAC, 2, "S1", crc=3)
    obs(conn, 2, MAC, 2, "S2", crc=3)
    obs(conn, 3, MAC, 4, "S1", crc=3)
    got = ports.verdict(conn, MAC, 2, "S1")
    assert got["port_suspect"] is True and got["disk_suspect"] is True
    assert got["text_he"] == ports.DISK_HE.format(n=2) + " · " + ports.PORT_HE.format(n=2)


def test_a_failed_query_is_no_verdict_at_all_and_is_logged_and_not_a_clean_bill(conn, caplog):
    conn.execute("DROP TABLE port_history")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_ports"):
        got = ports.verdict(conn, MAC, 2, "S1")
    assert got == EMPTY and "port verdict for" in caplog.text


class _FailsOnSerial:
    """A connection whose query about the disk (by serial) fails, after the query about the connection (port) went through."""

    def __init__(self, inner):
        self.inner = inner

    def execute(self, sql, params=()):
        if "WHERE serial" in sql:
            raise RuntimeError("the second query failed")
        return self.inner.execute(sql, params)


def test_a_failure_half_way_discards_what_the_first_half_found_and_does_not_report_it_as_a_verdict(conn, caplog):
    obs(conn, 1, MAC, 2, "S1", crc=4, failed=1)
    obs(conn, 2, MAC, 2, "S2", crc=4, failed=1)
    assert ports.verdict(conn, MAC, 2, None)["port_suspect"] is True                    # without the failure the first half does find
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_ports"):
        got = ports.verdict(_FailsOnSerial(conn), MAC, 2, "S1")
    assert (got["port_suspect"], got["disk_suspect"], got["slot_failed"], got["slot_seen"], got["text_he"]) == (None,) * 5
    assert "port verdict for" in caplog.text
