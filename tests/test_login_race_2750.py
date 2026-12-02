"""#2750 (slice 3): /login leaves the event loop and keeps its one-at-a-time order.

On the loop the password check, the guard's `check` and the failure count of one login could not interleave with another
login's. In `run_in_threadpool` they can: parallel wrong passwords all pass `login_guard.check` before the first failure is
counted, and the attempt limit does not stop a guesser. `finish_login` runs the part after the body is read under the same
lock as the MFA routes (`mfa._serialized`). `users.verify` is slowed down so the interleaving is certain, not a matter of timing.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from server.app import create_console_app
from server.console import login_guard, users

PW = "Aa12345!"
SLOW = 0.3


def test_parallel_wrong_passwords_are_counted_and_the_guard_stops_them(server, monkeypatch):
    assert server["admin"].post("/api/console/users", json={
        "username": "racelogin", "password": PW, "role": "admin"}).status_code == 200
    real = users.verify

    def slow(*args, **kwargs):
        time.sleep(SLOW)
        return real(*args, **kwargs)

    monkeypatch.setattr(users, "verify", slow)
    total = login_guard.DELAY_AFTER + 3

    def attempt():
        client = TestClient(create_console_app(server["app"].state.runtime))
        return client.post("/api/console/login", json={"username": "racelogin", "password": "wrong-" + PW})

    with ThreadPoolExecutor(total) as pool:
        futures = [pool.submit(attempt) for _ in range(total)]
        statuses = [f.result().status_code for f in futures]
    # Without the lock all of them pass the check before the first failure is counted: no 429 at all.
    assert statuses.count(401) == login_guard.DELAY_AFTER, statuses
    assert statuses.count(429) == total - login_guard.DELAY_AFTER, statuses
