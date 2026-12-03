"""#4072 (K-REPAIR): השלמה במולטיקאסט שלא מתכנסת עוברת להורדה ישירה (HTTP) מהשרת -- המוח קובע מתי.

המקרה (VM, 23/11, `vm1113-srv`, `tc netem loss` 0.05% בשרת, שני מקלטים): החסר ירד פי ~0.7 בלבד בכל סבב (334, 215, 146, 109, 78), הגל נכשל במעבר 6 עם
"לא נשאר אף מחשב חי עם דיסק שלא נכשל", ו-`fetch={}` בכל סבב. ב-0.01% החסר ירד מהר (108, 32, 4, 1) והגל הצליח. הכרעת נדב, 30/11: השלמה במולטיקאסט שלא
מתכנסת עוברת להורדה ישירה מהשרת, והמוח קובע מתי -- כפריט בקטלוג (`K-REPAIR-FETCH`, `T-REPAIR-CONVERGE`).

- **התנאי:** אחרי סבב השלמה אחד לפחות נשאר יותר מ-`CONVERGE_RATIO` (חצי) ממה שהיה => `FETCH`. עד חצי => `CONVERGING`. הפצה ישירה (אין קובץ בשרת) ו"אין מה להשוות" אינם נשפטים.
- **צל כברירת מחדל:** `shadow` רושם `FETCH` ו"היה עובר", והסבב הבא עדיין לפי הסף הרגיל (2). רק `brain_veto_mode=enforce` מבצע: כל החסר יורד ב-HTTP.
- **הנתונים של ה-VM:** שתי הסדרות של 0.05% נשפטות `FETCH` בסבב ההשלמה הראשון, ושל 0.01% `CONVERGING` בכל סבב.

**בקרה שלילית:** `server/brain/repairrule.py`, `server/rounds/repair.py`, `server/rounds/chunksend.py` ו-`server/brain/say.py` חוזרים לבסיס (`grep -c REPAIR_CONVERGE` = 0).
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import repairrule, say, silence
from server.rounds import repair

from test_chunksend_2533 import ALL, SID, rig, wait_for   # noqa: E402,F401 -- rig is a fixture

#: הסדרות שנמדדו ב-VM (#4072), לפי סבב: כמה חתיכות חסרות בתחילתו
VM_001 = [108, 32, 4, 1]
VM_005_A = [334, 215, 146, 109, 78]
VM_005_B = [333, 238, 179, 132, 110]


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


@pytest.fixture(autouse=True)
def _fresh():
    silence.forget()
    yield
    silence.forget()


def judge(series, **kw):
    return repairrule.judge_converge(remaining=series, direct=False, machines=2, part=3, round_id="r1", **kw)


# --- טהור ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("series", [VM_005_A, VM_005_B])
def test_the_two_waves_that_failed_at_pass_6_are_judged_not_converging_from_the_first_repair_round(series):
    assert judge(series[:1]) is None, "one observation: nothing to compare to"
    for n in range(2, len(series) + 1):
        got = judge(series[:n])
        assert got.verdict == "FETCH", (n, got)
    assert "המולטיקאסט לא מתכנס" in judge(series[:2]).reason and "334" in judge(VM_005_A[:2]).reason


def test_the_wave_that_succeeded_at_001_percent_converges_in_every_round():
    assert [judge(VM_001[:n]).verdict for n in range(2, 5)] == ["CONVERGING"] * 3


def test_the_ratio_is_the_edge_between_the_two_groups():
    assert judge([100, 50]).verdict == "CONVERGING" and judge([100, 51]).verdict == "FETCH"
    assert repairrule.CONVERGE_RATIO == 0.5


@pytest.mark.parametrize("series", [[], [5], [5, 0], [0, 0]], ids=["empty", "one", "done", "nothing-missing"])
def test_nothing_to_judge_is_none_not_converging(series):
    assert judge(series) is None


def test_direct_send_has_no_file_on_the_server_so_it_is_never_judged():
    assert repairrule.judge_converge(remaining=[100, 90], direct=True, machines=2) is None
    assert repairrule.decide_converge(None, {}, 1, 100, direct=True, machines=2) == (None, False)


def test_the_reason_says_what_happens_in_shadow_and_in_enforce():
    shadow, applied = judge(VM_005_A[:2]), judge(VM_005_A[:2], applied=True)
    assert "צל" in shadow.reason and "הסבב הבא עדיין לפי הסף הרגיל" in shadow.reason and "applied=0" in shadow.evidence
    assert "יורד מעכשיו ישירות מהשרת" in applied.reason and "applied=1" in applied.evidence and "צל" not in applied.reason


def test_the_decision_remembers_the_rounds_and_replanning_a_round_does_not_add_one():
    history: dict[int, int] = {}
    kw = dict(direct=False, machines=2, round_id="r1", part=3)
    assert repairrule.decide_converge(None, history, 1, 334, **kw) == (None, False)
    call, apply = repairrule.decide_converge(None, history, 2, 215, **kw)
    assert call.verdict == "FETCH" and apply is False, "no connection = shadow"
    call, _ = repairrule.decide_converge(None, history, 2, 215, **kw)          # the same round planned again
    assert history == {1: 334, 2: 215} and call.verdict == "FETCH"


def test_the_plan_with_no_multicast_sends_every_missing_chunk_to_http_for_each_machine():
    durable = {"a": {"A1": [(0, 1), (8, 9)]}, "b": {"B1": [(0, 1), (8, 9)]}}
    usual = repair.plan(10, durable, repairs_done=1)
    assert [tuple(r) for r in usual.multicast] == [(2, 7)] and usual.fetch == {} and usual.receive == {"a", "b"}
    fetch = repair.plan(10, durable, repairs_done=1, threshold=repairrule.NO_MULTICAST)
    assert fetch.multicast == [] and fetch.receive == set()
    assert {m: [tuple(r) for r in rs] for m, rs in fetch.fetch.items()} == {"a": [(2, 7)], "b": [(2, 7)]}


def test_gap_count_is_the_union_over_the_live_disks_and_skips_what_the_plan_failed():
    durable = {"a": {"A1": [(0, 4)]}, "b": {"B1": [(0, 6)], "B2": [(0, 9)]}}
    assert repair.gap_count(10, durable) == 5                                   # 5-9 missing for a; 7-9 for b
    assert repair.gap_count(10, durable, skip={("a", "A1")}) == 3
    assert repair.gap_count(10, {}) == 0


# --- המנוע ----------------------------------------------------------------------------------------------------------------------


def decisions(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM brain_decisions WHERE rule = 'K-REPAIR' AND action = 'REPAIR_CONVERGE' ORDER BY id")]


def plans(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM brain_decisions WHERE rule = 'K-REPAIR' AND action = 'REPAIR_PLAN' ORDER BY id")]


def _first_two_rounds(rig, conn, mode, second_round):
    """שני מחשבים מפספסים את אותן 8 חתיכות (0-7) במעבר הראשון. `second_round`: מה כל אחד מהם מחזיק בסוף סבב ההשלמה הראשון."""
    db.set_setting(conn, "brain_veto_mode", mode)
    rig.members = ["a", "b"]
    engine = rig.make()
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    rig.tell("a", 1, "ended", {"A1": [[8, 9]]})
    assert rig.ask("b", 1, {"B1": [[8, 9]]}) == {"ok": True, "action": "receive", "pass": 2}
    for mac in rig.members:
        rig.tell(mac, 2, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    assert rig.runner.lists[1] == "0-7", "the first repair round is the usual multicast of what both lack"
    rig.tell("a", 2, "ended", {"A1": second_round})
    return engine, rig.ask("b", 2, {"B1": second_round})


def test_shadow_records_that_it_would_fetch_and_the_next_round_is_still_multicast(rig, conn):
    engine, answer = _first_two_rounds(rig, conn, "shadow", [[0, 1], [8, 9]])          # 8 -> 6: 75%
    assert answer == {"ok": True, "action": "receive", "pass": 3}, "shadow: the plan did not change"
    for mac in rig.members:
        rig.tell(mac, 3, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 3) and rig.runner.lists[2] == "2-7", "a third multicast pass of what both still lack"
    assert wait_for(lambda: len(decisions(conn)) == 1)
    [d] = decisions(conn)
    assert (d["verdict"], d["mode"], d["entity_kind"], d["entity_key"], d["point"]) == ("FETCH", "shadow", "round", SID, "S10/S11/S12")
    assert "remaining=8,6" in d["evidence_json"] and "applied=0" in d["evidence_json"] and "צל" in d["reason"]
    assert wait_for(lambda: decisions(conn)[0]["outcome"] is not None), "settled"
    assert "multicast_min=2" in plans(conn)[-1]["evidence_json"]


def test_enforce_sends_every_missing_chunk_to_http_instead_of_another_multicast_round(rig, conn):
    engine, answer = _first_two_rounds(rig, conn, "enforce", [[0, 1], [8, 9]])
    assert answer == {"ok": True, "action": "fetch", "pass": 3, "ranges": [[2, 7]]}, answer
    assert rig.ask("a", 2, {"A1": [[0, 1], [8, 9]]}) == {"ok": True, "action": "fetch", "pass": 3, "ranges": [[2, 7]]}
    assert len(rig.runner.commands) == 2, "no third multicast pass"
    assert wait_for(lambda: len(decisions(conn)) == 1)
    [d] = decisions(conn)
    assert d["verdict"] == "FETCH" and d["mode"] == "enforce" and "applied=1" in d["evidence_json"] and "יורד מעכשיו ישירות" in d["reason"]
    assert wait_for(lambda: "multicast_min=none" in plans(conn)[-1]["evidence_json"])
    rig.tell("a", 3, "ended", {"A1": ALL})
    assert rig.ask("b", 3, {"B1": ALL})["action"] == "done"
    assert rig.ask("a", 3, {"A1": ALL})["action"] == "done"
    assert wait_for(lambda: engine.status()["state"] == "done")
    assert engine.status()["fetched_chunks"] == 12 and len(rig.runner.commands) == 2, "the whole completion was HTTP"


def test_a_round_that_shrinks_enough_is_converging_and_stays_multicast_even_in_enforce(rig, conn):
    engine, answer = _first_two_rounds(rig, conn, "enforce", [[0, 6], [8, 9]])        # 8 -> 1: 12%
    assert answer == {"ok": True, "action": "receive", "pass": 3}
    assert wait_for(lambda: len(decisions(conn)) == 1)
    [d] = decisions(conn)
    assert d["verdict"] == "CONVERGING" and "applied=1" in d["evidence_json"]


def test_off_decides_and_records_nothing_and_never_changes_the_plan(rig, conn):
    engine, answer = _first_two_rounds(rig, conn, "off", [[0, 1], [8, 9]])
    assert answer == {"ok": True, "action": "receive", "pass": 3}
    for mac in rig.members:
        rig.tell(mac, 3, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 3), "the third multicast pass went out: the plan was not touched"
    assert decisions(conn) == [] and plans(conn) == []


def test_the_rule_is_registered_where_the_console_and_the_catalog_look_for_it():
    assert repairrule.CONVERGE_ACTION in say.ACTION_HE and {"CONVERGING", "FETCH"} <= set(say.VERDICT_HE)
    line = say.line_he({"entity_kind": "round", "entity_key": "r1", "action": "REPAIR_CONVERGE", "verdict": "FETCH", "reason": "x",
                        "mode": "shadow", "rule": "K-REPAIR"})
    assert "צל: רק נרשם" in line and "ביצע" not in line, "K-REPAIR executes in shadow, this action does not"
