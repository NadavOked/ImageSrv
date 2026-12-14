"""#5168 (child #5400) -- `agent/netwatch.c`: what the distribution port hears, as one JSON line for the brain (#3064: N4, N6, N8).

`test_netwatch_c_3064.py` has the IGMP queries (general/group, v2/v3, sources), reports and leaves, one frame of every class (and the same
class as `server/brain/l2frames.py`), a bad IGMP header, the 802.1Q tag, the groups' overflow, the chattiest MACs, an empty capture, a cut
record, a bad request and the usage. What is asserted here is what those leave open, with the same `--from-file` mode (records of
`[u32 BE length][frame]`, no socket) and, for the half that opens sockets, a user+network namespace of the test's own (`unshare -Urn`, no root):

* the edges of the classifier: each ethertype threshold (0x5ff / 0x600, 0x0842, 0x8808, 0x88cc, 0x86dd), the IPv4 checks (length, version,
  header length), a tag cut short, a frame of 11 / 12 / 13 bytes, DHCP in all four port pairs and not in near misses, a UDP header cut at
  3 and at 4 bytes, the multicast range at 223 / 224 / 239 / 240, the order of the rules (IGMP before multicast, DHCP before multicast,
  multicast before wake-on-LAN), wake-on-LAN only as a UDP broadcast to port 9, the broadcast address as a whole six bytes, and the
  last three rules (unicast, multicast MAC without a multicast IP, the rest);
* IGMP: every header check in `igmp_note` one by one, a header with IP options, a tagged query, the version combinations and the way
  they are written, the sources (distinct, at most four, an address printed in the order it came), and what a query that is not
  one is counted as in `classes`;
* the tables: the groups (ties keep the first, a known group is still counted when the table is full, the overflow arithmetic at 8, 9, 16
  and 17 groups) and the MACs (top four, 16 kept, the rest in `macs_more`);
* the whole line, byte for byte, for one small capture; the record reader (a record of 0 bytes, 2048, 2049; a cut length);
* the request: the exact error text of each bad request, `--promisc` as the only fourth argument, the window 1..600;
* the sockets, in the namespace (a veth pair, `nw0` heard and `nw1` sending): a window with nothing in it (what `passed`, `sampled`,
  `window_s` and `promisc` say), `--promisc` setting the interface's PROMISC flag while the tool listens and no other, and a window with
  traffic -- queries counted by the IGMP socket (and not the one this machine sent), the filter of the second socket that leaves out what is
  to or from the interface's own address, one byte at a time, the per-class counts, the sample ceiling (4000 frames read, the rest only
  counted by the kernel), and the groups the interface has joined (16 of 21 listed, per interface, none for a capture).

Mutation check (#5360 method, #5168 child #5400): 192 curated one-line mutants of `netwatch.c`, each compiled and run alone against this file,
the whole run (the socket tests included) inside `unshare -Urnm`; 182 are caught and 10 stay alive, each also alive against
`test_netwatch_c_3064.py` + `test_netwatch_agent_3064.py`. Written down here, not tested around:

* equivalent: `SNAP` (the fields the tool reads are all in the first 60 bytes); `m < 20` in `igmp_note` (the next check, `m < ihl + 8` with
  `ihl >= 20`, already needs 28); `ihl < 17` for `ihl < 20` in `classify` (the header length is a multiple of four); the `p[9] == 17 &&` in
  front of `dport == 9` (the port is zero unless the protocol is UDP); the shift of the first length byte in the record reader (a first byte
  that is not zero makes the length above 2048 in both forms); the jump of the first and of the fourth BPF instructions (the first lands on
  a no-op, the second on the instruction that gives the same answer for the same register); the protocol the packet socket is opened with
  (the `bind` that follows sets it); the sanitising of a quote in `fail_listen` (no message the tool prints holds one);
* `pfd[1].fd = fb` for `active_b ? fb : -1`: after the 4000th frame the tool stops reading the second socket, and polling it on would only
  spin; the JSON is the same;
* the failures of `socket`/`setsockopt`/`bind`/`poll`, which need a kernel that refuses them, and the `SO_RCVBUF` sizes.
"""

from __future__ import annotations

import json
import shutil
import socket
import struct
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "agent" / "netwatch.c"
GCC = shutil.which("gcc") or shutil.which("cc")

pytestmark = requires_native(("gcc", GCC), posix=True, why="netwatch.c is built with gcc on Linux")

BCAST = "ff:ff:ff:ff:ff:ff"
SRC = "00:11:22:33:44:55"
UNI = "02:aa:bb:cc:dd:01"
MC = "01:00:5e:01:02:03"


def _ns_ok() -> bool:
    if sys.platform == "win32" or not shutil.which("unshare"):
        return False
    if not shutil.which("ip"):
        return False
    probe = "import socket, subprocess; socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0x0003); subprocess.run(['ip', 'link', 'add', 'p0', 'type', 'veth', 'peer', 'name', 'p1'], check=True); subprocess.run(['mount', '-t', 'sysfs', 'sysfs', '/sys'], check=True)"
    return subprocess.run(["unshare", "-Urnm", sys.executable, "-c", probe], capture_output=True, stdin=subprocess.DEVNULL, timeout=20).returncode == 0


needs_ns = requires_native(("unshare -Urn with an AF_PACKET socket and a veth pair (iproute2)", _ns_ok()), posix=True)


