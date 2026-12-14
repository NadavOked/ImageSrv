"""#5356/#5264 -- בקרה שלילית ל-`server/brain/promote.py` (#3563/#4636): הדרך היחידה להזיז כלל קדימה. ההכרעה עצמה נבדקת מול `stage` אמיתי
(ההגדרה `brain_stages` ב-DB) ומול הראיות האמיתיות של `evalpolicy`; רק השער (`shadowgate.rule_state`) וההרעה (`harm.check`) מוחלפים בתשובה
קבועה, כדי שכל ענף יתקבל בדיוק ובלי תלות בגלים אמיתיים. כל המחרוזות והמספרים הצפויים כתובים כאן.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import evalpolicy, harm, promote, shadowgate, stage

SINCE = "2026-12-01T10:00:00+00:00"
STAGES = ("SHADOW", "REPLAY", "CANARY", "CANARY_WIDE", "ENFORCE")


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "promote.db")


@pytest.fixture()
def gate(monkeypatch):
    """The gate's answer: a one-element list the test edits."""
    state = ["READY"]
    monkeypatch.setattr(shadowgate, "rule_state", lambda conn, rule: {"state": state[0]})
    return state


@pytest.fixture()
def harm_says(monkeypatch):
    """What the harm check answers, and the arguments it was asked with."""
    box = {"got": {"state": "OK", "reasons": []}, "calls": []}

    def check(conn, rule, since):
        box["calls"].append((rule, since))
        return box["got"]
    monkeypatch.setattr(harm, "check", check)
    return box


def put_in(conn, rule, at):
    state = json.loads(db.get_setting(conn, stage.SETTING) or "{}")
    state[rule] = {"stage": at, "since": SINCE, "by": "x"}
    db.set_setting(conn, stage.SETTING, json.dumps(state))


def full_evidence(conn, rule):
    evalpolicy.add_evidence(conn, rule, by="nadav", fault_injection_runs=5, opportunities=60)
    evalpolicy.approve(conn, rule, by="nadav", canary_group="room-demo")


# --- the first step ----------------------------------------------------------------------------------------------------------------


def test_the_first_step_is_taken_when_the_gate_says_ready_and_it_returns_the_stages_answer(conn, gate):
    assert promote.promote(conn, "B23", "REPLAY", by="nadav") == (True, "B23: SHADOW -> REPLAY")
    assert stage.stage(conn, "B23") == "REPLAY"
    assert stage._entry(conn, "B23")["by"] == "nadav"


def test_the_first_step_is_refused_with_the_gate_state_when_it_is_not_ready(conn, gate):
    gate[0] = "NOT_MEASURED"
    assert promote.promote(conn, "B23", "REPLAY", by="nadav") == (False, "B23: השער אומר NOT_MEASURED, לא READY")
    gate[0] = "ADVISORY"
    assert promote.promote(conn, "B23", "REPLAY", by="nadav") == (False, "B23: השער אומר ADVISORY, לא READY")
    assert stage.stage(conn, "B23") == "SHADOW"


def test_the_target_stage_and_the_person_are_handed_to_the_step_as_they_are(conn, gate):
    assert promote.promote(conn, "B23", "CANARY", by="nadav") == (False, "B23: רק צעד אחד קדימה מ-SHADOW")
    assert promote.promote(conn, "B23", "REPLAY", by="brain") == (False, "B23: מעבר קדימה הוא החלטה של אדם ('brain' אינו אדם)")
    assert promote.promote(conn, "B23", "REPLAY", by="  Dana ") == (True, "B23: SHADOW -> REPLAY")
    assert stage._entry(conn, "B23")["by"] == "Dana"


def test_a_destructive_rule_may_leave_shadow_without_evidence_because_the_gate_already_asked_for_it(conn, gate):
    assert evalpolicy.kind_of("K10") == evalpolicy.DESTRUCTIVE
    assert promote.promote(conn, "K10", "REPLAY", by="nadav") == (True, "K10: SHADOW -> REPLAY")


# --- the evidence of a destructive rule ---------------------------------------------------------------------------------------------------


def test_a_destructive_rule_after_shadow_with_no_evidence_at_all_is_refused_by_name(conn, gate):
    put_in(conn, "K10", "REPLAY")
    assert promote.promote(conn, "K10", "CANARY", by="nadav") == (False, "K10: חסרה ראיה לכלל הרסני (no_evidence)")
    assert stage.stage(conn, "K10") == "REPLAY"


def test_every_missing_part_of_the_evidence_is_named_in_order_and_joined_with_commas(conn, gate):
    put_in(conn, "K10", "REPLAY")
    evalpolicy.add_evidence(conn, "K10", by="nadav", harmful=1)
    assert promote.promote(conn, "K10", "CANARY", by="nadav") == (
        False, "K10: חסרה ראיה לכלל הרסני (few_fault_injection_runs, harmful_mistake, few_clean_opportunities, no_human_approval, no_canary_group)")


