"""#5356 -- בקרה שלילית ל-`server/brain/learnset.py` (#3655, K-LEARN) ול-`server/brain/waitceil.py` (#3658, K-WAIT). ההחלטות הטהורות נבדקות כאן עם
המחרוזות והראיות המדויקות, וה-`_decide`/`_note` מול חיבור SQLite אמיתי, כולל התקרות של הרשמים שמנקים את עצמם. הטסטים הקיימים
(`test_brain_learnset_3655`, `test_wait_ceilings_3658`) מחזיקים את החוזה מול הסוכן ומול `tuning.py`."""

from __future__ import annotations

import pytest

from server import db
from server.brain import learnset as L
from server.brain import memory
from server.brain import waitceil as W


@pytest.fixture()
def conn(tmp_path):
    L.forget()
    W.forget()
    c = db.connect(tmp_path / "learn.db")
    yield c
    L.forget()
    W.forget()


def rows(conn, rule):
    return list(reversed(memory.decisions(conn, rule=rule, limit=2000)))


# --- learnset: the floor --------------------------------------------------------------------------------------------------------------------

FLOOR = {"key": "writecheck_min_mbps", "current": 50, "speeds": [100, 120, 140], "serials": 3, "streams": [200_000_000, 300_000_000],
         "rejected": 0, "maximum": 600, "margin": 0.8, "min_samples": 3, "min_serials": 2}


def test_a_floor_with_enough_evidence_is_raised_by_the_lowest_of_the_bounds_and_says_everything():
    call = L.judge_floor(**FLOOR)
    assert (call.verdict, call.value, call.target) == ("RAISE", 60, "writecheck_min_mbps")
    assert call.reason == "חציון הדיסקים בחדר: 120 MB/s, האיטי: 100 MB/s (3 דיסקים), הזרם בשרת: 200 MB/s"
    assert call.evidence == ("key=writecheck_min_mbps", "current=50MB/s", "measurements=3", "disks=3", "median=120", "slowest=100",
                             "stream=200MB/s", "floor_of_median=0.5", "margin=0.8", "max_step=1.5", "maximum=600")


def test_a_raise_is_never_more_than_one_and_a_half_times_the_current_value():
    call = L.judge_floor(**{**FLOOR, "speeds": [200, 240, 280]})
    assert (call.verdict, call.value) == ("RAISE", 75)
    assert "median=240" in call.evidence and "slowest=200" in call.evidence


def test_the_slowest_disk_with_the_margin_and_the_stream_can_each_be_the_bound():
    assert L.judge_floor(**{**FLOOR, "speeds": [70, 200, 300]}).value == 56, "slowest 70 x 0.8"
    assert L.judge_floor(**{**FLOOR, "streams": [57_000_000]}).value == 57, "the stream"
    assert L.judge_floor(**{**FLOOR, "maximum": 55}).value == 55, "the ceiling"


def test_rejected_measurements_are_named_and_a_target_that_is_not_higher_changes_nothing():
    call = L.judge_floor(**{**FLOOR, "current": 60, "rejected": 2})
    assert call.verdict == "UNCHANGED" and call.value is None
    assert call.reason.endswith("הזרם בשרת: 200 MB/s, 2 מדידות נדחו")


@pytest.mark.parametrize("override", [{"speeds": [100, 120]}, {"serials": 1}])
def test_too_few_measurements_or_disks_change_nothing_and_say_how_many(override):
    call = L.judge_floor(**{**FLOOR, **override})
    assert call.verdict == "UNCHANGED"
    assert call.reason == f"אין מספיק מדידות: {len(override.get('speeds', FLOOR['speeds']))} מ-{override.get('serials', FLOOR['serials'])} דיסקים"
    assert call.evidence == ("key=writecheck_min_mbps", "current=50MB/s", f"measurements={len(override.get('speeds', FLOOR['speeds']))}",
                             f"disks={override.get('serials', FLOOR['serials'])}")


