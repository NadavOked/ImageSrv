"""#2750, storage slice: `POST /storage-nodes/enroll` and the relayed write do not hold the event loop.

`enroll` ran the pairing (`storage_client.pair_secondary`, blocking network, up to its timeout) and the
`storage_nodes` write on the loop; `node_console_write` ran `node_row`, `record_contact` and the `peer_write`
journal line there. Both now run in `run_in_threadpool` (the body is still read on the loop).

Each case fires the handler under test beside a light `GET /me` and requires `/me` to finish long before the
handler does. `enroll`: the pairing is a fake that sleeps. `node_console_write`: the write lock is held by a
second connection, so the `peer_write` journal row waits for it.

Negative control: on the code before the fix, `/me` finishes only after the handler does, and the first
assertion fails -- for each of the two on its own.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from test_error_text_2543 import NODE, node  # noqa: E402,F401 -- fixture

SLOW = 2.0


def _run(server, call):
    """`call(client)` and a light `/me` side by side; returns (answer, answer_at, me, me_at)."""
    async def scenario():
        transport = httpx.ASGITransport(app=server["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=server["admin"].cookies) as client:
            t0 = time.monotonic()

            async def slow():
                r = await call(client)
                return r, time.monotonic() - t0

            async def light():
                await asyncio.sleep(0.2)
                r = await client.get("/api/console/me")
                return r, time.monotonic() - t0

            return await asyncio.gather(slow(), light())

    (done, done_at), (me, me_at) = asyncio.run(scenario())
    return done, done_at, me, me_at


def test_enroll_pairing_does_not_block_another_request(node, monkeypatch):
    from server.interserver import storage_client
    from server.interserver import auth as interserver_auth

    def slow_pairing(*a, **kw):
        time.sleep(SLOW)
        raise storage_client.InterserverClientError("peer said no")

    monkeypatch.setattr(storage_client, "pair_secondary", slow_pairing)
    body = {"url": "https://other.example:7700/api/interserver/v1", "label": "tel-aviv",
            "protocol_version": interserver_auth.PROTOCOL_VERSION, "expected_secondary_spki": "ab" * 16,
            "code": "123456"}
    assert node["admin"].get("/api/console/me").status_code == 200    # warm-up
    done, done_at, me, me_at = _run(node, lambda c: c.post("/api/console/storage-nodes/enroll", json=body))
    assert me.status_code == 200, me.text
    assert me_at < SLOW - 0.5, f"/me finished {me_at:.2f}s in; the pairing held the loop for {SLOW}s"
    assert done.status_code == 502, done.text           # unchanged: the refusal is still visible
    assert done_at >= SLOW - 0.1, done_at


def test_a_relayed_write_on_a_locked_db_does_not_block_another_request(node, monkeypatch):
    from server.interserver import storage_nodes

    def refuse(*a, **kw):
        raise OSError("down")
    monkeypatch.setattr(storage_nodes, "node_client", refuse)
    assert node["admin"].get("/api/console/me").status_code == 200    # warm-up

    locker = sqlite3.connect(node["ctx"].conn._path, isolation_level=None, check_same_thread=False)
    locker.execute("BEGIN IMMEDIATE")
    released = threading.Event()

    def release():
        locker.execute("ROLLBACK")
        released.set()

    timer = threading.Timer(SLOW, release)
    timer.start()
    try:
        done, done_at, me, me_at = _run(
            node, lambda c: c.post(f"/api/console/storage-nodes/{NODE}/console/users", json={"username": "x"}))
    finally:
        timer.cancel()
        if not released.is_set():
            release()
        locker.close()

    assert me.status_code == 200, me.text
    assert me_at < SLOW - 0.5, f"/me finished {me_at:.2f}s after the lock was taken; the write held the loop"
    assert done.status_code == 502 and "לא נשלחה" in done.json()["detail"], done.text   # unchanged answer
    assert done_at >= SLOW - 0.1, done_at
