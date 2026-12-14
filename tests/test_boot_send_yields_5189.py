"""#5189: a station that closes in the middle of a boot file is not written to again and again.

`lab-verify.sh` failed after a good deploy of 6ebced556: 92 lines "asyncio: socket.send() raised exception." in one second, the
second `deploy/verify-boot-payload.sh` opened `/boot/initrd.img`, read the headers and closed. Measured on LabRoot (12/12, bisect
over the 346 commits since e4c2f4b15, the same script on every step): 0 warnings up to e4c2f4b15, 98 from the merge of #5144
(`CoalescingTransport` in `server/net/grub_close.py`). A cut `curl ... | head -c 1000` gives 37 per cut on both commits.

The root is the loop in `boot/http.py`, not the wrapper: `await send(...)` does not suspend while the kernel takes the data, so
the loop never gave the event loop a turn, and the transport, already closing, got every later 1 MiB chunk. asyncio logs
the warning from the fifth write on a lost connection (`LOG_THRESHOLD_FOR_CONNLOST_WRITES`). With one turn per chunk the
`connection_lost` callback runs, uvicorn marks the request disconnected and drops the rest of the sends itself.

This test drives the real protocol class of the /boot listener (`server.main.agent_uvicorn_config`) with a transport that behaves
like asyncio's at the moment of a peer close: after the second chunk it is closing and `connection_lost` is queued with
`call_soon`. It counts the writes that still reach the transport after that, and holds them under asyncio's own threshold.
It does not prove the LabRoot journal is quiet: that is `lab-verify.sh` after the deploy.
"""

import asyncio
from asyncio.constants import LOG_THRESHOLD_FOR_CONNLOST_WRITES

import pytest

from boot.grub_menu import GrubConfig
from boot.http import FILE_CHUNK, create_boot_asgi

uvicorn = pytest.importorskip("uvicorn")
from uvicorn.server import ServerState  # noqa: E402

from server import main as server_main  # noqa: E402

CONFIG = GrubConfig(server_base="http://127.0.0.1:7712")
ANSWER = {"schema": 1, "known": True, "role": "classroom", "task": {"type": "deploy"}}
CHUNKS = 12
CLOSE_AFTER_CHUNK = 2


class DyingWire(asyncio.Transport):
    """A transport whose peer goes away after `CLOSE_AFTER_CHUNK` chunks: closing now, `connection_lost` on the next turn."""

    def __init__(self, loop) -> None:
        super().__init__(extra={"peername": ("10.44.0.196", 21550), "sockname": ("10.44.0.10", 7711)})
        self.loop = loop
        self.protocol = None
        self.closing = False
        self.chunks = 0
        self.writes_after_close = 0

    def write(self, data) -> None:
        if self.closing:
            self.writes_after_close += 1
            return
        if len(data) >= FILE_CHUNK:
            self.chunks += 1
            if self.chunks == CLOSE_AFTER_CHUNK:
                self.closing = True
                self.loop.call_soon(self.protocol.connection_lost, None)

    def is_closing(self) -> bool:
        return self.closing

    def close(self) -> None:
        self.closing = True

    def abort(self) -> None:
        self.closing = True

    def pause_reading(self) -> None:
        pass

    def resume_reading(self) -> None:
        pass


async def _serve_and_lose_the_peer(boot_dir) -> DyingWire:
    boot = create_boot_asgi(resolve=lambda mac, ip: dict(ANSWER), config=CONFIG, boot_dir=boot_dir,
                            record=lambda mac, step: True)

    async def app(scope, receive, send):
        await boot(dict(scope, root_path="/boot"), receive, send)

    loop = asyncio.get_running_loop()
    config = server_main.agent_uvicorn_config(app, "127.0.0.1", 0)
    config.load()
    protocol = config.http_protocol_class(config=config, server_state=ServerState(), app_state={}, _loop=loop)
    wire = DyingWire(loop)
    wire.protocol = protocol
    protocol.connection_made(wire)
    protocol.data_received(b"GET /boot/initrd.img HTTP/1.1\r\nHost: 10.44.0.10:7711\r\nUser-Agent: probe\r\n\r\n")
    await asyncio.sleep(0.3)   # the whole loop runs in here; the file is CHUNKS MiB
    return wire


def test_a_closing_connection_gets_fewer_late_writes_than_asyncio_warns_at(tmp_path):
    (tmp_path / "initrd.img").write_bytes(b"\0" * (CHUNKS * FILE_CHUNK))
    wire = asyncio.run(_serve_and_lose_the_peer(tmp_path))
    assert wire.chunks == CLOSE_AFTER_CHUNK, wire.chunks   # the file did start, and the peer went away on the second chunk
    assert wire.writes_after_close < LOG_THRESHOLD_FOR_CONNLOST_WRITES, (
        f"{wire.writes_after_close} writes reached a closing transport after the peer closed "
        f"(asyncio logs 'socket.send() raised exception' from {LOG_THRESHOLD_FOR_CONNLOST_WRITES})")