@pytest.mark.parametrize("streams", [[], [200_000_000, None], [None, 200_000_000], [200_000_000, True], ["200"]])
def test_a_stream_that_was_not_measured_in_every_wave_is_not_a_basis_for_raising(streams):
    call = L.judge_floor(**{**FLOOR, "streams": streams})
    assert (call.verdict, call.reason) == ("UNCHANGED", "קצב הזרם לא נמדד בכל השיכפולים")


# --- learnset: the start rate ---------------------------------------------------------------------------------------------------------------

START = {"key": "learned_start_mbps", "current": 50_000_000, "proven": [60_000_000, 80_000_000], "waves": 2, "worst_loss": 0.001,
         "loss_limit": 0.01, "step": 1_000_000}


def test_a_start_rate_every_wave_held_is_raised_to_the_lowest_with_the_numbers_in_megabits():
    call = L.judge_start(**START)
    assert (call.verdict, call.value, call.target) == ("RAISE", 60_000_000, "learned_start_mbps")
    assert call.reason == "הזרם עמד ב-60 Mb/s ב-2 שיכפולים, אבדן עד 0.10%"
    assert call.evidence == ("key=learned_start_mbps", "current=50Mb/s", "waves=2", "proven_min=60Mb/s", "worst_loss=0.1000%", "loss_limit=0.01",
                             "max_step=1.5")


def test_a_start_rate_is_bounded_by_the_step_and_rounded_down_to_the_unit():
    call = L.judge_start(**{**START, "proven": [200_000_000, 300_000_000], "step": 10_000_000})
    assert call.value == 70_000_000 and call.reason == "הזרם עמד ב-70 Mb/s ב-2 שיכפולים, אבדן עד 0.10%"


def test_a_start_rate_that_is_not_higher_than_today_is_unchanged_with_the_same_numbers():
    call = L.judge_start(**{**START, "current": 70_000_000})
    assert call.verdict == "UNCHANGED" and call.value is None
    assert call.reason == "הזרם עמד ב-60 Mb/s ב-2 שיכפולים, אבדן עד 0.10%" and "proven_min=60Mb/s" in call.evidence


@pytest.mark.parametrize("loss,why", [(None, "אבדן לא נמדד"), (0.05, "אבדן 5.00% בשיכפול אחד לפחות"), (0.0101, "אבדן 1.01% בשיכפול אחד לפחות")])
def test_a_loss_that_is_unknown_or_above_the_limit_stops_learning_and_says_which(loss, why):
    call = L.judge_start(**{**START, "worst_loss": loss})
    assert (call.verdict, call.reason) == ("UNCHANGED", why)
    assert call.evidence == ("key=learned_start_mbps", "current=50Mb/s", "waves=2", "loss_limit=0.01")


def test_a_loss_exactly_at_the_limit_is_still_learned_from():
    assert L.judge_start(**{**START, "worst_loss": 0.01}).verdict == "RAISE"


@pytest.mark.parametrize("override", [{"waves": 0}, {"proven": [60_000_000, None]}, {"proven": [None, 60_000_000]}])
def test_a_wave_with_no_measured_rate_stops_learning(override):
    call = L.judge_start(**{**START, **override})
    assert (call.verdict, call.reason) == ("UNCHANGED", "קצב הזרם לא נמדד בכל השיכפולים")
    assert call.evidence[:2] == ("key=learned_start_mbps", "current=50Mb/s")


# --- learnset: recording --------------------------------------------------------------------------------------------------------------------


def test_the_run_is_done_at_exactly_the_required_waves_and_short_below_it():
    done = L.judge_run(2, 2, round_id="learning_run#1")
    assert (done.verdict, done.target, done.reason) == ("RUN_DONE", "learning_run#1", "2 מתוך 2 גלים עם ראיה: הסבב למד")
    short = L.judge_run(1, 2, round_id="learning_run#1")
    assert short.verdict == "RUN_SHORT" and short.reason == "לא נלמד: 1 מתוך 2. לא משנים כלום" and short.evidence == ("waves=1/2",)


