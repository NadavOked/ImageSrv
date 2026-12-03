"""#2750, slice 8: `POST /machines` and `POST /machines/import` do their sqlite work off the event loop.

Both were `async def` handlers that wrote to sqlite on the loop. With the write lock held by another
connection, the write waited (up to `busy_timeout`, 5 s) *on the loop* -- and no other request was served.
The body is now read on the loop and the work runs in `run_in_threadpool`.

Negative control: on the code before the fix, `/me` finishes only after the lock is released and the
second assertion fails.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

LOCK_SECONDS = 2.0
BASE = "/api/console/machines"


def test_machine_writes_on_a_locked_db_do_not_block_another_request(server):
    admin = server["admin"]
    assert admin.get("/api/console/me").status_code == 200      # warm-up: /me below only reads

    locker = sqlite3.connect(server["ctx"].conn._path, isolation_level=None, check_same_thread=False)
    locker.execute("BEGIN IMMEDIATE")               # the write lock, held by "someone else"
    released = threading.Event()

    def release():
        locker.execute("ROLLBACK")
        released.set()

    timer = threading.Timer(LOCK_SECONDS, release)

    async def scenario():
        transport = httpx.ASGITransport(app=server["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=admin.cookies) as client:
            t0 = time.monotonic()

            async def timed(url, body):
                r = await client.post(url, json=body)
                return r, time.monotonic() - t0

            async def light():
                await asyncio.sleep(0.2)            # both writes are already waiting on the lock
                r = await client.get("/api/console/me")
                return r, time.monotonic() - t0

            return await asyncio.gather(
                timed(BASE, {"mac": "02:00:5e:10:00:75", "name": "PC75", "group_id": "grp_BUILD"}),
                timed(f"{BASE}/import", {"group_id": "grp_BUILD", "text": "02:00:5e:10:00:76 PC76"}),
                light())

    timer.start()
    try:
        *writes, (me, me_at) = asyncio.run(scenario())
    finally:
        timer.cancel()
        if not released.is_set():
            release()
        locker.close()

    assert me.status_code == 200, me.text
    assert me_at < LOCK_SECONDS - 0.5, (
        f"/me finished {me_at:.2f}s after the lock was taken; the lock was held"
        f" {LOCK_SECONDS}s -- a machine write blocked the event loop")
    for response, at in writes:
        assert response.status_code == 200, response.text
        assert at >= LOCK_SECONDS - 0.1, at          # the writes themselves waited for the lock
    assert admin.get(BASE).status_code == 200
