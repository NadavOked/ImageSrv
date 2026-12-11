"""#2750: the interserver peer routes (`/pull-grants`, `/pull-grants/revoke`, `/pull-from-peer`) run their sqlite off the loop.

A file of its own: `test_storage_pull` needs pyOpenSSL and skips the whole module without it. Same proof as
`test_routes_off_loop_2750.py`: a statement that runs on a thread that has an event loop is recorded, and must not be.

Negative control: `server/interserver/api.py` at the base.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_netcfg_async_2750 import on_loop, _quiet  # noqa: E402,F401 -- fixture
from test_storage_pull import paired_ctx  # noqa: E402,F401 -- fixture


def test_the_interserver_peer_routes_run_no_sqlite_on_the_loop(paired_ctx, on_loop):
    """The three routes that authenticate the parent from the settings table. The body is empty, so each is refused by the
    service -- which is reached in the pool, after the credential read."""
    from fastapi.testclient import TestClient
    from server.interserver import api as interserver_api
    ctx, peer, token = paired_ctx
    client = TestClient(interserver_api.create_interserver_app(ctx, lambda _req: peer))
    headers = {"Authorization": f"Bearer {token}", "ImageSrv-Protocol-Version": "2.1"}
    assert client.get("/api/interserver/v1/ping", headers=headers).status_code == 200          # warm-up
    for path in ("/pull-grants", "/pull-grants/revoke", "/pull-from-peer"):
        with on_loop as seen:
            r = client.post(f"/api/interserver/v1{path}", json={}, headers=headers)
        assert r.status_code >= 400, (path, r.text)
        _quiet(seen, f"POST {path}")
