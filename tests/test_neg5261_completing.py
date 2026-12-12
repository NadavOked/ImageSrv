"""#5261 -- בקרה שלילית ל-`server/brain/completing.py`: הערכים שהמוח כותב, קוראים ישירות בלי שרת ובלי סבב.

הטסטים הקיימים (`test_brain_completing_3064.py`) עוברים דרך ה-API, ומוטציות על הסף, על החיתוך ועל הגבולות עברו אותם.
כאן `Completing` נקרא ישירות עם חיבור SQLite אמיתי, ומה שנבדק הוא שורת ה-`brain_decisions` שנכתבה ושורת היומן.
"""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.brain import completing, memory
from server.brain.fill import Need

MAC = "aa:bb:cc:dd:ee:01"
ROUND = {"id": "R-5261"}


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "brain.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    c.close()


def _target(serial="A1", rejoin=None, **extra):
    t = {"dev": "sda", "serial": serial, "state": "writing"}
    if rejoin is not None:
        t["rejoin"] = rejoin
    return {**t, **extra}


def _observe(conn, comp, targets, *, mode="shadow", session="S1", mac=MAC):
    return comp.observe(conn, ROUND, mac, {"session_id": session, "targets": targets}, mode=mode)


def _rows(conn, action):
    return conn.execute("SELECT * FROM brain_decisions WHERE action = ? ORDER BY id", (action,)).fetchall()


# --- parse_bad_chunks ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("raw", [
    [{"partition": -1, "chunk_index": 0}],
    [{"partition": 0, "chunk_index": -1}],
    [{"partition": True, "chunk_index": 0}],
    [{"partition": 0, "chunk_index": True}],
    [{"partition": "0", "chunk_index": 0}],
    [{"partition": 0, "chunk_index": 1.0}],
    [{"partition": 0, "chunk_index": 1}, {"partition": 2}],
    [{"partition": 0, "chunk_index": 1}, "x"],
], ids=["part-negative", "chunk-negative", "part-bool", "chunk-bool", "part-str", "chunk-float", "one-bad-item", "one-not-a-dict"])
def test_one_bad_value_makes_the_whole_list_unread(raw):
    assert completing.parse_bad_chunks(raw) is None


def test_partition_zero_and_chunk_zero_are_real_places_and_a_duplicate_is_one():
    assert completing.parse_bad_chunks([{"partition": 0, "chunk_index": 0}]) == [(0, 0)]
    assert completing.parse_bad_chunks([{"partition": 3, "chunk_index": 5}, {"partition": 3, "chunk_index": 5},
                                        {"partition": 1, "chunk_index": 9}, {"partition": 1, "chunk_index": 2}]) == [
        (1, 2), (1, 9), (3, 5)]


@pytest.mark.parametrize("raw", [None, [], {}, "x", 0])
def test_a_missing_empty_or_foreign_list_is_not_said(raw):
    assert completing.parse_bad_chunks(raw) is None


# --- verify_enabled ----------------------------------------------------------------------------------------


def test_the_switch_is_on_only_for_the_exact_word_and_a_failed_read_is_off_and_not_none(conn, monkeypatch):
    assert completing.verify_enabled(conn) is False
    for value, want in (("on", True), ("ON", False), ("1", False), ("off", False), ("", False)):
        db.set_setting(conn, completing.SETTING, value)
        assert completing.verify_enabled(conn) is want, value

    def broken(*_a, **_k):
        raise RuntimeError("unreadable")

    monkeypatch.setattr(completing, "get_setting", broken)
    assert completing.verify_enabled(conn) is False


# --- _pct -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("need,want", [
    (Need(25, 100, 3, None), "25%"),
    (Need(100, 100, 3, None), "100%"),
    (Need(0, 100, 3, None), "0%"),
    (Need(1, 3, 3, None), "33%"),
    (Need(101, 100, 3, None), None),
    (Need(5, 0, 3, None), None),
    (Need(0, 0, 3, None), None),
    (Need(5, None, 3, None), None),
])
def test_the_share_missing_is_measured_only_when_it_can_be_true(need, want):
    assert completing._pct(need) == want


# --- the hold -------------------------------------------------------------------------------------------------


def test_a_count_that_is_all_of_the_partition_says_a_hundred_percent_in_both_reason_and_evidence(conn):
    _observe(conn, completing.Completing(), [_target(rejoin={"part": 2, "missing": 50, "chunks": 50})])
    row = _rows(conn, "HOLD_COMPLETING")[0]
    assert "(100% מהמחיצה)" in row["reason"]
    assert "missing_share=100%" in json.loads(row["evidence_json"])


def test_a_count_larger_than_the_partition_has_no_share_and_says_so(conn):
    _observe(conn, completing.Completing(), [_target(rejoin={"part": 2, "missing": 60, "chunks": 50})])
    row = _rows(conn, "HOLD_COMPLETING")[0]
    assert "מהמחיצה)" not in row["reason"]
    assert "missing_share=unmeasured" in json.loads(row["evidence_json"])


