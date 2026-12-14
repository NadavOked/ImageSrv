"""#5261 -- בקרה שלילית ל-`server/brain/gate_host.py` ול-`gate_round.py`: מה שנשאר אחרי הטסטים הקיימים."""

from __future__ import annotations

import sqlite3
from itertools import chain, repeat
from types import SimpleNamespace

import pytest
from server import db
from server.brain import gate_core, gate_host, gate_round
from server.brain.gate_core import OPEN, UNDECIDED, WARN

MAC = "aa:bb:cc:dd:ee:01"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "gh.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    c.close()


# --- gate_host ------------------------------------------------------------------------------------------------


def test_the_folder_of_the_database_is_the_folder_of_its_file_and_a_memory_database_has_none(conn, tmp_path):
    assert gate_host._db_dir(conn) == tmp_path
    memory = sqlite3.connect(":memory:")
    try:
        assert gate_host._db_dir(memory) is None
    finally:
        memory.close()


def test_the_health_gate_says_how_long_the_read_took_in_milliseconds(conn, monkeypatch):
    rows = [{"id": "a", "label": "A", "state": "ok", "detail": "d"}]
    monkeypatch.setattr(gate_core, "health_rows", lambda _c: rows)
    clock = chain([100.0, 102.0], repeat(102.0))
    monkeypatch.setattr(gate_host, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    [got] = gate_host.system_health(conn, (), "R")
    assert got.verdict == OPEN and "health_ms=2000" in got.evidence


def test_the_health_gate_names_the_time_in_the_evidence_of_an_empty_page_too(conn, monkeypatch):
    monkeypatch.setattr(gate_core, "health_rows", lambda _c: [])
    clock = chain([10.0, 10.5], repeat(10.5))
    monkeypatch.setattr(gate_host, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    [got] = gate_host.system_health(conn, (), "R")
    assert got.verdict == UNDECIDED and got.evidence == ("rows=0", "health_ms=500")


# --- gate_round: _probe_part -----------------------------------------------------------------------------------


def _probe(monkeypatch, probe_body, verdicts=()):
    from server.agent import probe

    monkeypatch.setattr(probe, "latest", lambda _c, _m: None if probe_body is None else {"probe": probe_body, "sampled_at": "T"})
    monkeypatch.setattr(probe, "verdicts", lambda _p: list(verdicts))


def _part(conn):
    return gate_round._probe_part(conn, MAC, "משכפל-1")


@pytest.mark.parametrize("body", [
    {"power": {"ok": 1}},
    {"rtc": {"ok": 1}},
    {"pstore": {"ok": 1}},
    {"netprobe": {"ok": 1}},
    {"disks": [{"nvme_smart": {"percent_used": 1}}]},
    {"nic": [{"stats": {"crc": 0}}]},
    {"nic": [{"ip_conflict": {"seen": False}}]},
], ids=["power", "rtc", "pstore", "netprobe", "disk-nvme", "nic-stats", "nic-ip-conflict"])
def test_each_one_of_the_measured_things_alone_is_enough_to_say_the_probe_was_read_and_is_fine(conn, monkeypatch, body):
    _probe(monkeypatch, body)
    assert _part(conn) == [(OPEN, "ה-probe נקרא ולא נמצאה בו בעיה במה שנמדד", "probe=ok sampled_at=T")]


@pytest.mark.parametrize("body", [
    {},
    {"power": {"error": "x"}},
    {"power": "text"},
    {"disks": [{"nvme_smart": {"error": "x"}}]},
    {"disks": [{"model": "no smart here"}]},
    {"disks": [{"nvme_smart": "text"}]},
    {"disks": ["not a dict"]},
    {"nic": [{"link": "up"}]},
    {"nic": [{"stats": "text", "ip_conflict": "text"}]},
    {"nic": ["not a dict"]},
], ids=["empty", "power-error", "power-text", "nvme-error", "disk-without-nvme", "nvme-text", "disk-not-a-dict",
        "nic-without-stats", "nic-text", "nic-not-a-dict"])
def test_a_probe_with_nothing_measured_of_what_the_gate_reads_is_undecided_and_not_ok(conn, monkeypatch, body):
    _probe(monkeypatch, body)
    assert _part(conn) == [(UNDECIDED, "משכפל-1: ה-probe נקרא, אבל לא נמדד בו דבר שהשער בודק", "probe=nothing_measured")]


def test_a_machine_that_never_reported_has_no_probe_and_a_verdict_is_a_warning_each(conn, monkeypatch):
    _probe(monkeypatch, None)
    assert _part(conn) == [(UNDECIDED, "משכפל-1: ה-probe לא נקרא -- המשכפל מעולם לא דיווח", "probe=none")]
    _probe(monkeypatch, {"power": {"ok": 1}}, [{"text_he": "חם", "key": "temp", "level": "warn"}, {"text_he": "רועש", "key": "fan", "level": "err"}])
    assert _part(conn) == [(WARN, "משכפל-1: חם", "probe:temp=warn"), (WARN, "משכפל-1: רועש", "probe:fan=err")]


# --- gate_round: questions -----------------------------------------------------------------------------------------


def test_a_question_the_screen_could_not_show_is_undecided_and_not_nothing(conn, monkeypatch):
    from server.rounds import interrupt

    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at) VALUES"
                 " ('R1', 'img', 2, 'active', 'tester', '2026-01-01T00:00:00+00:00')")
    conn.commit()
    monkeypatch.setattr(interrupt, "asks", lambda _c, _r: [{"id": 1}])
    monkeypatch.setattr(interrupt, "view", lambda _c, _row: None)
    got = gate_round.questions(conn, (), "R1")
    assert [r.verdict for r in got] == [UNDECIDED]
    assert got[0].reason == "יש שאלה על הסבב, אבל המסך לא הצליח להציג אותה"
    assert "asks=1" in got[0].evidence
    monkeypatch.setattr(interrupt, "view", lambda _c, _row: {"text_he": "מה עושים?"})
    got = gate_round.questions(conn, (), "R1")
    assert [(r.verdict, r.reason) for r in got] == [(WARN, "מה עושים?")]


