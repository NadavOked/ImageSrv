"""#3321 (אפיק #3653): הגדרת "התאמה לקוד הישן" ל-K5 (ROUTE, LEASE), B3669b, B24 (K10/LINE_POWER) ו-B43, והחיבור שלה ל-`brain_decisions.matched`.

הכלל של כולן: **משווים למה שהקוד הישן עשה בפועל** (הסטטוס שנשלח לסוכן, הדרך שהמנוע אמר שהריץ, מי שהצטרף לגל, מצב היעד שהסוכן דיווח),
ולא לחישוב חוזר של המוח. ``None`` (לא נמדד) אינו התאמה ואינו אי-התאמה.

**בקרה שלילית:** הטסטים קוראים פונקציות חדשות (`route_matches`, `space_matches`, ...), ולכן עם הקבצים בבסיס הם נופלים על `AttributeError` --
זו אינה בקרה. הבקרה היא מוטציה של ההשוואה עצמה (`ship.py --mutate`), שבה הטסטים נופלים על הערך של `matched`.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import ingest, integrity as I, line, memory, route, veto

from test_brain_route_3064 import FakeBudget, FakeChunk, _ledger, _rows, conn  # noqa: F401 -- conn is a fixture


# --- K5: הדרך ----------------------------------------------------------------------------------------------------


def test_the_route_the_engine_ran_is_read_from_its_own_report():
    assert route.old_route("W-1 p3 round=2 multicast=5 to 2 fetch={}") == route.MULTICAST
    assert route.old_route("W-1 p3 round=2 multicast=0 to 0 fetch={'a': 5}") == route.HTTP
    assert route.old_route("garbage") is None and route.old_route(None) is None, "דיווח שלא נקרא אינו 'HTTP'"


@pytest.mark.parametrize("verdict,route_,detail,want", [
    (route.TAIL, route.HTTP, "multicast=0 to 0 fetch={'a': 5}", True),
    (route.TAIL, route.HTTP, "multicast=5 to 2 fetch={}", False),         # המוח אמר HTTP, הקוד הישן שידר
    (route.MULTICAST, route.MULTICAST, "multicast=5 to 2 fetch={}", True),
    (route.MULTICAST, route.MULTICAST, "multicast=0 to 0 fetch={'a': 5}", False),
    (route.HTTP, route.HTTP, "multicast=0 to 0 fetch={'a': 5}", True),
    (route.BAND, "TODAY", "multicast=5 to 2 fetch={}", None),               # לא הוכרע: אין בחירה להשוות
    (route.BAND, route.HTTP, "multicast=0 to 0 fetch={}", None),            # גם כשהיסטרזיס משאיר דרך
    (route.GUARD, route.MULTICAST, "multicast=5 to 2 fetch={}", None),      # 'אין HTTP חדש' אינו בחירה בין שתי הדרכים
    (route.TAIL, route.HTTP, "unread", None),                              # דיווח המנוע לא נקרא
    (route.TAIL, route.HTTP, None, None),
])
def test_route_match_is_the_brains_route_against_the_one_the_old_code_ran(verdict, route_, detail, want):
    assert route.route_matches(verdict, route_, detail) is want


def _track(conn, clock):
    return route.Tracker(conn, chunk=FakeChunk(), budget=FakeBudget(), mode=lambda: "shadow", clock=lambda: clock[0], started=0.0)


def test_a_route_that_matches_is_written_as_one(conn):
    _ledger(conn, "a", "A1", [[0, 4]])                     # a lacks 5-9 alone: the brain says a small HTTP tail
    _ledger(conn, "b", "B1", [[0, 9]])
    _track(conn, [1000.0]).on_event("chunk_repair", "W-1 p3 round=2 multicast=0 to 0 fetch={'a': 5}", "W-1")
    [row] = _rows(conn, route.ROUTE)
    assert row["verdict"] == route.TAIL and row["matched"] == 1, row


def test_a_route_the_old_code_ran_differently_is_written_as_zero(conn):
    _ledger(conn, "a", "A1", [[0, 4]])
    _ledger(conn, "b", "B1", [[0, 9]])
    _track(conn, [1000.0]).on_event("chunk_repair", "W-1 p3 round=2 multicast=5 to 2 fetch={}", "W-1")   # the engine multicast anyway
    [row] = _rows(conn, route.ROUTE)
    assert row["verdict"] == route.TAIL and row["matched"] == 0, row


def test_an_unread_engine_report_leaves_the_route_unmeasured_not_zero(conn):
    _ledger(conn, "a", "A1", [[0, 4]])
    _ledger(conn, "b", "B1", [[0, 9]])
    _track(conn, [1000.0]).on_event("chunk_repair", "W-1 p3 round=2", "W-1")
    [row] = _rows(conn, route.ROUTE)
    assert row["matched"] is None, row


# --- K5: החוזה ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("took,lease,left,want", [
    (12.0, 300.0, 0, True), (300.0, 300.0, 0, True),
    (400.0, 300.0, 0, False),        # הקוד הישן נתן להורדה להסתיים אחרי 400 ש', והחוזה היה מכשיל אותה ב-300
    (12.0, 300.0, 3, None),          # נגמרה עם חתיכות חסרות: אין ראיה שהקוד הישן "הצליח" בה
    (12.0, 300.0, None, None),       # לא נקרא כמה חסר
    (-1.0, 300.0, 0, None), (12.0, 0.0, 0, None),
])
def test_lease_match_pure(took, lease, left, want):
    assert route.lease_matches(took, lease, left) is want


def _lease_run(conn, took_s, final_ranges):
    _ledger(conn, "a", "A1", [[0, 4]])
    _ledger(conn, "b", "B1", [[0, 9]])
    clock = [1000.0]
    t = _track(conn, clock)
    t.on_event("chunk_repair", "W-1 p3 round=2 multicast=0 to 0 fetch={'a': 5}", "W-1")
    _ledger(conn, "a", "A1", final_ranges)
    clock[0] += took_s
    t.on_pass("W-1", "a", {"part": 3, "pass": 2, "state": "ended"})
    [lease] = _rows(conn, route.LEASE)
    return lease


def test_a_download_that_finished_inside_the_lease_matches(conn):
    assert _lease_run(conn, 12.0, [[0, 9]])["matched"] == 1


def test_a_download_the_old_code_let_run_past_the_lease_does_not_match(conn):
    assert _lease_run(conn, 400.0, [[0, 9]])["matched"] == 0


def test_a_download_that_ended_with_chunks_missing_is_not_measured(conn):
    assert _lease_run(conn, 12.0, [[0, 7]])["matched"] is None


# --- B3669b: מקום בשרת ------------------------------------------------------------------------------------------


def _space_conn(tmp_path):
    return db.connect(tmp_path / "space.db")


def _space_rows(c):
    return memory.decisions(c, rule=ingest.RULE_SPACE, limit=20)


def test_space_match_compares_the_status_the_old_code_returned():
    ok = ingest.Space("ok", "x")
    assert ingest.space_matches(ok, ("ok", "ignored wording")) is True
    assert ingest.space_matches(ok, ("refused", "x")) is False
    assert ingest.space_matches(ingest.Space("unchecked", "x"), ["unchecked", "x"]) is True


@pytest.mark.parametrize("legacy", [("weird", "x"), "ok", None, ("ok",), 7])
def test_space_match_with_an_answer_the_agent_does_not_know_is_not_measured(legacy):
    assert ingest.space_matches(ingest.Space("ok", "x"), legacy) is None


def test_the_space_row_carries_one_when_the_old_answer_is_the_same(tmp_path):
    c = _space_conn(tmp_path)
    ingest.space_shadow(c, "t1", ("ok", "x"), used=1, free=100, keep=0, missing=[])
    assert [r["matched"] for r in _space_rows(c)] == [1]


def test_the_space_row_carries_zero_when_the_old_code_answered_differently(tmp_path):
    c = _space_conn(tmp_path)
    ingest.space_shadow(c, "t1", ("refused", "x"), used=1, free=100, keep=0, missing=[])      # the brain says ok from the same inputs
    [row] = _space_rows(c)
    assert row["verdict"] == "PROCEED" and row["matched"] == 0, row


def test_an_unknown_old_status_leaves_the_space_row_unmeasured(tmp_path):
    c = _space_conn(tmp_path)
    ingest.space_shadow(c, "t1", ("???", "x"), used=1, free=100, keep=0, missing=[])
    assert [r["matched"] for r in _space_rows(c)] == [None]


def test_the_matched_value_of_the_space_row_is_not_written_when_the_brain_is_off(tmp_path):
    c = _space_conn(tmp_path)
    db.set_setting(c, veto.SETTING, "off")
    assert ingest.space_shadow(c, "t1", ("ok", "x"), used=1, free=100, keep=0, missing=[]) is None
    assert _space_rows(c) == []


# --- B24 (K10 / LINE_POWER): מי נשאר דלוק ---------------------------------------------------------------------


def _c(n, drawers=3):
    return line.Cloner(mac=f"aa:00:00:00:00:{n:02d}", name=f"משכפל-{n}", number=n, drawers=drawers)


def _power_rows(c):
    return [d for d in memory.decisions(c, rule=line.RULE_POWER, limit=20) if d["action"] == line.POWER]


def _two_waves(tmp_path, cloners, joined_second):
    c = db.connect(tmp_path / "line.db")
    line.forget()
    line.after_wave(c, round_id="R1", wave_id="W1", remaining=2, cloners=cloners, joined={cl.mac for cl in cloners})
    line.after_wave(c, round_id="R1", wave_id="W2", remaining=0, cloners=cloners, joined=joined_second)
    return _power_rows(c)


def test_power_match_pure():
    assert line.power_matches(line.KEEP, ["משכפל-1"], {"משכפל-1"}) is True
    assert line.power_matches(line.KEEP, ["משכפל-1"], {"משכפל-1", "משכפל-2"}) is False
    assert line.power_matches(line.UNDECIDED, [], set()) is None, "'לא הוכרע' אינו 'אף משכפל לא נשאר'"


def test_the_machines_that_joined_the_next_wave_are_what_the_brain_said_is_a_match(tmp_path):
    cloners = [_c(n) for n in (1, 2, 3)]
    [row] = _two_waves(tmp_path, cloners, {cloners[0].mac})
    assert row["verdict"] == line.KEEP and row["matched"] == 1, row


def test_a_next_wave_with_more_machines_than_the_brain_kept_is_a_mismatch(tmp_path):
    cloners = [_c(n) for n in (1, 2, 3)]
    [row] = _two_waves(tmp_path, cloners, {cloners[0].mac, cloners[1].mac})                 # the old code kept 2 lit; the brain: only 1
    assert row["matched"] == 0, row


def test_an_undecided_power_is_not_measured_even_when_nobody_joined(tmp_path):
    cloners = [_c(1, drawers=None)]
    [row] = _two_waves(tmp_path, cloners, set())
    assert row["verdict"] == line.UNDECIDED and row["matched"] is None, row


# --- B43: הצלחה רק עם ראיה חיובית ---------------------------------------------------------------------------------


def _t(state="done", readback="verified", **kw):
    return I.Target("m", "sda", "A", state, readback, **kw)


def test_a_done_target_with_a_passed_readback_is_proven_and_matches():
    [d] = I.success_proof((_t(),))
    assert (d.rule, d.action, d.verdict, d.matched) == ("B43", "SUCCESS_PROOF", I.PROVEN, True)
    assert I.success_proof((_t(readback="sampled"),))[0].matched is True


@pytest.mark.parametrize("kw", [dict(readback="unverified"), dict(readback=None), dict(readback="evidence_unreadable"),
                                dict(failed_readback=True), dict(failed_chunks=((1, 7),)), dict(interrupted=True)])
def test_a_done_target_without_positive_evidence_is_the_old_code_claiming_success_with_no_proof(kw):
    [d] = I.success_proof((_t(**kw),))
    assert d.verdict == I.UNPROVEN and d.matched is False, d


@pytest.mark.parametrize("state", ["failed", "cancelled", "writing"])
def test_a_target_the_old_code_did_not_call_done_is_not_judged(state):
    assert I.success_proof((_t(state=state),)) == []


@pytest.fixture()
def wave(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "b43.db")
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO sessions (id,group_id,image_id,prefix,expected_clients,wait_seconds,state,opened_by,created_at,last_join_at,closed_at)"
              " VALUES ('current','g','image','p',1,1,'running','owner','2026-11-12T00:00:00+00:00',0,NULL)")
    c.commit()
    yield c
    veto.forget()


def _member(c, mac, targets):
    c.execute("INSERT OR REPLACE INTO session_members (session_id,mac,state,updated_at,targets_json) VALUES ('current',?,'done','2026-11-12',?)",
              (mac, json.dumps(targets)))
    c.commit()


def test_b43_rows_are_written_with_matched_and_do_not_change_what_record_round_returns(wave):
    _member(wave, "m1", [{"dev": "sda", "serial": "A", "state": "done", "readback": "verified"},
                         {"dev": "sdb", "serial": "B", "state": "done", "readback": "unverified"}])
    got = I.record_round(wave, "current")
    assert {d.rule for d in got} == {"K4"}, "B43 shares the targets of K4: it must not overwrite them in the returned verdicts"
    rows = {r["point"]: r for r in memory.decisions(wave, round_id="current", rule="B43")}
    assert rows["m1/sda/A"]["verdict"] == "PROVEN" and rows["m1/sda/A"]["matched"] == 1
    assert rows["m1/sdb/B"]["verdict"] == "UNPROVEN" and rows["m1/sdb/B"]["matched"] == 0
    assert all(r["mode"] == "shadow" and r["action"] == "SUCCESS_PROOF" for r in rows.values())


def test_b43_is_recorded_once_and_a_failed_target_gets_no_b43_row(wave):
    _member(wave, "m1", [{"dev": "sda", "serial": "A", "state": "done", "readback": "verified"},
                         {"dev": "sdb", "serial": "B", "state": "failed", "error": "x"}])
    I.record_round(wave, "current")
    I.record_round(wave, "current")
    assert [r["point"] for r in memory.decisions(wave, round_id="current", rule="B43")] == ["m1/sda/A"]


def test_b43_writes_nothing_when_the_brain_is_off(wave):
    db.set_setting(wave, "brain_veto_mode", "off")
    _member(wave, "m1", [{"dev": "sda", "serial": "A", "state": "done", "readback": "verified"}])
    assert I.record_round(wave, "current") == []
    assert memory.decisions(wave, round_id="current", rule="B43") == []
