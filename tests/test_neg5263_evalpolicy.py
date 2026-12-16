"""#5263 -- בקרה שלילית ל-`server/brain/evalpolicy.py` (מדיניות הראיות לפי סוג כלל): הסיווג של כל כלל, ההערכות (5 ריצות, 5%, כלל השלושה),
הראיות שאדם או כלי בדיקה רושם (מונים, יומן, JSON), האישור, מה שחסר לכלל הרסני, סטטיסטיקת השגיאה, ומה ש-`apply` עושה לכל סוג. כל הערכים
הצפויים נכתבים כאן כמספרים וכמחרוזות, ולא נקראים מהמודול.
"""

from __future__ import annotations

import json
import logging
import re

import pytest

from server import db
from server.brain import evalpolicy as E
from server.brain import memory

PERSON = "nadav"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "evalpolicy.db")


def _journal(conn):
    return [dict(r) for r in conn.execute("SELECT event, detail, user FROM journal WHERE event = 'brain_evidence' ORDER BY id")]


# --- the placement of the rules ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kind,rules", [
    ("NUMERIC", ("K3", "K5", "B5", "K-WRITE")),
    ("BINARY", ("K1", "K6", "K9", "K-LOST", "K4", "K-CABLE", "K-QUERIER", "K-SILENT", "K-REWAKE", "B31", "D29", "K-REPAIR", "K-LEARN", "K7",
                "K-FLOOR", "K-PLANES", "K-STUCK", "B43")),
    ("DESTRUCTIVE", ("K2", "K10")),
    ("ADVISORY", ("K-NICBANNER", "K-RATE-BOUNDS", "K-IDLE", "B23", "S-AGENT", "LINE", "K-FILL", "K-STALL", "K-COMMUNITY")),
    ("ENFORCING", ("K8",)),
])
def test_every_rule_is_in_the_kind_the_decision_put_it_in(kind, rules):
    for rule in rules:
        assert E.kind_of(rule) == kind and E.KIND[rule] == kind


def test_a_rule_nobody_placed_is_binary_and_named_is_only_what_the_decision_named():
    assert E.kind_of("K-NEW-RULE") == "BINARY" and E.kind_of("") == "BINARY"
    assert "K-NEW-RULE" not in E.KIND
    for named in ("K3", "K1", "K2", "K-STALL", "K8", "K-COMMUNITY"):
        assert named in E.NAMED
    for placed in ("K4", "K-CABLE", "K-QUERIER", "K-SILENT", "K-REWAKE", "B31", "D29", "K-REPAIR", "K-LEARN", "K7", "K-FLOOR", "K-PLANES", "K-STUCK", "B43"):
        assert placed in E.KIND and placed not in E.NAMED
    assert len(E.KIND) == 4 + 4 + 2 + 9 + 1 + 14 and len(E.NAMED) == 20


def test_the_names_the_estimates_and_the_setting():
    assert (E.NUMERIC, E.BINARY, E.DESTRUCTIVE, E.ADVISORY, E.ENFORCING) == ("NUMERIC", "BINARY", "DESTRUCTIVE", "ADVISORY", "ENFORCING")
    assert E.ADVISORY_STATE == "ADVISORY" and E.SETTING == "brain_gate_evidence"
    assert E.FAULT_RUNS_MIN == 5 and E.HARM_RATE_MAX == 0.05


@pytest.mark.parametrize("rate,n", [(None, 60), (0.05, 60), (0.01, 300), (0.1, 30), (0.07, 43), (0.5, 6), (1, 3)])
def test_the_rule_of_three_asks_three_over_the_rate_rounded_up(rate, n):
    assert (E.required_clean() if rate is None else E.required_clean(rate)) == n


# --- the evidence that is recorded --------------------------------------------------------------------------------------------------


def test_with_nothing_recorded_there_is_no_evidence_and_not_no_harm(conn):
    assert E.evidence(conn, "K2") == {} and E._read(conn) == {}


def test_a_setting_that_is_not_json_or_not_an_object_is_no_evidence_and_is_logged(conn, caplog):
    db.set_setting(conn, E.SETTING, "{not json")
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert E._read(conn) == {}
    assert any("brain_gate_evidence unreadable, no rule has evidence" in r.getMessage() for r in caplog.records)
    db.set_setting(conn, E.SETTING, "[1, 2]")
    assert E._read(conn) == {}
    db.set_setting(conn, E.SETTING, json.dumps({"K2": "text", "K10": {"harmful": 1}}))
    assert E.evidence(conn, "K2") == {} and E.evidence(conn, "K10") == {"harmful": 1} and E.evidence(conn, "K1") == {}


