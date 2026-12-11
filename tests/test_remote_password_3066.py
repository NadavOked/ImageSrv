"""#3066: "שנה סיסמה" in the remote-mode account menu (mockup 01/12) -- your own password only.

Nadav 10/10: a typed password change is for yourself; another user's password is a reset, in the full console.
The remote cookie is allowed on `/api/console/remote/` alone, so the console's `/me/password` is closed to it
(403) and the phone needs its own route under the prefix. Pinned here:
  * the deploy user and the admin change their OWN password from the phone (the body names no user);
  * the cookie it gives back is a remote one: still 403 on the full console (no MFA in remote mode, Nadav 01/12);
  * the old sessions end (#1120) and the new password is the one that logs in;
  * a wrong current password is 400, changes nothing, and counts like a failed login (#2414);
  * a password that breaks the policy is 400 and changes nothing;
  * the switch off = 403, like every other route under the prefix.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from server.app import create_console_app
from server.console import auth, remote_mode, users

URL = "/api/console/remote/me/password"
NEW_PW = "New-pass-77!"


def _set(server, on: bool):
    assert server["admin"].post("/api/console/settings", json={remote_mode.SETTING: on}).status_code == 200


def _login(server, username, password, remote=False):
    client = TestClient(create_console_app(server["app"].state.runtime))
    body = {"username": username, "password": password}
    if remote:
        body["remote"] = True
    r = client.post("/api/console/login", json=body)
    return client, r


def _remote(server, username, password):
    _set(server, True)
    client, r = _login(server, username, password, remote=True)
    assert r.status_code == 200 and r.json()["remote"] is True, r.text
    return client


@pytest.mark.parametrize("username,password", [("labtech", "deploy-pass-1"), ("noc", "admin-pass-123")])
def test_the_phone_changes_its_own_password_and_stays_in_remote_mode(server, username, password):
    client = _remote(server, username, password)
    old_cookie = client.cookies.get(auth.COOKIE_NAME)
    r = client.post(URL, json={"current_password": password, "new_password": NEW_PW})
    assert r.status_code == 200 and r.json() == {"ok": True}, r.text
    conn = server["ctx"].conn
    assert users.verify(conn, username, NEW_PW) is not None
    assert users.verify(conn, username, password) is None
    # the phone goes on, with a new cookie that is still a remote one
    assert client.cookies.get(auth.COOKIE_NAME) != old_cookie
    assert client.get("/api/console/remote/me").json()["username"] == username
    assert client.get("/api/console/me").status_code == 403
    # the session from before the change is over (#1120)
    stale = TestClient(create_console_app(server["app"].state.runtime))
    stale.cookies.set(auth.COOKIE_NAME, old_cookie)
    assert stale.get("/api/console/remote/me").status_code == 401
    # and the new password is the one that logs in
    assert _login(server, username, NEW_PW, remote=True)[1].status_code == 200
    assert _login(server, username, password, remote=True)[1].status_code == 401


def test_a_wrong_current_password_changes_nothing_and_counts_as_a_failed_login(server):
    client = _remote(server, "labtech", "deploy-pass-1")
    r = client.post(URL, json={"current_password": "not-it-1!", "new_password": NEW_PW})
    assert r.status_code == 400 and r.json()["detail"] == "הסיסמה הנוכחית שגויה"
    conn = server["ctx"].conn
    assert users.verify(conn, "labtech", "deploy-pass-1") is not None
    assert users.verify(conn, "labtech", NEW_PW) is None
    assert conn.execute("SELECT COUNT(*) FROM login_account_failures WHERE username = 'labtech'").fetchone()[0] >= 1


def test_a_new_password_that_breaks_the_policy_is_refused(server):
    client = _remote(server, "labtech", "deploy-pass-1")
    r = client.post(URL, json={"current_password": "deploy-pass-1", "new_password": "short"})
    assert r.status_code == 400 and "8" in r.json()["detail"]
    assert users.verify(server["ctx"].conn, "labtech", "deploy-pass-1") is not None


def test_only_your_own_password_the_body_cannot_name_another_user(server):
    client = _remote(server, "labtech", "deploy-pass-1")
    r = client.post(URL, json={"username": "noc", "current_password": "deploy-pass-1", "new_password": NEW_PW})
    assert r.status_code == 200
    conn = server["ctx"].conn
    assert users.verify(conn, "noc", "admin-pass-123") is not None        # the admin is untouched
    assert users.verify(conn, "labtech", NEW_PW) is not None


def test_switch_off_closes_it_and_anonymous_gets_401(server):
    client = _remote(server, "labtech", "deploy-pass-1")
    _set(server, False)
    assert client.post(URL, json={"current_password": "deploy-pass-1", "new_password": NEW_PW}).status_code == 403
    assert users.verify(server["ctx"].conn, "labtech", "deploy-pass-1") is not None
    anon = TestClient(create_console_app(server["app"].state.runtime))
    assert anon.post(URL, json={"current_password": "x", "new_password": NEW_PW}).status_code == 401
