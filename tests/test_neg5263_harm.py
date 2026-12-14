"""#5263 -- בקרה שלילית ל-`server/brain/harm.py` (בדיקת ההרעה של canary): `bucket`, קריאת הגלים מהטבלאות, `judge` עם כל הסיפים על הקצה המדויק,
ו-`check` מול DB אמיתי כולל כשל. כל הערכים הצפויים נכתבים כאן כמספרים וכמחרוזות.
"""

from __future__ import annotations

import dataclasses
import logging

import pytest

from server import db
from server.brain import harm as H
from server.brain import memory

SINCE = "2026-01-01T00:00:00+00:00"


def W(id, seconds=100.0, image="img", size=3, members=4, failed=0):
    return H.Wave(id, image, size, seconds, members, failed)


def _arm(prefix, n, **kw):
    return [W(f"{prefix}{i}", **kw) for i in range(n)]


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "harm.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def test_the_names_and_the_estimates():
    assert (H.OK, H.HARM, H.NOT_MEASURED) == ("OK", "HARM", "NOT_MEASURED")
    assert (H.MAX_DURATION_RATIO, H.MAX_FAILURE_RISE, H.MIN_ARM) == (1.10, 0.02, 3)
    assert H.BUCKETS == ((5, "<=5"), (15, "<=15"))


@pytest.mark.parametrize("size,name", [(0, "<=5"), (1, "<=5"), (5, "<=5"), (6, "<=15"), (15, "<=15"), (16, ">15"), (100, ">15")])
def test_a_group_size_falls_in_one_of_three_buckets_and_the_edges_belong_to_the_smaller(size, name):
    assert H.bucket(size) == name


# --- judge ----------------------------------------------------------------------------------------------------------------------


def test_waves_that_run_the_same_in_both_arms_are_ok_with_the_numbers_shown():
    out = H.judge(_arm("t", 3), _arm("c", 3))
    assert out == {"state": "OK", "reasons": [], "duration_ratio": 1.0, "failure_rise": 0.0, "treated_waves": 3, "control_waves": 3, "strata_used": 1}


def test_ten_percent_slower_is_the_limit_and_over_it_is_harm():
    at_limit = H.judge(_arm("t", 3, seconds=110.0), _arm("c", 3, seconds=100.0))
    assert (at_limit["state"], at_limit["duration_ratio"], at_limit["reasons"]) == ("OK", 1.1, [])
    over = H.judge(_arm("t", 3, seconds=111.0), _arm("c", 3, seconds=100.0))
    assert (over["state"], over["duration_ratio"], over["reasons"]) == ("HARM", 1.11, ["slower"])
    faster = H.judge(_arm("t", 3, seconds=50.0), _arm("c", 3, seconds=100.0))
    assert (faster["state"], faster["duration_ratio"]) == ("OK", 0.5)


def test_the_ratio_is_the_median_of_the_waves_of_each_arm_and_is_rounded_to_three_places():
    treated = [W("t0", seconds=100.0), W("t1", seconds=200.0), W("t2", seconds=1000.0)]
    control = [W("c0", seconds=90.0), W("c1", seconds=100.0), W("c2", seconds=300.0)]
    assert H.judge(treated, control)["duration_ratio"] == 2.0
    out = H.judge(_arm("t", 3, seconds=100.0), _arm("c", 3, seconds=300.0))
    assert out["duration_ratio"] == 0.333


def test_two_points_of_failed_members_is_the_limit_and_over_it_is_harm():
    at_limit = H.judge(_arm("t", 3, members=50, failed=1), _arm("c", 3, members=50, failed=0))
    assert (at_limit["state"], at_limit["failure_rise"], at_limit["reasons"]) == ("OK", 0.02, [])
    over = H.judge(_arm("t", 3, members=100, failed=3), _arm("c", 3, members=100, failed=0))
    assert (over["state"], over["failure_rise"], over["reasons"]) == ("HARM", 0.03, ["more_failures"])
    better = H.judge(_arm("t", 3, members=10, failed=0), _arm("c", 3, members=10, failed=2))
    assert (better["state"], better["failure_rise"]) == ("OK", -0.2)


