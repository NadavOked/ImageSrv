"""#5428 -- negative control for `server/net/grub_close.py`.

GRUB closes a `/boot` connection without ever acknowledging the server's FIN, so the server answers with an RST
(`SO_LINGER` 0, #1423), and small writes of a `/boot` answer leave as one segment (#4998).  `test_boot_keepalive_1423.py`
checks both on the wire.  A mutation run showed what was still free: every boundary of the two cycle predicates, the
coalescing queue (order, size limit, who flushes, what a closed transport drops), the constants, and which failures of
`setsockopt` are survived and which are not.
"""

from __future__ import annotations

import logging
import socket
import struct

import pytest

pytest.importorskip("uvicorn")

from uvicorn.protocols.http.h11_impl import H11Protocol

from server.net import grub_close
from server.net.grub_close import (
    BOOT_PREFIX,
    COALESCE_LIMIT,
    LINGER_RESET,
    CoalescingTransport,
    ResetBootOnPeerClose,
    is_boot_cycle,
    is_finished_boot_cycle,
)


class Cycle:
    def __init__(self, path=None, complete=True, scope="default"):
        if scope == "default":
            scope = {"path": path} if path is not None else {}
        self.scope, self.response_complete = scope, complete


class FakeTransport:
    def __init__(self, closing=False):
        self.events, self.closing, self.socket = [], closing, None

    def write(self, data):
        self.events.append(("write", bytes(data)))

    def close(self):
        self.events.append(("close",))

    def abort(self):
        self.events.append(("abort",))

    def is_closing(self):
        return self.closing

    def get_extra_info(self, name, default=None):
        return self.socket if name == "socket" else default

    marker = "from the transport"


class FakeLoop:
    def __init__(self):
        self.scheduled = []

    def call_soon(self, callback, *args):
        self.scheduled.append((callback, args))

    def run(self):
        todo, self.scheduled = self.scheduled, []
        for callback, args in todo:
            callback(*args)


def wrap(coalescing=True, closing=False):
    transport, loop = FakeTransport(closing), FakeLoop()
    return CoalescingTransport(transport, loop, lambda: coalescing), transport, loop


# ---- constants ---------------------------------------------------------------------------------------------------

def test_the_constants():
    assert BOOT_PREFIX == "/boot/"
    assert LINGER_RESET == struct.pack("ii", 1, 0) and len(LINGER_RESET) == 8
    assert COALESCE_LIMIT == 64 * 1024
    assert sorted(grub_close.__all__) == ["COALESCE_LIMIT", "CoalescingTransport", "ResetBootOnPeerClose",
                                          "is_boot_cycle", "is_finished_boot_cycle"]


# ---- the two predicates ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cycle, expected", [
    (None, False),
    (Cycle("/boot/step", complete=True), True),
    (Cycle("/boot/", complete=True), True),
    (Cycle("/boot/step", complete=False), False),
    (Cycle("/boot", complete=True), False),
    (Cycle("/bootx/step", complete=True), False),
    (Cycle("/api/v1/agent/hello", complete=True), False),
    (Cycle("/x/boot/step", complete=True), False),
    (Cycle("", complete=True), False),
    (Cycle(None, complete=True), False),
    (Cycle(scope=None, complete=True), False),
    (object(), False),
])
def test_a_finished_boot_cycle_is_a_complete_answer_to_a_path_under_boot(cycle, expected):
    assert is_finished_boot_cycle(cycle) is expected


def test_a_cycle_that_does_not_say_whether_it_is_complete_is_not_finished():
    class NoFlag:
        def __init__(self):
            self.scope = {"path": "/boot/step"}
    assert is_finished_boot_cycle(NoFlag()) is False


@pytest.mark.parametrize("cycle, expected", [
    (None, False),
    (Cycle("/boot/step", complete=True), True),
    (Cycle("/boot/step", complete=False), True),
    (Cycle("/boot/", complete=False), True),
    (Cycle("/boot", complete=False), False),
    (Cycle("/api/x", complete=False), False),
    (Cycle("/x/boot/y", complete=False), False),
    (Cycle(None, complete=False), False),
    (Cycle(scope=None, complete=False), False),
    (object(), False),
])
def test_a_boot_cycle_is_a_path_under_boot_whether_or_not_it_has_finished(cycle, expected):
    assert is_boot_cycle(cycle) is expected


# ---- CoalescingTransport -------------------------------------------------------------------------------------------

