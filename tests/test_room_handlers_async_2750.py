"""#2750, slice 10: the five `async def` handlers of the room router do their sqlite work off the event loop.

`POST /room` (open), `POST /room/start`, `POST /room/missing/{mac}/poweroff`, `POST /room/wake` and
`POST /room/drawer/cancel` read the database -- and write it (the round, the wave, the power request, the
journal) -- on the loop. With the write lock held by another connection, that write waited (up to
`busy_timeout`, 5 s) *on the loop*, and no other request was served. The body is still read on the loop; the
database work runs in `run_in_threadpool`.

Each case builds its state first (no lock), then takes the write lock from a second connection and fires only
the handler under test, beside a light `GET /me`.

Negative control: on the code before the fix, `/me` finishes only after the lock is released and the first
assertion fails -- for each of the five handlers on its own.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from test_cancel_drawer_1386_server import CANCEL, _progress, _running  # noqa: E402
from test_room_precheck_432_65 import _open, disk, drawers_hello  # noqa: E402
from test_server_room import CLONER1, CLONER2, cloner_hello, room_body, room_server  # noqa: E402,F401 -- fixture

LOCK_SECONDS = 2.0
ROOM = "/api/console/room"


def _open_case(rs):
    body = room_body(rs, 4, {CLONER1: ["S1", "S2"]})     # built here: `room_slots` writes, and must not run under the lock
    return lambda c: c.post(ROOM, json=body)


def _start_case(rs):
    assert rs["deploy"].post(ROOM, json=room_body(rs, 4, {CLONER1: ["S1", "S2"]})).status_code == 200
    assert cloner_hello(rs["anon"], CLONER1, ["S1", "S2"])["session"]["state"] == "open"
    return lambda c: c.post(f"{ROOM}/start")


def _wake_case(rs):
    return lambda c: c.post(f"{ROOM}/wake", json={"macs": [CLONER1]})


def _cancel_case(rs):
    wave = _running(rs)
    _progress(rs["anon"], wave, CLONER1, {"sda": "writing", "sdb": "writing"})
    return lambda c: c.post(CANCEL, json={"mac": CLONER1, "dev": "sdb"})


def _poweroff_missing_case(rs):
    deploy, anon = rs["deploy"], rs["anon"]
    drawers_hello(anon, CLONER1, [disk("S1", 1)])
    drawers_hello(anon, CLONER2, [disk("S3", 1)])
    _open(deploy, target=2, slots=[{"mac": CLONER1, "ports": [1]}, {"mac": CLONER2, "ports": [1]}])
    drawers_hello(anon, CLONER1, [disk("S1", 1)])        # CLONER2 stays out of the wave: it is "missing"
    return lambda c: c.post(f"{ROOM}/missing/{CLONER2}/poweroff", json={"confirm_name": "shich-2"})


CASES = {
    "open": _open_case,
    "start": _start_case,
    "wake": _wake_case,
    "cancel-drawer": _cancel_case,
    "poweroff-missing": _poweroff_missing_case,
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_write_on_a_locked_db_does_not_block_another_request(room_server, name):
    admin = room_server["admin"]
    call = CASES[name](room_server)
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
    assert done.status_code == 200, done.text
    assert done_at >= LOCK_SECONDS - 0.1, done_at
