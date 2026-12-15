"""#5172 (wave 2 of #2215), part A: `server/system/timedrun.py`, `health_rows.py`, `busy_db.py`.

The existing tests pin the *shape* of what these files produce (a journal line that starts with the label, the
dictionary exists, a mocked `reason`), and a one-line mutation scan of the three files found what they never read:

* `timedrun`: the **seconds** in the journal line. Every existing test checks `startswith("... rc=0 in ")`, so
  `monotonic() - started` could become `monotonic() + started` in all four lines and still pass.
* `health_rows`: nothing checks the value of any field of `check()` nor the one-minute boundary of `last_seen()`.
* `busy_db`: every caller mocks `reason()`; no test gives it a real database, so no table, no state list and no
  order of the four branches is pinned.

Here each gets its own input and the exact output. **Negative control:** see the PR body (`--mutate-base`: the
production files are not changed in this PR).
"""

from __future__ import annotations

import logging
import subprocess

import pytest

from server.db import connect
from server.system import busy_db, health_rows, timedrun

LOGGER = "imagesrv.proc"


# --- timedrun: the seconds are the measured seconds --------------------------------------------------------

class _Clock:
    """`timedrun.time` with a monotonic clock the fake call moves by an exact amount."""

    def __init__(self, start: float = 100.0):
        self.now = start

    def monotonic(self) -> float:
        return self.now


def _install(monkeypatch, took: float, outcome):
    """A `subprocess.run` that takes exactly `took` seconds and then returns/raises `outcome`."""
    clock = _Clock()
    monkeypatch.setattr(timedrun, "time", clock)

    def run(argv, **kwargs):
        clock.now += took
        if isinstance(outcome, BaseException):
            raise outcome
        return subprocess.CompletedProcess(argv, outcome, "", "")

    monkeypatch.setattr(subprocess, "run", run)


def _lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == LOGGER]


@pytest.mark.parametrize("rc, level", [(0, logging.INFO), (3, logging.WARNING)])
def test_the_line_of_a_finished_call_carries_the_seconds_it_took(monkeypatch, caplog, rc, level):
    _install(monkeypatch, 2.5, rc)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        done = timedrun.run_timed(["x"], what="job")
    assert done.returncode == rc
    assert _lines(caplog) == [(level, f"job: rc={rc} in 2.50s")]


def test_the_line_of_a_check_true_failure_carries_the_seconds(monkeypatch, caplog):
    _install(monkeypatch, 4.25, subprocess.CalledProcessError(7, ["x"]))
    with caplog.at_level(logging.INFO, logger=LOGGER), pytest.raises(subprocess.CalledProcessError):
        timedrun.run_timed(["x"], what="job", check=True)
    assert _lines(caplog) == [(logging.WARNING, "job: rc=7 in 4.25s")]


def test_the_line_of_a_timeout_carries_the_seconds_and_the_limit(monkeypatch, caplog):
    _install(monkeypatch, 7.0, subprocess.TimeoutExpired(["x"], 5))
    with caplog.at_level(logging.INFO, logger=LOGGER), pytest.raises(subprocess.TimeoutExpired):
        timedrun.run_timed(["x"], what="job", timeout=5)
    assert _lines(caplog) == [(logging.WARNING, "job: timed out after 7.0s (limit 5s)")]


def test_the_line_of_a_call_that_could_not_start_carries_the_seconds(monkeypatch, caplog):
    _install(monkeypatch, 1.25, FileNotFoundError(2, "No such file"))
    with caplog.at_level(logging.INFO, logger=LOGGER), pytest.raises(FileNotFoundError):
        timedrun.run_timed(["x"], what="job")
    assert _lines(caplog) == [(logging.WARNING, "job: could not start (after 1.25s): [Errno 2] No such file")]


# --- health_rows: every field, and the one-minute boundary ---------------------------------------------------

def test_a_check_row_puts_each_argument_under_its_own_key():
    assert health_rows.check("disk", "Disk space", "warn", "90% full") == {
        "id": "disk", "label": "Disk space", "state": "warn", "detail": "90% full"}


