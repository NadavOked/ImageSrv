"""#2750: the WebSocket bridges (monitor, VM viewer) run their sqlite off the event loop.

`monitor.serve` and `vmupdate_api.viewer` are `async def`: the cookie check, the refusal rows, the target lookup,
`monitor_rekeyed`, `monitor_connected` and the closing row `monitor_closed` / `vmupdate_viewer_closed` all ran on the
one loop. They now go through `server.offloop.off_loop` -- `run_in_threadpool`, shielded, because the closing row is
written in a `finally` while the task is being torn down, and a bare `run_in_threadpool` there raises at once in a
cancelled scope and the row would be lost.

Proof, per bridge: every `Database.execute` / `executemany` / `executescript` that runs in a thread with a running
event loop is recorded; after a refused connection, and after a connection that is closed by the browser in the
middle of the bridge, the list is empty -- AND the closing row is in the journal (the cancelled path still wrote it).

Negative control: on the code before the change the recorded list is not empty (`SELECT ...`, `INSERT INTO journal`
on the loop), per handler. The helper itself: inside a cancelled `CancelScope`, `off_loop(fn)` runs `fn` to the end
and bare `run_in_threadpool(fn)` does not.
"""

from __future__ import annotations

import asyncio
import threading

import anyio
import pytest

pytest.importorskip("fastapi")

from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketDisconnect

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import db
from server.console import auth, monitor
from server.offloop import off_loop
from test_monitor import (MAC, SERVER_INIT, browser_handshake, journal_rows, monitor_client,
                          prepare_secret_machine)
from test_vmupdate_api import BASE, QemuReader, Writer, viewer_client, vm  # noqa: F401 -- `vm` is a fixture


@pytest.fixture()
def on_loop(monkeypatch):
    """Every statement that reaches `Database` from a thread that is running an event loop."""
    seen: list[str] = []
    for name in ("execute", "executemany", "executescript"):
        original = getattr(db.Database, name)

        def wrapped(self, sql, *args, _original=original, _name=name, **kwargs):
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass
            else:
                seen.append(f"{_name}: {' '.join(str(sql).split())[:70]}")
            return _original(self, sql, *args, **kwargs)

        monkeypatch.setattr(db.Database, name, wrapped)
    return seen


def test_the_monitor_bridge_and_its_refusals_run_no_sqlite_on_the_loop(server, on_loop):
    machine = prepare_secret_machine(server)

    async def connector(_host, _port):
        return machine, machine

    client = monitor_client(server, "admin", connector)
    # A refusal after the gate (unknown machine): `refusals.record` is the sqlite call.
    with client.websocket_connect("/api/console/monitor/aa:bb:cc:dd:ee:99") as ws:
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    # A bridge that the browser closes in the middle: the closing row is written on the cancelled path.
    with client.websocket_connect(f"/api/console/monitor/{MAC}") as ws:
        browser_handshake(ws)
        assert ws.receive_bytes() == SERVER_INIT
    # The gate itself (`auth.check`): a deploy user is refused before any machine is touched.
    with pytest.raises(WebSocketDisconnect):
        with monitor_client(server, "deploy", connector).websocket_connect(f"/api/console/monitor/{MAC}") as ws:
            ws.receive_bytes()

    assert journal_rows(server, "monitor_connected") == [(MAC, "noc")]
    assert journal_rows(server, "monitor_closed") == [(f"{MAC} browser", "noc")]
    assert on_loop == [], f"the monitor bridge ran sqlite on the event loop: {on_loop}"


def test_the_vm_viewer_runs_no_sqlite_on_the_loop_and_still_journals_the_close(server, vm, monkeypatch, on_loop):
    sock = vm["engine"].workdir / "vnc.sock"
    monkeypatch.setattr(vm["engine"], "vnc_socket", lambda: sock)

    async def connector(path):
        return QemuReader(), Writer()

    client = viewer_client(server, vm["engine"], "admin", connector)
    with client.websocket_connect(BASE + "/viewer") as ws:
        assert ws.receive_bytes() == b"RFB 003.008\n"
        ws.send_bytes(b"RFB 003.008\n")
        assert ws.receive_bytes() == b"\x01\x01"
        ws.send_bytes(b"\x01")
        assert ws.receive_bytes() == b"\x00\x00\x00\x00"
        ws.send_bytes(b"\x01")                    # the browser leaves in the middle of the bridge
    # The gate (`auth.check`): a deploy user is refused.
    deploy = viewer_client(server, vm["engine"], "deploy", connector)
    with deploy.websocket_connect(BASE + "/viewer") as ws:
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()

    assert [r["detail"] for r in server["ctx"].conn.execute(
        "SELECT detail FROM journal WHERE event = 'vmupdate_viewer_open'")] == ["testclient"]
    assert len(list(server["ctx"].conn.execute(
        "SELECT 1 FROM journal WHERE event = 'vmupdate_viewer_closed'"))) == 1
    assert on_loop == [], f"the VM viewer ran sqlite on the event loop: {on_loop}"


def test_off_loop_finishes_in_a_cancelled_scope_and_a_bare_threadpool_does_not():
    ran: list[str] = []

    def work(tag):
        ran.append(tag)
        return tag

    async def scenario(call):
        with anyio.CancelScope() as scope:
            scope.cancel()
            try:
                await call(work, "x")
            except BaseException:       # noqa: BLE001 -- the cancellation, whichever form it takes
                pass

    asyncio.run(scenario(off_loop))
    assert ran == ["x"], "off_loop must run the work to the end, also when the scope is cancelled"
    ran.clear()
    asyncio.run(scenario(run_in_threadpool))
    assert ran == [], "a bare run_in_threadpool in a cancelled scope never starts the thread"
    assert threading.active_count() >= 1


def test_a_cancel_while_the_machine_is_being_reserved_does_not_leave_it_reserved(server, monkeypatch):
    """`reserve` now runs in a thread. A cancel that arrives after it took the machine and before `serve` got the answer
    used to leave the reservation behind (the `finally` that releases it is not entered yet): every other admin then
    got 4409 "in view of noc" for good. The fake: the real `reserve` runs to the end, then the await is cancelled."""
    machine = prepare_secret_machine(server)

    async def connector(_host, _port):
        return machine, machine

    app = FastAPI()
    app.include_router(monitor.create_monitor_router(server["ctx"], open_connection=connector))

    from server.console import users
    users.create(server["ctx"].conn, "dana", "admin-pass-456", "admin", by="test", check_policy=False)

    def client_of(name):
        client = TestClient(app)
        client.cookies.set(auth.COOKIE_NAME, auth.issue(server["ctx"].conn, name, "admin"))
        return client

    real = monitor.off_loop
    armed = [True]

    async def cancelled_after_reserve(fn, *args, **kwargs):
        result = await real(fn, *args, **kwargs)
        if fn.__name__ == "reserve" and armed:
            armed.clear()
            raise asyncio.CancelledError()
        return result

    monkeypatch.setattr(monitor, "off_loop", cancelled_after_reserve)
    try:
        with client_of("noc").websocket_connect(f"/api/console/monitor/{MAC}") as ws:
            ws.receive_bytes()
    except BaseException:       # noqa: BLE001 -- the cancelled endpoint, in whatever form the test client reports it
        pass
    assert not armed, "the cancel was never injected"
    with client_of("dana").websocket_connect(f"/api/console/monitor/{MAC}") as ws:
        browser_handshake(ws)                 # a 4409 "in view of noc" would raise here
        assert ws.receive_bytes() == SERVER_INIT
