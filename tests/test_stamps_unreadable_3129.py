"""#3129 (A-DB-13, the rest) -- a machine's time stamp that cannot be read is said by the last three readers.

`timing._recent` and `identity._recent` already say it (#3129, `server.core.unreadable`). Three readers still
folded it away: `db._net_seen_unchanged` (`last_seen`), `db.agent_seen` (`progress_seen`) and `room._fresh`.
Each keeps its safe answer (`_net_seen_unchanged` False = write, `agent_seen` writes, `_fresh` False = not
awake); only the missing log line is new, once per distinct value, and never the value.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import pytest

from server import db
from server.core import unreadable
from server.rounds import room

MAC = "aa:bb:cc:00:31:29"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(unreadable, "_seen", set())
    monkeypatch.setattr(unreadable, "suppressed", 0)


def _said(caplog, where):
    return [r.getMessage() for r in caplog.records if f"unreadable value in {where}" in r.getMessage()]


def test_room_fresh_says_a_stamp_it_cannot_read_and_stays_not_awake(caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        for _ in range(3):
            assert room._fresh("not a time") is False
        assert room._fresh(None) is False and room._fresh("") is False       # absent is not unreadable
    assert len(_said(caplog, "net_devices.last_seen")) == 1, caplog.text
    caplog.clear()
    assert room._fresh(datetime.now(timezone.utc).isoformat(timespec="seconds")) is True and not caplog.records


def test_the_hello_throttle_says_a_corrupt_last_seen_and_still_writes(tmp_path, caplog):
    conn = db.connect(tmp_path / "t.db")
    db.net_seen(conn, MAC, "10.0.0.5")
    conn.execute("UPDATE net_devices SET last_seen = ? WHERE mac = ?", ("garbage-3129", MAC))
    conn.commit()
    row = conn.execute("SELECT * FROM net_devices WHERE mac = ?", (MAC,)).fetchone()
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        assert db._net_seen_unchanged(row, "10.0.0.5", None, datetime.now(timezone.utc)) is False
    assert len(_said(caplog, "net_devices.last_seen")) == 1, caplog.text
    assert not [r for r in caplog.records if "garbage-3129" in r.getMessage()]


def test_agent_seen_says_a_corrupt_progress_stamp_and_rewrites_it(tmp_path, caplog):
    conn = db.connect(tmp_path / "t.db")
    db.net_seen(conn, MAC, "10.0.0.5")
    conn.execute("UPDATE net_devices SET progress_seen = ? WHERE mac = ?", ("garbage-3129", MAC))
    conn.commit()
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        assert db.agent_seen(conn, MAC) is True                          # unreadable = write (principle 5)
    assert len(_said(caplog, "net_devices.progress_seen")) == 1, caplog.text
    assert conn.execute("SELECT progress_seen FROM net_devices WHERE mac = ?", (MAC,)).fetchone()[0] != "garbage-3129"