def test_a_decision_without_a_connection_is_returned_as_made():
    call = L.decide_run(None, 2, 2, run_id=7, round_id="r1")
    assert call.verdict == "RUN_DONE" and call.target == "learning_run#7" and call.row is None


def test_a_decision_with_a_connection_is_recorded_before_it_is_returned_and_settled_after(conn):
    call = L.decide_floor(conn, round_id="r1", **FLOOR)
    assert call.verdict == "RAISE" and isinstance(call.row, int)
    [row] = rows(conn, "K-LEARN")
    assert (row["verdict"], row["entity_key"], row["round_id"], row["mode"]) == ("RAISE", "writecheck_min_mbps", "r1", "shadow")
    assert row["outcome"] in (None, "")
    L.settled(conn, call, "נכתב ל-learning_changes#4")
    assert rows(conn, "K-LEARN")[0]["outcome"] == "נכתב ל-learning_changes#4"


def test_settling_needs_both_a_connection_and_a_recorded_learn_call(conn):
    L.settled(None, None, "x")
    L.settled(conn, None, "x")
    L.settled(None, L.LearnCall("K-LEARN", "S37", "LEARN_SETTING", "RAISE", "k", "w", (), value=1, row=3), "x")
    L.settled(conn, L.LearnCall("K-LEARN", "S37", "LEARN_SETTING", "RAISE", "k", "w", (), value=1, row=None), "x")
    assert rows(conn, "K-LEARN") == []


def _boom():
    raise RuntimeError("no evidence")


def test_a_rule_that_fails_is_one_undecided_row_per_key_and_never_a_change(conn):
    assert L._decide(conn, "k1", "r1", _boom) is None
    assert L._decide(conn, "k1", "r1", _boom) is None
    [row] = rows(conn, "K-LEARN")
    assert (row["verdict"], row["entity_key"]) == ("UNDECIDED", "k1")
    assert row["reason"] == "המוח לא הצליח להחליט (RuntimeError: no evidence): לא משנים את ההגדרה"
    assert L._decide(conn, "k2", "r1", _boom) is None
    assert [r["entity_key"] for r in rows(conn, "K-LEARN")] == ["k1", "k2"]


def test_a_failing_rule_without_a_connection_is_still_none_and_raises_nothing():
    assert L._decide(None, "k1", "r1", _boom) is None
    assert L._decide(None, "k1", "r1", _boom) is None


def test_the_failed_keys_register_is_cleared_after_sixty_four_so_that_a_standing_failure_is_said_again(conn):
    assert L.FAILED_KEYS == 64
    for i in range(64):
        L._decide(conn, f"k{i}", "r", _boom)
    assert len(rows(conn, "K-LEARN")) == 64
    L._decide(conn, "k0", "r", _boom)
    assert len(rows(conn, "K-LEARN")) == 64, "k0 is still remembered: the register is exactly full, not over"
    L._decide(conn, "k64", "r", _boom)
    assert len(rows(conn, "K-LEARN")) == 65
    L._decide(conn, "k1", "r", _boom)
    assert [r["entity_key"] for r in rows(conn, "K-LEARN")].count("k1") == 2, "the 65th key cleared the register"


# --- waitceil -------------------------------------------------------------------------------------------------------------------------------


def test_only_a_real_role_gets_the_table_and_every_machine_gets_all_of_it():
    assert W.judge(None) is None and W.judge("") is None and W.judge(7) is None
    got = W.judge("classroom")
    assert got == {f: c.value for f, c in W.CEILINGS.items()} and len(got) == 17
    assert got["stream_start_s"] == 600 and got["readback_s"] == 7200 and got["direct_silent_s"] == 60


