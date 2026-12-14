"""#5357 -- בקרה שלילית ל-`server/brain/repairrule.py` (#3659, K-REPAIR): ניתוב ההשלמה אחרי המעבר הראשון (S10), מכסת הסבבים (S11), הדיסק האיטי (S12)
והתשובה למשכפל (S14). ההחלטות הטהורות נבדקות עם המחרוזות והראיות המדויקות, והרישום מול SQLite אמיתי. הטסט הקיים (`test_brain_repair_3659`)
מחזיק את החוזה מול `repair.plan` ו-`chunksend`."""

from __future__ import annotations

import logging
from types import SimpleNamespace as NS

import pytest

from server import db
from server.brain import memory, silence
from server.brain import repairrule as R


def plan(*, multicast=(), fetch=None, failed=None, receive=(), slow=(), done=False):
    return NS(multicast=list(multicast), fetch=dict(fetch or {}), failed=dict(failed or {}), receive=list(receive), slow=list(slow), done=done)


@pytest.fixture()
def conn(tmp_path):
    R.forget()
    silence.forget()
    c = db.connect(tmp_path / "repair.db")
    yield c
    R.forget()
    silence.forget()


def rows(conn):
    return list(reversed(memory.decisions(conn, rule="K-REPAIR", limit=2000)))


# --- the numbers ---------------------------------------------------------------------------------------------------------------------------


def test_the_constants_are_the_decided_ones():
    assert (R.MULTICAST_MIN, R.MULTICAST_ROUNDS, R.MAX_ROUNDS, R.NEVER, R.ANSWERED_KEYS) == (2, 1, 5, 1 << 62, 512)
    assert (R.RULE, R.ACTION, R.POINT, R.ANSWER_ACTION, R.ANSWER_POINT) == ("K-REPAIR", "REPAIR_PLAN", "S10/S11/S12", "REPAIR_ANSWER", "S14")
    assert R.EXHAUSTED_PREFIX == "לא הצליח לקבל את כל הנתונים אחרי"


def test_a_direct_round_repeats_from_the_source_for_one_machine_and_a_library_one_needs_two():
    assert R.threshold() == 2 and R.threshold(False) == 2 and R.threshold(True) == 1


@pytest.mark.parametrize("cut,done,want", [(2, 0, 2), (2, 1, 1 << 62), (2, 2, 1 << 62), (3, 0, 3), (3, 1, 1 << 62), (1, 0, 1), (1, 1, 1), (1, 9, 1)])
def test_after_one_multicast_repair_round_every_missing_chunk_goes_to_http_except_in_a_direct_round(cut, done, want):
    assert R.for_round(cut, done) == want


@pytest.mark.parametrize("done,gone", [(0, False), (4, False), (5, True), (6, True)])
def test_the_cap_is_reached_at_exactly_five_rounds(done, gone):
    assert R.exhausted(done) is gone


def test_the_operator_text_of_an_exhausted_disk_says_the_cap_and_the_missing_parts():
    assert R.exhausted_text(7) == "לא הצליח לקבל את כל הנתונים אחרי 5 ניסיונות השלמה (7 חלקים עדיין חסרים)"


# --- S12: the slow disk ---------------------------------------------------------------------------------------------------------------------


def test_a_disk_that_took_less_than_the_floor_of_what_was_asked_is_slow_and_the_text_says_how_much():
    assert R.slow_reason(400, 400, 104.0, 60) == (
        "הדיסק פיגר בשידור הראשון: כתב בכ-52MB/s (400 מתוך 800 החלקים שהגיעו לא נכתבו כי הוא פיגר) — מתחת למהירות המינימלית לכונן (60MB/s)."
        " הוא אינו נכשל: החלקים החסרים משלימים לו מהמגירה השכנה או מהשרת")


def test_a_disk_exactly_at_the_floor_is_not_slow_and_one_below_is():
    assert R.slow_reason(1, 1, 100.0, 50) is None
    assert R.slow_reason(1, 1, 100.0, 51).startswith("הדיסק פיגר בשידור הראשון: כתב בכ-50MB/s (1 מתוך 2 החלקים")


def test_a_disk_that_took_nothing_wrote_zero_and_a_disk_that_skipped_nothing_is_never_slow():
    assert "כתב בכ-0MB/s (5 מתוך 5 החלקים" in R.slow_reason(0, 5, 100.0, 50)
    assert R.slow_reason(10, 0, 100.0, 50) is None


