"""#3563: the harm check (`brain/harm.py`) -- "no worsening in wave time and failure rate" -- and the way it is wired into the stages.

What is checked:
- **Pure judge:** slower treated waves, or more failed members, are ``HARM``; equal ones are ``OK``; too few waves in a stratum (or in
  one arm) is ``NOT_MEASURED`` and **never** ``OK``; a wave is only compared with waves of the same image and size.
- **From the database:** treated = the waves where the rule enforced; control = the others that ended in the same period. A round id that
  is not a wave leaves the treated arm empty: ``NOT_MEASURED``.
- **`stage.check`:** a rule that predicts well and makes the waves slower is put back to shadow, with a journal row; not measured is
  not a rollback; a rule in shadow is never checked.
- **`promote.promote`:** the first step needs the gate (advisory never; destructive needs its evidence), and the steps from CANARY on need
  the harm check to say ``OK``.

**Negative control:** see the body of the PR.
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import evalpolicy, harm, memory, promote, stage

RULE = "K1"
T0 = "2026-12-01T10:00:00+00:00"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "harm.db")
    c.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    c.commit()
    return c


def wave(conn, sid, *, seconds=100, members=4, failed=0, image="img", size=4, state="closed", day="2026-12-02"):
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                 " last_join_at, started_at, closed_at, kind) VALUES (?, 'g', ?, 'p', ?, 1, ?, 'x', ?, 0, ?, ?, 'multicast')",
                 (sid, image, size, state, f"{day}T09:00:00+00:00", f"{day}T10:00:00+00:00",
                  f"{day}T{10 + seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}+00:00"))
    for i in range(members):
        conn.execute("INSERT INTO session_members (session_id, mac, state, done, error, updated_at) VALUES (?, ?, 'done', 1, ?, ?)",
                     (sid, f"aa:00:00:00:{hash(sid) % 90:02d}:{i:02d}", "boom" if i < failed else None, f"{day}T11:00:00+00:00"))
    conn.commit()


def enforce(conn, sid, rule=RULE, matched=True):
    did = memory.record(conn, mode="enforce", rule=rule, action="A", verdict="V", reason="r", round_id=sid, predicted=1.0, unit="s",
                        at="2026-12-02T09:30:00+00:00")
    memory.resolve(conn, [did], "m", actual=1.0, matched=matched)


def seed(conn, *, treated_seconds, treated_failed=0, n=4):
    for i in range(n):
        wave(conn, f"t{i}", seconds=treated_seconds, failed=treated_failed)
        enforce(conn, f"t{i}")
        wave(conn, f"c{i}", seconds=100, failed=0)


def put_in(conn, rule, to):
    for step in stage.STAGES[1:stage.STAGES.index(to) + 1]:
        assert stage.advance(conn, rule, step, by="nadav", gate_state="READY")[0]
    db.set_setting(conn, stage.SETTING, db.get_setting(conn, stage.SETTING).replace(
        stage._entry(conn, rule)["since"], T0))        # entered the stage before the waves


def W(i, seconds, failed=0, image="img", size=4):
    return harm.Wave(f"w{i}", image, size, seconds, 4, failed)


def test_slower_treated_waves_are_harm():
    got = harm.judge([W(i, 130) for i in range(3)], [W(i + 9, 100) for i in range(3)])
    assert got["state"] == "HARM" and got["reasons"] == ["slower"] and got["duration_ratio"] == 1.3


def test_more_failed_members_are_harm():
    got = harm.judge([W(i, 100, failed=1) for i in range(3)], [W(i + 9, 100) for i in range(3)])
    assert got["state"] == "HARM" and got["reasons"] == ["more_failures"] and got["failure_rise"] == pytest.approx(0.25)


def test_equal_waves_are_ok():
    got = harm.judge([W(i, 100) for i in range(3)], [W(i + 9, 100) for i in range(3)])
    assert got["state"] == "OK" and got["duration_ratio"] == 1.0 and got["failure_rise"] == 0


def test_too_few_waves_is_not_measured_and_never_ok():
    got = harm.judge([W(i, 500) for i in range(2)], [W(i + 9, 100) for i in range(3)])      # two treated waves, however slow
    assert got["state"] == "NOT_MEASURED" and got["strata_used"] == 0
    assert harm.judge([], [])["state"] == "NOT_MEASURED"


def test_a_wave_is_compared_only_with_waves_of_the_same_image_and_size():
    treated = [W(i, 300, image="big") for i in range(3)]
    control = [W(i + 9, 100, image="small") for i in range(3)]                 # not the same image: no comparison, so no HARM claimed
    assert harm.judge(treated, control)["state"] == "NOT_MEASURED"
    assert harm.judge([W(i, 300, size=30) for i in range(3)], [W(i + 9, 100, size=3) for i in range(3)])["state"] == "NOT_MEASURED"


def test_a_wave_that_never_closed_has_no_duration_which_is_not_a_short_one():
    treated = [W(i, None) for i in range(3)]
    got = harm.judge(treated, [W(i + 9, 100) for i in range(3)])
    assert got["duration_ratio"] is None and got["state"] == "NOT_MEASURED" and "duration_not_measured" in got["reasons"]


def test_from_the_database_slower_waves_where_the_rule_enforced_are_harm(conn):
    seed(conn, treated_seconds=150)
    got = harm.check(conn, RULE, T0)
    assert got["state"] == "HARM" and got["treated_waves"] == 4 and got["control_waves"] == 4 and got["duration_ratio"] == 1.5


def test_from_the_database_the_same_waves_are_ok(conn):
    seed(conn, treated_seconds=100)
    assert harm.check(conn, RULE, T0)["state"] == "OK"


def test_a_failed_wave_without_member_errors_counts_all_its_members(conn):
    for i in range(3):
        wave(conn, f"t{i}", state="failed", failed=0)
        enforce(conn, f"t{i}")
        wave(conn, f"c{i}")
    got = harm.check(conn, RULE, T0)
    assert got["state"] == "HARM" and "more_failures" in got["reasons"]


def test_a_round_id_that_is_not_a_wave_leaves_the_treated_arm_empty(conn):
    for i in range(4):
        wave(conn, f"c{i}")
        enforce(conn, f"room-round-{i}")
    got = harm.check(conn, RULE, T0)
    assert got["state"] == "NOT_MEASURED" and got["treated_waves"] == 0


def test_the_check_that_failed_is_not_measured_not_fine(conn):
    conn.execute("DROP TABLE session_members")
    assert harm.check(conn, RULE, T0)["state"] == "NOT_MEASURED"


def test_a_rule_that_predicts_well_and_slows_the_waves_goes_back_to_shadow(conn):
    put_in(conn, RULE, "CANARY")
    seed(conn, treated_seconds=150)
    got = stage.check(conn, RULE)
    assert got["state"] == "RED" and got["harm"]["state"] == "HARM" and got["disagreed"] == 0      # every prediction matched
    assert stage.stage(conn, RULE) == "SHADOW"
    assert "הגלים הורעו" in conn.execute("SELECT detail FROM journal WHERE event = 'brain_stage' ORDER BY id DESC").fetchone()[0]


def test_a_rule_that_does_no_harm_stays_where_it_is(conn):
    put_in(conn, RULE, "CANARY")
    seed(conn, treated_seconds=100)
    got = stage.check(conn, RULE)
    assert got["harm"]["state"] == "OK" and stage.stage(conn, RULE) == "CANARY"


def test_not_measured_harm_is_not_a_rollback(conn):
    put_in(conn, RULE, "CANARY")
    assert stage.check(conn, RULE)["harm"]["state"] == "NOT_MEASURED"
    assert stage.stage(conn, RULE) == "CANARY"


def test_a_rule_in_shadow_is_not_checked(conn):
    seed(conn, treated_seconds=500)
    assert stage.check(conn, RULE)["state"] == "NOT_MEASURED" and stage.stage(conn, RULE) == "SHADOW"


def ready(conn, rule, n=10):
    for i in range(n):
        did = memory.record(conn, mode="shadow", rule=rule, action="A", verdict=("V", "W")[i % 2], reason="r", round_id=f"{rule}-s{i}")
        memory.resolve(conn, [did], "m", matched=True)


def test_promote_takes_the_first_step_only_when_the_gate_says_ready(conn):
    ok, why = promote.promote(conn, RULE, "REPLAY", by="nadav")
    assert not ok and "NOT_MEASURED" in why and stage.stage(conn, RULE) == "SHADOW"
    ready(conn, RULE)
    assert promote.promote(conn, RULE, "REPLAY", by="nadav")[0] and stage.stage(conn, RULE) == "REPLAY"


def test_promote_never_moves_an_advisory_rule(conn):
    ready(conn, "B23", 100)
    ok, why = promote.promote(conn, "B23", "REPLAY", by="nadav")
    assert not ok and "ADVISORY" in why and stage.stage(conn, "B23") == "SHADOW"


def test_promote_moves_a_destructive_rule_only_with_its_evidence_and_keeps_asking(conn):
    assert not promote.promote(conn, "K10", "REPLAY", by="nadav")[0]
    evalpolicy.add_evidence(conn, "K10", by="nadav", fault_injection_runs=5, opportunities=60)
    evalpolicy.approve(conn, "K10", by="nadav", canary_group="room-demo")
    assert promote.promote(conn, "K10", "REPLAY", by="nadav")[0]
    evalpolicy.add_evidence(conn, "K10", by="nadav", harmful=1)         # found after the first step
    ok, why = promote.promote(conn, "K10", "CANARY", by="nadav")
    assert not ok and "harmful_mistake" in why and stage.stage(conn, "K10") == "REPLAY"


def test_promote_wider_than_a_canary_needs_the_harm_check_to_say_ok(conn):
    ready(conn, RULE)
    for to in ("REPLAY", "CANARY"):
        assert promote.promote(conn, RULE, to, by="nadav")[0]
    ok, why = promote.promote(conn, RULE, "CANARY_WIDE", by="nadav")           # nothing measured yet
    assert not ok and "NOT_MEASURED" in why and stage.stage(conn, RULE) == "CANARY"
    db.set_setting(conn, stage.SETTING, db.get_setting(conn, stage.SETTING).replace(stage._entry(conn, RULE)["since"], T0))
    seed(conn, treated_seconds=150)
    ok, why = promote.promote(conn, RULE, "CANARY_WIDE", by="nadav")
    assert not ok and "HARM" in why and stage.stage(conn, RULE) == "CANARY"


def test_promote_wider_than_a_canary_when_the_waves_are_fine(conn):
    ready(conn, RULE)
    for to in ("REPLAY", "CANARY"):
        promote.promote(conn, RULE, to, by="nadav")
    db.set_setting(conn, stage.SETTING, db.get_setting(conn, stage.SETTING).replace(stage._entry(conn, RULE)["since"], T0))
    seed(conn, treated_seconds=100)
    assert promote.promote(conn, RULE, "CANARY_WIDE", by="nadav")[0] and stage.stage(conn, RULE) == "CANARY_WIDE"