def test_the_rise_is_pooled_over_the_members_and_rounded_to_four_places():
    treated = [W("t0", members=3, failed=1), W("t1", members=3, failed=0), W("t2", members=3, failed=0)]
    control = _arm("c", 3, members=3, failed=0)
    out = H.judge(treated, control)
    assert out["failure_rise"] == 0.1111 and out["state"] == "HARM"


def test_both_limits_exceeded_gives_both_reasons_in_order():
    out = H.judge(_arm("t", 3, seconds=200.0, members=10, failed=5), _arm("c", 3, seconds=100.0, members=10, failed=0))
    assert (out["state"], out["reasons"]) == ("HARM", ["slower", "more_failures"])


def test_one_measured_limit_over_is_harm_even_when_the_other_is_not_measured():
    treated = [W(f"t{i}", seconds=None, members=10, failed=0) for i in range(3)]
    control = [W(f"c{i}", seconds=None, members=10, failed=0) for i in range(3)]
    out = H.judge(treated + _arm("tt", 0), control)
    assert (out["state"], out["duration_ratio"], out["failure_rise"], out["reasons"]) == ("NOT_MEASURED", None, 0.0, ["duration_not_measured"])
    treated = [W(f"t{i}", seconds=None, members=10, failed=5) for i in range(3)]
    out = H.judge(treated, control)
    assert (out["state"], out["reasons"], out["duration_ratio"]) == ("HARM", ["more_failures"], None)


def test_too_few_waves_in_an_arm_is_not_measured_and_never_a_pass():
    out = H.judge(_arm("t", 2), _arm("c", 3))
    assert out == {"state": "NOT_MEASURED", "reasons": ["duration_not_measured", "failures_not_measured"], "duration_ratio": None,
                   "failure_rise": None, "treated_waves": 2, "control_waves": 3, "strata_used": 0}
    out = H.judge(_arm("t", 3), _arm("c", 2))
    assert (out["state"], out["control_waves"]) == ("NOT_MEASURED", 2)
    assert H.judge([], [])["reasons"] == ["duration_not_measured", "failures_not_measured"]


def test_waves_that_did_not_run_to_their_close_have_no_duration_but_still_count_for_failures():
    treated = [W("t0", seconds=None, failed=4), W("t1", seconds=None, failed=4), W("t2", seconds=100.0, failed=4)]
    control = _arm("c", 3, failed=0)
    out = H.judge(treated, control)
    assert out["duration_ratio"] is None and out["failure_rise"] == 1.0
    assert (out["state"], out["reasons"]) == ("HARM", ["more_failures"])


def test_a_control_arm_whose_median_time_is_zero_has_no_ratio():
    out = H.judge(_arm("t", 3, seconds=5.0), _arm("c", 3, seconds=0.0))
    assert out["duration_ratio"] is None and out["failure_rise"] == 0.0 and out["reasons"] == ["duration_not_measured"]


def test_a_wave_is_only_compared_with_waves_of_the_same_image_and_size_bucket():
    treated = _arm("ta", 3, image="a", size=3, seconds=100.0) + _arm("tb", 3, image="b", size=3, seconds=300.0)
    control = _arm("ca", 3, image="a", size=3, seconds=100.0) + _arm("cb", 3, image="b", size=3, seconds=100.0)
    out = H.judge(treated, control)
    assert out["strata_used"] == 2 and out["duration_ratio"] == 2.0, "the median of the ratios 1.0 and 3.0"
    assert out["state"] == "HARM"
    mixed = H.judge(_arm("t", 3, size=3), _arm("c", 3, size=6))
    assert (mixed["state"], mixed["strata_used"]) == ("NOT_MEASURED", 0), "<=5 against <=15 is no stratum"
    same_bucket = H.judge(_arm("t", 3, size=1), _arm("c", 3, size=5))
    assert same_bucket["state"] == "OK" and same_bucket["strata_used"] == 1


