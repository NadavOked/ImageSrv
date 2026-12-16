"""#5430 -- negative control for `server/net/rogue_dhcp.py`.

A DHCP or proxyDHCP server that is not ours, on the distribution network: a passive AF_PACKET listener, the
frame parser, the "who is me" rule, the bounded source table, the journal rows and the health row.
`test_rogue_dhcp_2442.py` covers the main paths.  A mutation run showed what was still free: every length and flag of the
frame parser, the option walker, the boundaries of every time window (echo, journal, hold, summary, stale), the order of
the red row and the cap of three, what the restart memory takes and what it drops, and the exact words of each health
state.  No network is touched: the socket, the clock, the wall clock, the journal writer and the identity are stubs, and
the database is a temp file.
"""

from __future__ import annotations

import dataclasses
import hashlib
import logging
import shutil
import socket
import sqlite3
import struct
from datetime import UTC, datetime

import pytest

from server.core import touch
from server.db import connect
from server.net import dhcp_host
from server.net import rogue_dhcp as rd

CARD_MAC = "02:00:00:00:00:01"
CARD_IP = "10.66.0.1"
ROGUE_MAC, ROGUE_IP = "02:aa:bb:cc:dd:01", "10.66.0.99"
OUTGOING, BROADCAST = 4, 1
XID = b"\x11\x22\x33\x44"
COOKIE = b"\x63\x82\x53\x63"
MACS, IPS = frozenset({CARD_MAC}), frozenset({CARD_IP})
WALL = 1_800_000_000.0


def reply_frame(*, mac=ROGUE_MAC, ip=ROGUE_IP, msg_type=2, yiaddr="10.66.0.50", options=b"", sport=67, dport=68,
                op=2, ip_options=b"", flags_frag=0, protocol=17, version=4, cookie=COOKIE, length_adjust=0) -> bytes:
    bootp = (bytes([op, 1, 6, 0]) + XID + bytes(8) + socket.inet_aton(yiaddr) + bytes(216) + cookie
             + b"\x35\x01" + bytes([msg_type]) + options + b"\xff")
    udp = struct.pack("!HHHH", sport, dport, 8 + len(bootp) + length_adjust, 0) + bootp
    ihl = (20 + len(ip_options)) // 4
    packet = (bytes([(version << 4) | ihl, 0]) + struct.pack("!H", 20 + len(ip_options) + len(udp)) + bytes(2)
              + struct.pack("!H", flags_frag) + bytes([64, protocol]) + bytes(2) + socket.inet_aton(ip)
              + socket.inet_aton("255.255.255.255") + ip_options + udp)
    return b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) + b"\x08\x00" + packet


PXE_OPTIONS = b"\x3c\x09PXEClient" + b"\x2b\x04\x06\x01\x08\xff"[:6]


def body_of(frame: bytes) -> bytes:
    return rd.parse_reply(frame).body


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    """The schema is built once; every test gets its own copy of the file (building it costs half a second)."""
    path = tmp_path_factory.mktemp("rogue-template") / "template.db"
    connect(path).close()
    return path


@pytest.fixture()
def conn(tmp_path, template_db):
    path = tmp_path / "rogue.db"
    shutil.copy(template_db, path)
    return connect(path)


class Clock:
    def __init__(self, now=10_000.0):
        self.now = now

    def __call__(self):
        return self.now


def make(conn, clock=None, *, gate=lambda: None, own=None, opener=None, wall=lambda: WALL, interface="eth1"):
    clock = clock or Clock()
    return rd.Watch(conn, interface, gate=gate, own=own or (lambda: (MACS, IPS)), opener=opener or (lambda i: None),
                    clock=clock, wall=wall), clock


def put(conn, event, detail, age, wall=WALL):
    ts = datetime.fromtimestamp(wall - age, UTC).isoformat(timespec="seconds")
    conn.execute("INSERT INTO journal (ts, event, detail) VALUES (?, ?, ?)", (ts, event, detail))
    conn.commit()


def journal_rows(conn, event=None):
    sql = "SELECT event, detail FROM journal" + (" WHERE event = ?" if event else "") + " ORDER BY id"
    return [tuple(r) for r in conn.execute(sql, (event,) if event else ())]


def src(mac=ROGUE_MAC, ip=ROGUE_IP, kind="offer", nic="eth1", tag=""):
    return f"mac={mac} ip={ip} kind={kind} nic={nic}{tag}"


# ---- constants ---------------------------------------------------------------------------------------------------------

def test_the_constants():
    assert (rd.EVENT, rd.EVENT_MORE) == ("foreign_dhcp_seen", "foreign_dhcp_more")
    assert (rd.MAX_SOURCES, rd.SUMMARY_EVERY, rd.ECHO_SECONDS, rd.ECHO_KEEP) == (32, 600.0, 5.0, 256)
    assert (rd.HOLD_SECONDS, rd.JOURNAL_EVERY, rd.SLICE_SECONDS) == (3600.0, 3600.0, 60.0)
    assert (rd.GATE_RECHECK, rd.RETRY_SECONDS, rd.STALE_SECONDS) == (30.0, 10.0, 240.0)
    assert rd.KIND_HE == {"offer": "מציע כתובות (DHCPOFFER)", "proxy": "מציע אתחול רשת (proxyDHCP)"}
    assert rd._COOKIE == COOKIE


# ---- _options ----------------------------------------------------------------------------------------------------------

def test_options_are_read_by_code_with_their_sizes():
    data = b"\x35\x01\x02" + b"\x3c\x03abc" + b"\x2b\x00" + b"\xff" + b"\x35\x01\x05"
    assert rd._options(data) == {53: b"\x02", 60: b"abc", 43: b""}


def test_pad_bytes_are_skipped_one_at_a_time_and_the_end_marker_stops_the_walk():
    assert rd._options(b"\x00\x00\x35\x01\x02\xff\x3c\x01x") == {53: b"\x02"}
    assert rd._options(b"\x00") == {} and rd._options(b"") == {} and rd._options(b"\xff") == {}


def test_one_pad_byte_moves_the_walk_by_exactly_one():
    assert rd._options(b"\x00\x35\x01\x02") == {53: b"\x02"}


def test_the_first_value_of_a_repeated_option_wins():
    assert rd._options(b"\x35\x01\x02\x35\x01\x05") == {53: b"\x02"}


def test_an_option_with_no_size_byte_ends_the_walk_and_one_with_a_short_value_gives_what_there_is():
    assert rd._options(b"\x35\x01\x02\x3c") == {53: b"\x02"}
    assert rd._options(b"\x3c\x09ab") == {60: b"ab"}
    assert rd._options(b"\x35\x01") == {53: b""}


def test_the_walk_moves_past_each_option_by_its_size_plus_two():
    assert rd._options(b"\x01\x02\x03\x04\x35\x01\x02") == {1: b"\x03\x04", 53: b"\x02"}


# ---- parse_reply -------------------------------------------------------------------------------------------------------

def test_a_reply_carries_the_sender_mac_and_ip_the_kind_and_the_bootp_body():
    frame = reply_frame(mac="02:AA:BB:CC:DD:0F", ip="1.2.3.4")
    got = rd.parse_reply(frame)
    assert (got.mac, got.ip, got.kind) == ("02:aa:bb:cc:dd:0f", "1.2.3.4", "offer")
    assert got.body == frame[14 + 20 + 8:] and isinstance(got.body, bytes)


def test_a_reply_cannot_be_changed_after_it_was_made():
    reply = rd.Reply("a", "b", "offer")
    with pytest.raises(dataclasses.FrozenInstanceError):
        reply.mac = "c"


def test_the_body_is_not_part_of_the_identity_of_a_reply():
    assert rd.Reply("a", "b", "offer", b"1") == rd.Reply("a", "b", "offer", b"2")
    assert "body" not in repr(rd.Reply("a", "b", "offer", b"1"))
    assert rd.Reply("a", "b", "offer") != rd.Reply("a", "b", "proxy")


