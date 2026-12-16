"""#5471: a first IP fragment (MF set, offset 0) is a partial packet, and a partial packet is not full evidence.

`parse_reply` (the rogue DHCP watch) and the kernel filter `_BPF_DHCP` (the same filter feeds the watch and the DHCP
probe) both claim to drop fragments, but their mask was `0x1FFF` (the offset alone), so a first fragment -- MF=1,
offset 0 -- went through and was read as if it were whole. The mask is `0x3FFF` now: MF and offset reject, DF (0x4000)
is not a fragment.

No network: real Ethernet frames go through the real `parse_reply` and through the BPF program, run by the small
interpreter that `test_dhcp_probe_2417` already uses.
"""

from __future__ import annotations

import socket
import struct

import pytest
from test_dhcp_probe_2417 import _run_bpf

from server.net import dhcp_host
from server.net import rogue_dhcp as rd

ROGUE_MAC, ROGUE_IP = "02:aa:bb:cc:dd:01", "10.66.0.99"
MF, DF = 0x2000, 0x4000


def reply_frame(flags_frag: int) -> bytes:
    bootp = (bytes([2, 1, 6, 0]) + b"\x11\x22\x33\x44" + bytes(8) + socket.inet_aton("10.66.0.50") + bytes(216)
             + b"\x63\x82\x53\x63" + b"\x35\x01\x02" + b"\xff")
    udp = struct.pack("!HHHH", 67, 68, 8 + len(bootp), 0) + bootp
    packet = (bytes([0x45, 0]) + struct.pack("!H", 20 + len(udp)) + bytes(2) + struct.pack("!H", flags_frag)
              + bytes([64, 17]) + bytes(2) + socket.inet_aton(ROGUE_IP) + socket.inet_aton("255.255.255.255") + udp)
    return b"\xff" * 6 + bytes.fromhex(ROGUE_MAC.replace(":", "")) + b"\x08\x00" + packet


WHOLE = [
    pytest.param(0x0000, id="whole"),
    pytest.param(DF, id="whole-with-DF"),
]
PARTIAL = [
    pytest.param(MF, id="first-fragment-MF-offset-0"),
    pytest.param(MF | DF, id="first-fragment-MF-and-DF"),
    pytest.param(MF | 0x0001, id="middle-fragment"),
    pytest.param(MF | 0x1FFF, id="middle-fragment-max-offset"),
    pytest.param(0x0064, id="last-fragment-offset-only"),
    pytest.param(DF | 0x0064, id="last-fragment-with-DF"),
]


@pytest.mark.parametrize("flags_frag", WHOLE)
def test_a_whole_packet_is_read_as_before(flags_frag):
    assert rd.parse_reply(reply_frame(flags_frag)) == rd.Reply(ROGUE_MAC, ROGUE_IP, "offer")


@pytest.mark.parametrize("flags_frag", PARTIAL)
def test_a_fragment_of_any_kind_is_not_read_as_a_server_reply(flags_frag):
    assert rd.parse_reply(reply_frame(flags_frag)) is None


@pytest.mark.parametrize("flags_frag", WHOLE)
def test_the_kernel_filter_keeps_a_whole_packet(flags_frag):
    assert _run_bpf(dhcp_host._BPF_DHCP, reply_frame(flags_frag)) != 0


@pytest.mark.parametrize("flags_frag", PARTIAL)
def test_the_kernel_filter_drops_a_fragment_of_any_kind(flags_frag):
    assert _run_bpf(dhcp_host._BPF_DHCP, reply_frame(flags_frag)) == 0


def test_the_filter_still_keeps_our_own_discover_and_drops_other_ports():
    assert _run_bpf(dhcp_host._BPF_DHCP, dhcp_host._discover_frame(bytes.fromhex("020000000001"), b"\x11\x22\x33\x44")) != 0
    frame = bytearray(reply_frame(0))
    frame[14 + 20:14 + 24] = struct.pack("!HH", 39000, 39001)
    assert _run_bpf(dhcp_host._BPF_DHCP, bytes(frame)) == 0
