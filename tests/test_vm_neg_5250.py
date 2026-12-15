"""#5250: the five undecided mutations of the VM-update screen (`server/vm/vmupdate_api.py`) from
the negative control of #5149. The first run of each ended in an error (a handshake that waits for
bytes nobody sends hangs the existing test until its timeout) and not in a failure on a value.

Every VNC stub here answers the whole handshake, so that a mutated guard ends the test by
returning, and the assertion that fails is on the value: the close code, the reason, the calls to
the connector, or the bytes written to QEMU.
"""

from __future__ import annotations

import asyncio

import pytest

pytest.importorskip("fastapi")

from starlette.websockets import WebSocketDisconnect  # noqa: E402
from test_vmupdate_api import BASE, QemuReader, Writer, viewer_client, vm  # noqa: E402,F401  (the fixture, by usefixtures)

from server.console import auth  # noqa: E402
from server.console.monitor import MachineAuthError  # noqa: E402
from server.vm.vmupdate_api import qemu_handshake  # noqa: E402


pytestmark = pytest.mark.usefixtures("vm")   # a started engine with a fake machine and QEMU (test_vmupdate_api.py)


def _engine(server):
    return server["app"].state.runtime.vmupdate


class Qemu(QemuReader):
    """A VNC that sends the banner, a list of security types, and a whole SecurityResult OK."""

    def __init__(self, banner=b"RFB 003.008\n", types=b"\x01\x01"):
        super().__init__()
        self.chunks = [banner, types, b"\x00\x00\x00\x00"]


def _handshake(qemu):
    writer = Writer()
    try:
        asyncio.run(asyncio.wait_for(qemu_handshake(qemu, writer), timeout=5))
    except MachineAuthError as exc:
        return str(exc), writer.writes
    return None, writer.writes


@pytest.mark.parametrize("banner", [b"HTTP/1.1 400", b"SSH-2.0-OpenS", b"RFB 002.003\n"])
def test_something_that_is_not_rfb_on_the_socket_is_refused_before_a_byte_is_written(banner):
    error, writes = _handshake(Qemu(banner=banner))
    assert error == "על ה-socket של ה-VM עונה משהו שאינו RFB"
    assert writes == []


def test_a_vnc_that_offers_no_none_type_is_refused_before_a_type_is_chosen():
    error, writes = _handshake(Qemu(types=b"\x01\x02"))
    assert error == "ה-VNC של ה-VM אינו מציע None ([2])"
    assert writes == [b"RFB 003.008\n"]           # the version went out; no type was chosen


def test_none_among_other_offered_types_is_chosen():
    error, writes = _handshake(Qemu(types=b"\x02\x02\x01"))
    assert error is None
    assert writes == [b"RFB 003.008\n", b"\x01"]


def _open_screen(server, monkeypatch, role="admin"):
    engine = _engine(server)
    sock = engine.workdir / "vnc.sock"
    monkeypatch.setattr(engine, "vnc_socket", lambda: sock)
    opened = []

    async def connector(path):
        opened.append(path)
        return Qemu(), Writer()

    return viewer_client(server, engine, role, connector), opened


def test_a_deploy_user_is_closed_out_with_a_running_vm_and_the_socket_is_never_opened(server, monkeypatch):
    """The existing gate test has no VM running, so a missing role check ends in 4409 there. With a
    VM running the role check is all that stands between the user and the machine's screen."""
    client, opened = _open_screen(server, monkeypatch, role="deploy")
    with client.websocket_connect(BASE + "/viewer") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_bytes()
    assert (closed.value.code, closed.value.reason) == (4403, "פעולה למנהל בלבד")
    assert opened == []


def test_a_second_screen_for_the_same_admin_is_refused_while_the_first_is_open(server, monkeypatch):
    client, opened = _open_screen(server, monkeypatch)
    with client:                                   # one event loop and one lock for both sockets
        with client.websocket_connect(BASE + "/viewer") as first:
            assert first.receive_bytes() == b"RFB 003.008\n"      # the first is registered and bridged
            with client.websocket_connect(BASE + "/viewer") as second:
                with pytest.raises(WebSocketDisconnect) as closed:
                    second.receive_bytes()
    assert (closed.value.code, closed.value.reason) == (4409, "כבר פתוח אצלך מסך ל-VM")
    assert len(opened) == 1                         # the second never reached the VNC socket


def test_a_session_revoked_in_the_window_before_the_bridge_is_closed_and_the_socket_never_opened(
        server, monkeypatch):
    """#2493: a logout between `auth.check` and the registration found no bridge to cancel. The
    second check (`still_admin`) is what closes that window; `touch` runs between the two, and
    here it is the logout."""
    client, opened = _open_screen(server, monkeypatch)
    token = client.cookies.get(auth.COOKIE_NAME)
    monkeypatch.setattr(_engine(server), "touch", lambda name: auth.revoke(server["ctx"].conn, token))
    with client.websocket_connect(BASE + "/viewer") as ws:
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_bytes()
    assert (closed.value.code, closed.value.reason) == (4401, "נותקת מהקונסולה")
    assert opened == []