@pytest.mark.parametrize("args", [(10, None, 100.0, 50), (10, 5, None, 50), (10, 5, 0, 50), (10, 5, 100.0, None), (10, 5, 100.0, 0), (-1, 5, 100.0, 50)])
def test_without_the_evidence_there_is_no_slow_verdict(args):
    assert R.slow_reason(*args) is None


# --- S10/S11/S12: the plan -----------------------------------------------------------------------------------------------------------------


def test_a_plan_with_work_says_how_much_goes_to_whom_and_the_evidence_is_exact():
    call = R.judge_plan(plan=plan(multicast=[(0, 9), (20, 24)], fetch={"bb": [(1, 3)], "aa": [(0, 0), (5, 8)]}, receive=["m1", "m2", "m3"], slow=["x"]),
                        repairs_done=0, direct=False, machines=4, round_id="r1", part=3)
    assert (call.rule, call.point, call.action, call.verdict, call.target) == ("K-REPAIR", "S10/S11/S12", "REPAIR_PLAN", "PLAN", "r1")
    assert call.reason == "מחיצה 3, סבב 1: 15 חתיכות במולטיקאסט (חסרות ל-2 מחשבים ומעלה) ל-3 מחשבים, ו-2 מחשבים מורידים ב-HTTP"
    assert call.evidence == ("part=3", "round=1", "multicast_min=2", "max_rounds=5", "direct=0", "machines=4", "multicast_chunks=15", "receive=3",
                             "fetch={'aa': 5, 'bb': 3}", "failed=0", "capped=0", "slow=1")


def test_after_the_multicast_round_the_threshold_is_never_and_the_round_number_moves():
    call = R.judge_plan(plan=plan(fetch={"aa": [(0, 4)]}), repairs_done=1, direct=False, machines=2, round_id="r", part=0)
    assert call.verdict == "PLAN" and call.reason.startswith("מחיצה 0, סבב 2: 0 חתיכות במולטיקאסט (חסרות ל-2 מחשבים ומעלה) ל-0 מחשבים, ו-1 מחשבים")
    assert call.evidence[1:3] == ("round=2", "multicast_min=never")


def test_a_direct_round_has_threshold_one_and_stays_on_multicast():
    call = R.judge_plan(plan=plan(multicast=[(0, 0)], receive=["m"]), repairs_done=3, direct=True, machines=1, round_id="r", part=1)
    assert "חסרות ל-1 מחשבים ומעלה" in call.reason and call.evidence[2] == "multicast_min=1" and call.evidence[4] == "direct=1"


def test_a_plan_without_a_part_or_a_round_is_part_zero_of_no_round():
    call = R.judge_plan(plan=plan(done=True), repairs_done=0, direct=False, machines=1)
    assert (call.verdict, call.target, call.reason) == ("DONE", "", "מחיצה 0: אין מה לשדר ואין מה להוריד") and call.evidence[0] == "part=0"


def test_nothing_to_send_and_nothing_to_download_is_done():
    call = R.judge_plan(plan=plan(done=True), repairs_done=2, direct=False, machines=3, round_id="r", part=4)
    assert (call.verdict, call.reason) == ("DONE", "מחיצה 4: אין מה לשדר ואין מה להוריד")


def test_a_disk_that_failed_because_of_the_cap_makes_the_plan_exhausted_and_another_reason_does_not():
    cap = R.exhausted_text(3)
    call = R.judge_plan(plan=plan(failed={"a": cap, "b": cap, "c": "HDD refused"}, done=True), repairs_done=5, direct=False, machines=3,
                        round_id="r", part=2)
    assert (call.verdict, call.reason) == ("EXHAUSTED", "מחיצה 2: 2 דיסקים נכשלו אחרי 5 סבבי השלמה")
    assert call.evidence[-3:] == ("failed=3", "capped=2", "slow=0")
    other = R.judge_plan(plan=plan(failed={"c": "HDD refused"}, done=True), repairs_done=1, direct=False, machines=1, round_id="r", part=2)
    assert other.verdict == "DONE" and other.evidence[-3:] == ("failed=1", "capped=0", "slow=0")


