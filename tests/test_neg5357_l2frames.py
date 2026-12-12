"""#5357 -- בקרה שלילית ל-`server/brain/l2frames.py` (#3064, N6/N8): סיווג מסגרת Ethernet שהגיעה לפורט ההפצה. כל מסגרת נבנית כאן בבתים,
והקבוצה שמוחזרת כתובה במפורש, כולל כל גבול אורך (13/14, 17/18, 19/20 ו-`header + 4` בבתים) וכל קוד פרוטוקול וסדר ההכרעות. השוואה מול
`agent/netwatch.c` נשארת בטסט הקיים (`test_l2sense_3064`, `test_netwatch_c_3064`)."""

from __future__ import annotations

import struct

import pytest

from server.brain import l2frames as F

BCAST = b"\xff" * 6
UNI = bytes.fromhex("020000000001")
MCAST_MAC = bytes.fromhex("01005e000001")
SRC = bytes.fromhex("aabbccddeeff")


def ip(proto, dst="10.0.0.9", *, ihl=5, version=4, l4=b"", pad=0):
    first = (version << 4) | ihl
    header = bytes([first, 0, 0, 20 + len(l4), 0, 0, 0, 0, 64, proto, 0, 0]) + bytes([10, 0, 0, 2]) + bytes(int(x) for x in dst.split("."))
    header += b"\x00" * ((ihl * 4) - 20 if ihl > 5 else 0)
    return header + l4 + b"\x00" * pad


def udp(sport, dport):
    return struct.pack("!HHHH", sport, dport, 8, 0)


def eth(etype, payload=b"", *, dst=UNI, vlan=None):
    if vlan is not None:
        return dst + SRC + struct.pack("!HH", 0x8100, vlan) + struct.pack("!H", etype) + payload
    return dst + SRC + struct.pack("!H", etype) + payload


# --- the shape ---------------------------------------------------------------------------------------------------------------------------


def test_the_classes_and_what_counts_as_foreign_traffic():
    assert F.CLASSES == ("arp", "dhcp", "wol", "igmp", "lldp", "l2ctl", "bcast_ip", "mcast_ip", "ipv6", "unicast_other", "other")
    assert F.FOREIGN == ("bcast_ip", "unicast_other", "other")


def test_a_frame_shorter_than_an_ethernet_header_is_other_and_fourteen_bytes_is_enough():
    assert F.classify(b"") == ("other", None)
    assert F.classify(bytes(13)) == ("other", None)
    assert F.classify(eth(0x0806)[:14]) == ("arp", None), "14 bytes is a header"


@pytest.mark.parametrize("etype,group", [
    (0x0806, "arp"), (0x88CC, "lldp"), (0x86DD, "ipv6"), (0x0842, "l2ctl"), (0x8808, "l2ctl"), (0x0000, "l2ctl"), (0x05FF, "l2ctl"),
    (0x0600, "other"), (0x1234, "other"), (0x8847, "other"), (0x0801, "other")])
def test_the_ethertype_alone_decides_these_groups(etype, group):
    assert F.classify(eth(etype, bytes(30))) == (group, None)


def test_a_vlan_tag_is_skipped_only_when_the_inner_header_is_all_there():
    assert F.classify(eth(0x0806, bytes(30), vlan=5)) == ("arp", None)
    assert F.classify(eth(0x88CC, bytes(30), vlan=5)) == ("lldp", None)
    four = eth(0x0806, b"", vlan=5)
    assert len(four) == 18 and F.classify(four) == ("arp", None), "exactly 18 bytes carries the inner type"
    short = four[:17]
    assert F.classify(short) == ("other", None), "17 bytes: the tag is not skipped, 0x8100 is no known type"
    inner = eth(0x0800, ip(2), vlan=5, dst=UNI)
    assert F.classify(inner) == ("igmp", None), "the payload starts after the tag"


# --- IPv4 --------------------------------------------------------------------------------------------------------------------------------


def test_the_ip_header_must_be_there_whole_and_version_four():
    assert F.classify(eth(0x0800, ip(2)[:19])) == ("other", None)
    assert F.classify(eth(0x0800, ip(2))) == ("igmp", None)
    assert F.classify(eth(0x0800, ip(2, version=6))) == ("other", None)
    assert F.classify(eth(0x0800, ip(2, version=5))) == ("other", None)
    assert F.classify(eth(0x0800, ip(2, ihl=4))) == ("other", None), "a header length under 20 is broken"
    assert F.classify(eth(0x0800, ip(2, ihl=6))) == ("igmp", None)


def test_igmp_is_protocol_two_and_nothing_else_is():
    assert F.classify(eth(0x0800, ip(2), dst=BCAST)) == ("igmp", None), "before the broadcast rules"
    assert F.classify(eth(0x0800, ip(1))) == ("unicast_other", None)
    assert F.classify(eth(0x0800, ip(3))) == ("unicast_other", None)


@pytest.mark.parametrize("sport,dport,group", [
    (68, 67, "dhcp"), (67, 68, "dhcp"), (67, 67, "dhcp"), (68, 68, "dhcp"),
    (66, 67, "unicast_other"), (69, 67, "unicast_other"), (67, 66, "unicast_other"), (67, 69, "unicast_other"), (67, 80, "unicast_other")])