@pytest.mark.parametrize("by,person", [("nadav", True), (" Nadav ", True), ("brain", False), ("BRAIN", False), (" Auto ", False), ("system", False), ("", False),
                                       ("  ", False), (None, False), (5, False)])
def test_a_person_is_a_name_that_is_not_the_brain_or_the_system(by, person):
    assert E._person(by) is person


def test_evidence_is_recorded_for_a_destructive_rule_and_each_call_adds(conn):
    ok, text = E.add_evidence(conn, "K2", by=PERSON, fault_injection_runs=3, opportunities=40, harmful=1)
    assert (ok, text) == (True, "K2: 3 / 40 / 1")
    ok, text = E.add_evidence(conn, "K2", by="  nadav ", fault_injection_runs=2)
    assert (ok, text) == (True, "K2: 5 / 40 / 1")
    assert E.evidence(conn, "K2") == {"fault_injection_runs": 5, "opportunities": 40, "harmful": 1}
    assert _journal(conn) == [
        {"event": "brain_evidence", "detail": "K2: +3 fault runs, +40 opportunities, +1 harmful", "user": "nadav"},
        {"event": "brain_evidence", "detail": "K2: +2 fault runs, +0 opportunities, +0 harmful", "user": "nadav"}]


def test_the_default_of_each_counter_is_zero_and_an_empty_call_still_records_zeros(conn):
    assert E.add_evidence(conn, "K10", by=PERSON) == (True, "K10: 0 / 0 / 0")
    assert E.evidence(conn, "K10") == {"fault_injection_runs": 0, "opportunities": 0, "harmful": 0}
    E.add_evidence(conn, "K10", by=PERSON, opportunities=7)
    assert E.add_evidence(conn, "K10", by=PERSON, harmful=2) == (True, "K10: 0 / 7 / 2")


def test_the_stored_json_is_sorted_and_keeps_hebrew_as_it_is(conn):
    E.approve(conn, "K2", by=PERSON, canary_group="כיתה ב")
    E.add_evidence(conn, "K10", by=PERSON, harmful=1)
    raw = db.get_setting(conn, E.SETTING)
    assert raw.index('"K10"') < raw.index('"K2"'), "keys are sorted"
    assert "כיתה ב" in raw and "\\u" not in raw


def test_evidence_for_a_rule_that_is_not_destructive_is_refused_with_its_kind(conn):
    assert E.add_evidence(conn, "K3", by=PERSON) == (False, "K3: ראיה כזו שייכת לכלל הרסני בלבד (הכלל הוא NUMERIC)")
    assert E.add_evidence(conn, "unknown", by=PERSON)[1].endswith("(הכלל הוא BINARY)")
    assert E.evidence(conn, "K3") == {} and _journal(conn) == []


@pytest.mark.parametrize("by", ["brain", "", "  ", None, 3])
def test_evidence_not_from_a_person_is_refused(conn, by):
    ok, text = E.add_evidence(conn, "K2", by=by)
    assert ok is False and text == f"K2: ראיה נרשמת על ידי אדם או כלי בדיקה בשם ({by!r})"
    assert E.evidence(conn, "K2") == {}


@pytest.mark.parametrize("field,value", [("fault_injection_runs", -1), ("opportunities", -1), ("harmful", -1), ("fault_injection_runs", True),
                                         ("opportunities", 1.5), ("harmful", "2"), ("harmful", None)])
def test_a_counter_that_is_not_a_whole_number_from_zero_is_refused_by_name(conn, field, value):
    ok, text = E.add_evidence(conn, "K2", by=PERSON, **{field: value})
    assert (ok, text) == (False, f"K2: {field} חייב להיות מספר שלם, אפס ומעלה")
    assert E.evidence(conn, "K2") == {} and _journal(conn) == []


def test_a_zero_counter_is_valid(conn):
    assert E.add_evidence(conn, "K2", by=PERSON, fault_injection_runs=0, opportunities=0, harmful=0)[0] is True


# --- the approval ---------------------------------------------------------------------------------------------------------------------


