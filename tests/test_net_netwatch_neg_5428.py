"""#5428 -- negative control for `server/net/netwatch.py`.

The server listens to the distribution network with an AF_PACKET socket and a kernel filter, counts what is not ours,
and records the result as the N8 sense (#3064).  `test_l2sense_3064.py` runs the filter program, a slice, a flood and a
failing opener.  A mutation run showed what was still free: the constants, the exact packing of the filter, the socket
options and their order and cleanup, the arithmetic of a slice (timeouts, the sample cap, the wait), the combined JSON,
the three states of `senses()`, and what the loop logs and records when a slice fails.  Everything here runs on fakes:
no socket is opened and nothing is recorded in a real database.
"""

from __future__ import annotations

import ctypes
import logging
import socket
import struct
import time
from types import SimpleNamespace

import pytest

from server.brain import l2sense
from server.net import dhcp_host, netwatch
from server.net.netwatch import Slice, Watch, combine, program, read_mac

MAC = bytes.fromhex("aabbccddeeff")


def eth(dst: str, src: str, ethertype: int, payload: bytes = b"") -> bytes:
    return bytes.fromhex(dst.replace(":", "")) + bytes.fromhex(src.replace(":", "")) + struct.pack("!H", ethertype) + payload


def ipv4_udp(dst_ip: str, sport: int = 1000, dport: int = 2000) -> bytes:
    header = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 28, 0, 0, 1, 17, 0, socket.inet_aton("10.0.0.9"), socket.inet_aton(dst_ip))
    return header + struct.pack("!HHHH", sport, dport, 8, 0)


SRC = "00:11:22:33:44:55"
ARP = eth("ff:ff:ff:ff:ff:ff", SRC, 0x0806, b"\0" * 28)
OTHER = eth("00:00:00:00:00:01", SRC, 0x1234, b"\0" * 28)


def mcast(group: str, src: str = SRC) -> bytes:
    return eth("01:00:5e:00:00:01", src, 0x0800, ipv4_udp(group))


# ---- constants and the filter ------------------------------------------------------------------------------------------

def test_the_constants():
    assert (netwatch.SLICE_SECONDS, netwatch.KEEP, netwatch.MAX_SAMPLE) == (60.0, 10, 4000)
    assert (netwatch.RETRY_SECONDS, netwatch.GATE_RECHECK) == (10.0, 30.0)
    assert (netwatch.MAX_MACS, netwatch.TOP_MACS, netwatch.TOP_GROUPS) == (16, 4, 8)
    assert (netwatch.RCVBUF, netwatch.SNAP) == (131072, 256)


def test_the_filter_is_exactly_these_eleven_instructions_for_this_card():
    d03, d45 = 0xAABBCCDD, 0xEEFF
    assert program(MAC) == [
        (0x20, 0, 0, 0), (0x15, 0, 3, d03), (0x28, 0, 0, 4), (0x15, 5, 0, d45), (0x05, 0, 0, 0),
        (0x20, 0, 0, 6), (0x15, 0, 3, d03), (0x28, 0, 0, 10), (0x15, 0, 1, d45), (0x06, 0, 0, 0),
        (0x06, 0, 0, netwatch.SNAP),
    ]


def test_the_filter_follows_the_card_it_is_given():
    other = program(bytes.fromhex("010203040506"))
    assert other[1][3] == 0x01020304 and other[6][3] == 0x01020304
    assert other[3][3] == 0x0506 and other[8][3] == 0x0506


# ---- read_mac ------------------------------------------------------------------------------------------------------------

def test_the_mac_is_read_from_the_card_s_address_file(tmp_path):
    (tmp_path / "eth7").mkdir()
    (tmp_path / "eth7" / "address").write_text("AA:bb:CC:dd:EE:0f \n")
    assert read_mac("eth7", tmp_path) == bytes.fromhex("aabbccddee0f")
    assert read_mac("eth7", str(tmp_path)) == bytes.fromhex("aabbccddee0f")


def test_a_card_that_does_not_exist_is_an_oserror(tmp_path):
    with pytest.raises(OSError):
        read_mac("nope", tmp_path)


@pytest.mark.parametrize("text", ["aa:bb:cc:dd:ee", "AA:BB:CC:DD:EE:FF:00", ""])
def test_an_address_that_is_not_six_bytes_is_a_valueerror_that_names_the_card_and_the_text(tmp_path, text):
    (tmp_path / "ib0").mkdir()
    (tmp_path / "ib0" / "address").write_text(text + "\n")
    with pytest.raises(ValueError) as caught:
        read_mac("ib0", tmp_path)
    assert str(caught.value) == f"כתובת הכרטיס ib0 אינה MAC: {text!r}"