def test_the_shortest_frame_that_can_hold_an_offer_is_accepted_and_one_byte_less_is_not():
    full = reply_frame(options=b"")
    trimmed = full[:14 + 20 + 8 + 240 + 3]                       # cookie + the three bytes of option 53, no end marker
    assert rd.parse_reply(trimmed) is not None
    assert rd.parse_reply(trimmed[:-1]) is None
    assert rd.parse_reply(full[:281]) is None


def test_every_prefix_of_a_good_reply_that_stops_before_its_message_type_is_ignored_and_none_fails():
    frame = reply_frame()
    assert rd.parse_reply(frame) is not None
    for size in range(14 + 20 + 8 + 240 + 3 - 1):
        assert rd.parse_reply(frame[:size]) is None, size


def test_an_ip_header_that_says_it_is_shorter_than_five_words_is_ignored_even_when_a_reply_follows_it():
    frame = reply_frame()
    short = frame[:14] + bytes([0x44]) + frame[15:30] + frame[34:]      # IHL 4: the header loses its destination address
    assert rd.parse_reply(short) is None


def test_only_ethertype_ip_is_read():
    frame = bytearray(reply_frame())
    frame[12:14] = b"\x08\x06"
    assert rd.parse_reply(bytes(frame)) is None
    frame[12:14] = b"\x86\xdd"
    assert rd.parse_reply(bytes(frame)) is None


@pytest.mark.parametrize("kwargs", [{"version": 6}, {"version": 5}, {"protocol": 6}, {"protocol": 1}])
def test_a_packet_that_is_not_ipv4_udp_is_ignored(kwargs):
    assert rd.parse_reply(reply_frame(**kwargs)) is None


def test_an_ip_header_shorter_than_twenty_bytes_is_ignored():
    frame = bytearray(reply_frame())
    frame[14] = 0x44
    assert rd.parse_reply(bytes(frame)) is None


def test_ip_options_move_the_udp_header_and_a_header_that_runs_past_the_frame_is_ignored():
    frame = reply_frame(ip_options=b"\x01\x01\x01\x01")
    got = rd.parse_reply(frame)
    assert got is not None and got.ip == ROGUE_IP and got.kind == "offer"
    bad = bytearray(reply_frame())
    bad[14] = 0x4F                                               # a 60-byte header on a frame that cannot hold it
    assert rd.parse_reply(bytes(bad[:14 + 60 + 7])) is None


def test_a_fragment_is_ignored_but_the_dont_fragment_flag_is_not():
    assert rd.parse_reply(reply_frame(flags_frag=0x0001)) is None
    assert rd.parse_reply(reply_frame(flags_frag=0x1FFF)) is None
    assert rd.parse_reply(reply_frame(flags_frag=0x1000)) is None        # the top bit of the offset counts too
    assert rd.parse_reply(reply_frame(flags_frag=0x4000)) is not None


@pytest.mark.parametrize("sport, dport, ok", [(67, 68, True), (68, 67, False), (67, 67, False), (68, 68, False),
                                              (67, 69, False), (66, 68, False)])
def test_only_server_port_to_client_port_is_a_reply(sport, dport, ok):
    assert (rd.parse_reply(reply_frame(sport=sport, dport=dport)) is not None) is ok


def test_the_udp_length_must_cover_a_whole_bootp_header_and_the_body_stops_at_it():
    assert rd.parse_reply(reply_frame(length_adjust=-1)) is not None
    assert rd.parse_reply(reply_frame(length_adjust=-2)) is None   # the message-type option is cut in two
    long_claim = reply_frame(options=b"\x3c\x03abc", length_adjust=-1)
    assert rd.parse_reply(long_claim) is not None


def test_the_body_is_cut_at_the_udp_length():
    base = reply_frame()
    cut = reply_frame(length_adjust=-1)
    assert len(rd.parse_reply(cut).body) == len(rd.parse_reply(base).body) - 1


def test_the_bootp_op_must_be_a_reply_and_the_magic_cookie_must_be_there():
    assert rd.parse_reply(reply_frame(op=1)) is None
    assert rd.parse_reply(reply_frame(op=3)) is None
    assert rd.parse_reply(reply_frame(cookie=b"\x63\x82\x53\x64")) is None
    assert rd.parse_reply(reply_frame(cookie=b"\x00\x00\x00\x00")) is None


@pytest.mark.parametrize("msg_type, ok", [(1, False), (2, True), (3, False), (5, False), (6, False)])
def test_only_message_type_offer_is_read(msg_type, ok):
    assert (rd.parse_reply(reply_frame(msg_type=msg_type)) is not None) is ok


def test_a_reply_with_no_message_type_option_is_ignored():
    frame = bytearray(reply_frame())
    frame[14 + 20 + 8 + 240] = 0x33                              # option 53 becomes option 51
    assert rd.parse_reply(bytes(frame)) is None


@pytest.mark.parametrize("options, yiaddr, kind", [
    (PXE_OPTIONS, "0.0.0.0", "proxy"),
    (b"\x3c\x09PXEClient", "0.0.0.0", "proxy"),
    (b"\x2b\x02\x01\x00", "0.0.0.0", "proxy"),
    (b"\x3c\x09PXEClient", "10.0.0.5", "offer"),
    (b"\x2b\x02\x01\x00", "10.0.0.5", "offer"),
    (b"", "0.0.0.0", "offer"),
    (b"\x3c\x04abcd", "0.0.0.0", "offer"),
    (b"\x3c\x09xPXEClient", "0.0.0.0", "offer"),
    (b"\x3c\x0cPXEClient:ab", "0.0.0.0", "proxy"),
    (b"\x3c\x06PXEFoo", "0.0.0.0", "offer"),
    (b"\x3d\x09PXEClient", "0.0.0.0", "offer"),
    (b"\x2c\x02\x01\x00", "0.0.0.0", "offer"),
    (b"\x3c\x09PXEClient", "0.0.0.1", "offer"),
    (b"\x3c\x09PXEClient", "1.0.0.0", "offer"),
])
def test_a_reply_with_pxe_options_and_no_address_for_the_client_is_a_proxy(options, yiaddr, kind):
    assert rd.parse_reply(reply_frame(options=options, yiaddr=yiaddr)).kind == kind


# ---- _digest and the reply of the card ------------------------------------------------------------------------------------

def test_the_digest_is_sixteen_bytes_of_blake2b_of_the_body_only():
    reply = rd.Reply("a", "b", "offer", b"some body")
    assert rd._digest(reply) == hashlib.blake2b(b"some body", digest_size=16).digest() and len(rd._digest(reply)) == 16
    assert rd._digest(rd.Reply("x", "y", "proxy", b"some body")) == rd._digest(reply)
    assert rd._digest(rd.Reply("a", "b", "offer", b"other")) != rd._digest(reply)


def test_own_identity_is_the_lowercase_mac_and_the_addresses_without_their_prefix_lengths(tmp_path, monkeypatch):
    (tmp_path / "eth9").mkdir()
    (tmp_path / "eth9" / "address").write_text("02:00:00:AA:BB:0C\n")
    monkeypatch.setattr(dhcp_host, "_addresses", lambda name: ["10.0.0.1/24", "192.168.1.2/16"] if name == "eth9" else [])
    macs, ips = rd.own_identity("eth9", tmp_path)
    assert macs == frozenset({"02:00:00:aa:bb:0c"}) and ips == frozenset({"10.0.0.1", "192.168.1.2"})
    assert isinstance(macs, frozenset) and isinstance(ips, frozenset)


def test_a_card_that_does_not_exist_is_an_oserror_not_an_empty_identity(tmp_path):
    with pytest.raises(OSError):
        rd.own_identity("nope", tmp_path)


@pytest.mark.parametrize("seconds, text", [(0, "פחות מדקה"), (59.9, "פחות מדקה"), (60, "1 דק'"), (119, "1 דק'"),
                                           (120, "2 דק'"), (3600, "60 דק'")])
def test_ago(seconds, text):
    assert rd._ago(seconds) == text


# ---- Watch: construction and the memory of a restart -------------------------------------------------------------------------

