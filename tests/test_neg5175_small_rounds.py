"""#5175 (a child of #2215, wave 2): behavioural tests that give a failing control to the small `server/rounds` modules.

`room_fail.fail_wave`, `round_cloners.busy/label`, `session_kinds`, `room_drivers` -- each assertion reads a value back
(a row of the database, a returned dict, a name), none greps the source. Every one of them was mutated by hand or by
`probe.py` (one token or one statement at a time); the survivors that matter are what these tests pin.
"""

from __future__ import annotations

import json

import pytest

from server.db import connect
from server.rounds import room_drivers, room_fail, round_cloners, session_kinds

MAC_A = "aa:bb:cc:00:00:01"
MAC_B = "aa:bb:cc:00:00:02"


@pytest.fixture()
def conn(tmp_path):
    return connect(tmp_path / "imagesrv.db")


def _round(conn, round_id: str, *, state: str = "active", wave: str | None = None, created: str = "2026-01-01T00:00:00+00:00",
           slots=None, drivers=None) -> None:
    conn.execute(
        "INSERT INTO room_rounds (id, image_id, target_drives, state, wave_session_id, opened_by, created_at,"
        " target_slots_json, driver_models_json) VALUES (?, 'img', 1, ?, ?, 'nadav', ?, ?, ?)",
        (round_id, state, wave, created, None if slots is None else json.dumps(slots),
         None if drivers is None else json.dumps(drivers)))
    conn.commit()


def _row(conn, round_id: str):
    return conn.execute("SELECT * FROM room_rounds WHERE id = ?", (round_id,)).fetchone()


# ---------------------------------------------------------------- room_fail.fail_wave

def test_fail_wave_fails_the_active_round_of_that_wave_and_says_why(conn):
    _round(conn, "r1", wave="ses_1")
    _round(conn, "r2", wave="ses_2")
    assert room_fail.fail_wave(conn, "ses_1", "השולח נפל") is True
    row = _row(conn, "r1")
    assert (row["state"], row["failed_reason"]) == ("failed", "השולח נפל")
    assert row["closed_at"]                                    # a closing time is written, not left empty
    other = _row(conn, "r2")
    assert (other["state"], other["failed_reason"], other["closed_at"]) == ("active", None, None)


@pytest.mark.parametrize("state", ["closed", "failed", "closing"])
def test_fail_wave_leaves_a_round_that_is_not_active_alone(conn, state):
    _round(conn, "r1", state=state, wave="ses_1")
    assert room_fail.fail_wave(conn, "ses_1", "late") is False
    row = _row(conn, "r1")
    assert (row["state"], row["failed_reason"]) == (state, None)


def test_fail_wave_on_an_unknown_wave_is_false_and_changes_nothing(conn):
    _round(conn, "r1", wave="ses_1")
    assert room_fail.fail_wave(conn, "ses_other", "x") is False
    assert _row(conn, "r1")["state"] == "active"


def test_fail_wave_commits_by_default(conn):
    _round(conn, "r1", wave="ses_1")
    assert room_fail.fail_wave(conn, "ses_1", "x") is True
    conn.rollback()                                            # a write that was not committed would go back here
    assert _row(conn, "r1")["state"] == "failed"


def test_fail_wave_inside_a_caller_transaction_does_not_commit(conn):
    """`commit=False`: the caller (`sessions.fail`) owns the transaction -- a rollback there undoes the round too."""
    _round(conn, "r1", wave="ses_1")
    assert room_fail.fail_wave(conn, "ses_1", "x", commit=False) is True
    assert _row(conn, "r1")["state"] == "failed"               # visible inside the transaction
    conn.rollback()
    assert _row(conn, "r1")["state"] == "active"               # and not committed behind the caller's back


def test_fail_wave_inside_a_caller_transaction_says_false_when_nothing_matched(conn):
    _round(conn, "r1", state="closed", wave="ses_1")
    assert room_fail.fail_wave(conn, "ses_1", "x", commit=False) is False


# ---------------------------------------------------------------- round_cloners.busy / label

def test_busy_maps_each_held_mac_to_the_row_of_the_round_that_holds_it(conn):
    _round(conn, "r1", slots=[{"mac": MAC_A, "ports": [1]}])
    _round(conn, "r2", slots=[{"mac": MAC_B, "ports": [1]}], created="2026-01-01T00:00:01+00:00")
    got = round_cloners.busy(conn, {MAC_A, MAC_B})
    assert sorted(got) == [MAC_A, MAC_B]
    assert (got[MAC_A]["id"], got[MAC_B]["id"]) == ("r1", "r2")