def test_an_address_that_is_not_hex_is_a_valueerror(tmp_path):
    (tmp_path / "eth0").mkdir()
    (tmp_path / "eth0" / "address").write_text("zz:zz:zz:zz:zz:zz\n")
    with pytest.raises(ValueError):
        read_mac("eth0", tmp_path)


# ---- open_tap ------------------------------------------------------------------------------------------------------------

class FakeSock:
    def __init__(self, fail_on=None, error=None):
        self.calls, self.closed, self.fail_on, self.error = [], 0, fail_on, error

    def _do(self, name, *args):
        self.calls.append((name, *args))
        if self.fail_on == name:
            raise self.error

    def setsockopt(self, *args):
        self._do("setsockopt", *args)

    def bind(self, address):
        self._do("bind", address)

    def close(self):
        self.closed += 1


@pytest.fixture()
def tap_world(monkeypatch):
    world = SimpleNamespace(created=[], buffers=[], sock=None)

    def make(*args):
        world.created.append(args)
        return world.sock

    def create_string_buffer(data):
        world.buffers.append(data)
        return ctypes.create_string_buffer(data)

    fake_socket = SimpleNamespace(socket=make, SOCK_RAW=socket.SOCK_RAW, SOL_SOCKET=socket.SOL_SOCKET,
                                  SO_RCVBUF=socket.SO_RCVBUF, timeout=socket.timeout)
    monkeypatch.setattr(netwatch, "socket", fake_socket)
    monkeypatch.setattr(netwatch, "ctypes", SimpleNamespace(create_string_buffer=create_string_buffer,
                                                            addressof=lambda buf: 0x1234))
    return world


def test_the_tap_is_a_raw_packet_socket_with_no_protocol_until_the_filter_and_the_card_are_set(tap_world):
    tap_world.sock = FakeSock()
    assert netwatch.open_tap("eth9", MAC) is tap_world.sock
    assert tap_world.created == [(dhcp_host.AF_PACKET, socket.SOCK_RAW, 0)]


def test_the_options_come_in_order_the_filter_then_the_buffer_then_the_bind(tap_world):
    tap_world.sock = FakeSock()
    netwatch.open_tap("eth9", MAC)
    ops = program(MAC)
    expected_filter = b"".join(struct.pack("HBBI", *op) for op in ops)
    assert tap_world.buffers == [expected_filter] and len(expected_filter) == 8 * 11
    assert tap_world.sock.calls == [
        ("setsockopt", socket.SOL_SOCKET, dhcp_host.SO_ATTACH_FILTER, struct.pack("HP", 11, 0x1234)),
        ("setsockopt", socket.SOL_SOCKET, socket.SO_RCVBUF, 131072),
        ("bind", ("eth9", dhcp_host.ETH_P_ALL)),
    ]
    assert tap_world.sock.closed == 0


@pytest.mark.parametrize("step", ["setsockopt", "bind"])
@pytest.mark.parametrize("error", [OSError("no such device"), KeyboardInterrupt()])
def test_a_failure_in_any_step_closes_the_socket_and_lets_the_error_through(tap_world, step, error):
    tap_world.sock = FakeSock(fail_on=step, error=error)
    with pytest.raises(type(error)):
        netwatch.open_tap("eth9", MAC)
    assert tap_world.sock.closed == 1


def test_a_failure_in_the_second_option_also_closes_the_socket(tap_world):
    class SecondFails(FakeSock):
        def setsockopt(self, *args):
            super().setsockopt(*args)
            if len([c for c in self.calls if c[0] == "setsockopt"]) == 2:
                raise OSError("buffer")
    tap_world.sock = SecondFails()
    with pytest.raises(OSError, match="buffer"):
        netwatch.open_tap("eth9", MAC)
    assert tap_world.sock.closed == 1 and not [c for c in tap_world.sock.calls if c[0] == "bind"]


# ---- Slice ---------------------------------------------------------------------------------------------------------------

def test_a_new_slice_is_empty_and_has_not_read_the_counter():
    sl = Slice(12.5)
    assert sl.seconds == 12.5 and sl.passed is None and sl.drops is None and sl.sampled == 0
    assert sl.classes == dict.fromkeys(netwatch.l2frames.CLASSES, 0) and sl.macs_more == 0
    assert not sl.groups and not sl.macs
    assert Slice(1).classes is not Slice(1).classes


