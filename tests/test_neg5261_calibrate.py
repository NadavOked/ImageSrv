"""#5261 -- בקרה שלילית ל-`server/brain/calibrate.py`: מה שהמוטציות על הגבול, על המגבלה ועל נוסח הסיבה לא הפילו."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta

import pytest
from server import db
from server.brain import calibrate, memory, tick, veto

MAC = "aa:bb:cc:dd:ee:01"
DAY = 86400.0


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    tick.forget()
    c = db.connect(tmp_path / "brain.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    veto.forget()
    tick.forget()
    c.close()


def _history(conn, silences):
    for n, silence in enumerate(silences):
        at = (datetime.now(UTC) - timedelta(days=1, seconds=len(silences) - n)).isoformat(timespec="seconds")
        memory.record(conn, mode="shadow", rule="K1", point="KT2", action="LIVENESS", verdict="RECOVERED", reason="x",
                      evidence=(f"silence_s={silence}", "threshold_s=30"), round_id=f"R{n}", entity=("machine", MAC),
                      outcome=calibrate.RECOVERED_HE, at=at)


def _learn(conn, **kw):
    args = {"now": datetime.now(UTC).timestamp(), "start_s": 30.0, "lost_s": 180.0, "max_age_s": 90 * DAY}
    return calibrate.learn(conn, MAC, **{**args, **kw})


def test_only_the_last_five_hundred_observations_are_read(conn):
    _history(conn, [40] * 501)
    assert _learn(conn).observations == calibrate.LIMIT == 500


def test_a_learned_threshold_cannot_be_changed_and_has_no_observations_and_is_not_calibrated_unless_said(conn):
    got = calibrate.Learned(12.0, "why")
    assert (got.observations, got.calibrated) == (0, False)
    with pytest.raises(dataclasses.FrozenInstanceError):
        got.threshold_s = 99.0


def test_silences_that_only_reach_the_start_value_keep_it_and_say_they_are_shorter(conn):
    _history(conn, [24, 24, 24])                       # 24 x 1.25 = 30 = the start value: nothing to learn
    got = _learn(conn)
    assert (got.threshold_s, got.calibrated) == (30.0, False)
    assert "קצרות ממנו" in got.reason and "3 תצפיות, עד 24s" in got.reason


def test_the_reason_names_the_percentile_and_the_margin(conn):
    _history(conn, [40, 44, 48, 50, 52, 54, 56, 58, 60, 62])
    got = _learn(conn)
    assert got.reason == "מכויל 75s: 10 תצפיות ב-10 סבבים, האחוזון ה-90 60s כפול 1.25"


def test_a_threshold_that_would_pass_half_of_lost_is_cut_and_the_reason_names_the_percentile(conn):
    _history(conn, [40, 44, 48, 50, 52, 54, 56, 58, 60, 62])
    got = _learn(conn, lost_s=100.0)
    assert got.threshold_s == 50.0 and got.calibrated
    assert got.reason == "מכויל 50s, תקרה של חצי מ-LOST: 10 תצפיות, האחוזון ה-90 60s"


def test_the_nearest_rank_of_three_observations_is_the_largest_one(conn):
    _history(conn, [40, 50, 100])                      # ceil(0.9 x 3) = 3 -> the third; the margin is on it: 125
    got = _learn(conn, lost_s=1000.0)
    assert got.threshold_s == 125.0
