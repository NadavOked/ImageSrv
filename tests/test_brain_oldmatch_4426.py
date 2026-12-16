"""#4426 (slice a): the per-rule table of what "matches the old code" means, and the pure judge.

**Negative control:** `server/brain/oldmatch.py` is a new file, so the control mutates its comparison (`ship.py --mutate`)
instead of removing it: a missing module is an ImportError, which is not a control. With the mutation the tests fail on
behaviour (`judge` returns the wrong answer), and the "not measured" guards pass in both states.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from server.brain import oldmatch as M

REPO = Path(__file__).resolve().parent.parent


def test_the_brain_saying_fault_and_the_old_code_saying_the_same_is_a_match():
    assert M.judge("B58", "SEND_LIMIT", "SLOW_CLONER", {"chunk_drive_behind"}) is True
    assert M.judge("B58", "SEND_LIMIT", "SLOW_CLONER", {"chunk_disk_slow", "wave_done"}) is True


def test_the_brain_saying_fault_and_the_old_code_silent_is_a_mismatch_not_a_missing_value():
    assert M.judge("B58", "SEND_LIMIT", "SLOW_CLONER", {"wave_done"}) is False
    assert M.judge("B58", "SEND_LIMIT", "SLOW_CLONER", set()) is False        # an empty journal that was read is a reading


def test_the_brain_saying_calm_while_the_old_code_blamed_something_is_a_mismatch():
    assert M.judge("B58", "SEND_LIMIT", "NO_LIMIT_SEEN", {"chunk_disk_held"}) is False
    assert M.judge("B58", "SEND_LIMIT", "NO_LIMIT_SEEN", set()) is True
    assert M.judge("B58", "NET_LOSS", "OK", {"chunk_net_gap"}) is False
    # K-REPAIR left the journal table (#3321, 10/12): `client_failed` was an input of its verdict. `repairrule.old_match` defines it now.
    assert M.judge("K-REPAIR", "REPAIR_PLAN", "EXHAUSTED", {"client_failed"}) is None
    assert M.judge("K-REPAIR", "REPAIR_PLAN", "PLAN", {"client_partial"}) is None


@pytest.mark.parametrize("rule,action,verdict", [
    ("B58", "SEND_LIMIT", "SERVER_PRESSURE"), ("B58", "SEND_LIMIT", "NOT_MEASURED"), ("B58", "NET_LOSS", "UNCHECKED"),
    ("B58", "NET_LOSS", "JUMP"), ("B58", "NET_LOSS", "SERVER_DISK"), ("K9", "FAIL_CAUSE", "NETWORK"),
    ("K3", "LINK_SLOW", "X"), ("B58", "SEND_LIMIT", None), ("B58", "SEND_LIMIT", 7)])
def test_a_verdict_that_is_not_about_the_same_question_is_not_measured(rule, action, verdict):
    """Principle 5: not a match and not a mismatch -- `None`, in either state of the journal."""
    assert M.judge(rule, action, verdict, {"chunk_drive_behind"}) is None
    assert M.judge(rule, action, verdict, set()) is None


def test_a_journal_that_was_not_read_is_not_measured_and_never_a_calm_wave():
    assert M.judge("B58", "SEND_LIMIT", "SLOW_CLONER", None) is None
    assert M.judge("B58", "SEND_LIMIT", "NO_LIMIT_SEEN", None) is None          # not "no events, so calm"
    assert M.judge("B58", "SEND_LIMIT", "NO_LIMIT_SEEN", 5) is None             # not names at all


def test_the_pairs_that_compare_a_verdict_with_its_own_input_say_so():
    by = {(p.rule, p.action): p.independent for p in M.PAIRS}
    assert by[("B58", "SEND_LIMIT")] is True
    assert by[("B58", "NET_LOSS")] is False and ("K-REPAIR", "REPAIR_PLAN") not in by


def test_no_verdict_is_both_a_fault_and_calm_and_the_table_is_in_the_catalog():
    for p in M.PAIRS:
        assert p.fault and p.events and not (p.fault & p.clear), p
    items = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}
    assert items["B-OLDMATCH-PAIRS"]["source"] == "estimate" and items["B-OLDMATCH-PAIRS"]["symbol"] == "PAIRS"


# --- #3321: more rules ----------------------------------------------------------------------------------------------


def test_k1_saying_lost_matches_the_old_code_writing_client_lost():
    assert M.judge("K1", "LIVENESS", "LOST", {"client_lost"}) is True
    assert M.judge("K1", "LIVENESS", "LOST", {"client_failed", "chunk_net_gap"}) is False
    assert M.judge("K1", "LIVENESS", "LOST", set()) is False
    assert M.judge("K1", "LIVENESS", "LOST", None) is None


@pytest.mark.parametrize("verdict", ["ALIVE", "SUSPECT", "RECOVERED", "", None])
def test_k1_saying_anything_but_lost_is_not_measured_in_either_journal(verdict):
    """The journal is the wave's, not the machine's: 'no client_lost' does not say THIS machine was alive."""
    assert M.judge("K1", "LIVENESS", verdict, {"client_lost"}) is None
    assert M.judge("K1", "LIVENESS", verdict, set()) is None


@pytest.mark.parametrize("verdict", ["HALF_WRITTEN", "DISK_FAILURE", "SOURCE_FAILURE"])
def test_k4_saying_a_target_failed_matches_a_failure_in_the_old_journal(verdict):
    for event in ("client_failed", "client_partial", "chunk_disk_failed"):
        assert M.judge("K4", "INTEGRITY", verdict, {event}) is True
    assert M.judge("K4", "INTEGRITY", verdict, {"client_lost"}) is False
    assert M.judge("K4", "INTEGRITY", verdict, set()) is False


@pytest.mark.parametrize("verdict", ["VERIFIED_OK", "SAMPLED_OK", "COULD_NOT_VERIFY"])
def test_k4_saying_ok_or_unverified_is_not_measured_because_another_drawers_failure_is_in_the_same_journal(verdict):
    assert M.judge("K4", "INTEGRITY", verdict, {"client_failed"}) is None
    assert M.judge("K4", "INTEGRITY", verdict, set()) is None


def test_the_new_pairs_say_whether_the_old_event_is_an_input_of_the_verdict():
    by = {(p.rule, p.action): p.independent for p in M.PAIRS}
    assert by[("K1", "LIVENESS")] is True and by[("K4", "INTEGRITY")] is False


def test_every_recorded_rule_has_a_definition_or_a_question_and_never_both():
    """A new rule in `forecast.PREDICTS` must not stay without a definition and without a question (#3321 section 3)."""
    from server.brain import forecast

    paired = {p.rule for p in M.PAIRS}
    defined = paired | set(forecast.TOLERANCE) | set(M.AT_SITE)
    asked = set(M.QUESTIONS)
    assert set(forecast.PREDICTS) - defined - asked == set(), "a rule with neither a definition nor a question"
    assert not (defined & asked), "a rule that has a definition is also listed as a question"
    assert asked <= set(forecast.PREDICTS), "a question about a rule the brain does not record"
    assert all(M.QUESTIONS[r].strip() for r in asked)


from server.brain import forecast as _forecast  # noqa: E402

#: the rules that have a definition (the pairs and K3's tolerance); everything else recorded is only a question.
_DEFINED = {"B58", "K1", "K4", *_forecast.TOLERANCE, *getattr(M, "AT_SITE", ())}  # getattr: the negative control must collect (#3321)


@pytest.mark.parametrize("rule", sorted(set(_forecast.PREDICTS) - _DEFINED))
def test_a_rule_that_is_only_a_question_is_never_judged(rule):
    for verdict in ("LOST", "FAILED", "OK", "DISK_FAILURE", "SLOW_CLONER"):
        for events in (set(), {"client_failed", "chunk_disk_slow"}):
            assert M.judge(rule, "ANY", verdict, events) is None