@pytest.mark.parametrize("seconds, text", [
    (0, "נראה לאחרונה לפני פחות מדקה"),
    (59, "נראה לאחרונה לפני פחות מדקה"),
    (60, "נראה לאחרונה לפני 1 דק'"),
    (119, "נראה לאחרונה לפני 1 דק'"),
    (125, "נראה לאחרונה לפני 2 דק'"),
    (3600, "נראה לאחרונה לפני 60 דק'"),
])
def test_last_seen_says_less_than_a_minute_up_to_59_and_whole_minutes_from_60(seconds, text):
    assert health_rows.last_seen(seconds) == text


# --- busy_db: one real row per branch, in the order the file asks ---------------------------------------------

@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "busy.db")
    c.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    c.execute("INSERT INTO storage_nodes (id, label, base_url, credential_ref, enrolled_at)"
              " VALUES ('n', 'n', 'https://n.example', 'cred', 't')")
    c.commit()
    return c


def _session(conn, state):
    conn.execute(
        "INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
        " created_at, last_join_at, kind) VALUES (?, 'g', 'img', 'p', 1, 1, ?, 'x', 't', 0, 'unicast')",
        (f"s-{state}", state))
    conn.commit()


def _room_round(conn, state):
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at)"
                 " VALUES (?, 'img', 1, ?, 'x', 't')", (f"r-{state}", state))
    conn.commit()


def _task(conn, ttype, state):
    conn.execute(
        "INSERT INTO tasks (id, mac, type, disk, image_id, name, state, created_by, created_at, updated_at)"
        " VALUES (?, 'aa:bb:cc:00:51:72', ?, 'sda', 'img', 'n', ?, 'x', 't', 't')", (f"t-{ttype}-{state}", ttype, state))
    conn.commit()


def _transfer(conn, state):
    conn.execute(
        "INSERT INTO storage_transfers (id, node_id, image_id, image_name, state, started_by, created_at, updated_at)"
        " VALUES (?, 'n', 'img', 'img', ?, 'x', 't', 't')", (f"x-{state}", state))
    conn.commit()


def test_an_empty_database_is_not_busy(conn):
    assert busy_db.reason(conn) is None


@pytest.mark.parametrize("state, busy", [("open", True), ("running", True), ("failed", False), ("closed", False)])
def test_a_distribution_round_busies_the_server_only_while_open_or_running(conn, state, busy):
    _session(conn, state)
    assert busy_db.reason(conn) == ("יש סבב הפצה פתוח או רץ" if busy else None)


@pytest.mark.parametrize("state, busy", [("active", True), ("closing", True), ("failed", False), ("closed", False)])
def test_a_room_round_busies_the_server_only_while_active_or_closing(conn, state, busy):
    _room_round(conn, state)
    assert busy_db.reason(conn) == ("יש סבב חדר פתוח או רץ" if busy else None)


@pytest.mark.parametrize("ttype, state, busy", [
    ("capture", "running", True),
    ("capture", "pending", False),
    ("capture", "done", False),
    ("deploy", "running", False),      # only a capture holds the server (#1956)
])
def test_only_a_running_capture_busies_the_server(conn, ttype, state, busy):
    _task(conn, ttype, state)
    assert busy_db.reason(conn) == ("קליטת אימג' רצה" if busy else None)


@pytest.mark.parametrize("state, busy", [("queued", True), ("sending", True), ("verifying", True),
                                         ("done", False), ("failed", False)])
def test_a_transfer_between_sites_busies_the_server_until_it_is_done_or_failed(conn, state, busy):
    _transfer(conn, state)
    assert busy_db.reason(conn) == ("העברת אימג' בין אתרים רצה" if busy else None)


def test_the_first_branch_that_matches_names_the_reason(conn):
    _transfer(conn, "queued")
    _task(conn, "capture", "running")
    _room_round(conn, "active")
    _session(conn, "open")
    assert busy_db.reason(conn) == "יש סבב הפצה פתוח או רץ"
    conn.execute("DELETE FROM sessions")
    conn.commit()
    assert busy_db.reason(conn) == "יש סבב חדר פתוח או רץ"
    conn.execute("DELETE FROM room_rounds")
    conn.commit()
    assert busy_db.reason(conn) == "קליטת אימג' רצה"
    conn.execute("DELETE FROM tasks")
    conn.commit()
    assert busy_db.reason(conn) == "העברת אימג' בין אתרים רצה"
