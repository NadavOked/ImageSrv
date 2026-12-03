"""#3066 (Nadav 01/12): remote mode -- the deploy user's phone login on the console, no MFA, switch off by default.

What is pinned here:
  * the switch `remote_mode_enabled` is off by default, only an admin writes it, and the change is
    in the journal with the name of whoever made it;
  * switch off: the deploy user is refused on the console exactly as in #1073 (403 deploy_no_console, no cookie);
  * switch on: password alone is enough -- even for a deploy user flagged with MFA -- and the cookie
    is `remote`, not a console session;
  * that cookie opens `/api/console/remote/` and nothing else (everything else: the same 403), it is
    refused on the agent port, and turning the switch off ends it on the next request;
  * the deploy role boundary and the admin login are unchanged.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from server.app import create_agent_app, create_console_app
from server.console import auth, remote_mode

DEPLOY = {"username": "labtech", "password": "deploy-pass-1"}


def _console(server):
    return TestClient(create_console_app(server["app"].state.runtime))


def _set(server, on: bool):
    r = server["admin"].post("/api/console/settings", json={remote_mode.SETTING: on})
    assert r.status_code == 200, r.text


def _remote_login(server):
    _set(server, True)
    console = _console(server)
    r = console.post("/api/console/login", json=DEPLOY)
    assert r.status_code == 200, r.text
    return console, r


def _probe_app(server) -> TestClient:
    """A real route under the remote prefix and one outside it, behind the real `current_user`."""
    current_user, _admin_only = auth.dependencies(server["ctx"].conn)
    app = FastAPI()

    @app.get("/api/console/remote/ping")
    def inside(user=Depends(current_user)):
        return {"user": user[0], "role": user[1]}

    @app.get("/api/console/elsewhere")
    def outside(user=Depends(current_user)):
        return {"user": user[0]}

    return TestClient(app)


def test_the_switch_is_off_by_default_and_only_an_admin_writes_it(server):
    assert server["admin"].get("/api/console/settings").json()[remote_mode.SETTING] == "false"
    assert server["deploy"].post("/api/console/settings", json={remote_mode.SETTING: True}).status_code == 403
    assert server["anon"].post("/api/console/settings", json={remote_mode.SETTING: True}).status_code == 401
    _set(server, True)
    assert server["admin"].get("/api/console/settings").json()[remote_mode.SETTING] == "true"
    row = server["ctx"].conn.execute(
        "SELECT user, detail FROM journal WHERE event = 'setting_change' ORDER BY id DESC LIMIT 1").fetchone()
    assert (row["user"], row["detail"]) == ("noc", "remote_mode_enabled=true")


def test_switch_off_the_deploy_user_is_refused_as_before(server):
    console = _console(server)
    r = console.post("/api/console/login", json=DEPLOY)
    assert r.status_code == 403 and r.json()["error"] == auth.DEPLOY_NO_CONSOLE
    assert auth.COOKIE_NAME not in console.cookies


def test_switch_on_password_alone_opens_a_remote_session(server):
    console, r = _remote_login(server)
    assert r.json()["role"] == "deploy" and r.json()["remote"] is True
    found = auth.read_session(server["ctx"].conn, console.cookies.get(auth.COOKIE_NAME))
    assert found is not None and found.purpose == auth.PURPOSE_REMOTE and found.role == "deploy"
    assert server["ctx"].conn.execute(
        "SELECT 1 FROM journal WHERE event = 'login' AND detail = 'remote' AND user = ?",
        ("labtech",)).fetchone() is not None


def test_a_deploy_user_flagged_with_mfa_still_enters_without_a_code(server):
    server["ctx"].conn.execute("UPDATE users SET mfa_enabled = 1 WHERE username = 'labtech'")
    server["ctx"].conn.commit()
    _console_, r = _remote_login(server)
    assert "mfa_required" not in r.json() and r.json()["remote"] is True


def test_a_wrong_password_is_still_401_with_the_switch_on(server):
    _set(server, True)
    console = _console(server)
    assert console.post("/api/console/login", json={**DEPLOY, "password": "nope"}).status_code == 401
    assert auth.COOKIE_NAME not in console.cookies


def test_the_remote_cookie_is_not_a_console_session(server):
    console, _ = _remote_login(server)
    for path in ("/api/console/me", "/api/console/users", "/api/console/settings",
                 "/api/console/images", "/api/console/monitor/settings"):
        r = console.get(path)
        assert r.status_code == 403, (path, r.status_code, r.text)
        assert r.json()["detail"] == auth.DEPLOY_NO_CONSOLE_HE, (path, r.text)
    r = console.post("/api/console/users", json={"username": "evil", "password": "Aa12345!", "role": "admin"})
    assert r.status_code == 403
    assert server["ctx"].conn.execute("SELECT 1 FROM users WHERE username='evil'").fetchone() is None


def test_the_remote_cookie_opens_the_remote_prefix_only(server):
    _console_, _ = _remote_login(server)
    probe = _probe_app(server)
    probe.cookies.set(auth.COOKIE_NAME, _console_.cookies.get(auth.COOKIE_NAME))
    ok = probe.get("/api/console/remote/ping")
    assert ok.status_code == 200 and ok.json() == {"user": "labtech", "role": "deploy"}
    assert probe.get("/api/console/elsewhere").status_code == 403


def test_turning_the_switch_off_ends_the_remote_session_at_once(server):
    console, _ = _remote_login(server)
    probe = _probe_app(server)
    probe.cookies.set(auth.COOKIE_NAME, console.cookies.get(auth.COOKIE_NAME))
    assert probe.get("/api/console/remote/ping").status_code == 200
    _set(server, False)
    r = probe.get("/api/console/remote/ping")
    assert r.status_code == 403 and r.json()["detail"] == auth.DEPLOY_NO_CONSOLE_HE


def test_the_remote_cookie_is_refused_on_the_agent_port(server):
    console, _ = _remote_login(server)
    agent = TestClient(create_agent_app(server["app"].state.runtime))
    agent.cookies.set(auth.COOKIE_NAME, console.cookies.get(auth.COOKIE_NAME))
    for path in ("/api/console/images", "/api/console/folders"):
        assert agent.get(path).status_code in (401, 403), path


def test_the_remote_user_can_log_out_and_the_cookie_dies(server):
    console, _ = _remote_login(server)
    token = console.cookies.get(auth.COOKIE_NAME)
    assert console.post("/api/console/logout").status_code == 200
    assert auth.read_session(server["ctx"].conn, token) is None


def test_admin_login_and_a_full_admin_session_are_unchanged(server):
    _set(server, True)
    probe = _probe_app(server)
    admin_token = server["admin"].cookies.get(auth.COOKIE_NAME)
    probe.cookies.set(auth.COOKIE_NAME, admin_token)
    assert probe.get("/api/console/elsewhere").status_code == 200
    assert probe.get("/api/console/remote/ping").status_code == 200