def test_a_stratum_short_in_one_arm_is_left_out_and_the_others_still_count():
    treated = _arm("ta", 3, image="a") + _arm("tb", 2, image="b", seconds=900.0, failed=4)
    control = _arm("ca", 3, image="a") + _arm("cb", 3, image="b")
    out = H.judge(treated, control)
    assert (out["state"], out["strata_used"], out["failure_rise"], out["treated_waves"], out["control_waves"]) == ("OK", 1, 0.0, 5, 6)


def test_the_durations_and_the_failures_each_need_three_waves_but_count_separately():
    treated = [W("t0", seconds=None, failed=0), W("t1", seconds=None), W("t2", seconds=100.0)]
    out = H.judge(treated, _arm("c", 3))
    assert out["duration_ratio"] is None and out["failure_rise"] == 0.0 and out["state"] == "NOT_MEASURED"
    assert out["reasons"] == ["duration_not_measured"]
    treated = [W("t0", seconds=100.0), W("t1", seconds=100.0)]
    treated.append(W("t2", seconds=None))
    out = H.judge(treated, _arm("c", 3))
    assert out["duration_ratio"] is None, "only two timed waves in the arm"
    out = H.judge(_arm("t", 3), _arm("c", 3, seconds=None))
    assert out["duration_ratio"] is None and out["failure_rise"] == 0.0


# --- waves ----------------------------------------------------------------------------------------------------------------------------


def _session(conn, sid, *, state="closed", image="img", expected=3, started="2026-02-01T10:00:00+00:00", closed="2026-02-01T10:01:40+00:00",
             created="2026-02-01T09:00:00+00:00"):
    conn.execute("INSERT OR IGNORE INTO groups (id, label, role, sort) VALUES ('g', 'x', 'cloner', 1)")
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at, last_join_at,"
                 " started_at, closed_at, kind) VALUES (?, 'g', ?, '', ?, 1, ?, 'x', ?, 0, ?, ?, 'multicast')",
                 (sid, image, expected, state, created, started, closed))
    conn.commit()


def _member(conn, sid, mac, error=None):
    conn.execute("INSERT INTO session_members (session_id, mac, updated_at, error) VALUES (?, ?, 't', ?)", (sid, mac, error))
    conn.commit()


def test_a_wave_that_ended_is_read_with_its_seconds_its_members_and_its_failed_members(conn):
    _session(conn, "s1", expected=7)
    _member(conn, "s1", "m1")
    _member(conn, "s1", "m2", error="disk failed")
    _member(conn, "s1", "m3", error="bad")
    [w] = H.waves(conn, SINCE)
    assert (w.id, w.image, w.size, w.members, w.failed) == ("s1", "img", 7, 3, 2) and w.seconds == pytest.approx(100.0, abs=0.01)


def test_a_failed_wave_with_no_member_error_counts_all_its_members_as_failed(conn):
    _session(conn, "f1", state="failed")
    _member(conn, "f1", "m1")
    _member(conn, "f1", "m2")
    _session(conn, "f2", state="failed")
    _member(conn, "f2", "m1")
    _member(conn, "f2", "m2", error="x")
    _session(conn, "c1", state="closed")
    _member(conn, "c1", "m1")
    got = {w.id: w for w in H.waves(conn, SINCE)}
    assert (got["f1"].members, got["f1"].failed) == (2, 2)
    assert (got["f2"].members, got["f2"].failed) == (2, 1)
    assert (got["c1"].members, got["c1"].failed) == (1, 0)


def test_a_wave_without_a_start_or_a_close_has_no_duration_and_a_wave_without_members_has_none_to_fail(conn):
    _session(conn, "n1", started=None)
    _session(conn, "n2", closed=None, state="failed")
    got = {w.id: w for w in H.waves(conn, SINCE)}
    assert got["n1"].seconds is None and (got["n1"].members, got["n1"].failed) == (0, 0)
    assert got["n2"].seconds is None and (got["n2"].members, got["n2"].failed) == (0, 0)


