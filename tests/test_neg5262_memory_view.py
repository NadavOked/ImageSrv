"""#5262 -- בקרה שלילית ל-`server/brain/memory_view.py`: מה שהקונסולה מציגה מהזיכרון -- הצעד האיטי באתחול, כרטיס הרשת (מתי ירד
הקצב), מה שמקלט זרק (שורות חיות + סיכום), החריצים, הסבב הפתוח, ואחוז הדיסק מהדגם. הטסטים הקיימים (`test_memory_ui_3185`)
בודקים את הכרטיסים הרגילים; כאן כל ערך נבדק במספר מדויק, ו"לא נמדד" (`None`) נבדק מול "יש ערך".
"""

from __future__ import annotations

import json

import pytest
from server import db
from server.brain import memory, memory_view

MAC = "64:31:50:42:b1:9c"
OTHER = "aa:00:00:00:00:02"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "mv.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def _summary(conn, kind, key, source, rows, num=None, first="2026-01-01T00:00:00+00:00", last="2026-01-02T00:00:00+00:00",
             raw=None):
    stats = raw if raw is not None else json.dumps({"num": num or {}, "text": {}})
    conn.execute("INSERT INTO brain_memory (kind, key, source, rows, first_at, last_at, stats_json, updated_at)"
                 " VALUES (?,?,?,?,?,?,?,?)", (kind, key, source, rows, first, last, stats, "2026-01-03T00:00:00+00:00"))
    conn.commit()


def _stat(n, total, lo, hi, first=None, last=None):
    return {"n": n, "sum": total, "min": lo, "max": hi, "first": first if first is not None else lo,
            "last": last if last is not None else hi}


def _nic(conn, at, speed=None, crc=None, dropped=None, mac=MAC):
    conn.execute("INSERT INTO nic_history (mac, iface, at, speed_mbps, rx_crc_errors, rx_dropped) VALUES (?,?,?,?,?,?)",
                 (mac, "eth0", at, speed, crc, dropped))
    conn.commit()


def _boot(conn, step, seconds, at="2026-11-01T00:00:00+00:00"):
    conn.execute("INSERT INTO boot_step_times (mac, step, seconds, version, at) VALUES (?,?,?,?,?)", (MAC, step, seconds, "v", at))
    conn.commit()


# --- Facts ------------------------------------------------------------------------------------------------------


def test_the_first_time_of_a_source_is_the_earliest_of_its_rows(conn):
    _nic(conn, "2026-11-03T00:00:00+00:00", speed=1000)
    _nic(conn, "2026-11-01T00:00:00+00:00", speed=1000)
    _nic(conn, "2026-11-02T00:00:00+00:00", speed=1000)
    s = memory_view.Facts(conn, "network", MAC).stats("nic_history")
    assert (s["first_at"], s["last_at"], s["rows"]) == ("2026-11-01T00:00:00+00:00", "2026-11-03T00:00:00+00:00", 3)


def test_only_the_twenty_newest_decisions_of_an_entity_are_kept_in_the_facts(conn):
    for n in range(memory_view.DECISIONS + 1):
        memory.record(conn, mode="shadow", rule="K2", action="FAIL_WAVE", verdict="HOLD", reason=f"r{n:02d}",
                      entity=("machine", MAC), at=f"2026-11-01T00:{n:02d}:00+00:00")
    got = memory_view.Facts(conn, "machine", MAC).decisions
    assert memory_view.DECISIONS == 20 and len(got) == 20
    assert got[0]["reason"] == "r20", "the newest first"


# --- _boot ----------------------------------------------------------------------------------------------------------


def test_the_slowest_boot_step_is_the_highest_average_with_its_plain_name_and_a_one_digit_max(conn):
    _boot(conn, "dhcp", 4.0)
    _boot(conn, "dhcp", 6.0)
    _boot(conn, "kernel", 12.345)
    _boot(conn, "kernel", 9.0)
    got = memory_view._boot(memory_view.Facts(conn, "machine", MAC))
    assert got["slowest"] == {"step": "kernel", "avg_s": 10.7, "max_s": 12.3, "n": 2}
    assert (got["steps"], got["transitions"]) == (2, 4)


def test_a_summarised_field_that_is_not_a_boot_step_is_not_one(conn):
    _boot(conn, "dhcp", 4.0)
    _summary(conn, "machine", MAC, "boot_step_times", 3,
             num={"boot_old_s": _stat(3, 3.0, 1.0, 1.0), "unrelated_s": _stat(1, 99.0, 99.0, 99.0),
                  "boot_other": _stat(1, 99.0, 99.0, 99.0)})
    got = memory_view._boot(memory_view.Facts(conn, "machine", MAC))
    assert got["steps"] == 2 and got["slowest"]["step"] == "dhcp"
    assert got["transitions"] == 4


def test_a_machine_with_no_boot_step_has_no_boot_card(conn):
    assert memory_view._boot(memory_view.Facts(conn, "machine", MAC)) is None


# --- _nic -------------------------------------------------------------------------------------------------------------