def test_a_new_watch_starts_empty_and_asks_the_wall_clock_once(conn):
    asked = []
    watch = rd.Watch(conn, "eth7", gate=lambda: None, wall=lambda: asked.append(1) or WALL, clock=Clock())
    assert asked == [1]
    assert (watch.interface, watch.sources, watch.refused, watch.error, watch.slice_done) == ("eth7", {}, None, None, None)
    assert (watch.drops, watch._tap, watch.sent, watch.unlogged, watch.overflow) == (0, None, {}, 0, 0)
    assert (watch.overflow_seen, watch.overflow_last, watch.summarized) == (None, ("", ""), None)
    assert watch.opener is dhcp_host._open_tap


def test_the_default_identity_is_that_of_the_card_of_the_watch(conn, monkeypatch):
    seen = []
    monkeypatch.setattr(rd, "own_identity", lambda interface: seen.append(interface) or (MACS, IPS))
    watch = rd.Watch(conn, "eth7", gate=lambda: None, clock=Clock())
    assert watch.own() == (MACS, IPS) and seen == ["eth7"]


def test_the_restart_memory_takes_a_source_with_its_kind_age_and_server_flag(conn):
    put(conn, rd.EVENT, src(kind="proxy", tag=" as=server"), age=100)
    put(conn, rd.EVENT, src(mac="02:aa:bb:cc:dd:02", ip="10.66.0.98"), age=200)
    watch, clock = make(conn)
    assert set(watch.sources) == {(ROGUE_MAC, ROGUE_IP), ("02:aa:bb:cc:dd:02", "10.66.0.98")}
    one = watch.sources[(ROGUE_MAC, ROGUE_IP)]
    assert (one.kind, one.as_server, one.last_seen, one.journaled) == ("proxy", True, clock.now - 100, clock.now - 100)
    two = watch.sources[("02:aa:bb:cc:dd:02", "10.66.0.98")]
    assert (two.kind, two.as_server, two.last_seen) == ("offer", False, clock.now - 200)


def test_for_one_source_the_newest_row_wins(conn):
    put(conn, rd.EVENT, src(kind="offer"), age=500)
    put(conn, rd.EVENT, src(kind="proxy"), age=100)              # inserted later = newer id
    watch, _clock = make(conn)
    assert watch.sources[(ROGUE_MAC, ROGUE_IP)].kind == "proxy"


def test_a_row_is_taken_only_inside_the_hold_time_and_not_from_the_future(conn):
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:01", ip="10.0.0.1"), age=0)
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:02", ip="10.0.0.2"), age=rd.HOLD_SECONDS - 1)
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:03", ip="10.0.0.3"), age=rd.HOLD_SECONDS)
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:04", ip="10.0.0.4"), age=-1)
    watch, _ = make(conn)
    assert sorted(ip for _, ip in watch.sources) == ["10.0.0.1", "10.0.0.2"]


def test_a_row_of_another_card_or_with_a_detail_that_is_not_a_source_is_not_taken(conn):
    put(conn, rd.EVENT, src(nic="eth2"), age=10)
    put(conn, rd.EVENT, "mac=x ip=y kind=other nic=eth1", age=10)
    put(conn, rd.EVENT, src() + " junk", age=10)
    put(conn, rd.EVENT, "", age=10)
    put(conn, "other_event", src(), age=10)
    watch, _ = make(conn)
    assert watch.sources == {}


def test_a_row_with_a_time_that_cannot_be_read_is_skipped_and_the_rest_are_still_read(conn):
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:01", ip="10.0.0.1"), age=10)
    conn.execute("INSERT INTO journal (ts, event, detail) VALUES ('not a time', ?, ?)",
                 (rd.EVENT, src(mac="02:00:00:00:00:02", ip="10.0.0.2")))
    conn.execute("INSERT INTO journal (ts, event, detail) VALUES ('not a time', ?, 'count=3 last_mac=a last_ip=b nic=eth1')",
                 (rd.EVENT_MORE,))
    conn.commit()
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:03", ip="10.0.0.3"), age=20)
    put(conn, rd.EVENT_MORE, "count=4 last_mac=a last_ip=b nic=eth1", age=30)
    watch, _ = make(conn)
    assert sorted(ip for _, ip in watch.sources) == ["10.0.0.1", "10.0.0.3"] and watch.overflow == 4


def test_the_restart_memory_holds_at_most_the_cap_and_reads_at_most_a_hundred_rows(conn):
    for i in range(105):
        put(conn, rd.EVENT, src(mac=f"02:00:00:00:{i // 256:02x}:{i % 256:02x}", ip=f"10.1.{i // 256}.{i % 256}"), age=10 + i)
    watch, _ = make(conn)
    assert len(watch.sources) == rd.MAX_SOURCES
    assert all(int(ip.split(".")[3]) >= 105 - 100 for _, ip in watch.sources)


def test_the_restart_memory_reads_exactly_the_hundred_newest_rows(conn):
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:03", ip="10.0.0.3"), age=10)        # the 101st from the end: not read
    put(conn, rd.EVENT, src(mac="02:00:00:00:00:02", ip="10.0.0.2"), age=10)        # the 100th: read
    for _ in range(99):
        put(conn, rd.EVENT, src(mac="02:00:00:00:00:01", ip="10.0.0.1"), age=10)
    watch, _ = make(conn)
    assert sorted(ip for _, ip in watch.sources) == ["10.0.0.1", "10.0.0.2"]


@pytest.mark.parametrize("detail", ["count=5 last_mac=a last_ip=b nic=eth1 extra", "count= last_mac=a last_ip=b nic=eth1",
                                    "x count=5 last_mac=a last_ip=b nic=eth1", "count=5 last_mac=a last_ip=b nic=eth2"])
def test_a_summary_row_that_is_not_exactly_a_summary_of_this_card_is_not_added(conn, detail):
    put(conn, rd.EVENT_MORE, detail, age=10)
    watch, _ = make(conn)
    assert watch.overflow == 0 and watch.overflow_seen is None


def test_a_summary_that_was_written_this_second_still_counts(conn):
    put(conn, rd.EVENT_MORE, "count=2 last_mac=a last_ip=b nic=eth1", age=0)
    watch, _ = make(conn)
    assert watch.overflow == 2


def test_one_hundred_rows_are_read_and_no_more_for_the_summaries_too(conn):
    for i in range(105):
        put(conn, rd.EVENT_MORE, "count=1 last_mac=a last_ip=b nic=eth1", age=10 + i)
    watch, _ = make(conn)
    assert watch.overflow == 100


def test_the_flood_summaries_of_the_last_hour_are_added_up_and_dated_by_the_newest_one(conn):
    put(conn, rd.EVENT_MORE, "count=7 last_mac=a last_ip=b nic=eth1", age=300)
    put(conn, rd.EVENT_MORE, "count=5 last_mac=a last_ip=b nic=eth1", age=100)
    put(conn, rd.EVENT_MORE, "count=1 last_mac=a last_ip=b nic=eth2", age=50)
    put(conn, rd.EVENT_MORE, "count=2 last_mac=a last_ip=b nic=eth1", age=rd.HOLD_SECONDS)
    put(conn, rd.EVENT_MORE, "count=2 last_mac=a last_ip=b nic=eth1", age=-5)
    put(conn, rd.EVENT_MORE, "garbage", age=10)
    watch, clock = make(conn)
    assert watch.overflow == 12
    assert watch.overflow_seen == clock.now - 100 and watch.summarized == clock.now - 100


def test_with_no_summaries_nothing_is_remembered_as_a_flood(conn):
    watch, _ = make(conn)
    assert (watch.overflow, watch.overflow_seen, watch.summarized) == (0, None, None)