# --- gate_host: the trend of a storage location ----------------------------------------------------------------------


def _trend(monkeypatch, row, free):
    from server.storage import disk_reserve, history

    monkeypatch.setattr(history, "health_checks", lambda _c: [] if row is None else [{"id": "storage_trend:L1", **row}])
    monkeypatch.setattr(history, "trend", lambda _c, _i: {"free_bytes": free, "days_left": 9})
    monkeypatch.setattr(disk_reserve, "reserve", lambda: 10)
    monkeypatch.setattr(disk_reserve, "gb", lambda n: f"{n}B")


@pytest.mark.parametrize("row,free", [
    (None, 100),
    ({"state": "ok", "label": "L", "detail": "d"}, None),
    (None, None),
], ids=["no-row", "no-free-bytes", "neither"])
def test_a_location_with_no_row_or_no_free_space_sample_is_not_measured_and_does_not_fail(conn, monkeypatch, row, free):
    _trend(monkeypatch, row, free)
    got = gate_host._trend_rows(conn, [{"id": "L1", "name": "ספרייה"}])
    assert got == [(UNDECIDED, "מקום פנוי לאורך זמן (ספרייה (L1)): לא נדגם", "L1=unsampled")]


def test_a_location_is_judged_by_its_free_space_and_its_rate(conn, monkeypatch):
    row = {"state": "ok", "label": "L", "detail": "d"}
    _trend(monkeypatch, row, 5)                                          # below the reserve of 10
    [(verdict, text, evidence)] = gate_host._trend_rows(conn, [{"id": "L1", "name": "ס"}])
    assert (verdict, evidence) == (WARN, "L1=below_reserve free=5") and "נותרו 5B" in text and "(10B)" in text
    _trend(monkeypatch, row, 50)
    assert gate_host._trend_rows(conn, [{"id": "L1", "name": "ס"}])[0][::2] == (OPEN, "L1=ok free=50")
    _trend(monkeypatch, {**row, "state": "warn"}, 50)
    assert gate_host._trend_rows(conn, [{"id": "L1", "name": "ס"}])[0][::2] == (WARN, "L1=filling days_left=9")
    _trend(monkeypatch, {**row, "state": "off"}, 50)
    assert gate_host._trend_rows(conn, [{"id": "L1", "name": "ס"}])[0][::2] == (UNDECIDED, "L1=no_rate free=50")
