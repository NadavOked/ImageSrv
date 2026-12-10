"""#4998: a /boot answer leaves the server in one write, not headers and then a body.

pcap on a VM (ESXi, 10/12, main e4c2f4b15): every `/boot/step` answer went out as two TCP segments, 217 bytes of headers and
then 1 byte of body 0.1 ms later (`/boot/menu`: 220, 2680, 189). GRUB read the headers, asked for the body, found the queue
empty and waited ~420 ms: five times in one UEFI boot, once in BIOS. uvicorn writes the status line and headers in one
`transport.write` and the body in another, and asyncio sets TCP_NODELAY, so each write is its own segment.

`server/net/grub_close.py` (`ResetBootOnPeerClose`, the protocol class of the /boot listener) now holds the small writes of a
/boot answer until the app has finished sending it, and writes them together. The test drives the real uvicorn protocol class
that `server.main.agent_uvicorn_config` builds, with a transport that records every `write` -- what uvicorn asked the transport to
send, which is one segment each on a real socket. It does not prove that GRUB stops waiting: that is the metal check (`needs:metal`).
"""

import asyncio

import pytest

from boot.grub_menu import GrubConfig
from boot.http import create_boot_asgi

uvicorn = pytest.importorskip("uvicorn")
from uvicorn.server import ServerState  # noqa: E402

from server import main as server_main  # noqa: E402

CONFIG = GrubConfig(server_base="http://127.0.0.1:7712")
ANSWER = {"schema": 1, "known": True, "role": "classroom", "task": {"type": "deploy"}}
MAC = "b4:2e:99:07:1a:c4"
GRUB_REQUEST = "GET {path} HTTP/1.1\r\nHost: 10.44.0.10:7711\r\nUser-Agent: GRUB 2.12\r\n{extra}\r\n"


class Wire(asyncio.Transport):
    """What the protocol writes to, in order: `("write", bytes)` and `("close", b"")`."""

    def __init__(self) -> None:
        super().__init__(extra={"peername": ("10.44.0.196", 21550), "sockname": ("10.44.0.10", 7711)})
        self.events: list[tuple[str, bytes]] = []
        self._closing = False

    def write(self, data) -> None:
        self.events.append(("write", bytes(data)))

    def is_closing(self) -> bool:
        return self._closing

    def close(self) -> None:
        self._closing = True
        self.events.append(("close", b""))

    def abort(self) -> None:
        self.close()

    def pause_reading(self) -> None:
        pass

    def resume_reading(self) -> None:
        pass

    @property
    def writes(self) -> list[bytes]:
        return [data for kind, data in self.events if kind == "write" and data]   # write(b"") sends nothing on a socket


def _boot_app(boot_dir):
    boot = create_boot_asgi(resolve=lambda mac, ip: dict(ANSWER), config=CONFIG, boot_dir=boot_dir,
                            record=lambda mac, step: True)

    async def app(scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/boot/"):
            await boot(dict(scope, root_path="/boot"), receive, send)
            return
        # an ordinary API answer: headers, then a body, as two sends
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-length", b"2")]})
        await send({"type": "http.response.body", "body": b"ok"})
    return app


def _complete(raw: bytes) -> bool:
    head, sep, body = raw.partition(b"\r\n\r\n")
    if not sep:
        return False
    length = next(int(line.split(b":", 1)[1]) for line in head.split(b"\r\n") if line.lower().startswith(b"content-length:"))
    return len(body) >= length


async def _serve(app, path: str, extra: str = "") -> Wire:
    """One request through the protocol class production uses, until the whole answer is on the wire."""
    loop = asyncio.get_running_loop()
    config = server_main.agent_uvicorn_config(app, "127.0.0.1", 0)
    config.load()
    protocol = config.http_protocol_class(config=config, server_state=ServerState(), app_state={}, _loop=loop)
    wire = Wire()
    protocol.connection_made(wire)
    protocol.data_received(GRUB_REQUEST.format(path=path, extra=extra).encode())
    for _ in range(1000):
        if _complete(b"".join(wire.writes)):
            break
        await asyncio.sleep(0.005)
    else:
        pytest.fail("the answer never completed: %r" % wire.events[:3])
    await asyncio.sleep(0.05)   # a second write, if one were coming, would be here
    protocol.connection_lost(None)
    return wire


@pytest.mark.parametrize("path", [f"/boot/step?mac={MAC}&s=entry", f"/boot/menu?mac={MAC}"])
def test_a_boot_answer_is_one_write(tmp_path, path):
    wire = asyncio.run(_serve(_boot_app(tmp_path), path))
    writes = wire.writes
    assert len(writes) == 1, [len(w) for w in writes]
    head, sep, body = writes[0].partition(b"\r\n\r\n")
    assert sep and head.startswith(b"HTTP/1.1 200")
    assert b"Content-Length: " + str(len(body)).encode() in head   # not chunked (#1663): the length is still said
    assert b"Transfer-Encoding" not in head
    assert body


def test_an_answer_that_is_not_boot_is_left_as_it_was(tmp_path):
    wire = asyncio.run(_serve(_boot_app(tmp_path), "/api/v1/ping"))
    writes = wire.writes
    assert len(writes) == 2, [len(w) for w in writes]
    assert writes[0].endswith(b"\r\n\r\n") and writes[1] == b"ok"


def test_a_kernel_sized_file_arrives_whole_and_in_order(tmp_path):
    kernel = bytes(range(256)) * (3 * 4096)   # 3 MiB: three 1 MiB chunks, none of them held back
    (tmp_path / "vmlinuz").write_bytes(kernel)
    wire = asyncio.run(_serve(_boot_app(tmp_path), "/boot/vmlinuz"))
    head, _, body = b"".join(wire.writes).partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200")
    assert body == kernel


def test_what_was_held_is_written_before_the_connection_closes(tmp_path):
    wire = asyncio.run(_serve(_boot_app(tmp_path), f"/boot/step?mac={MAC}&s=entry", extra="Connection: close\r\n"))
    kinds = [kind for kind, _ in wire.events]
    assert "close" in kinds
    assert kinds.index("close") > max(i for i, kind in enumerate(kinds) if kind == "write")
    assert _complete(b"".join(wire.writes)) and b"".join(wire.writes).endswith(b".")