def test_the_record_of_a_plan_is_one_settled_row_and_a_failure_to_judge_is_only_a_log(conn, caplog):
    R.record_plan(conn, plan(multicast=[(0, 1)], receive=["m1", "m2"]), repairs_done=0, direct=False, machines=2, round_id="r1", part=3)
    [row] = rows(conn)
    assert (row["verdict"], row["action"], row["entity_key"], row["round_id"], row["mode"]) == ("PLAN", "REPAIR_PLAN", "r1", "r1", "shadow")
    assert row["outcome"] == "התוכנית נמסרה לביצוע"
    R.record_plan(None, plan(), repairs_done=0, direct=False, machines=1, round_id="r", part=0)
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        R.record_plan(conn, object(), repairs_done=0, direct=False, machines=1, round_id="r2", part=7)
    assert len(rows(conn)) == 1
    assert any(r.getMessage() == "brain: K-REPAIR of r2 part 7 was not recorded" for r in caplog.records)


# --- S14: the answer to a cloner ------------------------------------------------------------------------------------------------------------


def answer(**kw):
    base = {"part_done": False, "late_ranges": None, "no_lacks": False, "has_mark": False, "ended_now": False, "planned": True, "in_receive": False,
            "fetch": None, "rnd": 2, "wave_round": 3, "mac": "aa", "round_id": "r1"}
    return R.judge_answer(**{**base, **kw})


def test_a_closed_part_says_done_to_a_whole_machine_and_fetch_to_one_that_lacks():
    done = answer(part_done=True, no_lacks=True)
    assert (done.verdict, done.target, done.reason, done.pass_, done.ranges) == ("ANSWER_DONE", "aa", "המחיצה נסגרה והמחשב שלם", 0, ())
    assert (done.whole, done.others) == (False, False)
    assert done.evidence == ("part_done=1", "rnd=2", "wave_round=3", "lacks=0", "planned=1")
    fetch = answer(part_done=True, late_ranges=[[0, 4], (9, 9)])
    assert (fetch.verdict, fetch.reason, fetch.pass_, fetch.ranges) == ("ANSWER_FETCH", "המחיצה נסגרה בלעדיו: מוריד את מה שחסר לו בעצמו", 3, ((0, 4), (9, 9)))
    assert (fetch.whole, fetch.others) == (False, False)
    assert fetch.evidence == ("part_done=1", "rnd=2", "wave_round=3", "lacks=1", "planned=1")
    assert answer(part_done=True).ranges == ()


def test_a_machine_in_the_plan_listens_and_one_with_ranges_fetches_them_and_receive_wins():
    receive = answer(in_receive=True)
    assert (receive.verdict, receive.reason, receive.pass_, receive.ranges) == ("ANSWER_RECEIVE", "מאזין למעבר 3", 3, ())
    assert (receive.whole, receive.others) == (False, False)
    assert (answer(in_receive=True, has_mark=True, no_lacks=True, ended_now=True).whole, answer(in_receive=True, has_mark=True, ended_now=True).others) == (False, False), \
        "a marker only matters to a wait"
    both = answer(in_receive=True, fetch=[[1, 2]])
    assert both.verdict == "ANSWER_RECEIVE"
    fetch = answer(fetch=[[1, 2], (5, 5)])
    assert (fetch.verdict, fetch.reason, fetch.pass_, fetch.ranges) == ("ANSWER_FETCH", "מוריד בעצמו בסבב 3", 3, ((1, 2), (5, 5)))
    assert (fetch.whole, fetch.others) == (False, False)
    assert answer(fetch=[]).verdict == "ANSWER_FETCH", "an empty list is a plan to fetch nothing, not no plan"


def test_without_a_plan_yet_or_a_place_in_it_the_answer_is_wait_and_says_who_waits_for_whom():
    unplanned = answer(planned=False, in_receive=True, fetch=[[1, 2]])
    assert (unplanned.verdict, unplanned.reason, unplanned.whole, unplanned.others) == ("ANSWER_WAIT", "ממתינים", False, False)
    assert unplanned.evidence[-1] == "planned=0"
    assert answer().verdict == "ANSWER_WAIT"
    whole = answer(has_mark=True, no_lacks=True)
    assert (whole.whole, whole.others) == (True, False) and whole.evidence[3] == "lacks=0"
    others = answer(has_mark=True, ended_now=True)
    assert (others.whole, others.others) == (False, True) and others.evidence[3] == "lacks=1"
    assert (answer(no_lacks=True, ended_now=True).whole, answer(no_lacks=True, ended_now=True).others) == (False, False), "no mark: no message"
    both = answer(has_mark=True, no_lacks=True, ended_now=True)
    assert (both.whole, both.others) == (True, True)


