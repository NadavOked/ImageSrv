"""#5103: the edges of matching what the agent reports it applied -- the brain that falls, the report that is only partial,
and the bounded in-memory maps that hold a decision row until its report arrives.

In all of them the promise is the same: nothing is thrown into a hello or a progress report, and ``matched`` stays NULL
(not measured) rather than being written from something that was not proven."""

from __future__ import annotations

import logging
import sqlite3

import pytest

from server import db
from server.brain import fill, ingest, memory, veto, waitceil

MAC = "aa:bb:cc:00:51:e1"
OTHER = "aa:bb:cc:00:51:e2"
THIRD = "aa:bb:cc:00:51:e3"
MIB = 1024 * 1024
FULL_WAIT = {field: [c.value, c.value, "o"] for field, c in waitceil.CEILINGS.items()}
SILENCE = {"miss_limit": ingest.MISS_LIMIT, "poll_s": ingest.POLL_S}


@pytest.fixture(autouse=True)
def _forget():
    veto.forget()
    waitceil.forget()
    ingest._silence_rows.clear()
    yield
    veto.forget()
    waitceil.forget()
    ingest._silence_rows.clear()


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "brain.db")


def _matched(conn, rule) -> list:
    """``matched`` of the rule's rows, oldest first."""
    return [r["matched"] for r in sorted(memory.decisions(conn, rule=rule, limit=64), key=lambda r: r["id"])]


def _boom(*_args, **_kwargs):
    raise sqlite3.OperationalError("database is locked")


# --- memory.set_matched ---------------------------------------------------------------------------------------------------


def test_set_matched_writes_nothing_for_an_unmeasured_value_or_a_row_id_that_is_not_a_number(conn):
    ingest.silence_shadow(conn, "R-1", "T-1")
    row = ingest._silence_rows["T-1"]
    assert memory.set_matched(conn, row, ingest.RULE_SILENCE, None) is False, "unmeasured must not become 0"
    assert memory.set_matched(conn, None, ingest.RULE_SILENCE, True) is False
    assert memory.set_matched(conn, str(row), ingest.RULE_SILENCE, True) is False
    assert _matched(conn, ingest.RULE_SILENCE) == [None]


def test_a_write_that_fails_is_told_as_not_written_and_is_logged(conn, monkeypatch, caplog):
    ingest.silence_shadow(conn, "R-1", "T-1")
    row = ingest._silence_rows["T-1"]
    monkeypatch.setattr(memory, "_write", _boom)
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert memory.set_matched(conn, row, ingest.RULE_SILENCE, True) is False
    assert "was not remembered" in caplog.text
    assert _matched(conn, ingest.RULE_SILENCE) == [None]


# --- K-FILL ---------------------------------------------------------------------------------------------------------------


def _applied(part=3) -> dict:
    return {"part": part, "bad_max": [3, 3, "o"], "word_s": [6, 6, "o"], "ceiling_mibps": [100, 100, "o"]}


def _target(**extra) -> dict:
    return {"dev": "sda", "serial": "A1", **extra}


def _fill_row(brain, conn, session) -> None:
    """A recorded FILL_LIMITS row of (session, drawer A1, partition 3), as ``observe`` records it."""
    plan = fill.Plan("FEW", fill.NEIGHBOR, ("sdb",), 100 * MIB, 100 * MIB, "r")
    need = fill.Need(missing=30, chunks=18254, part=3, away_s=2)
    brain._limits(conn, {"id": f"R-{session}"}, "shadow", MAC, session, "A1", plan, need)


@pytest.mark.parametrize("part", ["3", None, True, 3.0])
def test_a_report_whose_partition_is_not_a_whole_number_is_not_matched_to_any_row(conn, part):
    brain = fill.Brain()
    _fill_row(brain, conn, "W-1")
    assert brain._applied(conn, "W-1", _target(fill_applied=_applied(part=part))) is None
    assert _matched(conn, fill.RULE_LIMITS) == [None]
    assert brain._applied(conn, "W-1", _target(fill_applied=_applied())) is True, "the row is still waiting for its report"


def test_a_partial_fill_report_leaves_the_row_waiting_for_the_complete_one(conn):
    brain = fill.Brain()
    _fill_row(brain, conn, "W-1")
    partial = _applied()
    del partial["word_s"]
    assert brain._applied(conn, "W-1", _target(fill_applied=partial)) is None
    assert _matched(conn, fill.RULE_LIMITS) == [None]
    assert brain._applied(conn, "W-1", _target(fill_applied=_applied())) is True
    assert _matched(conn, fill.RULE_LIMITS) == [1]