@pytest.fixture(scope="module")
def binary(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("nw") / "imagesrv-netwatch"
    build = subprocess.run([GCC, "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror", "-o", str(out), str(SOURCE)], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return out


# --- frames ---------------------------------------------------------------------------------------------------------------------------------


def mac(text: str) -> bytes:
    return bytes.fromhex(text.replace(":", ""))


def eth(dst: str, src: str, et: int, payload: bytes = b"") -> bytes:
    return mac(dst) + mac(src) + struct.pack("!H", et) + payload


def ip(proto: int, dst: str, payload: bytes = b"", *, src: str = "10.0.0.9", ihl: int = 5, ver: int = 4, total: int | None = None) -> bytes:
    head = struct.pack("!BBHHHBBH4s4s", (ver << 4) | ihl, 0, (ihl * 4 + len(payload)) if total is None else total, 0, 0, 1, proto, 0,
                       socket.inet_aton(src), socket.inet_aton(dst))
    return head + b"\0" * (ihl * 4 - 20 if ihl > 5 else 0) + payload


def udp(sport: int, dport: int, body: bytes = b"\0" * 8) -> bytes:
    return struct.pack("!HHHH", sport, dport, 8 + len(body), 0) + body


def igmp(kind: int, group: str = "0.0.0.0", resp: int = 100, extra: bytes = b"") -> bytes:
    return struct.pack("!BBH4s", kind, resp, 0, socket.inet_aton(group)) + extra


V3 = b"\x02\x7d\x00\x00"


def query(*, src: str = "10.0.0.1", group: str = "0.0.0.0", resp: int = 100, v3: bool = False, ihl: int = 5, vlan: bool = False) -> bytes:
    body = ip(2, "224.0.0.1", igmp(0x11, group, resp, V3 if v3 else b""), src=src, ihl=ihl)
    if vlan:
        return mac("01:00:5e:00:00:01") + mac(SRC) + struct.pack("!HHH", 0x8100, 5, 0x0800) + body
    return eth("01:00:5e:00:00:01", SRC, 0x0800, body)


def mcast(group: str, src_mac: str = SRC, n: int = 1) -> list[bytes]:
    a, b, c = (int(x) for x in group.split(".")[1:])
    return [eth(f"01:00:5e:{a & 0x7f:02x}:{b:02x}:{c:02x}", src_mac, 0x0800, ip(17, group, udp(1000, 2000)))] * n


def capture(path: Path, frames: list[bytes]) -> Path:
    path.write_bytes(b"".join(struct.pack("!I", len(f)) + f for f in frames))
    return path


def run(binary: Path, *args: str):
    return subprocess.run([str(binary), *args], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)


def listen(binary: Path, tmp_path: Path, frames: list[bytes]) -> dict:
    done = run(binary, "--from-file", str(capture(tmp_path / "c.bin", frames)))
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout)


def klass(binary: Path, tmp_path: Path, frame: bytes) -> str:
    out = listen(binary, tmp_path, [frame])
    got = [k for k, v in out["classes"].items() if v]
    assert len(got) == 1 and out["classes"][got[0]] == 1 and out["sampled"] == 1, out["classes"]
    return got[0]


# --- the classifier: ethertypes and the IPv4 checks -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("et, want", [
    (0x05FF, "l2ctl"), (0x0600, "other"), (0x0000, "l2ctl"), (0x0842, "l2ctl"), (0x0843, "other"), (0x8808, "l2ctl"), (0x8809, "other"),
    (0x88CC, "lldp"), (0x88CD, "other"), (0x86DD, "ipv6"), (0x86DE, "other"), (0x0806, "arp"), (0x0807, "other"), (0x8035, "other"),
])
def test_each_ethertype_threshold(binary, tmp_path, et, want):
    assert klass(binary, tmp_path, eth(BCAST, SRC, et, b"\0" * 30)) == want


def test_the_ipv4_header_checks_each_by_itself(binary, tmp_path):
    ok = eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50", b"\0" * 20))
    assert klass(binary, tmp_path, ok) == "unicast_other"
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50", b"\0" * 20, ver=6))) == "other"          # version
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50", b"\0" * 20, ver=5))) == "other"
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50", b"\0" * 20, ihl=4))) == "other"           # header length < 20
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50", b"\0" * 20, ihl=6))) == "unicast_other"   # with options
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50")[:19])) == "other"                         # m < 20
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50"))) == "unicast_other"                      # m == 20


def test_a_frame_of_11_12_13_14_bytes(binary, tmp_path):
    frame = eth(BCAST, SRC, 0x0806, b"\0" * 10)
    short = listen(binary, tmp_path, [frame[:11]])
    assert short["sampled"] == 1 and short["classes"]["other"] == 1 and short["macs"] == []
    twelve = listen(binary, tmp_path, [frame[:12]])
    assert twelve["classes"]["other"] == 1 and twelve["macs"] == [{"mac": SRC, "n": 1}]
    thirteen = listen(binary, tmp_path, [frame[:13]])
    assert thirteen["classes"]["other"] == 1 and thirteen["macs"] == [{"mac": SRC, "n": 1}]
    fourteen = listen(binary, tmp_path, [frame[:14]])
    assert fourteen["classes"]["arp"] == 1


def test_a_tag_is_skipped_only_when_it_is_whole(binary, tmp_path):
    tagged = mac(BCAST) + mac(SRC) + struct.pack("!HHH", 0x8100, 5, 0x0806)
    assert len(tagged) == 18 and klass(binary, tmp_path, tagged) == "arp"
    assert klass(binary, tmp_path, tagged[:17]) == "other"
    ip_tagged = mac(UNI) + mac(SRC) + struct.pack("!HHH", 0x8100, 5, 0x0800) + ip(6, "10.0.0.50", b"\0" * 20)
    assert klass(binary, tmp_path, ip_tagged) == "unicast_other"
    nested = mac(BCAST) + mac(SRC) + struct.pack("!HHH", 0x8100, 5, 0x8100) + b"\0" * 30
    assert klass(binary, tmp_path, nested) == "other"


# --- the classifier: UDP, multicast, wake-on-LAN, the last rules ------------------------------------------------------------------------------


@pytest.mark.parametrize("ports", [(67, 68), (68, 67), (67, 67), (68, 68)])
def test_dhcp_is_any_pair_of_67_and_68(binary, tmp_path, ports):
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", udp(*ports)))) == "dhcp"


