"""#5175 (a child of #2215, wave 2): behavioural tests for `server/rounds/prodline.py`, the production line of #3181.

Real database, real reports: a round is opened with `open_line`, the cloner's progress reports go through `note_report`, and
what the agent is told (`reply`), what the console shows (`view`) and what the journal says are read back. The brain
(`brain.line`) is the real one: it decides who is named.
"""

from __future__ import annotations

import json
import time

import pytest

from server.db import connect
from server.rounds import prodline

M1 = "aa:bb:cc:00:00:01"
M2 = "aa:bb:cc:00:00:02"
MANIFEST = {"partitions": [{"role": "windows"}]}


@pytest.fixture(autouse=True)
def _module_memory_clean():
    prodline._WAITING.clear()
    prodline._TOLD_FULL.clear()
    yield
    prodline._WAITING.clear()
    prodline._TOLD_FULL.clear()


@pytest.fixture()
def conn(tmp_path):
    return connect(tmp_path / "imagesrv.db")


def _room_round(conn, round_id="r1", target=4, written=0, serials=()):
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, written_drives, written_serials, state, opened_by, created_at)"
                 " VALUES (?, 'img', ?, ?, ?, 'active', 'u', 'x')", (round_id, target, written, json.dumps(list(serials))))
    conn.commit()
    return conn.execute("SELECT * FROM room_rounds WHERE id = ?", (round_id,)).fetchone()


def _line(conn, *, target=4, queue=("PC-03", "PC-04"), ports=(1, 2), mac=M1, round_id="r1", **kw):
    """A production line: one cloner with `ports`, a name for each of its slots and `queue` for the rest."""
    selected = [{"mac": mac, "ports": list(ports)}]
    names = {"names": [{"mac": mac, "port": p, "name": f"PC-0{p}"} for p in ports], "queue": list(queue)}
    round_row = _room_round(conn, round_id, target=target, **kw)
    prodline.open_line(conn, round_id, selected, target, len(ports), names)
    conn.commit()
    return round_row


def _t(serial, port, state="writing", **extra):
    return {"dev": f"sd{port}", "serial": serial, "port": port, "state": state, **extra}


def _report(conn, round_row, targets, mac=M1, wait=None):
    """The agent reports `detached` first and `removed` in a later report (the kernel drops the node after the cache flush)."""
    if any(t.get("removed") for t in targets):
        prodline.note_report(conn, round_row, mac, [{k: v for k, v in t.items() if k != "removed"} for t in targets], None)
    got = prodline.note_report(conn, round_row, mac, targets, wait)
    conn.commit()
    return got


def _disks(conn, round_id="r1"):
    return [dict(r) for r in conn.execute("SELECT * FROM prodline_disks WHERE round_id = ? ORDER BY seq", (round_id,))]


def _by_serial(conn, serial, round_id="r1"):
    return next(r for r in _disks(conn, round_id) if r["serial"] == serial)


def _events(conn):
    return [(r["event"], r["detail"]) for r in conn.execute("SELECT event, detail FROM journal ORDER BY id")]


def _start(conn, **kw):
    """The line, with S1 and S2 bound to the two drawers."""
    round_row = _line(conn, **kw)
    _report(conn, round_row, [_t("S1", 1), _t("S2", 2)])
    return round_row


# ---------------------------------------------------------------- the automatic switch

def test_a_machines_drawers_come_from_its_mapping_and_an_unknown_machine_has_none(conn):
    conn.execute("INSERT INTO machines (mac, suffix, group_id, drawer_count, added_at) VALUES (?, 'cloner-1', 'grp_CLONERS', 5, 'x')", (M1,))
    conn.commit()
    assert prodline.machine_drawers(conn, M1) == 5
    assert prodline.machine_drawers(conn, M2) == 0


def test_drawers_sum_the_machines_but_never_fewer_than_the_slots_selected(conn):
    conn.execute("INSERT INTO machines (mac, suffix, group_id, drawer_count, added_at) VALUES (?, 'cloner-1', 'grp_CLONERS', 3, 'x')", (M1,))
    conn.commit()
    assert prodline.drawers(conn, [{"mac": M1, "ports": [1, 2]}]) == 3
    assert prodline.drawers(conn, [{"mac": M1, "ports": [1, 2]}, {"mac": M2, "ports": [1, 2, 3, 4]}]) == 7
    assert prodline.drawers(conn, []) == 0


