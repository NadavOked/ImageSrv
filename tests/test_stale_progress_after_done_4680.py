"""#4680 -- an old progress report that is processed AFTER `done` must not take it back.

**Measured on metal, 03/12 (run 011, loss 1 %):** the cloner finished (`apply 1674/1674`, read-back matched), the final
report was answered at 23:02:00, and the server then wrote `client_lost last=verifying` and failed the round
`written=0/1`. The server was slow (POSTs of 3-10 s); the agent cut each POST after 10 s but the server went on
processing them, so an old `verifying` and the final `done` were handled together.

#771 already keeps a terminal member as it is -- but it reads the row OUTSIDE the write lock, and the UPDATE did not
look at the state. So a report that had passed the check (its SELECT said `writing`) wrote over a `done` that landed
before it took the lock. Here the interleaving is made exact: `_settle` runs between the SELECT and the lock, and
there the other report is ingested to the end.

**Negative control** (server/agent/reports.py back to its base, `grep -c` on the guard 0): see the PR.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from server.agent import reports
from server.agent.reports import TERMINAL

from test_closed_session_report import _payload, _session

SID = "ses_4680"


def _final(mac: str, state: str) -> dict:
    return {"session_id": SID, "mac": mac, "state": state,
            "targets": [{"dev": "sda", "state": state, "bytes_written": 1674, "bytes_total": 1674}]}


def _stale(mac: str, state: str) -> dict:
    return {"session_id": SID, "mac": mac, "state": state,
            "targets": [{"dev": "sda", "state": "writing", "bytes_written": 900, "bytes_total": 1674}]}


def _member(conn) -> dict:
    return dict(conn.execute(
        "SELECT state, done, bytes_written, targets_json FROM session_members WHERE session_id = ?",
        (SID,)).fetchone())


def _journal_count(conn, event: str) -> int:
    return conn.execute("SELECT COUNT(*) FROM journal WHERE event = ?", (event,)).fetchone()[0]


def _land_between_the_check_and_the_lock(monkeypatch, conn, other: dict) -> list:
    """The first `_settle` (right after the SELECT of the report under test) ingests `other` to the end."""
    answers: list = []
    entered: list = []
    real = reports._settle

    def settle(c):
        if not entered:        # the nested ingest calls `_settle` too: only the first call is the interleaving
            entered.append(True)
            answers.append(reports.ingest(conn, other))
        return real(c)

    monkeypatch.setattr(reports, "_settle", settle)
    return answers


@pytest.mark.parametrize("final", TERMINAL)
@pytest.mark.parametrize("stale", ["writing", "verifying"])
def test_a_stale_report_that_passed_the_check_does_not_overwrite_a_terminal_state(server, monkeypatch, stale, final):
    """**The defect.** The final report lands while the stale one waits for the lock."""
    mac = _session(server, SID)
    conn = server["app"].state.ctx.conn
    answers = _land_between_the_check_and_the_lock(monkeypatch, conn, _final(mac, final))

    result = reports.ingest(conn, _stale(mac, stale))

    assert answers and answers[0]["ok"] is True, answers
    assert result == {"ok": True}, result
    row = _member(conn)
    assert row["state"] == final, row
    assert row["done"] == (1 if final == "done" else 0), row
    assert row["bytes_written"] == 1674, row
    assert json.loads(row["targets_json"])[0]["bytes_written"] == 1674, row


def test_the_final_report_is_journalled_once_and_the_stale_one_adds_nothing(server, monkeypatch):
    """A machine that finished says so once -- and a stale report is not a second `client_done`."""
    mac = _session(server, SID)
    conn = server["app"].state.ctx.conn
    _land_between_the_check_and_the_lock(monkeypatch, conn, _final(mac, "done"))

    reports.ingest(conn, _stale(mac, "verifying"))

    assert _journal_count(conn, "client_done") == 1
    assert _journal_count(conn, "client_verifying") == 0


def test_two_final_reports_at_once_are_one_transition(server, monkeypatch):
    """`done` that races another `done`: the second keeps the first's state and writes no second `client_done`."""
    mac = _session(server, SID)
    conn = server["app"].state.ctx.conn
    _land_between_the_check_and_the_lock(monkeypatch, conn, _final(mac, "done"))

    reports.ingest(conn, _final(mac, "done"))

    assert _member(conn)["state"] == "done"
    assert _journal_count(conn, "client_done") == 1


# --- what must keep working (passes before and after the fix) ------------------------------------------------------


@pytest.mark.parametrize("final", TERMINAL)
def test_a_stale_report_after_a_landed_terminal_state_is_still_dropped(server, final):
    """The #771 order (the terminal state is already there when the report is read): unchanged."""
    mac = _session(server, SID)
    conn = server["app"].state.ctx.conn
    assert reports.ingest(conn, _final(mac, final))["ok"] is True

    assert reports.ingest(conn, _stale(mac, "verifying")) == {"ok": True}

    row = _member(conn)
    assert row["state"] == final and row["bytes_written"] == 1674, row


def test_the_progress_of_a_machine_that_has_not_finished_is_still_written(server):
    """Not an over-broad guard: `writing` then `verifying` then `done` all land, in order."""
    mac = _session(server, SID)
    conn = server["app"].state.ctx.conn
    for state in ("writing", "verifying"):
        assert reports.ingest(conn, _payload(SID, mac, state))["ok"] is True
        assert _member(conn)["state"] == state
    assert reports.ingest(conn, _final(mac, "done"))["ok"] is True
    assert _member(conn)["state"] == "done"
    assert _journal_count(conn, "client_done") == 1


def test_a_member_marked_lost_that_reports_again_is_written(server):
    """`lost` is the server's word, not a terminal state of the agent: a machine that came back is written (#3064)."""
    mac = _session(server, SID)
    conn = server["app"].state.ctx.conn
    conn.execute("UPDATE session_members SET state = 'lost' WHERE session_id = ?", (SID,))
    conn.commit()

    assert reports.ingest(conn, _payload(SID, mac, "writing"))["ok"] is True

    assert _member(conn)["state"] == "writing"