@pytest.mark.parametrize("ports", [(67, 53), (53, 68), (69, 67), (68, 69), (66, 67), (1000, 1001), (68, 1000), (1000, 67)])
def test_dhcp_is_not_a_near_miss_of_the_ports(binary, tmp_path, ports):
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", udp(*ports)))) == "unicast_other"


def test_dhcp_needs_udp_and_a_whole_port_pair(binary, tmp_path):
    tcp = ip(6, "10.0.0.50", udp(67, 68))
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, tcp)) == "unicast_other"
    four = struct.pack("!HH", 67, 68)
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", four))) == "dhcp"
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", four[:3]))) == "unicast_other"
    with_options = ip(17, "10.0.0.50", four, ihl=6)
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, with_options)) == "dhcp"
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", four, ihl=6)[:-1])) == "unicast_other"


@pytest.mark.parametrize("dst, want", [
    ("223.255.255.255", "unicast_other"), ("224.0.0.0", "mcast_ip"), ("224.0.0.1", "mcast_ip"), ("239.255.255.255", "mcast_ip"),
    ("240.0.0.0", "unicast_other"), ("255.255.255.255", "unicast_other"),
])
def test_the_multicast_range_is_224_to_239(binary, tmp_path, dst, want):
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(6, dst, b"\0" * 20))) == want


def test_the_order_of_the_rules(binary, tmp_path):
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(2, "239.1.1.1", igmp(0x16)))) == "igmp"                       # IGMP before multicast
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "239.1.1.1", udp(67, 68)))) == "dhcp"                      # DHCP before multicast
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "239.1.1.1", udp(1000, 9)))) == "mcast_ip"                 # multicast before WoL
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "10.0.0.255", udp(68, 67)))) == "dhcp"                     # DHCP before WoL/bcast


def test_wake_on_lan_is_a_udp_broadcast_to_port_9_and_nothing_else(binary, tmp_path):
    wol = eth(BCAST, SRC, 0x0800, ip(17, "255.255.255.255", udp(40000, 9, b"\xff" * 102)))
    assert klass(binary, tmp_path, wol) == "wol"
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "255.255.255.255", udp(9, 9)))) == "wol"
    assert klass(binary, tmp_path, eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", udp(40000, 9)))) == "unicast_other"
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "255.255.255.255", udp(40000, 7)))) == "bcast_ip"
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "255.255.255.255", udp(9, 40000)))) == "bcast_ip"
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(6, "255.255.255.255", udp(40000, 9)))) == "bcast_ip"
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "255.255.255.255", udp(40000, 10)))) == "bcast_ip"
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, ip(17, "255.255.255.255", udp(40000, 8)))) == "bcast_ip"


def test_the_broadcast_address_is_all_six_bytes(binary, tmp_path):
    body = ip(6, "10.0.0.255", b"\0" * 20)
    assert klass(binary, tmp_path, eth(BCAST, SRC, 0x0800, body)) == "bcast_ip"
    for i in range(6):
        near = bytearray(mac(BCAST))
        near[i] = 0xFE
        want = "unicast_other" if i == 0 else "other"                       # a first byte of 0xfe has no multicast bit
        assert klass(binary, tmp_path, bytes(near) + mac(SRC) + struct.pack("!H", 0x0800) + body) == want, i


def test_the_last_three_rules_follow_the_destination_mac(binary, tmp_path):
    body = ip(6, "10.0.0.50", b"\0" * 20)
    assert klass(binary, tmp_path, eth("02:00:00:00:00:01", SRC, 0x0800, body)) == "unicast_other"
    assert klass(binary, tmp_path, eth("00:00:00:00:00:01", SRC, 0x0800, body)) == "unicast_other"
    assert klass(binary, tmp_path, eth("03:00:00:00:00:01", SRC, 0x0800, body)) == "other"
    assert klass(binary, tmp_path, eth("01:00:5e:00:00:01", SRC, 0x0800, body)) == "other"
    assert klass(binary, tmp_path, eth("33:33:00:00:00:01", SRC, 0x0800, body)) == "other"


def test_a_cut_frame_is_not_completed_from_what_the_previous_record_left_in_the_buffer(binary, tmp_path):
    """The reader reuses one buffer: a classifier that reads a byte past the end of a short frame sees the bytes of the frame before it."""
    four = struct.pack("!HH", 67, 68)
    dhcp = eth(UNI, SRC, 0x0800, ip(17, "10.0.0.50", four))
    got = listen(binary, tmp_path, [dhcp, dhcp[:-1]])
    assert (got["classes"]["dhcp"], got["classes"]["unicast_other"]) == (1, 1)                       # the UDP header cut at 3 bytes
    arp = eth(BCAST, SRC, 0x0806, b"\0" * 28)
    got = listen(binary, tmp_path, [arp, arp[:13]])
    assert (got["classes"]["arp"], got["classes"]["other"]) == (1, 1)                                # 13 bytes: no ethertype yet
    tagged = mac(BCAST) + mac(SRC) + struct.pack("!HHH", 0x8100, 5, 0x0806) + b"\0" * 28
    got = listen(binary, tmp_path, [tagged, tagged[:17]])
    assert (got["classes"]["arp"], got["classes"]["other"]) == (1, 1)                                # a tag with its last byte missing
    uni = eth(UNI, SRC, 0x0800, ip(6, "10.0.0.50", b"\0" * 20))
    got = listen(binary, tmp_path, [uni, uni[:33]])
    assert (got["classes"]["unicast_other"], got["classes"]["other"]) == (1, 1)                      # an IP header of 19 bytes
    got = listen(binary, tmp_path, [query(), query()[:14 + 27]])
    assert got["igmp"]["queries"] == 1                                                               # an IGMP header of 7 bytes


# --- IGMP -----------------------------------------------------------------------------------------------------------------------------------


def igmp_of(binary: Path, tmp_path: Path, frames: list[bytes]) -> dict:
    return listen(binary, tmp_path, frames)["igmp"]