def test_the_nic_says_when_the_link_was_at_its_lowest_speed(conn):
    _nic(conn, "2026-11-01T00:00:00+00:00", speed=1000, crc=0, dropped=0)
    _nic(conn, "2026-11-02T00:00:00+00:00", speed=100, crc=5, dropped=2)
    _nic(conn, "2026-11-03T00:00:00+00:00", speed=1000, crc=9, dropped=7)
    got = memory_view._nic(memory_view.Facts(conn, "network", MAC))
    assert got["speed"] == {"last": 1000, "min": 100, "max": 1000, "low_at": "2026-11-02T00:00:00+00:00", "n": 3}
    assert got["crc"] == {"first": 0, "last": 9, "max": 9} and got["dropped"] == {"last": 7, "max": 7}
    assert got["samples"] == 3 and got["since"] == "2026-11-01T00:00:00+00:00"


def test_a_nic_whose_speed_never_changed_has_no_low_time(conn):
    _nic(conn, "2026-11-01T00:00:00+00:00", speed=1000)
    _nic(conn, "2026-11-02T00:00:00+00:00", speed=1000)
    assert memory_view._nic(memory_view.Facts(conn, "network", MAC))["speed"]["low_at"] is None


def test_a_counter_the_nic_never_reported_is_none_and_not_an_empty_card(conn):
    _nic(conn, "2026-11-01T00:00:00+00:00", speed=None, crc=4, dropped=None)
    got = memory_view._nic(memory_view.Facts(conn, "network", MAC))
    assert got["speed"] is None and got["dropped"] is None
    assert got["crc"] == {"first": 4, "last": 4, "max": 4}
    _nic(conn, "2026-11-02T00:00:00+00:00", speed=1000, crc=None, dropped=3, mac=OTHER)
    other = memory_view._nic(memory_view.Facts(conn, "network", OTHER))
    assert other["crc"] is None and other["dropped"] == {"last": 3, "max": 3}


# --- _drops ----------------------------------------------------------------------------------------------------------


def _wave(conn, sid, drops, at="2026-11-01T00:00:00+00:00"):
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream, drops) VALUES (?, '{}', ?, '{}', ?)",
                 (sid, at, json.dumps(drops)))
    conn.commit()


def test_the_receiver_drops_are_the_live_waves_and_the_summary_of_the_ones_that_left_the_window_added_up(conn):
    _wave(conn, "a", {MAC: {"rcvbuf": 3, "inerrors": None, "abandoned": 1}})
    _wave(conn, "b", {MAC: {"rcvbuf": 4, "inerrors": 2, "abandoned": None}, OTHER: {"rcvbuf": 99}})
    _wave(conn, "c", {OTHER: {"rcvbuf": 99}})
    _summary(conn, "network", MAC, "wave_rates", 5,
             num={"rcvbuf": _stat(4, 10.0, 0, 5), "inerrors": _stat(2, 6.0, 1, 5), "abandoned": _stat(1, 7.0, 7, 7)})
    n = memory_view.Facts(conn, "network", MAC)
    assert memory_view._drops(conn, n, MAC) == {
        "waves": 7, "rcvbuf": {"read": 6, "sum": 17}, "inerrors": {"read": 3, "sum": 8}, "abandoned": {"read": 2, "sum": 8}}


def test_an_unreadable_summary_is_not_added_and_a_field_nobody_read_is_none_not_zero(conn):
    _wave(conn, "a", {MAC: {"rcvbuf": 3, "inerrors": None, "abandoned": None}})
    _summary(conn, "network", MAC, "wave_rates", 50, raw="not json")
    n = memory_view.Facts(conn, "network", MAC)
    assert memory_view._drops(conn, n, MAC) == {
        "waves": 1, "rcvbuf": {"read": 1, "sum": 3}, "inerrors": {"read": 0, "sum": None}, "abandoned": {"read": 0, "sum": None}}


def test_a_receiver_that_dropped_nothing_anywhere_has_no_card(conn):
    _wave(conn, "a", {OTHER: {"rcvbuf": 1}})
    assert memory_view._drops(conn, memory_view.Facts(conn, "network", MAC), MAC) is None


# --- _slots ------------------------------------------------------------------------------------------------------------


def test_a_drawer_that_only_the_memory_remembers_is_listed_and_another_machines_is_not(conn):
    _summary(conn, "slot", f"{MAC}/7", "port_history", 4, num={"link_gbps": _stat(4, 24.0, 6.0, 6.0)})
    _summary(conn, "slot", f"{OTHER}/9", "port_history", 4)
    _summary(conn, "slot", f"{MAC}/x", "port_history", 4)
    _summary(conn, "slot", f"{MAC}0/5", "port_history", 4)
    got = memory_view._slots(conn, MAC)
    assert [s["port"] for s in got] == [7]


def test_a_drawer_with_only_failures_has_the_time_of_its_first_failure_and_no_link(conn):
    _summary(conn, "slot", f"{MAC}/7", "disk_failures", 2, first="2026-02-01T00:00:00+00:00")
    [slot] = memory_view._slots(conn, MAC)
    assert slot["since"] == "2026-02-01T00:00:00+00:00" and slot["rounds"] == 0 and slot["failures"] == 2
    assert slot["link"] is None and slot["link_max"] is None and slot["crc"] is None and slot["cable_fails"] is None