def test_a_fill_comparison_that_falls_is_logged_not_thrown_and_the_row_stays(conn, monkeypatch, caplog):
    brain = fill.Brain()
    _fill_row(brain, conn, "W-1")
    with monkeypatch.context() as m, caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        m.setattr(memory, "set_matched", _boom)
        assert brain._applied(conn, "W-1", _target(fill_applied=_applied())) is None
    assert "completion limits were not matched" in caplog.text
    assert _matched(conn, fill.RULE_LIMITS) == [None]
    assert brain._applied(conn, "W-1", _target(fill_applied=_applied())) is True


def test_the_rows_waiting_for_a_fill_report_are_bounded_and_the_oldest_goes_first(conn, monkeypatch):
    monkeypatch.setattr(fill, "MAX_TOLD", 1)
    brain = fill.Brain()
    _fill_row(brain, conn, "W-1")
    _fill_row(brain, conn, "W-2")
    assert brain._applied(conn, "W-1", _target(fill_applied=_applied())) is None
    assert brain._applied(conn, "W-2", _target(fill_applied=_applied())) is True
    assert _matched(conn, fill.RULE_LIMITS) == [None, 1]


# --- B3669c ---------------------------------------------------------------------------------------------------------------


def test_a_partial_silence_report_leaves_the_row_waiting_for_the_complete_one(conn):
    ingest.silence_shadow(conn, "R-1", "T-1")
    assert ingest.silence_applied(conn, "T-1", {"poll_s": ingest.POLL_S}) is None
    assert _matched(conn, ingest.RULE_SILENCE) == [None]
    assert ingest.silence_applied(conn, "T-1", SILENCE) is True
    assert _matched(conn, ingest.RULE_SILENCE) == [1]


def test_a_silence_comparison_that_falls_is_logged_not_thrown_and_the_row_stays(conn, monkeypatch, caplog):
    ingest.silence_shadow(conn, "R-1", "T-1")
    with monkeypatch.context() as m, caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        m.setattr(memory, "set_matched", _boom)
        assert ingest.silence_applied(conn, "T-1", SILENCE) is None
    assert "direct-send silence was not matched" in caplog.text
    assert _matched(conn, ingest.RULE_SILENCE) == [None]
    assert ingest.silence_applied(conn, "T-1", SILENCE) is True


def test_the_rows_waiting_for_a_silence_report_are_bounded_and_the_oldest_goes_first(conn, monkeypatch):
    monkeypatch.setattr(ingest, "MAX_ROWS", 1)
    ingest.silence_shadow(conn, "R-1", "T-1")
    ingest.silence_shadow(conn, "R-2", "T-2")
    assert ingest.silence_applied(conn, "T-1", SILENCE) is None
    assert ingest.silence_applied(conn, "T-2", SILENCE) is True
    assert _matched(conn, ingest.RULE_SILENCE) == [None, 1]


# --- K-WAIT ---------------------------------------------------------------------------------------------------------------


def test_the_machines_waiting_for_a_wait_report_are_bounded_and_the_oldest_goes_first(conn, monkeypatch):
    monkeypatch.setattr(waitceil, "MAX_KEPT", 2)
    waitceil.decide(conn, MAC, "cloner")
    waitceil.decide(conn, OTHER, "cloner")
    waitceil._last.clear()                              # OTHER is recorded again: a known machine must not push MAC out
    waitceil.decide(conn, OTHER, "cloner")
    assert set(waitceil._rows) == {MAC, OTHER}
    waitceil.decide(conn, THIRD, "cloner")              # a new one does
    assert waitceil.note_applied(conn, MAC, FULL_WAIT) is None
    assert waitceil.note_applied(conn, OTHER, FULL_WAIT) is True
    assert waitceil.note_applied(conn, THIRD, FULL_WAIT) is True


def test_a_wait_comparison_that_falls_is_logged_not_thrown_and_the_row_stays(conn, monkeypatch, caplog):
    waitceil.decide(conn, MAC, "cloner")
    with monkeypatch.context() as m, caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        m.setattr(memory, "set_matched", _boom)
        assert waitceil.note_applied(conn, MAC, FULL_WAIT) is None
    assert "wait ceilings" in caplog.text and "were not matched" in caplog.text
    assert _matched(conn, waitceil.RULE) == [None]
    assert waitceil.note_applied(conn, MAC, FULL_WAIT) is True
