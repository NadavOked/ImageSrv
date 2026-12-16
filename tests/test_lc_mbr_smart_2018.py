"""#2018 stage 2 (lcmbrsmart.sh): the smart copy of an MBR disk -- the partitioned part only, at the same sectors, EBR chain in place.

The disks are plain files. The source is 20 MiB: sector 0, a gap (GRUB core.img), two primaries, free space between and after
them, an extended partition holding two logicals (the second EBR link is relative to the extended partition's FIRST sector, the
logicals' starts to their own EBR). The partitions end at 10 MiB, so an 11 MiB target is too small for the raw copy and fine for this one.

Negative control: lcmbrsmart.sh with `_lms_each "$_lms_f" _lms_chk` (the read-back) removed -- see the PR: the silent-corruption test
then says "done" on a flipped byte.
"""

from __future__ import annotations

import struct

import pytest

from test_agent import AGENT, BASH, posix, sh

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

MARK, REAL, MIB = "49535349", "d1e2f3a4", 1048576
SECTORS = 40960                       # the 20 MiB source
EXT_START, EXT_SIZE = 12288, 8192     # ends at sector 20480 = 10 MiB
P1, P2 = (2048, 4096), (8192, 2048)


def entry(typ: int, start: int, size: int, boot: int = 0) -> bytes:
    return struct.pack("<B3sB3sII", boot, b"\xfe\xff\xff", typ, b"\xfe\xff\xff", start, size)


def sector0(sig: str) -> bytes:
    table = entry(0x07, *P1, boot=0x80) + entry(0x83, *P2) + entry(0x05, EXT_START, EXT_SIZE)
    return b"B" * 440 + bytes.fromhex(sig) + b"\x00\x00" + table.ljust(64, b"\x00") + b"\x55\xaa"


