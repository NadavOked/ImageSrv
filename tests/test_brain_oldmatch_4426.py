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
    assert M.judge("K-REPAIR", "REPAIR_PLAN", "EXHAUSTED", {"client_failed"}) is True
    assert M.judge("K-REPAIR", "REPAIR_PLAN", "PLAN", {"client_partial"}) is False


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
    assert by[("B58", "NET_LOSS")] is False and by[("K-REPAIR", "REPAIR_PLAN")] is False


def test_no_verdict_is_both_a_fault_and_calm_and_the_table_is_in_the_catalog():
    for p in M.PAIRS:
        assert p.fault and p.clear and p.events and not (p.fault & p.clear), p
    items = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}
    assert items["B-OLDMATCH-PAIRS"]["source"] == "estimate" and items["B-OLDMATCH-PAIRS"]["symbol"] == "PAIRS"
