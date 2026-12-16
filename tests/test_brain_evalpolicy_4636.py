"""#4636 / #3563: the evidence policy per kind of rule, the separate opportunity counter, and the gate that carries both.

What is checked (synthetic ``brain_decisions`` rows; the expected state of each rule):
- **Every rule that is recorded has a kind** (`forecast.PREDICTS`): a new rule does not slip in as "binary by default".
  The eight advisory rules, the two destructive ones and K8 are where Nadav's decision of 02/12 put them.
- **Advisory is never promoted**: perfect, measured, distinct agreement over a hundred waves is ``ADVISORY``, not ``READY``.
- **Destructive is not a rate**: a hundred matching rows do nothing. It needs fault injection, clean opportunities (the rule of
  three: 60 for 5%), no harmful mistake, a person's approval and a canary group -- each missing one is its own reason.
- **Numeric carries the error as numbers** (bias / MAE / P90) next to the entry gate.
- **Binary whose only match is not independent** (K4: the old event is the brain's own input) is ``NOT_READY`` even at 100%.
- **The opportunity counter** counts one per (rule, unit), idempotently, for the rules that write a row only when the verdict changes
  (B29, K-CABLE / K-NICBANNER, DRAWER_HOLD), and does **not** change what is written to ``brain_decisions``.

**Negative control:** see the body of the PR.
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import evalpolicy, forecast, linkverdict, memory, shadowgate


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "policy.db")


def rows(conn, rule, n, *, agreed=None, predicted=100.0, actual=100.0, mode="shadow"):
    """`n` decisions of `rule`, one per wave, alternating verdicts (so the rule does distinguish). `agreed` of them matched."""
    for i in range(n):
        did = memory.record(conn, mode=mode, rule=rule, action="A", verdict=("V", "W")[i % 2], reason="r", round_id=f"{rule}-w{i}",
                            predicted=predicted, unit="s")
        memory.resolve(conn, [did], "measured", actual=actual, matched=None if agreed is None else i < agreed)


def row(conn, rule):
    return next(r for r in shadowgate.report(conn)["rules"] if r["rule"] == rule)


@pytest.mark.parametrize("rule", sorted(forecast.PREDICTS))
def test_every_recorded_rule_has_a_kind(rule):
    assert rule in evalpolicy.KIND, f"{rule} נרשם ב-forecast.PREDICTS ואין לו סוג ב-evalpolicy.KIND"


def test_the_kinds_are_the_ones_of_nadavs_decision():
    assert {r for r, k in evalpolicy.KIND.items() if k == evalpolicy.DESTRUCTIVE} == {"K2", "K10"}
    assert {r for r, k in evalpolicy.KIND.items() if k == evalpolicy.ADVISORY} >= {
        "K-NICBANNER", "K-RATE-BOUNDS", "K-IDLE", "B23", "S-AGENT", "LINE"}
    assert evalpolicy.KIND["K3"] == evalpolicy.NUMERIC and evalpolicy.KIND["K1"] == evalpolicy.BINARY
    assert evalpolicy.kind_of("a-rule-nobody-placed") == evalpolicy.BINARY


def test_an_advisory_rule_is_never_ready(conn):
    rows(conn, "B23", 100, agreed=100)
    got = row(conn, "B23")
    assert got["state"] == "ADVISORY" and got["reasons"] == ["advisory_never_promoted"] and got["kind"] == "ADVISORY"
    assert "B23" not in shadowgate.report(conn)["ready_for_canary"]


def test_a_rule_of_another_kind_with_the_same_numbers_is_ready(conn):
    """The control of the test above: the same rows, a rule the policy lets through."""
    rows(conn, "K1", 100, agreed=100)
    assert row(conn, "K1")["state"] == "READY"


def test_a_destructive_rule_is_not_a_rate(conn):
    rows(conn, "K2", 100, agreed=100)
    got = row(conn, "K2")
    assert got["state"] == "NOT_MEASURED" and got["reasons"] == ["no_evidence"] and got["kind"] == "DESTRUCTIVE"
    assert "K2" not in shadowgate.report(conn)["ready_for_canary"]


def test_the_rule_of_three():
    assert evalpolicy.required_clean(0.05) == 60 and evalpolicy.required_clean(0.01) == 300


def test_a_destructive_rule_needs_every_part_of_the_evidence(conn):
    ok, _ = evalpolicy.add_evidence(conn, "K10", by="nadav", fault_injection_runs=evalpolicy.FAULT_RUNS_MIN, opportunities=59)
    assert ok
    assert row_or_none(conn, "K10") == ["few_clean_opportunities", "no_human_approval", "no_canary_group"]
    evalpolicy.add_evidence(conn, "K10", by="nadav", opportunities=1)
    assert row_or_none(conn, "K10") == ["no_human_approval", "no_canary_group"]
    assert evalpolicy.approve(conn, "K10", by="nadav", canary_group="room-demo")[0]
    assert row_or_none(conn, "K10") == []
    assert shadowgate.rule_state(conn, "K10")["state"] == "READY"


def row_or_none(conn, rule):
    return evalpolicy.destructive_reasons(evalpolicy.evidence(conn, rule))


def test_one_harmful_mistake_stops_a_destructive_rule_for_good(conn):
    evalpolicy.add_evidence(conn, "K2", by="nadav", fault_injection_runs=10, opportunities=500)
    evalpolicy.approve(conn, "K2", by="nadav", canary_group="room-demo")
    assert shadowgate.rule_state(conn, "K2")["state"] == "READY"
    evalpolicy.add_evidence(conn, "K2", by="nadav", harmful=1)
    got = shadowgate.rule_state(conn, "K2")
    assert got["state"] == "NOT_READY" and got["reasons"] == ["harmful_mistake"]


@pytest.mark.parametrize("call", [
    lambda c: evalpolicy.add_evidence(c, "K2", by="brain", opportunities=1),
    lambda c: evalpolicy.add_evidence(c, "K2", by="", opportunities=1),
    lambda c: evalpolicy.add_evidence(c, "K2", by="nadav", harmful=-1),
    lambda c: evalpolicy.add_evidence(c, "K2", by="nadav", opportunities=True),
    lambda c: evalpolicy.add_evidence(c, "K1", by="nadav", opportunities=1),     # not a destructive rule
    lambda c: evalpolicy.approve(c, "K2", by="auto", canary_group="g"),
    lambda c: evalpolicy.approve(c, "K2", by="nadav", canary_group="  "),
    lambda c: evalpolicy.approve(c, "K1", by="nadav", canary_group="g"),
], ids=["brain", "empty-name", "negative", "bool", "wrong-kind", "auto-approves", "no-group", "approve-wrong-kind"])
def test_evidence_that_is_not_a_persons_or_not_a_number_changes_nothing(conn, call):
    ok, why = call(conn)
    assert not ok and why
    assert evalpolicy.evidence(conn, "K2") == {} and evalpolicy.evidence(conn, "K1") == {}
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'brain_evidence'").fetchone()[0] == 0


def test_unreadable_evidence_is_no_evidence(conn):
    db.set_setting(conn, evalpolicy.SETTING, "not json")
    assert evalpolicy.evidence(conn, "K2") == {}
    assert shadowgate.rule_state(conn, "K2")["state"] == "NOT_MEASURED"


def test_a_numeric_rule_carries_its_error_as_numbers(conn):
    for i, actual in enumerate([100.0, 110.0, 120.0, 130.0, 100.0, 100.0, 100.0, 100.0, 100.0, 140.0]):
        did = memory.record(conn, mode="shadow", rule="K3", action="A", verdict=("V", "W")[i % 2], reason="r", round_id=f"w{i}",
                            predicted=100.0, unit="s")
        memory.resolve(conn, [did], "m", actual=actual, matched=abs(actual - 100) <= 25)
    err = row(conn, "K3")["error"]
    assert err == {"n": 10, "bias_pct": 10.0, "mae_pct": 10.0, "p90_pct": 30.0}


def test_a_numeric_row_without_a_result_is_not_an_error_of_zero(conn):
    did = memory.record(conn, mode="shadow", rule="K3", action="A", verdict="V", reason="r", round_id="w", predicted=100.0, unit="s")
    memory.resolve(conn, [did], "closed with no measure")
    assert row(conn, "K3")["error"] == {"n": 0, "bias_pct": None, "mae_pct": None, "p90_pct": None}


def test_a_match_that_the_brain_also_read_is_not_evidence_for_a_binary_rule(conn):
    rows(conn, "K4", 50, agreed=50)                  # K4: the old event is written from the same report the brain reads
    got = row(conn, "K4")
    assert got["state"] == "NOT_READY" and "not_independent" in got["reasons"]
    assert not evalpolicy.independent("K4") and evalpolicy.independent("K1") and evalpolicy.independent("K3")


def test_the_opportunity_counter_counts_a_unit_once(conn):
    for unit in ("w1", "w1", "w1", "w2"):
        assert memory.opportunity(conn, "B29", unit)
    memory.opportunity(conn, "K-CABLE", "w1")
    assert memory.opportunity_counts(conn) == {"B29": 2, "K-CABLE": 1}
    assert conn.execute("SELECT COUNT(*) FROM brain_decisions").fetchone()[0] == 0       # the log's structure is untouched
    assert memory.entities(conn, "round") == []                                          # and the memory screens do not show it


def test_a_rule_the_counter_is_not_wired_to_has_none_not_zero(conn):
    memory.opportunity(conn, "B29", "w1")
    rows(conn, "K1", 10, agreed=10)
    assert row(conn, "K1")["opportunities"] is None
    rows(conn, "B29", 1, agreed=1)
    assert row(conn, "B29")["opportunities"] == 1


def test_a_rule_that_logs_only_on_change_still_counts_every_wave(conn):
    """The trap of the research: three waves, the same verdict, one row. The counter says three; the log says one."""
    linkverdict.forget()
    verdict = linkverdict.judge_banner(1000, 1000)
    for mac in ("aa:00:00:00:00:01", "aa:00:00:00:00:02", "aa:00:00:00:00:03"):
        linkverdict._note(conn, linkverdict.RULE_BANNER, "p", "LINK_BANNER", mac, verdict)
        linkverdict._note(conn, linkverdict.RULE_BANNER, "p", "LINK_BANNER", mac, verdict)      # the same verdict again: no row
    assert memory.opportunity_counts(conn)[linkverdict.RULE_BANNER] == 3
    linkverdict.forget()


def _k3(conn, results, *, entity=None, predicted=100.0, start=0):
    for i, actual in enumerate(results, start=start):
        did = memory.record(conn, mode="shadow", rule="K3", action="A", verdict=("V", "W")[i % 2], reason="r", round_id=f"n{i}",
                            predicted=predicted, unit="s", entity=entity)
        memory.resolve(conn, [did], "m", actual=actual, matched=True)


def test_the_naive_forecaster_is_the_previous_result_on_the_same_rows(conn):
    """The brain says 100 each time; the results are 100, 200, 100, 200: "as last time" is wrong by 50%/100% and the brain by 0/50%... on
    the three rows that have a previous run (the first has none): brain |200-100|/100, |100-100|/100, |200-100|/100 = 66.7%; naive
    |200-100|/100, |100-200|/200, |200-100|/100 = 83.3%."""
    _k3(conn, [100.0, 200.0, 100.0, 200.0])
    got = row(conn, "K3")["naive"]
    assert got == {"n": 3, "model_mae_pct": 66.7, "naive_mae_pct": 83.3, "beats_naive": True}


def test_a_rule_that_is_worse_than_as_last_time_says_so(conn):
    _k3(conn, [150.0, 150.0, 150.0, 150.0], predicted=100.0)          # steady results, a brain that is always 50% low
    got = row(conn, "K3")["naive"]
    assert got["naive_mae_pct"] == 0.0 and got["model_mae_pct"] == 50.0 and got["beats_naive"] is False


def test_a_tie_is_not_a_win_and_the_first_run_has_no_naive_forecast(conn):
    _k3(conn, [100.0])
    assert row(conn, "K3")["naive"] == {"n": 0, "model_mae_pct": None, "naive_mae_pct": None, "beats_naive": None}
    _k3(conn, [100.0], start=1)
    assert row(conn, "K3")["naive"]["beats_naive"] is False      # 0.0 against 0.0


def test_the_previous_run_is_of_the_same_entity_and_is_never_a_row_nobody_measured(conn):
    """Two machines interleaved: each one's "last time" is its own. A row with no measured result is not anybody's "last time"."""
    _k3(conn, [100.0], entity=("machine", "a"), start=0)
    _k3(conn, [300.0], entity=("machine", "b"), start=1)
    memory.record(conn, mode="shadow", rule="K3", action="A", verdict="V", reason="r", round_id="n9", predicted=100.0, unit="s",
                  entity=("machine", "a"))                                  # open: no result
    _k3(conn, [100.0], entity=("machine", "a"), start=2)
    got = row(conn, "K3")["naive"]
    assert got["n"] == 1 and got["naive_mae_pct"] == 0.0               # machine a: 100 after 100; b has no second run


def test_only_a_numeric_rule_has_a_naive_comparison(conn):
    rows(conn, "K1", 20, agreed=20)
    assert "naive" not in row(conn, "K1")
