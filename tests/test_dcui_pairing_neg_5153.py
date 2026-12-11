"""#5153: what `tests/test_dcui_pairing.py` did not pin in `server/dcui/pairing.py`.

A mutation run (see the PR) left seven mutants of `pairing.py` alive: the exact moment a code is
"expired" and not just "closed", the read-back after a disconnect and after saving the address, the
journal line of a saved address, the unreadable-DB answers of `advertised()` and `open_code()`, and
the "no time" answer of `_epoch`. Each test below fails on one of them.
"""

from __future__ import annotations

import sqlite3

import pytest

from server import db
from server.dcui import pairing
from server.interserver import auth as interserver_auth, storage_nodes


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def test_a_code_is_expired_from_the_second_it_runs_out_and_closed_before_that(monkeypatch, conn):
    """Neither window is open: at `expires` exactly it is "expired", a second earlier it was closed early."""
    code = pairing.Code("ABCD-2345", "w1", 1000.0, "", "", "")
    monkeypatch.setattr(storage_nodes, "has_parent", lambda c: False)
    monkeypatch.setattr(storage_nodes, "pairing_window_id", lambda c: "w1")
    monkeypatch.setattr(interserver_auth, "pairing_window_status", lambda c, now: {"open": False})
    assert pairing.state(conn, code, 1000.0) == "expired"
    assert pairing.state(conn, code, 999.0) == "closed"


def test_a_primary_that_is_still_recorded_after_the_disconnect_is_a_failure_not_a_success(monkeypatch, conn):
    monkeypatch.setattr(storage_nodes, "unbind_parent_physical", lambda c: None)
    monkeypatch.setattr(storage_nodes, "has_parent", lambda c: True)
    result = pairing.disconnect(conn)
    assert result.ok is False and "still recorded" in result.message


def test_an_address_that_is_not_read_back_as_saved_is_a_failure_and_is_not_journaled(monkeypatch, conn):
    monkeypatch.setattr(storage_nodes, "set_advertised_url", lambda c, wanted: "https://elsewhere.example:1")
    result = pairing.save_advertised(conn, "203.0.113.40:7700")
    assert result.ok is False and "not read back" in result.message
    assert not conn.execute("SELECT 1 FROM journal WHERE event='dcui_advertised_url'").fetchone()


def test_a_saved_address_is_journaled_as_the_stored_value_and_a_cleared_one_as_cleared(conn):
    assert pairing.save_advertised(conn, "203.0.113.40:7700").ok
    assert pairing.save_advertised(conn, "").ok
    rows = [(r["detail"], r["user"]) for r in conn.execute(
        "SELECT detail, user FROM journal WHERE event='dcui_advertised_url' ORDER BY id")]
    assert rows == [("https://203.0.113.40:7700", "dcui"), ("cleared", "dcui")]


def test_an_unreadable_db_gives_an_empty_address_not_an_exception(monkeypatch, conn):
    def broken(c):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(storage_nodes, "advertised_url", broken)
    assert pairing.advertised(conn) == ""


@pytest.mark.parametrize("error", [sqlite3.OperationalError("database is locked"), ValueError("bad window")])
def test_a_window_that_cannot_be_opened_is_a_refusal_and_no_code(monkeypatch, conn, error):
    def broken(c):
        raise error
    monkeypatch.setattr(storage_nodes, "open_physical_pairing", broken)
    result, code = pairing.open_code(conn)
    assert (result.ok, code) == (False, None) and "could not be opened" in result.message


def test_no_time_is_epoch_zero_not_one():
    assert pairing._epoch(None) == 0.0
    assert pairing._epoch("") == 0.0
    assert pairing._epoch("2026-12-11T08:00:00") == pairing._epoch("2026-12-11T08:00:00+00:00")