def test_dhcp_is_a_udp_frame_between_the_two_dhcp_ports(sport, dport, group):
    assert F.classify(eth(0x0800, ip(17, l4=udp(sport, dport)))) == (group, None)


def test_dhcp_is_recognised_before_multicast_and_broadcast():
    assert F.classify(eth(0x0800, ip(17, "255.255.255.255", l4=udp(68, 67)), dst=BCAST)) == ("dhcp", None)
    assert F.classify(eth(0x0800, ip(17, "224.0.0.1", l4=udp(68, 67)), dst=MCAST_MAC)) == ("dhcp", None)


def test_the_ports_are_read_after_the_header_length_and_only_if_four_bytes_are_there():
    exact = eth(0x0800, ip(17, ihl=5, l4=udp(68, 67)[:4]))
    assert F.classify(exact) == ("dhcp", None), "header + 4 bytes of payload is enough"
    assert F.classify(eth(0x0800, ip(17, ihl=5, l4=udp(68, 67)[:3]))) == ("unicast_other", None), "header + 3: no ports"
    long_header = eth(0x0800, ip(17, ihl=6, l4=udp(68, 67)))
    assert F.classify(long_header) == ("dhcp", None), "ihl 6: the ports are after 24 bytes"
    assert F.classify(eth(0x0800, ip(17, ihl=6, l4=udp(68, 67)[:3]))) == ("unicast_other", None)
    assert F.classify(eth(0x0800, ip(6, l4=udp(68, 67)))) == ("unicast_other", None), "tcp bytes with dhcp ports are not dhcp"


@pytest.mark.parametrize("dst,group,addr", [
    ("224.0.0.1", "mcast_ip", "224.0.0.1"), ("239.255.1.2", "mcast_ip", "239.255.1.2"), ("232.1.2.3", "mcast_ip", "232.1.2.3"),
    ("223.255.255.255", "unicast_other", None), ("240.0.0.1", "unicast_other", None)])
def test_multicast_is_the_class_d_range_exactly_with_the_group_address(dst, group, addr):
    assert F.classify(eth(0x0800, ip(6, dst))) == (group, addr)


def test_a_multicast_destination_wins_over_the_wake_on_lan_port_and_over_broadcast():
    assert F.classify(eth(0x0800, ip(17, "239.1.1.1", l4=udp(1000, 9)), dst=BCAST)) == ("mcast_ip", "239.1.1.1")


def test_wake_on_lan_is_a_broadcast_udp_frame_to_port_nine():
    wol = eth(0x0800, ip(17, "255.255.255.255", l4=udp(40000, 9)), dst=BCAST)
    assert F.classify(wol) == ("wol", None)
    assert F.classify(eth(0x0800, ip(17, "255.255.255.255", l4=udp(9, 40000)), dst=BCAST)) == ("bcast_ip", None), "the source port is not it"
    assert F.classify(eth(0x0800, ip(6, "255.255.255.255", l4=udp(40000, 9)), dst=BCAST)) == ("bcast_ip", None), "tcp is not wol"
    assert F.classify(eth(0x0800, ip(17, "10.0.0.9", l4=udp(40000, 9)), dst=UNI)) == ("unicast_other", None), "not a broadcast"
    assert F.classify(eth(0x0800, ip(17, "10.0.0.9", l4=udp(40000, 9)), dst=MCAST_MAC)) == ("other", None)


def test_the_rest_is_broadcast_unicast_to_someone_else_or_other():
    assert F.classify(eth(0x0800, ip(17, "255.255.255.255", l4=udp(137, 137)), dst=BCAST)) == ("bcast_ip", None)
    assert F.classify(eth(0x0800, ip(6, "10.0.0.9"), dst=UNI)) == ("unicast_other", None)
    assert F.classify(eth(0x0800, ip(6, "10.0.0.9"), dst=MCAST_MAC)) == ("other", None), "a group bit with no multicast address"
    assert F.classify(eth(0x0800, ip(6, "10.0.0.9"), dst=bytes.fromhex("030000000001"))) == ("other", None)
    assert F.classify(eth(0x0800, ip(6, "10.0.0.9"), dst=bytes.fromhex("fe0000000001"))) == ("unicast_other", None), "the low bit is the group bit"


def test_a_broadcast_needs_all_six_bytes_of_ff():
    almost = b"\xff\xff\xff\xff\xff\xfe"
    assert F.classify(eth(0x0800, ip(17, "10.0.0.9", l4=udp(1, 9)), dst=almost)) == ("other", None)


# --- the source ---------------------------------------------------------------------------------------------------------------------------


def test_the_source_address_is_bytes_six_to_twelve_and_none_when_the_frame_is_short():
    assert F.source_mac(eth(0x0806)) == "aa:bb:cc:dd:ee:ff"
    assert F.source_mac(UNI + SRC) == "aa:bb:cc:dd:ee:ff", "exactly 12 bytes"
    assert F.source_mac((UNI + SRC)[:11]) is None