def test_a_ceiling_note_is_kept_once_per_machine_and_says_each_input(conn):
    assert W.decide(conn, "aa:00:00:00:00:01", "classroom") == W.judge("classroom")
    W.decide(conn, "aa:00:00:00:00:01", "classroom")
    [row] = rows(conn, "K-WAIT")
    assert (row["verdict"], row["action"], row["entity_key"], row["mode"]) == ("SET", "WAIT_CEILINGS", "aa:00:00:00:00:01", "shadow")
    assert row["reason"] == "aa:00:00:00:00:01: תקרות ההמתנה של הסוכן: כמה זמן בלי התקדמות לפני ש'פג הזמן' מכשיל, בשמו"
    assert row["evidence"][0] == "stream_start_s=600" and row["evidence"][-4].startswith("input:drawer_net_wait_seconds=")
    assert [e.split("=")[0] for e in row["evidence"][-4:]] == [
        "input:drawer_net_wait_seconds", "input:drawer_disk_wait_seconds", "input:gui_idle_poweroff_seconds", "input:gui_end_poweroff_seconds"]


def test_a_set_row_has_no_outcome_text_and_an_undecided_row_says_nothing_was_done(conn):
    W._note(conn, "aa:00:00:00:00:01", W.judge("classroom"), "r")
    W._note(conn, "aa:00:00:00:00:02", None, "failed")
    got = {r["entity_key"]: r for r in rows(conn, "K-WAIT")}
    assert got["aa:00:00:00:00:02"]["verdict"] == "UNDECIDED" and got["aa:00:00:00:00:02"]["outcome"] == "לא בוצע דבר"
    assert got["aa:00:00:00:00:02"]["evidence"] == []
    assert got["aa:00:00:00:00:01"]["outcome"] != "לא בוצע דבר"


def test_a_machine_that_failed_is_said_once_and_a_changed_input_is_said_again(conn):
    W.decide(conn, "m1", "")
    W.decide(conn, "m1", "")
    assert rows(conn, "K-WAIT") == [] and W.decide(conn, "m1", 5) is None, "a bad role is not recorded by decide"
    W._note(conn, "m1", None, "x")
    W._note(conn, "m1", None, "x")
    assert len(rows(conn, "K-WAIT")) == 1
    W._note(conn, "m2", W.judge("c"), "r")
    db.set_setting(conn, "drawer_net_wait_seconds", "200")
    W._note(conn, "m2", W.judge("c"), "r")
    ev = [r["evidence"] for r in rows(conn, "K-WAIT") if r["entity_key"] == "m2"]
    assert len(ev) == 2 and "input:drawer_net_wait_seconds=200" in ev[1] and "input:drawer_net_wait_seconds=200" not in ev[0]


def test_a_read_only_hello_records_nothing(conn):
    assert W.decide(conn, "m1", "classroom", record=False) == W.judge("classroom") and rows(conn, "K-WAIT") == []


def test_the_failed_machines_register_holds_exactly_1024_and_is_cleared_by_the_next_new_one(conn):
    assert W.MAX_KEPT == 1024
    for i in range(1024):
        W._note(conn, f"f{i}", None, "x")
    W._note(conn, "f0", None, "x")
    count = lambda: len([r for r in rows(conn, "K-WAIT") if r["entity_key"] == "f0"])
    assert count() == 1, "full but not over: f0 is remembered"
    W._note(conn, "f1024", None, "x")
    W._note(conn, "f0", None, "x")
    assert count() == 2, "the 1025th machine cleared the register"


def test_the_machines_register_drops_the_oldest_when_a_new_machine_would_exceed_1024(conn):
    ceilings = W.judge("classroom")
    for i in range(1024):
        W._note(conn, f"s{i}", ceilings, "r")
    W._note(conn, "s1", ceilings, "r")
    assert len([r for r in rows(conn, "K-WAIT") if r["entity_key"] == "s1"]) == 1, "full: a known machine is still remembered"
    W._note(conn, "s1024", ceilings, "r")
    W._note(conn, "s0", ceilings, "r")
    W._note(conn, "s2", ceilings, "r")
    got = [r["entity_key"] for r in rows(conn, "K-WAIT")]
    assert got.count("s0") == 2, "the oldest was dropped for the 1025th and is said again"
    assert got.count("s2") == 1, "s0 coming back dropped only the next oldest, s1"
