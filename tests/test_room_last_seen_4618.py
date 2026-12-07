"""#4618 -- the room view says when each machine last spoke, for "off since 08:10" on the phone's monitor list.

`GET /api/console/room` (and `/api/console/remote/room`, the same view) gave `awake` and nothing about *when*: the
mockup's offline cloner reads "כבוי מאז 08:10", and the phone had no stamp to draw it from. `last_seen` is the machine's
own `net_devices.last_seen`, read-only. None = never seen (or a stamp that does not read), and then the list shows "off"
and no time -- never a made-up one.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from server.app import create_console_app  # noqa: E402
from server.console import remote_mode  # noqa: E402
from test_server_room import CLONER1, CLONER2, cloner_hello, room, room_server  # noqa: E402,F401


def _by_mac(view: dict) -> dict:
    return {m["mac"]: m for m in view["machines"]}


def test_a_machine_that_spoke_carries_its_own_last_seen_and_one_that_never_did_has_none(room_server):
    rs, ctx = room_server, room_server["ctx"]
    cloner_hello(rs["anon"], CLONER1, ["S1", "S2"])
    stamp = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(timespec="seconds")
    ctx.conn.execute("UPDATE net_devices SET last_seen = ? WHERE mac = ?", (stamp, CLONER1))
    ctx.conn.commit()

    machines = _by_mac(room(rs["admin"]))
    assert machines[CLONER1]["last_seen"] == stamp                  # the stored stamp, not "now" and not the machine's clock
    assert machines[CLONER1]["awake"] is False                     # three hours ago: off, and the stamp says since when
    assert machines[CLONER2]["last_seen"] is None                  # never said hello: no time at all


def test_a_stamp_that_does_not_read_is_none_not_a_made_up_time(room_server):
    rs, ctx = room_server, room_server["ctx"]
    cloner_hello(rs["anon"], CLONER1, ["S1", "S2"])
    ctx.conn.execute("UPDATE net_devices SET last_seen = ? WHERE mac = ?", ("not-a-time", CLONER1))
    ctx.conn.commit()
    assert _by_mac(room(rs["admin"]))[CLONER1]["last_seen"] is None


def test_the_phone_prefix_serves_the_same_stamp(room_server):
    rs, ctx = room_server, room_server["ctx"]
    cloner_hello(rs["anon"], CLONER1, ["S1", "S2"])
    stamp = (datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat(timespec="seconds")
    ctx.conn.execute("UPDATE net_devices SET last_seen = ? WHERE mac = ?", (stamp, CLONER1))
    ctx.conn.commit()
    assert rs["admin"].post("/api/console/settings", json={remote_mode.SETTING: True}).status_code == 200
    phone = TestClient(create_console_app(rs["app"].state.runtime))
    assert phone.post("/api/console/login", json={"username": "labtech", "password": "deploy-pass-1"}).status_code == 200
    got = phone.get("/api/console/remote/room")
    assert got.status_code == 200
    assert _by_mac(got.json())[CLONER1]["last_seen"] == stamp