def test_an_approval_keeps_the_counters_and_records_who_when_and_the_group(conn):
    E.add_evidence(conn, "K2", by=PERSON, fault_injection_runs=6, opportunities=70)
    ok, text = E.approve(conn, "K2", by=" nadav ", canary_group="  כיתה ג ")
    assert (ok, text) == (True, "K2: אושר על ידי nadav")
    got = E.evidence(conn, "K2")
    assert got["fault_injection_runs"] == 6 and got["opportunities"] == 70
    assert got["approved_by"] == "nadav" and got["canary_group"] == "כיתה ג"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", got["approved_at"])
    assert _journal(conn)[-1] == {"event": "brain_evidence", "detail": "K2: approved, canary group 'כיתה ג'", "user": "nadav"}
    E.add_evidence(conn, "K2", by=PERSON, opportunities=1)
    assert E.evidence(conn, "K2")["approved_by"] == "nadav", "counting does not undo the approval"


def test_an_approval_of_a_rule_that_is_not_destructive_or_by_no_person_or_without_a_group_is_refused(conn):
    assert E.approve(conn, "K1", by=PERSON, canary_group="g") == (False, "K1: אישור כזה שייך לכלל הרסני בלבד")
    assert E.approve(conn, "K2", by="brain", canary_group="g") == (False, "K2: אישור הוא של אדם ('brain' אינו אדם)")
    for group in ("", "   ", None, 5):
        assert E.approve(conn, "K2", by=PERSON, canary_group=group) == (False, "K2: חובה לנקוב בקבוצה שאינה קריטית שה-canary ירוץ עליה")
    assert E.evidence(conn, "K2") == {} and _journal(conn) == []


# --- what a destructive rule still lacks -----------------------------------------------------------------------------------------


FULL = {"fault_injection_runs": 5, "opportunities": 60, "harmful": 0, "approved_by": "nadav", "canary_group": "g"}


def test_no_evidence_at_all_is_one_reason():
    assert E.destructive_reasons({}) == ["no_evidence"]


def test_a_complete_record_lacks_nothing_and_each_missing_piece_is_its_own_reason_in_order():
    assert E.destructive_reasons(dict(FULL)) == []
    assert E.destructive_reasons({**FULL, "fault_injection_runs": 4}) == ["few_fault_injection_runs"]
    assert E.destructive_reasons({**FULL, "harmful": 1}) == ["harmful_mistake"]
    assert E.destructive_reasons({**FULL, "opportunities": 59}) == ["few_clean_opportunities"]
    assert E.destructive_reasons({**FULL, "approved_by": ""}) == ["no_human_approval"]
    assert E.destructive_reasons({**FULL, "canary_group": ""}) == ["no_canary_group"]
    assert E.destructive_reasons({"approved_by": "x"}) == ["few_fault_injection_runs", "few_clean_opportunities", "no_canary_group"]
    assert E.destructive_reasons({"harmful": 1}) == ["few_fault_injection_runs", "harmful_mistake", "few_clean_opportunities",
                                                      "no_human_approval", "no_canary_group"]


# --- the error as numbers -------------------------------------------------------------------------------------------------------------


def test_no_rows_is_unknown_and_not_zero_error():
    assert E.error_stats([]) == {"n": 0, "bias_pct": None, "mae_pct": None, "p90_pct": None}


def test_the_bias_is_signed_the_mae_is_absolute_and_the_p90_is_the_ninetieth_percentile_of_the_absolute_error():
    assert E.error_stats([0.1]) == {"n": 1, "bias_pct": 10.0, "mae_pct": 10.0, "p90_pct": 10.0}
    assert E.error_stats([0.5, -0.1, 0.2, -0.3]) == {"n": 4, "bias_pct": 7.5, "mae_pct": 27.5, "p90_pct": 50.0}
    errors = [i / 100 for i in range(1, 11)]          # 1%..10%: the 90th percentile of ten rows is the ninth
    assert E.error_stats(errors)["p90_pct"] == 9.0
    errors = [-0.01 * i for i in range(1, 21)]        # 20 rows, negative: p90 is the 18th absolute value
    got = E.error_stats(errors)
    assert (got["p90_pct"], got["bias_pct"], got["mae_pct"]) == (18.0, -10.5, 10.5)
    assert E.error_stats([0.0123456]) == {"n": 1, "bias_pct": 1.2, "mae_pct": 1.2, "p90_pct": 1.2}
    assert E.error_stats([0.0149, -0.0149]) == {"n": 2, "bias_pct": 0.0, "mae_pct": 1.5, "p90_pct": 1.5}


# --- independence and `apply` ----------------------------------------------------------------------------------------------------------