@pytest.mark.parametrize("target, drawers, line", [(10, 9, True), (9, 9, False), (8, 9, False), (1, 0, True)])
def test_more_disks_than_drawers_is_a_line_and_equal_is_a_regular_round(target, drawers, line):
    assert prodline.is_line(target, drawers) is line


# ---------------------------------------------------------------- the names

SELECTED = [{"mac": M1, "ports": [1, 2]}]


def _raw(queue, names=("PC-01", "PC-02")):
    return {"names": [{"mac": M1, "port": p, "name": n} for p, n in zip((1, 2), names)], "queue": queue}


def test_validate_names_without_names_is_none_and_an_odd_value_is_refused():
    assert prodline.validate_names(None, SELECTED, 2, MANIFEST, False) is None
    assert prodline.validate_names(None, SELECTED, 4, MANIFEST, True) is None
    for raw in ("x", [], 5):
        with pytest.raises(ValueError, match="אינה תקינה"):
            prodline.validate_names(raw, SELECTED, 2, MANIFEST, True)


def test_a_regular_round_takes_no_queue_and_is_validated_as_room_names_does():
    with pytest.raises(ValueError) as err:
        prodline.validate_names(_raw(["PC-03"]), SELECTED, 2, MANIFEST, False)
    assert str(err.value) == prodline.QUEUE_NOT_LINE_HE
    got = prodline.validate_names(_raw([]), SELECTED, 2, MANIFEST, False)
    assert got == {"names": [{"mac": M1, "port": 1, "name": "PC-01"}, {"mac": M1, "port": 2, "name": "PC-02"}], "os": None}
    assert "queue" not in got


def test_a_line_needs_a_queue_list_and_a_name_for_every_disk_asked_for():
    with pytest.raises(ValueError, match="4 שמות, ונשלחו 2 בלבד"):
        prodline.validate_names({"names": _raw([])["names"]}, SELECTED, 4, MANIFEST, True)
    with pytest.raises(ValueError, match="4 שמות, ונשלחו 3"):
        prodline.validate_names(_raw(["PC-03"]), SELECTED, 4, MANIFEST, True)
    with pytest.raises(ValueError, match="4 שמות, ונשלחו 5"):
        prodline.validate_names(_raw(["PC-03", "PC-04", "PC-05"]), SELECTED, 4, MANIFEST, True)


def test_a_line_returns_the_canonical_choice_with_the_queue_in_order():
    got = prodline.validate_names(_raw(["PC-04", "PC-03"]), SELECTED, 4, MANIFEST, True)
    assert got["queue"] == ["PC-04", "PC-03"]
    assert got["names"] == [{"mac": M1, "port": 1, "name": "PC-01"}, {"mac": M1, "port": 2, "name": "PC-02"}]
    assert got["os"] is None


@pytest.mark.parametrize("bad", ["", "has space", "12345", None, "a" * 16])
def test_a_queue_name_the_hostname_rule_refuses_is_refused_with_the_rule(bad):
    from server.core import hostname_rule
    with pytest.raises(ValueError) as err:
        prodline.validate_names(_raw(["PC-03", bad]), SELECTED, 4, MANIFEST, True)
    assert str(err.value) == hostname_rule.computer_name_refusal(bad)


def test_the_same_name_twice_is_refused_whatever_the_case_and_wherever_it_sits():
    with pytest.raises(ValueError, match="השם pc-03 מופיע פעמיים"):
        prodline.validate_names(_raw(["PC-03", "pc-03"]), SELECTED, 4, MANIFEST, True)
    with pytest.raises(ValueError, match="השם pc-01 מופיע פעמיים"):
        prodline.validate_names(_raw(["PC-03", "pc-01"]), SELECTED, 4, MANIFEST, True)


# ---------------------------------------------------------------- opening the line

