"""#3321 (נדב 10/12: ``matched`` ריק כמעט בכל הצל): הגדרת "התאמה לקוד הישן" ל-K10, K-REPAIR ו-K11, ו-``matched`` שנכתב ל-``brain_decisions``.

כל הגדרה משווה את פסק המוח למה שהקוד הישן **עשה בפועל** (מצב הסבב, סבב ההשלמה שהורץ, מה שהסוכן כתב), ולא למה שהמוח עצמו קרא:

- **K10** (`roundend.old_match`): ``CLOSE`` מול סבב שנסגר/נכשל; ``HELD_WAVE`` מול המתנה, כישלון או גל שיצא לדרך; ``WAKE/DEFER`` -- אין הגדרה (None).
- **K-REPAIR** (`repairrule.old_match`/`settle`): ``PLAN`` מול סבב ההשלמה הבא שהקוד הישן הריץ ורשם; ``DONE``/``EXHAUSTED`` -- None (נגזרים מאותו `plan`).
  עצמאית: מחליפה את הזוג ``client_failed`` של `oldmatch.PAIRS` (``independent=False``).
- **K11** (`resume.old_match`): פסק ``RESUME``/``RESTART`` מול הסוכן שבצל כותב מחדש תמיד; ב-enforce -- None.

**בקרה שלילית:** `server/brain/roundend.py`, `server/brain/repairrule.py`, `server/brain/resume.py`, `server/brain/memory.py` ו-`server/rounds/chunksend.py` חוזרים לבסיס.
הטסטים כאן נכשלים בהתנהגות (`matched` נשאר NULL או שגוי), ולא ב-import: `old_match` נקרא דרך `getattr` ו-`matched` נקרא מה-DB.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from server import db  # noqa: E402
from server.brain import memory, repairrule, resume, roundend, silence, veto  # noqa: E402
from test_chunksend_2533 import ALL, rig, wait_for  # noqa: E402,F401 -- rig is a fixture


@pytest.fixture()
def conn(tmp_path):
    roundend.forget()
    veto.forget()
    silence.forget()
    resume._candidates.clear()
    resume._decided.clear()
    c = db.connect(tmp_path / "imagesrv.db")
    yield c
    roundend.forget()
    veto.forget()
    silence.forget()


def C(mac="aa", name="משכפל 1", fresh=True, held=False, joined=False, why=""):
    return roundend.Cloner(mac=mac, name=name, fresh=fresh, held=held, joined=joined, why=why)


def matched_of(conn, rule, action=None, round_id=None):
    rows = [d for d in memory.decisions(conn, rule=rule, round_id=round_id, limit=200) if action is None or d["action"] == action]
    assert len(rows) == 1, rows
    return rows[0]["matched"]


def _room_round(conn, *, state, wave=None, failed_reason=None, rid="r1"):
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("INSERT OR REPLACE INTO room_rounds (id, image_id, target_drives, state, wave_session_id, opened_by, created_at, failed_reason)"
                 " VALUES (?, 'img_a', 1, ?, ?, 'x', '2026-12-10T10:00:00+00:00', ?)", (rid, state, wave, failed_reason))
    conn.commit()


# --- K10: הפונקציה הטהורה -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("action,verdict,old,want", [
    ("ROUND_END", "CLOSE", "ENDED", True), ("ROUND_END", "CLOSE", "WAITED", False),
    ("ROUND_END", "CLOSE", "STARTED", False), ("ROUND_END", "CLOSE", "CARRIED_ON", False),
    ("HELD_WAVE", "WAIT", "WAITED", True), ("HELD_WAVE", "WAIT", "ENDED", False), ("HELD_WAVE", "WAIT", "STARTED", None),
    ("HELD_WAVE", "START_WITHOUT", "STARTED", True), ("HELD_WAVE", "START_WITHOUT", "WAITED", False),
    ("HELD_WAVE", "START_WITHOUT", "ENDED", False),
])
def test_k10_old_match_table(action, verdict, old, want):
    assert roundend.old_match(action, verdict, old) is want


@pytest.mark.parametrize("old", ["ENDED", "WAITED", "STARTED", "CARRIED_ON", None, "garbage"])
def test_k10_a_swallowed_wol_has_no_definition_and_an_unread_round_is_not_measured(old):
    assert roundend.old_match("WAKE", "DEFER", old) is None
    assert roundend.old_match("ROUND_END", "CLOSE", None) is None
    assert roundend.old_match("ROUND_END", "CLOSE", "garbage") is None
    assert roundend.old_match("HELD_WAVE", "WAIT", None) is None


# --- K10: נכתב ל-DB בנתיב האמיתי (observe + settle) ------------------------------------------------------------------------------------


def _close_row(conn, wave="w1"):
    # #5213 (main): K10 closes only once the wave is older than the window the old code gives a held cloner (`silence.rewake_limit_s`)
    roundend.observe(conn, round_id="r1", wave_id=wave, cloners=[C(held=True)], end_s=20, wave_age_s=silence.rewake_limit_s() + 1)


def test_k10_close_matches_when_the_old_code_failed_the_round(conn):
    _close_row(conn)
    _room_round(conn, state="failed", wave="w1", failed_reason="לא חזר")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "ROUND_END") == 1


def test_k10_close_does_not_match_when_the_old_code_started_the_wave_anyway(conn):
    _close_row(conn)
    _room_round(conn, state="active", wave="w1")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "ROUND_END") == 0


def test_k10_close_does_not_match_when_the_old_code_opened_another_wave(conn):
    _close_row(conn)
    _room_round(conn, state="active", wave="w2")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "ROUND_END") == 0


def test_k10_close_does_not_match_when_the_held_cloner_came_back_and_the_old_code_kept_waiting(conn):
    _close_row(conn)
    roundend.observe(conn, round_id="r1", wave_id="w1", cloners=[C(held=False, joined=True)], end_s=20)
    assert matched_of(conn, "K10", "ROUND_END") == 0


def test_k10_a_round_that_was_not_read_is_not_measured_not_a_mismatch(conn):
    _close_row(conn)                                   # there is no room_rounds row
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "ROUND_END") is None


def _held(conn, verdict_others_joined, wave="w1"):
    others = C(mac="bb", name="משכפל 2", joined=verdict_others_joined)
    roundend.observe(conn, round_id="r1", wave_id=wave, cloners=[C(held=True, why="sdb: x"), others], end_s=20)


def test_k10_wait_matches_when_the_held_cloner_joined_after_the_old_code_waited(conn):
    _held(conn, False)
    roundend.observe(conn, round_id="r1", wave_id="w1", cloners=[C(joined=True), C(mac="bb", name="משכפל 2", joined=True)], end_s=20)
    assert matched_of(conn, "K10", "HELD_WAVE") == 1


def test_k10_wait_does_not_match_when_the_old_code_failed_the_round(conn):
    _held(conn, False)
    _room_round(conn, state="failed", wave="w1", failed_reason="תקרת WoL")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "HELD_WAVE") == 0


def test_k10_wait_is_not_measured_when_the_wave_started_because_the_others_may_have_joined(conn):
    _held(conn, False)
    _room_round(conn, state="active", wave="w1")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "HELD_WAVE") is None


def test_k10_start_without_matches_only_when_the_wave_really_started_without_it(conn):
    _held(conn, True)
    _room_round(conn, state="active", wave="w1")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "HELD_WAVE") == 1


def test_k10_start_without_does_not_match_when_the_old_code_failed_the_round_or_waited_for_it(conn):
    _held(conn, True)
    _room_round(conn, state="failed", wave="w1")
    roundend.settle(conn, None)
    assert matched_of(conn, "K10", "HELD_WAVE") == 0


def test_k10_start_without_does_not_match_when_the_cloner_joined_after_the_old_code_waited(conn):
    _held(conn, True)
    roundend.observe(conn, round_id="r1", wave_id="w1", cloners=[C(joined=True), C(mac="bb", name="משכפל 2", joined=True)], end_s=20)
    assert matched_of(conn, "K10", "HELD_WAVE") == 0


def test_k10_a_cloner_that_is_no_longer_held_is_not_a_decision_of_the_old_code(conn):
    _held(conn, False)
    roundend.observe(conn, round_id="r1", wave_id="w1", cloners=[C(held=False, joined=False), C(mac="bb", name="משכפל 2")], end_s=20)
    assert matched_of(conn, "K10", "HELD_WAVE") is None


def test_k10_wake_defer_is_never_measured_even_when_the_cloner_joined(conn):
    roundend.observe(conn, round_id="r1", wave_id="w1",
                     cloners=[roundend.Cloner(mac="aa", name="משכפל 1", fresh=True, held=False, joined=False, done_gap_s=5.0)], end_s=20)
    roundend.observe(conn, round_id="r1", wave_id="w1",
                     cloners=[roundend.Cloner(mac="aa", name="משכפל 1", fresh=True, held=False, joined=True, done_gap_s=5.0)], end_s=20)
    row = [d for d in memory.decisions(conn, rule="K10", limit=10) if d["action"] == "WAKE"]
    assert len(row) == 1 and row[0]["outcome_state"] == "closed" and row[0]["matched"] is None


# --- K-REPAIR -----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("verdict,ran,want", [
    ("PLAN", True, True), ("PLAN", False, False), ("PLAN", None, None),
    ("DONE", True, None), ("DONE", False, None), ("EXHAUSTED", True, None), ("EXHAUSTED", False, None), ("UNDECIDED", True, None),
])
def test_k_repair_old_match_table(verdict, ran, want):
    assert repairrule.old_match(verdict, ran) is want


def _plan(*, done=False, receive=("a",), multicast=((0, 3),), failed=None):
    return SimpleNamespace(multicast=list(multicast), fetch={}, receive=list(receive), failed=failed or {}, slow={}, done=done)


def _record(conn, plan, rnd, part=3, wave="ses1"):
    repairrule.record_plan(conn, plan, repairs_done=rnd - 1, direct=False, machines=2, round_id=wave, part=part)


def test_k_repair_a_plan_the_old_code_carried_out_matches_and_the_last_round_is_not_measured(conn):
    _record(conn, _plan(), 1)                                      # PLAN, round 1
    _record(conn, _plan(done=True, receive=(), multicast=()), 2)   # the old code ran round 2: it found nothing to do (DONE)
    assert repairrule.settle(conn, "ses1") == 1
    rows = {r["verdict"]: r["matched"] for r in memory.decisions(conn, rule="K-REPAIR", limit=10)}
    assert rows == {"PLAN": 1, "DONE": None}


def test_k_repair_a_plan_the_old_code_never_ran_does_not_match(conn):
    _record(conn, _plan(), 1)                                      # PLAN, and the wave ended with no round 2
    assert repairrule.settle(conn, "ses1") == 1
    assert memory.decisions(conn, rule="K-REPAIR", limit=10)[0]["matched"] == 0


def test_k_repair_rounds_are_matched_per_partition(conn):
    _record(conn, _plan(), 1, part=1)
    _record(conn, _plan(), 1, part=3)
    _record(conn, _plan(done=True, receive=(), multicast=()), 2, part=3)     # only partition 3 got a second round
    repairrule.settle(conn, "ses1")
    got = {next(e for e in r["evidence"] if e.startswith("part=")): r["matched"] for r in memory.decisions(conn, rule="K-REPAIR", limit=10)
           if r["verdict"] == "PLAN"}
    assert got == {"part=1": 0, "part=3": 1}


def test_k_repair_an_exhausted_disk_is_not_measured_and_a_settled_row_is_not_overwritten(conn):
    failed = {("aa", "S1"): f"{repairrule.EXHAUSTED_PREFIX} 5 ניסיונות"}
    _record(conn, _plan(failed=failed), 6)
    _record(conn, _plan(), 1, part=9)
    conn.execute("UPDATE brain_decisions SET matched = 1 WHERE verdict = 'PLAN'")
    conn.commit()
    repairrule.settle(conn, "ses1")
    rows = {r["verdict"]: r["matched"] for r in memory.decisions(conn, rule="K-REPAIR", limit=10)}
    assert rows == {"EXHAUSTED": None, "PLAN": 1}                  # PLAN stays 1 (the plan of part 9 was never followed: 0 would be the new answer)


def test_k_repair_settle_never_raises_and_does_nothing_without_a_wave_or_connection(conn):
    assert repairrule.settle(None, "ses1") == 0 and repairrule.settle(conn, None) == 0 and repairrule.settle(conn, "unknown") == 0
    assert repairrule.settle(object(), "ses1") == 0               # not a connection: the end of the wave is not stopped


def test_k_repair_the_engine_matches_its_first_plan_at_the_end_of_the_wave(rig, conn):
    """הנתיב האמיתי: `ChunkEngine` רושם את התוכנית של כל סבב, ו-`settle` לפני `send_done` ממלא `matched` ל-PLAN של הסבב הראשון (שהקוד הישן אכן המשיך אליו)."""
    engine = rig.make()
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    rig.tell("a", 1, "ended", {"A1": ALL})
    rig.tell("b", 1, "ended", {"B1": [[0, 4], [7, 9]]})
    rig.ask("c", 1, {"C1": [[0, 4], [7, 8]]})
    for mac in ("b", "c"):
        rig.tell(mac, 2, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    rig.tell("b", 2, "ended", {"B1": ALL})
    rig.ask("c", 2, {"C1": [[0, 8]]})
    rig.ask("c", 3, {"C1": ALL})
    rig.ask("a", 1, {"A1": ALL})
    rig.ask("b", 2, {"B1": ALL})
    assert wait_for(lambda: engine.status()["state"] == "done")

    def settled():
        rows = memory.decisions(conn, rule="K-REPAIR", limit=20)
        return rows and any(r["matched"] is not None for r in rows)
    assert wait_for(settled), "matched was never written at the end of the wave"
    plans = memory.decisions(conn, rule="K-REPAIR", limit=50)
    assert {r["verdict"]: r["matched"] for r in plans if r["action"] == "REPAIR_PLAN"} == {"PLAN": 1, "DONE": None}
    assert all(r["matched"] is None for r in plans if r["action"] == "REPAIR_ANSWER"), "the answers to the cloners are decided by the brain and executed as they are"


# --- K11 ----------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("enforced,verdict,want", [
    (False, "RESTART", True), (False, "RESUME", False), (True, "RESTART", None), (True, "RESUME", None),
    (False, "UNDECIDED", None), (False, "", None),
])
def test_k11_old_match_table(enforced, verdict, want):
    assert resume.old_match(enforced, verdict) is want


def _answer(conn, *, serial="S1", written=None):
    from test_brain_resume_2528 import MANIFEST, SIZE
    return resume.answer(conn, session_id="ses_x", image_id="img_aaaaaa", manifest=MANIFEST,
                         targets=[{"serial": serial, "size_bytes": SIZE, "read_mbps": 10, "read_bytes": 299 * 10_000_000}])


def test_k11_the_shadow_row_of_an_unmeasured_disk_matches_the_old_code_that_rewrites(conn):
    out = _answer(conn)
    assert out[0]["verdict"] == "restart" and out[0]["enforced"] is False
    [d] = memory.decisions(conn, rule="K11", limit=10)
    assert (d["verdict"], d["matched"]) == ("RESTART", 1)          # no ledger: the brain says restart, and the old code restarts


def test_k11_a_brain_that_would_resume_while_the_old_code_rewrites_is_a_mismatch(conn):
    from test_brain_resume_2528 import MAC, _interrupted
    _interrupted(conn)
    resume.snapshot(conn, {"id": "ses_1", "image_id": "img_aaaaaa"}, [MAC])
    out = _answer(conn)
    assert out[0]["verdict"] == "resume" and out[0]["enforced"] is False
    [d] = memory.decisions(conn, rule="K11", limit=10)
    assert (d["verdict"], d["matched"]) == ("RESUME", 0)


def test_k11_in_enforce_there_is_no_old_code_to_compare_with(conn):
    from server.db import set_setting
    set_setting(conn, resume.SETTING, "enforce")
    _answer(conn)
    [d] = memory.decisions(conn, rule="K11", limit=10)
    assert d["matched"] is None