def test_a_hold_without_a_partition_says_it_was_not_said(conn):
    _observe(conn, completing.Completing(), [_target(rejoin={"missing": 7, "chunks": 70})])
    row = _rows(conn, "HOLD_COMPLETING")[0]
    assert "מחיצה לא נאמרה." in row["reason"]
    assert "part=unmeasured" in json.loads(row["evidence_json"])


def test_a_hold_with_a_partition_names_the_number(conn):
    _observe(conn, completing.Completing(), [_target(rejoin={"part": 4, "missing": 7, "chunks": 70})])
    row = _rows(conn, "HOLD_COMPLETING")[0]
    assert "מחיצה 4." in row["reason"] and "לא נאמרה" not in row["reason"]


def test_the_log_line_of_a_hold_says_it_was_not_enforced(conn, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        _observe(conn, completing.Completing(), [_target(rejoin={"part": 4, "missing": 7, "chunks": 70})], mode="enforce")
    lines = [json.loads(r.getMessage().split("brain ", 1)[1]) for r in caplog.records if r.getMessage().startswith("brain {")]
    assert [(f["action"], f["enforced"], f["say"]) for f in lines] == [("HOLD_COMPLETING", False, "מחושב ונרשם בלבד")]


def test_the_log_line_keeps_the_hebrew_readable_and_not_escaped(conn, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        _observe(conn, completing.Completing(), [_target(rejoin={"part": 4, "missing": 7, "chunks": 70})], mode="enforce")
    [raw] = [r.getMessage() for r in caplog.records if r.getMessage().startswith("brain {")]
    assert '"say": "מחושב ונרשם בלבד"' in raw
    assert "\\u05" not in raw, "ensure_ascii=False: the line is read by a person"


def test_a_drawer_with_no_serial_is_named_by_its_device_and_with_neither_by_a_question_mark(conn):
    comp = completing.Completing()
    _observe(conn, comp, [{"dev": "sdq", "state": "writing", "rejoin": {"part": 1, "missing": 1, "chunks": 9}},
                          {"state": "writing", "rejoin": {"part": 1, "missing": 1, "chunks": 9}}])
    assert sorted(r["entity_key"] for r in _rows(conn, "HOLD_COMPLETING")) == ["?", "sdq"]
    # and the report in which the rejoin field is gone closes each one by the same name, with what the report says of it
    _observe(conn, comp, [{"dev": "sdq", "state": "failed", "error": "x"}, {"state": "writing"}])
    out = {r["entity_key"]: r["outcome"] for r in _rows(conn, "HOLD_COMPLETING")}
    assert out["sdq"] == "ההשלמה נכשלה: x"
    assert out["?"] == "השדה rejoin ירד מהדיווח, והמגירה במצב writing"


def test_a_failed_drawer_closes_its_hold_with_the_first_two_hundred_characters_of_its_error_and_a_default_when_it_has_none(conn):
    comp = completing.Completing()
    _observe(conn, comp, [_target("A1", {"part": 1, "missing": 1, "chunks": 9}), _target("A2", {"part": 1, "missing": 1, "chunks": 9})])
    _observe(conn, comp, [_target("A1", state="failed", error="e" * 201), _target("A2", state="failed")])
    out = {r["entity_key"]: r["outcome"] for r in _rows(conn, "HOLD_COMPLETING")}
    assert out["A1"] == "ההשלמה נכשלה: " + "e" * 200
    assert out["A2"] == "ההשלמה נכשלה: בלי סיבה בדיווח"


def test_a_drawer_that_left_the_report_is_closed_as_not_proved(conn):
    comp = completing.Completing()
    _observe(conn, comp, [_target("A1", {"part": 1, "missing": 1, "chunks": 9})])
    _observe(conn, comp, [])
    assert _rows(conn, "HOLD_COMPLETING")[0]["outcome"] == "היעד יצא מהדיווח; ההשלמה לא הוכחה מכאן"


def test_a_drawer_that_moved_to_another_partition_closes_the_old_hold_and_opens_a_new_one(conn):
    comp = completing.Completing()
    _observe(conn, comp, [_target("A1", {"part": 1, "missing": 5, "chunks": 9})])
    _observe(conn, comp, [_target("A1", {"part": 2, "missing": 5, "chunks": 9})])
    rows = _rows(conn, "HOLD_COMPLETING")
    assert [r["outcome"] for r in rows] == ["הסוכן עבר למחיצה 2", None]
    _observe(conn, comp, [_target("A1", {"missing": 5, "chunks": 9})])
    assert [r["outcome"] for r in _rows(conn, "HOLD_COMPLETING")][1] == "הסוכן עבר למחיצה ?"


def test_the_memory_of_open_holds_forgets_the_oldest_beyond_256_and_not_before(conn):
    assert completing.MAX_OPEN == 256
    comp = completing.Completing()
    targets = [_target(f"S{n:04d}", {"part": 1, "missing": 1, "chunks": 9}) for n in range(257)]
    _observe(conn, comp, targets[:256])
    assert len(comp._hold) == 256 and ("S1", MAC, "S0000") in comp._hold
    _observe(conn, comp, targets)
    assert len(comp._hold) == 256
    assert ("S1", MAC, "S0000") not in comp._hold and ("S1", MAC, "S0256") in comp._hold


# --- the verify ---------------------------------------------------------------------------------------------


GOOD = [{"partition": 2, "chunk_index": 7}, {"partition": 2, "chunk_index": 3}, {"partition": 4, "chunk_index": 0}]


def test_a_failed_readback_is_written_as_a_decision_that_was_not_enforced_in_shadow(conn, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        out = _observe(conn, completing.Completing(), [_target("A1", state="failed", readback_failed_chunks=GOOD)])
    assert out == {}
    lines = [json.loads(r.getMessage().split("brain ", 1)[1]) for r in caplog.records if r.getMessage().startswith("brain {")]
    assert [(f["action"], f["enforced"], f["bad_chunks"]) for f in lines] == [("VERIFY_REPAIR", False, 3)]
    row = _rows(conn, "VERIFY_REPAIR")[0]
    assert "הביצוע כבוי" in row["reason"] and "execution=off" in json.loads(row["evidence_json"])
    assert row["outcome"].startswith("n/a")


def test_enforce_with_the_switch_on_hands_back_the_plan_and_leaves_the_decision_open(conn, caplog):
    db.set_setting(conn, completing.SETTING, "on")
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        out = _observe(conn, completing.Completing(), [_target("A1", state="failed", readback_failed_chunks=GOOD)], mode="enforce")
    assert out == {"verify": {"A1": {"verdict": "REPAIR", "partitions": {"2": [3, 7], "4": [0]}}}}
    lines = [json.loads(r.getMessage().split("brain ", 1)[1]) for r in caplog.records if r.getMessage().startswith("brain {")]
    assert [f["enforced"] for f in lines] == [True]
    row = _rows(conn, "VERIFY_REPAIR")[0]
    assert row["outcome"] is None and "execution=on" in json.loads(row["evidence_json"]) and "הביצוע דלוק" in row["reason"]


def test_the_chunks_are_named_up_to_eight_and_the_rest_are_counted(conn):
    bad = [{"partition": 1, "chunk_index": n} for n in range(8)]
    _observe(conn, completing.Completing(), [_target("A1", state="failed", readback_failed_chunks=bad)])
    ev = json.loads(_rows(conn, "VERIFY_REPAIR")[0]["evidence_json"])
    assert "first=p1#0,p1#1,p1#2,p1#3,p1#4,p1#5,p1#6,p1#7" in ev
    _observe(conn, completing.Completing(), [_target("A2", state="failed", readback_failed_chunks=bad + [{"partition": 1, "chunk_index": 8}])])
    ev = json.loads(_rows(conn, "VERIFY_REPAIR")[1]["evidence_json"])
    assert "first=p1#0,p1#1,p1#2,p1#3,p1#4,p1#5,p1#6,p1#7..." in ev
    assert "bad_chunks=9" in ev


def test_the_same_list_is_told_once_and_a_different_one_again(conn):
    comp = completing.Completing()
    for _ in range(3):
        _observe(conn, comp, [_target("A1", state="failed", readback_failed_chunks=GOOD)])
    assert len(_rows(conn, "VERIFY_REPAIR")) == 1
    _observe(conn, comp, [_target("A1", state="failed", readback_failed_chunks=GOOD[:1])])
    assert len(_rows(conn, "VERIFY_REPAIR")) == 2


def test_the_mode_off_writes_nothing_and_an_unknown_mode_is_shadow(conn):
    comp = completing.Completing()
    assert _observe(conn, comp, [_target("A1", {"part": 1, "missing": 5, "chunks": 9})], mode="off") == {}
    assert _rows(conn, "HOLD_COMPLETING") == []
    _observe(conn, comp, [_target("A1", {"part": 1, "missing": 5, "chunks": 9})], mode="banana")
    assert _rows(conn, "HOLD_COMPLETING")[0]["mode"] == "shadow"


def test_a_report_with_no_session_is_not_a_report(conn):
    assert completing.Completing().observe(conn, ROUND, MAC, {"targets": [_target("A1", {"part": 1, "missing": 5, "chunks": 9})]},
                                           mode="shadow") == {}
    assert _rows(conn, "HOLD_COMPLETING") == []


def test_a_brain_that_fell_is_a_log_line_and_an_empty_answer(conn, monkeypatch):
    comp = completing.Completing()

    def boom(*_a, **_k):
        raise RuntimeError("down")

    monkeypatch.setattr(memory, "record", boom)
    assert _observe(conn, comp, [_target("A1", {"part": 1, "missing": 5, "chunks": 9})]) == {}


def test_the_policy_of_a_hold_is_named_and_a_count_that_is_zero_is_current(conn):
    comp = completing.Completing()
    _observe(conn, comp, [_target("A1", {"part": 1, "missing": 0, "chunks": 9}), _target("A2", {"part": 1, "missing": 3, "chunks": 9})])
    pol = {r["entity_key"]: [e for e in json.loads(r["evidence_json"]) if e.startswith("join=")] for r in _rows(conn, "HOLD_COMPLETING")}
    assert pol == {"A1": ["join=CURRENT"], "A2": ["join=ALL"]}
    assert completing.join_policy(None) is None
