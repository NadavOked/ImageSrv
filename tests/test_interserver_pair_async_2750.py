"""#2750: `POST /pair-begin` and `POST /pair-complete` of the inter-server port do their sqlite work off the event loop.

`pair_complete` spends the one-time code and records the parent (sqlite writes). As `async def` routes that called it directly,
the event loop itself waited for the write lock -- up to `busy_timeout` (5 s) -- and nothing else was served meanwhile.
Now the body is read on the loop and the work runs in `run_in_threadpool`, under one lock (the `handles` dict is shared by the
two routes and was never touched by two requests at once on the loop).

Behaviour: another connection holds the write lock for 2 s; a pair-complete waits for it, and a light request on the same app
must not wait with it. Then the same two routes pair as before (the answers are the ones of the sync functions), and two
completes of one handle at once give one token and one 400, not a KeyError.

Negative control: see the PR body -- `server/interserver/api.py` at the base.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")
pytest.importorskip("cryptography")

from test_interserver_enrollment import _interserver_app, _peer, _secondary    # noqa: E402

from server.interserver import auth as interserver_auth    # noqa: E402

LOCK_SECONDS = 2.0
BASE = "/api/interserver/v1"


def _world(tmp_path):
    conn, ident = _secondary(tmp_path)
    primary, _ = interserver_auth.generate_self_signed("p", ip_sans=["127.0.0.1"])
    app = _interserver_app(conn, ident, {"peer": _peer(primary)})
    return conn, ident, app


async def _begin(client, ident):
    r = await client.post(f"{BASE}/pair-begin", json={
        "protocol_version": "2.1", "expected_secondary_spki": ident["server_spki"], "primary_id": "p1"})
    assert r.status_code == 200, r.text
    return r.json()["handle"]


def test_a_pair_complete_on_a_locked_db_does_not_block_another_request(tmp_path):
    conn, ident, app = _world(tmp_path)
    code = interserver_auth.open_pairing_window(conn)
    locker = sqlite3.connect(conn._path, isolation_level=None, check_same_thread=False)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            handle = await _begin(client, ident)
            locker.execute("BEGIN IMMEDIATE")                  # the write lock, held by "someone else"
            released = threading.Event()

            def release():
                locker.execute("ROLLBACK")
                released.set()

            timer = threading.Timer(LOCK_SECONDS, release)
            timer.start()
            t0 = time.monotonic()
            try:
                async def complete():
                    r = await client.post(f"{BASE}/pair-complete", json={
                        "handle": handle, "code": code, "protocol_version": "2.1"})
                    return r, time.monotonic() - t0

                async def light():
                    await asyncio.sleep(0.2)                    # the complete is already waiting on the lock
                    r = await client.get(f"{BASE}/ping")
                    return r, time.monotonic() - t0

                return await asyncio.gather(complete(), light())
            finally:
                timer.cancel()
                if not released.is_set():
                    release()

    try:
        (done, done_at), (light, light_at) = asyncio.run(scenario())
    finally:
        locker.close()

    assert light_at < LOCK_SECONDS - 0.5, (
        f"a light request finished {light_at:.2f}s after the lock was taken; the lock was held {LOCK_SECONDS}s"
        " -- pair-complete blocked the event loop")
    assert done.status_code == 200 and done.json()["token"], done.text      # it waited for the lock, then paired as before
    assert done_at >= LOCK_SECONDS - 0.1, done_at


def test_two_completes_of_one_handle_give_one_token_and_one_refusal(tmp_path):
    conn, ident, app = _world(tmp_path)
    code = interserver_auth.open_pairing_window(conn)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            handle = await _begin(client, ident)
            body = {"handle": handle, "code": code, "protocol_version": "2.1"}
            return await asyncio.gather(client.post(f"{BASE}/pair-complete", json=body),
                                        client.post(f"{BASE}/pair-complete", json=body))

    answers = asyncio.run(scenario())
    assert sorted(r.status_code for r in answers) == [200, 400], [r.text for r in answers]
