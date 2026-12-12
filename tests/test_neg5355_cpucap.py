"""#5355 -- בקרה שלילית ל-`server/brain/cpucap.py` (K12, כוח העיבוד של השרת): חושי ה-cgroup וה-PSI מקבצים בתיקייה זמנית, הלמידה מ-`server_io`,
התקרה, כל ענפי `judge` עם המחרוזות והראיות המדויקות, המתג, חלון ההסרה של כפילויות, החיזוי, ו-`gate`/`summary` מול DB אמיתי. כל הערכים
הצפויים נכתבים כאן כמספרים וכמחרוזות, ולא נקראים מהמודול.
"""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.brain import cpucap as C
from server.brain import memory, veto

L = C.Learned


def learned(waves=5, skipped=0, per_wave=2.0, per_mbps=0.01, seconds=60.0):
    return L(waves, skipped, per_wave, per_mbps, seconds)


@pytest.fixture(autouse=True)
def sixteen_cpus(monkeypatch):
    monkeypatch.setattr(C.os, "sched_getaffinity", lambda pid: set(range(16)), raising=False)


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    C.forget()
    c = db.connect(tmp_path / "cpucap.db")
    yield c
    veto.forget()
    C.forget()


def _proc(root, *, psi=None, path="/system.slice/s.service", cpu_max=None, usage=None, cgroup_line=True):
    proc, cg = root / "proc", root / "cg"
    (proc / "pressure").mkdir(parents=True, exist_ok=True)
    (proc / "self").mkdir(exist_ok=True)
    if cgroup_line:
        (proc / "self" / "cgroup").write_text(f"0::{path}\n")
    if psi is not None:
        (proc / "pressure" / "cpu").write_text(f"some avg10={psi:.2f} avg60=0.00 avg300=0.00 total=1\nfull avg10=9.00 avg60=0 avg300=0 total=1\n")
    unit = cg / path.lstrip("/")
    unit.mkdir(parents=True, exist_ok=True)
    if cpu_max is not None:
        (unit / "cpu.max").write_text(cpu_max)
    if usage is not None:
        (unit / "cpu.stat").write_text(f"user_usec 1\nusage_usec {usage}\nsystem_usec 2\n")
    return proc, cg


def _wave(conn, ref, started, *, unit_cpu=4.0, mbps=800, seconds=120.0, ended=True, extra=None):
    server = {"unit_cpu": unit_cpu, "nic_tx_mbps": mbps}
    server.update(extra or {})
    result = {"server": server, "seconds": seconds}
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, ended_at, result_json) VALUES ('wave', ?, ?, '{}', ?, ?)",
                 (ref, started, "2026-01-01T00:10:00+00:00" if ended else None, json.dumps(result)))
    conn.commit()


def test_the_names_and_the_estimates():
    assert (C.SETTING, C.RULE, C.ACTION) == ("brain_cpu_gate", "K12", "CPU_GATE")
    assert (C.OPEN, C.WAIT, C.UNDECIDED, C.NOT_RUN) == ("OPEN", "WAIT", "UNDECIDED", "OFF")
    assert (C.HEADROOM, C.PSI_BUSY, C.MIN_WAVES, C.LEARN_WAVES, C.DEDUPE_S) == (0.75, 0.20, 3, 20, 30.0)
    assert C.LABEL_HE == "המוח: שער מעבד לפני פתיחת גל"
    assert C.SHADOW_HE == "צל: ההחלטה נרשמה בלבד, הקוד הקיים פתח את הסבב"
    assert C.HELD_HE == "הוחזק בפועל: brain_cpu_gate דלוק"


# --- the senses ---------------------------------------------------------------------------------------------------------------------


def test_the_cgroup_of_the_process_is_the_v2_line_and_nothing_else(tmp_path):
    proc, cg = _proc(tmp_path)
    assert C._own_cgroup(proc, cg) == cg / "system.slice/s.service"
    (proc / "self" / "cgroup").write_text("12:cpu:/old\n0::relative\n1::/v1ish\n0::/ok/path\n")
    assert C._own_cgroup(proc, cg) == cg / "ok/path"
    (proc / "self" / "cgroup").write_text("12:cpu:/old\n0::relative\n")
    assert C._own_cgroup(proc, cg) is None
    assert C._own_cgroup(tmp_path / "nowhere", cg) is None