def test_every_header_check_of_a_query_one_at_a_time(binary, tmp_path):
    good = query()
    assert igmp_of(binary, tmp_path, [good])["queries"] == 1
    cases = {
        "ethertype": eth("01:00:5e:00:00:01", SRC, 0x86DD, ip(2, "224.0.0.1", igmp(0x11))),
        "version": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11), ver=6)),
        "protocol": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(1, "224.0.0.1", igmp(0x11))),
        "ihl 4": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11), ihl=4)),
        "7 bytes of igmp": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11)[:7])),
        "length field 27": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11), total=27)),
        "no bytes after the ip header": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1")),
        "length field 28 but 7 bytes there": eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11)[:7], total=28)),
    }
    for name, frame in cases.items():
        assert igmp_of(binary, tmp_path, [frame])["queries"] == 0, name
    exact = eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11), total=28))
    assert igmp_of(binary, tmp_path, [exact])["queries"] == 1                                                           # length field 28: enough


def test_a_header_with_options_has_its_igmp_after_them(binary, tmp_path):
    got = igmp_of(binary, tmp_path, [query(ihl=6, src="10.9.9.9")])
    assert got["queries"] == 1 and got["general"] == 1 and got["sources"] == ["10.9.9.9"]
    assert igmp_of(binary, tmp_path, [query(ihl=6, group="239.1.2.3")])["group"] == 1


def test_a_tagged_query_is_counted(binary, tmp_path):
    got = igmp_of(binary, tmp_path, [query(vlan=True, v3=True)])
    assert got["queries"] == 1 and got["versions"] == [3]


def test_a_tagged_query_cut_one_byte_short_is_not_counted(binary, tmp_path):
    tagged = mac("01:00:5e:00:00:01") + mac(SRC) + struct.pack("!HHH", 0x8100, 5, 0x0800) + ip(2, "224.0.0.1", igmp(0x11)[:7], total=28)
    assert igmp_of(binary, tmp_path, [tagged])["queries"] == 0
    assert igmp_of(binary, tmp_path, [query(vlan=True)])["queries"] == 1


def test_general_and_group_queries_are_told_by_the_group_address(binary, tmp_path):
    got = igmp_of(binary, tmp_path, [query(), query(group="239.84.82.1"), query(group="0.0.0.1"), query(group="1.0.0.0")])
    assert (got["queries"], got["general"], got["group"]) == (4, 1, 3)


@pytest.mark.parametrize("kw, want", [
    ({"resp": 0}, [1]), ({"resp": 100}, [2]), ({"resp": 1}, [2]), ({"resp": 0, "v3": True}, [3]), ({"resp": 100, "v3": True}, [3]),
])
def test_the_version_of_a_query(binary, tmp_path, kw, want):
    assert igmp_of(binary, tmp_path, [query(**kw)])["versions"] == want


def test_a_query_of_11_bytes_is_not_v3_and_one_of_12_is(binary, tmp_path):
    body = lambda extra: eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11, "0.0.0.0", 100, extra)))   # noqa: E731
    assert igmp_of(binary, tmp_path, [body(b"\0\0\0")])["versions"] == [2]                                              # 11 bytes
    assert igmp_of(binary, tmp_path, [body(b"\0\0\0\0")])["versions"] == [3]                                            # 12 bytes
    assert igmp_of(binary, tmp_path, [body(b"\0\0\0\0\0")])["versions"] == [3]


@pytest.mark.parametrize("mix, want", [
    ({(0, False)}, [1]), ({(100, False)}, [2]), ({(0, True)}, [3]), ({(0, False), (100, False)}, [1, 2]), ({(0, False), (0, True)}, [1, 3]),
    ({(100, False), (0, True)}, [2, 3]), ({(0, False), (100, False), (0, True)}, [1, 2, 3]),
])
def test_the_versions_seen_are_written_in_order_with_commas(binary, tmp_path, mix, want):
    frames = [query(resp=r, v3=v) for r, v in sorted(mix)]
    got = listen(binary, tmp_path, frames)
    assert got["igmp"]["versions"] == want
    raw = run(binary, "--from-file", str(capture(tmp_path / "c.bin", frames))).stdout
    assert '"versions":[' + ",".join(map(str, want)) + "]" in raw


def test_the_sources_are_distinct_four_at_most_and_in_the_order_they_came(binary, tmp_path):
    frames = [query(src="10.0.0.1"), query(src="10.0.0.2"), query(src="10.0.0.1"), query(src="192.168.7.250"), query(src="10.0.0.2")]
    assert igmp_of(binary, tmp_path, frames)["sources"] == ["10.0.0.1", "10.0.0.2", "192.168.7.250"]
    five = [query(src=f"10.0.0.{n}") for n in range(1, 6)]
    got = igmp_of(binary, tmp_path, five)
    assert got["sources"] == ["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4"] and got["queries"] == 5
    again = igmp_of(binary, tmp_path, five + [query(src="10.0.0.3")])
    assert again["sources"] == ["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.4"]


def test_the_report_and_leave_types_and_only_those(binary, tmp_path):
    """Each type has its own count, so a type counted as another (or one that is dropped) cannot cancel out: 0x12, 0x16 and 0x22 are reports
    (1 + 2 + 4), 0x17 is a leave (8), and every neighbour of those types is neither (16 each)."""
    counts = {0x12: 1, 0x16: 2, 0x22: 4, 0x17: 8, 0x13: 16, 0x30: 16, 0x10: 16, 0x15: 16, 0x21: 16, 0x23: 16, 0x18: 16, 0x14: 16}
    frames = [[eth(BCAST, SRC, 0x0800, ip(2, "224.0.0.22", igmp(k, "239.1.1.1")))] * n for k, n in counts.items()]
    got = listen(binary, tmp_path, [f for fs in frames for f in fs])
    assert (got["igmp"]["queries"], got["igmp"]["reports"], got["igmp"]["leaves"]) == (0, 7, 8)
    assert got["classes"]["igmp"] == sum(counts.values())


