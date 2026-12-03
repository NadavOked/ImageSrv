"""#3638 / #3667 (Nadav 01/12, mock-up bundle B item 4) -- the time left as a range, "not measured yet" with its when, and the
brain's three lines under the room.

The ETA of #3638 is a number; on metal (R2, 18/11, one wave) the shown/actual ratio ranged 0.61..1.29. Nadav's decision: show a
RANGE. `round.eta_range_s = {low_s, high_s}` is the server's (`ETA_RANGE_FAST`/`ETA_RANGE_SLOW`, catalog `T-ETA-RANGE-*`,
estimates from that one wave), the console only draws it; `round.eta_min_sample_s` says when the first number comes. No `eta_s` =
no range (never a range around "not measured").

The three lines (`/room.brain_notes[]`, `room_brain_notes.py`): a cloner that does not wake, a jump in packet loss, a wiring
recommendation -- the brain suggests, a person decides; no finding = no line.

Negative control: `room.py`, `room_brain_notes.py` and `netloss.py` back to main.
"""

from __future__ import annotations

import pytest

from server.rounds import room as room_mod
from server.rounds import room_brain_notes as notes_mod
from test_room_eta_3638 import FORECAST, J3B, _actual, _after_threshold, _drawers_at, _wave_at  # noqa: F401

#: R2 (18/11, ארגוס-1מ, `runs\R2\poll.txt`, משכפל 2): (הוצג, בפועל) -- הטבלה ב-#3638 (תגובה 18/11 08:07). n=1.
R2 = [(308, 273), (324, 252), (250, 220), (216, 178), (153, 136), (115, 115), (74, 80), (36, 59), (31, 48), (30, 38)]


# --- the range ---------------------------------------------------------------------------------------------------------


def test_the_range_is_the_two_factors_around_the_eta():
    assert room_mod.ETA_RANGE_FAST == 0.78 and room_mod.ETA_RANGE_SLOW == 1.64
    assert room_mod._eta_range(520) == {"low_s": 405, "high_s": 853}


@pytest.mark.parametrize("eta", [None, 0, -5, True, 12.5, "520"])
def test_no_measured_eta_is_no_range(eta):
    assert room_mod._eta_range(eta) is None


def test_the_measured_waves_end_inside_the_range():
    """R2 -- the wave the factors come from (every sample, the late edge 36 -> 59 included) -- and J3b after the first
    sample: the real remaining time is inside [low, high] every time."""
    for shown, actual in R2:
        got = room_mod._eta_range(shown)
        assert got["low_s"] <= actual <= got["high_s"], (shown, actual, got)


def test_j3b_after_the_threshold_is_inside_the_range(monkeypatch):
    rows = _after_threshold()
    assert len(rows) >= 15, "the test checks almost nothing"
    for row in rows:
        wave = _wave_at(row, monkeypatch)
        got, actual = wave["eta_range_s"], _actual(row[0])
        assert got and got["low_s"] <= actual <= got["high_s"], (row[0], actual, got)


def test_the_wave_carries_the_range_and_when_the_first_number_comes(monkeypatch):
    row = _after_threshold()[0]
    wave = _wave_at(row, monkeypatch)
    assert wave["eta_range_s"] == room_mod._eta_range(wave["eta_s"]) and wave["eta_min_sample_s"] == room_mod.ETA_MIN_SAMPLE_S


def test_before_the_first_sample_there_is_no_range_but_the_wave_says_when(monkeypatch):
    """The first 90 s of writing: `eta_s` is None (#3638), so there is no range -- and `eta_min_sample_s` is how the screen says
    "יחושב אחרי כדקה וחצי"."""
    row = J3B[1]
    wave = _wave_at(row, monkeypatch)
    assert wave["eta_s"] is None and wave["eta_range_s"] is None and wave["eta_min_sample_s"] == 90