def test_the_unit_usage_is_the_usage_usec_line_when_it_is_a_number(tmp_path):
    proc, cg = _proc(tmp_path, usage=123456)
    assert C.unit_usage_usec(proc, cg) == 123456
    unit = cg / "system.slice/s.service"
    (unit / "cpu.stat").write_text("usage_usec x1\n")
    assert C.unit_usage_usec(proc, cg) is None
    (unit / "cpu.stat").write_text("usage_usec 0\n")
    assert C.unit_usage_usec(proc, cg) == 0
    (unit / "cpu.stat").write_text("user_usec 5\n")
    assert C.unit_usage_usec(proc, cg) is None
    (unit / "cpu.stat").unlink()
    assert C.unit_usage_usec(proc, cg) is None
    assert C.unit_usage_usec(tmp_path / "none", cg) is None


def test_the_cores_are_the_affinity_unless_the_service_quota_is_lower(tmp_path):
    proc, cg = _proc(tmp_path)
    assert C.cores(proc, cg, lambda: 8) == (8.0, "affinity")
    proc, cg = _proc(tmp_path, cpu_max="200000 100000\n")
    assert C.cores(proc, cg, lambda: 8) == (2.0, "cpu.max")
    proc, cg = _proc(tmp_path, cpu_max="1600000 100000\n")
    assert C.cores(proc, cg, lambda: 8) == (8.0, "affinity"), "a quota above the affinity does not raise it"
    proc, cg = _proc(tmp_path, cpu_max="800000 100000\n")
    assert C.cores(proc, cg, lambda: 8) == (8.0, "affinity"), "equal is not lower"
    assert C.cores(proc, cg, lambda: None) == (8.0, "cpu.max"), "no affinity: the quota stands"
    assert C.cores(proc, cg, lambda: 0) == (8.0, "cpu.max")


@pytest.mark.parametrize("raw", ["max 100000\n", "200000\n", "200000 0\n", "0 100000\n", "-5 100000\n", "a b\n", "1 2 3\n", ""])
def test_a_quota_that_is_not_two_positive_numbers_is_ignored(tmp_path, raw):
    proc, cg = _proc(tmp_path, cpu_max=raw)
    assert C.cores(proc, cg, lambda: 4) == (4.0, "affinity")


def test_nothing_read_is_none_and_never_zero(tmp_path):
    proc, cg = _proc(tmp_path, cgroup_line=False)
    assert C.cores(proc, cg, lambda: None) == (None, "לא נקרא")
    for bad in (0, -1, True, False, "8", 2.5):
        assert C.cores(proc, cg, lambda bad=bad: bad) == (None, "לא נקרא")
    assert C.cores(proc, cg, lambda: 1) == (1.0, "affinity")


def test_the_affinity_falls_back_to_the_cpu_count_when_the_call_is_missing(monkeypatch):
    monkeypatch.setattr(C.os, "sched_getaffinity", lambda pid: set(range(5)), raising=False)
    assert C._affinity() == 5
    monkeypatch.delattr(C.os, "sched_getaffinity")
    monkeypatch.setattr(C.os, "cpu_count", lambda: 3)
    assert C._affinity() == 3

    def broken(pid):
        raise OSError("no")
    monkeypatch.setattr(C.os, "sched_getaffinity", broken, raising=False)
    assert C._affinity() == 3


@pytest.mark.parametrize("line,out", [("some avg10=5.00 avg60=1 avg300=1 total=1", 0.05), ("some avg10=100.00 avg60=1", 1.0), ("some avg10=250.00", 1.0),
                                      ("some avg10=-5.00", 0.0), ("some avg10=0.00", 0.0), ("some avg10=20.00", 0.2), ("some avg10=x", None),
                                      ("full avg10=50.00", None), ("some avg60=5.00", None), ("some", None), ("", None)])
def test_the_pressure_is_the_some_avg10_as_a_fraction_between_zero_and_one(tmp_path, line, out):
    proc = tmp_path / "proc"
    (proc / "pressure").mkdir(parents=True)
    (proc / "pressure" / "cpu").write_text(line + "\n")
    assert C.psi_avg10(proc) == out


def test_an_unreadable_pressure_file_is_none_and_the_some_line_may_come_second(tmp_path):
    assert C.psi_avg10(tmp_path / "nope") is None
    proc = tmp_path / "proc"
    (proc / "pressure").mkdir(parents=True)
    (proc / "pressure" / "cpu").write_text("full avg10=9.00\nsome avg10=7.00\n")
    assert C.psi_avg10(proc) == 0.07


# --- the learning ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value,positive,out", [(0, False, 0.0), (0, True, None), (3, True, 3.0), (2.5, False, 2.5), (-1, False, None), (True, False, None),
                                                (False, False, None), ("3", False, None), (None, False, None), (1e-9, True, 1e-9)])
def test_a_number_is_a_non_negative_int_or_float_and_a_boolean_is_not_one(value, positive, out):
    assert C._num(value, positive=positive) == out


