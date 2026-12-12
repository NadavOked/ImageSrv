"""#5166 -- `server/disks/disk_card.py`: what the card of one disk says, field by field.

`test_memory_ui_3185.py` covers the card as a whole (the rounds, the model comparison, the folded rounds). What is asserted here is what
it leaves open: a disk with only its inventory row, a disk with only a reading, the date of a round that several tables wrote to,
the `written` mark, and the model with no measurement ("not measured" is not an average and not a sample).
"""

from __future__ import annotations

import pytest

from server import db
from server.disks import disk_card

from test_memory_ui_3185 import MAC, SERIAL, ago, inventory, smart, speed


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "view.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def rate(conn, session, days, serial=SERIAL):
    conn.execute("INSERT INTO drive_rates (serial, model, session_id, rate_bps, cap_bps, bytes, seconds, at)"
                 " VALUES (?,?,?,?,?,?,?,?)", (serial, "Samsung MZ7LN256", session, 3 * 10**8, 3 * 10**8, 18 * 10**9, 50, ago(days)))


def test_a_model_nobody_measured_has_no_average_and_zero_samples(conn):
    inventory(conn, model="Never Measured 1TB")
    conn.commit()
    got = disk_card.card(conn, SERIAL)
    assert got["write"]["model_avg_mbps"] is None and got["write"]["model_n"] == 0


def test_a_disk_with_only_its_inventory_row_has_a_card_with_no_rounds(conn):
    inventory(conn)
    conn.commit()
    got = disk_card.card(conn, SERIAL)
    assert got is not None
    assert got["first_seen"] == ago(120) and got["model"] == "Samsung MZ7LN256"
    assert got["rounds"] == {"total": 0, "detailed": 0, "summarized": 0} and got["smart"]["rounds"] == []


def test_a_disk_without_an_inventory_row_but_with_a_reading_has_a_card_without_a_model(conn):
    smart(conn, SERIAL, "ses_a", 3, real=1, temp=30)
    conn.commit()
    got = disk_card.card(conn, SERIAL)
    assert got is not None and got["model"] is None and got["first_seen"] is None
    assert [r["session_id"] for r in got["smart"]["rounds"]] == ["ses_a"]


def test_a_round_is_dated_by_the_latest_of_the_facts_written_to_it(conn):
    inventory(conn)
    smart(conn, SERIAL, "ses_a", 5, real=0, temp=30)                 # five days ago ...
    speed(conn, SERIAL, "ses_a", 3, 300)                             # ... and the speed of the same round, three days ago
    conn.commit()
    (round_,) = disk_card.card(conn, SERIAL)["smart"]["rounds"]
    assert round_["at"] == ago(3)


def test_a_round_that_wrote_the_disk_is_marked_written_and_one_that_only_read_it_is_not(conn):
    inventory(conn)
    smart(conn, SERIAL, "ses_read", 5, real=0, temp=30)
    rate(conn, "ses_wrote", 2)
    conn.commit()
    rounds = {r["session_id"]: r for r in disk_card.card(conn, SERIAL)["smart"]["rounds"]}
    assert rounds["ses_wrote"]["written"] is True and rounds["ses_read"]["written"] is False
    assert rounds["ses_wrote"]["mac"] == "" and rounds["ses_read"]["mac"] == MAC


def port(conn, session, days, *, crc, link, top, cable_fail=0, port_=2, mac=MAC):
    conn.execute("INSERT INTO port_history (session_id, mac, port, serial, crc_delta, link_gbps, link_max_gbps, cable_fail, at)"
                 " VALUES (?,?,?,?,?,?,?,?,?)", (session, mac, port_, SERIAL, crc, link, top, cable_fail, ago(days)))


def test_the_last_write_speed_is_the_newest_round_that_measured_one(conn):
    inventory(conn)
    smart(conn, SERIAL, "ses_new", 1, real=0, temp=30)               # the newest round measured no speed
    speed(conn, SERIAL, "ses_old", 5, 300)
    speed(conn, SERIAL, "ses_older", 9, 280)
    conn.commit()
    got = disk_card.card(conn, SERIAL)
    assert [r["session_id"] for r in got["smart"]["rounds"]] == ["ses_new", "ses_old", "ses_older"]
    assert got["write"]["last_mbps"] == 300
    assert got["write"]["mbps"] == {"n": 2, "avg": 290.0}