def test_a_malformed_query_is_still_an_igmp_frame_in_the_classes_and_a_good_one_ages_to_zero_in_a_file(binary, tmp_path):
    got = listen(binary, tmp_path, [eth("01:00:5e:00:00:01", SRC, 0x0800, ip(2, "224.0.0.1", igmp(0x11)[:7])), query()])
    assert got["classes"]["igmp"] == 2 and got["igmp"]["queries"] == 1 and got["igmp"]["last_query_age_s"] == 0


# --- the tables -----------------------------------------------------------------------------------------------------------------------------


def test_groups_with_the_same_count_keep_the_order_they_came_in(binary, tmp_path):
    frames = mcast("239.0.0.3") + mcast("239.0.0.1", n=2) + mcast("239.0.0.2", n=2) + mcast("239.0.0.4")
    got = listen(binary, tmp_path, frames)
    assert got["groups"] == [{"group": "239.0.0.1", "n": 2}, {"group": "239.0.0.2", "n": 2}, {"group": "239.0.0.3", "n": 1},
                             {"group": "239.0.0.4", "n": 1}]


@pytest.mark.parametrize("distinct, more", [(1, 0), (8, 0), (9, 1), (16, 8), (17, 9), (30, 22)])
def test_the_groups_that_are_not_listed_are_counted(binary, tmp_path, distinct, more):
    frames = [f for n in range(distinct) for f in mcast(f"239.0.1.{n + 1}")]
    got = listen(binary, tmp_path, frames)
    assert len(got["groups"]) == min(8, distinct) and got["groups_more"] == more and got["classes"]["mcast_ip"] == distinct


def test_a_known_group_is_counted_when_the_table_is_full_and_a_new_one_is_not_kept(binary, tmp_path):
    frames = [f for n in range(16) for f in mcast(f"239.0.1.{n + 1}")] + mcast("239.0.1.1", n=4) + mcast("239.0.9.9", n=3)
    got = listen(binary, tmp_path, frames)
    assert got["groups"][0] == {"group": "239.0.1.1", "n": 5} and got["groups_more"] == 3 + 8       # 3 frames of the new group, 8 kept but not listed
    assert all(g["group"] != "239.0.9.9" for g in got["groups"])


def test_the_sixteenth_group_is_kept_and_listed_when_it_is_the_chattiest(binary, tmp_path):
    frames = [f for n in range(15) for f in mcast(f"239.0.1.{n + 1}")] + mcast("239.0.1.16", n=5)
    got = listen(binary, tmp_path, frames)
    assert got["groups"][0] == {"group": "239.0.1.16", "n": 5} and got["groups_more"] == 15 + 1 - 8


def test_the_sixteenth_mac_is_kept_and_listed_when_it_is_the_chattiest(binary, tmp_path):
    frames = [eth(BCAST, f"02:00:00:00:00:{i + 1:02x}", 0x0806, b"\0" * 28) for i in range(15)]
    frames += [eth(BCAST, "02:00:00:00:00:10", 0x0806, b"\0" * 28)] * 5
    got = listen(binary, tmp_path, frames)
    assert got["macs"][0] == {"mac": "02:00:00:00:00:10", "n": 5} and got["macs_more"] == 15 + 1 - 4


def test_the_chattiest_macs_are_four_and_the_rest_are_counted_in_macs_more(binary, tmp_path):
    times = {0: 5, 1: 3, 2: 2}                                      # the other 17 say it once
    frames = []
    for i in range(20):
        frames += [eth(BCAST, f"02:00:00:00:00:{i + 1:02x}", 0x0806, b"\0" * 28)] * times.get(i, 1)
    got = listen(binary, tmp_path, frames)
    assert got["macs"] == [{"mac": "02:00:00:00:00:01", "n": 5}, {"mac": "02:00:00:00:00:02", "n": 3},
                           {"mac": "02:00:00:00:00:03", "n": 2}, {"mac": "02:00:00:00:00:04", "n": 1}]
    assert got["macs_more"] == 4 + (16 - 4)                         # 4 frames of the machines that did not fit, and 12 kept but not listed


def test_a_known_mac_is_counted_when_the_table_is_full(binary, tmp_path):
    frames = [eth(BCAST, f"02:00:00:00:00:{i + 1:02x}", 0x0806, b"\0" * 28) for i in range(16)]
    frames += [eth(BCAST, "02:00:00:00:00:01", 0x0806, b"\0" * 28)] * 5 + [eth(BCAST, "02:00:00:00:00:ff", 0x0806, b"\0" * 28)] * 2
    got = listen(binary, tmp_path, frames)
    assert got["macs"][0] == {"mac": "02:00:00:00:00:01", "n": 6}
    assert got["macs_more"] == 2 + (16 - 4)                          # 2 frames of the one that did not fit, 12 kept but not listed


def test_macs_with_the_same_count_keep_the_order_they_came_in(binary, tmp_path):
    frames = [eth(BCAST, f"02:00:00:00:00:0{i}", 0x0806, b"\0" * 28) for i in (5, 3, 4)]
    got = listen(binary, tmp_path, frames)
    assert [m["mac"][-2:] for m in got["macs"]] == ["05", "03", "04"] and got["macs_more"] == 0


# --- the whole line and the reader ----------------------------------------------------------------------------------------------------------