def test_the_cores_of_a_wave_are_the_unit_cgroup_or_the_sum_of_all_three_parts():
    assert C.wave_cores({"server": {"unit_cpu": 3.5, "server_cpu": 1, "children_cpu": 1, "chunkcast_cpu": 1}}) == 3.5
    assert C.wave_cores({"server": {"unit_cpu": 0}}) == 0.0
    assert C.wave_cores({"server": {"server_cpu": 1, "children_cpu": 2, "chunkcast_cpu": 0.5}}) == 3.5
    assert C.wave_cores({"server": {"server_cpu": 1, "children_cpu": 2}}) is None, "a missing part is not zero"
    assert C.wave_cores({"server": {"unit_cpu": -1, "server_cpu": 1, "children_cpu": 2, "chunkcast_cpu": 1}}) == 4.0
    assert C.wave_cores({"server": "x"}) is None and C.wave_cores({}) is None


def test_the_learning_is_the_median_over_waves_with_both_cores_and_rate(conn):
    _wave(conn, "w1", "2026-01-01T00:01:00+00:00", unit_cpu=2.0, mbps=400, seconds=100.0)
    _wave(conn, "w2", "2026-01-01T00:02:00+00:00", unit_cpu=4.0, mbps=800, seconds=200.0)
    _wave(conn, "w3", "2026-01-01T00:03:00+00:00", unit_cpu=6.0, mbps=300, seconds=300.0)
    got = C.learn(conn)
    assert (got.waves, got.skipped) == (3, 0)
    assert got.per_wave == 4.0 and got.seconds == 200.0
    assert got.per_mbps == pytest.approx(0.005, abs=1e-9), "the median of 0.005, 0.005 and 0.02"


def test_a_wave_without_cores_or_without_a_rate_is_skipped_and_counted_never_a_zero(conn):
    _wave(conn, "w1", "2026-01-01T00:01:00+00:00")
    _wave(conn, "w2", "2026-01-01T00:02:00+00:00", unit_cpu=None, mbps=800)
    _wave(conn, "w3", "2026-01-01T00:03:00+00:00", mbps=0)
    _wave(conn, "w4", "2026-01-01T00:04:00+00:00", mbps=None)
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, result_json) VALUES ('wave', 'bad', '2026-01-01T00:05:00+00:00', '{}', 'not json')")
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, result_json) VALUES ('wave', 'lst', '2026-01-01T00:06:00+00:00', '{}', '[1]')")
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, result_json) VALUES ('wave', 'nul', '2026-01-01T00:07:00+00:00', '{}', NULL)")
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, result_json) VALUES ('other', 'o', '2026-01-01T00:08:00+00:00', '{}', '{}')")
    conn.commit()
    got = C.learn(conn)
    assert (got.waves, got.skipped) == (1, 5)
    assert got.per_wave == 4.0 and got.per_mbps == pytest.approx(0.005)


def test_a_wave_with_no_positive_duration_still_counts_but_adds_no_duration(conn):
    _wave(conn, "w1", "2026-01-01T00:01:00+00:00", seconds=0)
    _wave(conn, "w2", "2026-01-01T00:02:00+00:00", seconds=60.0)
    got = C.learn(conn)
    assert (got.waves, got.seconds) == (2, 60.0)
    assert C.learn(db.connect(conn.execute("PRAGMA database_list").fetchone()[2])).waves == 2


def test_only_the_newest_limit_waves_count_and_a_skipped_row_does_not_use_one_up(conn):
    for i in range(6):
        _wave(conn, f"w{i}", f"2026-01-01T00:0{i}:00+00:00", unit_cpu=float(i + 1), mbps=100)
    _wave(conn, "skip", "2026-01-01T00:09:00+00:00", unit_cpu=None)
    got = C.learn(conn, limit=3)
    assert got == L(3, 1, 5.0, pytest.approx(0.05), 120.0), "the newest three measured waves are cores 6, 5 and 4"
    assert C.learn(conn, 2).waves == 2 and C.learn(conn, 100).waves == 6
    assert C.learn(conn).waves == 6


def test_nothing_learned_is_none_everywhere_and_a_failed_read_is_logged(conn, caplog):
    assert C.learn(conn) == L(0, 0, None, None, None)

    class Broken:
        def execute(self, *a, **k):
            raise RuntimeError("db gone")
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert C.learn(Broken()) == L(0, 0, None, None, None)
    assert any("K12 could not read the waves' CPU" in r.getMessage() for r in caplog.records)