def test_a_wave_with_nothing_measured_has_no_range():
    wave = room_mod._wave_pace(None, [])
    assert wave["eta_s"] is None and wave["eta_range_s"] is None


# --- the three lines ---------------------------------------------------------------------------------------------------

MACS = ["a0:48:1c:8a:18:40", "78:ac:c0:9b:11:c2", "78:ac:c0:9b:11:c3"]
NAMES = {MACS[0]: "משכפל-1", MACS[1]: "משכפל-2", MACS[2]: "משכפל-3"}


def _view(monkeypatch, *, streaks=None, jumps=(), advice=None, cache_s=0):
    streaks = streaks or {}
    monkeypatch.setattr(notes_mod.learn_wol, "stats", lambda conn, mac, now=None: {"streak": streaks.get(mac, 0)})
    monkeypatch.setattr(notes_mod.netloss, "latest_jumps", lambda conn: list(jumps))
    monkeypatch.setattr(notes_mod.wiring, "advice", lambda conn, mac: (advice or {}).get(mac) or {"enough": False})
    return notes_mod.view(None, MACS, NAMES.get, cache_s)


def test_a_cloner_that_does_not_wake_is_one_orange_line_with_its_name(monkeypatch):
    got = _view(monkeypatch, streaks={MACS[2]: 3})
    assert got == [{"kind": "wol_no_wake", "level": "warn", "lead_he": "משכפל-3 לא מתעורר.",
                    "text_he": "ההפעלה מרחוק נשלחה שוב ושוב ואין תשובה (3 פעמים ברצף). בדקו חשמל וכבל רשת, או הדליקו אותו ביד."}]


def test_two_failed_wakes_in_a_row_are_not_yet_a_finding(monkeypatch):
    assert _view(monkeypatch, streaks={MACS[2]: 2}) == []


def test_a_jump_in_packet_loss_says_how_many_times(monkeypatch):
    got = _view(monkeypatch, jumps=[{"loss": 9.0, "baseline": 3.0, "waves": 6, "state": "jump"}])
    assert got == [{"kind": "net_loss_jump", "level": "warn", "lead_he": "איבוד חבילות ברשת קפץ פי 3",
                    "text_he": "לעומת הגלים הקודמים (6 גלים באותם תנאים). בדקו כבל וסוויץ'."}]
    got = _view(monkeypatch, jumps=[{"loss": 4.4, "baseline": 3.0, "waves": 5}, ])
    assert got[0]["lead_he"] == "איבוד חבילות ברשת קפץ פי 1.5"
    got = _view(monkeypatch, jumps=[{"loss": 60.0, "baseline": 3.0, "waves": 5}])
    assert got[0]["lead_he"] == "איבוד חבילות ברשת קפץ פי 20"


def test_a_jump_with_no_baseline_says_the_first_pass_figure_or_nothing(monkeypatch):
    got = _view(monkeypatch, jumps=[{"loss": 9.0, "baseline": None, "basis": "first_pass", "first_pass_permille": 700.0}])
    assert got == [{"kind": "net_loss_jump", "level": "warn", "lead_he": "איבוד חבילות ברשת קפץ.",
                    "text_he": "בשידור הראשון לא הגיעו 700‰ מהחתיכות. בדקו כבל וסוויץ'."}]
    assert _view(monkeypatch, jumps=[{"loss": 9.0, "baseline": None, "basis": "first_pass", "first_pass_permille": None}]) == []   # no figure: no guess
    assert _view(monkeypatch, jumps=[{"loss": 9.0, "baseline": 0, "waves": 5}]) == []                                              # zero baseline, no permille: not "x times"


ADVICE = {"enough": True, "model": "HP 8000 Elite", "moves": [{"from": 4, "to": 1, "drawer": 1}], "avoid": [4],
          "move_notes_he": ["המגירה הראשונה מחוברת היום ל-SATA 3. מומלץ להעביר אותה ל-SATA 0."], "text_he": "x"}


