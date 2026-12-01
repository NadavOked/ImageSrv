"""#2750, part B slice 6: the MFA and session-revoke routes do their sqlite and password work off the event loop.

`POST /me/mfa/verify`, `/me/mfa/enable`, `/me/mfa/disable`, `/login/mfa` and `/sessions/revoke` were `async def`
doing sqlite on the loop -- and `/login/mfa` and `/me/mfa/disable` also checked a password hash there. A write that
waits for the lock, or a slow hash, stopped every other request. The body is read on the loop; the work runs in
`run_in_threadpool`.

Two tests, like the other slices: an AST scan of the module (the detector of `test_agent_port_async_2750`) and a
behaviour test that holds the write lock while `/me` is requested.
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
from test_mfa_guard_2470 import PW, _admin, _wrong, clocks  # noqa: F401 -- `clocks` is a fixture
from server.console import totp

LOCK_SECONDS = 2.0


def test_no_mfa_route_does_sqlite_on_the_event_loop():
    tree = ast.parse((ROOT / "server" / "console" / "mfa.py").read_text(encoding="utf-8"))
    defs = _defs(tree)
    routes = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and _is_route(n)]
    assert len(routes) >= 5, [n.name for n in routes]       # a path typo would scan nothing
    flagged = {n.name: _db_on_loop(n, defs) for n in routes if _db_on_loop(n, defs)}
    assert not flagged, ("async def routes that touch the DB on the event loop (#2750) -- "
                         f"read the body on the loop, run the work in run_in_threadpool: {flagged}")


def test_mfa_writes_on_a_locked_db_do_not_block_another_request(server, clocks):
    httpx = pytest.importorskip("httpx")
    client, secret = _admin(server, "m2750")
    assert server["admin"].post("/api/console/users", json={
        "username": "t2750", "password": PW, "role": "admin"}).status_code == 200   # the session to revoke
    wrong = _wrong(totp.totp_code(secret, when=clocks["now"]))
    assert server["admin"].get("/api/console/me").status_code == 200      # warm-up: /me below only reads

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
                                     cookies=client.cookies) as mfa_client, \
                httpx.AsyncClient(transport=transport, base_url="http://testserver",
                                  cookies=server["admin"].cookies) as admin_client:
            t0 = time.monotonic()

            async def timed(http, method, url, body):
                r = await http.request(method, url, json=body)
                return r, time.monotonic() - t0

            async def light():
                await asyncio.sleep(0.2)            # every write is already waiting on the lock
                r = await admin_client.get("/api/console/me")
                return r, time.monotonic() - t0

            return await asyncio.gather(
                timed(mfa_client, "POST", "/api/console/me/mfa/verify", {"code": wrong}),
                timed(mfa_client, "POST", "/api/console/me/mfa/enable", {"code": wrong}),
                timed(admin_client, "POST", "/api/console/sessions/revoke", {"username": "t2750"}),
                light())

    timer.start()
    try:
        (verify, verify_at), (enable, enable_at), (revoke, revoke_at), (me, me_at) = asyncio.run(scenario())
    finally:
        timer.cancel()
        if not released.is_set():
            release()
        locker.close()

    assert me.status_code == 200, me.text
    assert me_at < LOCK_SECONDS - 0.5, (
        f"/me finished {me_at:.2f}s after the lock was taken; the lock was held"
        f" {LOCK_SECONDS}s -- an MFA or session write blocked the event loop")
    # The wrong code is refused as before, after waiting for the lock to count the failure.
    assert verify.status_code == 401 and enable.status_code == 401, (verify.text, enable.text)
    assert revoke.status_code == 200, revoke.text
    assert min(verify_at, enable_at, revoke_at) >= LOCK_SECONDS - 0.1, (verify_at, enable_at, revoke_at)