def test_the_rows_read_are_at_most_three_times_the_limit(conn):
    for i in range(7):
        _wave(conn, f"s{i}", f"2026-01-01T00:0{i}:00+00:00", unit_cpu=None)
    _wave(conn, "old", "2025-12-31T00:00:00+00:00")
    assert C.learn(conn, limit=2) == L(0, 6, None, None, None), "six rows read, all skipped: the older good wave is out of reach"


# --- the ceiling --------------------------------------------------------------------------------------------------------------------


def test_the_ceiling_is_the_cores_times_the_headroom_over_the_cores_of_a_wave_rounded_down():
    assert C.ceiling(16.0, learned(per_wave=2.0)) == 6
    assert C.ceiling(16.0, learned(per_wave=2.9)) == 4
    assert C.ceiling(16.0, learned(per_wave=12.0)) == 1
    assert C.ceiling(16.0, learned(per_wave=12.1)) == 0
    assert C.ceiling(4.0, learned(per_wave=1.0, waves=3)) == 3


def test_no_ceiling_without_cores_a_per_wave_number_enough_waves_or_a_positive_cost():
    assert C.ceiling(None, learned()) is None
    assert C.ceiling(16.0, learned(per_wave=None)) is None
    assert C.ceiling(16.0, learned(waves=2)) is None
    assert C.ceiling(16.0, learned(waves=3)) == 6
    assert C.ceiling(16.0, learned(per_wave=0.0)) is None
    assert C.ceiling(16.0, learned(per_wave=-1.0)) is None


# --- the decision ----------------------------------------------------------------------------------------------------------------------


def _judge(**over):
    args = {"n_cores": 16.0, "source": "affinity", "learned": learned(), "psi": 0.05, "live": 0}
    args.update(over)
    return C.judge(**args)


def test_an_empty_server_with_room_is_open_and_says_the_ceiling_and_the_evidence_in_order():
    assert _judge() == (
        "OPEN", "השרת מחזיק עד ~6 גלים במקביל, ורצים 0",
        ["cores=16 (affinity)", "live=0", "psi_cpu_avg10=0.05", "learned=5/3 skipped=0", "per_wave_cores=2.00", "per_mbps_cores=0.0100", "ceiling=6",
         "headroom=0.75 (ניחוש)", "psi_busy=0.2 (ניחוש)"])


def test_the_evidence_shows_what_was_not_measured_in_words_and_not_as_a_number():
    verdict, reason, ev = _judge(learned=learned(per_mbps=None))
    assert verdict == "OPEN" and ev[5] == "per_mbps_cores=לא נמדד"
    verdict, reason, ev = _judge(n_cores=None)
    assert (verdict, reason) == ("UNDECIDED", "מספר הליבות של השרת לא נקרא")
    assert ev == ["cores=לא נקרא (affinity)", "live=0", "psi_cpu_avg10=0.05", "learned=5/3 skipped=0"]
    verdict, reason, ev = _judge(psi=None)
    assert (verdict, reason) == ("UNDECIDED", "לחץ המעבד (PSI) לא נקרא")
    assert ev == ["cores=16 (affinity)", "live=0", "psi_cpu_avg10=לא נקרא", "learned=5/3 skipped=0"]
    assert _judge(n_cores=2.5, source="cpu.max")[2][0] == "cores=2.5 (cpu.max)"


def test_too_few_measured_waves_is_undecided_with_the_count_and_how_many_were_skipped():
    verdict, reason, ev = _judge(learned=learned(waves=2, skipped=0))
    assert (verdict, reason) == ("UNDECIDED", "עוד לא נלמד כמה מעבד גל עולה: 2 גלים נמדדו, ונדרשים 3")
    assert ev[3] == "learned=2/3 skipped=0"
    verdict, reason, ev = _judge(learned=learned(waves=1, skipped=4))
    assert reason == "עוד לא נלמד כמה מעבד גל עולה: 1 גלים נמדדו, 4 דולגו (מעבד או קצב לא נקראו), ונדרשים 3"
    assert ev[3] == "learned=1/3 skipped=4"
    assert _judge(learned=learned(waves=5, per_wave=None))[0] == "UNDECIDED"
    assert _judge(learned=learned(waves=3))[0] == "OPEN"


def test_pressure_at_the_limit_is_a_wait_and_just_under_it_is_not():
    verdict, reason, _ = _judge(psi=0.20)
    assert (verdict, reason) == ("WAIT", "המעבד כבר במחסור: PSI 20% מעל 20%")
    assert _judge(psi=0.19)[0] == "OPEN"
    assert _judge(psi=1.0)[1] == "המעבד כבר במחסור: PSI 100% מעל 20%"
    assert _judge(psi=0.25, live=0)[0] == "WAIT", "a busy processor holds even the first wave"
    verdict, reason, _ = _judge(psi=0.30, eta_s=45.4)
    assert reason == "המעבד כבר במחסור: PSI 30% מעל 20%; חיזוי: ~45 ש' עד שגל מסתיים"