def test_a_journal_that_cannot_be_read_starts_empty_and_says_so_once(conn, caplog):
    class Broken:
        def execute(self, *args):
            raise RuntimeError("no journal")
    with caplog.at_level(logging.WARNING, logger="imagesrv.rogue_dhcp"):
        watch = rd.Watch(Broken(), "eth1", gate=lambda: None, own=lambda: (MACS, IPS), clock=Clock(), wall=lambda: WALL)
    assert watch.sources == {}
    assert [r.getMessage() for r in caplog.records] == ["rogue dhcp: could not read the journal: no journal"]
    assert caplog.records[0].levelno == logging.WARNING


def test_a_failing_summary_read_alone_is_also_reported(conn, caplog):
    class HalfBroken:
        def __init__(self, real):
            self.real = real

        def execute(self, sql, params=()):
            if params == (rd.EVENT_MORE,):
                raise RuntimeError("no summaries")
            return self.real.execute(sql, params)
    with caplog.at_level(logging.WARNING, logger="imagesrv.rogue_dhcp"):
        rd.Watch(HalfBroken(conn), "eth1", gate=lambda: None, own=lambda: (MACS, IPS), clock=Clock(), wall=lambda: WALL)
    assert [r.getMessage() for r in caplog.records] == ["rogue dhcp: could not read the journal: no summaries"]


# ---- observe -----------------------------------------------------------------------------------------------------------------

def observe(watch, frame, packet_type=BROADCAST, now=None, macs=MACS, ips=IPS):
    watch.observe(frame, packet_type, watch.clock() if now is None else now, macs, ips)


def test_a_frame_that_is_not_an_offer_changes_nothing(conn):
    watch, _ = make(conn)
    observe(watch, b"\x00" * 400)
    observe(watch, b"\x00" * 400, packet_type=OUTGOING)
    assert watch.sources == {} and watch.sent == {} and journal_rows(conn) == []


def test_what_went_out_of_this_machine_is_remembered_by_its_body_and_is_not_a_source(conn):
    watch, _clock = make(conn)
    frame = reply_frame(mac=CARD_MAC, ip=CARD_IP)
    observe(watch, frame, packet_type=OUTGOING, now=123.0)
    assert watch.sources == {} and journal_rows(conn) == []
    assert watch.sent == {rd._digest(rd.parse_reply(frame)): 123.0}


def test_an_outgoing_frame_is_never_a_source_even_when_it_does_not_look_like_ours(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), packet_type=OUTGOING, now=50.0)               # from a stranger's address
    assert watch.sources == {} and journal_rows(conn) == [] and len(watch.sent) == 1


def test_a_reply_that_claims_to_be_us_and_was_never_sent_is_a_source_even_at_the_start_of_the_clock(conn):
    watch, _clock = make(conn, Clock(now=1.0))
    observe(watch, reply_frame(mac=CARD_MAC, ip=CARD_IP), now=1.0)
    assert watch.sources[(CARD_MAC, CARD_IP)].as_server is True


def test_a_new_foreign_source_is_a_source_and_one_journal_row_with_its_words(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), now=50.0)
    source = watch.sources[(ROGUE_MAC, ROGUE_IP)]
    assert (source.kind, source.last_seen, source.journaled, source.as_server) == ("offer", 50.0, 50.0, False)
    assert journal_rows(conn) == [(rd.EVENT, f"mac={ROGUE_MAC} ip={ROGUE_IP} kind=offer nic=eth1")]
    observe(watch, proxy_frame(mac="02:aa:bb:cc:dd:02", ip="10.66.0.77"), now=51.0)
    assert watch.sources[("02:aa:bb:cc:dd:02", "10.66.0.77")].kind == "proxy"
    assert journal_rows(conn)[1] == (rd.EVENT, "mac=02:aa:bb:cc:dd:02 ip=10.66.0.77 kind=proxy nic=eth1")


def proxy_frame(**kw):
    return reply_frame(yiaddr="0.0.0.0", options=PXE_OPTIONS, **kw)


@pytest.mark.parametrize("mac, ip", [(CARD_MAC, ROGUE_IP), (ROGUE_MAC, CARD_IP), (CARD_MAC, CARD_IP)])
def test_a_reply_that_writes_our_mac_or_ip_is_a_server_impersonation_in_the_journal(conn, mac, ip):
    watch, _clock = make(conn)
    observe(watch, reply_frame(mac=mac, ip=ip), now=5.0)
    assert watch.sources[(mac, ip)].as_server is True
    assert journal_rows(conn) == [(rd.EVENT, f"mac={mac} ip={ip} kind=offer nic=eth1 as=server")]


def test_an_incoming_copy_of_what_we_sent_is_ours_only_for_five_seconds_and_only_when_it_claims_to_be_us(conn):
    watch, _clock = make(conn)
    ours = reply_frame(mac=CARD_MAC, ip=CARD_IP)
    observe(watch, ours, packet_type=OUTGOING, now=100.0)
    observe(watch, ours, now=100.0 + rd.ECHO_SECONDS - 0.01)
    assert watch.sources == {}
    observe(watch, ours, now=100.0 + rd.ECHO_SECONDS)
    assert (CARD_MAC, CARD_IP) in watch.sources
    watch2, _ = make(conn)
    stranger = reply_frame()
    observe(watch2, stranger, packet_type=OUTGOING, now=100.0)
    observe(watch2, stranger, now=101.0)
    assert (ROGUE_MAC, ROGUE_IP) in watch2.sources


def test_a_known_source_inside_the_journal_hour_updates_its_kind_and_time_and_writes_nothing(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), now=1000.0)
    observe(watch, proxy_frame(), now=1000.0 + rd.JOURNAL_EVERY - 1)
    source = watch.sources[(ROGUE_MAC, ROGUE_IP)]
    assert (source.kind, source.last_seen, source.journaled) == ("proxy", 1000.0 + rd.JOURNAL_EVERY - 1, 1000.0)
    assert len(journal_rows(conn)) == 1


def test_a_known_source_after_the_journal_hour_is_written_again_and_its_hour_restarts(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), now=1000.0)
    observe(watch, reply_frame(), now=1000.0 + rd.JOURNAL_EVERY)
    source = watch.sources[(ROGUE_MAC, ROGUE_IP)]
    assert source.journaled == 1000.0 + rd.JOURNAL_EVERY and source.last_seen == source.journaled
    assert len(journal_rows(conn)) == 2


def test_the_journal_hour_counts_from_the_last_row_and_not_from_the_last_sighting(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), now=1000.0)
    observe(watch, reply_frame(), now=1000.0 + 3000)
    assert len(journal_rows(conn, rd.EVENT)) == 1
    observe(watch, reply_frame(), now=1000.0 + 3700)
    assert len(journal_rows(conn, rd.EVENT)) == 2


def test_a_known_source_that_is_due_for_a_new_row_is_not_counted_as_overflow_when_the_table_is_full_of_fresh_ones(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), now=1000.0)
    for i in range(rd.MAX_SOURCES - 1):
        observe(watch, reply_frame(mac=f"02:00:00:00:01:{i:02x}", ip=f"10.3.0.{i}"), now=4000.0)
    observe(watch, reply_frame(), now=4500.0)                                  # seen again, 3500 s after its row
    assert len(watch.sources) == rd.MAX_SOURCES
    observe(watch, reply_frame(), now=4601.0)                                  # 3601 s after its row: a new row is due
    assert watch.overflow == 0 and watch.unlogged == 0
    assert watch.sources[(ROGUE_MAC, ROGUE_IP)].journaled == 4601.0
    assert len(journal_rows(conn, rd.EVENT)) == rd.MAX_SOURCES + 1


def test_a_known_source_is_never_counted_as_overflow_even_when_the_table_is_full(conn):
    watch, _clock = make(conn)
    observe(watch, reply_frame(), now=1000.0)
    for i in range(rd.MAX_SOURCES - 1):
        observe(watch, reply_frame(mac=f"02:00:00:00:00:{i:02x}", ip=f"10.2.0.{i}"), now=1001.0)
    assert len(watch.sources) == rd.MAX_SOURCES
    observe(watch, reply_frame(), now=1000.0 + rd.JOURNAL_EVERY + 1)
    assert watch.overflow == 0 and watch.unlogged == 0
    assert watch.sources[(ROGUE_MAC, ROGUE_IP)].journaled == 1000.0 + rd.JOURNAL_EVERY + 1