def test_a_disk_nobody_measured_has_no_last_speed_and_no_speed_summary(conn):
    inventory(conn)
    smart(conn, SERIAL, "ses_a", 1, real=0, temp=30)
    conn.commit()
    got = disk_card.card(conn, SERIAL)
    assert got["write"]["last_mbps"] is None and got["write"]["mbps"] is None


def test_the_link_is_the_last_speed_the_best_speed_the_crc_sum_and_the_cable_failures_of_all_rounds(conn):
    inventory(conn)
    port(conn, "ses_a", 9, crc=2, link=6.0, top=6.0, cable_fail=1)
    port(conn, "ses_b", 2, crc=4, link=1.5, top=6.0, cable_fail=2)     # the newest: the link went down to 1.5
    conn.commit()
    link = disk_card.card(conn, SERIAL)["link"]
    assert link == {"rounds": 2, "last_gbps": 1.5, "max_gbps": 6.0, "crc_total": 6, "cable_fails": 3}


def test_a_round_carries_the_port_the_link_and_the_crc_it_measured(conn):
    inventory(conn)
    port(conn, "ses_a", 2, crc=4, link=1.5, top=6.0, port_=3)
    conn.commit()
    (round_,) = disk_card.card(conn, SERIAL)["smart"]["rounds"]
    assert (round_["port"], round_["link_gbps"], round_["crc_delta"], round_["mac"]) == (3, 1.5, 4, MAC)


def test_a_disk_with_no_port_rounds_has_no_link_and_nothing_measured_is_none_and_not_zero(conn):
    inventory(conn)
    smart(conn, SERIAL, "ses_a", 1, real=0, temp=30)
    conn.commit()
    assert disk_card.card(conn, SERIAL)["link"] == {"rounds": 0, "last_gbps": None, "max_gbps": None, "crc_total": None,
                                                    "cable_fails": None}


def test_the_failures_shown_are_the_most_recent_ones_up_to_the_card_limit_and_name_the_machine(conn):
    inventory(conn)
    conn.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'cloner')")
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02', 'g', 'x')", (MAC,))
    for n in range(disk_card.SHOWN + 5):
        conn.execute("INSERT INTO disk_failures (session_id, mac, dev, serial, port, at, cause) VALUES (?,?,?,?,?,?,?)",
                     (f"ses_{n}", MAC, "sda", SERIAL, 2, ago(30 - n), "cable"))
    conn.commit()
    got = disk_card.card(conn, SERIAL)
    assert got["write"]["failures"] == disk_card.SHOWN + 5               # all counted ...
    assert len(got["failures"]) == disk_card.SHOWN                       # ... the card lists SHOWN of them
    assert {f["cause"] for f in got["failures"]} == {"cable"} and {f["port"] for f in got["failures"]} == {2}
    assert {f["machine"] for f in got["failures"]} == {"משכפל 02"}
    assert got["write"]["failures_last_at"] == ago(30 - (disk_card.SHOWN + 4))


def test_a_round_names_the_machine_it_ran_on(conn):
    inventory(conn)
    conn.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'cloner')")
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02', 'g', 'x')", (MAC,))
    smart(conn, SERIAL, "ses_a", 1, real=0, temp=30)
    conn.commit()
    (round_,) = disk_card.card(conn, SERIAL)["smart"]["rounds"]
    assert round_["machine"] == "משכפל 02"


def test_what_left_the_window_keeps_its_hottest_temperature_and_its_rounds(conn):
    inventory(conn)
    for n, temp in enumerate((40, 55, 47)):                              # three rounds past retention
        smart(conn, SERIAL, f"old{n}", 400 - n, real=n, temp=temp)
    smart(conn, SERIAL, "ses_new", 1, real=9, temp=33)
    conn.commit()
    from server.system import housekeeping
    from test_memory_ui_3185 import NOW
    housekeeping.purge_tables(conn, NOW)
    older = disk_card.card(conn, SERIAL)["smart"]["older"]
    assert older["rounds"] == 3 and older["temp"] == 55