def test_a_server_at_its_ceiling_makes_the_next_wave_wait_and_one_below_it_does_not():
    assert _judge(live=5)[0] == "OPEN"
    verdict, reason, ev = _judge(live=6)
    assert verdict == "WAIT"
    assert reason == "השרת מחזיק עד ~6 גלים במקביל (16 ליבות, גל עולה ~2.00), ורצים 6"
    assert ev[6] == "ceiling=6"
    assert _judge(live=6, eta_s=89.6)[1].endswith("ורצים 6; חיזוי: ~90 ש' עד שגל מסתיים")
    assert _judge(live=9)[0] == "WAIT"
    assert _judge(live=5)[1] == "השרת מחזיק עד ~6 גלים במקביל, ורצים 5"


def test_the_first_wave_opens_even_when_one_wave_costs_more_than_the_ceiling_but_the_second_waits():
    heavy = learned(per_wave=20.0)
    verdict, reason, ev = _judge(learned=heavy, live=0)
    assert verdict == "OPEN" and ev[6] == "ceiling=0"
    assert reason == "גל אחד עולה ~20.00 ליבות, יותר ממה שהתקרה מרשה (16 x 0.75), אבל אין גל שרץ, ולכן אין ממה להמתין"
    assert _judge(learned=heavy, live=1)[0] == "WAIT"
    assert _judge(learned=learned(per_wave=12.0), live=0)[1] == "השרת מחזיק עד ~1 גלים במקביל, ורצים 0"


def test_a_wave_that_costs_no_cores_has_no_ceiling_and_the_decision_says_so_by_raising():
    zero = learned(per_wave=0.0)
    with pytest.raises(TypeError, match="'>' not supported between instances of 'int' and 'NoneType'"):
        _judge(learned=zero, live=1)
    with pytest.raises(TypeError, match="'<' not supported between instances of 'NoneType' and 'int'"):
        _judge(learned=zero, live=0)
    assert _judge(learned=zero, psi=0.5)[0] == "WAIT", "pressure is judged before the ceiling"


def test_the_gate_object_words_the_refusal_and_is_a_frozen_record():
    gate = C.Gate("WAIT", "r", True, 3.0)
    assert gate.he == "השרת עמוס, הסבב לא נפתח: r" and (gate.hold, gate.eta_s) == (True, 3.0)
    assert (C.Gate("OPEN", "x").hold, C.Gate("OPEN", "x").eta_s) == (False, None)
    with pytest.raises(Exception) as err:
        gate.hold = False
    assert type(err.value).__name__ == "FrozenInstanceError"


# --- the switch, the window, the history ---------------------------------------------------------------------------------------------


def test_only_the_word_true_turns_the_switch_on(conn):
    assert C.gate_on(conn) is False
    for value, on in (("true", True), ("True", False), ("1", False), ("", False), ("false", False), ("yes", False)):
        db.set_setting(conn, C.SETTING, value)
        assert C.gate_on(conn) is on


def test_a_switch_that_cannot_be_read_is_off_and_logged(caplog):
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert C.gate_on(None) is False
    assert any("brain_cpu_gate unreadable, off" in r.getMessage() for r in caplog.records)


def test_the_same_decision_is_recorded_once_in_thirty_seconds_and_a_different_one_at_once():
    C.forget()
    assert C._fresh(("p", "OPEN", "r"), 100.0) is True
    assert C._fresh(("p", "OPEN", "r"), 129.9) is False
    assert C._fresh(("p", "OPEN", "other"), 129.9) is True
    assert C._fresh(("p", "OPEN", "r"), 130.0) is True, "thirty seconds exactly is outside the window"
    assert C._fresh(("p2", "OPEN", "r"), 130.0) is True
    C.forget()
    assert C._fresh(("p", "OPEN", "r"), 131.0) is True


def test_old_entries_leave_the_window_register_when_a_new_one_is_recorded():
    C.forget()
    C._fresh(("a",), 0.0)
    C._fresh(("b",), 10.0)
    C._fresh(("c",), 40.0)
    assert set(C._last) == {("c",)}, "the entry of 40 seconds ago and the one of exactly 30 seconds ago both left"
    C._fresh(("d",), 60.0)
    assert set(C._last) == {("c",), ("d",)}, "twenty seconds is still inside the window"
    C._fresh(("e",), 100.0)
    assert set(C._last) == {("e",)}


