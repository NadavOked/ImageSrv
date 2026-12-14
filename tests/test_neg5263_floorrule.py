"""#5263 -- בקרה שלילית ל-`server/brain/floorrule.py` (K-FLOOR, S34): פענוח ההגדרה על כל הקצוות, הציפייה של HDD (חצי החציון של עשרת הגלים
האחרונים), כל ענפי `judge_floor` עם הראיות המדויקות, ורישום ההחלטה ב-`decide_disk` -- כולל כשל הכלל. הערכים הצפויים נכתבים כאן כמספרים
וכמחרוזות ואינם נקראים מהמודול.
"""

from __future__ import annotations

import dataclasses
import logging

import pytest

from server import db
from server.brain import floorrule as F
from server.brain import memory, silence, veto


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    F.forget()
    silence.forget()
    c = db.connect(tmp_path / "floor.db")
    yield c
    veto.forget()
    F.forget()
    silence.forget()


def _decisions(conn, key):
    return list(reversed(memory.decisions(conn, kind="disk", key=key, rule="K-FLOOR", limit=20)))


def _never():
    raise AssertionError("the wave history was read when it was not needed")


def test_the_names_and_the_numbers():
    assert (F.RULE, F.POINT, F.ACTION) == ("K-FLOOR", "S34", "WRITE_FLOOR")
    assert (F.FROM_SETTING, F.LEARNED, F.ESTIMATE, F.REFUSED) == ("FROM_SETTING", "LEARNED", "ESTIMATE", "REFUSED")
    assert (F.DEFAULT, F.MINIMUM, F.MAXIMUM, F.INITIAL_MBPS, F.EXPECT_MARGIN, F.WINDOW, F.FAILED_KEYS) == (50, 10, 500, 20, 0.5, 10, 256)


# --- parse ------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("raw,out", [(10, 10), (500, 500), (9, None), (501, None), (0, None), (-50, None), (50, 50), ("10", 10), ("500", 500), ("50", 50),
                                     ("9", None), ("501", None), ("040", None), ("0", None), ("", None), ("5000", None), ("1000", None),
                                     ("12a", None), (" 50", None), ("50 ", None), ("-50", None), ("٥٠", None), ("5.0", None),
                                     (True, None), (False, None), (50.0, None), (None, None), ([50], None)])
def test_a_setting_is_a_whole_number_from_ten_to_five_hundred_and_nothing_else(raw, out):
    assert F.parse(raw) == out


@pytest.mark.parametrize("raw,out", [(None, (50, False)), (75, (75, False)), ("75", (75, False)), (10, (10, False)), (500, (500, False)),
                                     ("abc", (50, True)), (0, (50, True)), (501, (50, True)), ("", (50, True)), (True, (50, True)), ("050", (50, True))])
def test_a_missing_setting_is_the_default_and_a_damaged_one_is_the_default_and_says_so(raw, out):
    assert F.setting_floor(raw) == out


# --- expect -----------------------------------------------------------------------------------------------------------------------


def test_the_expectation_is_half_the_median_speed_in_megabytes_a_second():
    assert F.expect([(100_000_000, 1)]) == 50
    assert F.expect([(100_000_000, 1), (200_000_000, 1), (300_000_000, 1)]) == 100
    assert F.expect([(100_000_000, 1), (200_000_000, 1)]) == 75
    assert F.expect([(150_000_000, 1)]) == 75 and F.expect([(100_000_001, 1)]) == 50


def test_the_expectation_is_never_below_one_and_a_row_without_bytes_or_seconds_is_not_a_wave():
    assert F.expect([(1_000, 1000)]) == 1
    assert F.expect([]) is None
    assert F.expect([(0, 5), (5, 0), (-1, 5), (5, -1), (None, 5), (5, None), ("5", 5), (5, "5")]) is None
    assert F.expect([(0, 5), (100_000_000, 1)]) == 50, "a bad row does not count as a zero speed"
    assert F.expect([(100_000_000.0, 1.0)]) == 50