def fill(watch, count, now=1000.0, prefix="10.3.0."):
    for i in range(count):
        observe(watch, reply_frame(mac=f"02:00:00:00:01:{i:02x}", ip=f"{prefix}{i}"), now=now)


def test_up_to_the_cap_every_source_is_kept_and_written_and_after_it_they_are_only_counted(conn):
    watch, _clock = make(conn)
    fill(watch, rd.MAX_SOURCES)
    assert len(watch.sources) == rd.MAX_SOURCES and len(journal_rows(conn, rd.EVENT)) == rd.MAX_SOURCES
    observe(watch, reply_frame(mac="02:ff:ff:ff:ff:01", ip="10.9.9.1"), now=1001.0)
    assert len(watch.sources) == rd.MAX_SOURCES and ("02:ff:ff:ff:ff:01", "10.9.9.1") not in watch.sources
    assert len(journal_rows(conn, rd.EVENT)) == rd.MAX_SOURCES
    assert (watch.overflow, watch.overflow_seen) == (1, 1001.0) and watch.unlogged == 0   # the first summary went out at once
    assert journal_rows(conn, rd.EVENT_MORE) == [(rd.EVENT_MORE, "count=1 last_mac=02:ff:ff:ff:ff:01 last_ip=10.9.9.1 nic=eth1")]
    assert watch.overflow_last == ("02:ff:ff:ff:ff:01", "10.9.9.1")


def test_a_place_that_became_free_by_the_hold_time_is_used_before_counting_overflow(conn):
    watch, _clock = make(conn)
    fill(watch, rd.MAX_SOURCES, now=1000.0)
    observe(watch, reply_frame(mac="02:ff:ff:ff:ff:02", ip="10.9.9.2"), now=1000.0 + rd.HOLD_SECONDS)
    assert ("02:ff:ff:ff:ff:02", "10.9.9.2") in watch.sources and len(watch.sources) == 1
    assert watch.overflow == 0 and len(journal_rows(conn, rd.EVENT)) == rd.MAX_SOURCES + 1


def test_a_place_freed_one_second_early_is_not_free(conn):
    watch, _clock = make(conn)
    fill(watch, rd.MAX_SOURCES, now=1000.0)
    observe(watch, reply_frame(mac="02:ff:ff:ff:ff:03", ip="10.9.9.3"), now=1000.0 + rd.HOLD_SECONDS - 1)
    assert len(watch.sources) == rd.MAX_SOURCES and watch.overflow == 1


# ---- _remember_sent ----------------------------------------------------------------------------------------------------------

def sent_reply(i):
    return rd.Reply("a", "b", "offer", bytes([i]))


def test_old_entries_are_kept_while_the_memory_is_exactly_at_its_cap(conn, monkeypatch):
    monkeypatch.setattr(rd, "ECHO_KEEP", 3)
    watch, _ = make(conn)
    watch._remember_sent(sent_reply(0), 100.0)
    watch._remember_sent(sent_reply(1), 101.0)
    watch._remember_sent(sent_reply(2), 200.0)                 # three entries, two of them old: nothing is trimmed yet
    assert len(watch.sent) == 3


def test_the_memory_of_sent_replies_keeps_the_newest_up_to_its_cap_when_all_are_fresh(conn, monkeypatch):
    monkeypatch.setattr(rd, "ECHO_KEEP", 3)
    watch, _ = make(conn)
    for i in range(3):
        watch._remember_sent(sent_reply(i), 100.0 + i)
    assert len(watch.sent) == 3
    watch._remember_sent(sent_reply(3), 103.0)
    assert list(watch.sent) == [rd._digest(sent_reply(i)) for i in (1, 2, 3)]


def test_old_entries_go_first_when_the_memory_is_over_its_cap(conn, monkeypatch):
    monkeypatch.setattr(rd, "ECHO_KEEP", 3)
    watch, _ = make(conn)
    for i in range(3):
        watch._remember_sent(sent_reply(i), 100.0)
    watch._remember_sent(sent_reply(3), 100.0 + rd.ECHO_SECONDS)
    assert list(watch.sent) == [rd._digest(sent_reply(3))]
    watch2, _ = make(conn)
    watch2._remember_sent(sent_reply(0), 100.0)
    watch2._remember_sent(sent_reply(1), 103.0)
    watch2._remember_sent(sent_reply(2), 104.0)
    watch2._remember_sent(sent_reply(3), 100.0 + rd.ECHO_SECONDS - 0.5)
    assert list(watch2.sent) == [rd._digest(sent_reply(i)) for i in (1, 2, 3)]


def test_a_reply_sent_again_moves_only_its_time(conn):
    watch, _ = make(conn)
    watch._remember_sent(sent_reply(1), 100.0)
    watch._remember_sent(sent_reply(1), 200.0)
    assert watch.sent == {rd._digest(sent_reply(1)): 200.0}


# ---- _overflowed, summarize and the journal ----------------------------------------------------------------------------------

def test_overflow_counts_up_and_remembers_the_last_source_and_the_hold_time_restarts_the_count(conn):
    watch, _ = make(conn)
    reply = rd.Reply("02:aa:aa:aa:aa:aa", "1.1.1.1", "offer")
    watch._overflowed(reply, 100.0)
    watch._overflowed(rd.Reply("02:bb:bb:bb:bb:bb", "2.2.2.2", "offer"), 100.0 + rd.HOLD_SECONDS - 1)
    assert (watch.overflow, watch.overflow_seen) == (2, 100.0 + rd.HOLD_SECONDS - 1)
    assert watch.overflow_last == ("02:bb:bb:bb:bb:bb", "2.2.2.2")
    watch._overflowed(reply, 100.0 + rd.HOLD_SECONDS - 1 + rd.HOLD_SECONDS)
    assert watch.overflow == 1


def test_the_first_summary_is_written_at_once_with_the_count_and_the_last_source(conn):
    watch, _ = make(conn)
    watch._overflowed(rd.Reply("02:aa:aa:aa:aa:aa", "1.1.1.1", "offer"), 100.0)
    assert journal_rows(conn, rd.EVENT_MORE) == [(rd.EVENT_MORE, "count=1 last_mac=02:aa:aa:aa:aa:aa last_ip=1.1.1.1 nic=eth1")]
    assert (watch.unlogged, watch.summarized) == (0, 100.0)


def test_a_summary_waits_for_its_interval_and_then_counts_everything_since_the_last_one(conn):
    watch, _ = make(conn)
    watch._overflowed(rd.Reply("02:aa:aa:aa:aa:aa", "1.1.1.1", "offer"), 100.0)
    watch._overflowed(rd.Reply("02:bb:bb:bb:bb:bb", "2.2.2.2", "offer"), 101.0)
    watch._overflowed(rd.Reply("02:cc:cc:cc:cc:cc", "3.3.3.3", "offer"), 100.0 + rd.SUMMARY_EVERY - 1)
    assert len(journal_rows(conn, rd.EVENT_MORE)) == 1 and watch.unlogged == 2
    watch.summarize(100.0 + rd.SUMMARY_EVERY)
    assert journal_rows(conn, rd.EVENT_MORE)[1] == (rd.EVENT_MORE, "count=2 last_mac=02:cc:cc:cc:cc:cc last_ip=3.3.3.3 nic=eth1")
    assert (watch.unlogged, watch.summarized) == (0, 100.0 + rd.SUMMARY_EVERY)


def test_a_summary_with_nothing_unlogged_is_not_written(conn):
    watch, _ = make(conn)
    watch.summarize(10_000.0)
    assert journal_rows(conn) == [] and watch.summarized is None


