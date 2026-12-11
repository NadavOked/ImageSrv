"""#2750: the last handlers of the list -- room close, capture order, machine power, the
boot menu's settings read and the auto-reboot loop -- run their sqlite off the event loop.

Proof, as in `test_netcfg_async_2750.py`: `Database.execute` is wrapped, and a statement that runs on a thread that has an
event loop is recorded. After a warm-up request the handler must leave the record empty, and still answer as before.

Negative control: the production files (`server/rounds/room.py`, `server/library/capture.py`,
`server/console/monitor.py`, `server/interserver/api.py`, `server/app_boot.py`, `server/auto_reboot.py`) at the base:
each test below fails on the list of statements that ran on the loop.
"""

from __future__ import annotations

import asyncio
import threading

import pytest

pytest.importorskip("fastapi")

from test_netcfg_async_2750 import on_loop, _quiet  # noqa: E402,F401 -- fixture


def test_closing_a_round_runs_no_sqlite_on_the_loop(server, on_loop):
    assert server["admin"].get("/api/console/me").status_code == 200       # warm-up
    with on_loop as seen:
        r = server["admin"].post("/api/console/room/close", json={})       # no typed name: refused, after the read
    assert r.status_code in (400, 409), r.text
    _quiet(seen, "POST /room/close")


def test_ordering_a_capture_runs_no_sqlite_on_the_loop(server, on_loop):
    assert server["admin"].get("/api/console/me").status_code == 200
    with on_loop as seen:
        r = server["admin"].post("/api/console/tasks/capture", json={})
    assert r.status_code >= 400, r.text                                    # an empty order is refused, in the pool
    _quiet(seen, "POST /tasks/capture")


def test_machine_power_runs_no_sqlite_on_the_loop(server, on_loop):
    assert server["admin"].get("/api/console/me").status_code == 200
    with on_loop as seen:
        r = server["admin"].post("/api/console/monitor/aa:bb:cc:dd:ee:01/power",
                                 json={"action": "reboot", "confirm": "x"})
    assert r.status_code == 404, r.text                                    # a machine we do not know
    _quiet(seen, "POST /monitor/{mac}/power")


def test_the_boot_menu_reads_the_stations_switch_off_the_loop(server, monkeypatch):
    from server.console import monitor
    where = []
    original = monitor.stations_enabled

    def spy(conn):
        try:
            asyncio.get_running_loop()
            where.append("loop")
        except RuntimeError:
            where.append("pool")
        return original(conn)
    monkeypatch.setattr(monitor, "stations_enabled", spy)
    from fastapi.testclient import TestClient
    assert TestClient(server["app"]).get("/boot/menu?mac=aa:bb:cc:dd:ee:01").status_code == 200
    assert where and set(where) == {"pool"}, where


def test_the_auto_reboot_check_runs_in_the_pool_and_keeps_the_loop_free(monkeypatch):
    from server import auto_reboot
    seen = {}

    class Slow:
        def __init__(self, rt, reboot):
            pass

        def tick(self):
            try:
                asyncio.get_running_loop()
                seen["where"] = "loop"
            except RuntimeError:
                seen["where"] = "pool"
            seen["thread"] = threading.current_thread().name
            import time
            time.sleep(0.5)

    monkeypatch.setattr(auto_reboot, "Scheduler", Slow)

    async def scenario():
        task = asyncio.create_task(auto_reboot.run(object(), interval=60))
        await asyncio.sleep(0.1)
        t0 = asyncio.get_running_loop().time()
        await asyncio.sleep(0)                      # the loop answers while the check is still sleeping
        free_after = asyncio.get_running_loop().time() - t0
        task.cancel()
        return free_after

    assert asyncio.run(scenario()) < 0.2
    assert seen["where"] == "pool", seen
