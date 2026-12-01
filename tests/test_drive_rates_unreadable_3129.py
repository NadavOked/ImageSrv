"""#3129 (A-DB-05) -- a `wave_rates` row whose JSON cannot be read is said, not dropped in silence.

`except (TypeError, ValueError): continue` in the rate memory made "this wave's row is corrupt" look like
"this wave never happened" (principle 5): the next wave started from a shorter memory and nothing said so.
Each reader keeps its safe answer; the log now says where the value was bad, once per distinct value, and
never prints it (`server.core.unreadable`).
"""
from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.core import unreadable
from server.rounds import drive_rates

BAD = "{broken-3129"
MAC = "aa:bb:cc:00:00:01"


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


def test_record_wave_says_a_corrupt_stream_column_where_it_reads_it_and_where_it_rewrites_it(conn, monkeypatch):
    """The two `record_wave` readers of `stream` (the one that finds the first passes, the one that merges `drives_unmeasured`
    back): each keeps its safe answer ({}) and each says so. Nothing is learned from a wave whose stream is unreadable."""
    sid = "ses_bad_stream"
    drive_rates.decide(conn, sid, lambda: [{"serial": "S1", "model": "M", "mac": MAC, "port": 1}], "150m")
    conn.execute("UPDATE wave_rates SET stream = ? WHERE session_id = ?", (BAD, sid))
    conn.commit()
    said = []
    real = unreadable.said
    monkeypatch.setattr(unreadable, "said", lambda where, raw: (said.append((where, raw)), real(where, raw))[1])
    target = {"dev": "sda", "state": "done", "serial": "S1", "bytes_written": 2 * 10 ** 9}
    member = {"mac": MAC, "targets_json": json.dumps([target])}
    assert drive_rates.record_wave(conn, sid, [member]) == 0                  # the safe answer: nothing learned
    assert said == [("wave_rates.stream", BAD)] * 2, said                     # read once, merged-back once: both say it
    assert conn.execute("SELECT COUNT(*) FROM drive_rates").fetchone()[0] == 0
    stored = json.loads(conn.execute("SELECT stream FROM wave_rates WHERE session_id = ?", (sid,)).fetchone()["stream"])
    assert stored == {"drives_unmeasured": {"S1": "no_first_pass"}}           # and the wave still says why it learned nothing
