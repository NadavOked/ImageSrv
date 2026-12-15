"""#5475: `agent/netwatch.c` read ports and an IGMP type out of a later piece of a fragmented IP packet.

A piece that is not the first has no UDP or IGMP header: what follows the IP header is payload. `classify` read two
16-bit "ports" from it (so a piece whose first four bytes happened to be 67/68 was counted as DHCP, and 9 as the
server's wake-on-LAN), and `igmp_note` read its first byte as the IGMP type (0x11 = a query: "there is a querier").
Neither check looked at the flags and the offset of the IP header, and neither of the two kernel filters does either
(A keeps every IGMP packet, B everything that is not to or from this machine).

The fix: `classify` reads ports only when the offset is 0 (the first piece, MF=1, still has the UDP header), and
`igmp_note` ignores any piece (MF or offset: an IGMP message is eight to twelve bytes and is never fragmented, so a
piece is not a query). The Python mirror, `server/brain/l2frames.py`, follows `classify`.

No socket and no namespace: the C binary is built as the project builds C (-O2 -D_FORTIFY_SOURCE=2 -Wall -Werror)
and run with `--from-file` on real Ethernet frames.
"""

from __future__ import annotations

import socket
import struct
import subprocess
from pathlib import Path

import pytest
from test_netwatch_c_3064 import BCAST, ME_NOT, SOURCE, eth, listen, needs_cc, udp

from server.brain import l2frames

MF, DF = 0x2000, 0x4000


def ipv4(proto: int, dst: str, payload: bytes, flags_frag: int = 0, src: str = "10.0.0.9") -> bytes:
    header = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), 0, flags_frag, 1, proto, 0,
                         socket.inet_aton(src), socket.inet_aton(dst))
    return header + payload


def dhcp_frame(flags_frag: int) -> bytes:
    return eth(BCAST, ME_NOT, 0x0800, ipv4(17, "255.255.255.255", udp(68, 67), flags_frag, src="0.0.0.0"))


def wol_frame(flags_frag: int) -> bytes:
    return eth(BCAST, ME_NOT, 0x0800, ipv4(17, "255.255.255.255", udp(40000, 9, b"\xff" * 102), flags_frag))


def piece(first4: bytes, flags_frag: int) -> bytes:
    """A broadcast IPv4/UDP packet whose payload starts with `first4` (the bytes a parser would read as ports)."""
    return eth(BCAST, ME_NOT, 0x0800, ipv4(17, "255.255.255.255", first4 + b"\0" * 28, flags_frag))


def igmp_frame(flags_frag: int, first: bytes = b"\x11\x64\0\0" + bytes(4)) -> bytes:
    return eth("01:00:5e:00:00:01", ME_NOT, 0x0800, ipv4(2, "224.0.0.1", first, flags_frag, src="10.0.0.1"))


@pytest.fixture(scope="module")
def binary(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("build5475") / "imagesrv-netwatch"
    build = subprocess.run(["gcc", "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror", "-o", str(out), str(SOURCE)],
                           capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, check=False)
    assert build.returncode == 0, build.stderr
    return out


def only_class(binary, tmp_path, frame) -> str:
    """The single class `netwatch.c` put the frame in; the Python mirror must say the same."""
    out = listen(binary, tmp_path, [frame])
    counted = [name for name, n in out["classes"].items() if n]
    assert len(counted) == 1 and out["classes"][counted[0]] == 1, out["classes"]
    assert l2frames.classify(frame)[0] == counted[0]
    return counted[0]


# --- classify: ports only from a packet that has a UDP header ---------------------------------------------------

@needs_cc
@pytest.mark.parametrize("flags_frag", [0x0000, DF, MF, MF | DF], ids=["whole", "whole-DF", "first-MF", "first-MF-DF"])
def test_a_packet_with_a_udp_header_is_classified_by_its_ports(binary, tmp_path, flags_frag):
    assert only_class(binary, tmp_path, dhcp_frame(flags_frag)) == "dhcp"
    assert only_class(binary, tmp_path, wol_frame(flags_frag)) == "wol"


@needs_cc
@pytest.mark.parametrize("flags_frag", [MF | 0x0001, MF | 0x00B9, MF | 0x1FFF, 0x0064, DF | 0x0064],
                         ids=["middle-1", "middle-185", "middle-max", "last", "last-DF"])
def test_a_later_piece_is_never_read_for_ports(binary, tmp_path, flags_frag):
    """The payload of a later piece looks like DHCP (68->67) or like WoL (port 9): it is neither, it is broadcast IP."""
    assert only_class(binary, tmp_path, piece(struct.pack("!HH", 68, 67), flags_frag)) == "bcast_ip"
    assert only_class(binary, tmp_path, piece(struct.pack("!HH", 40000, 9), flags_frag)) == "bcast_ip"


@needs_cc
def test_the_same_bytes_in_a_first_piece_are_still_read_for_ports(binary, tmp_path):
    """The control for the test above: the very same payload, offset 0, is DHCP."""
    assert only_class(binary, tmp_path, piece(struct.pack("!HH", 68, 67), 0)) == "dhcp"


@needs_cc
def test_a_later_piece_counts_in_the_class_of_its_addresses(binary, tmp_path):
    unicast = eth("aa:bb:cc:dd:ee:01", ME_NOT, 0x0800, ipv4(17, "10.0.0.50", struct.pack("!HH", 68, 67) + bytes(28), 0x0064))
    group = eth("01:00:5e:54:52:01", ME_NOT, 0x0800, ipv4(17, "239.84.82.1", struct.pack("!HH", 68, 67) + bytes(28), 0x0064))
    assert only_class(binary, tmp_path, unicast) == "unicast_other"
    assert only_class(binary, tmp_path, group) == "mcast_ip"


# --- igmp_note: a piece is not a query --------------------------------------------------------------------------

@needs_cc
@pytest.mark.parametrize("flags_frag", [0x0000, DF], ids=["whole", "whole-DF"])
def test_a_whole_query_is_counted(binary, tmp_path, flags_frag):
    out = listen(binary, tmp_path, [igmp_frame(flags_frag)])
    assert out["igmp"]["queries"] == 1 and out["igmp"]["sources"] == ["10.0.0.1"]


@needs_cc
@pytest.mark.parametrize("flags_frag", [MF, MF | DF, MF | 0x0001, MF | 0x1FFF, 0x0064, DF | 0x0064],
                         ids=["first-MF", "first-MF-DF", "middle-1", "middle-max", "last", "last-DF"])
def test_a_piece_that_looks_like_a_query_is_not_one(binary, tmp_path, flags_frag):
    out = listen(binary, tmp_path, [igmp_frame(flags_frag)])
    assert out["igmp"]["queries"] == 0 and out["igmp"]["sources"] == [] and out["igmp"]["versions"] == []


@needs_cc
def test_a_piece_does_not_hide_a_real_query_that_follows(binary, tmp_path):
    out = listen(binary, tmp_path, [igmp_frame(0x0064), igmp_frame(0)])
    assert out["igmp"]["queries"] == 1