def test_adding_a_frame_counts_its_class_its_group_and_its_source():
    sl = Slice(60.0)
    sl.add(ARP)
    sl.add(mcast("239.84.82.1", src="00:aa:00:00:00:01"))
    sl.add(mcast("239.84.82.1", src="00:aa:00:00:00:01"))
    sl.add(mcast("239.84.82.2", src="00:aa:00:00:00:02"))
    assert sl.sampled == 4
    assert sl.classes["arp"] == 1 and sl.classes["mcast_ip"] == 3 and sum(sl.classes.values()) == 4
    assert dict(sl.groups) == {"239.84.82.1": 2, "239.84.82.2": 1}
    assert dict(sl.macs) == {SRC: 1, "00:aa:00:00:00:01": 2, "00:aa:00:00:00:02": 1}
    assert sl.macs_more == 0


def test_a_frame_too_short_to_have_a_source_is_counted_but_has_none():
    sl = Slice(60.0)
    sl.add(b"\x01\x02\x03")
    assert sl.sampled == 1 and sl.classes["other"] == 1 and not sl.macs and sl.macs_more == 0


def test_only_sixteen_sources_are_kept_the_rest_are_counted_as_more_but_a_kept_one_still_counts():
    sl = Slice(60.0)
    for i in range(16):
        sl.add(eth("ff:ff:ff:ff:ff:ff", f"00:00:00:00:00:{i:02x}", 0x0806, b"\0" * 28))
    assert len(sl.macs) == 16 and sl.macs_more == 0
    sl.add(eth("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:ff", 0x0806, b"\0" * 28))
    sl.add(eth("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:fe", 0x0806, b"\0" * 28))
    assert len(sl.macs) == 16 and sl.macs_more == 2 and "00:00:00:00:00:ff" not in sl.macs
    sl.add(eth("ff:ff:ff:ff:ff:ff", "00:00:00:00:00:03", 0x0806, b"\0" * 28))
    assert sl.macs["00:00:00:00:00:03"] == 2 and sl.macs_more == 2 and len(sl.macs) == 16
    assert sl.sampled == 19


# ---- combine -------------------------------------------------------------------------------------------------------------

def done(passed, drops, seconds=60.0, frames=()):
    sl = Slice(seconds)
    for f in frames:
        sl.add(f)
    sl.passed, sl.drops = passed, drops
    return sl


def test_nothing_finished_is_none():
    assert combine([]) is None


def test_the_slices_are_summed_in_the_json_of_netwatch_c():
    one = done(10, 2, 60.0, [ARP, mcast("239.1.1.1"), mcast("239.1.1.1")])
    two = done(5, 1, 59.7, [ARP, OTHER])
    out = combine([one, two])
    assert set(out) == {"v", "window_s", "promisc", "passed", "kernel_drops", "sampled", "classes", "groups", "macs"}
    assert out["v"] == 1 and out["promisc"] is False
    assert out["window_s"] == 119 and isinstance(out["window_s"], int)
    assert out["passed"] == 15 and out["kernel_drops"] == 3 and out["sampled"] == 5
    assert out["classes"] == {**dict.fromkeys(netwatch.l2frames.CLASSES, 0), "arp": 2, "mcast_ip": 2, "other": 1}
    assert out["groups"] == [{"group": "239.1.1.1", "n": 2}]
    assert out["macs"] == [{"mac": SRC, "n": 5}]


def test_the_sources_and_groups_are_the_busiest_four_and_eight_in_order():
    frames = []
    for i in range(1, 7):
        frames += [mcast(f"239.0.0.{i}", src=f"00:00:00:00:00:{i:02x}")] * i
    for i in range(7, 11):
        frames.append(mcast(f"239.0.0.{i}", src=f"00:00:00:00:00:{i:02x}"))
    out = combine([done(1, 0, frames=frames)])
    assert [g["n"] for g in out["groups"]] == [6, 5, 4, 3, 2, 1, 1, 1]
    assert [g["group"] for g in out["groups"]][:5] == [f"239.0.0.{i}" for i in (6, 5, 4, 3, 2)]
    assert [m["n"] for m in out["macs"]] == [6, 5, 4, 3]
    assert [m["mac"] for m in out["macs"]] == [f"00:00:00:00:00:{i:02x}" for i in (6, 5, 4, 3)]


