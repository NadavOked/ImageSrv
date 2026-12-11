"""#4618 (Nadav 03/12): the phone's monitor list shows a small picture of each machine's screen.

"A thumbnail that refreshes every 5 seconds and does not take the place of the one viewer; live view only on a tap."
Pinned here, against the fake machine of test_monitor (the real handshake, a real frame in BGR233):
  * `GET /api/console/remote/monitor/{mac}/thumb` is a PNG of the machine's screen, for the deploy user and the admin,
    only while the switch is on;
  * within 5 seconds every phone gets the same picture and the machine is not asked again; after 5 it is;
  * the picture does not take the viewer slot: a viewer opens after it, and a viewer who holds the machine keeps it;
  * the secret moves on with it (#1837), and the next viewer authenticates with the moved secret;
  * a machine that is off, not known, or has no secret: no picture and no TCP to it.
"""

from __future__ import annotations

import asyncio
import struct
import zlib
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.console import auth, monitor, monitor_thumb, remote_mode
from server.db import set_setting
from test_monitor import CHALLENGE, FB_REQUEST, MAC, SECRET, SERVER_INIT, FakeMachine, hmac16, prepare_secret_machine

REMOTE_WS = f"/api/console/remote/monitor/{MAC}"
THUMB = REMOTE_WS + "/thumb"
RED, BLUE = 0x07, 0xC0                     # BGR233: red max at shift 0, blue max at shift 6


class ScreenMachine(FakeMachine):
    """The fake monitor, and a 64x32 screen (SERVER_INIT): left half red, right half blue, sent as two Raw
    rectangles in one FramebufferUpdate, after a Bell (a message the grab skips)."""

    def write(self, payload: bytes) -> None:
        super().write(payload)
        if payload.startswith(b"\x03") and len(payload) == 10 and payload != FB_REQUEST:
            half = bytes([RED]) * (32 * 32), bytes([BLUE]) * (32 * 32)
            rects = b"".join(struct.pack(">HHHHi", x, 0, 32, 32, 0) + data for x, data in ((0, half[0]), (32, half[1])))
            self._reply(b"\x02" + b"\x00\x00" + struct.pack(">H", 2) + rects)


def _pixels(png: bytes) -> tuple[int, int, bytes]:
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", png[16:24])
    idat, pos = b"", 8
    while pos < len(png):
        length, tag = struct.unpack(">I4s", png[pos:pos + 8])
        if tag == b"IDAT":
            idat += png[pos + 8:pos + 8 + length]
        pos += 12 + length
    raw = zlib.decompress(idat)
    rows = [raw[r * (width * 3 + 1) + 1:(r + 1) * (width * 3 + 1)] for r in range(height)]
    return width, height, b"".join(rows)


@pytest.fixture()
def rig(server):
    prepare_secret_machine(server)
    set_setting(server["ctx"].conn, remote_mode.SETTING, "true")
    machines: list[FakeMachine] = []
    now = [1000.0]

    async def connector(_host, _port):
        machine = ScreenMachine()
        machines.append(machine)
        return machine, machine

    app = FastAPI()
    app.include_router(monitor.create_monitor_router(server["ctx"], open_connection=connector, clock=lambda: now[0]))
    conn = server["ctx"].conn

    def client(name: str, role: str, purpose: str = "") -> TestClient:
        c = TestClient(app)
        c.cookies.set(auth.COOKIE_NAME, auth.issue(conn, name, role, purpose=purpose))
        return c

    return SimpleNamespace(server=server, machines=machines, now=now, anon=TestClient(app),
                           deploy=client("labtech", "deploy", auth.PURPOSE_REMOTE),
                           admin=client("noc", "admin", auth.PURPOSE_REMOTE))


def _watch(ws) -> None:
    assert ws.receive_bytes() == b"RFB 003.008\n"
    ws.send_bytes(b"RFB 003.008\n")
    assert ws.receive_bytes() == b"\x01\x01"
    ws.send_bytes(b"\x01")
    assert ws.receive_bytes() == b"\x00\x00\x00\x00"
    ws.send_bytes(b"\x01")
    assert ws.receive_bytes() == SERVER_INIT