def test_any_other_attribute_comes_from_the_transport():
    wrapped, _transport, _ = wrap()
    assert wrapped.marker == "from the transport"
    assert wrapped.get_extra_info("socket") is None
    with pytest.raises(AttributeError):
        wrapped.__getattr__("no_such_attribute")


@pytest.mark.parametrize("empty", [b"", None, bytearray()])
def test_an_empty_write_does_nothing_at_all(empty):
    wrapped, transport, loop = wrap()
    wrapped.write(empty)
    assert transport.events == [] and loop.scheduled == [] and wrapped._pending == [] and wrapped._size == 0


def test_small_writes_wait_for_the_end_of_the_loop_turn_and_leave_as_one_in_order():
    wrapped, transport, loop = wrap()
    wrapped.write(b"HTTP/1.1 200 OK\r\n\r\n")
    wrapped.write(b"body")
    wrapped.write(b"!")
    assert transport.events == [] and len(loop.scheduled) == 1
    loop.run()
    assert transport.events == [("write", b"HTTP/1.1 200 OK\r\n\r\nbody!")]
    assert wrapped._pending == [] and wrapped._size == 0 and wrapped._scheduled is False


def test_after_it_left_the_next_write_is_scheduled_again():
    wrapped, transport, loop = wrap()
    wrapped.write(b"a")
    loop.run()
    wrapped.write(b"b")
    assert len(loop.scheduled) == 1
    loop.run()
    assert transport.events == [("write", b"a"), ("write", b"b")]


def test_only_one_flush_is_scheduled_however_many_writes_come():
    wrapped, _transport, loop = wrap()
    for _ in range(5):
        wrapped.write(b"x")
    assert len(loop.scheduled) == 1 and wrapped._scheduled is True
    assert wrapped._size == 5


def test_a_write_when_not_coalescing_flushes_what_was_held_and_then_goes_out_directly_in_order():
    state = {"on": True}
    transport, loop = FakeTransport(), FakeLoop()
    wrapped = CoalescingTransport(transport, loop, lambda: state["on"])
    wrapped.write(b"held")
    state["on"] = False
    wrapped.write(b"direct")
    assert transport.events == [("write", b"held"), ("write", b"direct")]
    assert wrapped._pending == [] and wrapped._size == 0


def test_the_switch_is_read_at_every_write_and_nothing_is_scheduled_when_it_is_off():
    wrapped, transport, loop = wrap(coalescing=False)
    wrapped.write(b"a")
    wrapped.write(b"b")
    assert transport.events == [("write", b"a"), ("write", b"b")] and loop.scheduled == []


def test_a_write_that_would_pass_the_limit_flushes_first_and_goes_out_by_itself():
    wrapped, transport, _loop = wrap()
    wrapped.write(b"x" * 10)
    wrapped.write(b"y" * COALESCE_LIMIT)
    assert transport.events == [("write", b"x" * 10), ("write", b"y" * COALESCE_LIMIT)]
    assert wrapped._size == 0 and wrapped._pending == []


def test_exactly_the_limit_is_still_held_and_one_byte_more_is_not():
    wrapped, transport, _loop = wrap()
    wrapped.write(b"z" * COALESCE_LIMIT)
    assert transport.events == [] and wrapped._size == COALESCE_LIMIT
    wrapped.write(b"q")
    assert transport.events == [("write", b"z" * COALESCE_LIMIT), ("write", b"q")]


def test_the_size_counts_what_is_already_held():
    wrapped, transport, _loop = wrap()
    wrapped.write(b"a" * (COALESCE_LIMIT - 1))
    wrapped.write(b"b")
    assert transport.events == [] and wrapped._size == COALESCE_LIMIT
    wrapped.write(b"c")
    assert transport.events == [("write", b"a" * (COALESCE_LIMIT - 1) + b"b"), ("write", b"c")]


@pytest.mark.parametrize("make", [bytearray, memoryview])
def test_what_is_held_is_a_copy_of_the_bytes_given(make):
    wrapped, transport, loop = wrap()
    source = bytearray(b"abc")
    wrapped.write(make(source))
    source[:] = b"XYZ"
    loop.run()
    assert transport.events == [("write", b"abc")]


def test_flushing_with_nothing_held_writes_nothing():
    wrapped, transport, _loop = wrap()
    wrapped.flush()
    assert transport.events == []