def test_one_unread_counter_makes_both_sums_unread_and_the_rest_is_still_summed():
    out = combine([done(10, 2), done(None, None), done(7, 1)])
    assert out["passed"] is None and out["kernel_drops"] is None
    assert out["window_s"] == 180


def test_combining_does_not_change_the_slices():
    one = done(10, 2, frames=[ARP])
    combine([one, one])
    assert one.classes["arp"] == 1 and one.sampled == 1 and one.passed == 10


# ---- Watch: construction -------------------------------------------------------------------------------------------------

def test_the_defaults_of_a_watch(monkeypatch):
    watch = Watch("conn", "eth3")
    assert watch.conn == "conn" and watch.interface == "eth3" and watch.querier is None
    assert watch.gate() is None and watch.engine_group() is None
    assert watch.opener is netwatch.open_tap and watch.clock is time.monotonic
    assert watch.slices.maxlen == netwatch.KEEP and not watch.slices
    assert watch.refused is None and watch.error is None and watch._tap is None
    monkeypatch.setattr(netwatch, "read_mac", lambda interface: b"mac-of-" + interface.encode())
    assert watch.mac() == b"mac-of-eth3"


def test_a_given_mac_gate_group_and_querier_are_used():
    querier = object()
    watch = Watch("c", "e", gate=lambda: "no", querier=querier, engine_group=lambda: "g", mac=lambda: MAC)
    assert watch.gate() == "no" and watch.querier is querier and watch.engine_group() == "g" and watch.mac() == MAC


# ---- Watch.step ----------------------------------------------------------------------------------------------------------

class Stop:
    """threading.Event stand-in: `wait` records the timeout and moves the clock."""

    def __init__(self, clock=None, set_after_waits=None):
        self.flag, self.waits, self.clock, self.limit = False, [], clock, set_after_waits

    def is_set(self):
        return self.flag

    def set(self):
        self.flag = True

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if self.clock is not None and timeout:
            self.clock.now += timeout
        if self.limit is not None and len(self.waits) >= self.limit:
            self.flag = True
        return self.flag


class Runaway(BaseException):
    """Not an Exception, so `run_forever` does not swallow it: a mutated loop fails fast instead of hanging."""


def guarded(fn, limit=4):
    calls = []

    def step(stop):
        calls.append(1)
        if len(calls) > limit:
            raise Runaway("the loop did not stop")
        return fn(stop)
    return step


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Tap:
    """`script` items: bytes = a frame (after advancing the clock by `tick`), an exception instance = raised."""

    def __init__(self, clock, script, tick=0.0, stats=(0, 0)):
        self.clock, self.script, self.tick, self.stats = clock, list(script), tick, stats
        self.timeouts, self.recv_sizes, self.stat_calls, self.closed = [], [], [], 0

    def settimeout(self, value):
        self.timeouts.append(value)

    def recv(self, size):
        self.recv_sizes.append(size)
        if len(self.recv_sizes) > 20000:
            raise AssertionError("the read loop did not stop")
        if not self.script:
            raise TimeoutError()
        item = self.script.pop(0)
        self.clock.now += self.tick
        if isinstance(item, BaseException):
            raise item
        return item

    def getsockopt(self, *args):
        self.stat_calls.append(args)
        if isinstance(self.stats, BaseException):
            raise self.stats
        if isinstance(self.stats, bytes):
            return self.stats
        return struct.pack("II", *self.stats)

    def close(self):
        self.closed += 1


@pytest.fixture()
def recorded(monkeypatch):
    calls = []
    monkeypatch.setattr(l2sense, "record", lambda conn, sense, entity: calls.append((conn, sense, entity)))
    return calls


def make(script=(), tick=0.0, stats=(0, 0), **kwargs):
    clock = Clock()
    tap = Tap(clock, script, tick, stats)
    opened = []

    def opener(interface, mac):
        opened.append((interface, mac))
        return tap

    kwargs.setdefault("mac", lambda: MAC)
    watch = Watch("conn", "eth-deploy", opener=opener, clock=clock, **kwargs)
    return watch, tap, clock, opened, Stop(clock)