def test_a_destructive_rule_with_complete_evidence_moves_and_a_later_harmful_mistake_stops_it(conn, gate, harm_says):
    put_in(conn, "K10", "REPLAY")
    full_evidence(conn, "K10")
    assert promote.promote(conn, "K10", "CANARY", by="nadav") == (True, "K10: REPLAY -> CANARY")
    evalpolicy.add_evidence(conn, "K10", by="nadav", harmful=1)
    assert promote.promote(conn, "K10", "CANARY_WIDE", by="nadav") == (False, "K10: חסרה ראיה לכלל הרסני (harmful_mistake)")
    assert stage.stage(conn, "K10") == "CANARY"
    assert harm_says["calls"] == [], "the evidence is checked before the harm"


def test_an_advisory_rule_never_needs_destructive_evidence_at_any_stage(conn, gate, harm_says):
    assert evalpolicy.kind_of("B23") != evalpolicy.DESTRUCTIVE
    for at, to in (("REPLAY", "CANARY"), ("CANARY", "CANARY_WIDE")):
        put_in(conn, "B23", at)
        assert promote.promote(conn, "B23", to, by="nadav") == (True, f"B23: {at} -> {to}")


# --- the harm check ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("at,to", [("CANARY", "CANARY_WIDE"), ("CANARY_WIDE", "ENFORCE")])
def test_from_a_canary_on_the_step_needs_the_harm_check_to_say_ok_and_asks_it_since_the_stage_began(conn, gate, harm_says, at, to):
    put_in(conn, "B23", at)
    assert promote.promote(conn, "B23", to, by="nadav") == (True, f"B23: {at} -> {to}")
    assert harm_says["calls"] == [("B23", SINCE)]


@pytest.mark.parametrize("state", ["HARM", "NOT_MEASURED", "ok", "", "RED"])
def test_anything_but_ok_stops_it_and_says_what_the_check_said(conn, gate, harm_says, state):
    put_in(conn, "B23", "CANARY")
    harm_says["got"] = {"state": state, "reasons": ["slower", "more_failures"]}
    assert promote.promote(conn, "B23", "CANARY_WIDE", by="nadav") == (
        False, f"B23: בדיקת ההרעה אומרת {state} (slower, more_failures), לא OK")
    assert stage.stage(conn, "B23") == "CANARY"


def test_a_check_with_no_reasons_says_so_in_words(conn, gate, harm_says):
    put_in(conn, "B23", "CANARY")
    harm_says["got"] = {"state": "NOT_MEASURED", "reasons": []}
    assert promote.promote(conn, "B23", "CANARY_WIDE", by="nadav") == (False, "B23: בדיקת ההרעה אומרת NOT_MEASURED (ללא סיבה), לא OK")
    harm_says["got"] = {"state": "HARM", "reasons": ["only_one"]}
    assert promote.promote(conn, "B23", "CANARY_WIDE", by="nadav")[1] == "B23: בדיקת ההרעה אומרת HARM (only_one), לא OK"


@pytest.mark.parametrize("at,to", [("SHADOW", "REPLAY"), ("REPLAY", "CANARY")])
def test_before_a_canary_the_harm_check_is_not_asked_at_all(conn, gate, harm_says, at, to):
    put_in(conn, "B23", at)
    harm_says["got"] = {"state": "HARM", "reasons": ["x"]}
    assert promote.promote(conn, "B23", to, by="nadav") == (True, f"B23: {at} -> {to}")
    assert harm_says["calls"] == []


def test_a_rule_already_at_enforce_has_no_step_and_the_harm_check_is_not_asked(conn, gate, harm_says):
    put_in(conn, "B23", "ENFORCE")
    harm_says["got"] = {"state": "HARM", "reasons": ["x"]}
    ok, why = promote.promote(conn, "B23", "ENFORCE", by="nadav")
    assert not ok and why == "B23: רק צעד אחד קדימה מ-ENFORCE"
    assert harm_says["calls"] == []


def test_the_destructive_evidence_is_checked_before_the_harm_check(conn, gate, harm_says):
    put_in(conn, "K10", "CANARY")
    harm_says["got"] = {"state": "HARM", "reasons": ["x"]}
    assert promote.promote(conn, "K10", "CANARY_WIDE", by="nadav")[1] == "K10: חסרה ראיה לכלל הרסני (no_evidence)"
    full_evidence(conn, "K10")
    assert promote.promote(conn, "K10", "CANARY_WIDE", by="nadav")[1] == "K10: בדיקת ההרעה אומרת HARM (x), לא OK"
    harm_says["got"] = {"state": "OK", "reasons": []}
    assert promote.promote(conn, "K10", "CANARY_WIDE", by="nadav") == (True, "K10: CANARY -> CANARY_WIDE")
