"""#2750: `storage.remote_monitor` (the WebSocket tunnel to a secondary's machine) runs its sqlite off the loop.

Same proof as `test_ws_bridges_async_2750.py`: every `Database.execute` that reaches the database from a thread with a
running event loop is recorded; refused connections (no such node, the node's credential is missing) and a tunnel
that the browser closes in the middle both leave the list empty, and the closing row (`monitor_closed ... node=`) is
in the journal. No TLS and no secondary: `open_tunnel` is a fake stream, the node is the row of `test_error_text_2543`.

Negative control: on the code before the change `on_loop` lists `SELECT`/`INSERT INTO journal` statements.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from starlette.websockets import WebSocketDisconnect

from server import db
from server.interserver import auth as interserver_auth, storage_client, storage_nodes
from test_error_text_2543 import MAC, NODE, node  # noqa: F401 -- `node` is a fixture
from test_monitor import SERVER_INIT, browser_handshake
from test_vmupdate_api import Writer

WS = f"/api/console/storage-nodes/{NODE}/monitor/{MAC}"


@pytest.fixture()
def on_loop(monkeypatch):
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


class TunnelReader:
    """The secondary's tunnel, after its own authentication: ServerInit, then silence."""

    def __init__(self):
        self.chunks = [SERVER_INIT]

    async def read(self, n):
        if self.chunks:
            head = self.chunks[0]
            take, rest = head[:n], head[n:]
            self.chunks[0] = rest
            if not rest:
                self.chunks.pop(0)
            return take
        await asyncio.Event().wait()
        return b""


def _journal(conn, event):
    return [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = ? ORDER BY id", (event,))]


def test_remote_monitor_refusals_and_a_closed_tunnel_run_no_sqlite_on_the_loop(node, monkeypatch, on_loop):
    conn = node["ctx"].conn
    # 1. the node's credential cannot be loaded: refused 4500 after `role` and `node_row`.
    with node["admin"].websocket_connect(WS) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_bytes()
    assert closed.value.code == 4500
    # 2. no such node: refused 4404 (`refusals.record`).
    with node["admin"].websocket_connect(WS.replace(NODE, "nope")) as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_bytes()
    assert closed.value.code == 4404
    # 3. a deploy user at the gate (`auth.check`).
    with pytest.raises(WebSocketDisconnect):
        with node["deploy"].websocket_connect(WS) as ws:
            ws.receive_bytes()

    # 4. a tunnel the browser closes in the middle: `monitor_closed` is written on the cancelled path.
    monkeypatch.setattr(interserver_auth, "load_credential", lambda ref: "token")
    monkeypatch.setattr(storage_nodes, "identity",
                        lambda conn, data_dir=None: {"server_cert_ref": "c", "server_key_ref": "k"})

    async def open_tunnel(*args, **kwargs):
        return TunnelReader(), Writer()

    monkeypatch.setattr(storage_client, "open_tunnel", open_tunnel)
    with node["admin"].websocket_connect(WS) as ws:
        browser_handshake(ws)
        assert ws.receive_bytes() == SERVER_INIT

    assert _journal(conn, "monitor_connected") == [f"{MAC} node={NODE}"]
    assert _journal(conn, "monitor_closed") == [f"{MAC} browser node={NODE}"]
    assert on_loop == [], f"remote_monitor ran sqlite on the event loop: {on_loop}"
