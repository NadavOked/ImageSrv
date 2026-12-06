"""#3066 (Nadav 01/12), slice 3: the monitor under remote mode -- the same RFB bridge, behind the remote cookie.

Pinned here:
  * `/api/console/remote/monitor/{mac}` opens for a remote cookie of an admin **and** of a deploy user, only while the
    switch is on (read on every connection), and a switch turned off while a bridge is open closes it;
  * a remote cookie never opens the full console monitor (`/api/console/monitor/{mac}`): it closes 4401 before any
    TCP to the machine, exactly as before this slice (the negative control of this file mutates that gate);
  * view only is the server's: keyboard and mouse bytes are dropped by the bridge until the holder switches the
    input on (`POST .../input`), and are dropped again when it is switched off -- not a button in the page;
  * one viewer per machine and the control request / answer are the console's own (shared state): a console admin
    holding a machine is "the machine is watched by X" to the phone, and the request flows both ways.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server.console import auth, monitor, remote_mode
from server.db import set_setting
from test_monitor import (FB_REQUEST, MAC, SERVER_INIT, FakeMachine, browser_handshake,
                          prepare_secret_machine)

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
REMOTE_WS = f"/api/console/remote/monitor/{MAC}"
CONSOLE_WS = f"/api/console/monitor/{MAC}"
POINTER = b"\x05\x01\x00\x0a\x00\x14"          # PointerEvent: left button down at (10, 20)
POINTER_UP = b"\x05\x00\x00\x0a\x00\x14"


def _switch(server, on: bool) -> None:
    set_setting(server["ctx"].conn, remote_mode.SETTING, "true" if on else "false")


@pytest.fixture()
def rig(server):
    """The monitor router alone, a fake machine behind it, the switch on, and cookies of every kind."""
    prepare_secret_machine(server)
    _switch(server, True)
    machines: list[FakeMachine] = []

    async def connector(_host, _port):
        machine = FakeMachine()
        machines.append(machine)
        return machine, machine

    app = FastAPI()
    app.include_router(monitor.create_monitor_router(server["ctx"], open_connection=connector))
    conn = server["ctx"].conn

    def client(name: str, role: str, purpose: str = "") -> TestClient:
        c = TestClient(app)
        c.cookies.set(auth.COOKIE_NAME, auth.issue(conn, name, role, purpose=purpose))
        return c

    return SimpleNamespace(
        server=server, machines=machines, app=app, anon=TestClient(app),
        remote_admin=client("noc", "admin", auth.PURPOSE_REMOTE),
        remote_deploy=client("labtech", "deploy", auth.PURPOSE_REMOTE),
        full_admin=client("noc", "admin"),
    )


def _watch(ws) -> None:
    browser_handshake(ws)
    assert ws.receive_bytes() == SERVER_INIT


def _closed(ws) -> WebSocketDisconnect:
    with pytest.raises(WebSocketDisconnect) as caught:
        ws.receive_bytes()
    return caught.value


def _send_and_settle(ws, machine: FakeMachine, payload: bytes) -> bool:
    """Send `payload`, then a request message after it; True when `payload` got to the machine."""
    before = machine.writes.count(FB_REQUEST)
    ws.send_bytes(payload)
    ws.send_bytes(FB_REQUEST)
    for _ in range(200):
        if machine.writes.count(FB_REQUEST) > before:
            break
        time.sleep(0.01)
    else:
        raise AssertionError("the bridge forwarded nothing after the probe")
    return payload in machine.writes


# --- who opens the remote monitor ------------------------------------------------------------------


@pytest.mark.parametrize("who", ["remote_admin", "remote_deploy", "full_admin"])
def test_the_remote_monitor_opens_for_admin_and_for_deploy_while_the_switch_is_on(rig, who):
    with getattr(rig, who).websocket_connect(REMOTE_WS) as ws:
        _watch(ws)
    assert len(rig.machines) == 1


def test_no_cookie_is_4401_and_the_machine_is_not_touched(rig):
    with rig.anon.websocket_connect(REMOTE_WS) as ws:
        assert _closed(ws).code == monitor.WS_UNAUTHENTICATED
    assert rig.machines == []


@pytest.mark.parametrize("who", ["remote_admin", "remote_deploy", "full_admin"])
def test_switch_off_closes_before_any_tcp_to_the_machine(rig, who):
    _switch(rig.server, False)
    with getattr(rig, who).websocket_connect(REMOTE_WS) as ws:
        closed = _closed(ws)
    assert closed.code == monitor.WS_FORBIDDEN and closed.reason == remote_mode.OFF_HE
    assert rig.machines == []


def test_switching_off_while_a_bridge_is_open_closes_it(rig, monkeypatch):
    monkeypatch.setattr(monitor, "REMOTE_SWITCH_POLL_SECONDS", 0.05)
    with rig.remote_deploy.websocket_connect(REMOTE_WS) as ws:
        _watch(ws)
        _switch(rig.server, False)
        closed = _closed(ws)
    assert closed.code == monitor.WS_UNAUTHENTICATED and closed.reason == monitor.SESSION_ENDED_REASON


def test_a_foreign_origin_is_refused_on_the_remote_path_too(rig):
    with pytest.raises(WebSocketDisconnect) as caught:      # closed before accept: no 101 for the other site
        with rig.remote_admin.websocket_connect(REMOTE_WS, headers={"origin": "http://evil.example"}):
            pass
    assert caught.value.code == monitor.WS_FORBIDDEN and caught.value.reason == monitor.ORIGIN_REFUSED
    assert rig.machines == []


# --- the remote cookie does not open the full console monitor --------------------------------------


@pytest.mark.parametrize("who", ["remote_admin", "remote_deploy"])
def test_a_remote_cookie_does_not_open_the_console_monitor(rig, who):
    """The negative control mutates the console branch of the gate to accept what `remote_viewer` accepts: a remote
    cookie then reaches the machine here, and this test fails on `rig.machines`."""
    with getattr(rig, who).websocket_connect(CONSOLE_WS) as ws:
        closed = _closed(ws)
    # at the first gate ("login needed"), not at the second check that follows the machine's reservation
    assert closed.code == monitor.WS_UNAUTHENTICATED and closed.reason == "נדרשת התחברות"
    assert rig.machines == []


@pytest.mark.parametrize("who", ["remote_admin", "remote_deploy"])
def test_a_remote_cookie_reads_no_console_monitor_route(rig, who):
    c = getattr(rig, who)
    for method, path in (("get", "/api/console/monitor/machines"), ("get", "/api/console/monitor/settings"),
                         ("get", f"/api/console/monitor/{MAC}/control"),
                         ("post", f"/api/console/monitor/{MAC}/control/request"),
                         ("post", f"/api/console/monitor/{MAC}/power")):
        assert getattr(c, method)(path).status_code == 403, path


def test_the_console_monitor_still_opens_for_a_console_admin_only(rig):
    with rig.full_admin.websocket_connect(CONSOLE_WS) as ws:
        _watch(ws)
    assert len(rig.machines) == 1


# --- view only is the bridge's, not the page's ------------------------------------------------------


def test_input_is_dropped_until_the_holder_switches_it_on(rig):
    c = rig.remote_deploy
    with c.websocket_connect(REMOTE_WS) as ws:
        _watch(ws)
        machine = rig.machines[0]
        assert _send_and_settle(ws, machine, POINTER) is False                  # view only by default
        assert c.post(REMOTE_WS + "/input", json={"on": True}).json() == {"input": True}
        assert _send_and_settle(ws, machine, POINTER) is True                   # touch is on
        assert c.post(REMOTE_WS + "/input", json={"on": False}).json() == {"input": False}
        assert _send_and_settle(ws, machine, POINTER_UP) is False               # and off again


def test_input_needs_the_machine_to_be_yours_and_a_real_true(rig):
    with rig.remote_admin.websocket_connect(REMOTE_WS) as ws:
        _watch(ws)
        # another user (a deploy user) holds nothing: 409; the holder's own call with a non-true value is "off"
        assert rig.remote_deploy.post(REMOTE_WS + "/input", json={"on": True}).status_code == 409
        assert rig.remote_admin.post(REMOTE_WS + "/input", json={"on": "true"}).json() == {"input": False}
    assert rig.remote_admin.post(REMOTE_WS + "/input", json={"on": True}).status_code == 409   # nobody watches


def test_every_new_viewer_starts_view_only(rig):
    c = rig.remote_admin
    with c.websocket_connect(REMOTE_WS) as ws:
        _watch(ws)
        c.post(REMOTE_WS + "/input", json={"on": True})
    with c.websocket_connect(REMOTE_WS) as again:
        _watch(again)
        assert _send_and_settle(again, rig.machines[1], POINTER) is False


# --- one viewer per machine and the control request are shared with the console ---------------------


def test_a_console_admin_holding_the_machine_is_named_to_the_phone(rig):
    with rig.full_admin.websocket_connect(CONSOLE_WS) as held:
        _watch(held)
        with rig.remote_deploy.websocket_connect(REMOTE_WS) as phone:
            refused = _closed(phone)
        assert refused.code == 4409 and refused.reason == "המכונה בצפייה של noc"
        state = rig.remote_deploy.get(REMOTE_WS + "/control").json()
        assert state["holder"] == "noc" and state["you_hold"] is False


def test_the_phone_asks_and_the_console_holder_answers(rig):
    with rig.full_admin.websocket_connect(CONSOLE_WS) as held:
        _watch(held)
        asked = rig.remote_deploy.post(REMOTE_WS + "/control/request").json()
        assert asked == {"outcome": "pending", "seconds_left": 60}
        seen = rig.full_admin.get(f"{CONSOLE_WS}/control").json()
        assert seen["you_hold"] is True and seen["request"]["by"] == "labtech"
        assert rig.full_admin.post(f"{CONSOLE_WS}/control/answer", json={"approve": True}).json() == {"outcome": "approved"}
        assert _closed(held).code == monitor.WS_HANDED_OVER
    assert rig.remote_deploy.get(REMOTE_WS + "/control").json()["granted_to_you"] is True
    with rig.remote_deploy.websocket_connect(REMOTE_WS) as phone:
        _watch(phone)


def test_the_phone_holder_sees_and_answers_a_request(rig):
    with rig.remote_deploy.websocket_connect(REMOTE_WS) as phone:
        _watch(phone)
        assert rig.full_admin.post(f"{CONSOLE_WS}/control/request").json()["outcome"] == "pending"
        state = rig.remote_deploy.get(REMOTE_WS + "/control").json()
        assert state["you_hold"] is True and state["request"]["by"] == "noc"
        assert rig.remote_deploy.post(REMOTE_WS + "/control/answer", json={"approve": False}).json() == {"outcome": "denied"}


def test_the_remote_control_routes_need_the_switch_and_a_login(rig):
    assert rig.anon.get(REMOTE_WS + "/control").status_code == 401
    _switch(rig.server, False)
    for c in (rig.remote_admin, rig.remote_deploy, rig.full_admin):
        assert c.get(REMOTE_WS + "/control").status_code == 403
        assert c.post(REMOTE_WS + "/control/request").status_code == 403
        assert c.post(REMOTE_WS + "/input", json={"on": True}).status_code == 403


def test_an_unknown_machine_is_404_on_the_remote_routes(rig):
    assert rig.remote_deploy.get("/api/console/remote/monitor/not-a-mac/control").status_code == 404
    assert rig.remote_deploy.post("/api/console/remote/monitor/not-a-mac/input", json={"on": True}).status_code == 404
    with rig.remote_deploy.websocket_connect("/api/console/remote/monitor/aa:bb:cc:00:00:01") as ws:
        assert _closed(ws).code == 4404


def test_the_remote_control_poll_is_not_activity():
    """Like the console's: a watched screen is not a person at the keyboard (#2493), so the idle logout still runs."""
    assert auth._is_poll(SimpleNamespace(scope={"method": "GET", "path": REMOTE_WS + "/control"}))
    assert not auth._is_poll(SimpleNamespace(scope={"method": "POST", "path": REMOTE_WS + "/control"}))
    assert not auth._is_poll(SimpleNamespace(scope={"method": "GET", "path": REMOTE_WS + "/input"}))


# --- the page: what it loads and what it may call -----------------------------------------------------


def test_the_page_loads_the_rfb_client_before_the_screen_and_has_the_monitor_tab():
    html = (STATIC / "remote.html").read_text(encoding="utf-8")
    assert html.index("remote-monitor.js") < html.index("remote.js?v=")
    js = (STATIC / "remote.js").read_text(encoding="utf-8")
    assert 't("mon", "מוניטור", "mon")' in js


def test_the_monitor_urls_are_all_under_the_remote_prefix_and_nothing_types_a_word_or_pops_a_dialog():
    js = (STATIC / "remote.js").read_text(encoding="utf-8")
    assert 'API + "/monitor/"' in js and set(re.findall(r'monUrl\(me\.mac, "(/[a-z/]*)"\)', js)) == {"/control", "/control/request", "/control/answer", "/input"}
    assert "/api/console/monitor" not in js and "prompt(" not in js and "confirm(" not in js
    client = (STATIC / "remote-monitor.js").read_text(encoding="utf-8")
    assert "/api/console" not in client      # the client is handed its URL; it knows no route
    assert "send([4" not in client and "send([6" not in client      # no keyboard and no clipboard from the phone: a pointer only
