"""#5262 -- בקרה שלילית ל-`server/brain/slotfill.py` (B33): הגבולות המדויקים (שני דיסקים, לקח אפס, בדיוק 80%), מה שאינו תצפית, תקרת
הגלים, המתג `off` והלוג בעברית. הטסטים הקיימים בודקים את `judge` ואת הנתיב הרגיל.
"""

from __future__ import annotations

import dataclasses
import json
import logging

import pytest
from server import db
from server.brain import slotfill, veto

MAC = "aa:bb:cc:dd:ee:01"


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "slot.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    veto.forget()


def _o(serial, needed=True, others=True, wave="w"):
    return slotfill.Obs(wave, serial, needed, others)


def _wave(conn, n, took, ports, *, offered=1000, drives=None, chunk=True):
    """גל n: מה שכל דיסק לקח (`took`: serial -> בתים), ובאיזה חיבור ישב (`ports`: serial -> port)."""
    sid = f"ses_{n:03d}"
    chunk_doc = {"stream_zbytes": offered, "drives": {MAC: took} if drives is None else drives}
    stream = json.dumps({"chunk": chunk_doc}) if chunk else json.dumps({})
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream) VALUES (?, '{}', ?, ?)",
                 (sid, f"2026-11-15T10:00:{n % 60:02d}+00:00", stream))
    for serial, port in ports.items():
        conn.execute("INSERT INTO port_history (session_id, mac, port, serial, at) VALUES (?, ?, ?, ?, ?)",
                     (sid, MAC, port, serial, f"2026-11-15T10:{n // 60:02d}:{n % 60:02d}+00:00"))
    conn.commit()
    return sid


def _three_short_waves(conn, first=1):
    for i, serial in enumerate(("D1", "D2", "D3"), start=first):
        _wave(conn, i, {serial: 100, f"K{i}": 1000}, {serial: 2, f"K{i}": 1})
    return f"ses_{first + 2:03d}"


# --- judge, Obs, _kept ------------------------------------------------------------------------------------------


def test_an_observation_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        _o("D1").needed = False


def test_exactly_two_different_disks_in_the_three_waves_are_enough_to_suspect_the_drawer():
    assert slotfill.judge([_o("D2"), _o("D2"), _o("D1")])[0] is True
    assert slotfill.judge([_o("D1"), _o("D1"), _o("D1")])[0] is False


@pytest.mark.parametrize("took,offered,kept", [(80, 100, True), (79, 100, False), (0, 100, False), (100, 100, True)])
def test_a_drive_kept_up_from_exactly_eighty_percent_and_zero_is_a_measurement(took, offered, kept):
    assert slotfill._kept(took, offered) is kept


@pytest.mark.parametrize("took", [-1, True, False, 1.5, "100", None, [1]])
def test_what_a_drive_took_that_is_not_a_count_is_not_a_measurement(took):
    assert slotfill._kept(took, 1) is None


# --- observations -----------------------------------------------------------------------------------------------


def test_a_drive_that_took_nothing_is_an_observation_that_needed_filling(conn):
    _wave(conn, 1, {"D1": 0, "K": 1000}, {"D1": 2})
    [obs] = slotfill.observations(conn, MAC, 2)
    assert (obs.serial, obs.needed, obs.others_kept) == ("D1", True, True)


def test_a_drawer_alone_in_the_cloner_has_no_neighbour_that_kept_up(conn):
    _wave(conn, 1, {"D1": 100}, {"D1": 2})
    [obs] = slotfill.observations(conn, MAC, 2)
    assert obs.others_kept is False


def test_one_neighbour_that_kept_up_is_enough_the_others_may_not_have(conn):
    _wave(conn, 1, {"D1": 100, "K1": 1000, "K2": 100}, {"D1": 2})
    [obs] = slotfill.observations(conn, MAC, 2)
    assert obs.others_kept is True


def test_a_wave_that_offered_nothing_or_whose_numbers_are_not_numbers_is_no_observation(conn):
    _wave(conn, 1, {"D1": 100}, {"D1": 2}, offered=0)
    _wave(conn, 2, {"D1": 100}, {"D1": 2}, offered=None)
    _wave(conn, 3, {"D1": 100}, {"D1": 2}, offered="1000")
    _wave(conn, 4, {"D1": 100}, {"D1": 2}, drives=[1, 2])
    _wave(conn, 5, {"D1": 100}, {"D1": 2}, drives={"other-mac": {"D1": 5}})
    _wave(conn, 6, {"D1": 100}, {"D1": 2}, chunk=False)
    assert slotfill.observations(conn, MAC, 2) == []


def test_only_the_twelve_newest_waves_of_a_drawer_are_read(conn):
    for n in range(slotfill.SCAN + 1):
        _wave(conn, n, {f"D{n}": 100, "K": 1000}, {f"D{n}": 2})
    got = slotfill.observations(conn, MAC, 2)
    assert len(got) == slotfill.SCAN == 12
    assert got[0].session_id == f"ses_{slotfill.SCAN:03d}" and got[-1].session_id == "ses_001"


# --- after_wave -------------------------------------------------------------------------------------------------


def test_the_log_line_is_hebrew_not_escaped(conn, caplog):
    last = _three_short_waves(conn)
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        assert slotfill.after_wave(conn, last, "room_x") == 1
    assert "חשד למגירה" in caplog.text and "\\u05" not in caplog.text
    assert f"{MAC}/2" in caplog.text


def test_the_off_switch_computes_and_records_nothing_even_when_the_wave_has_a_measurement(conn):
    last = _three_short_waves(conn)
    db.set_setting(conn, veto.SETTING, "off")
    assert slotfill.after_wave(conn, last, "room_x") == 0
    assert conn.execute("SELECT COUNT(*) FROM brain_decisions").fetchone()[0] == 0


def test_a_wave_with_no_first_pass_at_all_records_nothing_and_returns_zero(conn):
    _three_short_waves(conn)
    _wave(conn, 4, {"D4": 100, "K4": 1000}, {"D4": 2, "K4": 1}, chunk=False)
    assert slotfill.after_wave(conn, "ses_004", "room_x") == 0
    assert slotfill.after_wave(conn, "ses_none", "room_x") == 0
    assert conn.execute("SELECT COUNT(*) FROM brain_decisions").fetchone()[0] == 0


def test_a_drawer_that_was_not_measured_in_this_wave_does_not_stop_the_judging_of_the_others(conn):
    for i, serial in enumerate(("D1", "D2"), start=1):
        _wave(conn, i, {serial: 100, f"K{i}": 1000}, {serial: 2, f"K{i}": 1})
    # the third wave: the suspect drawer 2 is measured; drawer 3 (a disk with no entry in `drives`) is not at all
    _wave(conn, 3, {"D3": 100, "K3": 1000}, {"D3": 2, "K3": 1, "GONE": 3})
    assert slotfill.after_wave(conn, "ses_003", "room_x") == 1