# --- S14: recording --------------------------------------------------------------------------------------------------------------------------


def test_a_decision_without_a_connection_is_returned_and_a_wait_is_never_recorded(conn):
    assert R.decide_answer(None, part_done=True, late_ranges=None, no_lacks=True, has_mark=False, ended_now=False, planned=True, in_receive=False, fetch=None, rnd=1, wave_round=1).verdict == "ANSWER_DONE"
    waiting = R.decide_answer(conn, part_done=False, late_ranges=None, no_lacks=False, has_mark=False, ended_now=False, planned=False,
                              in_receive=False, fetch=None, rnd=1, wave_round=1, mac="aa", round_id="r1")
    assert waiting.verdict == "ANSWER_WAIT" and rows(conn) == []


FACTS = {"part_done": False, "late_ranges": None, "no_lacks": False, "has_mark": False, "ended_now": False, "planned": True, "in_receive": True,
         "fetch": None, "rnd": 1, "wave_round": 2, "mac": "aa", "round_id": "r1"}


def test_an_answer_is_recorded_once_per_wave_machine_verdict_pass_and_ranges_and_settled(conn):
    first = R.decide_answer(conn, **FACTS)
    again = R.decide_answer(conn, **FACTS)
    assert first.verdict == again.verdict == "ANSWER_RECEIVE"
    [row] = rows(conn)
    assert (row["verdict"], row["action"], row["point"], row["entity_key"], row["round_id"]) == ("ANSWER_RECEIVE", "REPAIR_ANSWER", "S14", "aa", "r1")
    assert row["outcome"] == "התשובה ANSWER_RECEIVE נמסרה למנוע"
    R.decide_answer(conn, **{**FACTS, "mac": "bb"})
    R.decide_answer(conn, **{**FACTS, "round_id": "r2"})
    R.decide_answer(conn, **{**FACTS, "wave_round": 3})
    R.decide_answer(conn, **{**FACTS, "in_receive": False, "fetch": [[1, 2]]})
    R.decide_answer(conn, **{**FACTS, "in_receive": False, "fetch": [[1, 3]]})
    assert [(r["entity_key"], r["verdict"]) for r in rows(conn)] == [
        ("aa", "ANSWER_RECEIVE"), ("bb", "ANSWER_RECEIVE"), ("aa", "ANSWER_RECEIVE"), ("aa", "ANSWER_RECEIVE"), ("aa", "ANSWER_FETCH"), ("aa", "ANSWER_FETCH")]


def test_the_register_of_answers_is_cleared_when_it_reaches_512(conn):
    for i in range(512):
        R.decide_answer(conn, **{**FACTS, "mac": f"m{i}"})
    assert len(rows(conn)) == 512
    R.decide_answer(conn, **{**FACTS, "mac": "m0"})
    assert len(rows(conn)) == 512, "full but not over: m0 is remembered"
    R.decide_answer(conn, **{**FACTS, "mac": "m512"})
    R.decide_answer(conn, **{**FACTS, "mac": "m0"})
    assert [r["entity_key"] for r in rows(conn)].count("m0") == 2, "the 513th answer cleared the register"


def test_a_rule_that_fails_is_none_and_one_undecided_row_and_with_no_connection_just_none(conn, caplog):
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert R.decide_answer(conn, round_id="r9") is None
        assert R.decide_answer(None, round_id="r9") is None
    [row] = rows(conn)
    assert row["verdict"] == "UNDECIDED" and row["action"] == "REPAIR_ANSWER" and row["round_id"] == "r9"
    assert row["reason"].startswith("המוח לא הצליח להחליט (TypeError: ")
    assert any(r.getMessage() == "brain: REPAIR_ANSWER of r9 failed" for r in caplog.records)


def test_a_failed_record_does_not_lose_the_answer(conn, monkeypatch, caplog):
    def boom(*a, **kw):
        raise RuntimeError("db gone")
    monkeypatch.setattr(R.silence, "record", boom)
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        got = R.decide_answer(conn, **FACTS)
    assert got.verdict == "ANSWER_RECEIVE"
    assert any(r.getMessage() == "brain: REPAIR_ANSWER of r1 was not recorded" for r in caplog.records)
