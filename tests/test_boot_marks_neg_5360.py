"""#5360 -- `server/learn/boot_marks.py`: the `up=` marks of every boot, stored and read back.

`test_boot_marks_2830.py` covers the feature through the step beacon, the console and the housekeeping. What is asserted here is the module
against a bare database, by value: when `record` says it wrote a row (positive evidence, not the absence of an exception), what it compares
a new boot with (the LAST row of the SAME machine), how many rows it keeps (`KEEP`, the newest), what it stores (the marks in `INIT_MARKS`
order, the server version, the time), and what `history` computes from them: how long each stage took, measured from the last mark that was
reached, and never as a negative number.
"""

from __future__ import annotations

import logging

import pytest

from boot.trace import INIT_MARKS

from server import db
from server.learn import boot as learn_boot
from server.learn import boot_marks

MAC = "78:ac:c0:9b:11:c2"
OTHER = "78:ac:c0:9b:11:c3"


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(learn_boot, "version", lambda: "v9.9.9")
    return db.connect(tmp_path / "imagesrv.db")


def rows(conn, mac=MAC):
    return conn.execute("SELECT * FROM boot_marks WHERE mac = ? ORDER BY rowid", (mac,)).fetchall()


# --- record: what it answers and what it keeps --------------------------------------------------------------------------------


def test_the_kept_boots_are_twenty_and_they_are_the_newest(conn):
    assert boot_marks.KEEP == 20
    for n in range(boot_marks.KEEP + 3):
        assert boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 10.0 + n}) is True
    kept = [r["dhcp_s"] for r in rows(conn)]
    assert len(kept) == 20 and kept == [10.0 + n for n in range(3, 23)]            # the three oldest went, not the newest


def test_exactly_the_limit_loses_nothing(conn):
    for n in range(boot_marks.KEEP):
        boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 10.0 + n})
    assert len(rows(conn)) == boot_marks.KEEP


def test_a_new_boot_is_true_the_same_boot_again_is_false_and_writes_nothing(conn):
    assert boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 9.0}) is True
    assert boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 9.0}) is False
    assert len(rows(conn)) == 1
    assert boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 9.5}) is True
    assert len(rows(conn)) == 2


def test_a_boot_is_compared_with_the_last_row_only_so_a_return_to_an_older_value_is_a_new_row(conn):
    a, b = {"init": 1.0, "dhcp": 9.0}, {"init": 1.0, "dhcp": 12.0}
    for marks in (a, b, a):
        assert boot_marks.record(conn, MAC, marks) is True
    assert [r["dhcp_s"] for r in rows(conn)] == [9.0, 12.0, 9.0]


def test_the_same_marks_from_another_machine_are_its_own_row(conn):
    marks = {"init": 1.0, "dhcp": 9.0}
    assert boot_marks.record(conn, MAC, marks) is True
    assert boot_marks.record(conn, OTHER, marks) is True
    assert len(rows(conn)) == 1 and len(rows(conn, OTHER)) == 1


def test_a_machine_trimming_its_rows_leaves_the_rows_of_the_others(conn):
    boot_marks.record(conn, OTHER, {"init": 1.0})
    for n in range(boot_marks.KEEP + 2):
        boot_marks.record(conn, MAC, {"init": 1.0 + n})
    assert len(rows(conn, OTHER)) == 1 and len(rows(conn)) == boot_marks.KEEP


def test_the_row_carries_the_marks_in_the_declared_order_the_version_and_the_time(conn):
    marks = {key: float(i) + 0.5 for i, key in enumerate(INIT_MARKS)}
    assert boot_marks.record(conn, MAC, marks) is True
    (row,) = rows(conn)
    assert [row[f"{key}_s"] for key in INIT_MARKS] == [marks[key] for key in INIT_MARKS]
    assert row["version"] == "v9.9.9" and row["at"]


def test_a_mark_that_was_not_reached_is_null_and_not_zero(conn):
    boot_marks.record(conn, MAC, {"init": 1.0})
    (row,) = rows(conn)
    assert row["init_s"] == 1.0
    assert all(row[f"{key}_s"] is None for key in INIT_MARKS if key != "init")


def test_a_boot_that_reported_a_zero_keeps_the_zero(conn):
    boot_marks.record(conn, MAC, {"init": 0.0})
    assert rows(conn)[0]["init_s"] == 0.0


@pytest.mark.parametrize("marks", [{}, {"bogus": 1.0}, {"init": 1.0, "bogus": 2.0}])
def test_nothing_is_stored_for_no_marks_or_for_a_mark_nobody_declared(conn, marks):
    assert boot_marks.record(conn, MAC, marks) is False
    assert rows(conn) == []