def test_what_is_held_is_dropped_when_the_transport_is_already_closing_and_the_count_restarts():
    wrapped, transport, _loop = wrap(closing=True)
    wrapped.write(b"lost")
    wrapped.flush()
    assert transport.events == [] and wrapped._pending == [] and wrapped._size == 0
    transport.closing = False
    wrapped.write(b"kept")
    wrapped.flush()
    assert transport.events == [("write", b"kept")]


def test_close_flushes_first_and_then_closes():
    wrapped, transport, _loop = wrap()
    wrapped.write(b"last words")
    wrapped.close()
    assert transport.events == [("write", b"last words"), ("close",)]


def test_abort_drops_what_is_held_and_aborts_without_writing():
    wrapped, transport, loop = wrap()
    wrapped.write(b"never sent")
    wrapped.abort()
    assert transport.events == [("abort",)] and wrapped._pending == [] and wrapped._size == 0
    loop.run()
    assert transport.events == [("abort",)]


# ---- ResetBootOnPeerClose ------------------------------------------------------------------------------------------------

class FakeSocket:
    def __init__(self, error=None):
        self.calls, self.error = [], error

    def setsockopt(self, *args):
        self.calls.append(args)
        if self.error is not None:
            raise self.error


@pytest.fixture()
def protocol(monkeypatch):
    def base_connection_made(self, transport):
        self.loop, self.cycle, self.base_got = FakeLoop(), None, transport

    monkeypatch.setattr(H11Protocol, "connection_made", base_connection_made)
    made = ResetBootOnPeerClose.__new__(ResetBootOnPeerClose)
    transport = FakeTransport()
    made.connection_made(transport)
    return made, transport


def test_it_is_uvicorns_h11_protocol():
    assert issubclass(ResetBootOnPeerClose, H11Protocol)


def test_the_transport_is_wrapped_in_a_coalescing_one_that_asks_whether_the_current_cycle_is_a_boot_one(protocol):
    made, transport = protocol
    assert made.base_got is transport
    assert isinstance(made.transport, CoalescingTransport)
    assert made.transport._transport is transport and made.transport._loop is made.loop
    assert made.transport._coalescing() is False                    # no request yet
    made.cycle = Cycle("/boot/step", complete=False)
    assert made.transport._coalescing() is True                     # read at each write, not once
    made.cycle = Cycle("/api/x", complete=False)
    assert made.transport._coalescing() is False


def test_a_peer_that_closes_after_a_finished_boot_answer_gets_a_reset(protocol):
    made, transport = protocol
    sock = FakeSocket()
    transport.socket = sock
    made.cycle = Cycle("/boot/step", complete=True)
    assert made.eof_received() is None
    assert sock.calls == [(socket.SOL_SOCKET, socket.SO_LINGER, LINGER_RESET)]


@pytest.mark.parametrize("cycle", [Cycle("/boot/step", complete=False), Cycle("/api/x", complete=True), None])
def test_any_other_close_is_left_alone(protocol, cycle):
    made, transport = protocol
    sock = FakeSocket()
    transport.socket = sock
    made.cycle = cycle
    assert made.eof_received() is None
    assert sock.calls == []


@pytest.mark.parametrize("error", [OSError("gone"), AttributeError("no socket")])
def test_when_the_option_cannot_be_set_the_close_goes_on_as_a_plain_fin_and_the_log_says_so(protocol, caplog, error):
    made, transport = protocol
    transport.socket = FakeSocket(error=error)
    made.cycle = Cycle("/boot/step", complete=True)
    with caplog.at_level(logging.WARNING, logger="imagesrv.boot"):
        assert made.eof_received() is None
    record, = caplog.records
    assert record.getMessage() == "could not set SO_LINGER on a closing /boot connection"
    assert record.exc_info and record.exc_info[0] is type(error) and record.levelno == logging.WARNING


def test_a_connection_with_no_socket_at_all_is_the_same_plain_close(protocol, caplog):
    made, transport = protocol
    transport.socket = None
    made.cycle = Cycle("/boot/step", complete=True)
    with caplog.at_level(logging.WARNING, logger="imagesrv.boot"):
        assert made.eof_received() is None
    assert "could not set SO_LINGER" in caplog.text


def test_a_failure_that_is_neither_os_nor_attribute_error_is_not_swallowed(protocol):
    made, transport = protocol
    transport.socket = FakeSocket(error=RuntimeError("boom"))
    made.cycle = Cycle("/boot/step", complete=True)
    with pytest.raises(RuntimeError, match="boom"):
        made.eof_received()