def test_open_line_writes_a_row_for_every_disk_asked_for(conn):
    _line(conn)
    line = prodline.line_of(conn, "r1")
    assert (line["drawers"], line["target"]) == (2, 4)
    assert [(d["seq"], d["name"], d["mac"], d["port"], d["serial"], d["state"]) for d in _disks(conn)] == [
        (0, "PC-01", M1, 1, None, "writing"), (1, "PC-02", M1, 2, None, "writing"),
        (2, "PC-03", None, None, None, "queued"), (3, "PC-04", None, None, None, "queued")]


def test_open_line_remembers_the_serials_the_console_showed(conn):
    selected = [{"mac": M1, "ports": [1, 2], "shown": [{"port": 2, "serial": "X2"}, "junk", {"port": 1, "serial": "X1"}]}]
    _room_round(conn, target=2)
    prodline.open_line(conn, "r1", selected, 2, 2, None)
    assert [(d["port"], d["serial"], d["name"]) for d in _disks(conn)] == [(1, "X1", None), (2, "X2", None)]


def test_open_line_without_names_still_counts_and_leaves_the_rows_unnamed(conn):
    _room_round(conn, target=3)
    prodline.open_line(conn, "r1", SELECTED, 3, 2, None)
    assert [(d["name"], d["state"]) for d in _disks(conn)] == [(None, "writing"), (None, "writing"), (None, "queued")]


def test_a_queue_shorter_than_the_extra_disks_leaves_the_rest_unnamed(conn):
    _room_round(conn, target=4)
    prodline.open_line(conn, "r1", SELECTED, 4, 2, {"names": [], "queue": ["PC-03"]})
    assert [d["name"] for d in _disks(conn)] == [None, None, "PC-03", None]


def test_line_of_is_none_for_no_round_and_for_a_regular_round(conn):
    assert prodline.line_of(conn, None) is None
    assert prodline.line_of(conn, "") is None
    assert prodline.line_of(conn, "nope") is None
    _line(conn)
    assert prodline.line_of(conn, "r1")["round_id"] == "r1"


# ---------------------------------------------------------------- identifying the targets of a report

def test_identities_take_serial_and_port_from_the_target_and_fall_back_to_the_hello_inventory(conn):
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)",
                 (M1, json.dumps([{"dev": "sda", "serial": "INV1", "port": 4}, {"dev": "sdb", "serial": "INV2", "port": 5}, "junk"])))
    conn.commit()
    targets = [{"dev": "sda"}, {"dev": "sdb", "serial": "OWN", "port": 0}, {"dev": "sdc", "serial": "S3", "port": 3},
               {"dev": "sdb", "serial": "", "port": 7}, {"dev": "sdz"}, "junk", None, {"dev": "sdc", "serial": "S9", "port": True},
               {"dev": "sdd", "serial": "S4", "port": -1}, {"dev": "sde", "serial": 5, "port": 1}]
    got = prodline.identities(conn, M1, targets)
    assert [(serial, port) for _, serial, port in got] == [("INV1", 4), ("OWN", 0), ("S3", 3), ("INV2", 7)]
    assert got[0][0] is targets[0]
    assert prodline.identities(conn, M1, "not a list") == []
    assert prodline.identities(conn, M1, None) == []


# ---------------------------------------------------------------- the next state of a disk

@pytest.mark.parametrize("now, report, want", [
    ("writing", {"state": "failed"}, "failed"),
    ("removed", {"state": "failed"}, "failed"),
    ("done", {"state": "writing", "removed": True}, "removed"),
    ("removable", {"state": "done", "removed": True}, "removed"),
    ("writing", {"state": "writing", "removed": True}, "writing"),
    ("failed", {"state": "done", "removed": True}, "done"),     # a failed disk that reports done is done: only a written disk is removed
    ("writing", {"state": "done"}, "done"),
    ("writing", {"state": "done", "detached": True}, "removable"),
    ("writing", {"state": "done", "detached": "yes"}, "done"),
    ("done", {"state": "done", "detached": True}, "removable"),
    ("removable", {"state": "done"}, "removable"),
    ("removable", {"state": "done", "detached": False}, "removable"),
    ("removed", {"state": "done", "detached": True}, "removed"),
    ("removed", {"state": "done"}, "removed"),
    ("writing", {"state": "verifying"}, "writing"),
    ("failed", {"state": "writing"}, "writing"),
    ("reserved", {"state": "writing"}, "writing"),
    ("done", {"state": "writing"}, "done"),
    ("removable", {"state": "verifying"}, "removable"),
    ("writing", {"state": "skipped"}, "writing"),
    ("writing", {}, "writing")])
