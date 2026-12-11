"""#4636: שלושה חלקים שחסרו בשכבת ה-Evaluation, כולם **בצל** (שום דבר לא נאכף).

1. כלל שואל `stage.consult` ("האם השלב אוכף ליחידה הזו?"): התשובה נרשמת (`memory.enrolment`), ה-K1 של `tick` שואל, והקורא אינו מבצע לפיה.
2. `replay.replay`: כלל טהור מול הצילומים הקפואים של החלטותיו; צילום חסר אינו "אותו פסק"; מעט מדי = NOT_MEASURED.
3. `truth.lost_truth`/`settle_lost`: K1 LOST נשפט לפי מה שהמשכפל עצמו דיווח (client_done), לא לפי client_lost; ו-`oldmatch.settle` קורא לזה.

**בקרה שלילית:** ראו גוף ה-PR (החזרת `stage.py`, `memory.py`, `oldmatch.py`, `tick.py` ו-`truth.py`/`replay.py` לבסיס).
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import memory, oldmatch, replay, stage, truth

SID = "ses_4636"
MAC = "aa:bb:cc:00:00:01"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def _move(conn, rule, to):
    for step in stage.STAGES[1:stage.STAGES.index(to) + 1]:
        assert stage.advance(conn, rule, step, by="nadav", gate_state="READY")[0]


# --- 1. consult ---------------------------------------------------------------------------------------------------------


def test_a_rule_in_shadow_asks_and_the_answer_is_written_but_nothing_enforces(conn):
    assert stage.consult(conn, "T", "w1") is False
    assert memory.enrolment_counts(conn, "T") == {"asked": 1, "would_enforce": 0}
    assert conn.execute("SELECT COUNT(*) FROM brain_decisions").fetchone()[0] == 0     # asking writes no decision


def test_a_rule_that_never_asked_is_not_connected_and_is_not_zero_enforcements(conn):
    assert memory.enrolment_counts(conn, "NEVER") == {"asked": 0, "would_enforce": 0}


def test_asking_twice_about_one_unit_is_one_row_and_the_answer_is_stable(conn):
    _move(conn, "T", "CANARY_WIDE")
    first = [stage.consult(conn, "T", f"w{i}") for i in range(200)]
    again = [stage.consult(conn, "T", f"w{i}") for i in range(200)]
    assert first == again
    counts = memory.enrolment_counts(conn, "T")
    assert counts["asked"] == 200 and 60 < counts["would_enforce"] < 140               # about half (50%)


def test_the_count_of_one_rule_is_not_another_rules(conn):
    stage.consult(conn, "A", "w1")
    stage.consult(conn, "AB", "w1")
    assert memory.enrolment_counts(conn, "A")["asked"] == 1


# --- 2. replay -----------------------------------------------------------------------------------------------------------


def _decide_with_snapshot(conn, n, verdict="ALIVE", snap=True):
    sid = f"s1-{n:016d}"
    if snap:
        memory.save_snapshot(conn, {"id": sid, "rule": "T", "x": n, "taken_at": "2026-12-10T00:00:00+00:00"})
    return memory.record(conn, mode="shadow", rule="T", action="A", verdict=verdict, reason="r", snapshot=sid if snap else None)


def test_replay_counts_the_same_and_the_different_and_says_where(conn):
    for n in range(12):
        _decide_with_snapshot(conn, n)
    got = replay.replay(conn, "T", lambda s: "ALIVE" if s["x"] != 3 else "LOST")
    assert (got["same"], got["differ"], got["unreadable"], got["state"]) == (11, 1, 0, replay.DIVERGES)
    assert got["examples"][0]["was"] == "ALIVE" and got["examples"][0]["now"] == "LOST"


def test_replay_that_agrees_is_ok(conn):
    for n in range(12):
        _decide_with_snapshot(conn, n)
    assert replay.replay(conn, "T", lambda s: "ALIVE")["state"] == replay.OK


def test_a_missing_snapshot_or_a_failing_judge_is_unreadable_and_not_the_same(conn):
    for n in range(12):
        _decide_with_snapshot(conn, n)
    _decide_with_snapshot(conn, 99, snap=False)
    memory.record(conn, mode="shadow", rule="T", action="A", verdict="ALIVE", reason="r", snapshot="s1-gone")
    def boom(s):
        raise ValueError("x")
    assert replay.replay(conn, "T", boom)["unreadable"] == 14
    got = replay.replay(conn, "T", lambda s: "ALIVE")
    assert (got["same"], got["unreadable"]) == (12, 2)


def test_too_few_readable_decisions_is_not_measured_and_not_ok(conn):
    for n in range(3):
        _decide_with_snapshot(conn, n)
    assert replay.replay(conn, "T", lambda s: "ALIVE")["state"] == replay.NOT_MEASURED


# --- 3. LOST truth ---------------------------------------------------------------------------------------------------------


def _say(conn, event, mac=MAC, sid=SID):
    db.journal(conn, event, f"{event} {mac}", machine=mac, round_id=sid)


def _lost(conn, mac=MAC):
    return memory.record(conn, mode="shadow", rule="K1", action="LIVENESS", verdict="LOST", reason="r", round_id=SID,
                         entity=("machine", mac))


def _matched(conn, i):
    return conn.execute("SELECT matched FROM brain_decisions WHERE id = ?", (i,)).fetchone()["matched"]


def test_a_wave_still_running_is_not_measured(conn):
    _say(conn, "client_lost")
    assert truth.lost_truth(conn, SID, MAC) is None


def test_a_finished_wave_with_no_report_from_the_machine_confirms_the_loss(conn):
    _say(conn, "client_lost")
    _say(conn, "send_done", mac="")
    assert truth.lost_truth(conn, SID, MAC) == truth.CONFIRMED


def test_a_machine_that_reported_done_after_being_called_lost_is_a_false_alarm(conn):
    _say(conn, "client_lost")
    _say(conn, "client_done")
    _say(conn, "send_done", mac="")
    assert truth.lost_truth(conn, SID, MAC) == truth.FALSE_ALARM


def test_another_machines_report_is_not_this_machines(conn):
    _say(conn, "client_done", mac="other")
    _say(conn, "send_done", mac="")
    assert truth.lost_truth(conn, SID, MAC) == truth.CONFIRMED


def test_settle_writes_matched_from_the_truth_and_leaves_the_unmeasured_null(conn):
    a, b = _lost(conn, MAC), _lost(conn, "other")
    assert truth.settle_lost(conn, SID) == 0 and _matched(conn, a) is None            # the wave has not ended
    _say(conn, "client_done")
    _say(conn, "send_done", mac="")
    assert truth.settle_lost(conn, SID) == 2
    assert (_matched(conn, a), _matched(conn, b)) == (0, 1)


def test_oldmatch_settle_uses_the_independent_truth_for_lost_not_client_lost(conn):
    a = _lost(conn)
    _say(conn, "client_lost")                       # the old code agrees with the brain: by construction
    _say(conn, "client_done")                       # but the machine itself said it finished
    _say(conn, "send_done", mac="")
    oldmatch.settle(conn, SID)
    assert _matched(conn, a) == 0                   # before this change: 1 (client_lost matched)