def source() -> bytes:
    buf = bytearray(b"\xee" * (SECTORS * 512))                     # free space is 0xEE
    buf[0:512] = sector0(REAL)
    buf[512:2048 * 512] = bytes((i // 7) % 251 for i in range(2047 * 512))   # the gap
    for lba, n, v in (P1 + (0x11,), P2 + (0x22,)):
        buf[lba * 512:(lba + n) * 512] = bytes([v]) * (n * 512)
    ebr1 = b"\x00" * 446 + entry(0x83, 2048, 2048) + entry(0x05, 4096, 3072) + bytes(32) + b"\x55\xaa"   # link: relative to the FIRST extended sector
    ebr2 = b"\x00" * 446 + entry(0x07, 2048, 1024) + bytes(48) + b"\x55\xaa"
    buf[EXT_START * 512:EXT_START * 512 + 512] = ebr1
    buf[(EXT_START + 4096) * 512:(EXT_START + 4096) * 512 + 512] = ebr2
    buf[(EXT_START + 2048) * 512:(EXT_START + 4096) * 512] = b"\x33" * (2048 * 512)
    buf[(EXT_START + 6144) * 512:(EXT_START + 7168) * 512] = b"\x44" * (1024 * 512)
    return bytes(buf)


def run(tmp_path, src: bytes, tgt: bytes, extra: str = ":", call: str = "lc_mbr_smart_copy sda sdb"):
    box = tmp_path / "box"
    (box / "dev").mkdir(parents=True)
    (box / "dev" / "sda").write_bytes(src)
    (box / "dev" / "sdb").write_bytes(tgt)
    out = sh(
        f'. {posix(AGENT)}/lib/core/common.sh; DEVROOT={posix(box)}/dev; LOG_FILE={posix(box)}/log; RUN_DIR={posix(box)}; '
        f'. {posix(AGENT)}/lib/restore/writemark.sh; . {posix(AGENT)}/lib/localclone/lcmbr.sh; '
        f'. {posix(AGENT)}/lib/localclone/mbrparts.sh; . {posix(AGENT)}/lib/localclone/lcmbrsmart.sh; '
        'assert_target() { :; }; log() { :; }; blockdev() { stat -c %s "$2"; }; '
        f'{extra}; {call}; echo "rc=$?"; echo "why=$LC_MBR_WHY"; echo "state=$(writemark_mbr_state sdb)"; '
        f'mbr_parts_read sdb {posix(box)}/back; mbr_parts_read sda {posix(box)}/orig'
    )
    return out.strip().splitlines(), (box / "dev" / "sdb").read_bytes(), box


def test_a_target_too_small_for_the_raw_copy_takes_the_partitioned_part_exactly(tmp_path):
    src = source()
    out, tgt, box = run(tmp_path, src, b"\xff" * (11 * MIB))
    assert out[0:3] == ["rc=0", "why=", "state=clean"], out
    end = (EXT_START + EXT_SIZE) * 512
    for lba, n in (P1, P2, (EXT_START, EXT_SIZE), (1, 2047)):
        assert tgt[lba * 512:(lba + n) * 512] == src[lba * 512:(lba + n) * 512], (lba, n)
    assert tgt[0:512] == src[0:512], "sector 0 as the source has it, the real signature back"
    assert tgt[(P1[0] + P1[1]) * 512:P2[0] * 512] == b"\xff" * ((P2[0] - P1[0] - P1[1]) * 512), "free space between partitions is not copied"
    assert tgt[end:] == b"\xff" * (11 * MIB - end), "nothing after the last partition"


def test_the_table_with_two_logicals_reads_back_the_same_on_the_target(tmp_path):
    out, _, box = run(tmp_path, source(), b"\x00" * (11 * MIB))
    assert out[0] == "rc=0", out
    back = (box / "back").read_text().splitlines()
    assert back == (box / "orig").read_text().splitlines()
    assert [ln for ln in back if ln.startswith("part")] == [
        "part 1 1 07 2048 4096", "part 2 0 83 8192 2048", "part 5 0 83 14336 2048", "part 6 0 07 18432 1024"]


def test_a_target_smaller_than_the_end_of_the_last_partition_is_refused_before_the_first_byte(tmp_path):
    tgt = b"\xee" * (10 * MIB - 512)
    out, after, _ = run(tmp_path, source(), tgt)
    assert out[0:2] == ["rc=1", "why=target_smaller"], out
    assert after == tgt


def test_the_smallest_target_is_what_lc_mbr_need_says(tmp_path):
    out, _, _ = run(tmp_path, source(), b"", call="lc_mbr_need sda")
    assert out[0] == str(10 * MIB) and out[1] == "rc=0", out


def test_a_source_without_partitions_is_refused_by_name(tmp_path):
    empty = b"B" * 440 + bytes.fromhex(REAL) + b"\x00\x00" + bytes(64) + b"\x55\xaa"
    out, after, _ = run(tmp_path, empty + bytes(MIB), b"\xee" * (2 * MIB))
    assert out[0:2] == ["rc=1", "why=no_partitions"], out
    assert after == b"\xee" * (2 * MIB)


def test_two_entries_on_the_same_sectors_are_refused_not_guessed(tmp_path):
    table = entry(0x07, 2048, 4096) + entry(0x83, 4096, 4096)
    img = b"B" * 440 + bytes.fromhex(REAL) + b"\x00\x00" + table.ljust(64, b"\x00") + b"\x55\xaa"
    out, after, _ = run(tmp_path, img.ljust(8 * MIB, b"\x00"), b"\xee" * (8 * MIB))
    assert out[0:2] == ["rc=1", "why=overlap"], out
    assert after == b"\xee" * (8 * MIB)


def test_a_source_marked_incomplete_is_never_copied(tmp_path):
    src = bytearray(source())
    src[440:444] = bytes.fromhex(MARK)
    out, after, _ = run(tmp_path, bytes(src), b"\xee" * (11 * MIB))
    assert out[0:2] == ["rc=1", "why=source_incomplete"], out
    assert after == b"\xee" * (11 * MIB)


def test_silent_corruption_is_caught_by_the_readback_and_the_mark_stays(tmp_path):
    flip = ('dd() { command dd "$@"; _r=$?; case "$*" in *"of=$DEVROOT/sdb"*"seek="*) '
            'printf Z | command dd of="$DEVROOT/sdb" bs=1 seek=$((8192 * 512 + 5)) conv=notrunc 2>/dev/null ;; esac; return $_r; }')
    out, tgt, _ = run(tmp_path, source(), b"\x00" * (11 * MIB), extra=flip)
    assert out[0:3] == ["rc=1", "why=readback_differs", "state=incomplete"], out
    assert tgt[440:444] == bytes.fromhex(MARK), "the mark stays: the target is not usable"


def test_the_mark_is_on_the_target_while_the_data_is_going(tmp_path):
    look = ('dd() { case "$*" in *"of=$DEVROOT/sdb"*"seek="*) [ -e "$RUN_DIR/seen" ] || '
            'command dd if="$DEVROOT/sdb" bs=1 skip=440 count=4 2>/dev/null | od -An -tx1 | tr -d " \n" > "$RUN_DIR/seen";; esac; command dd "$@"; }')
    _, _, box = run(tmp_path, source(), bytes(11 * MIB), extra=look)
    assert (box / "seen").read_text() == MARK, "at the first data write the signature on the target was still the mark"
