"""#4427 (אפיק #3653): K-STUCK -- המוח שופט מגירה תקועה לפי `recent_bps` **בצל**, והקוד הישן (`room._pace`) ממשיך להחליט.

- הפסק: חלון טרי של מגירה כותבת מתחת ל-`STUCK_BPS` = `STUCK`, מעל = `MOVING`; כל השאר `NOT_MEASURED` (לא "תקועה" ולא "זזה").
- `matched`: הפסק מול `rate_bps` של `room._pace`, נכתב ברגע הרישום. `NOT_MEASURED` = NULL.
- נרשם רק כשהפסק של המגירה משתנה; `off` מחליט ואינו רושם; בלי סבב לא נרשם דבר.
- `room.drawer_list` ממשיך להחזיר את אותו `rate_bps` (הקוד הישן לא השתנה), וקורא ל-`watch` עם מה שהוא החליט.

**בקרה שלילית:** `drawerstuck.py` חדש, ולכן **מוטציה ולא מחיקה** (מחיקה = ImportError, וזו לא בקרה): היפוך ההשוואה ב-`matches` מפיל את
טסטי ה-`matched` בהתנהגות. החזרת `room.py`/`memory.py` לבסיס מפילה את טסט החיווט ואת הרישום (`matched` לא נכתב).
"""

from __future__ import annotations

import json
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from server import db
from server.brain import drawerstuck as D, forecast, memory, say, veto
from server.rounds import room

REPO = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
START = (NOW - timedelta(minutes=5)).isoformat()