def test_next_state(now, report, want):
    assert prodline._next_state({"state": now}, report) == want


# ---------------------------------------------------------------- a report that is not for a line

def test_a_report_for_a_regular_round_is_not_the_lines_business(conn):
    round_row = _room_round(conn)
    assert prodline.note_report(conn, round_row, M1, [_t("S1", 1)]) is None
    assert prodline.reply(conn, round_row, M1) is None
    assert prodline.view(conn, round_row) is None
    assert prodline.written_serials(conn, "r1") == set()
    assert conn.execute("SELECT COUNT(*) FROM prodline_disks").fetchone()[0] == 0


def test_a_report_that_breaks_the_line_is_answered_with_none_and_never_raises(conn):
    _line(conn)
    assert prodline.note_report(conn, {"id": "r1"}, M1, [_t("S1", 1)]) is None          # a round row that lacks the counters


# ---------------------------------------------------------------- the life of a disk

def test_the_first_report_binds_each_serial_to_the_row_of_its_drawer(conn):
    round_row = _line(conn)
    got = _report(conn, round_row, [_t("S1", 1), _t("S2", 2)])
    assert [(d["serial"], d["port"], d["name"], d["state"]) for d in _disks(conn)[:2]] == [("S1", 1, "PC-01", "writing"), ("S2", 2, "PC-02", "writing")]
    assert got["names"] == {"S1": "PC-01", "S2": "PC-02"}
    assert got["written"] == 0 and got["target"] == 4 and got["remaining"] == 4
    assert got["next_name"] == "PC-03" and got["queue_left"] == 2
    assert got["insert"] == {} and got["removable"] == [] and got["refused"] == []
    assert [e for e, _ in _events(conn)] == ["prodline", "prodline"]
    assert "join seq=0 name=PC-01" in _events(conn)[0][1]


def test_done_is_written_but_not_removable_until_the_agent_says_detached(conn):
    round_row = _start(conn)
    got = _report(conn, round_row, [_t("S1", 1, "done")])
    assert _by_serial(conn, "S1")["state"] == "done"
    assert got["written"] == 1 and got["remaining"] == 3 and got["removable"] == []
    got = _report(conn, round_row, [_t("S1", 1, "done", detached=True)])
    assert _by_serial(conn, "S1")["state"] == "removable"
    assert got["removable"] == [1] and got["written"] == 1


def test_a_removed_disk_leaves_its_drawer_reserving_the_next_name(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True)])
    got = _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)])
    assert _by_serial(conn, "S1")["state"] == "removed"
    reserved = [d for d in _disks(conn) if d["state"] == "reserved"]
    assert [(d["name"], d["mac"], d["port"], d["serial"]) for d in reserved] == [("PC-03", M1, 1, None)]
    assert got["insert"] == {"1": "PC-03"} and got["removable"] == []
    assert got["next_name"] == "PC-04" and got["queue_left"] == 1
    assert got["written"] == 1
    assert any(e == "prodline" and "reserved seq=2 name=PC-03" in d for e, d in _events(conn))


def test_a_drawer_still_holding_a_disk_does_not_reserve_a_name(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)])
    assert _by_serial(conn, "S1")["state"] == "removed"
    _report(conn, round_row, [_t("S3", 1, "writing")])                 # a new disk went into the same drawer at once
    _report(conn, round_row, [_t("S1", 1, "done", removed=True)])
    assert [d["state"] for d in _disks(conn) if d["port"] == 1].count("reserved") == 0


def test_no_name_is_reserved_when_the_queue_is_empty(conn):
    round_row = _start(conn, queue=(), target=2)
    got = _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)])
    assert [d["state"] for d in _disks(conn)] == ["removed", "writing"]
    assert got["insert"] == {} and got["next_name"] is None and got["queue_left"] == 0


