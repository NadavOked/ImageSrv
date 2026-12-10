"""#3066 (Nadav 01/12), slice 2: which screen `/console/` serves, and the deploy actions under `/api/console/remote/`.

Pinned here:
  * the same console address; from a phone the remote screen, from a computer the console as today, and
    when the device is not certain (no headers, an unknown User-Agent) the console (principle 1);
  * Client Hints win over the User-Agent; a manual choice (`?ui=`, remembered in a cookie) wins over both;
  * switch off = always the console, whatever the device or the saved choice;
  * `/api/console/remote/` carries images and rounds only (everything else under it does not exist),
    the deploy user and the admin both enter, the switch is read on every request, and the deploy user
    does not answer the "cloner restarted" question (an admin does).
The screen (remote.html + remote.css + remote.js, from the mockup Nadav approved on 01/12) gets the switch state from the
server, and the script may call nothing but what this prefix serves.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from server.app import create_agent_app, create_console_app
from server.console import auth, remote_mode

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
PHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
ANDROID_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
TABLET_UA = "Mozilla/5.0 (Linux; Android 14; SM-X900) AppleWebKit/537.36 Chrome/120 Safari/537.36"
DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
ODD_UA = "curl/8.0"
DEPLOY = {"username": "labtech", "password": "deploy-pass-1"}
ADMIN = {"username": "noc", "password": "admin-pass-123"}
REMOTE_MARK = "מצב שלט — ImageSrv"       # the <title> of server/static/remote.html
CONSOLE_MARK = 'src="console.js?v='


def _set(server, on: bool):
    assert server["admin"].post("/api/console/settings", json={remote_mode.SETTING: on}).status_code == 200


def _client(server) -> TestClient:
    return TestClient(create_console_app(server["app"].state.runtime))


def _get(server, ua=None, hint=None, path="/console/", cookie=None):
    headers = {}
    if ua is not None:
        headers["user-agent"] = ua
    if hint is not None:
        headers["sec-ch-ua-mobile"] = hint
    client = _client(server)
    if cookie:
        client.cookies.set(remote_mode.UI_COOKIE, cookie, path="/console")
    return client.get(path, headers=headers)


def _is_remote(r) -> bool:
    assert r.status_code == 200
    assert (REMOTE_MARK in r.text) != (CONSOLE_MARK in r.text), "exactly one of the two screens"
    return REMOTE_MARK in r.text


# --- the three device states ---------------------------------------------------------------------

@pytest.mark.parametrize("headers,expected", [
    ({"user-agent": PHONE_UA}, remote_mode.PHONE),
    ({"user-agent": ANDROID_UA}, remote_mode.PHONE),
    ({"sec-ch-ua-mobile": "?1"}, remote_mode.PHONE),
    ({"user-agent": DESKTOP_UA}, remote_mode.COMPUTER),
    ({"user-agent": TABLET_UA}, remote_mode.UNKNOWN),      # an Android tablet is not a phone: console
    ({"sec-ch-ua-mobile": "?0"}, remote_mode.COMPUTER),
    ({"sec-ch-ua-mobile": "?1", "user-agent": DESKTOP_UA}, remote_mode.PHONE),      # the hint wins
    ({"sec-ch-ua-mobile": "?0", "user-agent": PHONE_UA}, remote_mode.COMPUTER),
    ({}, remote_mode.UNKNOWN),
    ({"user-agent": ODD_UA}, remote_mode.UNKNOWN),
    ({"sec-ch-ua-mobile": "garbage"}, remote_mode.UNKNOWN),
])
def test_detect_phone_computer_unknown(headers, expected):
    assert remote_mode.detect(headers) == expected


def test_a_phone_gets_the_remote_screen_when_the_switch_is_on(server):
    _set(server, True)
    assert _is_remote(_get(server, ua=PHONE_UA))
    assert _is_remote(_get(server, hint="?1"))
    assert _is_remote(_get(server, ua=ANDROID_UA, path="/console/index.html"))


def test_a_computer_gets_the_console_as_today(server):
    _set(server, True)
    assert not _is_remote(_get(server, ua=DESKTOP_UA))
    assert not _is_remote(_get(server, hint="?0"))
    assert not _is_remote(_get(server, ua=TABLET_UA))


def test_when_it_is_not_certain_the_console_is_served(server):
    _set(server, True)
    assert not _is_remote(_get(server))
    assert not _is_remote(_get(server, ua=ODD_UA))
    assert not _is_remote(_get(server, hint="x"))


def test_the_answer_varies_by_device_so_a_cache_cannot_mix_them_up(server):
    _set(server, True)
    vary = _get(server, ua=PHONE_UA).headers["vary"].lower()
    assert "user-agent" in vary and "sec-ch-ua-mobile" in vary and "cookie" in vary


def test_switch_off_every_device_gets_the_console(server):
    assert not _is_remote(_get(server, ua=PHONE_UA))
    assert not _is_remote(_get(server, hint="?1"))
    assert not _is_remote(_get(server, ua=PHONE_UA, path="/console/?ui=remote"))
    assert not _is_remote(_get(server, ua=PHONE_UA, cookie=remote_mode.UI_REMOTE))


# --- the manual choice ---------------------------------------------------------------------------

def test_a_manual_choice_beats_detection_and_is_remembered_in_a_cookie(server):
    _set(server, True)
    r = _get(server, ua=DESKTOP_UA, path="/console/?ui=remote")
    assert _is_remote(r) and remote_mode.UI_COOKIE + "=remote" in r.headers["set-cookie"]
    r = _get(server, ua=PHONE_UA, path="/console/?ui=full")
    assert not _is_remote(r) and remote_mode.UI_COOKIE + "=full" in r.headers["set-cookie"]
    # the next visit has no query: the cookie decides, against the device
    assert _is_remote(_get(server, ua=DESKTOP_UA, cookie="remote"))
    assert not _is_remote(_get(server, ua=PHONE_UA, cookie="full"))
    # a query beats an older cookie
    assert not _is_remote(_get(server, ua=PHONE_UA, path="/console/?ui=full", cookie="remote"))


def test_a_value_that_is_not_a_choice_is_ignored_and_not_stored(server):
    _set(server, True)
    r = _get(server, ua=PHONE_UA, path="/console/?ui=banana")
    assert _is_remote(r) and "set-cookie" not in r.headers          # detection decides
    assert not _is_remote(_get(server, ua=DESKTOP_UA, cookie="banana"))


def test_the_page_links_to_the_full_view_without_a_script(server):
    assert "/console/?ui=full" in _get(server, ua=PHONE_UA, path="/console/remote.html").text


def test_the_remote_page_carries_the_switch_state_from_the_server(server):
    on = 'name="remote-mode" content="1"'
    off = 'name="remote-mode" content="0"'
    assert off in _get(server, ua=PHONE_UA, path="/console/remote.html").text
    _set(server, True)
    page = _get(server, ua=PHONE_UA, path="/console/remote.html").text
    assert on in page and "__REMOTE_ON__" not in page and "__IMAGESRV_V__" not in page
    _set(server, False)
    assert off in _get(server, ua=PHONE_UA, path="/console/remote.html").text


def test_the_screen_assets_are_served(server):
    for name in ("remote.js", "remote.css"):
        r = _get(server, path="/console/" + name)
        assert r.status_code == 200 and len(r.text) > 1000, name


def test_the_console_user_menu_links_to_the_remote_screen():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "location.href='/console/remote.html'" in index and "למצב שלט" in index


def test_the_script_calls_only_what_the_remote_prefix_serves():
    """The script is a client of `/api/console/remote/` (images and rounds) plus login and logout -- nothing else."""
    js = (STATIC / "remote.js").read_text(encoding="utf-8")
    prefixed = set(re.findall(r'API \+ "(/[a-z/]*)', js))
    assert prefixed == {"/me", "/me/password", "/images", "/room", "/room/suggest", "/room/start", "/room/wake",
                        "/room/drawer/cancel", "/room/close", "/room/interrupt", "/monitor/"}, prefixed
    assert set(re.findall(r'"(/api/console/[a-z/]+)"', js)) - {"/api/console/remote"} == {"/api/console/login", "/api/console/logout"}
    assert "confirm_name" in js and "prompt(" not in js and "confirm(" not in js      # no typed word, no browser dialogs


# --- /api/console/remote/ ------------------------------------------------------------------------

def _remote_deploy(server):
    _set(server, True)
    client = _client(server)
    assert client.post("/api/console/login", json=DEPLOY).json()["remote"] is True
    return client


def test_the_deploy_user_reads_images_and_the_room_through_the_remote_prefix(server):
    client = _remote_deploy(server)
    me = client.get("/api/console/remote/me")
    assert me.status_code == 200 and me.json() == {"username": "labtech", "role": "deploy"}
    images = client.get("/api/console/remote/images")
    assert images.status_code == 200 and images.json() == server["admin"].get("/api/console/images").json()
    room = client.get("/api/console/remote/room")
    assert room.status_code == 200 and "machines" in room.json()
    assert client.get("/api/console/remote/room/suggest?target_drives=2").status_code in (200, 400)


def test_rounds_actions_reach_the_same_code_as_the_console(server):
    client = _remote_deploy(server)
    # no round is open: the room's own refusals (409/400), not 403 and not 404
    assert client.post("/api/console/remote/room/start").status_code == 409
    assert client.post("/api/console/remote/room/close", json={"confirm_name": "x"}).status_code in (400, 409)
    assert client.post("/api/console/remote/room/drawer/cancel",
                       json={"mac": "aa:bb:cc:dd:ee:01", "dev": "sda"}).status_code == 409
    assert client.post("/api/console/remote/room", json={"image_id": "nope", "target_drives": 1}).status_code in (400, 409)
    assert client.post("/api/console/remote/room/wake", json={"macs": []}).status_code in (200, 400, 503)


def test_nothing_else_exists_under_the_remote_prefix(server):
    client = _remote_deploy(server)
    for method, path in (("get", "/api/console/remote/users"), ("get", "/api/console/remote/settings"),
                         ("get", "/api/console/remote/room/driver-models"),
                         ("post", "/api/console/remote/room/missing/aa:bb:cc:dd:ee:01/poweroff"),
                         ("get", "/api/console/remote/monitor/machines"), ("post", "/api/console/remote/users")):
        assert getattr(client, method)(path).status_code == 404, path
    for path in ("/api/console/room", "/api/console/images"):
        assert client.get(path).status_code == 403, path       # the regular console is still closed to it
    assert client.post("/api/console/room/poweroff").status_code == 403


def test_the_deploy_user_does_not_answer_the_question_an_admin_does(server):
    client = _remote_deploy(server)
    r = client.post("/api/console/remote/room/interrupt", json={"answer": "close"})
    assert r.status_code == 403
    r = server["admin"].post("/api/console/remote/room/interrupt", json={"answer": "close"})
    assert r.status_code == 409          # the room's own answer: no open question; not a role refusal


def test_an_admin_enters_the_remote_prefix_with_the_regular_session(server):
    _set(server, True)
    assert server["admin"].get("/api/console/remote/me").json()["role"] == "admin"
    assert server["admin"].get("/api/console/remote/room").status_code == 200


def test_the_switch_is_read_on_every_request_for_both_roles(server):
    client = _remote_deploy(server)
    assert client.get("/api/console/remote/me").status_code == 200
    assert server["admin"].get("/api/console/remote/me").status_code == 200
    _set(server, False)
    r = client.get("/api/console/remote/me")
    assert r.status_code == 403 and r.json()["detail"] == auth.DEPLOY_NO_CONSOLE_HE
    r = server["admin"].get("/api/console/remote/me")
    assert r.status_code == 403 and r.json()["detail"] == remote_mode.OFF_HE      # an admin never gets the deploy text
    assert server["admin"].get("/api/console/me").status_code == 200       # the console itself is untouched


def test_anonymous_gets_401_and_the_agent_port_does_not_serve_the_prefix(server):
    _set(server, True)
    assert _client(server).get("/api/console/remote/me").status_code == 401
    client = _remote_deploy(server)
    agent = TestClient(create_agent_app(server["app"].state.runtime))
    agent.cookies.set(auth.COOKIE_NAME, client.cookies.get(auth.COOKIE_NAME))
    assert agent.get("/api/console/remote/me").status_code in (401, 403, 404)
    assert agent.get("/api/console/remote/images").status_code in (401, 403, 404)


# --- the admin in remote mode (Nadav 01/12: no MFA for anyone in remote mode; the full console keeps it) ----

def _mfa_on(server, username="noc"):
    server["ctx"].conn.execute("UPDATE users SET mfa_enabled = 1 WHERE username = ?", (username,))
    server["ctx"].conn.commit()


def _remote_admin(server):
    _set(server, True)
    client = _client(server)
    r = client.post("/api/console/login", json={**ADMIN, "remote": True})
    assert r.status_code == 200, r.text
    assert r.json()["remote"] is True and r.json()["role"] == "admin" and "mfa_required" not in r.json()
    return client


def test_an_admin_with_mfa_on_enters_remote_mode_with_the_password_alone(server):
    _mfa_on(server)
    client = _remote_admin(server)
    assert client.get("/api/console/remote/me").json() == {"username": "noc", "role": "admin"}
    assert client.get("/api/console/remote/images").status_code == 200
    assert client.get("/api/console/remote/room").status_code == 200
    assert server["ctx"].conn.execute(
        "SELECT 1 FROM journal WHERE event = 'login' AND detail = 'remote' AND user = 'noc'").fetchone() is not None


def test_the_admin_remote_cookie_is_403_on_every_path_of_the_full_console(server):
    _mfa_on(server)
    client = _remote_admin(server)
    for path in ("/api/console/me", "/api/console/users", "/api/console/settings", "/api/console/images",
                 "/api/console/room", "/api/console/monitor/settings", "/api/console/journal"):
        r = client.get(path)
        assert r.status_code == 403, (path, r.status_code)
        assert r.json()["detail"] == auth.DEPLOY_NO_CONSOLE_HE, path
    # the writes the admin role would be allowed in the console: none of them lands
    assert client.post("/api/console/users", json={"username": "evil", "password": "Aa12345!", "role": "admin"}).status_code == 403
    assert client.post("/api/console/settings", json={remote_mode.SETTING: False}).status_code == 403
    assert remote_mode.enabled(server["ctx"].conn)
    assert server["ctx"].conn.execute("SELECT 1 FROM users WHERE username='evil'").fetchone() is None


def test_the_full_console_still_asks_the_admin_for_mfa(server):
    _mfa_on(server)
    _set(server, True)
    r = _client(server).post("/api/console/login", json=ADMIN)         # no `remote`: the console's own login
    assert r.json().get("mfa_required") is True and "remote" not in r.json()
    r = _client(server).post("/api/console/login", json={**ADMIN, "remote": "true"})   # only a real `true` asks
    assert r.json().get("mfa_required") is True


def test_switch_off_an_admin_who_asks_for_remote_gets_the_regular_login(server):
    _mfa_on(server)
    client = _client(server)
    r = client.post("/api/console/login", json={**ADMIN, "remote": True})
    assert r.json().get("mfa_required") is True and "remote" not in r.json()
    assert auth.COOKIE_NAME not in client.cookies


def test_an_admin_without_mfa_who_does_not_ask_gets_a_full_session(server):
    _set(server, True)
    client = _client(server)
    r = client.post("/api/console/login", json=ADMIN)
    assert r.status_code == 200 and "remote" not in r.json()
    assert client.get("/api/console/me").status_code == 200


def test_turning_the_switch_off_ends_the_admin_remote_session_at_once(server):
    client = _remote_admin(server)
    assert client.get("/api/console/remote/me").status_code == 200
    _set(server, False)
    assert client.get("/api/console/remote/me").status_code == 403


def test_a_wrong_admin_password_in_remote_mode_is_401(server):
    _set(server, True)
    client = _client(server)
    assert client.post("/api/console/login", json={**ADMIN, "password": "nope", "remote": True}).status_code == 401
    assert auth.COOKIE_NAME not in client.cookies


def test_an_admin_who_must_change_the_password_does_it_in_the_console_first(server):
    server["ctx"].conn.execute("UPDATE users SET must_change_password = 1 WHERE username = 'noc'")
    server["ctx"].conn.commit()
    _set(server, True)
    client = _client(server)
    assert client.post("/api/console/login", json={**ADMIN, "remote": True}).status_code == 403
    assert auth.COOKIE_NAME not in client.cookies