def test_a_slice_opens_the_tap_for_the_card_reads_until_the_timeout_and_records(recorded):
    watch, tap, _clock, opened, stop = make([ARP, ARP, OTHER], stats=(3, 1))
    watch.step(stop)
    assert opened == [("eth-deploy", MAC)] and watch._tap is tap
    assert tap.recv_sizes == [65535] * 4                       # three frames and the timeout that ended the slice
    (sl,) = watch.slices
    assert sl.sampled == 3 and sl.classes["arp"] == 2 and sl.classes["other"] == 1
    assert sl.passed == 3 and sl.drops == 1
    assert tap.stat_calls == [(dhcp_host.SOL_PACKET, dhcp_host.PACKET_STATISTICS, 8)]
    assert watch.error is None and watch.refused is None
    assert len(recorded) == 1 and recorded[0][0] == "conn" and recorded[0][2] == ("network", "eth-deploy")
    assert recorded[0][1] == l2sense.n8(combine(list(watch.slices)), engine_group=None, who="השרת")   # with this slice in it


def test_the_read_timeout_is_what_is_left_of_the_slice_and_never_below_a_millisecond(recorded):
    watch, tap, clock, _, stop = make([ARP, ARP], tick=0.0)
    clock.now = 100.0
    tap.tick = 59.9995                                          # the first frame arrives 0.0005 s before the end
    watch.step(stop)
    assert tap.timeouts[0] == 60.0 and tap.timeouts[1] == 0.001


def test_the_remaining_time_is_counted_from_the_start_of_this_slice(recorded):
    watch, tap, clock, _, stop = make([ARP], tick=10.0)
    clock.now = 500.0
    watch.step(stop)
    assert tap.timeouts == [60.0, 50.0]
    assert watch.slices[0].seconds == pytest.approx(60.0)          # measured from this slice's start, not from zero


def test_a_timeout_of_either_kind_ends_the_read_and_the_rest_of_the_slice_is_waited_out(recorded):
    for error in (TimeoutError(), TimeoutError()):
        watch, tap, _clock, _, stop = make([ARP, error, ARP], tick=1.0)
        watch.step(stop)
        (sl,) = watch.slices
        assert sl.sampled == 1 and len(tap.script) == 1
        assert stop.waits == [pytest.approx(58.0)]
        assert sl.seconds == pytest.approx(60.0)


def test_other_errors_while_reading_are_not_swallowed(recorded):
    watch, _tap, *_ = make([OSError("link down")])
    with pytest.raises(OSError, match="link down"):
        watch.step(Stop())
    assert not watch.slices


def test_a_flood_is_read_only_up_to_the_cap_then_the_slice_waits_for_the_kernel_to_count(recorded):
    watch, tap, _clock, _, stop = make([ARP] * (netwatch.MAX_SAMPLE + 10), tick=0.001)
    watch.step(stop)
    (sl,) = watch.slices
    assert sl.sampled == netwatch.MAX_SAMPLE and len(tap.script) == 10
    assert tap.recv_sizes == [65535] * netwatch.MAX_SAMPLE
    assert len(stop.waits) == 1 and stop.waits[0] == pytest.approx(60.0 - netwatch.MAX_SAMPLE * 0.001)
    assert sl.seconds == pytest.approx(60.0)


def test_a_slice_whose_time_is_over_stops_reading_even_with_frames_waiting(recorded):
    watch, tap, _clock, _, stop = make([ARP] * 50, tick=30.0)
    watch.step(stop)
    (sl,) = watch.slices
    assert sl.sampled == 2 and len(tap.script) == 48
    assert stop.waits == [0.0]


def test_a_slice_that_overran_waits_for_nothing_not_for_a_negative_time_and_reports_how_long_it_really_took(recorded):
    watch, _tap, _clock, _, stop = make([ARP] * 50, tick=40.0)       # the second frame arrives 20 s after the end
    watch.step(stop)
    (sl,) = watch.slices
    assert sl.sampled == 2 and stop.waits == [0.0]
    assert sl.seconds == pytest.approx(80.0)


def test_a_stop_that_is_already_set_reads_nothing_and_does_not_wait_but_still_closes_the_slice(recorded):
    watch, tap, _clock, _, stop = make([ARP, ARP])
    stop.set()
    watch.step(stop)
    (sl,) = watch.slices
    assert tap.recv_sizes == [] and stop.waits == [] and sl.sampled == 0 and sl.passed == 0 and len(recorded) == 1


def test_a_stop_set_while_reading_ends_the_reading_without_waiting(recorded):
    watch, tap, _clock, _, stop = make([ARP, ARP, ARP])
    original = tap.recv

    def recv_then_stop(size):
        frame = original(size)
        stop.set()
        return frame
    tap.recv = recv_then_stop
    watch.step(stop)
    assert watch.slices[0].sampled == 1 and stop.waits == []