def test_a_new_disk_in_the_reserved_drawer_takes_the_name_kept_for_it(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)])
    got = _report(conn, round_row, [_t("S3", 1, "writing")])
    assert (_by_serial(conn, "S3")["name"], _by_serial(conn, "S3")["state"]) == ("PC-03", "writing")
    assert got["insert"] == {} and got["names"]["S3"] == "PC-03"
    assert any(e == "prodline" and "join seq=2 name=PC-03" in d for e, d in _events(conn))
    decisions = conn.execute("SELECT verdict FROM brain_decisions WHERE rule = 'LINE'").fetchall()
    assert [r["verdict"] for r in decisions] == ["RESERVED_NAME"]


def test_a_new_disk_in_an_unreserved_drawer_takes_the_first_name_in_the_queue(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S3", 2, "writing")])                  # drawer 2 holds S2 still, S3 is a third disk
    assert (_by_serial(conn, "S3")["name"], _by_serial(conn, "S3")["port"]) == ("PC-03", 2)
    assert _by_serial(conn, "S2")["name"] == "PC-02"


def test_a_failed_disk_keeps_its_name_and_stays_out_of_the_names_the_agent_is_told(conn):
    round_row = _start(conn)
    got = _report(conn, round_row, [_t("S2", 2, "failed")])
    assert (_by_serial(conn, "S2")["state"], _by_serial(conn, "S2")["name"]) == ("failed", "PC-02")
    assert got["names"] == {"S1": "PC-01"}
    assert "S2" not in got["names"] and got["queue_left"] == 2          # the name did not go back to the queue
    again = _report(conn, round_row, [_t("S2", 2, "writing")])          # the same disk, written again: same name
    assert (_by_serial(conn, "S2")["state"], again["names"]["S2"]) == ("writing", "PC-02")


def test_a_disk_the_agent_will_not_write_never_takes_a_name(conn):
    round_row = _start(conn)
    for state in ("failed", "skipped", "cancelled"):
        got = _report(conn, round_row, [_t(f"N-{state}", 1, state)])
        assert got["refused"] == [] and f"N-{state}" not in got["names"]
    assert [d["serial"] for d in _disks(conn)] == ["S1", "S2", None, None]
    assert [d["state"] for d in _disks(conn)[2:]] == ["queued", "queued"]


def test_a_disk_beyond_what_was_asked_for_is_refused_and_said_once(conn):
    round_row = _start(conn, queue=(), target=2)
    got = _report(conn, round_row, [_t("X1", 1, "writing")])
    assert got["refused"] == ["X1"]
    assert [d["serial"] for d in _disks(conn)] == ["S1", "S2"]
    _report(conn, round_row, [_t("X1", 1, "writing")])                    # the agent reports every two seconds
    full = [d for e, d in _events(conn) if e == "prodline_full"]
    assert len(full) == 1 and f"r1 {M1} X1" in full[0]
    again = _report(conn, round_row, [_t("X1", 1, "writing"), _t("X2", 1, "writing")])
    assert again["refused"] == ["X1", "X2"]                                # sorted, all of them, every time
    assert len([e for e, _ in _events(conn) if e == "prodline_full"]) == 2    # only the new serial is said


def test_a_new_disk_in_the_place_of_a_failed_one_is_written_without_a_name(conn):
    round_row = _start(conn, queue=(), target=2)
    _report(conn, round_row, [_t("S2", 2, "failed")])
    got = _report(conn, round_row, [_t("S3", 2, "writing")])
    assert got["refused"] == []
    extra = _by_serial(conn, "S3")
    assert (extra["name"], extra["state"], extra["seq"], extra["port"]) == (None, "writing", 2, 2)
    assert got["names"] == {"S1": "PC-01"}                                # no name for S3: the image's own name stays
    unnamed = [d for e, d in _events(conn) if e == "prodline_unnamed"]
    assert len(unnamed) == 1 and "r1 unnamed seq=2" in unnamed[0] and "אין שם פנוי" in unnamed[0]


def test_a_disk_of_the_first_wave_the_console_did_not_know_binds_to_the_row_of_its_slot_not_to_a_queue_name(conn):
    round_row = _line(conn)
    _report(conn, round_row, [_t("S1", 1)])
    assert [(d["serial"], d["name"]) for d in _disks(conn)[:3]] == [("S1", "PC-01"), (None, "PC-02"), (None, "PC-03")]


# ---------------------------------------------------------------- the counter

def test_the_counter_adds_what_earlier_waves_counted_to_the_disks_written_now_once_each(conn):
    round_row = _room_round(conn, target=6, written=2, serials=("OLD1", "OLD2"))
    prodline.open_line(conn, "r1", SELECTED, 6, 2, None)
    conn.execute("UPDATE prodline_disks SET serial = 'OLD1', state = 'done' WHERE seq = 0")       # already counted by an earlier wave
    conn.execute("UPDATE prodline_disks SET serial = 'NEW1', state = 'removed' WHERE seq = 1")
    conn.execute("UPDATE prodline_disks SET serial = 'NEW2', state = 'removable' WHERE seq = 2")
    conn.execute("UPDATE prodline_disks SET serial = 'NEW3', state = 'writing' WHERE seq = 3")
    conn.commit()
    rows = prodline._rows(conn, "r1")
    assert prodline.counter(round_row, rows) == (4, 6)
    assert prodline.written_serials(conn, "r1") == {"OLD1", "NEW1", "NEW2"}


def test_a_written_disk_without_a_serial_is_not_counted(conn):
    round_row = _room_round(conn, target=2)
    prodline.open_line(conn, "r1", SELECTED, 2, 2, None)
    conn.execute("UPDATE prodline_disks SET state = 'done' WHERE seq = 0")
    conn.commit()
    assert prodline.counter(round_row, prodline._rows(conn, "r1")) == (0, 2)
    assert prodline.written_serials(conn, "r1") == set()


def test_remaining_is_never_negative(conn):
    round_row = _room_round(conn, target=1, written=3)
    prodline.open_line(conn, "r1", SELECTED, 1, 2, None)
    got = prodline.reply(conn, round_row, M1)
    assert (got["written"], got["target"], got["remaining"]) == (3, 1, 0)


# ---------------------------------------------------------------- what the agent is told

def test_reply_names_only_this_machines_live_disks_and_its_reserved_and_removable_drawers(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True), _t("S2", 2, "done", detached=True)])
    mine = prodline.reply(conn, round_row, M1, refused=("Z2", "Z1"))
    assert mine["insert"] == {"1": "PC-03"} and mine["removable"] == [2]
    assert mine["names"] == {"S1": "PC-01", "S2": "PC-02"}
    assert mine["refused"] == ["Z1", "Z2"]
    other = prodline.reply(conn, round_row, M2)
    assert other["names"] == {} and other["insert"] == {} and other["removable"] == []
    assert other["queue_left"] == 1 and other["next_name"] == "PC-04"