def test_the_eta_is_the_median_duration_less_the_time_since_the_live_wave_began(conn, monkeypatch):
    monkeypatch.setattr(C.time, "time", lambda: 1_767_225_600.0 + 30)           # 2026-01-01T00:00:00Z + 30 s
    _wave(conn, "live", "2026-01-01T00:00:00+00:00", ended=False)
    assert C.eta_from_history(conn, learned(seconds=100.0)) == 70.0
    assert C.eta_from_history(conn, learned(seconds=None)) is None
    monkeypatch.setattr(C.time, "time", lambda: 1_767_225_600.0 + 150)
    assert C.eta_from_history(conn, learned(seconds=100.0)) == 0.0, "late, not negative"
    monkeypatch.setattr(C.time, "time", lambda: 1_767_225_600.0 + 300)
    assert C.eta_from_history(conn, learned(seconds=100.0)) == 0.0, "exactly three times the median is still a live wave"
    monkeypatch.setattr(C.time, "time", lambda: 1_767_225_600.0 + 301)
    assert C.eta_from_history(conn, learned(seconds=100.0)) is None, "a row that never closed is not a live wave"


def test_no_open_wave_or_a_broken_read_is_no_eta(conn):
    assert C.eta_from_history(conn, learned(seconds=100.0)) is None
    _wave(conn, "done", "2026-01-01T00:00:00+00:00", ended=True)
    assert C.eta_from_history(conn, learned(seconds=100.0)) is None

    class Broken:
        def execute(self, *a, **k):
            raise RuntimeError("x")
    assert C.eta_from_history(Broken(), learned(seconds=100.0)) is None


def test_the_newest_open_wave_is_the_one_that_counts(conn, monkeypatch):
    monkeypatch.setattr(C.time, "time", lambda: 1_767_225_600.0 + 100)
    _wave(conn, "older", "2026-01-01T00:00:00+00:00", ended=False)
    _wave(conn, "newer", "2026-01-01T00:01:00+00:00", ended=False)
    assert C.eta_from_history(conn, learned(seconds=100.0)) == pytest.approx(60.0, abs=0.01)


# --- the gate ------------------------------------------------------------------------------------------------------------------------


def _ready(conn, tmp_path, psi=5.0):
    for i in range(3):
        _wave(conn, f"w{i}", f"2026-01-01T00:0{i}:00+00:00", unit_cpu=2.0, mbps=400, seconds=60.0)
    return _proc(tmp_path, psi=psi)


def _rows(conn):
    return list(reversed(memory.decisions(conn, rule="K12", limit=50)))


def test_a_decision_is_recorded_in_shadow_with_the_evidence_and_the_point(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path)
    got = C.gate(conn, point="open_round", live=0, round_id="r1", proc=proc, cgroup=cg, mono=lambda: 1000.0)
    assert (got.verdict, got.hold, got.eta_s) == ("OPEN", False, None)
    assert got.reason == "השרת מחזיק עד ~6 גלים במקביל, ורצים 0"
    [row] = _rows(conn)
    assert (row["mode"], row["rule"], row["action"], row["verdict"], row["point"], row["round_id"]) == ("shadow", "K12", "CPU_GATE", "OPEN", "open_round", "r1")
    assert row["outcome"] == "צל: ההחלטה נרשמה בלבד, הקוד הקיים פתח את הסבב"
    assert row["evidence"][0] == "cores=16 (affinity)" and row["evidence"][3] == "learned=3/3 skipped=0"
    assert row["predicted"] is None and row["unit"] is None


def test_the_same_decision_inside_the_window_is_not_recorded_again(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path)
    for t in (1000.0, 1010.0, 1029.0):
        C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, mono=lambda t=t: t)
    assert len(_rows(conn)) == 1
    C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, mono=lambda: 1031.0)
    C.gate(conn, point="attach_wave", live=0, proc=proc, cgroup=cg, mono=lambda: 1031.0)
    assert [r["point"] for r in _rows(conn)] == ["open_round", "open_round", "attach_wave"]


def test_a_wait_carries_the_prediction_in_seconds_and_holds_only_when_the_switch_is_on(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path, psi=50.0)
    got = C.gate(conn, point="open_round", live=1, proc=proc, cgroup=cg, eta=lambda: 42.5, mono=lambda: 1.0)
    assert (got.verdict, got.hold, got.eta_s) == ("WAIT", False, 42.5)
    [row] = _rows(conn)
    assert (row["predicted"], row["unit"]) == (42.5, "s") and row["outcome"] == "צל: ההחלטה נרשמה בלבד, הקוד הקיים פתח את הסבב"
    db.set_setting(conn, C.SETTING, "true")
    got = C.gate(conn, point="open_round", live=1, proc=proc, cgroup=cg, eta=lambda: 42.5, mono=lambda: 2.0)
    assert got.hold is True and got.he.startswith("השרת עמוס, הסבב לא נפתח: ")
    assert _rows(conn)[0]["outcome"] == "צל: ההחלטה נרשמה בלבד, הקוד הקיים פתח את הסבב"
    assert len(_rows(conn)) == 1, "the same decision inside the window: the held row is not added"
    got = C.gate(conn, point="attach_wave", live=1, proc=proc, cgroup=cg, eta=lambda: 42.5, mono=lambda: 3.0)
    assert got.hold is True
    assert _rows(conn)[-1]["outcome"] == "הוחזק בפועל: brain_cpu_gate דלוק"