def test_the_whole_line_for_one_small_capture_byte_for_byte(binary, tmp_path):
    frames = [query(src="10.1.2.3"), eth(BCAST, "02:00:00:00:00:09", 0x0806, b"\0" * 28)] + mcast("239.5.6.7", n=2)
    done = run(binary, "--from-file", str(capture(tmp_path / "c.bin", frames)))
    assert done.returncode == 0
    assert done.stdout == (
        '{"v":1,"iface":"file","window_s":0,"promisc":false,'
        '"igmp":{"queries":1,"general":1,"group":0,"reports":0,"leaves":0,"versions":[2],"sources":["10.1.2.3"],"last_query_age_s":0},'
        '"passed":null,"kernel_drops":null,'
        '"sampled":4,"classes":{"arp":1,"dhcp":0,"wol":0,"igmp":1,"lldp":0,"l2ctl":0,"bcast_ip":0,"mcast_ip":2,"ipv6":0,"unicast_other":0,"other":0},'
        '"groups":[{"group":"239.5.6.7","n":2}],"groups_more":0,'
        '"macs":[{"mac":"00:11:22:33:44:55","n":3},{"mac":"02:00:00:00:00:09","n":1}],"macs_more":0,"joined":[]}\n')


def test_an_empty_capture_has_the_quiet_line(binary, tmp_path):
    done = run(binary, "--from-file", str(capture(tmp_path / "c.bin", [])))
    assert '"igmp":{"queries":0,"general":0,"group":0,"reports":0,"leaves":0,"versions":[],"sources":[],"last_query_age_s":null}' in done.stdout
    assert '"groups":[],"groups_more":0,"macs":[],"macs_more":0,"joined":[]}\n' in done.stdout


def test_the_record_reader(binary, tmp_path):
    frame = eth(BCAST, SRC, 0x0806, b"\0" * 28)
    path = tmp_path / "c.bin"
    path.write_bytes(struct.pack("!I", 0) + struct.pack("!I", len(frame)) + frame)
    got = json.loads(run(binary, "--from-file", str(path)).stdout)
    assert got["sampled"] == 2 and got["classes"]["other"] == 1 and got["classes"]["arp"] == 1                      # a record of 0 bytes is a frame
    big = eth(BCAST, SRC, 0x0806, b"\0" * (2048 - 14))
    path.write_bytes(struct.pack("!I", 2048) + big + struct.pack("!I", len(frame)) + frame)
    assert json.loads(run(binary, "--from-file", str(path)).stdout)["sampled"] == 2                                 # 2048 is read
    big = eth(BCAST, SRC, 0x0806, b"\0" * (2049 - 14))
    path.write_bytes(struct.pack("!I", 2049) + big + struct.pack("!I", len(frame)) + frame)
    assert json.loads(run(binary, "--from-file", str(path)).stdout)["sampled"] == 0                                 # 2049 stops the read
    path.write_bytes(struct.pack("!I", len(frame)) + frame + b"\x00\x00\x00")
    assert json.loads(run(binary, "--from-file", str(path)).stdout)["sampled"] == 1                                 # a cut length
    path.write_bytes(struct.pack("!I", len(frame)) + frame[:-1])
    assert json.loads(run(binary, "--from-file", str(path)).stdout)["sampled"] == 0                                 # a cut record


@pytest.mark.parametrize("length", [0x01000000, 0x00010000, 0x00000801, 0xFFFFFFFF])
def test_a_length_above_2048_ends_the_read_whatever_byte_holds_it(binary, tmp_path, length):
    """What follows the length is a whole 256-byte frame, so a length that is read with a byte in the wrong place (65536 read as 256) would
    find a record to read."""
    frame = eth(BCAST, SRC, 0x0806, b"\0" * 28).ljust(256, b"\0")
    path = tmp_path / "c.bin"
    path.write_bytes(struct.pack("!I", length) + frame * 3)
    assert json.loads(run(binary, "--from-file", str(path)).stdout)["sampled"] == 0


def test_a_length_is_read_as_four_bytes_big_endian(binary, tmp_path):
    frame = eth(BCAST, SRC, 0x0806, b"\0" * 28)
    path = tmp_path / "c.bin"
    path.write_bytes(b"\x00\x00\x01\x00" + b"\0" * 256 + b"\x00\x00\x00" + bytes([len(frame)]) + frame)
    assert json.loads(run(binary, "--from-file", str(path)).stdout)["sampled"] == 2


# --- the request ------------------------------------------------------------------------------------------------------------------------------


def error_of(binary: Path, *args: str) -> tuple[int, str]:
    done = run(binary, *args)
    return done.returncode, done.stdout


@pytest.mark.parametrize("args, text", [
    (("nosuch0", "5"), "no such interface"),
    (("e/th0", "5"), "bad interface name"),
    (("lo ", "5"), "bad interface name"),
    (("lo;", "5"), "bad interface name"),
    (("lo", "0"), "seconds must be 1..600"),
    (("lo", "601"), "seconds must be 1..600"),
    (("lo", "-1"), "seconds must be 1..600"),
    (("lo", "abc"), "seconds must be 1..600"),
    (("lo", "99999"), "seconds must be 1..600"),
])
def test_each_bad_request_says_what_is_wrong_in_rc_3(binary, args, text):
    assert error_of(binary, *args) == (3, '{"error":"' + text + '"}\n')


def test_a_missing_capture_is_the_system_text_in_rc_3(binary, tmp_path):
    assert error_of(binary, "--from-file", str(tmp_path / "none")) == (3, '{"error":"No such file or directory"}\n')


@pytest.mark.parametrize("args", [(), ("lo",), ("lo", "5", "--noise"), ("lo", "5", "--promisc", "x"), ("lo", "5", "--Promisc"), ("--from-file",),
                                  ("--from-file", "a", "b")])
def test_the_usage_is_on_stderr_in_rc_2(binary, args):
    done = run(binary, *args)
    assert done.returncode == 2 and done.stdout == "" and done.stderr == "usage: imagesrv-netwatch <iface> <seconds> [--promisc] | --from-file <path>\n"


@pytest.mark.parametrize("name", ["a", "A", "z", "Z", "0", "9", "a.b", "a_b", "a-b"])
def test_an_interface_name_may_hold_letters_digits_dot_underscore_dash(binary, name):
    assert error_of(binary, name, "5") == (3, '{"error":"no such interface"}\n')