def test_busy_names_only_the_macs_it_was_asked_about(conn):
    _round(conn, "r1", slots=[{"mac": MAC_A, "ports": [1]}, {"mac": MAC_B, "ports": [1]}])
    assert sorted(round_cloners.busy(conn, [MAC_B])) == [MAC_B]
    assert round_cloners.busy(conn, []) == {}


def test_busy_ignores_rounds_that_are_not_active(conn):
    for n, state in enumerate(("closed", "failed", "closing")):
        _round(conn, f"r{n}", state=state, slots=[{"mac": MAC_A, "ports": [1]}])
    assert round_cloners.busy(conn, {MAC_A}) == {}


def test_busy_reads_a_round_without_a_target_selection_as_holding_nothing(conn):
    _round(conn, "old", slots=None)
    _round(conn, "empty", slots=[], created="2026-01-01T00:00:01+00:00")
    assert round_cloners.busy(conn, {MAC_A}) == {}


def test_busy_gives_the_oldest_round_when_two_active_rounds_hold_the_same_mac(conn):
    _round(conn, "new", slots=[{"mac": MAC_A, "ports": [1]}], created="2026-01-01T00:00:09+00:00")
    _round(conn, "old", slots=[{"mac": MAC_A, "ports": [2]}], created="2026-01-01T00:00:01+00:00")
    assert round_cloners.busy(conn, {MAC_A})[MAC_A]["id"] == "old"


def test_busy_skips_a_slot_item_with_no_mac(conn):
    _round(conn, "r1", slots=[{"ports": [1]}, {"mac": MAC_A, "ports": [1]}])
    assert sorted(round_cloners.busy(conn, {MAC_A})) == [MAC_A]


def test_label_of_a_registered_cloner_is_the_name_the_operator_sees(conn):
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, 'cloner-3', 'grp_CLONERS', 'x')", (MAC_A,))
    conn.commit()
    assert round_cloners.label(conn, MAC_A) == "משכפל-3"


def test_label_of_an_unregistered_mac_is_the_canonical_mac(conn):
    assert round_cloners.label(conn, "AA-BB-CC-00-00-09") == "aa:bb:cc:00:00:09"


def test_label_of_something_that_is_not_a_mac_is_what_was_given(conn):
    assert round_cloners.label(conn, "not-a-mac") == "not-a-mac"


# ---------------------------------------------------------------- session_kinds

def test_session_kinds_are_the_two_the_whole_server_branches_on():
    assert session_kinds.MULTICAST == "multicast"
    assert session_kinds.UNICAST == "unicast"
    assert session_kinds.KINDS == ("multicast", "unicast")


# ---------------------------------------------------------------- room_drivers

PACKAGES = [{"name": "lenovo-m70q", "match": [{"vendor": "LENOVO", "model": "ThinkCentre M70q Gen 3"}]},
            {"name": "hp-800", "match": [{"vendor": "HP", "model": "EliteDesk 800 G6"}]},
            {"name": "pci-only", "match": [{"pci": "8086:1234"}]}]
SELECTED = [{"mac": MAC_A, "ports": [1, 2]}, {"mac": MAC_B, "ports": [1]}]


def _pick(mac=MAC_A, port=1, vendor="lenovo", model="thinkcentre m70q gen 3") -> dict:
    return {"mac": mac, "port": port, "vendor": vendor, "model": model}


def test_validate_without_a_choice_is_none():
    assert room_drivers.validate(None, SELECTED, PACKAGES) is None
    assert room_drivers.validate([], SELECTED, PACKAGES) is None


def test_validate_stores_the_library_spelling_of_the_model_not_what_was_typed():
    got = room_drivers.validate([_pick()], SELECTED, PACKAGES)
    assert got == [{"mac": MAC_A, "port": 1, "vendor": "LENOVO", "model": "ThinkCentre M70q Gen 3"}]


