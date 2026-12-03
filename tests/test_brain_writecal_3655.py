"""#3655: the brain calibrates the size of the step up of `--write-kbps` (`WRITE_STEP_PERCENT`) from the ``WAVE_WRITE_RATE`` rows of K8 -- in shadow.

A step up is a ``RAISE``; a ``CUT`` right after it for the same drives and partition is an overshoot. From `MIN_TRANSITIONS` answered steps:
an overshoot halves the step (not under `STEP_MIN_PERCENT`), none adds `STEP_BY_PERCENT` (not over `STEP_MAX_PERCENT`). Fewer steps, or rows
that were not read, are ``UNDECIDED`` (never "keep": principle 5). **Only a row is written**: `chunk_rate.config` and the rate of every wave
are the opening constants (`test_the_config_and_the_next_write_rate_do_not_move`).

**Negative control:** `server/rounds/chunk_rate.py` and `server/brain/catalog.toml` back at the base, and `writecal.calibrate` mutated to never
decide: the behavioural tests fail on the row that a wave does not write and on the verdict that does not come out.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from server import db
from server.brain import memory, veto, writecal
from server.rounds import chunk_rate

from test_chunk_rate_3163 import wave

REPO = Path(__file__).resolve().parent.parent
SERIALS = ["S1", "S2"]
OTHER = ["S9"]


def row(verdict, serials=SERIALS, part=1):
    return {"verdict": verdict, "action": "WAVE_WRITE_RATE", "evidence": [{"serials": serials, "part": part}]}


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    return db.connect(tmp_path / "imagesrv.db")


def put(conn, verdicts, serials=SERIALS, part=1, sid="w0"):
    """The ``WAVE_WRITE_RATE`` rows of a series of waves, oldest first."""
    for i, verdict in enumerate(verdicts):
        memory.record(conn, mode="enforce", rule="K8", point="#3506", action="WAVE_WRITE_RATE", verdict=verdict,
                      reason=f"part {part}", evidence=[{"part": part, "serials": serials}], round_id=f"{sid}-{i}",
                      entity=("round", f"{sid}-{i}"), outcome="applied")


def cal(conn):
    return [d for d in memory.decisions(conn, rule="K8", limit=200) if d["action"] == "WRITE_CALIBRATE"]


# --- 1. the pure part ---------------------------------------------------------------------------------------------

def test_only_the_answer_to_a_raise_is_a_transition_and_the_newest_raise_has_none():
    rows = [row("PROBE"), row("RAISE"), row("RAISE"), row("CUT"), row("HOLD"), row("RAISE")]
    assert writecal.transitions(rows) == ["RAISE", "CUT"]                 # RAISE->RAISE, RAISE->CUT; the last RAISE is unanswered


def test_a_raise_is_answered_only_by_the_same_drives_and_partition():
    rows = [row("RAISE"), row("CUT", OTHER), row("CUT", SERIALS, part=2), row("HOLD")]
    assert writecal.transitions(rows) == ["HOLD"]


def test_rows_that_do_not_say_their_drives_are_not_a_side_of_a_transition():
    rows = [row("RAISE"), {"verdict": "CUT", "evidence": []}, {"verdict": "CUT"}, {"verdict": "CUT", "evidence": [{"serials": []}]}]
    assert writecal.transitions(rows) == []


def test_an_overshoot_halves_the_step():
    got = writecal.calibrate([row("RAISE"), row("RAISE"), row("RAISE"), row("CUT"), row("HOLD")], 10)
    assert (got["verdict"], got["step"], got["transitions"], got["overshoots"], got["why"]) == ("LOWER", 5, 3, 1, "overshoot")


def test_steps_that_were_all_taken_add_a_little():
    got = writecal.calibrate([row("RAISE")] * 3 + [row("HOLD")], 10)
    assert (got["verdict"], got["step"], got["overshoots"]) == ("RAISE", 15, 0)


def test_the_step_stays_inside_its_range():
    low = writecal.calibrate([row("RAISE"), row("CUT")] * 3, 5)
    high = writecal.calibrate([row("RAISE")] * 4, 20)
    assert (low["verdict"], low["step"], low["why"]) == ("KEEP", 5, "at_min")
    assert (high["verdict"], high["step"], high["why"]) == ("KEEP", 20, "at_max")


def test_fewer_than_the_least_steps_is_undecided_not_keep():
    got = writecal.calibrate([row("RAISE"), row("RAISE"), row("HOLD")], 10)         # two transitions
    assert (got["verdict"], got["step"], got["why"]) == ("UNDECIDED", 10, "few_transitions")


def test_rows_that_were_not_read_are_undecided_with_their_own_reason():
    got = writecal.calibrate(None, 10)
    assert (got["verdict"], got["why"], got["transitions"]) == ("UNDECIDED", "rows_not_read", None)


# --- 2. the rows, and what does not move ---------------------------------------------------------------------------

def test_a_wave_that_ended_writes_the_calibration_row_in_shadow(conn):
    put(conn, ["RAISE", "RAISE", "RAISE", "CUT"])
    wave(conn, "w2")
    [got] = cal(conn)
    assert (got["mode"], got["verdict"], got["round_id"]) == ("shadow", "LOWER", "w2")
    assert "3 צעדים" in got["reason"] and "5% במקום 10%" in got["reason"]


def test_without_history_the_row_says_why_it_did_not_decide(conn):
    wave(conn, "w3")
    [got] = cal(conn)
    assert got["verdict"] == "UNDECIDED" and "few_transitions" in got["reason"]


def test_with_the_brain_off_nothing_is_read_or_written(conn):
    put(conn, ["RAISE", "RAISE", "RAISE", "CUT"])
    db.set_setting(conn, veto.SETTING, veto.OFF)
    veto.forget()
    wave(conn, "w4")
    assert cal(conn) == []


def test_the_config_and_the_next_write_rate_do_not_move(conn):
    put(conn, ["RAISE", "RAISE", "RAISE", "CUT"])
    wave(conn, "w5")
    assert cal(conn)[0]["verdict"] == "LOWER"                                  # the brain would calibrate ...
    assert chunk_rate.config(conn).write_step_percent == chunk_rate.WRITE_STEP_PERCENT == 10    # ... and the step in force is the opening one


def test_a_failure_of_the_calibration_does_not_stop_the_wave(conn, monkeypatch):
    monkeypatch.setattr(writecal, "calibrate", lambda *a, **k: 1 / 0)
    wave(conn, "w6")
    assert chunk_rate.last_sample(conn) is not None


# --- 3. the catalog ---------------------------------------------------------------------------------------------

CATALOG = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}


@pytest.mark.parametrize("item_id,name", [("T-WCAL-MIN-TRANSITIONS", "MIN_TRANSITIONS"), ("T-WCAL-STEP-MIN", "STEP_MIN_PERCENT"),
                                          ("T-WCAL-STEP-MAX", "STEP_MAX_PERCENT"), ("T-WCAL-STEP-BY", "STEP_BY_PERCENT")])
def test_every_constant_is_in_the_catalog_as_an_estimate_with_the_value_the_code_has(item_id, name):
    item = CATALOG.get(item_id)
    assert item is not None, f"{item_id} ({name}) אינו בקטלוג"
    assert (item["file"], item["symbol"], item["source"]) == ("server/brain/writecal.py", name, "estimate")
    assert int(item["value"]) == getattr(writecal, name)
