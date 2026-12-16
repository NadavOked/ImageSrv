"""#2018 stage 2, slice 1 (mbrparts.sh): the partition table of an MBR disk, read in full, read only.

The disks are plain files (the table is bytes). The point of the EBR cases: a logical partition's start is its own EBR's LBA plus the
relative start, and the link to the next EBR is relative to the extended partition's FIRST sector -- two different bases. A reader that
mixes them gives a table that looks right for one logical and is wrong for the second.

Negative control: mbrparts.sh with `$((_mp_lba + $3))` (a logical's start) read as `$((_mp_ext + $3))` -- see the PR.
"""

from __future__ import annotations

import hashlib
import struct

import pytest

from test_agent import AGENT, BASH, posix, sh

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

SIG = "d1e2f3a4"


def entry(typ: int, start: int, size: int, boot: int = 0) -> bytes:
    return struct.pack("<B3sB3sII", boot, b"\xfe\xff\xff", typ, b"\xfe\xff\xff", start, size)


def sector(entries: list[bytes], sig: str = SIG, magic: bytes = b"\x55\xaa") -> bytes:
    table = b"".join(entries).ljust(64, b"\x00")
    return b"B" * 440 + bytes.fromhex(sig) + b"\x00\x00" + table + magic


def disk(sectors: dict[int, bytes], total: int) -> bytes:
    buf = bytearray(total * 512)
    for lba, data in sectors.items():
        buf[lba * 512:lba * 512 + 512] = data
    return bytes(buf)


def read(tmp_path, image: bytes, pre: str = ":") -> tuple[str, str, list[str], bytes]:
    box = tmp_path / "box"
    (box / "dev").mkdir(parents=True)
    (box / "dev" / "sda").write_bytes(image)
    out = box / "list"
    rc = sh(
        f'DEVROOT={posix(box)}/dev; {pre}; . {posix(AGENT)}/lib/localclone/mbrparts.sh; '
        f'mbr_parts_read sda {posix(out)}; echo "rc=$?"; echo "why=$MBR_PARTS_WHY"'
    ).strip().splitlines()
    return rc[-2], rc[-1], out.read_text().splitlines(), (box / "dev" / "sda").read_bytes()


def test_three_primary_partitions_with_the_boot_flag_and_the_signature(tmp_path):
    img = disk({0: sector([entry(0x07, 2048, 100000, boot=0x80), entry(0x83, 102048, 5000), entry(0x82, 107048, 3000)])}, 120000)
    rc, why, lines, after = read(tmp_path, img)
    assert (rc, why) == ("rc=0", "why="), lines
    assert lines == [f"sig {SIG}", "part 1 1 07 2048 100000", "part 2 0 83 102048 5000", "part 3 0 82 107048 3000"]
    assert after == img, "read only: not one byte written"


def test_the_empty_slots_are_not_listed_and_slots_keep_their_numbers(tmp_path):
    img = disk({0: sector([entry(0x00, 0, 0), entry(0x83, 2048, 4096), entry(0x00, 0, 0), entry(0x07, 8192, 8192)])}, 20000)
    _, _, lines, _ = read(tmp_path, img)
    assert lines[1:] == ["part 2 0 83 2048 4096", "part 4 0 07 8192 8192"]


@pytest.mark.parametrize("ext_type", [0x05, 0x0F, 0x85])
def test_two_logical_partitions_have_absolute_starts_and_the_chain_is_followed(tmp_path, ext_type):
    ext = 10000   # the extended partition's first sector; its first EBR is here
    second = ext + 5000   # the second EBR: its link in the first EBR is 5000, relative to `ext` (not to the first EBR's own LBA)
    img = disk({
        0: sector([entry(0x07, 2048, 7000), entry(ext_type, ext, 20000)]),
        ext: sector([entry(0x83, 63, 4000), entry(0x05, 5000, 6000)]),   # logical 1 at ext+63; link to ext+5000
        second: sector([entry(0x82, 63, 3000)]),   # logical 2 at second+63 = ext+5063; no link: the chain ends
    }, 40000)
    rc, why, lines, after = read(tmp_path, img)
    assert (rc, why) == ("rc=0", "why="), lines
    assert lines[1:] == ["part 1 0 07 2048 7000", f"part 5 0 83 {ext + 63} 4000", f"part 6 0 82 {second + 63} 3000"]
    assert (ext + 63) != (ext + 5063), "the two logicals differ -- a reader that takes the wrong base is caught"
    assert hashlib.sha256(after).digest() == hashlib.sha256(img).digest(), "read only"


def test_a_sector_zero_without_the_magic_is_not_a_table(tmp_path):
    rc, why, lines, _ = read(tmp_path, disk({0: sector([entry(0x83, 2048, 4096)], magic=b"\x00\x00")}, 8000))
    assert (rc, why) == ("rc=1", "why=bad_magic") and lines == []


def test_a_disk_shorter_than_a_sector_is_not_read(tmp_path):
    rc, why, lines, _ = read(tmp_path, b"\x00" * 100)
    assert (rc, why) == ("rc=1", "why=sector0_unread") and lines == []


def test_an_ebr_beyond_the_end_of_the_disk_fails_and_leaves_no_half_table(tmp_path):
    img = disk({0: sector([entry(0x83, 2048, 4096), entry(0x05, 90000, 100)])}, 8000)   # the extended partition starts past the end
    rc, why, lines, _ = read(tmp_path, img)
    assert (rc, why) == ("rc=1", "why=ebr_unread") and lines == [], "the primary was read, and is NOT handed out alone"


def test_an_ebr_without_the_magic_fails(tmp_path):
    img = disk({0: sector([entry(0x05, 1000, 5000)]), 1000: sector([entry(0x83, 63, 100)], magic=b"\x00\x00")}, 8000)
    rc, why, lines, _ = read(tmp_path, img)
    assert (rc, why) == ("rc=1", "why=ebr_bad_magic") and lines == []


def test_a_link_that_points_back_ends_in_a_loop_error_not_forever(tmp_path):
    ext = 1000
    img = disk({0: sector([entry(0x05, ext, 5000)]), ext: sector([entry(0x83, 63, 100), entry(0x05, 0, 100)])}, 8000)   # the link = ext + 0 = itself
    rc, why, lines, _ = read(tmp_path, img)
    assert (rc, why) == ("rc=1", "why=ebr_loop") and lines == []


def test_a_chain_longer_than_the_ceiling_fails(tmp_path):
    ext = 1000
    secs = {0: sector([entry(0x05, ext, 3000)])}
    for k in range(6):
        secs[ext + k * 10] = sector([entry(0x83, 2, 5), entry(0x05, (k + 1) * 10, 5)])
    rc, why, lines, _ = read(tmp_path, disk(secs, 4000), pre="MBR_PARTS_MAX_EBR=3")
    assert (rc, why) == ("rc=1", "why=ebr_too_long") and lines == []