def test_a_wiring_recommendation_is_one_blue_line_per_model(monkeypatch):
    got = _view(monkeypatch, advice={MACS[0]: ADVICE, MACS[1]: ADVICE})
    assert got == [{"kind": "wiring", "level": "info", "lead_he": "המלצה:",
                    "text_he": "הדגם HP 8000 Elite: המגירה הראשונה מחוברת היום ל-SATA 3. מומלץ להעביר אותה ל-SATA 0."}]


@pytest.mark.parametrize("advice", [{"enough": False}, {**ADVICE, "enough": False}, {**ADVICE, "moves": [], "avoid": []}])
def test_no_evidence_or_nothing_to_do_is_no_line(monkeypatch, advice):
    assert _view(monkeypatch, advice={MACS[0]: advice}) == []


def test_all_three_in_the_mockups_order_and_colours(monkeypatch):
    got = _view(monkeypatch, streaks={MACS[2]: 3}, jumps=[{"loss": 9.0, "baseline": 3.0, "waves": 6}], advice={MACS[0]: ADVICE})
    assert [(n["kind"], n["level"]) for n in got] == [("wol_no_wake", "warn"), ("net_loss_jump", "warn"), ("wiring", "info")]


def test_a_source_that_fails_leaves_the_others(monkeypatch):
    monkeypatch.setattr(notes_mod.learn_wol, "stats", lambda conn, mac, now=None: {"streak": 3})
    monkeypatch.setattr(notes_mod.netloss, "latest_jumps", lambda conn: (_ for _ in ()).throw(RuntimeError("db is down")))
    monkeypatch.setattr(notes_mod.wiring, "advice", lambda conn, mac: {"enough": False})
    got = notes_mod.view(None, MACS, NAMES.get, 0)
    assert [n["kind"] for n in got] == ["wol_no_wake"] * 3          # the broken source is no line -- and not "all well" either


def test_the_answer_is_kept_for_a_few_seconds_per_set_of_cloners(monkeypatch):
    calls = []
    monkeypatch.setattr(notes_mod.learn_wol, "stats", lambda conn, mac, now=None: calls.append(mac) or {"streak": 0})
    monkeypatch.setattr(notes_mod.netloss, "latest_jumps", lambda conn: [])
    monkeypatch.setattr(notes_mod.wiring, "advice", lambda conn, mac: {"enough": False})
    monkeypatch.setitem(notes_mod._cache, "key", None)
    notes_mod.view(None, MACS, NAMES.get, 30)
    first = len(calls)
    notes_mod.view(None, MACS, NAMES.get, 30)
    assert len(calls) == first                                       # kept
    notes_mod.view(None, MACS[:2], NAMES.get, 30)
    assert len(calls) > first                                        # another set of cloners: asked again
    notes_mod.view(None, MACS[:2], NAMES.get, 0)
    assert len(calls) > first + 2                                    # cache off: asked every time


# --- the room page's answer ------------------------------------------------------------------------------------------

from test_server_room import CLONER1, room, room_server  # noqa: E402,F401 -- room_server is a fixture


def test_the_room_answer_carries_the_lines_and_a_failing_source_does_not_close_the_page(room_server, monkeypatch):
    from server.learn import wol as learn_wol            # noqa: PLC0415
    monkeypatch.setattr(learn_wol, "stats", lambda conn, mac, now=None: {"streak": 3 if mac == CLONER1 else 0})
    monkeypatch.setattr(notes_mod.netloss, "latest_jumps", lambda conn: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setitem(notes_mod._cache, "key", None)
    got = room(room_server["admin"])
    lines = got["brain_notes"]
    assert [(n["kind"], n["level"]) for n in lines] == [("wol_no_wake", "warn")], lines
    assert lines[0]["lead_he"] == "שכפול-1 לא מתעורר." or lines[0]["lead_he"].endswith("לא מתעורר."), lines