def test_a_drawer_with_link_readings_says_the_last_and_the_lowest_and_the_last_of_the_maximum(conn):
    for n, (gbps, top) in enumerate(((6.0, 6.0), (3.0, 6.0), (6.0, 6.0))):
        conn.execute("INSERT INTO port_history (session_id, mac, port, serial, crc_delta, link_gbps, link_max_gbps, cable_fail, at)"
                     " VALUES (?,?,?,?,?,?,?,?,?)", (f"s{n}", MAC, 2, "S1", 1, gbps, top, 0, f"2026-11-0{n + 1}T00:00:00+00:00"))
    conn.commit()
    [slot] = memory_view._slots(conn, MAC)
    assert slot["link"] == {"last": 6.0, "min": 3.0} and slot["link_max"] == 6.0
    assert slot["crc"] == 3 and slot["since"] == "2026-11-01T00:00:00+00:00" and slot["rounds"] == 3


# --- machine ---------------------------------------------------------------------------------------------------------


def test_the_machine_card_has_the_earliest_of_the_nic_the_wake_and_the_boot_as_its_first_time(conn):
    _nic(conn, "2026-11-05T00:00:00+00:00", speed=1000)
    conn.execute("INSERT INTO wol_wakes (mac, sent_at, sent_epoch, resent, early, alerted) VALUES (?,?,?,?,?,?)",
                 (MAC, "2026-11-03T00:00:00+00:00", 1.0, 0, 0, 0))
    _boot(conn, "dhcp", 4.0, at="2026-11-04T00:00:00+00:00")
    conn.commit()
    assert memory_view.machine(conn, MAC)["since"] == "2026-11-03T00:00:00+00:00"


# --- הסבב -------------------------------------------------------------------------------------------------------------


def _session(conn, sid="ses_a", created="2026-11-01T00:00:00+00:00"):
    conn.execute("INSERT OR IGNORE INTO groups (id, label, role, sort) VALUES ('cloners', 'משכפלים', 'cloner', 1)")
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
                 " created_at, last_join_at, kind) VALUES (?, 'cloners', 'img', '', 2, 60, 'closed', 'x', ?, 0, 'multicast')",
                 (sid, created))
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream) VALUES (?, '{}', ?, '{}')", (sid, created))
    conn.commit()


def test_an_open_round_with_no_close_time_still_lists_the_waves_that_began_after_it_opened(conn):
    _session(conn)
    got = memory_view.round_waves(conn, "2026-10-31T00:00:00+00:00", None)
    assert [w["session_id"] for w in got] == ["ses_a"]
    assert memory_view.round_waves(conn, "2026-11-02T00:00:00+00:00", None) == []


def _drive(conn, state_targets, mbps=None, model="Samsung X", serial="S1"):
    _session(conn)
    conn.execute("INSERT INTO disk_inventory (serial, model, size_bytes, mac, port, first_seen, last_seen) VALUES (?,?,?,?,?,?,?)",
                 (serial, model, 1, MAC, 2, "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"))
    conn.execute("INSERT INTO disk_events (session_id, mac, disk, port, serial, verdict, updated_at) VALUES"
                 " ('ses_a', ?, 'sdb', 2, ?, 'ok', '2026-11-01T00:00:00+00:00')", (MAC, serial))
    if mbps is not None:
        conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES ('ses_a', ?, ?, ?, ?, ?)",
                     (serial, model, MAC, mbps, "2026-11-01T00:00:00+00:00"))
    conn.execute("INSERT INTO session_members (session_id, mac, state, updated_at, targets_json) VALUES ('ses_a', ?, 'done', 't', ?)",
                 (MAC, json.dumps(state_targets)))
    conn.commit()


def test_a_drive_is_a_percent_of_its_models_average_and_its_state_skips_what_is_not_a_target_entry(conn):
    _drive(conn, ["junk", None, 5, {"dev": "sdb", "state": "done"}], mbps=300)
    conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES ('old', 'S2', 'Samsung X', ?, 500, 't')", (MAC,))
    conn.commit()
    [row] = memory_view._drives(conn, ["ses_a"], {})
    assert row["state"] == "done" and row["mbps"] == 300 and row["model"] == "Samsung X"
    assert row["pct_of_model"] == 75, "300 of the model's average 400"


def test_a_drive_with_no_measured_speed_or_no_model_has_no_percent(conn):
    _drive(conn, [{"dev": "sdb", "state": "done"}], mbps=None)
    assert memory_view._drives(conn, ["ses_a"], {})[0]["pct_of_model"] is None
    conn.execute("UPDATE disk_inventory SET model = NULL")
    conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES ('ses_a', 'S1', 'x', ?, 300, 't')", (MAC,))
    conn.commit()
    got = memory_view._drives(conn, ["ses_a"], {})[0]
    assert got["model"] is None and got["mbps"] == 300 and got["pct_of_model"] is None