# ---------------------------------------------------------------- the cloner that waits for a disk

def test_a_cloner_that_says_it_waits_is_waiting_while_there_is_something_to_wait_for(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True)], wait={"s": 7})
    got = prodline.waiting("r1")
    assert [(w["mac"], w["since_s"]) for w in got] == [(M1, 7)]
    assert any(e == "prodline" and d.startswith(f"r1 wait {M1} queue_left=2 insert=-") for e, d in _events(conn))
    _report(conn, round_row, [_t("S1", 1, "done", detached=True)], wait={"s": 9})
    assert [w["since_s"] for w in prodline.waiting("r1")] == [9]
    assert len([d for e, d in _events(conn) if " wait " in d]) == 1       # the change is journalled once


def test_the_wait_event_says_which_drawers_hold_a_name(conn):
    round_row = _start(conn, queue=("PC-03",), target=3)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)], wait={"s": 0})
    assert any(f"wait {M1} queue_left=0 insert=1" in d for _, d in _events(conn))
    assert [w["since_s"] for w in prodline.waiting("r1")] == [0]


@pytest.mark.parametrize("wait", [None, {}, {"s": True}, {"s": -1}, {"s": 1.5}, {"s": "3"}, "x", 5, {"t": 3}])
def test_a_report_without_a_proper_wait_takes_the_cloner_out_of_the_waiting(conn, wait):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done")], wait={"s": 4})
    assert len(prodline.waiting("r1")) == 1
    _report(conn, round_row, [_t("S1", 1, "done")], wait=wait)
    assert prodline.waiting("r1") == []


def test_a_cloner_with_nothing_to_wait_for_is_not_waiting_even_if_it_says_so(conn):
    round_row = _start(conn, queue=(), target=2)
    _report(conn, round_row, [_t("S1", 1, "done")], wait={"s": 4})
    assert prodline.waiting("r1") == []