def test_the_tap_is_opened_once_and_kept_for_the_next_slice(recorded):
    watch, tap, _clock, opened, stop = make([ARP])
    watch.step(stop)
    tap.script.append(ARP)
    watch.step(stop)
    assert len(opened) == 1 and [s.sampled for s in watch.slices] == [1, 1]


def test_a_successful_slice_clears_an_old_error_and_the_refusal(recorded):
    watch, _tap, _clock, _, stop = make([ARP])
    watch.error, watch.refused = "old", "old reason"
    watch.step(stop)
    assert watch.error is None and watch.refused is None


@pytest.mark.parametrize("reason", ["not a distribution card", ""])
def test_a_refused_gate_closes_the_tap_clears_the_error_waits_and_listens_to_nothing(recorded, reason):
    watch, tap, _clock, opened, stop = make([ARP], gate=lambda: reason)
    watch._tap = tap
    watch.error = "old"
    watch.step(stop)
    assert watch.refused == reason and watch.error is None
    assert tap.closed == 1 and watch._tap is None and opened == []
    assert stop.waits == [30.0] and not watch.slices and tap.recv_sizes == []


def test_the_gate_is_asked_at_every_slice(recorded):
    answers = ["no", None]
    watch, _tap, _clock, opened, stop = make([ARP], gate=lambda: answers.pop(0))
    watch.step(stop)
    assert watch.refused == "no" and opened == []
    watch.step(stop)
    assert watch.refused is None and len(opened) == 1 and len(watch.slices) == 1


@pytest.mark.parametrize("stats, expected", [
    (OSError("no stats"), (None, None)),
    (b"\0\0\0", (None, None)),
    (b"", (None, None)),
    ((7, 9), (7, 9)),
    ((0, 0), (0, 0)),
])
def test_the_kernel_counters_are_packets_then_drops_and_a_failure_to_read_is_none_not_zero(stats, expected):
    watch, tap, *_ = make(stats=stats)
    assert watch._read_stats(tap) == expected


def test_a_failure_that_is_not_about_reading_the_counter_is_not_hidden():
    watch, tap, *_ = make(stats=RuntimeError("bug"))
    with pytest.raises(RuntimeError):
        watch._read_stats(tap)


# ---- Watch.close and run_forever -----------------------------------------------------------------------------------------

def test_close_closes_the_tap_once_and_forgets_it():
    watch, tap, *_ = make()
    watch._tap = tap
    watch.close()
    watch.close()
    assert tap.closed == 1 and watch._tap is None


def test_a_failed_slice_closes_the_tap_remembers_the_error_records_it_and_waits_before_trying_again(recorded, caplog):
    watch, tap, _clock, _, _ = make()
    watch._tap = tap
    stop = Stop(set_after_waits=1)

    def boom(_stop):
        raise PermissionError("Operation not permitted")
    watch.step = guarded(boom)
    with caplog.at_level(logging.WARNING, logger="imagesrv.netwatch"):
        watch.run_forever(stop)
    assert tap.closed == 1 and watch._tap is None
    assert watch.error == "Operation not permitted"
    assert stop.waits == [10.0]
    assert [r.getMessage() for r in caplog.records] == ["netwatch on eth-deploy: Operation not permitted"]
    assert [(r.name, r.levelno) for r in caplog.records] == [("imagesrv.netwatch", logging.WARNING)]
    assert len(recorded) == 1 and recorded[0][1].state == l2sense.NOT_CHECKED
    assert "Operation not permitted" in recorded[0][1].why


def test_the_same_error_again_is_not_logged_again_but_a_new_one_is(recorded, caplog):
    watch, *_ = make()
    stop = Stop(set_after_waits=4)
    errors = [OSError("a"), OSError("a"), OSError("b"), OSError("b")]

    def boom(_stop):
        raise errors.pop(0)
    watch.step = guarded(boom, limit=6)
    with caplog.at_level(logging.WARNING, logger="imagesrv.netwatch"):
        watch.run_forever(stop)
    assert [r.getMessage() for r in caplog.records] == ["netwatch on eth-deploy: a", "netwatch on eth-deploy: b"]
    assert stop.waits == [10.0] * 4 and len(recorded) == 4


def test_an_error_with_no_text_is_remembered_by_its_type(recorded):
    watch, *_ = make()

    def boom(_stop):
        raise TimeoutError()
    watch.step = guarded(boom)
    watch.run_forever(Stop(set_after_waits=1))
    assert watch.error == "TimeoutError"


