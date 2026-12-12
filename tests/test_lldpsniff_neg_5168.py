"""#5168 (child #5399) -- `agent/lldpsniff.c`: one LLDP frame to the JSON of the hello (#1048).

`test_lldpsniff.py` has one whole frame, a switch name with bytes outside ASCII, a frame cut at 20 bytes, an empty file and a missing file.
What is asserted here is what those leave open, in `--from-file` mode (frames made here) and, for the socket half, in a user+network namespace
of the test's own (`unshare -Urn`: CAP_NET_RAW over a namespace with a loopback and a veth pair of its own, no root; the tests skip by name where
the kernel or `ip` does not allow it):

* the Ethernet header: untagged, 802.1Q-tagged (18 bytes), a tag cut short, another ethertype, a frame shorter than a header;
* each TLV: the chassis and the port id as a MAC only when the subtype says MAC *and* the length is 7 (anything else is text), the 9-bit length
  (a TLV of 260 bytes and the one after it), the 16-bit TTL (0, 256, 65535, a one-byte TTL ignored), the port description and the system name,
  last one wins, an unknown TLV is skipped by its length, the End TLV stops the parse, a TLV that does not fit is not read, a TLV that fits to
  the last byte is;
* the strings: cut at a NUL, at 199 characters; `switch` is the system name, else the chassis, else null; the JSON escapes (quote, backslash,
  newline, control bytes, DEL, bytes >= 0x80) and the exact text of the whole line;
* the read limit: 2048 bytes of a frame, the byte that ends exactly there and the one after;
* the entry points: no arguments, `--from-file` with no file, an interface that is not there, and -- in the namespace -- a window that ends
  with nothing heard (`waited_s` is the number asked for), a frame that is heard on `lo`, and a timeout of 0 or less meaning the default and
  not "do not wait".

Mutation check (#5360 method, #5168 child #5399): 81 curated one-line mutants of `lldpsniff.c`, each compiled and run alone against this file;
75 are caught (2 of them by a hang) and 6 stay alive, each also alive against `test_lldpsniff.py`. Written down here, not tested around:

* `copy_str` without the `'\0'` break: the destination is a C string, so what follows a NUL is never read back; same bytes out.
* `parse_tlvs` with `n > 2` instead of `n >= 2`: a TLV of exactly two bytes can only be one of length 0, and none of the five fields takes one.
* `skip_eth` with `*n > 14` (a frame of exactly 14 bytes has nothing after the header either way) and with `*n >= 17` for a tag (the
  17-byte frame then reads the 2048-byte buffer past its end, whose stale content decides the answer: `from-file` has one frame per run, so
  the buffer is not under the test's control).
* the 35-second default itself (`DEFAULT_WAIT`): the tests prove only that 0, -5 and text do not mean "do not wait"; a default of 34 or 36
  would need a 35-second test.
* `socket(AF_PACKET, SOCK_RAW, htons(...))` with another protocol: the `bind` that follows sets the protocol again, so the first value is
  never what filters.
* the failures of `socket()`/`bind()`/`poll()`/`recv()` in `sniff` (each is `{"error": ...}` and rc 3), which need a kernel that refuses them.
"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "agent" / "lldpsniff.c"
GCC = shutil.which("gcc") or shutil.which("cc")

pytestmark = requires_native(("gcc", GCC), posix=True, why="lldpsniff.c is built with gcc on Linux")

DST = bytes.fromhex("0180c200000e")
SRC = bytes.fromhex("001122334455")


def _ns_ok() -> bool:
    if sys.platform == "win32" or not shutil.which("unshare"):
        return False
    if not shutil.which("ip"):
        return False
    probe = ("import socket, subprocess; socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0x88CC); "
             "subprocess.run(['ip', 'link', 'add', 'p0', 'type', 'veth', 'peer', 'name', 'p1'], check=True)")
    return subprocess.run(["unshare", "-Urn", sys.executable, "-c", probe], capture_output=True, stdin=subprocess.DEVNULL, timeout=20).returncode == 0


needs_ns = requires_native(("unshare -Urn with an AF_PACKET socket and a veth pair (iproute2)", _ns_ok()), posix=True)


@pytest.fixture(scope="module")
def binary(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("lldp") / "imagesrv-lldpsniff"
    build = subprocess.run([GCC, "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror", "-o", str(out), str(SOURCE)], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return out


def tlv(typ: int, value: bytes) -> bytes:
    assert 0 <= typ <= 127 and len(value) <= 511
    return struct.pack("!H", (typ << 9) | len(value)) + value


def frame(tlvs: bytes, *, vlan: bool = False) -> bytes:
    if vlan:
        return DST + SRC + bytes.fromhex("8100") + b"\x00\x05" + bytes.fromhex("88cc") + tlvs
    return DST + SRC + bytes.fromhex("88cc") + tlvs


def run(binary: Path, tmp_path: Path, data: bytes):
    path = tmp_path / "f.bin"
    path.write_bytes(data)
    got = subprocess.run([str(binary), "--from-file", str(path)], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    return got


def heard(binary: Path, tmp_path: Path, data: bytes) -> dict:
    got = run(binary, tmp_path, data)
    assert got.returncode == 0, got.stdout
    return json.loads(got.stdout)


EMPTY = {"switch": None, "chassis": None, "port": None, "port_desc": None, "ttl": None}


def mac_tlv(typ: int, subtype: int, mac: bytes) -> bytes:
    return tlv(typ, bytes([subtype]) + mac)


# --- the Ethernet header --------------------------------------------------------------------------------------------------------------------


def test_a_vlan_tagged_frame_is_read_after_its_18_bytes(binary, tmp_path):
    body = tlv(5, b"sw-tagged") + tlv(3, b"\x00\x3c") + tlv(0, b"")
    assert heard(binary, tmp_path, frame(body, vlan=True)) == {**EMPTY, "switch": "sw-tagged", "ttl": 60}


def test_a_tag_cut_short_is_not_skipped_and_nothing_is_heard(binary, tmp_path):
    cut = (DST + SRC + bytes.fromhex("8100") + b"\x00\x05" + tlv(5, b"sw-x") + tlv(0, b""))[:17]
    assert len(cut) == 17 and heard(binary, tmp_path, cut) == EMPTY


def test_another_ethertype_is_not_stripped_so_nothing_is_parsed_as_lldp(binary, tmp_path):
    other = DST + SRC + bytes.fromhex("0800") + tlv(5, b"sw-ip") + tlv(0, b"")
    assert heard(binary, tmp_path, other) == EMPTY


def test_a_frame_shorter_than_an_ethernet_header_is_parsed_as_it_is(binary, tmp_path):
    raw = tlv(5, b"sw-raw") + tlv(3, b"\x00\x0a")                                  # 12 bytes: below 14, so no header to skip
    assert len(raw) < 14 and heard(binary, tmp_path, raw) == {**EMPTY, "switch": "sw-raw", "ttl": 10}


def test_a_frame_of_exactly_14_bytes_has_its_header_skipped_and_nothing_after_it(binary, tmp_path):
    assert heard(binary, tmp_path, frame(b"")) == EMPTY


# --- the TLVs -------------------------------------------------------------------------------------------------------------------------------


def test_a_chassis_is_a_mac_only_for_subtype_4_with_length_7(binary, tmp_path):
    mac = bytes.fromhex("0a0b0c0d0e0f")
    assert heard(binary, tmp_path, frame(mac_tlv(1, 4, mac)))["chassis"] == "0a:0b:0c:0d:0e:0f"
    assert heard(binary, tmp_path, frame(mac_tlv(1, 7, b"sw-chassis")))["chassis"] == "sw-chassis"


def test_a_chassis_that_is_text_keeps_every_byte_after_the_subtype(binary, tmp_path):
    assert heard(binary, tmp_path, frame(mac_tlv(1, 7, b"abc")))["chassis"] == "abc"
    assert heard(binary, tmp_path, frame(mac_tlv(1, 4, b"abcdefg")))["chassis"] == "abcdefg"       # subtype 4 but 8 bytes: text
    assert heard(binary, tmp_path, frame(mac_tlv(1, 4, b"abcde")))["chassis"] == "abcde"           # subtype 4 but 6 bytes: text
    assert heard(binary, tmp_path, frame(mac_tlv(1, 6, b"abcdef")))["chassis"] == "abcdef"         # 7 bytes, subtype not 4: text


def test_a_chassis_of_only_a_subtype_is_empty_and_a_chassis_of_no_bytes_is_ignored(binary, tmp_path):
    assert heard(binary, tmp_path, frame(tlv(1, b"\x07")))["chassis"] is None
    assert heard(binary, tmp_path, frame(tlv(1, b"") + tlv(5, b"sw")))["chassis"] is None


def test_a_port_id_is_a_mac_only_for_subtype_3_with_length_7(binary, tmp_path):
    mac = bytes.fromhex("112233445566")
    assert heard(binary, tmp_path, frame(mac_tlv(2, 3, mac)))["port"] == "11:22:33:44:55:66"
    assert heard(binary, tmp_path, frame(mac_tlv(2, 5, b"Gi0/1")))["port"] == "Gi0/1"
    assert heard(binary, tmp_path, frame(mac_tlv(2, 3, b"abcde")))["port"] == "abcde"
    assert heard(binary, tmp_path, frame(mac_tlv(2, 3, b"abcdefg")))["port"] == "abcdefg"
    assert heard(binary, tmp_path, frame(mac_tlv(2, 4, b"abcdef")))["port"] == "abcdef"            # 7 bytes, subtype not 3: text
    assert heard(binary, tmp_path, frame(tlv(2, b"")))["port"] is None
    assert heard(binary, tmp_path, frame(tlv(2, b"\x05")))["port"] is None


def test_the_chassis_and_the_port_do_not_read_each_others_subtype(binary, tmp_path):
    body = mac_tlv(1, 3, b"abcdef") + mac_tlv(2, 4, b"uvwxyz")                      # subtype 3 is a MAC for a port, not for a chassis
    got = heard(binary, tmp_path, frame(body))
    assert got["chassis"] == "abcdef" and got["port"] == "uvwxyz"


@pytest.mark.parametrize("value, want", [(0, 0), (1, 1), (120, 120), (255, 255), (256, 256), (4660, 4660), (65535, 65535)])
def test_the_ttl_is_the_16_bit_number_and_zero_is_a_ttl(binary, tmp_path, value, want):
    assert heard(binary, tmp_path, frame(tlv(3, struct.pack("!H", value))))["ttl"] == want


def test_a_ttl_of_one_byte_or_none_is_ignored_and_a_longer_one_uses_its_first_two(binary, tmp_path):
    assert heard(binary, tmp_path, frame(tlv(3, b"\x05")))["ttl"] is None
    assert heard(binary, tmp_path, frame(tlv(3, b"")))["ttl"] is None
    assert heard(binary, tmp_path, frame(tlv(3, b"\x01\x02\x03\x04")))["ttl"] == 258


def test_the_port_description_and_the_system_name_are_the_whole_value_with_no_subtype(binary, tmp_path):
    got = heard(binary, tmp_path, frame(tlv(4, b"uplink to core") + tlv(5, b"sw-1")))
    assert got["port_desc"] == "uplink to core" and got["switch"] == "sw-1"
    got = heard(binary, tmp_path, frame(tlv(4, b"") + tlv(5, b"")))
    assert got["port_desc"] is None and got["switch"] is None
    got = heard(binary, tmp_path, frame(tlv(4, b"x") + tlv(5, b"y")))
    assert got["port_desc"] == "x" and got["switch"] == "y"


def test_the_switch_is_the_system_name_else_the_chassis_else_nothing(binary, tmp_path):
    chassis = mac_tlv(1, 7, b"chassis-id")
    assert heard(binary, tmp_path, frame(chassis + tlv(5, b"sys")))["switch"] == "sys"
    assert heard(binary, tmp_path, frame(tlv(5, b"sys") + chassis))["switch"] == "sys"
    assert heard(binary, tmp_path, frame(chassis))["switch"] == "chassis-id"
    assert heard(binary, tmp_path, frame(tlv(3, b"\x00\x05")))["switch"] is None


def test_a_tlv_of_260_bytes_is_skipped_by_its_9_bit_length_and_the_next_one_is_read(binary, tmp_path):
    body = tlv(4, b"d" * 260) + tlv(5, b"after-long")
    got = heard(binary, tmp_path, frame(body))
    assert got["switch"] == "after-long" and got["port_desc"] == "d" * 199
    body = tlv(127, b"o" * 511) + tlv(5, b"after-max")
    assert heard(binary, tmp_path, frame(body))["switch"] == "after-max"


def test_an_unknown_tlv_is_skipped_by_its_length_and_what_follows_it_is_read(binary, tmp_path):
    body = tlv(6, b"\x00\x78") + tlv(7, b"system description") + tlv(8, b"\x05\x01\x0a\x00\x00\x01\x02\x00\x00\x00\x01\x00") + tlv(5, b"sw-after")
    assert heard(binary, tmp_path, frame(body))["switch"] == "sw-after"


def test_the_end_tlv_stops_the_parse(binary, tmp_path):
    body = tlv(5, b"before") + tlv(0, b"") + tlv(4, b"after-end") + tlv(3, b"\x00\x09")
    assert heard(binary, tmp_path, frame(body)) == {**EMPTY, "switch": "before"}


def test_a_tlv_that_does_not_fit_is_not_read_and_one_that_fits_to_the_last_byte_is(binary, tmp_path):
    whole = tlv(5, b"sw-last")
    assert heard(binary, tmp_path, frame(whole))["switch"] == "sw-last"
    assert heard(binary, tmp_path, frame(whole[:-1]))["switch"] is None
    got = heard(binary, tmp_path, frame(tlv(4, b"pd") + tlv(1, b"\x07ch") + tlv(3, b"\x00\x05") + whole[:-1]))
    assert got["port_desc"] == "pd" and got["switch"] == "ch" and got["ttl"] == 5        # the cut one is not read, however many came before it


def test_one_stray_byte_after_the_last_tlv_is_harmless(binary, tmp_path):
    assert heard(binary, tmp_path, frame(tlv(5, b"sw") + b"\x02"))["switch"] == "sw"


def test_a_repeated_tlv_is_read_again_and_the_last_one_wins(binary, tmp_path):
    body = tlv(5, b"first") + tlv(5, b"second") + tlv(3, b"\x00\x01") + tlv(3, b"\x00\x02") + mac_tlv(2, 7, b"one") + mac_tlv(2, 7, b"two")
    got = heard(binary, tmp_path, frame(body))
    assert got["switch"] == "second" and got["ttl"] == 2 and got["port"] == "two"


def test_an_empty_tlv_after_a_full_one_does_not_wipe_it(binary, tmp_path):
    body = tlv(4, b"pd") + tlv(4, b"") + tlv(5, b"sw") + tlv(5, b"") + mac_tlv(1, 7, b"ch") + tlv(1, b"") + mac_tlv(2, 5, b"pt") + tlv(2, b"") + tlv(3, b"\x00\x09") + tlv(3, b"")
    assert heard(binary, tmp_path, frame(body)) == {"switch": "sw", "chassis": "ch", "port": "pt", "port_desc": "pd", "ttl": 9}


def test_the_tlvs_come_in_any_order(binary, tmp_path):
    body = tlv(5, b"sw") + tlv(3, b"\x00\x07") + tlv(4, b"pd") + mac_tlv(2, 5, b"p1") + mac_tlv(1, 4, bytes.fromhex("010203040506"))
    assert heard(binary, tmp_path, frame(body)) == {"switch": "sw", "chassis": "01:02:03:04:05:06", "port": "p1", "port_desc": "pd", "ttl": 7}


# --- the strings ----------------------------------------------------------------------------------------------------------------------------


def test_a_string_stops_at_a_nul(binary, tmp_path):
    assert heard(binary, tmp_path, frame(tlv(5, b"abc\x00def")))["switch"] == "abc"
    assert heard(binary, tmp_path, frame(tlv(4, b"\x00abc")))["port_desc"] is None
    assert heard(binary, tmp_path, frame(mac_tlv(2, 5, b"x\x00y")))["port"] == "x"


@pytest.mark.parametrize("n, want", [(1, 1), (198, 198), (199, 199), (200, 199), (201, 199), (400, 199)])
def test_a_string_is_cut_at_199_characters(binary, tmp_path, n, want):
    got = heard(binary, tmp_path, frame(tlv(5, b"s" * n) + tlv(4, b"d" * n) + mac_tlv(2, 5, b"p" * n)))
    assert got["switch"] == "s" * want and got["port_desc"] == "d" * want and got["port"] == "p" * want


def test_a_chassis_text_is_cut_at_199_characters_too(binary, tmp_path):
    assert heard(binary, tmp_path, frame(mac_tlv(1, 7, b"c" * 300)))["chassis"] == "c" * 199


def test_the_json_escapes_what_it_must_and_every_byte_out_is_ascii(binary, tmp_path):
    name = b'q"b\\n\nc\x01d\x1fe f\x7fg\x80h\xffi'
    got = run(binary, tmp_path, frame(tlv(5, name)))
    assert got.returncode == 0
    assert got.stdout.startswith(b'{"switch":"q\\"b\\\\n\\nc\\u0001d\\u001fe f\x7fg\\u0080h\\u00ffi",')
    got.stdout.decode("ascii")


def test_the_whole_line_is_exactly_this_and_nothing_else(binary, tmp_path):
    body = mac_tlv(1, 4, bytes.fromhex("aabbccddeeff")) + mac_tlv(2, 5, b"Gi1") + tlv(3, b"\x00\x78") + tlv(4, b"lab") + tlv(5, b"sw")
    got = run(binary, tmp_path, frame(body))
    assert got.stdout == b'{"switch":"sw","chassis":"aa:bb:cc:dd:ee:ff","port":"Gi1","port_desc":"lab","ttl":120}\n'
    got = run(binary, tmp_path, frame(b""))
    assert got.stdout == b'{"switch":null,"chassis":null,"port":null,"port_desc":null,"ttl":null}\n'


# --- the read limit -------------------------------------------------------------------------------------------------------------------------


def exact(total: int) -> bytes:
    """A frame of `total` bytes whose last TLV is the system name `end`, ending on the last byte (the rest is unknown TLVs)."""
    tail = tlv(5, b"end")
    chunks, rest = [], total - 14 - len(tail)
    while rest > 0:
        n = min(rest, 300)
        if rest - n == 1:
            n -= 1
        chunks.append(tlv(127, b"o" * (n - 2)))
        rest -= n
    f = frame(b"".join(chunks) + tail)
    assert len(f) == total, (len(f), total)
    return f


@pytest.mark.parametrize("total, seen", [(2000, True), (2047, True), (2048, True), (2049, False), (2100, False), (3000, False)])
def test_at_most_2048_bytes_of_a_frame_are_read(binary, tmp_path, total, seen):
    assert (heard(binary, tmp_path, exact(total))["switch"] == "end") is seen


# --- the entry points -----------------------------------------------------------------------------------------------------------------------


def test_the_answers_of_a_file_that_is_missing_or_empty_are_exact(binary, tmp_path):
    got = subprocess.run([str(binary), "--from-file", str(tmp_path / "none")], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    assert got.returncode == 3 and got.stdout == b'{"error":"No such file or directory"}\n'
    got = run(binary, tmp_path, b"")
    assert got.returncode == 2 and got.stdout == b'{"unheard":true,"waited_s":0}\n'


def test_no_arguments_is_the_usage_error_rc_3(binary):
    got = subprocess.run([str(binary)], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    assert got.returncode == 3 and got.stdout == b'{"error":"usage: imagesrv-lldpsniff <iface> [timeout_s]"}\n'


def test_from_file_with_no_file_is_taken_for_an_interface_and_found_missing(binary):
    got = subprocess.run([str(binary), "--from-file"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    assert got.returncode == 3 and got.stdout == b'{"error":"no such interface"}\n'


@pytest.mark.parametrize("args", [["nosuch0"], ["nosuch0", "1"], ["nosuch0", "0"], ["nosuch0", "-3"]])
def test_an_interface_that_is_not_there_is_rc_3_before_any_socket_is_opened(binary, args):
    got = subprocess.run([str(binary), *args], capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    assert got.returncode == 3 and got.stdout == b'{"error":"no such interface"}\n'


# --- the socket, in a namespace of its own --------------------------------------------------------------------------------------------------

HELPER = textwrap.dedent(r'''
    import fcntl, json, socket, struct, subprocess, sys, time
    binary = sys.argv[1]
    out = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    fcntl.ioctl(s, 0x8914, struct.pack("16sH22x", b"lo", 0x1 | 0x8))      # SIOCSIFFLAGS: lo up

    def tlv(t, v):
        return struct.pack("!H", (t << 9) | len(v)) + v

    FRAME = (bytes.fromhex("0180c200000e") + bytes.fromhex("001122334455") + bytes.fromhex("88cc")
             + tlv(1, b"\x04" + bytes.fromhex("aabbccddeeff")) + tlv(2, b"\x05" + b"lo0") + tlv(3, b"\x00\x2d") + tlv(5, b"ns-switch") + tlv(0, b""))

    for cmd in (("ip", "link", "add", "nw0", "type", "veth", "peer", "name", "nw1"), ("ip", "link", "set", "nw0", "up"), ("ip", "link", "set", "nw1", "up")):
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL, capture_output=True)

    def run(*args, send_after=None, send_on="lo"):
        t0 = time.time()
        p = subprocess.Popen([binary, *args], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
        if send_after is not None:
            time.sleep(send_after)
            tx = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
            tx.bind((send_on, 0))
            tx.send(FRAME)
        o, _ = p.communicate(timeout=60)
        return {"rc": p.returncode, "out": o.decode(), "took": time.time() - t0}

    out["unheard"] = run("lo", "1")
    out["heard"] = run("lo", "5", send_after=0.4)
    out["zero_is_not_nowait"] = run("lo", "0", send_after=0.4)
    out["negative_is_not_nowait"] = run("lo", "-5", send_after=0.4)
    out["text_is_not_nowait"] = run("lo", "abc", send_after=0.4)
    out["two_seconds"] = run("lo", "2")
    out["other_interface"] = run("lo", "1", send_after=0.4, send_on="nw1")      # heard on nw0, not on lo
    out["named_interface"] = run("nw0", "5", send_after=0.4, send_on="nw1")
    print(json.dumps(out))
''')


@pytest.fixture(scope="module")
def ns_run(binary, tmp_path_factory):
    work = tmp_path_factory.mktemp("lldpns")
    helper = work / "helper.py"
    helper.write_text(HELPER, encoding="utf-8")
    got = subprocess.run(["unshare", "-Urn", sys.executable, str(helper), str(binary)], capture_output=True, text=True, timeout=120,
                         stdin=subprocess.DEVNULL)
    assert got.returncode == 0, (got.stdout[-500:], got.stderr[-800:])
    return json.loads(got.stdout.strip().splitlines()[-1])


@needs_ns
def test_a_window_that_ends_with_nothing_heard_says_how_long_it_waited(ns_run):
    assert ns_run["unheard"]["rc"] == 2 and ns_run["unheard"]["out"] == '{"unheard":true,"waited_s":1}\n'
    assert 0.9 <= ns_run["unheard"]["took"] < 3
    assert ns_run["two_seconds"]["out"] == '{"unheard":true,"waited_s":2}\n' and ns_run["two_seconds"]["took"] >= 1.9


@needs_ns
def test_a_frame_heard_on_the_interface_is_the_json_and_the_wait_ends_with_it(ns_run):
    got = ns_run["heard"]
    assert got["rc"] == 0 and got["took"] < 3
    assert json.loads(got["out"]) == {"switch": "ns-switch", "chassis": "aa:bb:cc:dd:ee:ff", "port": "lo0", "port_desc": None, "ttl": 45}


@needs_ns
@pytest.mark.parametrize("key", ["zero_is_not_nowait", "negative_is_not_nowait", "text_is_not_nowait"])
def test_a_timeout_that_is_zero_negative_or_not_a_number_is_the_default_and_not_no_wait(ns_run, key):
    got = ns_run[key]
    assert got["rc"] == 0 and json.loads(got["out"])["switch"] == "ns-switch", got


@needs_ns
def test_only_the_interface_asked_for_is_listened_to(ns_run):
    other = ns_run["other_interface"]
    assert other["rc"] == 2 and other["out"] == '{"unheard":true,"waited_s":1}\n'              # the frame came in on nw0, the listener is on lo
    named = ns_run["named_interface"]
    assert named["rc"] == 0 and json.loads(named["out"])["switch"] == "ns-switch" and named["took"] < 3