def test_a_storage_failure_is_false_and_is_logged_with_the_machine(conn, caplog):
    conn.execute("DROP TABLE boot_marks")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.boot_marks"):
        assert boot_marks.record(conn, MAC, {"init": 1.0}) is False
    assert "could not store boot marks for" in caplog.text and MAC in caplog.text


# --- history: how long each stage took -----------------------------------------------------------------------------------------


def test_the_first_stage_is_measured_from_the_kernel_start_and_each_next_from_the_one_reached_before_it(conn):
    boot_marks.record(conn, MAC, {"init": 0.8, "modules": 2.1, "nic": 3.0, "link": 5.5, "dhcp": 18.4})
    (got,) = boot_marks.history(conn, MAC)
    assert got["took"] == {"init": 0.8, "modules": 1.3, "nic": 0.9, "link": 2.5, "dhcp": 12.9}


def test_two_marks_with_the_same_value_are_a_stage_of_zero_seconds_and_not_unknown(conn):
    boot_marks.record(conn, MAC, {"init": 2.0, "modules": 2.0})
    (got,) = boot_marks.history(conn, MAC)
    assert got["took"] == {"init": 2.0, "modules": 0.0}


def test_a_stage_is_rounded_to_a_thousandth_of_a_second(conn):
    boot_marks.record(conn, MAC, {"init": 0.8, "modules": 1.23456})
    (got,) = boot_marks.history(conn, MAC)
    assert got["took"]["modules"] == 0.435


def test_gui_is_a_mark_but_not_a_stage_of_the_chain(conn):
    boot_marks.record(conn, MAC, {"init": 1.0, "gui": 30.0, "dhcp": 9.0})
    (got,) = boot_marks.history(conn, MAC)
    assert got["marks"]["gui"] == 30.0 and "gui" not in got["took"]
    assert got["took"] == {"init": 1.0, "dhcp": 8.0}                          # dhcp from init, not from gui


def test_the_chain_is_the_five_stages_in_their_order_and_link_is_one_of_them():
    assert boot_marks.CHAIN == ("init", "modules", "nic", "link", "dhcp")
    assert "gui" in INIT_MARKS and "gui" not in boot_marks.CHAIN


def test_a_stage_after_a_backward_clock_is_unknown_and_the_next_stage_is_measured_from_it(conn):
    boot_marks.record(conn, MAC, {"init": 5.0, "modules": 2.0, "nic": 6.0})
    (got,) = boot_marks.history(conn, MAC)
    assert got["took"] == {"init": 5.0, "modules": None, "nic": 4.0}          # nic from modules (2.0), not from init


def test_network_time_is_the_dhcp_mark_and_none_when_it_was_not_reached_even_with_a_link(conn):
    boot_marks.record(conn, MAC, {"init": 1.0, "link": 5.0})
    (got,) = boot_marks.history(conn, MAC)
    assert got["net_s"] is None
    boot_marks.record(conn, MAC, {"init": 1.0, "link": 5.0, "dhcp": 8.0})
    assert boot_marks.history(conn, MAC)[0]["net_s"] == 8.0


def test_the_marks_of_a_boot_are_the_ones_reached_and_a_zero_is_reached(conn):
    boot_marks.record(conn, MAC, {"init": 0.0, "dhcp": 4.0})
    (got,) = boot_marks.history(conn, MAC)
    assert got["marks"] == {"init": 0.0, "dhcp": 4.0}


def test_a_boot_in_history_says_when_and_with_which_server_version(conn):
    boot_marks.record(conn, MAC, {"init": 1.0})
    (got,) = boot_marks.history(conn, MAC)
    assert got["version"] == "v9.9.9" and got["at"] == rows(conn)[0]["at"]


def test_history_is_the_newest_first_and_ten_by_default(conn):
    for n in range(12):
        boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 10.0 + n})
    got = boot_marks.history(conn, MAC)
    assert [g["net_s"] for g in got] == [21.0 - n for n in range(10)]


def test_history_gives_as_many_as_asked_newest_first(conn):
    for n in range(5):
        boot_marks.record(conn, MAC, {"init": 1.0, "dhcp": 10.0 + n})
    assert [g["net_s"] for g in boot_marks.history(conn, MAC, 2)] == [14.0, 13.0]
    assert [g["net_s"] for g in boot_marks.history(conn, MAC, limit=3)] == [14.0, 13.0, 12.0]
    assert len(boot_marks.history(conn, MAC, 50)) == 5


def test_history_of_a_machine_that_never_booted_is_empty_and_never_the_boots_of_another(conn):
    boot_marks.record(conn, OTHER, {"init": 1.0})
    assert boot_marks.history(conn, MAC) == []