def test_any_failure_of_a_slice_not_only_an_oserror_is_remembered_and_retried(recorded):
    watch, *_ = make()

    def boom(_stop):
        raise ValueError("bad address")
    watch.step = guarded(boom)
    watch.run_forever(Stop(set_after_waits=1))
    assert watch.error == "bad address"


def test_the_tap_is_already_closed_and_the_error_already_recorded_while_waiting_to_retry(recorded):
    watch, tap, *_ = make()
    watch._tap = tap
    seen = []

    class Watching(Stop):
        def wait(self, timeout=None):
            seen.append((watch._tap, tap.closed, watch.error, len(recorded)))
            return super().wait(timeout)

    def boom(_stop):
        raise OSError("link down")
    watch.step = guarded(boom)
    watch.run_forever(Watching(set_after_waits=1))
    assert seen == [(None, 1, "link down", 1)]


def test_an_error_that_is_not_an_exception_ends_the_thread_instead_of_being_swallowed(recorded):
    watch, *_ = make()

    calls = []

    def boom(stop):
        calls.append(1)
        if len(calls) > 1:                                  # only reached when the first one was swallowed
            stop.set()
            return
        raise KeyboardInterrupt()
    watch.step = boom
    with pytest.raises(KeyboardInterrupt):
        watch.run_forever(Stop())


def test_the_loop_runs_slices_until_stop_and_closes_the_tap_at_the_end(recorded):
    watch, tap, clock, _, _ = make([ARP, ARP])
    stop = Stop(clock)
    steps = []

    def step(s):
        steps.append(1)
        watch._tap = tap
        if len(steps) == 3:
            s.set()
    watch.step = guarded(step)
    watch.run_forever(stop)
    assert len(steps) == 3 and tap.closed == 1 and watch._tap is None


def test_a_stop_that_is_already_set_runs_no_slice_but_still_closes(recorded):
    watch, tap, *_ = make()
    watch._tap = tap
    watch.step = lambda s: pytest.fail("a slice ran after stop")
    stop = Stop()
    stop.set()
    watch.run_forever(stop)
    assert tap.closed == 1


def test_without_a_stop_the_loop_makes_its_own_event(recorded, monkeypatch):
    made = []

    def event():
        stop = Stop()
        made.append(stop)
        return stop
    monkeypatch.setattr(netwatch, "threading", SimpleNamespace(Event=event))
    watch, *_ = make()
    watch.step = guarded(lambda s: s.set())
    watch.run_forever()
    assert len(made) == 1 and made[0].flag


def test_the_loop_uses_the_stop_it_is_given_and_makes_no_event(recorded, monkeypatch):
    monkeypatch.setattr(netwatch, "threading", SimpleNamespace(Event=lambda: pytest.fail("a second event was made")))
    watch, *_ = make()
    mine = Stop()
    seen = []
    watch.step = guarded(lambda s: (seen.append(s), s.set()))
    watch.run_forever(mine)
    assert seen == [mine]


# ---- senses and record ---------------------------------------------------------------------------------------------------

class FakeQuerier:
    def __init__(self):
        self.asked = 0

    def sense(self):
        self.asked += 1
        return l2sense.Sense("N4", l2sense.QUIET, "querier says", {"q": 1})


def test_no_slice_yet_is_not_checked_with_that_reason():
    watch, *_ = make()
    (sense,) = watch.senses()
    assert (sense.rule, sense.state, sense.why, sense.evidence) == ("N8", l2sense.NOT_CHECKED,
                                                                    "השרת: עוד לא הסתיימה פרוסת האזנה", {})


def test_a_refusal_is_not_checked_and_says_why_and_wins_over_an_error():
    watch, *_ = make()
    watch.refused, watch.error = "הכרטיס אינו כרטיס הפצה", "something"
    watch.slices.append(done(1, 0))
    (sense,) = watch.senses()
    assert (sense.rule, sense.state, sense.evidence) == ("N8", l2sense.NOT_CHECKED, {})
    assert sense.why == "השרת: ההאזנה כבויה: הכרטיס אינו כרטיס הפצה"


def test_an_error_is_not_checked_and_names_the_card_and_the_error_and_wins_over_old_slices():
    watch, *_ = make()
    watch.error = "boom"
    watch.slices.append(done(1, 0))
    (sense,) = watch.senses()
    assert (sense.rule, sense.state, sense.evidence) == ("N8", l2sense.NOT_CHECKED, {})
    assert sense.why == "השרת: ההאזנה ל-eth-deploy נכשלה: boom"


