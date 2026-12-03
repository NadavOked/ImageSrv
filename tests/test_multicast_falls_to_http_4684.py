"""#4684 (מעבדת VM, 03/12): בגל עם שני מקלטים כל אובדן חבילות (0.1%-5%) הכשיל את כל הגל ומחק את כל הדיסקים.

השורש: חתיכה שחסרה ל-2 מחשבים ומעלה חוזרת במולטיקאסט (`repairrule.MULTICAST_MIN`), וחתיכה של 4MiB היא כ-3,000 חבילות, ולכן שידור חוזר לאותה
רשת נכשל שוב ושוב. אין שום מעבר ל-HTTP: 6 מעברים על אותן 4 חתיכות, `send_failed`. עם מקלט אחד החתיכה עוברת ל-HTTP ("אצלו היא לבדה") והסבב מצליח.

התיקון: `repairrule.MULTICAST_ROUNDS` (1) סבבי השלמה במולטיקאסט; חתיכה שעדיין חסרה אחריו חוזרת לכל מחשב שחסר לו ב-HTTP.

**בקרה שלילית:** על `repair.py` ו-`repairrule.py` של הבסיס (בלי `for_round`) הטסטים נופלים על ערך: `plan.multicast == [(5, 6)]` במקום `[]`, והתשובה
`receive` במקום `fetch`. **לא נבדק כאן:** הרשת האמיתית (netem), מעבדת ה-VM; ראו גוף ה-PR.
"""

from __future__ import annotations

import pytest

from server.brain import repairrule
from server.rounds import repair

pytest.importorskip("fastapi")

from test_chunksend_2533 import ALL, rig, wait_for   # noqa: E402,F401 -- rig is a fixture

#: שני משכפלים שאיבדו את אותן חתיכות 5-6 מתוך 10 (המעבדה: אותן 4 חתיכות שוב ושוב)
LOST = [(0, 4), (7, 9)]


def _two_machines():
    return {"a": {"A1": list(LOST)}, "b": {"B1": list(LOST)}}


def test_first_repair_round_is_multicast_and_the_second_is_http_for_every_machine_that_lacks():
    first = repair.plan(10, _two_machines(), repairs_done=0)
    assert first.multicast == [(5, 6)] and first.receive == {"a", "b"} and first.fetch == {}
    again = repair.plan(10, _two_machines(), repairs_done=repairrule.MULTICAST_ROUNDS)
    assert again.multicast == [] and again.receive == set()
    assert again.fetch == {"a": [(5, 6)], "b": [(5, 6)]}
    assert not again.done and again.failed == {}


def test_the_http_round_covers_what_each_machine_lacks_not_only_the_shared_chunks():
    durable = {"a": {"A1": [(0, 4), (7, 9)]}, "b": {"B1": [(0, 4), (8, 9)]}, "c": {"C1": [(0, 9)]}}      # a lacks 5-6, b lacks 5-7
    plan = repair.plan(10, durable, repairs_done=1)
    assert plan.multicast == [] and plan.fetch == {"a": [(5, 6)], "b": [(5, 7)]}


@pytest.mark.parametrize("done", [1, 2, 4])
def test_it_stays_http_until_the_cap_and_the_cap_still_fails_the_disk_by_name(done):
    plan = repair.plan(10, _two_machines(), repairs_done=done)
    assert plan.multicast == [] and set(plan.fetch) == {"a", "b"}
    capped = repair.plan(10, _two_machines(), repairs_done=repairrule.MAX_ROUNDS)
    assert set(capped.failed) == {("a", "A1"), ("b", "B1")} and capped.done


def test_a_direct_distribution_has_no_file_to_fetch_from_so_it_stays_multicast():
    plan = repair.plan(10, _two_machines(), repairs_done=3, threshold=repairrule.threshold(True))
    assert plan.multicast == [(5, 6)] and plan.fetch == {}


def test_the_brain_rule_names_the_effective_threshold():
    assert repairrule.for_round(2, 0) == 2
    assert repairrule.for_round(2, repairrule.MULTICAST_ROUNDS) == repairrule.NEVER
    assert repairrule.for_round(1, 9) == 1


def test_the_recorded_evidence_says_there_is_no_multicast_in_the_http_round():
    plan = repair.plan(10, _two_machines(), repairs_done=1)
    first = repairrule.judge_plan(plan=repair.plan(10, _two_machines(), repairs_done=0), repairs_done=0, direct=False, machines=2)
    second = repairrule.judge_plan(plan=plan, repairs_done=1, direct=False, machines=2)
    assert "multicast_min=2" in first.evidence and "multicast_min=never" in second.evidence
    assert "multicast_chunks=0" in second.evidence


def test_two_receivers_that_lose_the_same_chunks_again_complete_over_http_instead_of_failing_the_wave(rig):
    """#4684 end to end through the engine: the same two chunks are lost on both machines in the first pass AND in the re-broadcast."""
    engine = rig.make()
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    lost = [[0, 4], [7, 9]]
    rig.tell("a", 1, "ended", {"A1": ALL})
    rig.tell("b", 1, "ended", {"B1": lost})
    assert rig.ask("c", 1, {"C1": lost}) == {"ok": True, "action": "receive", "pass": 2}
    assert rig.ask("b", 1, {"B1": lost}) == {"ok": True, "action": "receive", "pass": 2}
    for mac in ("b", "c"):
        rig.tell(mac, 2, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    assert rig.runner.lists[1] == "5-6"                                      # the one multicast repair round

    # the re-broadcast was lost again, on both
    rig.tell("b", 2, "ended", {"B1": lost})
    assert rig.ask("c", 2, {"C1": lost}) == {"ok": True, "action": "fetch", "pass": 3, "ranges": [[5, 6]]}
    assert rig.ask("b", 2, {"B1": lost}) == {"ok": True, "action": "fetch", "pass": 3, "ranges": [[5, 6]]}

    assert rig.ask("b", 3, {"B1": ALL})["action"] == "done"
    assert rig.ask("c", 3, {"C1": ALL})["action"] == "done"
    assert rig.ask("a", 1, {"A1": ALL})["action"] == "done"
    assert wait_for(lambda: engine.status()["state"] == "done")
    assert len(rig.runner.commands) == 2                                     # no third multicast
    assert rig.named("send_failed") == [] and len(rig.named("send_done")) == 1
    assert engine.status()["multicast_chunks"] == 2 and engine.status()["fetched_chunks"] == 4
