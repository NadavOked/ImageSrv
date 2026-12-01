"""#2750 (slice 6, security fix): the MFA routes keep their one-at-a-time order after they moved off the event loop.

On the loop `/login/mfa`, `/me/mfa/verify` and `/me/mfa/enable` ran one request at a time, so the guard's check, the code
check, the failure count and the use of the challenge or of the TOTP step could not interleave between requests. In
`run_in_threadpool` they can: parallel guesses all pass `login_guard.check` before the first one is counted, and one code
(or one challenge) is accepted twice. The fix: the four routes run under one lock, the challenge is claimed with an atomic
DELETE (`rowcount == 1`) before the code is checked, and `mfa_last_step` is stored only when it moves forward.

To make the interleaving certain and not a matter of timing, `totp.verify_totp` is slowed down: every request is inside
the check-to-count window while the others arrive. Each test fails on the version without the fix.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from conftest import complete_console_login
from server.app import create_console_app
from server.console import login_guard, totp

PW = "Aa12345!"
SLOW = 0.4


@pytest.fixture(autouse=True)
def _mfa_required_for_admins(monkeypatch):
    """As in test_login_mfa: the admins must enrol, so `complete_console_login` sets MFA up."""
    from server import db
    monkeypatch.setitem(db.DEFAULT_SETTINGS, "mfa_required_for_admins", "true")


@pytest.fixture()
def slow_verify(monkeypatch):
    real = totp.verify_totp

    def slow(*args, **kwargs):
        time.sleep(SLOW)
        return real(*args, **kwargs)

    monkeypatch.setattr(totp, "verify_totp", slow)


def _client(server):
    return TestClient(create_console_app(server["app"].state.runtime))


def _enrolled(server, name):
    """An admin with MFA on and a live session; the step of the enrolling code is free again."""
    assert server["admin"].post("/api/console/users", json={
        "username": name, "password": PW, "role": "admin"}).status_code == 200
    session = _client(server)
    complete_console_login(session, server["ctx"].conn, name, PW)
    server["ctx"].conn.execute("UPDATE users SET mfa_last_step = NULL WHERE username = ?", (name,))
    server["ctx"].conn.commit()
    secret = server["ctx"].conn.execute(
        "SELECT mfa_secret FROM users WHERE username = ?", (name,)).fetchone()["mfa_secret"]
    return session, secret


def _challenge(server, name):
    return _client(server).post("/api/console/login", json={"username": name, "password": PW}).json()["challenge"]


def _parallel(calls):
    with ThreadPoolExecutor(len(calls)) as pool:
        futures = [pool.submit(call) for call in calls]
        return [f.result() for f in futures]


def test_one_challenge_used_by_two_parallel_requests_logs_in_once(server, slow_verify):
    _enrolled(server, "race1")
    challenge = _challenge(server, "race1")
    code = totp.totp_code(server["ctx"].conn.execute(
        "SELECT mfa_secret FROM users WHERE username = 'race1'").fetchone()["mfa_secret"])

    def attempt():
        return _client(server).post("/api/console/login/mfa", json={"challenge": challenge, "code": code})

    statuses = sorted(r.status_code for r in _parallel([attempt, attempt]))
    assert statuses == [200, 401], statuses


def test_one_totp_code_with_two_challenges_logs_in_once(server, slow_verify):
    _enrolled(server, "race2")
    first, second = _challenge(server, "race2"), _challenge(server, "race2")
    code = totp.totp_code(server["ctx"].conn.execute(
        "SELECT mfa_secret FROM users WHERE username = 'race2'").fetchone()["mfa_secret"])

    def attempt(challenge):
        return lambda: _client(server).post("/api/console/login/mfa", json={"challenge": challenge, "code": code})

    statuses = sorted(r.status_code for r in _parallel([attempt(first), attempt(second)]))
    assert statuses == [200, 401], statuses


def test_parallel_wrong_codes_are_counted_and_the_guard_stops_them(server, slow_verify):
    session, secret = _enrolled(server, "race3")
    wrong = f"{(int(totp.totp_code(secret)) + 1) % 1_000_000:06d}"
    total = login_guard.DELAY_AFTER + 3

    def attempt():
        guess = _client(server)
        guess.cookies.update(session.cookies)
        return guess.post("/api/console/me/mfa/verify", json={"code": wrong})

    statuses = [r.status_code for r in _parallel([attempt] * total)]
    # Without the lock all of them pass the check before the first failure is counted: no 429 at all.
    assert statuses.count(401) == login_guard.DELAY_AFTER, statuses
    assert statuses.count(429) == total - login_guard.DELAY_AFTER, statuses
