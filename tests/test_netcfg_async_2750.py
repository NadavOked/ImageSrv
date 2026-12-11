"""#2750: the netcfg and DHCP handlers do not run sqlite on the event loop.

`PUT /net/config/{name}` (and `_configure`, `_apply`, `_arm`), `POST .../preview`, `PUT .../deploy`, `PUT .../second`,
`POST .../confirm` and `PUT /net/interfaces/{name}` read and wrote the settings table and the journal directly on the
loop. When the database is locked each of them held every other request for `busy_timeout` (5 s).

Proof, one test per handler: `Database.execute` / `executemany` / `executescript` are wrapped, and a statement is
recorded when it runs on a thread that has an event loop (`asyncio.get_running_loop()` does not raise). A statement in a
pool thread has no loop. After a warm-up request, the handler must leave the record empty -- and still answer as before.

The sqlite is also what the statements are: the answer of each handler is checked too, so a test that passes by the
handler not reaching the database cannot pass.

Negative control: the production files (`server/console/netcfg.py`, `server/console/dhcp.py`) at the base. The record is
then the list of statements that ran on the loop, and every test below fails on it.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from server import db as server_db  # noqa: E402
from test_deploy_bond_1264 import _second, lab  # noqa: E402,F401 -- fixture
from test_server_netcfg import CONF, ROUTE, STATIC, confirm, net_server, put  # noqa: E402,F401 -- fixture


@pytest.fixture()
def on_loop(monkeypatch):
    """The statements that ran on an event-loop thread since `watch()`."""
    seen: list[str] = []
    state = {"on": False}

    def wrap(name):
        original = getattr(server_db.Database, name)

        def spy(self, sql, *args, **kwargs):
            if state["on"]:
                try:
                    asyncio.get_running_loop()
                except RuntimeError:
                    pass
                else:
                    seen.append(" ".join(str(sql).split())[:90])
            return original(self, sql, *args, **kwargs)
        monkeypatch.setattr(server_db.Database, name, spy)

    for method in ("execute", "executemany", "executescript"):
        wrap(method)

    class Watch:
        def __enter__(self):
            seen.clear()
            state["on"] = True
            return seen

        def __exit__(self, *exc):
            state["on"] = False

    return Watch()


def _quiet(seen, what):
    assert seen == [], f"{what} ran sqlite on the event loop: {seen}"


# --- /net/config/{name} ---------------------------------------------------------------------


def test_configure_a_card_runs_no_sqlite_on_the_loop(net_server, on_loop):
    assert net_server["admin"].get(f"{CONF}").status_code == 200           # warm-up
    with on_loop as seen:
        r = put(net_server, "eth1", address="10.44.9.11")
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    _quiet(seen, "PUT /net/config/eth1 (configure, _configure, _arm, _apply)")


def test_a_refused_configure_runs_no_sqlite_on_the_loop_and_frees_the_card(net_server, on_loop):
    assert net_server["admin"].get(f"{CONF}").status_code == 200
    with on_loop as seen:
        r = put(net_server, "eth1", address="10.44.9.500")
    assert r.status_code == 400 and "כתובת הכרטיס אינה תקינה" in r.json()["detail"]
    _quiet(seen, "a refused PUT /net/config/eth1")
    # the card was claimed before the first await and released on the way out: the next change is not refused
    assert put(net_server, "eth1", address="10.44.9.12").status_code == 200


def test_preview_runs_no_sqlite_on_the_loop(net_server, on_loop):
    assert net_server["admin"].get(f"{CONF}").status_code == 200
    with on_loop as seen:
        r = net_server["admin"].post(f"{CONF}/eth1/preview", json={**STATIC})
    assert r.status_code == 200 and "10.44.9.10" in r.json()["after"], r.text
    _quiet(seen, "POST /net/config/eth1/preview")


def test_confirm_runs_no_sqlite_on_the_loop(net_server, on_loop):
    assert put(net_server, "eth1", routes=[ROUTE]).status_code == 200       # a route arms the rollback marker
    with on_loop as seen:
        r = confirm(net_server, "eth1")
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    _quiet(seen, "POST /net/config/confirm")
    with on_loop as seen:                                    # nothing pending: drain_crumbs, then 409
        again = confirm(net_server, "eth1")
    assert again.status_code == 409
    _quiet(seen, "POST /net/config/confirm with nothing pending")


# --- /net/config/{name}/deploy and /second ---------------------------------------------------


def test_saving_the_deploy_network_runs_no_sqlite_on_the_loop(lab, on_loop):
    body = {"network": "10.44.9.0", "netmask": "255.255.255.0", "range_start": "10.44.9.60",
            "range_end": "10.44.9.210", "lease": "12h", "confirm": "eth1"}
    assert lab.client.get(f"{CONF}").status_code == 200
    with on_loop as seen:
        r = lab.client.put(f"{CONF}/eth1/deploy", json=body)
    assert r.status_code == 200 and r.json()["ok"], r.text
    _quiet(seen, "PUT /net/config/eth1/deploy (_save_deploy)")


def test_adding_and_removing_a_second_card_runs_no_sqlite_on_the_loop(lab, on_loop):
    assert lab.client.get(f"{CONF}").status_code == 200
    with on_loop as seen:
        added = _second(lab, "eth1", "eth2")
    assert added.status_code == 200 and added.json()["ok"], added.text
    _quiet(seen, "PUT /net/config/eth1/second (add)")
    with on_loop as seen:
        removed = _second(lab, "bond0", "")
    assert removed.status_code == 200 and removed.json()["ok"], removed.text
    _quiet(seen, "PUT /net/config/bond0/second (remove)")


def test_a_refused_second_card_frees_the_card(lab, on_loop):
    with on_loop as seen:
        r = _second(lab, "eth1", "eth0")                         # the management card
    assert r.status_code == 409 and "כרטיס הניהול" in r.json()["detail"]
    _quiet(seen, "a refused PUT /second")
    assert _second(lab, "eth1", "eth2").json()["ok"]             # `applying` was released


# --- /net/interfaces/{name} (the DHCP router) ------------------------------------------------


def test_configure_dhcp_on_a_card_runs_no_sqlite_on_the_loop(net_server, on_loop):
    assert net_server["admin"].get(f"{CONF}").status_code == 200
    with on_loop as seen:
        r = net_server["admin"].put("/api/console/net/interfaces/eth1", json={"enabled": False})
    assert r.status_code == 200, r.text
    _quiet(seen, "PUT /net/interfaces/eth1 (dhcp.configure)")
    rows = net_server["ctx"].conn.execute(
        "SELECT value FROM settings WHERE key LIKE 'dhcp:eth1%'").fetchall()
    assert rows, "the DHCP setting was written"