def test_an_open_decision_never_holds_even_with_the_switch_on_and_has_no_prediction(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path)
    db.set_setting(conn, C.SETTING, "true")
    got = C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, eta=lambda: 5.0, mono=lambda: 1.0)
    assert (got.verdict, got.hold, got.eta_s) == ("OPEN", False, 5.0)
    assert _rows(conn)[0]["predicted"] is None


def test_an_undecided_decision_never_holds(conn, tmp_path):
    proc, cg = _proc(tmp_path, psi=0.05)
    db.set_setting(conn, C.SETTING, "true")
    got = C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, mono=lambda: 1.0)
    assert (got.verdict, got.hold) == ("UNDECIDED", False)
    assert got.reason.startswith("עוד לא נלמד כמה מעבד גל עולה: 0 גלים נמדדו")


def test_the_eta_comes_from_the_history_only_when_a_wave_is_live_and_no_caller_gave_one(conn, tmp_path, monkeypatch):
    proc, cg = _ready(conn, tmp_path, psi=50.0)
    _wave(conn, "live", "2026-01-01T00:00:00+00:00", ended=False)
    monkeypatch.setattr(C.time, "time", lambda: 1_767_225_600.0 + 20)
    got = C.gate(conn, point="open_round", live=1, proc=proc, cgroup=cg, mono=lambda: 1.0)
    assert got.eta_s == pytest.approx(40.0)
    assert C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, mono=lambda: 2.0).eta_s is None
    assert C.gate(conn, point="open_round", live=1, proc=proc, cgroup=cg, eta=lambda: None, mono=lambda: 3.0).eta_s is None
    assert C.gate(conn, point="open_round", live=1, proc=proc, cgroup=cg, eta=lambda: "soon", mono=lambda: 4.0).eta_s is None


def test_with_the_brain_off_nothing_is_read_or_recorded(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path)
    db.set_setting(conn, veto.SETTING, "off")
    got = C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, mono=lambda: 1.0)
    assert (got.verdict, got.reason, got.hold) == ("OFF", "המוח כבוי", False)
    assert _rows(conn) == []


def test_a_failure_inside_is_logged_and_the_decision_is_undecided_and_never_raised(conn, tmp_path, caplog, monkeypatch):
    proc, cg = _ready(conn, tmp_path)
    monkeypatch.setattr(C, "cores", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        got = C.gate(conn, point="attach_wave", live=0, proc=proc, cgroup=cg)
    assert (got.verdict, got.reason, got.hold) == ("UNDECIDED", "ההכרעה נכשלה", False)
    assert any("brain: K12 at attach_wave failed" in r.getMessage() for r in caplog.records)


def test_a_recorded_decision_is_logged_at_info_with_the_point_and_the_reason(conn, tmp_path, caplog):
    proc, cg = _ready(conn, tmp_path)
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, mono=lambda: 1.0)
    assert any(r.getMessage() == "brain K12 open_round OPEN: השרת מחזיק עד ~6 גלים במקביל, ורצים 0" for r in caplog.records)


# --- the health line -----------------------------------------------------------------------------------------------------------------


def test_the_summary_says_unknown_when_the_cores_are_not_read(conn, tmp_path, monkeypatch):
    monkeypatch.delattr(C.os, "sched_getaffinity")
    monkeypatch.setattr(C.os, "cpu_count", lambda: None)
    proc, cg = _proc(tmp_path, cgroup_line=False)
    assert C.summary(conn, proc, cg) == ("unknown", "מספר הליבות של השרת לא נקרא")


def test_not_learned_yet_is_information_and_names_where_the_cores_came_from(conn, tmp_path):
    proc, cg = _proc(tmp_path)
    state, text = C.summary(conn, proc, cg)
    assert state == "info"
    assert text == "עדיין לא נלמד כמה גלים השרת מחזיק במקביל (0 גלים נמדדו, נדרשים 3); 16 ליבות לפי הליבות הזמינות לתהליך"
    proc, cg = _proc(tmp_path / "q", cpu_max="400000 100000\n")
    assert C.summary(conn, proc, cg)[1].endswith("4 ליבות לפי מכסת המעבד של השירות")