def test_validate_canonicalises_the_mac_and_sorts_by_mac_then_port():
    raw = [_pick(mac="AA:BB:CC:00:00:02", port=1, vendor="HP", model="EliteDesk 800 G6"),
           _pick(port=2), _pick(port=1)]
    got = room_drivers.validate(raw, SELECTED, PACKAGES)
    assert [(i["mac"], i["port"]) for i in got] == [(MAC_A, 1), (MAC_A, 2), (MAC_B, 1)]
    assert got[2]["vendor"] == "HP"


@pytest.mark.parametrize("raw", ["x", {"a": 1}, 5])
def test_validate_refuses_a_choice_that_is_not_a_list(raw):
    with pytest.raises(ValueError, match="אינה תקינה"):
        room_drivers.validate(raw, SELECTED, PACKAGES)


def test_validate_refuses_a_choice_with_no_selected_disks():
    with pytest.raises(ValueError, match="דורשים בחירת דיסקי יעד"):
        room_drivers.validate([_pick()], None, PACKAGES)


@pytest.mark.parametrize("item", ["x", None, {"port": 1, "vendor": "LENOVO", "model": "ThinkCentre M70q Gen 3"},
                                  _pick(mac="nope"), _pick(port=True), _pick(port="1"), _pick(port=None)])
def test_validate_refuses_an_item_that_is_not_a_well_formed_mac_and_integer_port(item):
    with pytest.raises(ValueError, match="אינה תקינה"):
        room_drivers.validate([item], SELECTED, PACKAGES)


def test_validate_refuses_the_same_disk_twice_even_when_the_mac_is_spelled_differently():
    with pytest.raises(ValueError, match="נבחר פעמיים"):
        room_drivers.validate([_pick(), _pick(mac="AA-BB-CC-00-00-01")], SELECTED, PACKAGES)


def test_validate_refuses_a_disk_that_is_not_a_target():
    with pytest.raises(ValueError, match="שאינו בין דיסקי היעד"):
        room_drivers.validate([_pick(port=3)], SELECTED, PACKAGES)
    with pytest.raises(ValueError, match="שאינו בין דיסקי היעד"):
        room_drivers.validate([_pick(mac="aa:bb:cc:00:00:99")], SELECTED, PACKAGES)


def test_validate_refuses_a_model_with_no_package_and_names_it():
    with pytest.raises(ValueError, match="אין בשרת חבילת דרייברים לדגם Dell Optiplex"):
        room_drivers.validate([_pick(vendor="Dell", model="Optiplex")], SELECTED, PACKAGES)
    with pytest.raises(ValueError, match="אין בשרת חבילת דרייברים"):      # a PCI-only package is not a model
        room_drivers.validate([_pick(vendor=None, model=None)], SELECTED, PACKAGES)


def _stored(drivers):
    return {"driver_models_json": None if drivers is None else json.dumps(drivers)}


CHOSEN = [{"mac": MAC_A, "port": 2, "vendor": "LENOVO", "model": "M70q"},
          {"mac": MAC_B, "port": 1, "vendor": "HP", "model": "800"},
          {"mac": MAC_A, "port": 1, "vendor": "LENOVO", "model": "M70q"}]


def test_view_and_ports_for_read_the_stored_choice_back():
    row = _stored(CHOSEN)
    assert room_drivers.view(row) == CHOSEN
    assert room_drivers.ports_for(row, MAC_A) == [1, 2]
    assert room_drivers.ports_for(row, MAC_B) == [1]
    assert room_drivers.ports_for(row, "aa:bb:cc:00:00:77") == []       # a round with drivers, none for this machine


def test_a_round_without_drivers_is_none_everywhere_not_an_empty_choice():
    for row in (_stored(None), None):
        assert room_drivers.ports_for(row, MAC_A) is None
        assert room_drivers.choice(row, MAC_A, 1) is None
    assert room_drivers.view(_stored(None)) is None


def test_choice_names_the_model_of_that_disk_only():
    row = _stored(CHOSEN)
    assert room_drivers.choice(row, MAC_A, 2) == {"vendor": "LENOVO", "model": "M70q"}
    assert room_drivers.choice(row, MAC_B, 1) == {"vendor": "HP", "model": "800"}
    assert room_drivers.choice(row, MAC_B, 2) is None                   # right mac, wrong port
    assert room_drivers.choice(row, "aa:bb:cc:00:00:77", 1) is None     # right port, wrong mac
    assert room_drivers.choice(_stored(None), MAC_A, 1) is None