def test_the_list_gets_a_png_of_the_machine_screen(rig):
    r = rig.deploy.get(THUMB)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/png" and "max-age=5" in r.headers["cache-control"]
    width, height, rgb = _pixels(r.content)
    assert (width, height) == (64, 32)
    assert rgb[0:3] == b"\xff\x00\x00"                          # left: red
    assert rgb[(63) * 3:(64) * 3] == b"\x00\x00\xff"            # right: blue
    assert rgb[(31 * 64 + 40) * 3:(31 * 64 + 41) * 3] == b"\x00\x00\xff"
    # what the proxy asked the machine for: shared, 8 bits a pixel, Raw, one full frame
    machine = rig.machines[0]
    assert b"\x01" in machine.writes
    assert b"\x00\x00\x00\x00" + monitor_thumb.PIXEL_FORMAT_BGR233 in machine.writes
    assert struct.pack(">BBHHHH", 3, 0, 0, 0, 64, 32) in machine.writes
    assert machine.closed


def test_within_five_seconds_every_phone_gets_the_same_picture_and_the_machine_is_asked_once(rig):
    first = rig.deploy.get(THUMB)
    rig.now[0] += 4.9
    assert rig.admin.get(THUMB).content == first.content
    assert len(rig.machines) == 1
    rig.now[0] += 0.1
    assert rig.deploy.get(THUMB).status_code == 200
    assert len(rig.machines) == 2


def test_the_picture_does_not_take_the_viewer_slot(rig):
    assert rig.deploy.get(THUMB).status_code == 200
    assert rig.deploy.get(REMOTE_WS + "/control").json()["holder"] is None
    with rig.admin.websocket_connect(REMOTE_WS) as ws:            # the slot is free after the picture
        _watch(ws)
        rig.now[0] += 5
        assert rig.deploy.get(THUMB).status_code == 200            # and a picture while someone watches
        state = rig.deploy.get(REMOTE_WS + "/control").json()
        assert state["holder"] == "noc"                            # the viewer still holds it
    assert len(rig.machines) == 3


def test_the_secret_moves_on_and_the_next_viewer_uses_the_moved_one(rig):
    assert rig.deploy.get(THUMB).status_code == 200
    moved = monitor.next_secret(SECRET, CHALLENGE)
    row = rig.server["ctx"].conn.execute("SELECT monitor_secret FROM net_devices WHERE mac = ?", (MAC,)).fetchone()
    assert row["monitor_secret"] == moved
    with rig.admin.websocket_connect(REMOTE_WS) as ws:
        _watch(ws)
    assert rig.machines[0].response == hmac16(SECRET, CHALLENGE)
    assert rig.machines[1].response == hmac16(moved, CHALLENGE)


def test_switch_off_or_no_login_no_picture_and_no_tcp(rig):
    assert rig.anon.get(THUMB).status_code == 401
    set_setting(rig.server["ctx"].conn, remote_mode.SETTING, "false")
    assert rig.deploy.get(THUMB).status_code == 403
    assert rig.admin.get(THUMB).status_code == 403
    assert rig.machines == []


def test_a_machine_that_is_off_or_unknown_or_has_no_secret_gets_no_tcp(rig):
    conn = rig.server["ctx"].conn
    assert rig.deploy.get("/api/console/remote/monitor/not-a-mac/thumb").status_code == 404
    conn.execute("UPDATE net_devices SET monitor_secret = NULL WHERE mac = ?", (MAC,))
    conn.commit()
    assert rig.deploy.get(THUMB).status_code == 409
    conn.execute("UPDATE net_devices SET last_seen = NULL WHERE mac = ?", (MAC,))
    conn.commit()
    assert rig.deploy.get(THUMB).status_code == 409
    assert rig.machines == []


@pytest.mark.parametrize("rect,why", [
    (struct.pack(">HHHHi", 60, 0, 32, 32, 0), "outside"),
    (struct.pack(">HHHHi", 0, 0, 32, 32, 7), "encoding 7"),
])
def test_a_frame_that_does_not_read_is_an_error_by_name(rect, why):
    class Odd(FakeMachine):
        def write(self, payload: bytes) -> None:
            super().write(payload)
            if payload.startswith(b"\x03") and len(payload) == 10:
                self._reply(b"\x00\x00" + struct.pack(">H", 1) + rect)

    machine = Odd()
    machine._pending.clear()                                       # no banner: the grab starts after the handshake
    machine.response = b"x" * 16                                   # past the handshake: ClientInit gets ServerInit
    with pytest.raises(monitor_thumb.FrameError, match=why):
        asyncio.run(monitor_thumb.grab(machine, machine))
