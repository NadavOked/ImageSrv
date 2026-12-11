"""#4929: `POST /storage-nodes/enroll/preview` reads the secondary's TLS key off the event loop.

`enroll_preview` is an `async def`, and `storage_client.fetch_server_spki` is a blocking TLS round trip over the
network. Called on the loop, a secondary that does not answer held *every* other request (agent hellos included)
until the connect timeout. It now runs through `run_in_threadpool`, as the other handlers of #2750 do. The scan of
`test_async_sqlite_scan_2750.py` cannot see this one (no database), so this test runs the route.

The check does not depend on timing: the stand-in for `fetch_server_spki` asks whether an event loop is running on
its own thread. `asyncio.get_running_loop()` answers on the loop and raises in a worker thread.

Negative control: with `server/console/storage.py` back at the base the stand-in is called on the loop.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from server.interserver import storage_client                                 # noqa: E402

SPKI = "ab" * 32
URL = "https://10.20.0.32:7700/api/interserver/v1"


def _record_where_it_runs(monkeypatch, answer):
    ran_on_loop = []

    def fetch(host, port):
        try:
            asyncio.get_running_loop()
            ran_on_loop.append(True)
        except RuntimeError:
            ran_on_loop.append(False)
        return answer(host, port)

    monkeypatch.setattr(storage_client, "fetch_server_spki", fetch)
    return ran_on_loop


def test_the_secondary_spki_is_read_off_the_event_loop(server, monkeypatch):
    from test_interserver_enrollment import _local_client
    ran_on_loop = _record_where_it_runs(monkeypatch, lambda host, port: SPKI)
    resp = _local_client(server).post("/api/console/storage-nodes/enroll/preview", json={"url": URL})
    assert resp.status_code == 200, resp.text
    assert resp.json()["secondary_spki"] == SPKI              # the answer is unchanged
    assert ran_on_loop == [False], f"fetch_server_spki ran on the event loop: {ran_on_loop}"


def test_an_unreachable_secondary_is_still_a_502(server, monkeypatch):
    from test_interserver_enrollment import _local_client

    def refuse(host, port):
        raise OSError("timed out")

    ran_on_loop = _record_where_it_runs(monkeypatch, refuse)
    resp = _local_client(server).post("/api/console/storage-nodes/enroll/preview", json={"url": URL})
    assert resp.status_code == 502, resp.text
    assert ran_on_loop == [False], f"fetch_server_spki ran on the event loop: {ran_on_loop}"