@pytest.mark.parametrize("name", ["a b", "a/b", "a:b", "a@b", "a`b", "a[b", "a{b", "a\x7fb", "aéb", "a'b", 'a"b', "a\\b", "a,b", "a+b"])
def test_an_interface_name_with_anything_else_is_refused(binary, name):
    assert error_of(binary, name, "5") == (3, '{"error":"bad interface name"}\n')


# --- the sockets, in a namespace of its own -----------------------------------------------------------------------------------------------

HELPER = textwrap.dedent(r'''
    import json, socket, struct, subprocess, sys, time
    binary = sys.argv[1]
    out = {}

    def sh(*cmd):
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, capture_output=True)

    OWN = "02:11:22:33:44:55"
    sh("mount", "-t", "sysfs", "sysfs", "/sys")                  # /sys must show this namespace's interfaces (the tool reads the address there)
    for knob in ("all", "default"):                              # no IPv6 chatter of the kernel's own in a window that should be quiet
        with open(f"/proc/sys/net/ipv6/conf/{knob}/disable_ipv6", "w") as fh:
            fh.write("1")
    sh("ip", "link", "add", "nw0", "type", "veth", "peer", "name", "nw1")
    sh("ip", "link", "set", "nw0", "address", OWN)
    sh("ip", "link", "set", "nw0", "up")
    sh("ip", "link", "set", "nw1", "up")
    time.sleep(0.5)
    tx = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)        # sends from the far end of the pair: arrives on nw0 as heard traffic
    tx.bind(("nw1", 0))
    own_tx = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)    # sends from nw0 itself: an outgoing frame on the listened interface
    own_tx.bind(("nw0", 0))

    def mac(t):
        return bytes.fromhex(t.replace(":", ""))

    def eth(dst, src, et, payload=b""):
        return mac(dst) + mac(src) + struct.pack("!H", et) + payload

    def ip(proto, dst, payload=b"", src="10.0.0.9"):
        return struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), 0, 0, 1, proto, 0, socket.inet_aton(src), socket.inet_aton(dst)) + payload

    def udp(sport, dport, body=b"\0" * 8):
        return struct.pack("!HHHH", sport, dport, 8 + len(body), 0) + body

    def igmp(kind, group="0.0.0.0", resp=100, extra=b""):
        return struct.pack("!BBH4s", kind, resp, 0, socket.inet_aton(group)) + extra

    def run(*args, send=None, at=0.4):
        t0 = time.time()
        p = subprocess.Popen([binary, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        if send is not None:
            time.sleep(at)
            send()
        o, e = p.communicate(timeout=60)
        return {"rc": p.returncode, "out": o.decode(), "err": e.decode(), "took": time.time() - t0}

    A, B, C, D = "02:aa:00:00:00:01", "02:aa:00:00:00:02", "02:aa:00:00:00:03", "02:aa:00:00:00:04"
    QMAC = "01:00:5e:00:00:01"

    def vary(i):
        b = bytearray(mac(OWN))
        b[i] ^= 0x10
        return ":".join("%02x" % x for x in b)

    def traffic():
        frames = [
            eth(QMAC, A, 0x0800, ip(2, "224.0.0.1", igmp(0x11), src="10.1.1.1")),                                # general v2 query
            eth(QMAC, A, 0x0800, ip(2, "224.0.0.1", igmp(0x11, "239.1.2.3"), src="10.1.1.2")),                   # group query
            eth(QMAC, A, 0x0800, ip(2, "224.0.0.1", igmp(0x11, "0.0.0.0", 100, b"\x02\x7d\x00\x00"), src="10.1.1.1")),   # v3, same source
            eth("01:00:5e:00:00:16", B, 0x0800, ip(2, "224.0.0.22", igmp(0x16, "239.1.2.3"))),                    # report
            eth("01:00:5e:00:00:02", B, 0x0800, ip(2, "224.0.0.2", igmp(0x17, "239.1.2.3"))),                     # leave
        ]
        frames += [eth("01:00:5e:01:02:03", C, 0x0800, ip(17, "239.1.2.3", udp(1000, 2000)))] * 3
        frames += [eth("01:00:5e:09:09:09", C, 0x0800, ip(17, "239.9.9.9", udp(1000, 2000)))]
        frames += [eth("ff:ff:ff:ff:ff:ff", D, 0x0806, b"\0" * 28)]
        frames += [eth("02:00:00:00:00:77", D, 0x0800, ip(6, "10.0.0.77", b"\0" * 20))]
        # six frames to an address that differs from ours in one byte, six from one: all heard; one to us and one from us: neither
        frames += [eth(vary(i), D, 0x0806, b"\0" * 28) for i in range(6)]
        frames += [eth("ff:ff:ff:ff:ff:ff", vary(i), 0x0806, b"\0" * 28) for i in range(6)]
        frames += [eth(OWN, D, 0x0806, b"\0" * 28)] * 5
        frames += [eth("ff:ff:ff:ff:ff:ff", OWN, 0x0806, b"\0" * 28)] * 4
        for f in frames:
            tx.send(f)
        # one query that this machine sends: heard by the second socket, ignored by the IGMP one
        own_tx.send(eth(QMAC, D, 0x0800, ip(2, "224.0.0.1", igmp(0x11), src="10.7.7.7")))

    def flags():
        with open("/sys/class/net/nw0/flags") as fh:
            return int(fh.read(), 16)

    seen = {}
    out["empty"] = run("nw0", "1", send=lambda: seen.__setitem__("plain", flags()))
    out["promisc"] = run("nw0", "1", "--promisc", send=lambda: seen.__setitem__("promisc", flags()))
    out["flags"] = seen
    out["traffic"] = run("nw0", "2", send=traffic)

    def flood():
        f = eth("ff:ff:ff:ff:ff:ff", C, 0x0806, b"\0" * 28)
        for i in range(8000):
            tx.send(f)
            if i % 40 == 39:
                time.sleep(0.002)

    out["flood"] = run("nw0", "4", send=flood, at=0.3)

    # the groups this machine has joined, per interface: twenty on nw0 (listed up to sixteen), the one every interface has on lo
    sh("ip", "addr", "add", "10.9.9.1/24", "dev", "nw0")
    sh("ip", "link", "set", "lo", "up")
    members = []
    for i in range(20):
        m = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        m.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton("239.7.7.%d" % (i + 1)) + socket.inet_aton("10.9.9.1"))
        members.append(m)
    out["joined_nw0"] = run("nw0", "1")
    out["joined_lo"] = run("lo", "1")
    cap = binary + ".cap"
    with open(cap, "wb") as fh:
        fh.write(struct.pack("!I", 42) + eth("ff:ff:ff:ff:ff:ff", D, 0x0806, b"\0" * 28))
    out["file_with_groups_joined"] = run("--from-file", cap)
    print(json.dumps(out))
''')


