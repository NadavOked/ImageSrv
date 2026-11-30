"""#3129 (A-DB-05) -- a `wave_rates` row whose JSON cannot be read is said, not dropped in silence.

`except (TypeError, ValueError): continue` in the rate memory made "this wave's row is corrupt" look like
"this wave never happened" (principle 5): the next wave started from a shorter memory and nothing said so.
Each reader keeps its safe answer; the log now says where the value was bad, once per distinct value, and
never prints it (`server.core.unreadable`).
"""
from __future__ import annotations

import logging

import pytest

from server import db
from server.core import unreadable
from server.rounds import drive_rates

BAD = "{broken-3129"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(unreadable, "_seen", set())
    monkeypatch.setattr(unreadable, "suppressed", 0)


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _row(conn, session, decision="{}", stream=None):
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream) VALUES (?,?,?,?)",
                 (session, decision, "2026-11-30T10:00:00+00:00", stream))
    conn.commit()


def _said(caplog, where):
    return [r.getMessage() for r in caplog.records if f"unreadable value in {where}" in r.getMessage()]


def test_the_rate_memory_says_a_corrupt_row_and_still_starts_from_the_start_rate(conn, caplog):
    _row(conn, "ses_bad", decision=BAD)
    drives = [{"serial": "S1", "model": "M", "mac": "aa:bb:cc:00:00:01", "port": 1}]
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        for _ in range(3):
            got = drive_rates._from_previous(conn, drives, 100_000_000, None)
    assert got == (100_000_000, "start", None)                      # the safe answer is unchanged
    assert len(_said(caplog, "wave_rates.decision")) == 1, caplog.text   # said once, not on every read
    assert not [r for r in caplog.records if BAD in r.getMessage()]  # and never printed


def test_a_corrupt_stream_column_is_said_too(conn, caplog):
    _row(conn, "ses_bad", decision='{"engine": "chunk", "max_bitrate": "200m"}', stream=BAD)
    drives = [{"serial": "S1", "model": "M", "mac": "aa:bb:cc:00:00:01", "port": 1}]
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        assert drive_rates._from_previous(conn, drives, 100_000_000, None) == (100_000_000, "start", None)
    assert len(_said(caplog, "wave_rates.stream")) == 1, caplog.text


def test_the_decision_reader_keeps_none_and_says_so(conn, caplog):
    _row(conn, "ses_bad", decision=BAD)
    _row(conn, "ses_ok", decision='{"max_bitrate": "200m"}')
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        assert drive_rates.decision(conn, "ses_bad") is None
        assert drive_rates.decision(conn, "ses_ok") == {"max_bitrate": "200m"}
        assert drive_rates.decision(conn, "ses_missing") is None
    assert len(_said(caplog, "wave_rates.decision")) == 1, caplog.text   # a row that is absent says nothing