def test_only_the_ten_newest_waves_count_and_the_newest_come_first():
    newest_slow = [(10_000_000, 1)] * 10 + [(1_000_000_000, 1)] * 10
    assert F.expect(newest_slow) == 5
    newest_fast = [(1_000_000_000, 1)] * 10 + [(10_000_000, 1)] * 10
    assert F.expect(newest_fast) == 500
    assert F.expect([(100_000_000, 1)] * 9 + [(300_000_000, 1)] * 5) == 50, "the 10th row is the first of the fast ones: 9 slow and 1 fast"
    assert F.expect(iter([(100_000_000, 1)])) == 50, "rows may be any iterable"


def test_rows_with_a_bad_speed_do_not_use_up_the_window():
    rows = [(0, 1)] * 5 + [(100_000_000, 1)] * 10 + [(1_000_000_000, 1)] * 5
    assert F.expect(rows) == 50


# --- judge_floor ------------------------------------------------------------------------------------------------------------------


def test_a_source_is_never_refused_and_gets_the_setting_without_reading_the_waves():
    call = F.judge_floor("75", rotational=1, role="source", support=False, rates=_never, serial="SN1")
    assert (call.rule, call.point, call.action, call.verdict, call.target, call.mbps) == ("K-FLOOR", "S34", "WRITE_FLOOR", "FROM_SETTING", "SN1", 75)
    assert call.reason == "מקור אינו נפסל: 75MB/s"
    assert call.evidence == ("role=source", "rotational=1", "setting=75")


def test_a_solid_disk_gets_the_setting_and_a_missing_one_is_the_default():
    call = F.judge_floor(None, rotational=0, role="target", support=False, rates=_never, where="sda")
    assert (call.verdict, call.target, call.mbps) == ("FROM_SETTING", "sda", 50)
    assert call.reason == "דיסק מוצק: הרצפה של כל דיסק: 50MB/s"
    assert call.evidence == ("role=target", "rotational=0", "setting=unset")


def test_a_damaged_setting_is_the_default_and_the_evidence_says_so():
    call = F.judge_floor("0", rotational=0, role="target", support=True, rates=_never)
    assert call.mbps == 50 and call.target == ""
    assert call.evidence == ("role=target", "rotational=0", "setting=0", "setting_damaged -> default 50")


def test_the_serial_names_the_target_and_where_is_the_fallback():
    assert F.judge_floor(50, rotational=0, role="target", support=True, rates=_never, serial="S", where="w").target == "S"
    assert F.judge_floor(50, rotational=0, role="target", support=True, rates=_never, serial="", where="w").target == "w"


def test_a_hard_disk_target_with_the_switch_off_is_refused_before_a_write_and_says_no_floor():
    call = F.judge_floor(60, rotational=1, role="target", support=False, rates=_never, serial="SN2")
    assert (call.verdict, call.mbps) == ("REFUSED", None)
    assert call.reason == "HDD כיעד, ותמיכה ב-HDD כבויה בהגדרות: נדחה לפני כתיבה"
    assert call.evidence == ("role=target", "rotational=1", "setting=60", "hdd_support=off")


def test_a_hard_disk_with_no_measured_wave_gets_the_opening_estimate():
    call = F.judge_floor(60, rotational=1, role="target", support=True, rates=list, serial="SN3")
    assert (call.verdict, call.mbps) == ("ESTIMATE", 20)
    assert call.reason == "HDD בלי גל שנמדד: הערכת הפתיחה 20MB/s (הערכה, לא מדידה)"
    assert call.evidence == ("role=target", "rotational=1", "setting=60", "hdd_support=on")


def test_a_hard_disk_with_waves_gets_half_the_median_of_its_own():
    call = F.judge_floor(60, rotational=1, role="target", support=True, rates=lambda: [(160_000_000, 1)], serial="SN4")
    assert (call.verdict, call.mbps) == ("LEARNED", 80)
    assert call.reason == "HDD: חצי מחציון הגלים שלו, 80MB/s"
    assert call.evidence == ("role=target", "rotational=1", "setting=60", "hdd_support=on", "margin=0.5", "window=10")
    assert F.judge_floor(60, rotational=2, role="target", support=True, rates=lambda: [(160_000_000, 1)]).verdict == "LEARNED", "any non-zero rotational"