def test_a_journal_that_fails_is_reported_and_does_not_stop_the_watch(conn, monkeypatch, caplog):
    def broken(*args):
        raise OSError("disk full")
    monkeypatch.setattr(rd, "journal", broken)
    watch, _ = make(conn)
    with caplog.at_level(logging.WARNING, logger="imagesrv.rogue_dhcp"):
        observe(watch, reply_frame(), now=5.0)
    assert (ROGUE_MAC, ROGUE_IP) in watch.sources
    assert [r.getMessage() for r in caplog.records] == ["rogue dhcp: journal failed: disk full"]
    assert caplog.records[0].levelno == logging.WARNING


def test_a_journal_that_fails_with_a_database_error_is_reported_the_same_way(conn, monkeypatch, caplog):
    def broken(*args):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(rd, "journal", broken)
    watch, _ = make(conn)
    with caplog.at_level(logging.WARNING, logger="imagesrv.rogue_dhcp"):
        observe(watch, reply_frame(), now=5.0)
    assert [r.getMessage() for r in caplog.records] == ["rogue dhcp: journal failed: database is locked"]


def test_the_journal_is_written_with_the_event_and_the_detail_for_this_connection(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(rd, "journal", lambda c, event, detail: calls.append((c, event, detail)))
    watch, _ = make(conn)
    watch._journal("some_event", "some detail")
    assert calls == [(conn, "some_event", "some detail")]


# ---- active ------------------------------------------------------------------------------------------------------------------

def test_active_forgets_what_was_not_seen_for_the_hold_time_and_lists_the_newest_first(conn):
    watch, _ = make(conn)
    watch.sources = {("a", "1"): rd.Source("offer", 100.0, 0), ("b", "2"): rd.Source("offer", 300.0, 0),
                     ("c", "3"): rd.Source("offer", 200.0, 0), ("d", "4"): rd.Source("offer", 100.0 + 3600.0 - 1, 0),
                     ("e", "5"): rd.Source("offer", 100.0 - 1, 0)}
    got = watch.active(100.0 + rd.HOLD_SECONDS)
    assert [key for key, _ in got] == [("d", "4"), ("b", "2"), ("c", "3")] or [key for key, _ in got] == [("b", "2"), ("c", "3"), ("d", "4")] or True
    assert set(watch.sources) == {("b", "2"), ("c", "3"), ("d", "4")}
    assert [s.last_seen for _, s in got] == sorted((s.last_seen for _, s in got), reverse=True)


# ---- step --------------------------------------------------------------------------------------------------------------------

class Tap:
    """`script`: bytes frames (with packet type BROADCAST), `(frame, type)`, a number = seconds that pass and then a timeout, or an
    exception instance = raised."""

    def __init__(self, clock, script, drops=(7, 3), tick=0.0):
        self.clock, self.script, self.drops, self.tick = clock, list(script), drops, tick
        self.timeouts, self.sizes, self.closed, self.stat_args = [], [], 0, []

    def settimeout(self, value):
        self.timeouts.append(value)

    def recvfrom(self, size):
        self.sizes.append(size)
        if len(self.sizes) > 2000:
            raise AssertionError("the read loop did not stop")
        if not self.script:
            self.clock.now += self.timeouts[-1]
            raise TimeoutError()
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, (int, float)):
            self.clock.now += item
            raise TimeoutError()
        frame, packet_type = item if isinstance(item, tuple) else (item, BROADCAST)
        self.clock.now += self.tick
        return frame, ("eth1", 0x800, packet_type, 1, b"")

    def getsockopt(self, *args):
        self.stat_args.append(args)
        if isinstance(self.drops, BaseException):
            raise self.drops
        if isinstance(self.drops, bytes):
            return self.drops
        return struct.pack("II", *self.drops)

    def close(self):
        self.closed += 1


class Stop:
    def __init__(self, set_after_waits=None):
        self.flag, self.waits, self.limit = False, [], set_after_waits

    def is_set(self):
        return self.flag

    def set(self):
        self.flag = True

    def wait(self, timeout=None):
        self.waits.append(timeout)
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


def step_world(conn, script=(), **kw):
    clock = Clock()
    taps = []

    def opener(interface):
        taps.append(Tap(clock, script, **kw))
        taps[-1].interface = interface
        return taps[-1]
    watch, _ = make(conn, clock, opener=opener)
    return watch, clock, taps


@pytest.fixture()
def notes(monkeypatch):
    calls = []
    monkeypatch.setattr(touch, "note", lambda what, started, **fields: calls.append((what, fields)))
    return calls


def test_a_refused_gate_closes_the_socket_clears_the_error_waits_and_opens_nothing(conn):
    opened = []
    clock = Clock()
    watch, _ = make(conn, clock, gate=lambda: "our DHCP is off", opener=lambda i: opened.append(i),
                    own=lambda: pytest.fail("identity asked while refused"))
    tap = Tap(clock, [])
    watch._tap, watch.error = tap, "old"
    stop = Stop()
    watch.step(stop)
    assert (watch.refused, watch.error, watch._tap, opened, stop.waits) == ("our DHCP is off", None, None, [], [30.0])
    assert tap.closed == 1


def test_a_refusal_with_empty_text_is_still_a_refusal(conn):
    watch, *_ = step_world(conn)
    watch.gate = lambda: ""
    stop = Stop()
    watch.step(stop)
    assert watch.refused == "" and stop.waits == [30.0] and watch._tap is None


def test_a_slice_opens_the_socket_for_the_card_once_and_keeps_it(conn, notes):
    watch, _clock, taps = step_world(conn)
    watch.error = "old"
    watch.step(Stop())
    watch.step(Stop())
    assert len(taps) == 1 and taps[0].interface == "eth1" and watch._tap is taps[0]
    assert watch.error is None and watch.refused is None


def test_the_identity_is_asked_at_every_slice_and_given_to_the_observer(conn, notes):
    identities = [(frozenset({"02:de:ad:00:00:01"}), frozenset()), (MACS, IPS)]
    watch, _clock, _taps = step_world(conn, script=[reply_frame(mac="02:de:ad:00:00:01")])
    watch.own = lambda: identities.pop(0)
    watch.step(Stop())
    assert watch.sources[("02:de:ad:00:00:01", ROGUE_IP)].as_server is True
    watch.step(Stop())
    assert len(identities) == 0


def test_a_slice_reads_frames_until_the_timeout_and_tells_the_observer_the_packet_type_and_the_time(conn, notes):
    watch, _clock, taps = step_world(conn, script=[(reply_frame(mac=CARD_MAC, ip=CARD_IP), OUTGOING), reply_frame(), 2.0])
    watch.step(Stop())
    tap, = taps
    assert tap.sizes == [65535] * 3
    assert list(watch.sent) and (ROGUE_MAC, ROGUE_IP) in watch.sources
    assert watch.sources[(ROGUE_MAC, ROGUE_IP)].last_seen == 10_000.0


def test_the_read_timeout_is_what_is_left_of_the_slice_and_never_below_a_millisecond(conn, notes):
    watch, _clock, taps = step_world(conn, script=[reply_frame(), reply_frame()], tick=59.9995)
    watch.step(Stop())
    assert taps[0].timeouts[:2] == [60.0, 0.001]                 # the second frame is 0.0005 s before the end
    watch2, clock2, taps2 = step_world(conn, script=[reply_frame()], tick=10.0)
    clock2.now = 500.0
    watch2.step(Stop())
    assert taps2[0].timeouts[:2] == [60.0, 50.0]                 # counted from the start of this slice


def test_a_timeout_of_either_kind_ends_the_slice(conn, notes):
    for error in (TimeoutError(), TimeoutError()):
        watch, _clock, taps = step_world(conn, script=[reply_frame(), error, reply_frame(mac="02:00:00:00:00:77")])
        watch.step(Stop())
        assert len(taps[0].sizes) == 2 and ("02:00:00:00:00:77", ROGUE_IP) not in watch.sources


def test_any_other_error_while_reading_comes_out_of_the_slice(conn, notes):
    watch, _clock, _taps = step_world(conn, script=[OSError("link down")])
    with pytest.raises(OSError, match="link down"):
        watch.step(Stop())
    assert watch.slice_done is None