def test_an_empty_refusal_still_counts_as_a_refusal_but_an_empty_error_text_is_still_an_error():
    watch, *_ = make()
    watch.refused = ""
    assert watch.senses()[0].why == "השרת: ההאזנה כבויה: "


def test_an_empty_error_text_is_an_error_with_that_empty_text():
    watch, *_ = make()
    watch.error = ""
    assert watch.senses()[0].why == "השרת: ההאזנה ל-eth-deploy נכשלה: "


def test_every_slice_kept_is_combined_not_only_the_first_or_the_last():
    watch, *_ = make()
    watch.slices.extend([done(5, 0, frames=[ARP]), done(7, 1, frames=[ARP, OTHER, OTHER]), done(11, 0, frames=[OTHER])])
    assert watch.senses()[0] == l2sense.n8(combine(list(watch.slices)), engine_group=None, who="השרת")
    assert combine(list(watch.slices)) != combine(list(watch.slices)[:1]) != combine(list(watch.slices)[-1:])
    assert combine(list(watch.slices))["passed"] == 23


def test_with_slices_the_sense_is_n8_of_the_combined_data_for_the_server_with_the_engine_group():
    watch, *_ = make(engine_group=lambda: "239.84.82.1")
    watch.slices.append(done(3, 0, frames=[mcast("239.84.82.1"), mcast("239.84.82.1"), ARP]))
    (sense,) = watch.senses()
    expected = l2sense.n8(combine(list(watch.slices)), engine_group="239.84.82.1", who="השרת")
    assert sense == expected
    assert sense.evidence["who"] == "השרת" and sense.evidence["ours_group_frames"] == 2
    assert sense.state == l2sense.QUIET


def test_the_engine_group_is_asked_at_every_call_and_what_is_not_in_it_is_foreign():
    group = {"v": "239.84.82.9"}
    watch, *_ = make(engine_group=lambda: group["v"])
    watch.slices.append(done(2, 0, frames=[mcast("239.84.82.1"), mcast("239.84.82.1")]))
    assert watch.senses()[0].state == l2sense.FOREIGN_SEEN
    group["v"] = "239.84.82.1"
    assert watch.senses()[0].state == l2sense.QUIET
    group["v"] = None
    assert watch.senses()[0].evidence["mcast_unattributed"] == 2


def test_the_querier_sense_comes_first_and_only_when_there_is_a_querier():
    querier = FakeQuerier()
    watch, *_ = make(querier=querier)
    senses = watch.senses()
    assert [s.rule for s in senses] == ["N4", "N8"] and querier.asked == 1
    assert [s.rule for s in make()[0].senses()] == ["N8"]


def test_each_sense_is_recorded_for_this_card(monkeypatch):
    calls = []
    monkeypatch.setattr(l2sense, "record", lambda conn, sense, entity: calls.append((conn, sense.rule, entity)))
    watch, *_ = make(querier=FakeQuerier())
    watch.record()
    assert calls == [("conn", "N4", ("network", "eth-deploy")), ("conn", "N8", ("network", "eth-deploy"))]


def test_a_sense_that_falls_is_logged_with_the_card_and_does_not_stop_the_watch(monkeypatch, caplog):
    def broken(conn, sense, entity):
        raise RuntimeError("db is gone")
    monkeypatch.setattr(l2sense, "record", broken)
    watch, *_ = make()
    with caplog.at_level(logging.ERROR, logger="imagesrv.netwatch"):
        watch.record()
    record, = caplog.records
    assert record.name == "imagesrv.netwatch"
    assert record.getMessage() == "netwatch: the senses of eth-deploy were not recorded"
    assert record.levelno == logging.ERROR and record.exc_info is not None


def test_a_querier_that_falls_is_logged_the_same_way(monkeypatch, caplog):
    class Broken:
        def sense(self):
            raise RuntimeError("querier")
    monkeypatch.setattr(l2sense, "record", lambda *a: pytest.fail("nothing should be recorded"))
    watch, *_ = make(querier=Broken())
    with caplog.at_level(logging.ERROR, logger="imagesrv.netwatch"):
        watch.record()
    assert [r.getMessage() for r in caplog.records] == ["netwatch: the senses of eth-deploy were not recorded"]


def test_an_error_that_is_not_an_exception_is_not_swallowed_while_recording(monkeypatch):
    def interrupted(conn, sense, entity):
        raise KeyboardInterrupt()
    monkeypatch.setattr(l2sense, "record", interrupted)
    watch, *_ = make()
    with pytest.raises(KeyboardInterrupt):
        watch.record()
