"""#5261 -- בקרה שלילית ל-`server/brain/gate_machines.py` ול-`gate_core.py`: מה שנשאר אחרי הטסטים הקיימים."""

from __future__ import annotations

import dataclasses
import json

import pytest
from server import db
from server.brain import gate_core, gate_machines
from server.brain.gate_core import BLOCK, OPEN, UNDECIDED, WARN, Reading

MAC = "aa:bb:cc:dd:ee:01"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "gm.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    c.close()


def _round(conn, slots, session="W1"):
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at, target_slots_json, wave_session_id) VALUES ('R1', 'img', 2, 'active', 'tester', '2026-01-01T00:00:00+00:00', ?, ?)",
                 (slots if isinstance(slots, str) else json.dumps(slots), session))
    conn.commit()


# --- gate_core --------------------------------------------------------------------------------------------


def test_a_reading_cannot_be_changed_after_it_is_made_and_has_no_machine_by_default():
    r = Reading(OPEN, "x")
    assert (r.evidence, r.mac) == ((), None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.verdict = BLOCK


def test_undecided_is_never_open_and_carries_what_it_was_given():
    r = gate_core.undecided("why", ("a=1",), MAC)
    assert (r.verdict, r.reason, r.evidence, r.mac) == (UNDECIDED, "why", ("a=1",), MAC)


# --- _name ---------------------------------------------------------------------------------------------------


def test_a_name_that_could_not_be_read_is_the_mac(conn, monkeypatch):
    def broken(*_a, **_k):
        raise RuntimeError("no names")

    monkeypatch.setattr(gate_machines, "name_of", broken)
    assert gate_machines._name(conn, MAC) == MAC


def test_a_machine_that_is_not_registered_is_named_by_its_mac(conn):
    assert gate_machines._name(conn, MAC) == MAC


# --- _round ---------------------------------------------------------------------------------------------------


def test_the_ports_of_a_round_are_the_real_integers_only(conn):
    _round(conn, [{"mac": MAC, "ports": [1, "2", True, 3, 4.0, None]}])
    context, slots = gate_machines._round(conn, "R1")
    assert slots == {MAC: {1, 3}}
    assert context == "session:W1"


def test_a_round_with_no_wave_has_no_context_and_a_round_that_is_missing_is_unread(conn):
    _round(conn, [{"mac": MAC, "ports": [1]}], session=None)
    assert gate_machines._round(conn, "R1") == (None, {MAC: {1}})
    assert gate_machines._round(conn, "R-nope") == (None, None)


def test_slots_that_are_not_json_are_unread_and_not_empty(conn):
    _round(conn, "not json")
    assert gate_machines._round(conn, "R1") == (None, None)


# --- _wiring -----------------------------------------------------------------------------------------------


def _advice(monkeypatch, value):
    from server.learn import wiring

    def advice(_conn, _mac):
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(wiring, "advice", advice)


ADVICE = {"enough": True, "avoid": [3, 5], "text_he": "הימנעו מחיבור 3", "move_notes_he": ["העבר ל-1"]}


def test_a_port_the_advice_says_to_avoid_is_a_warning_that_was_checked(conn, monkeypatch):
    _advice(monkeypatch, ADVICE)
    assert gate_machines._wiring(conn, MAC, {3, 4}) == (("wiring=avoid_in_round", "avoid_port=3"), "הימנעו מחיבור 3 העבר ל-1", False)


def test_ports_that_do_not_meet_the_advice_are_ok(conn, monkeypatch):
    _advice(monkeypatch, ADVICE)
    assert gate_machines._wiring(conn, MAC, {1, 2}) == (("wiring=ok",), None, False)


def test_the_ports_of_the_round_not_known_is_not_checked(conn, monkeypatch):
    _advice(monkeypatch, ADVICE)
    assert gate_machines._wiring(conn, MAC, None) == (("wiring=round_ports_unknown",), None, True)


def test_not_enough_measurements_is_no_basis_and_not_a_failure(conn, monkeypatch):
    _advice(monkeypatch, {**ADVICE, "enough": False})
    assert gate_machines._wiring(conn, MAC, {3}) == (("wiring=no_basis",), None, False)


def test_advice_that_raised_is_not_checked_and_names_the_error(conn, monkeypatch):
    _advice(monkeypatch, ValueError("x"))
    assert gate_machines._wiring(conn, MAC, {3}) == (("wiring=error:ValueError",), None, True)


def test_advice_with_no_text_is_still_a_warning(conn, monkeypatch):
    _advice(monkeypatch, {"enough": True, "avoid": [3], "text_he": None, "move_notes_he": []})
    assert gate_machines._wiring(conn, MAC, {3}) == (("wiring=avoid_in_round", "avoid_port=3"), "", False)


# --- _each --------------------------------------------------------------------------------------------------


def test_no_machines_is_undecided_and_one_that_raised_is_undecided_by_name_and_the_rest_are_read(conn):
    assert [r.verdict for r in gate_machines._each(conn, (), "x", lambda m: Reading(OPEN, m))] == [UNDECIDED]

    def one(mac):
        if mac == "bad":
            raise KeyError("k")
        return Reading(WARN, mac, (), mac)

    got = gate_machines._each(conn, ("good", "bad"), "x", one)
    assert [(r.verdict, r.mac) for r in got] == [(WARN, "good"), (UNDECIDED, "bad")]
    assert got[1].reason == "bad: לא הצלחנו לבדוק: KeyError" and got[1].evidence == ("error=KeyError",)


# --- pxe ---------------------------------------------------------------------------------------------------


def _pxe(monkeypatch, state, events):
    from server.net import pxe_log

    monkeypatch.setattr(pxe_log, "since_last_wake", lambda _c, _m: "S0")
    monkeypatch.setattr(pxe_log, "verdict", lambda _c, _m, _s: {"state": state, "he": "הנוסח", "since": "S0", "events": events})


@pytest.mark.parametrize("state,events,verdict", [
    ("no_dhcp", [], UNDECIDED),
    ("no_dhcp", [{"e": 1}], WARN),
    ("some_other_problem", [], WARN),
    ("some_other_problem", [{"e": 1}], WARN),
    ("hello", [], OPEN),
    ("unchecked", [], UNDECIDED),
])
def test_a_machine_with_no_events_at_all_is_not_measured_only_when_the_problem_is_no_dhcp(conn, monkeypatch, state, events, verdict):
    _pxe(monkeypatch, state, events)
    [got] = gate_machines.pxe(conn, (MAC,), "R1")
    assert got.verdict == verdict, got
    assert got.evidence == (f"state={state}", "since=S0", f"events={len(events)}")