def test_a_rule_whose_match_is_only_wiring_is_not_independent_and_one_with_no_pair_is():
    assert E.independent("K4") is False and E.independent("K-REPAIR") is True
    assert E.independent("K1") is True, "its pair reads an event the brain did not read"
    assert E.independent("B58") is True, "one of its two pairs is independent"
    assert E.independent("K3") is True and E.independent("nothing") is True


def _row(rule, state="READY", reasons=()):
    return {"rule": rule, "state": state, "reasons": list(reasons), "n": 12}


def test_an_enforcing_rule_or_an_enforce_state_passes_through_untouched_with_its_kind_and_counter(conn):
    assert E.apply(conn, _row("K8"), {"K8": 9}) == {**_row("K8"), "kind": "ENFORCING", "opportunities": 9}
    out = E.apply(conn, _row("K4", state="ENFORCE"), {})
    assert out["state"] == "ENFORCE" and out["kind"] == "BINARY" and out["opportunities"] is None and "reasons" in out


def test_a_row_the_gate_already_enforces_is_untouched_whatever_the_kind_of_its_rule(conn):
    for rule, kind in (("K-IDLE", "ADVISORY"), ("K2", "DESTRUCTIVE"), ("K3", "NUMERIC"), ("K1", "BINARY")):
        out = E.apply(conn, _row(rule, state="ENFORCE", reasons=["r"]), {})
        assert (out["state"], out["reasons"], out["kind"]) == ("ENFORCE", ["r"], kind)
        assert "error" not in out and "evidence" not in out


def test_an_advisory_rule_is_never_promoted(conn):
    out = E.apply(conn, _row("K-IDLE"), {"K-IDLE": 4})
    assert (out["state"], out["reasons"], out["kind"], out["opportunities"]) == ("ADVISORY", ["advisory_never_promoted"], "ADVISORY", 4)


def test_a_destructive_rule_is_judged_only_by_its_evidence(conn):
    out = E.apply(conn, _row("K2"), {})
    assert (out["state"], out["reasons"], out["evidence"], out["kind"]) == ("NOT_MEASURED", ["no_evidence"], {}, "DESTRUCTIVE")
    E.add_evidence(conn, "K2", by=PERSON, fault_injection_runs=5, opportunities=60)
    out = E.apply(conn, _row("K2"), {"K2": 61})
    assert (out["state"], out["reasons"], out["opportunities"]) == ("NOT_READY", ["no_human_approval", "no_canary_group"], 61)
    E.approve(conn, "K2", by=PERSON, canary_group="g")
    out = E.apply(conn, _row("K2", state="NOT_READY", reasons=["x"]), {})
    assert (out["state"], out["reasons"]) == ("READY", []) and out["evidence"]["canary_group"] == "g"


def test_a_numeric_rule_carries_its_error_as_numbers(conn):
    for predicted, actual in ((100.0, 110.0), (100.0, 80.0)):
        rid = memory.record(conn, mode="shadow", rule="K3", action="A", verdict="v", reason="r", predicted=predicted)
        conn.execute("UPDATE brain_decisions SET actual = ?, matched = 1 WHERE id = ?", (actual, rid))
    conn.commit()
    out = E.apply(conn, _row("K3"), {})
    assert out["error"] == {"n": 2, "bias_pct": -5.0, "mae_pct": 15.0, "p90_pct": 20.0}
    assert out["state"] == "READY" and out["kind"] == "NUMERIC"
    assert "error" not in E.apply(conn, _row("K1"), {})


def test_a_binary_rule_whose_match_is_not_independent_cannot_be_ready(conn):
    out = E.apply(conn, _row("K4", state="READY", reasons=["a"]), {"K4": 3})
    assert (out["state"], out["reasons"], out["opportunities"], out["kind"]) == ("NOT_READY", ["a", "not_independent"], 3, "BINARY")
    out = E.apply(conn, _row("K-REPAIR", state="NOT_READY", reasons=[]), {})
    assert (out["state"], out["reasons"]) == ("NOT_READY", []), "K-REPAIR left oldmatch.PAIRS (#3321): its match is defined at the site, independent"
    assert E.apply(conn, _row("K4", state="NOT_MEASURED"), {})["state"] == "NOT_MEASURED", "only READY / NOT_READY are changed"
    assert E.apply(conn, _row("K1"), {})["state"] == "READY" and E.apply(conn, _row("K1"), {})["reasons"] == []
    assert E.apply(conn, _row("K3"), {})["state"] == "READY"