def test_a_wave_that_costs_more_than_the_ceiling_is_a_warning(conn, tmp_path):
    for i in range(3):
        _wave(conn, f"w{i}", f"2026-01-01T00:0{i}:00+00:00", unit_cpu=20.0, mbps=400)
    proc, cg = _proc(tmp_path)
    assert C.summary(conn, proc, cg) == ("warn", "גל אחד עולה ~20.00 ליבות, ולשרת 16 ליבות: אפילו גל אחד חורג מהתקרה (0.75) — נלמד מ-3 גלים")


def test_a_server_that_learned_says_how_many_waves_it_holds_and_the_cost_per_hundred_megabits(conn, tmp_path):
    for i in range(3):
        _wave(conn, f"w{i}", f"2026-01-01T00:0{i}:00+00:00", unit_cpu=2.0, mbps=400)
    proc, cg = _proc(tmp_path)
    assert C.summary(conn, proc, cg) == (
        "ok", "השרת מחזיק עד ~6 גלים במקביל (נלמד מ-3 גלים): 16 ליבות, גל עולה ~2.00, ~0.5 ליבות לכל 100 Mb/s")


def test_a_failure_in_the_summary_is_unknown_and_logged(caplog, tmp_path, conn, monkeypatch):
    proc, cg = _proc(tmp_path)
    monkeypatch.setattr(C, "cores", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        state, text = C.summary(conn, proc, cg)
    assert (state, text) == ("unknown", "כוח העיבוד לא נקרא")
    assert any("K12 summary failed" in r.getMessage() for r in caplog.records)


# --- added after the first measurement: what a mutation of a bound or a default still got through ---------------------------------------


def test_the_affinity_asked_for_is_the_calling_process_zero_and_not_another_pid(monkeypatch):
    asked = []
    monkeypatch.setattr(C.os, "sched_getaffinity", lambda pid: asked.append(pid) or set(range(5)), raising=False)
    assert C._affinity() == 5
    assert asked == [0]


def test_a_quota_over_a_period_of_one_and_a_quota_of_one_are_both_valid_numbers(tmp_path):
    proc, cg = _proc(tmp_path, cpu_max="2 1\n")
    assert C.cores(proc, cg, lambda: 8) == (2.0, "cpu.max")
    proc, cg = _proc(tmp_path / "b", cpu_max="1 2\n")
    assert C.cores(proc, cg, lambda: 8) == (0.5, "cpu.max")


def test_a_pressure_value_with_a_second_equals_sign_is_not_a_number(tmp_path):
    proc = tmp_path / "proc"
    (proc / "pressure").mkdir(parents=True)
    (proc / "pressure" / "cpu").write_text("some avg10=5=6 avg60=1\n")
    assert C.psi_avg10(proc) is None


def test_the_gate_with_no_live_count_means_no_wave_is_running(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path)
    got = C.gate(conn, point="open_round", proc=proc, cgroup=cg, mono=lambda: 1.0)
    assert (got.verdict, got.reason) == ("OPEN", "השרת מחזיק עד ~6 גלים במקביל, ורצים 0")
    assert _rows(conn)[0]["evidence"][1] == "live=0"


def test_the_unit_of_the_prediction_is_seconds_only_for_a_wait_that_has_one(conn, tmp_path):
    proc, cg = _ready(conn, tmp_path)
    C.gate(conn, point="open_round", live=0, proc=proc, cgroup=cg, eta=lambda: 7.0, mono=lambda: 1.0)
    row = _rows(conn)[0]
    assert (row["verdict"], row["predicted"], row["unit"]) == ("OPEN", None, None)
    proc, cg = _proc(tmp_path / "busy", psi=50.0)
    C.gate(conn, point="attach_wave", live=0, proc=proc, cgroup=cg, mono=lambda: 2.0)
    row = _rows(conn)[-1]
    assert (row["verdict"], row["predicted"], row["unit"]) == ("WAIT", None, None)


def test_a_server_that_holds_exactly_one_wave_is_ok_and_not_a_warning(conn, tmp_path):
    for i in range(3):
        _wave(conn, f"w{i}", f"2026-01-01T00:0{i}:00+00:00", unit_cpu=12.0, mbps=24)
    proc, cg = _proc(tmp_path)
    assert C.summary(conn, proc, cg) == (
        "ok", "השרת מחזיק עד ~1 גלים במקביל (נלמד מ-3 גלים): 16 ליבות, גל עולה ~12.00, ~50.0 ליבות לכל 100 Mb/s")