def _at(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


def _target(bps=50_000_000, age=5, state="writing", dev="sda"):
    t = {"dev": dev, "state": state}
    if bps is not None:
        t["recent_bps"] = bps
    if age is not None:
        t["rate_at"] = _at(age)
    return t


def _live(bps, dev="sda"):
    """A target whose window is fresh against the real clock (`watch` and `room._pace` read it)."""
    return {"dev": dev, "state": "writing", "recent_bps": bps, "rate_at": datetime.now(timezone.utc).isoformat()}


@pytest.fixture()
def conn(tmp_path):
    D._seen.clear()
    yield db.connect(tmp_path / "imagesrv.db")
    D._seen.clear()


def _rows(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM brain_decisions WHERE rule = ? ORDER BY id", (D.RULE,))]


# --- הפסק ------------------------------------------------------------------------------------------------------------


def test_a_fresh_window_below_the_threshold_is_stuck_and_above_it_is_moving():
    assert D.judge(_target(bps=0), START, NOW).verdict == D.STUCK
    assert D.judge(_target(bps=D.STUCK_BPS - 1), START, NOW).verdict == D.STUCK
    assert D.judge(_target(bps=D.STUCK_BPS), START, NOW).verdict == D.MOVING
    assert D.judge(_target(bps=80_000_000), START, NOW).verdict == D.MOVING


@pytest.mark.parametrize("target,started", [
    (_target(state="verifying"), START),            # not a writing drawer
    (_target(), None),                              # the wave did not start
    (_target(), "not a time"),
    (_target(bps=None), START),                     # the first window is not closed yet: no rate, which is not 0
    (_target(age=None), START),                     # no window stamp
    (_target(age=D.RATE_STALE_S + 1), START),       # the reports stopped: a stale window is not a measurement
    (_target(age=-60), START),                      # a clock step
    ({**_target(), "rate_at": "2026-12-01T12:00:00"}, START),   # a stamp with no zone
    ({**_target(), "recent_bps": True}, START),
    ({**_target(), "recent_bps": -5}, START),
    ({**_target(), "recent_bps": "9"}, START),
])
def test_anything_that_is_not_a_fresh_window_of_a_writing_drawer_is_not_measured(target, started):
    call = D.judge(target, started, NOW)
    assert call.verdict == D.NOT_MEASURED and call.reason
    assert D.matches(call, 5) is None and D.matches(call, None) is None


def test_the_staleness_is_the_old_codes_so_both_compare_the_same_window():
    assert D.RATE_STALE_S == room.RATE_STALE_S


# --- ההשוואה לקוד הישן -----------------------------------------------------------------------------------------------


def test_the_verdict_matches_the_old_code_when_both_say_the_same_thing():
    moving, stuck = D.judge(_target(bps=60_000_000), START, NOW), D.judge(_target(bps=0), START, NOW)
    assert D.matches(moving, 60_000_000) is True        # the old code shows a rate
    assert D.matches(stuck, None) is True               # the old code shows none


def test_a_drawer_writing_a_little_is_where_the_brain_and_the_old_code_differ():
    slow = D.judge(_target(bps=2_000), START, NOW)
    assert slow.verdict == D.STUCK
    assert D.matches(slow, 2_000) is False              # the old code: "moving" at 2KB/s


def test_the_comparison_uses_the_real_old_decision_on_the_same_target():
    slow = _live(2_000)
    old_rate = room._pace(slow, START)["rate_bps"]
    assert old_rate == 2_000                            # the old code: a rate, however small
    assert D.matches(D.judge(slow, START), old_rate) is False
    still = _live(0)
    assert D.matches(D.judge(still, START), room._pace(still, START)["rate_bps"]) is True


# --- הרישום ----------------------------------------------------------------------------------------------------------


def test_a_verdict_is_recorded_once_with_matched_and_again_only_when_it_changes(conn):
    for _ in range(3):
        D.watch(conn, "r1", "aa:01", _live(0), START, None)
    rows = _rows(conn)
    assert len(rows) == 1 and rows[0]["verdict"] == D.STUCK and rows[0]["action"] == D.ACTION
    assert rows[0]["matched"] == 1 and rows[0]["round_id"] == "r1" and rows[0]["mode"] == "shadow"
    D.watch(conn, "r1", "aa:01", _live(70_000_000), START, 70_000_000)
    again = _rows(conn)
    assert [r["verdict"] for r in again] == [D.STUCK, D.MOVING] and again[1]["matched"] == 1
    D.watch(conn, "r1", "aa:02", _live(0, dev="sdb"), START, 5)
    assert _rows(conn)[-1]["matched"] == 0              # another drawer: its own register, and the old code disagreed


def test_a_mismatch_is_recorded_as_zero_and_not_as_missing(conn):
    D.watch(conn, "r1", "aa:01", _live(2_000), START, 2_000)
    row = _rows(conn)[0]
    assert row["verdict"] == D.STUCK and row["matched"] == 0
    assert memory.decisions(conn, rule=D.RULE)[0]["line_he"]               # the console can say it
    assert D.ACTION in say.ACTION_HE and D.STUCK in say.VERDICT_HE and D.MOVING in say.VERDICT_HE


def test_a_drawer_that_was_not_measured_leaves_no_row_and_no_verdict_memory(conn):
    call = D.watch(conn, "r1", "aa:01", _target(age=999), START, None)
    assert call.verdict == D.NOT_MEASURED and _rows(conn) == [] and D._seen == {}


def test_no_round_or_no_connection_decides_and_records_nothing(conn):
    assert D.watch(conn, None, "aa:01", _live(0), START, None).verdict == D.STUCK
    assert D.watch(None, "r1", "aa:01", _live(0), START, None).verdict == D.STUCK
    assert _rows(conn) == []


def test_the_off_switch_decides_and_does_not_record(conn, monkeypatch):
    monkeypatch.setattr(veto, "mode", lambda _conn: "off")
    assert D.watch(conn, "r1", "aa:01", _live(0), START, None).verdict == D.STUCK
    assert _rows(conn) == [] and D._seen == {}


def test_a_failing_memory_does_not_raise_into_the_screen(conn, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("boom")

    monkeypatch.setattr(D.memory, "record", boom)
    assert D.watch(conn, "r1", "aa:01", _live(0), START, None) is None      # not "moving", and not an exception


def test_the_register_does_not_grow_forever(conn):
    for n in range(D.MEMO_MAX + 40):
        D.watch(conn, f"r{n}", "aa:01", _live(0), START, None)
    assert len(D._seen) <= D.MEMO_MAX


# --- החיווט: הקוד הישן לא השתנה, והמוח נקרא ---------------------------------------------------------------------------


def _drawers(targets, **kw):
    disks = [{"dev": t["dev"], "port": 1, "serial": f"S-{t['dev']}", "model": "M"} for t in targets]

    class _Conn:
        def execute(self, *_a, **_k):
            class _R:
                def fetchone(self_inner):
                    return {"disks_json": json.dumps(disks)}

                def __iter__(self_inner):
                    return iter(())

                def fetchall(self_inner):
                    return []
            return _R()

    return room.drawer_list(_Conn(), "aa:bb:cc:dd:ee:ff", set(), dict(targets_json=json.dumps(targets)), started_at=START, **kw)


def test_the_drawer_list_hands_the_brain_what_the_old_code_decided_and_shows_the_same_rate(monkeypatch):
    seen = []
    monkeypatch.setattr(room.drawerstuck, "watch", lambda *a: seen.append(a))
    live = _live(2_000)
    with_brain = _drawers([live], round_id="r9")
    assert len(seen) == 1
    _conn, round_id, mac, target, started, old = seen[0]
    assert round_id == "r9" and mac == "aa:bb:cc:dd:ee:ff" and target["dev"] == "sda" and started == START
    assert old == with_brain[0]["rate_bps"] == 2_000                         # the old decision, untouched
    assert _drawers([live])[0]["rate_bps"] == with_brain[0]["rate_bps"]      # without a round: the same screen


# --- הקטלוג וה-README -----------------------------------------------------------------------------------------------


def test_the_rule_and_its_threshold_are_in_the_catalog_and_the_forecast_table():
    items = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}
    assert items["T-STUCK"]["source"] == "estimate" and items["T-STUCK"]["value"] == str(D.STUCK_BPS)
    assert items["K-STUCK"]["mode"] == "shadow" and items["K-STUCK"]["symbol"] == "judge"
    assert forecast.predicts(D.RULE) is not None