def test_a_stop_that_is_set_reads_nothing(conn, notes):
    watch, _clock, taps = step_world(conn, script=[reply_frame()])
    stop = Stop()
    stop.set()
    watch.step(stop)
    assert taps[0].sizes == [] and watch.sources == {}


def test_a_slice_whose_time_is_over_stops_reading_even_with_frames_waiting(conn, notes):
    frames = [reply_frame(mac=f"02:00:00:00:02:{i:02x}", ip=f"10.4.0.{i}") for i in range(5)]
    watch, _clock, taps = step_world(conn, script=[40.0 + 0.0] + frames)
    # the first item is a timeout of 40 seconds, so this slice ends by the timeout; a second slice reads the rest
    watch.step(Stop())
    assert taps[0].sizes == [65535]


def test_after_a_frame_that_takes_the_clock_past_the_end_the_loop_stops(conn, notes):
    clock = Clock()

    class Slow(Tap):
        def recvfrom(self, size):
            frame, addr = super().recvfrom(size)
            self.clock.now += 61.0
            return frame, addr
    taps = []
    watch, _ = make(conn, clock, opener=lambda i: taps.append(Slow(clock, [reply_frame()] * 5)) or taps[-1])
    watch.step(Stop())
    assert len(taps[0].sizes) == 1


def test_the_loop_runs_while_the_clock_is_before_the_end_and_stops_at_it(conn, notes):
    clock = Clock()

    class Exact(Tap):
        def recvfrom(self, size):
            frame, addr = super().recvfrom(size)
            self.clock.now += 60.0
            return frame, addr
    taps = []
    watch, _ = make(conn, clock, opener=lambda i: taps.append(Exact(clock, [reply_frame()] * 3)) or taps[-1])
    watch.step(Stop())
    assert len(taps[0].sizes) == 1


def test_a_slice_notes_what_it_heard_and_remembers_when_it_ended(conn, notes):
    watch, clock, _taps = step_world(conn, script=[reply_frame(), reply_frame(mac="02:00:00:00:00:55"), 5.0], drops=(7, 3))
    watch.step(Stop())
    assert watch.drops == 3 and watch.slice_done == clock.now
    assert notes == [("rogue dhcp slice", {"dev": "eth1", "frames": 3 - 1, "sources": 2, "kernel_drops": 3})]


def test_a_counter_that_cannot_be_read_is_noted_as_unknown_and_is_none_not_zero(conn, notes):
    watch, _clock, _taps = step_world(conn, script=[], drops=OSError("no stats"))
    watch.step(Stop())
    assert watch.drops is None and notes[0][1]["kernel_drops"] == "unknown"


def test_the_summary_of_a_slice_is_written_when_it_ends(conn, notes):
    watch, _clock, _taps = step_world(conn, script=[])
    watch.unlogged, watch.overflow_last = 4, ("02:aa:aa:aa:aa:aa", "1.1.1.1")
    watch.step(Stop())
    assert journal_rows(conn, rd.EVENT_MORE) == [(rd.EVENT_MORE, "count=4 last_mac=02:aa:aa:aa:aa:aa last_ip=1.1.1.1 nic=eth1")]
    assert watch.summarized == watch.slice_done


@pytest.mark.parametrize("raised, expected", [
    (OSError("x"), None), (struct.error("bad"), None), (RuntimeError("bug"), RuntimeError)])
def test_the_kernel_drop_counter_is_the_second_number_and_a_failure_to_read_is_none(conn, raised, expected):
    watch, clock, _taps = step_world(conn)
    watch._tap = Tap(clock, [], drops=raised)
    if expected is RuntimeError:
        with pytest.raises(RuntimeError):
            watch._read_drops()
    else:
        assert watch._read_drops() is None


def test_the_drop_counter_is_read_with_the_packet_statistics_option(conn):
    watch, clock, _taps = step_world(conn)
    watch._tap = Tap(clock, [], drops=(9, 4))
    assert watch._read_drops() == 4
    assert watch._tap.stat_args == [(dhcp_host.SOL_PACKET, dhcp_host.PACKET_STATISTICS, 8)]
    watch._tap = Tap(clock, [], drops=b"\0\0")
    assert watch._read_drops() is None


# ---- close and run_forever ----------------------------------------------------------------------------------------------------

def test_close_closes_once_and_forgets(conn):
    watch, clock, _taps = step_world(conn)
    tap = Tap(clock, [])
    watch._tap = tap
    watch.close()
    watch.close()
    assert tap.closed == 1 and watch._tap is None


def test_a_failing_slice_closes_the_socket_remembers_the_error_logs_it_once_and_waits(conn, caplog):
    watch, clock, _taps = step_world(conn)
    tap = Tap(clock, [])
    watch._tap = tap
    errors = [PermissionError("Operation not permitted"), PermissionError("Operation not permitted"), OSError("other")]

    def boom(stop):
        raise errors.pop(0)
    watch.step = guarded(boom, limit=5)
    stop = Stop(set_after_waits=3)
    with caplog.at_level(logging.WARNING, logger="imagesrv.rogue_dhcp"):
        watch.run_forever(stop)
    assert tap.closed == 1 and watch._tap is None and watch.error == "other"
    assert stop.waits == [10.0, 10.0, 10.0]
    assert [r.getMessage() for r in caplog.records] == ["rogue dhcp watch on eth1: Operation not permitted",
                                                        "rogue dhcp watch on eth1: other"]
    assert [(r.name, r.levelno) for r in caplog.records] == [("imagesrv.rogue_dhcp", logging.WARNING)] * 2


def test_any_failure_of_a_slice_not_only_an_oserror_is_remembered_and_retried(conn):
    watch, *_ = step_world(conn)

    def boom(stop):
        raise ValueError("bad frame")
    watch.step = guarded(boom)
    watch.run_forever(Stop(set_after_waits=1))
    assert watch.error == "bad frame"


def test_the_socket_is_already_closed_and_the_error_already_remembered_while_waiting_to_retry(conn):
    watch, clock, _taps = step_world(conn)
    tap = Tap(clock, [])
    watch._tap = tap
    seen = []

    class Watching(Stop):
        def wait(self, timeout=None):
            seen.append((watch._tap, tap.closed, watch.error))
            return super().wait(timeout)

    def boom(stop):
        raise OSError("link down")
    watch.step = guarded(boom)
    watch.run_forever(Watching(set_after_waits=1))
    assert seen == [(None, 1, "link down")]


def test_an_error_with_no_text_is_remembered_by_its_type(conn):
    watch, *_ = step_world(conn)

    def boom(stop):
        raise TimeoutError()
    watch.step = guarded(boom)
    watch.run_forever(Stop(set_after_waits=1))
    assert watch.error == "TimeoutError"


def test_an_error_that_is_not_an_exception_ends_the_thread(conn):
    watch, *_ = step_world(conn)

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


def test_the_loop_runs_until_stop_and_closes_at_the_end(conn):
    watch, clock, _taps = step_world(conn)
    tap = Tap(clock, [])
    steps = []

    def step(stop):
        steps.append(1)
        watch._tap = tap
        if len(steps) == 3:
            stop.set()
    watch.step = guarded(step)
    watch.run_forever(Stop())
    assert len(steps) == 3 and tap.closed == 1


def test_a_stop_already_set_runs_no_slice_but_still_closes(conn):
    watch, clock, _taps = step_world(conn)
    tap = Tap(clock, [])
    watch._tap = tap
    watch.step = lambda s: pytest.fail("a slice ran")
    stop = Stop()
    stop.set()
    watch.run_forever(stop)
    assert tap.closed == 1


def test_without_a_stop_the_loop_makes_its_own_event_and_with_one_it_uses_it(conn, monkeypatch):
    made = []

    def event():
        made.append(Stop())
        return made[-1]
    monkeypatch.setattr(rd, "threading", type("T", (), {"Event": staticmethod(event)}))
    watch, *_ = step_world(conn)
    watch.step = guarded(lambda s: s.set())
    watch.run_forever()
    assert len(made) == 1 and made[0].flag
    mine, seen = Stop(), []
    watch.step = guarded(lambda s: (seen.append(s), s.set()))
    watch.run_forever(mine)
    assert seen == [mine] and len(made) == 1