def test_only_waves_that_ended_since_the_time_are_read(conn):
    _session(conn, "old", closed="2025-12-31T23:59:59+00:00")
    _session(conn, "new", closed="2026-01-01T00:00:00+00:00")
    _session(conn, "open", state="open", closed=None)
    _session(conn, "never_closed", state="failed", closed=None, created="2026-03-01T00:00:00+00:00")
    _session(conn, "never_closed_old", state="failed", closed=None, created="2025-01-01T00:00:00+00:00")
    assert sorted(w.id for w in H.waves(conn, SINCE)) == ["never_closed", "new"]


# --- check ----------------------------------------------------------------------------------------------------------------------------


def _enforce(conn, rule, round_id, at="2026-02-01T10:00:00+00:00"):
    memory.record(conn, mode="enforce", rule=rule, action="A", verdict="v", reason="r", round_id=round_id, at=at)


def test_the_treated_waves_are_those_where_the_rule_enforced_and_the_control_are_the_other_waves(conn):
    for i in range(3):
        _session(conn, f"t{i}", closed="2026-02-01T10:03:20+00:00")     # 200 seconds
        _enforce(conn, "K-X", f"t{i}")
    for i in range(3):
        _session(conn, f"c{i}")                                         # 100 seconds
    _enforce(conn, "K-OTHER", "c0")
    out = H.check(conn, "K-X", SINCE)
    assert (out["state"], out["reasons"], out["treated_waves"], out["control_waves"], out["strata_used"]) == ("HARM", ["slower"], 3, 3, 1)
    assert out["duration_ratio"] == pytest.approx(2.0, abs=0.001)


def test_a_round_id_that_is_not_a_wave_is_an_empty_treated_arm_and_not_measured(conn):
    for i in range(3):
        _session(conn, f"c{i}")
    _enforce(conn, "K-X", "room-round-9")
    out = H.check(conn, "K-X", SINCE)
    assert (out["state"], out["treated_waves"], out["control_waves"]) == ("NOT_MEASURED", 0, 3)


def test_an_enforcement_before_the_time_is_not_a_unit(conn):
    for i in range(3):
        _session(conn, f"t{i}")
        _enforce(conn, "K-X", f"t{i}", at="2025-06-01T00:00:00+00:00")
    assert H.check(conn, "K-X", SINCE)["treated_waves"] == 0


def test_a_check_that_fails_is_not_measured_with_a_reason_and_is_logged(conn, caplog, monkeypatch):
    monkeypatch.setattr(memory, "enforced_units", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db gone")))
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        out = H.check(conn, "K-X", SINCE)
    assert out == {"state": "NOT_MEASURED", "reasons": ["check_failed"], "duration_ratio": None, "failure_rise": None,
                   "treated_waves": 0, "control_waves": 0, "strata_used": 0}
    assert any("the harm check of K-X failed" in r.getMessage() for r in caplog.records)


def test_a_wave_is_a_frozen_record():
    wave = W("w")
    with pytest.raises(dataclasses.FrozenInstanceError):
        wave.failed = 9
    assert hash(wave) == hash(W("w"))


def test_a_control_arm_with_a_median_time_under_a_second_still_has_a_ratio():
    out = H.judge(_arm("t", 3, seconds=1.0), _arm("c", 3, seconds=0.5))
    assert out["duration_ratio"] == 2.0 and out["state"] == "HARM"


def test_an_arm_with_waves_but_no_members_has_no_failure_rate_and_is_not_a_division_by_zero():
    out = H.judge(_arm("t", 3, members=5, failed=0), _arm("c", 3, members=0, failed=0))
    assert out["failure_rise"] is None and out["duration_ratio"] == 1.0
    assert out["state"] == "NOT_MEASURED" and out["reasons"] == ["failures_not_measured"]
    out = H.judge(_arm("t", 3, members=0, failed=0), _arm("c", 3, members=5, failed=0))
    assert out["failure_rise"] is None and out["reasons"] == ["failures_not_measured"]
