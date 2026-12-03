"""#3563: the stages between shadow and enforce, and the automatic way back (`server/brain/stage.py`). A mechanism; the switch is off.

What is checked:
- **Nothing moves by itself.** A rule that is in no stage, or whose stored stages are unreadable, is ``SHADOW``, and no rule
  enforces for any unit. The setting is not one the console can write.
- **Forward is a person's, one step at a time.** Skipping a stage, a name that is not a person, and a gate that does not say
  READY are refused, in their own words, and change nothing.
- **Back is automatic, and only to shadow.** More than 20% of the enforced, measured decisions disagreeing (with at least 10
  measured) puts the rule back, with a journal row. Under 10 measured it is ``NOT_MEASURED`` -- not "fine", and no rollback.
  A decision with no measured result is in neither count (#3750, principle 5), and decisions from before the stage do not count.
- **A canary is stable per wave or round**, and its share is about the share of its stage.

**Negative control:** see the body of the PR.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import memory, stage

RULE = "T-RULE"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "stage.db")


def move(conn, to_stage, rule=RULE):
    """The rule, taken to `to_stage` the only way there is: one step at a time, by a person, through a gate that says READY."""
    for step in stage.STAGES[stage.STAGES.index(stage.stage(conn, rule)) + 1:stage.STAGES.index(to_stage) + 1]:
        assert stage.advance(conn, rule, step, by="nadav", gate_state="READY")[0], step


def enforced(conn, n, *, disagreed=0, unmeasured=0, rule=RULE, at=None):
    """`n` decisions the rule enforced, measured; `disagreed` of them did not match, `unmeasured` more with no measured result."""
    for i in range(n + unmeasured):
        did = memory.record(conn, mode="enforce", rule=rule, action="A", verdict="V", reason="r", round_id=f"w{i}",
                            predicted=100.0, unit="s", at=at)
        if i < n:
            memory.resolve(conn, [did], "measured", actual=100.0, matched=i >= disagreed)


def events(conn):
    return [dict(r) for r in conn.execute("SELECT event, detail, user FROM journal WHERE event = 'brain_stage' ORDER BY id")]


def test_a_rule_that_was_never_moved_is_in_shadow_and_enforces_for_no_unit(conn):
    assert stage.stage(conn, RULE) == "SHADOW"
    assert not any(stage.enrolled(conn, RULE, f"w{i}") for i in range(200))


@pytest.mark.parametrize("raw", ["not json", "[]", json.dumps({RULE: "ENFORCE"}), json.dumps({RULE: {"stage": "WARP"}})],
                         ids=["garbage", "list", "bare-word", "unknown-stage"])
def test_an_unreadable_stored_stage_is_shadow_not_enforce(conn, raw):
    db.set_setting(conn, stage.SETTING, raw)
    assert stage.stage(conn, RULE) == "SHADOW"
    assert not any(stage.enrolled(conn, RULE, f"w{i}") for i in range(100))


def test_the_console_cannot_write_the_stages():
    from server.console import api                              # noqa: PLC0415
    assert stage.SETTING not in api.WRITE_SETTINGS


def test_forward_is_one_step_by_a_person_through_a_gate_that_says_ready(conn):
    ok, why = stage.advance(conn, RULE, "REPLAY", by="nadav", gate_state="READY")
    assert ok and stage.stage(conn, RULE) == "REPLAY", why
    assert events(conn) == [{"event": "brain_stage", "detail": f"{RULE}: SHADOW -> REPLAY", "user": "nadav"}]
    assert not stage.advance(conn, RULE, "CANARY_WIDE", by="nadav", gate_state="READY")[0], "אין דילוג על שלב"
    assert not stage.advance(conn, RULE, "SHADOW", by="nadav", gate_state="READY")[0], "אחורה אינו 'קדימה'"
    assert stage.stage(conn, RULE) == "REPLAY"


@pytest.mark.parametrize("who", ["", "  ", "brain", "AUTO", "system"])
def test_a_name_that_is_not_a_person_does_not_move_a_rule(conn, who):
    ok, why = stage.advance(conn, RULE, "REPLAY", by=who, gate_state="READY")
    assert not ok and "אדם" in why
    assert stage.stage(conn, RULE) == "SHADOW" and not events(conn)


@pytest.mark.parametrize("state", ["NOT_READY", "NOT_MEASURED", "ENFORCE", "ready", None])
def test_the_first_step_needs_the_gate_to_say_ready(conn, state):
    ok, why = stage.advance(conn, RULE, "REPLAY", by="nadav", gate_state=state)
    assert not ok and "READY" in why
    assert stage.stage(conn, RULE) == "SHADOW"


def test_a_canary_is_stable_per_unit_and_its_share_is_the_stage_share(conn):
    move(conn, "REPLAY")
    assert not any(stage.enrolled(conn, RULE, f"w{i}") for i in range(200)), "REPLAY מחדש היסטוריה ואינו אוכף"
    move(conn, "CANARY")
    first = [stage.enrolled(conn, RULE, f"w{i}") for i in range(1000)]
    assert first == [stage.enrolled(conn, RULE, f"w{i}") for i in range(1000)], "אותה יחידה, אותה תשובה"
    assert 60 <= sum(first) <= 140, sum(first)                  # 10% of 1000, with room for the hash
    move(conn, "CANARY_WIDE")
    wide = sum(stage.enrolled(conn, RULE, f"w{i}") for i in range(1000))
    assert 400 <= wide <= 600, wide
    move(conn, "ENFORCE")
    assert all(stage.enrolled(conn, RULE, f"w{i}") for i in range(200))


def test_the_red_line_puts_a_rule_back_in_shadow_with_a_journal_row(conn):
    move(conn, "CANARY")
    enforced(conn, 12, disagreed=5)                             # 5 of 12 = 41% > 20%
    got = stage.check(conn, RULE)
    assert (got["state"], got["measured"], got["disagreed"]) == ("RED", 12, 5)
    assert stage.stage(conn, RULE) == "SHADOW"
    assert not any(stage.enrolled(conn, RULE, f"w{i}") for i in range(100))
    [*_, last] = events(conn)
    assert last["user"] == "auto" and "CANARY -> SHADOW" in last["detail"] and "5 מתוך 12" in last["detail"]


def test_under_the_red_line_nothing_moves(conn):
    move(conn, "CANARY")
    enforced(conn, 20, disagreed=4)                             # 20% exactly: not over the line
    got = stage.check(conn, RULE)
    assert got["state"] == "OK" and stage.stage(conn, RULE) == "CANARY"


def test_too_few_measured_is_not_measured_and_not_fine_and_not_a_rollback(conn):
    move(conn, "CANARY")
    enforced(conn, stage.RED_MIN_SAMPLES - 1, disagreed=stage.RED_MIN_SAMPLES - 1)      # every one disagreed, but only 9
    got = stage.check(conn, RULE)
    assert got["state"] == "NOT_MEASURED" and stage.stage(conn, RULE) == "CANARY"


def test_decisions_with_no_measured_result_and_from_before_the_stage_do_not_count(conn):
    enforced(conn, 30, disagreed=30, at="2020-01-01T00:00:00+00:00")        # old, all disagreed: before the stage
    move(conn, "CANARY")
    enforced(conn, 10, disagreed=0, unmeasured=40)                          # 10 agreed, 40 not measured
    got = stage.check(conn, RULE)
    assert (got["state"], got["measured"], got["disagreed"]) == ("OK", 10, 0)


def test_a_rule_in_shadow_is_never_rolled_back_or_judged(conn):
    enforced(conn, 20, disagreed=20)
    assert stage.check(conn, RULE)["state"] == "NOT_MEASURED" and not events(conn)


def test_a_rollback_of_a_rule_already_in_shadow_writes_nothing(conn):
    stage.rollback(conn, RULE, "x")
    assert stage.stage(conn, RULE) == "SHADOW" and not events(conn)
    assert db.get_setting(conn, stage.SETTING) in (None, ""), "אין מה לשמור: הכלל כבר בצל"


def test_a_stage_with_no_since_counts_every_enforced_decision(conn):
    db.set_setting(conn, stage.SETTING, json.dumps({RULE: {"stage": "CANARY"}}))       # an entry written without `since`
    enforced(conn, 12, disagreed=6, at="2020-01-01T00:00:00+00:00")
    got = stage.check(conn, RULE)
    assert (got["state"], got["measured"], got["disagreed"]) == ("RED", 12, 6)
    assert stage.stage(conn, RULE) == "SHADOW"


def test_a_name_that_is_not_text_is_not_a_person(conn):
    ok, why = stage.advance(conn, RULE, "REPLAY", by=None, gate_state="READY")
    assert not ok and "אדם" in why and stage.stage(conn, RULE) == "SHADOW"