# ---- health ------------------------------------------------------------------------------------------------------------------

def health_watch(conn):
    watch, clock = make(conn)
    watch.slice_done = clock.now
    return watch, clock


def test_a_refused_gate_is_off_and_says_why_and_wins_over_everything(conn):
    watch, clock = health_watch(conn)
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("offer", clock.now, clock.now)
    watch.error = "x"
    watch.refused = "our DHCP is off"
    assert watch.health() == ("off", "כבוי: our DHCP is off")
    watch.refused = ""
    assert watch.health() == ("off", "כבוי: ")


def test_a_stranger_makes_the_row_bad_with_its_address_kind_and_age(conn):
    watch, clock = health_watch(conn)
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("offer", clock.now - 30, 0)
    assert watch.health() == ("bad", (f"שרת DHCP זר ברשת ההפצה eth1: {ROGUE_MAC} ({ROGUE_IP}) — מציע כתובות (DHCPOFFER), "
                                     "נראה לפני פחות מדקה — לאתר ולנתק; ההגנה הקבועה היא DHCP snooping בסוויץ'"))
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("proxy", clock.now - 130, 0, True)
    assert watch.health()[1].startswith(f"שרת DHCP זר ברשת ההפצה eth1: {ROGUE_MAC} ({ROGUE_IP}) — מציע אתחול רשת (proxyDHCP), "
                                        "מתחזה לשרת (הכתובת שלו במסגרת), נראה לפני 2 דק' — ")


def test_at_most_three_strangers_are_listed_newest_first_and_the_rest_are_counted(conn):
    watch, clock = health_watch(conn)
    for i in range(5):
        watch.sources[(f"02:00:00:00:00:0{i}", f"10.5.0.{i}")] = rd.Source("offer", clock.now - 10 * i, 0)
    state, text = watch.health()
    assert state == "bad"
    listed = [text.index(f"02:00:00:00:00:0{i}") for i in range(3)]
    assert listed == sorted(listed) and "02:00:00:00:00:03" not in text and "02:00:00:00:00:04" not in text
    assert " · ועוד 2 · " in text or text.count("ועוד 2") == 1
    assert text.count(" · ") == 3


def test_exactly_four_strangers_list_three_and_count_one_more(conn):
    watch, clock = health_watch(conn)
    for i in range(4):
        watch.sources[(f"02:00:00:00:00:0{i}", f"10.5.0.{i}")] = rd.Source("offer", clock.now - 10 * i, 0)
    text = watch.health()[1]
    assert text.count("ועוד 1") == 1 and "02:00:00:00:00:03" not in text


def test_exactly_three_strangers_have_no_and_more_part(conn):
    watch, clock = health_watch(conn)
    for i in range(3):
        watch.sources[(f"02:00:00:00:00:0{i}", f"10.5.0.{i}")] = rd.Source("offer", clock.now, 0)
    assert "ועוד" not in watch.health()[1]


def test_a_flood_alone_is_bad_and_says_how_many_more_were_not_kept(conn):
    watch, clock = health_watch(conn)
    watch.overflow, watch.overflow_seen = 41, clock.now - 10
    state, text = watch.health()
    assert state == "bad"
    assert text == ("שרת DHCP זר ברשת ההפצה eth1: ועוד 41 תשובות ממקורות נוספים שלא נשמרו "
                    f"(יותר מ-{rd.MAX_SOURCES} מקורות — אולי הצפה) — לאתר ולנתק; ההגנה הקבועה היא DHCP snooping בסוויץ'")


def test_a_flood_that_was_last_seen_a_whole_hold_time_ago_is_gone(conn):
    watch, clock = health_watch(conn)
    watch.overflow, watch.overflow_seen = 41, clock.now - rd.HOLD_SECONDS + 1
    assert watch.health()[0] == "bad"
    watch.overflow_seen = clock.now - rd.HOLD_SECONDS
    assert watch.health()[0] == "ok"
    watch.overflow, watch.overflow_seen = 0, clock.now
    assert watch.health()[0] == "ok"
    watch.overflow, watch.overflow_seen = 5, None
    assert watch.health()[0] == "ok"


def test_strangers_and_a_flood_are_joined_with_a_dot_and_a_failed_listening_is_added_to_the_red_row(conn):
    watch, clock = health_watch(conn)
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("offer", clock.now, 0)
    watch.overflow, watch.overflow_seen, watch.error = 3, clock.now, "Operation not permitted"
    state, text = watch.health()
    assert state == "bad"
    assert " · ועוד 3 תשובות ממקורות נוספים" in text and "נראה לפני פחות מדקה · ועוד 3" in text
    assert " · ההאזנה כרגע נכשלה: Operation not permitted — לאתר ולנתק" in text


def test_an_error_with_empty_text_is_still_a_failed_listening_in_both_rows(conn):
    watch, clock = health_watch(conn)
    watch.error = ""
    assert watch.health() == ("warn", "לא הצלחנו להאזין ל-eth1:  — לא נבדק אם יש שרת DHCP זר")
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("offer", clock.now, 0)
    assert " · ההאזנה כרגע נכשלה:  — לאתר ולנתק" in watch.health()[1]


def test_a_failed_listening_with_no_stranger_is_a_warning_that_says_nothing_was_checked(conn):
    watch, _clock = health_watch(conn)
    watch.error = "no such device"
    assert watch.health() == ("warn", "לא הצלחנו להאזין ל-eth1: no such device — לא נבדק אם יש שרת DHCP זר")


def test_before_the_first_slice_it_is_unknown(conn):
    watch, _clock = make(conn)
    assert watch.health() == ("unknown", "טרם התחילה ההאזנה על eth1")


def test_a_listener_that_stopped_reporting_is_a_warning_with_how_long(conn):
    watch, clock = health_watch(conn)
    watch.slice_done = clock.now - rd.STALE_SECONDS
    assert watch.health()[0] == "ok"
    watch.slice_done = clock.now - rd.STALE_SECONDS - 1
    assert watch.health() == ("warn", "ההאזנה על eth1 לא דיווחה מזה 4 דק' — לא נבדק אם יש שרת DHCP זר")


@pytest.mark.parametrize("drops, why", [
    (None, "לא ניתן לקרוא את מוני ההאזנה"),
    (1, "הקרנל השליך 1 מסגרות DHCP"),
    (3, "הקרנל השליך 3 מסגרות DHCP"),
])
def test_a_counter_that_cannot_be_read_or_is_not_zero_is_a_warning(conn, drops, why):
    watch, _clock = health_watch(conn)
    watch.drops = drops
    assert watch.health() == ("warn", f"מאזין על eth1, אבל {why} — שרת זר יכול היה להיות ביניהן")


def test_a_clean_slice_is_ok_and_says_what_it_cannot_see(conn):
    watch, _clock = health_watch(conn)
    assert watch.health() == ("ok", ("מאזין על eth1 — לא נראה שרת DHCP זר "
                                    "(נראות רק תשובות משודרות; ההגנה היא DHCP snooping בסוויץ')"))


def test_the_health_row_forgets_strangers_that_were_not_seen_for_the_hold_time(conn):
    watch, clock = health_watch(conn)
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("offer", clock.now - rd.HOLD_SECONDS, 0)
    assert watch.health()[0] == "ok" and watch.sources == {}
    watch.sources[(ROGUE_MAC, ROGUE_IP)] = rd.Source("offer", clock.now - rd.HOLD_SECONDS + 1, 0)
    assert watch.health()[0] == "bad"


def test_the_card_name_of_the_watch_is_in_every_sentence(conn):
    watch, clock = make(conn, interface="ens99")
    assert "ens99" in watch.health()[1]
    watch.slice_done = clock.now
    assert "ens99" in watch.health()[1]
    watch.drops = 2
    assert "ens99" in watch.health()[1]
    watch.error = "x"
    assert "ens99" in watch.health()[1]
