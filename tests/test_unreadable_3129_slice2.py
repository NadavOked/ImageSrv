"""#3129 (part of), second slice -- five more readers that folded a damaged stored value into "nothing there".

`tests/test_unreadable_3129.py` did the first readers. These five kept their safe answer and said nothing:

* `drive_rates._udp_drops` (`session_members.udp_drops_json`) and `_cpu` (`cpu_json`): a damaged value was "the
  machine did not report", so the wave's rate memory was learned without it, with no line that says why.
* `ledger._done_serials` (`session_members.targets_json`): a damaged value was "no target finished".
* `direct_result._list` (the round's serial lists and its drawer map, and the failure reasons): damaged was "empty".
* `direct_settle._close_source_tasks` (`room_rounds.closed_at`): damaged was "no proof the source is silent".

The answer of each reader is unchanged (the tests below also pin that); the server log now says where, once per
distinct value, and never prints the value. An ABSENT value (None, empty) is not unreadable and says nothing.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone

import pytest

from server.core import unreadable
from server.rounds import direct_result, direct_settle, drive_rates, ledger

PLANTED = "hunter2-chap-3129b"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(unreadable, "_seen", set())
    monkeypatch.setattr(unreadable, "suppressed", 0)


@pytest.fixture()
def said(caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        yield lambda where: [r.getMessage() for r in caplog.records if where in r.getMessage()]


def test_a_damaged_udp_drops_or_cpu_value_is_said_and_the_machine_is_still_not_reported(said, caplog):
    bad = {"udp_drops_json": '{"secret": "' + PLANTED, "cpu_json": "[broken"}
    assert drive_rates._udp_drops(bad) is None and drive_rates._cpu(bad) is None
    assert len(said("session_members.udp_drops_json")) == 1 and len(said("session_members.cpu_json")) == 1
    assert not [r for r in caplog.records if PLANTED in r.getMessage()]
    caplog.clear()
    absent = {"udp_drops_json": None, "cpu_json": ""}
    assert drive_rates._udp_drops(absent) is None and drive_rates._cpu(absent) is None
    assert not caplog.records                                       # not reported is not damaged
    good = {"udp_drops_json": '{"a": 1}', "cpu_json": None}
    assert drive_rates._udp_drops(good) == {"a": 1} and not caplog.records


def _members(targets_json):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE session_members (session_id TEXT, mac TEXT, targets_json TEXT)")
    conn.execute("INSERT INTO session_members VALUES ('w1', 'aa:bb:cc:00:31:29', ?)", (targets_json,))
    return conn


def test_a_damaged_targets_value_is_said_and_the_done_set_keeps_what_the_round_counted(said):
    conn = _members("[not json")
    assert ledger._done_serials(conn, {"written_serials": '["S1"]'}, "w1", "aa:bb:cc:00:31:29") == {"S1"}
    assert len(said("session_members.targets_json")) == 1
    ok = _members('[{"state": "done", "serial": "S2"}]')
    assert ledger._done_serials(ok, {"written_serials": '["S1"]'}, "w1", "aa:bb:cc:00:31:29") == {"S1", "S2"}
    assert len(said("session_members.targets_json")) == 1           # the good value added no line


def test_the_damaged_columns_of_a_round_result_are_each_said_and_none_is_called_written(said):
    row = {"state": "closed", "target_slots_json": '[{"mac": "aa:bb:cc:00:31:29", "slots": []}',
           "written_serials": "[broken", "skipped_serials": "[]", "cancelled_serials": None}
    assert direct_result.drawers(None, row) == []                   # nothing is made up out of a damaged map
    assert len(said("room_rounds.written_serials")) == 1 and len(said("room_rounds.target_slots_json")) == 1
    assert not said("room_rounds.skipped_serials") and not said("room_rounds.cancelled_serials")
    assert direct_result._list(None, "x") == [] and direct_result._list("", "x") == []
    assert not said("unreadable value in x")                        # absent is not damaged


def test_a_damaged_closed_at_is_said_and_the_source_is_not_closed_on_it(said):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE room_rounds (id TEXT, state TEXT, closed_at TEXT, source_kind TEXT, source_task_id TEXT)")
    conn.execute("CREATE TABLE tasks (id TEXT, state TEXT)")
    for n, stamp in enumerate(["not a time", None], 1):
        conn.execute("INSERT INTO room_rounds VALUES (?, 'closed', ?, ?, ?)", (f"r{n}", stamp, "build_disk", f"t{n}"))
        conn.execute("INSERT INTO tasks VALUES (?, 'running')", (f"t{n}",))
    direct_settle._close_source_tasks(conn, datetime.now(timezone.utc))
    assert [r[0] for r in conn.execute("SELECT state FROM tasks")] == ["running", "running"]   # neither was closed
    assert len(said("room_rounds.closed_at")) == 1                  # the damaged one; the missing one says nothing