def test_a_silent_cloner_is_not_shown_as_waiting_and_other_rounds_leftovers_are_dropped(conn, monkeypatch):
    round_row = _start(conn)
    now = time.monotonic()
    prodline._WAITING[("r1", M2)] = (10, now - prodline.WAIT_FRESH_S - 1)
    prodline._WAITING[("r1", "aa:bb:cc:00:00:03")] = (10, now - prodline.WAIT_FRESH_S + 5)
    prodline._WAITING[("old", M1)] = (3, now)
    assert [w["mac"] for w in prodline.waiting("r1")] == ["aa:bb:cc:00:00:03"]
    assert prodline.waiting("r1")[0]["since_s"] >= 10 + prodline.WAIT_FRESH_S - 5
    assert prodline.waiting("nope") == []
    _report(conn, round_row, [_t("S1", 1, "done")], wait={"s": 1})
    assert ("old", M1) not in prodline._WAITING


def test_waiting_adds_the_time_that_passed_since_the_agent_said_it(conn, monkeypatch):
    monkeypatch.setattr(prodline.time, "monotonic", lambda: 1000.0)
    prodline._WAITING[("r1", M1)] = (5, 990.4)
    assert prodline.waiting("r1") == [{"mac": M1, "since_s": 14}]


# ---------------------------------------------------------------- what the console sees

def test_view_is_the_whole_line_for_the_console(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)], wait={"s": 3})
    got = prodline.view(conn, round_row)
    assert (got["drawers"], got["target"], got["written"], got["remaining"]) == (2, 4, 1, 3)
    assert got["next_name"] == "PC-04" and got["queue_left"] == 1
    assert [(w["mac"], w["since_s"]) for w in got["waiting"]] == [(M1, 3)]
    assert [(d["seq"], d["name"], d["mac"], d["port"], d["serial"], d["state"]) for d in got["disks"]] == [
        (0, "PC-01", M1, 1, "S1", "removed"), (1, "PC-02", M1, 2, "S2", "writing"),
        (2, "PC-03", M1, 1, None, "reserved"), (3, "PC-04", None, None, None, "queued")]
    assert all(d["changed_at"] for d in got["disks"])
    assert isinstance(got["decisions"], list)


# ---------------------------------------------------------------- what the first probe found unpinned

def test_a_stored_drawer_mapping_decides_how_many_drawers_a_machine_has(conn):
    conn.execute("INSERT INTO machines (mac, suffix, group_id, drawer_count, drawer_slots, added_at)"
                 " VALUES (?, 'cloner-1', 'grp_CLONERS', 5, ?, 'x')", (M1, json.dumps(["sata:1", "sata:3"])))
    conn.commit()
    assert prodline.machine_drawers(conn, M1) == 2


@pytest.mark.parametrize("age, shown", [(0, True), (29.9, True), (30.0, True), (30.5, False), (31, False)])
def test_a_cloner_is_shown_as_waiting_for_exactly_thirty_seconds_after_it_last_said_so(monkeypatch, age, shown):
    monkeypatch.setattr(prodline.time, "monotonic", lambda: 1000.0)
    prodline._WAITING[("r1", M1)] = (5, 1000.0 - age)
    assert prodline.WAIT_FRESH_S == 30
    assert [w["mac"] for w in prodline.waiting("r1")] == ([M1] if shown else [])


def test_a_new_disk_that_joins_is_journalled_once_as_a_join_and_not_again_as_a_state_change(conn):
    round_row = _start(conn)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)])
    before = len(_events(conn))
    _report(conn, round_row, [_t("S3", 1, "writing")])
    new = [d for _, d in _events(conn)[before:]]
    assert len(new) == 1 and new[0].startswith("r1 join seq=2 name=PC-03 ") and f"{M1}:1 serial=S3" in new[0]


def test_every_state_change_is_journalled_with_the_name_the_slot_and_the_serial(conn):
    round_row = _start(conn)
    before = len(_events(conn))
    _report(conn, round_row, [_t("S1", 1, "done")])
    _report(conn, round_row, [_t("S1", 1, "done", detached=True)])
    assert [d for _, d in _events(conn)[before:]] == [f"r1 done seq=0 name=PC-01 {M1}:1 serial=S1",
                                                      f"r1 removable seq=0 name=PC-01 {M1}:1 serial=S1"]