@pytest.fixture(scope="module")
def ns_run(binary, tmp_path_factory):
    work = tmp_path_factory.mktemp("nwns")
    helper = work / "helper.py"
    helper.write_text(HELPER, encoding="utf-8")
    got = subprocess.run(["unshare", "-Urnm", sys.executable, str(helper), str(binary)], capture_output=True, text=True, timeout=240,
                         stdin=subprocess.DEVNULL)
    assert got.returncode == 0, (got.stdout[-500:], got.stderr[-800:])
    return json.loads(got.stdout.strip().splitlines()[-1])


@needs_ns
def test_a_window_with_nothing_in_it_is_a_whole_line_of_zeros_that_lasted_the_window(ns_run):
    r = ns_run["empty"]
    assert r["rc"] == 0 and 0.9 <= r["took"] < 3
    got = json.loads(r["out"])
    assert (got["v"], got["iface"], got["window_s"], got["promisc"]) == (1, "nw0", 1, False)
    assert got["passed"] == 0 and got["kernel_drops"] == 0 and got["sampled"] == 0
    assert got["igmp"]["queries"] == 0 and got["igmp"]["last_query_age_s"] is None and sum(got["classes"].values()) == 0
    assert got["joined"] == ["224.0.0.1"]


@needs_ns
def test_promisc_is_accepted_and_said(ns_run):
    got = json.loads(ns_run["promisc"]["out"])
    assert ns_run["promisc"]["rc"] == 0 and got["promisc"] is True and got["window_s"] == 1


@needs_ns
def test_the_igmp_socket_counts_each_query_once_and_the_window_ages_the_last_one(ns_run):
    r = ns_run["traffic"]
    assert r["rc"] == 0
    got = json.loads(r["out"])["igmp"]
    assert (got["queries"], got["general"], got["group"], got["reports"], got["leaves"]) == (3, 2, 1, 1, 1)
    assert got["versions"] == [2, 3] and got["sources"] == ["10.1.1.1", "10.1.1.2"]
    assert got["last_query_age_s"] == 1                                    # sent 0.4 s into a 2 s window: 1.6 s before the end


@needs_ns
def test_the_second_socket_leaves_out_what_is_to_or_from_this_machine_and_classes_the_rest(ns_run):
    got = json.loads(ns_run["traffic"]["out"])
    # 24 frames heard: 13 ARP (one broadcast from D and 12 that differ from this machine's address in one byte, to it or from it), 6 IGMP (the 5
    # from the far end and the query this machine sent), 4 multicast, 1 unicast; and 9 that never passed the filter (5 to this machine's address,
    # 4 from it)
    assert got["classes"] == {"arp": 13, "dhcp": 0, "wol": 0, "igmp": 6, "lldp": 0, "l2ctl": 0, "bcast_ip": 0, "mcast_ip": 4, "ipv6": 0,
                              "unicast_other": 1, "other": 0}
    assert got["sampled"] == got["passed"] == 24 and got["kernel_drops"] == 0
    assert got["groups"] == [{"group": "239.1.2.3", "n": 3}, {"group": "239.9.9.9", "n": 1}]
    assert got["macs"] == [{"mac": "02:aa:00:00:00:04", "n": 9}, {"mac": "02:aa:00:00:00:03", "n": 4}, {"mac": "02:aa:00:00:00:01", "n": 3},
                           {"mac": "02:aa:00:00:00:02", "n": 2}]
    assert got["macs_more"] == 6                                            # the six one-byte variants of this machine's address, kept but not listed
    assert got["joined"] == ["224.0.0.1"]                                   # read from /proc/net/igmp, in the right byte order


@needs_ns
def test_a_flood_is_read_to_4000_frames_and_the_rest_is_only_counted_by_the_kernel(ns_run):
    r = ns_run["flood"]
    got = json.loads(r["out"])
    assert r["rc"] == 0 and got["sampled"] == 4000 and got["classes"]["arp"] == 4000
    assert got["passed"] > 4000


@needs_ns
def test_promisc_is_set_on_the_interface_while_the_tool_listens_with_it_and_only_then(ns_run):
    plain, promisc = ns_run["flags"]["plain"], ns_run["flags"]["promisc"]
    assert not plain & 0x300                                               # neither IFF_PROMISC nor IFF_ALLMULTI
    assert promisc & 0x100 and not promisc & 0x200


@needs_ns
def test_the_joined_groups_are_those_of_the_interface_listened_to_sixteen_at_most(ns_run):
    nw0 = json.loads(ns_run["joined_nw0"]["out"])["joined"]
    assert len(nw0) == len(set(nw0)) == 16 and all(g == "224.0.0.1" or g.startswith("239.7.7.") for g in nw0)
    assert json.loads(ns_run["joined_lo"]["out"])["joined"] == ["224.0.0.1"]          # lo is interface 1: the first line of its block in /proc/net/igmp
    assert json.loads(ns_run["file_with_groups_joined"]["out"])["joined"] == []        # a capture says nothing of this machine's groups