def test_the_call_is_a_frozen_record():
    call = F.judge_floor(60, rotational=0, role="target", support=True, rates=_never)
    with pytest.raises(dataclasses.FrozenInstanceError):
        call.mbps = 1


# --- decide_disk ------------------------------------------------------------------------------------------------------------------


def test_a_decision_is_recorded_for_the_disk_and_closed_with_what_the_executor_got(conn):
    call = F.decide_disk(conn, 60, rotational=1, role="target", support=True, rates=lambda: [(160_000_000, 1)], serial="SN4")
    assert (call.verdict, call.mbps) == ("LEARNED", 80)
    [d] = _decisions(conn, "SN4")
    assert (d["mode"], d["rule"], d["action"], d["point"], d["verdict"]) == ("shadow", "K-FLOOR", "WRITE_FLOOR", "S34", "LEARNED")
    assert (d["entity_kind"], d["entity_key"]) == ("disk", "SN4") and d["evidence"][0] == "role=target" and d["evidence"][-1] == "window=10"
    assert d["outcome"] == "הרצפה 80MB/s נמסרה למבצע"


def test_a_refusal_is_closed_as_returned_to_the_executor(conn):
    call = F.decide_disk(conn, 60, rotational=1, role="target", support=False, rates=_never, serial="SN5")
    assert call.verdict == "REFUSED" and call.mbps is None
    [d] = _decisions(conn, "SN5")
    assert d["verdict"] == "REFUSED" and d["outcome"] == "הדיסק נדחה: הסירוב הוחזר למבצע"


def test_the_decision_is_made_even_when_nothing_is_recorded(conn):
    db.set_setting(conn, veto.SETTING, "off")
    call = F.decide_disk(conn, None, rotational=0, role="target", support=True, rates=_never, serial="SN6")
    assert (call.verdict, call.mbps) == ("FROM_SETTING", 50) and _decisions(conn, "SN6") == []
    assert F.decide_disk(None, 70, rotational=0, role="target", support=True, rates=_never, serial="SN6").mbps == 70


def test_a_rule_that_fails_is_logged_and_gives_no_decision_and_one_undecided_row_per_disk(conn, caplog):
    def broken():
        raise RuntimeError("rates are gone")
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert F.decide_disk(conn, 60, rotational=1, role="target", support=True, rates=broken, serial="SN7") is None
        assert F.decide_disk(conn, 60, rotational=1, role="target", support=True, rates=broken, serial="SN7") is None
    assert [r.getMessage() for r in caplog.records].count("brain: K-FLOOR of SN7 failed") == 2
    [d] = _decisions(conn, "SN7")
    assert d["verdict"] == "UNDECIDED"
    assert d["reason"] == "המוח לא הצליח להחליט (RuntimeError: rates are gone): הרצפה 50MB/s, כמו לדיסק מוצק"
    assert (d["point"], d["action"], d["entity_kind"]) == ("S34", "WRITE_FLOOR", "disk")
    assert F.decide_disk(conn, 60, rotational=1, role="target", support=True, rates=broken, where="sdb") is None
    assert len(_decisions(conn, "sdb")) == 1, "another disk is another row"
    F.forget()
    F.decide_disk(conn, 60, rotational=1, role="target", support=True, rates=broken, serial="SN7")
    assert len(_decisions(conn, "SN7")) == 2, "after a forget the process asks again"


def test_a_failure_without_a_connection_returns_none_and_writes_nothing(caplog):
    def broken():
        raise RuntimeError("x")
    assert F.decide_disk(None, 60, rotational=1, role="target", support=True, rates=broken, serial="S") is None


def test_the_register_of_failures_is_cleared_when_it_reaches_its_ceiling(conn):
    def broken():
        raise RuntimeError("x")
    for n in range(256):
        F.decide_disk(None, 60, rotational=1, role="target", support=True, rates=broken, serial=f"S{n}")
    assert len(F._failed) == 256
    F.decide_disk(None, 60, rotational=1, role="target", support=True, rates=broken, serial="one-more")
    assert F._failed == {"one-more"}
    F.decide_disk(conn, 60, rotational=1, role="target", support=True, rates=broken, serial="S0")
    assert len(_decisions(conn, "S0")) == 1, "S0 was forgotten by the clearing, so it is fresh again"
