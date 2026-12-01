"""#2944 -- a monitor refusal is written on the machine the browser asked for, and on no other.

The Issue named two guesses for "מוניטור לא נפתח -- HP-BUILD-2" in the history of cloner 2: the filter
is wrong, or the row is written on the wrong MAC. aa3c87d17 fixed the filter (a row with a structural
target is found only at its own target; tests/test_journal_target_1296.py builds the rows by hand). This
file holds the other half with a REAL refusal: the row `RefusalLog` writes carries the canonical MAC of
the machine in the URL -- even when the browser spells it in capitals with dashes -- so the history of
any other machine never has it.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.console import monitor
from test_monitor import MAC, FakeMachine, prepare_secret_machine
from test_monitor_refusal_journal_1855 import _client, _closed

OTHER = "78:ac:c0:9b:11:c2"


def _refusal_targets(server) -> list:
    return [r["machine"] for r in server["ctx"].conn.execute(
        "SELECT machine FROM journal WHERE event = 'monitor_refused' ORDER BY id")]


def _history(server, mac: str) -> list:
    r = server["admin"].get("/api/console/journal", params={"machine": mac})
    assert r.status_code == 200, r.text
    return [row["event"] for row in r.json()]


def test_a_refusal_is_written_on_the_canonical_mac_of_the_machine_in_the_url(server):
    prepare_secret_machine(server)
    client = _client(server, lambda: FakeMachine(result=1))
    capitals = "/api/console/monitor/" + MAC.upper().replace(":", "-")
    assert _closed(client, capitals)[0] == monitor.WS_MACHINE_AUTH
    assert _refusal_targets(server) == [MAC]


def test_the_history_of_another_machine_does_not_have_the_refusal_and_the_right_one_does(server):
    prepare_secret_machine(server)
    assert _closed(_client(server, lambda: FakeMachine(result=1)), f"/api/console/monitor/{MAC}")[0] == monitor.WS_MACHINE_AUTH
    assert "monitor_refused" in _history(server, MAC)
    assert "monitor_refused" not in _history(server, OTHER)


def test_a_path_that_is_not_a_mac_is_written_on_no_machine(server):
    """4404: nothing in the URL names a machine, so no machine's history gets the row."""
    assert _closed(_client(server, FakeMachine), "/api/console/monitor/not-a-mac")[0] == 4404
    assert _refusal_targets(server) == [None]
    assert "monitor_refused" not in _history(server, MAC)
