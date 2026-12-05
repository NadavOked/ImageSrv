"""#2750, slice 9: `POST /write-backup`, `POST /write-backup/long`, `POST /room/keep-on` and `POST /room/poweroff`
do their sqlite work off the event loop.

All four were `async def` handlers that used the connection on the loop: the write-check copy's gate and its
journal line, the room's keep-on and power-off (the power requests and the journal). With the write lock held
by another connection, that write waited (up to `busy_timeout`, 5 s) *on the loop* -- and no other request was
served. The body is still read on the loop; the database work runs in `run_in_threadpool`.

Negative control: on the code before the fix, `/me` finishes only after the lock is released and the first
assertion fails -- for each of the four handlers on its own.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
import threading
import time

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from test_server_room import CLONER1, room_server  # noqa: E402,F401 -- fixture

LOCK_SECONDS = 2.0
AGENT = "/api/v1/agent/write-backup"
ROOM = "/api/console/room"
OCTETS = {"Content-Type": "application/octet-stream"}


def _put_short():
    blob = os.urandom(2 * 8192)          # the originals, then the patterns: the same length
    q = {"mac": CLONER1, "serial": "SER2750", "size": 67108864, "regions": "0:8192",
         "sha256": hashlib.sha256(blob).hexdigest()}
    return lambda c: c.post(AGENT, params=q, content=blob, headers=OCTETS)


def _put_long():
    blob = os.urandom(8192 + 4096)       # one region, then the pattern over it
    q = {"mac": CLONER1, "serial": "SER2750L", "size": 67108864, "regions": "0:8192", "pattern": 4096,
         "sha256": hashlib.sha256(blob).hexdigest()}
    return lambda c: c.post(f"{AGENT}/long", params=q, content=blob, headers=OCTETS)


CASES = {
    "write-backup": (_put_short, 200),
    "write-backup-long": (_put_long, 200),
    "keep-on": (lambda: (lambda c: c.post(f"{ROOM}/keep-on", json={"keep": ["shich-1"]})), 200),
    "poweroff": (lambda: (lambda c: c.post(f"{ROOM}/poweroff", json={"confirm_name": "מחשבי שיכפול"})), 200),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_write_on_a_locked_db_does_not_block_another_request(room_server, name):
    admin = room_server["admin"]
    make, want = CASES[name]
    call = make()
    assert admin.get("/api/console/me").status_code == 200      # warm-up: /me below only reads

    locker = sqlite3.connect(room_server["ctx"].conn._path, isolation_level=None, check_same_thread=False)
    locker.execute("BEGIN IMMEDIATE")               # the write lock, held by "someone else"
    released = threading.Event()

    def release():
        locker.execute("ROLLBACK")
        released.set()

    timer = threading.Timer(LOCK_SECONDS, release)

    async def scenario():
        transport = httpx.ASGITransport(app=room_server["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=admin.cookies) as client:
            t0 = time.monotonic()

            async def write():
                r = await call(client)
                return r, time.monotonic() - t0

            async def light():
                await asyncio.sleep(0.2)            # the write is already waiting on the lock
                r = await client.get("/api/console/me")
                return r, time.monotonic() - t0

            return await asyncio.gather(write(), light())

    timer.start()
    try:
        (done, done_at), (me, me_at) = asyncio.run(scenario())
    finally:
        timer.cancel()
        if not released.is_set():
            release()
        locker.close()

    assert me.status_code == 200, me.text
    assert me_at < LOCK_SECONDS - 0.5, (
        f"/me finished {me_at:.2f}s after the lock was taken; the lock was held"
        f" {LOCK_SECONDS}s -- {name} blocked the event loop")
    # the write itself is unchanged: it waited for the lock and then answered as before
    assert done.status_code == want, done.text
    assert done_at >= LOCK_SECONDS - 0.1, done_at
