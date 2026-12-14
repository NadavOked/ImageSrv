"""#5262 -- בקרה שלילית ל-`server/brain/tick.py`: הרשם הפנימי (`_last`, `_state`, `_suspect`) -- פקיעת גלים ישנים בלי לגעת בחדשים,
`forget` של גל אחד, הגבול של המרווח, וחישוב הגיל ב-`recovered` (הראיה החדשה ביותר, ועוד הזמן שעבר). הטסטים הקיימים
(`test_brain_k6_3320`, `test_brain_calibrate_3064`) עוברים דרך `run`.
"""

from __future__ import annotations

import pytest
from server.brain import decide as brain
from server.brain import tick
from server.brain.observe import Cloner, Evidence, Snapshot

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _clean():
    tick.forget()
    yield
    tick.forget()


def _d(mac, verdict):
    return brain.Decision("K1", "LIVENESS", mac, verdict, "r")


def _snap(now, mac="m1", seen=()):
    cloners = (Cloner(mac, "writing", tuple(Evidence("progress", s, "x") for s in seen)),)
    return Snapshot(now=now, round_id="W", part=1, cloners=cloners, drawers=())


# --- due ---------------------------------------------------------------------------------------------------------


def test_the_constants_are_ten_seconds_and_sixteen_waves():
    assert (tick.TICK_S, tick.WAVES) == (10.0, 16)


def test_a_tick_is_due_once_in_ten_seconds_and_exactly_ten_is_due():
    assert tick.due("w", 100.0) is True
    assert tick.due("w", 105.0) is False
    assert tick.due("w", 109.99) is False
    assert tick.due("w", 110.0) is True
    assert tick.due("other", 100.0) is True, "another wave has its own clock"


def test_a_refused_tick_does_not_move_the_clock():
    tick.due("w", 100.0)
    assert tick.due("w", 105.0) is False
    assert tick.due("w", 110.0) is True, "the clock is from the tick that ran, 100, not from the refused one"


def test_sixteen_waves_are_all_remembered_and_the_seventeenth_forgets_the_oldest_with_its_state():
    for n in range(tick.WAVES):
        w = f"w{n:02d}"
        tick.due(w, 1000.0 + n)
        tick.changes(w, [_d("m1", "SUSPECT")])
    assert len(tick._last) == 16 and len(tick._state) == 16
    tick.due("w16", 2000.0)
    assert "w00" not in tick._last and len(tick._last) == 16
    assert ("w00", "m1") not in tick._state
    assert {k[0] for k in tick._state} == {f"w{n:02d}" for n in range(1, 16)}, "the others keep their state"


def test_the_suspects_of_a_forgotten_wave_go_with_it_and_the_others_stay():
    tick.due("old", 1000.0)
    tick.recovered("old", [_d("m1", "SUSPECT")], _snap(NOW, seen=[NOW - 5]), brain.Config())
    for n in range(tick.WAVES):
        tick.due(f"new{n:02d}", 1001.0 + n)
    tick.recovered("new15", [_d("m1", "SUSPECT")], _snap(NOW, seen=[NOW - 5]), brain.Config())
    assert ("old", "m1") not in tick._suspect and ("new15", "m1") in tick._suspect


# --- changes -----------------------------------------------------------------------------------------------------


def test_a_first_alive_is_not_a_change_and_a_first_suspect_is():
    assert tick.changes("w", [_d("a", "ALIVE"), _d("b", "SUSPECT")]) == [_d("b", "SUSPECT")]
    assert tick.changes("w", [_d("a", "ALIVE"), _d("b", "SUSPECT")]) == []
    assert tick.changes("w", [_d("a", "LOST")]) == [_d("a", "LOST")]


# --- recovered ---------------------------------------------------------------------------------------------------


def test_the_silence_is_the_age_of_the_newest_evidence_plus_the_time_until_it_was_seen_alive():
    cfg = brain.Config()
    assert tick.recovered("w", [_d("m1", "SUSPECT")], _snap(NOW, seen=[NOW - 100, NOW - 5]), cfg) == []
    got = tick.recovered("w", [_d("m1", "ALIVE")], _snap(NOW + 20), cfg)
    assert got == [("m1", 25.0, cfg.suspect_for("m1"))]


def test_a_machine_that_was_suspect_with_no_evidence_at_all_leaves_no_trace_to_recover():
    cfg = brain.Config()
    tick.recovered("w", [_d("m1", "SUSPECT")], _snap(NOW), cfg)
    assert tick.recovered("w", [_d("m1", "ALIVE")], _snap(NOW + 20), cfg) == []


def test_a_lost_machine_is_not_a_recovery_and_is_forgotten():
    cfg = brain.Config()
    tick.recovered("w", [_d("m1", "SUSPECT")], _snap(NOW, seen=[NOW - 5]), cfg)
    assert tick.recovered("w", [_d("m1", "LOST")], _snap(NOW + 40), cfg) == []
    assert ("w", "m1") not in tick._suspect


# --- forget ------------------------------------------------------------------------------------------------------


def _fill():
    cfg = brain.Config()
    for w in ("a", "b"):
        tick.due(w, 100.0)
        tick.changes(w, [_d("m1", "SUSPECT")])
        tick.recovered(w, [_d("m1", "SUSPECT")], _snap(NOW, seen=[NOW - 5]), cfg)


def test_forgetting_one_wave_removes_it_from_all_three_places_and_keeps_the_other():
    _fill()
    tick.forget("a")
    assert set(tick._last) == {"b"}
    assert set(tick._state) == {("b", "m1")}
    assert set(tick._suspect) == {("b", "m1")}


def test_forgetting_without_a_wave_removes_everything():
    _fill()
    tick.forget()
    assert (tick._last, tick._state, tick._suspect) == ({}, {}, {})
