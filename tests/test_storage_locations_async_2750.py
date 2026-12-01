"""#2750, part B slice 5: the storage-location routes do their sqlite (and mount/fstab) work off the event loop.

`POST /storage-locations`, `POST /{id}/add-disk`, `POST /{id}/mount`, `POST /{id}/format` and
`DELETE /{id}` were `async def` doing sqlite -- and the mount, `mkfs` and fstab hooks -- on the loop.
A write that waits for the lock, or a slow `mount`, stopped every other request. The body is read on
the loop; the work runs in `run_in_threadpool`.

Two tests, like the other slices: an AST scan of the module (the same detector as
`test_agent_port_async_2750`), and a behaviour test that holds the write lock while `/me` is requested.
"""

from __future__ import annotations

import ast
import asyncio
import sqlite3
import threading
import time

import pytest

pytest.importorskip("fastapi")

from test_agent_port_async_2750 import ROOT, _db_on_loop, _defs, _is_route
from test_storage_locations import IQN, _create_iscsi, _create_nfs, env  # noqa: F401 -- `env` is a fixture

LOCK_SECONDS = 2.0
BASE = "/api/console/storage-locations"


def test_no_storage_location_route_does_sqlite_on_the_event_loop():
    path = ROOT / "server" / "console" / "storage_locations.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    defs = _defs(tree)
    routes = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and _is_route(n)]
    assert len(routes) >= 5, [n.name for n in routes]       # a path typo would scan nothing
    flagged = {n.name: _db_on_loop(n, defs) for n in routes if _db_on_loop(n, defs)}
    assert not flagged, ("async def routes that touch the DB on the event loop (#2750) -- "
                         f"read the body on the loop, run the work in run_in_threadpool: {flagged}")


def test_storage_writes_on_a_locked_db_do_not_block_another_request(env):
    httpx = pytest.importorskip("httpx")
    admin = env["admin"]
    # Two iSCSI locations ready to mount / format, and a disconnected one ready to delete.
    mount_id = _create_iscsi(env, "san-mount").json()["id"]
    format_id = _create_iscsi(env, "san-format").json()["id"]
    for loc_id in (mount_id, format_id):
        assert admin.post(f"{BASE}/{loc_id}/iscsi-login").status_code == 200
    env["fake"].disk_status = "fs"                  # mount without a format; format only with `wipe`
    delete_id = _create_nfs(env, "nas-delete").json()["id"]
    assert admin.post(f"{BASE}/{delete_id}/disconnect").status_code == 200
    assert admin.get("/api/console/me").status_code == 200      # warm-up: /me below only reads

    locker = sqlite3.connect(env["ctx"].conn._path, isolation_level=None, check_same_thread=False)
    locker.execute("BEGIN IMMEDIATE")               # the write lock, held by "someone else"
    released = threading.Event()

    def release():
        locker.execute("ROLLBACK")
        released.set()

    timer = threading.Timer(LOCK_SECONDS, release)

    async def scenario():
        transport = httpx.ASGITransport(app=env["app"])
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                     cookies=admin.cookies) as client:
            t0 = time.monotonic()

            async def timed(method, url, body):
                r = await client.request(method, url, json=body)
                return r, time.monotonic() - t0

            async def light():
                await asyncio.sleep(0.2)            # every write is already waiting on the lock
                r = await client.get("/api/console/me")
                return r, time.monotonic() - t0

            nfs = {"server": "10.44.10.20", "export": "/mnt/pool/images", "version": "4.1", "readonly": False}
            return await asyncio.gather(
                timed("POST", BASE, {"name": "nas-lock", "type": "nfs", "params": nfs, "tested": True}),
                timed("POST", f"{BASE}/{mount_id}/mount", {"format": False}),
                timed("POST", f"{BASE}/{format_id}/format", {"confirm": IQN, "wipe": True}),
                timed("DELETE", f"{BASE}/{delete_id}", {"confirm": "nas-delete"}),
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
        f" {LOCK_SECONDS}s -- a storage-location write blocked the event loop")
    for response, at in writes:
        assert response.status_code == 200, response.text
        assert at >= LOCK_SECONDS - 0.1, at