def test_the_failure_of_one_disk_in_a_report_counts_before_the_next_disk_in_the_same_report_is_judged(conn):
    """S2 fails and S3 comes in the same report: the failed disk no longer fills the target, so S3 takes its place unnamed
    (judged on stale rows it would be refused as one too many)."""
    round_row = _start(conn, queue=(), target=2)
    got = _report(conn, round_row, [_t("S2", 2, "failed"), _t("S3", 2, "writing")])
    assert got["refused"] == []
    assert (_by_serial(conn, "S3")["name"], _by_serial(conn, "S3")["state"]) == (None, "writing")


def test_two_drawers_emptied_in_one_report_each_keep_a_different_name(conn):
    round_row = _start(conn)
    got = _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True),
                                    _t("S2", 2, "done", detached=True, removed=True)])
    assert got["insert"] == {"1": "PC-03", "2": "PC-04"}
    assert [(d["name"], d["port"], d["state"]) for d in _disks(conn) if d["state"] == "reserved"] == [("PC-03", 1, "reserved"), ("PC-04", 2, "reserved")]


def test_a_drawer_that_emptied_twice_keeps_one_name_not_two(conn):
    round_row = _start(conn, queue=("PC-03", "PC-04", "PC-05"), target=5)
    _report(conn, round_row, [_t("S1", 1, "done", detached=True, removed=True)])
    _report(conn, round_row, [_t("S3", 1, "writing")])
    _report(conn, round_row, [_t("S3", 1, "done", detached=True, removed=True)])
    reserved = [(d["name"], d["port"]) for d in _disks(conn) if d["state"] == "reserved"]
    assert reserved == [("PC-04", 1)]
    assert [d["state"] for d in _disks(conn) if d["name"] == "PC-05"] == ["queued"]


def test_an_unnamed_disk_is_journalled_as_unnamed_only(conn):
    round_row = _start(conn, queue=(), target=2)
    _report(conn, round_row, [_t("S2", 2, "failed")])
    _report(conn, round_row, [_t("S3", 2, "writing")])
    assert [d for e, d in _events(conn) if e == "prodline" and "unnamed" in d] == []
    assert len([1 for e, _ in _events(conn) if e == "prodline_unnamed"]) == 1


def test_a_report_for_a_regular_round_leaves_no_trace_in_the_journal_or_the_brain(conn):
    round_row = _room_round(conn)
    assert prodline.note_report(conn, round_row, M1, [_t("S1", 1)]) is None
    conn.commit()
    assert _events(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM brain_decisions").fetchone()[0] == 0


def test_a_report_that_breaks_the_line_says_so_in_the_server_log(conn, caplog):
    _line(conn)
    with caplog.at_level("ERROR", logger="imagesrv.prodline"):
        assert prodline.note_report(conn, {"id": "r1"}, M1, [_t("S1", 1)]) is None
    assert any("the report of" in r.getMessage() and M1 in r.getMessage() for r in caplog.records)


def test_view_never_shows_a_negative_remaining_and_says_no_next_name_when_the_queue_is_empty(conn):
    round_row = _room_round(conn, target=1, written=3)
    prodline.open_line(conn, "r1", SELECTED, 1, 2, None)
    conn.commit()
    got = prodline.view(conn, round_row)
    assert (got["written"], got["target"], got["remaining"]) == (3, 1, 0)
    assert got["next_name"] is None and got["queue_left"] == 0
    assert prodline.reply(conn, round_row, M1)["next_name"] is None


def test_view_carries_the_latest_twelve_brain_decisions_of_the_round_and_no_more(conn):
    from server.brain import memory
    round_row = _start(conn)
    for n in range(13):
        memory.record(conn, mode="shadow", rule="LINE", point="B22", action="NAME", verdict="NEXT_IN_QUEUE", reason=f"r{n}",
                      evidence=(f"serial=X{n}",), round_id="r1", entity=("disk", f"X{n}"), outcome="x")
    conn.commit()
    assert len(prodline.view(conn, round_row)["decisions"]) == 12
