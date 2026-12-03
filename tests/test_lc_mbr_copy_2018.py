"""#2018 stage 1, the mechanism (lcmbr.sh): an MBR disk copied whole and raw, marked incomplete until a full read-back matches.

Not wired to the screen: the refusal in lcinv.sh stays (lifting it needs the operator-facing line, which waits for a mockup).
The disks are plain files -- the copy is bytes, and a file shows exactly what a disk would. The reasons are tokens
($LC_MBR_WHY), not sentences.

Negative control: lcmbr.sh with the read-back comparison removed (see the PR): the silent-corruption test copies a flipped byte
and says "done".
"""

from __future__ import annotations

import hashlib
import os

import pytest

from test_agent import AGENT, BASH, posix, sh

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

MARK = "49535349"
REAL = "d1e2f3a4"
MIB = 1048576


def disk(sig: str, size: int, fill: int = 0x41) -> bytes:
    """An MBR-looking disk: boot code, the signature, one partition entry, 55aa, a gap, then data that differs along the way."""
    head = bytearray(b"B" * 440 + bytes.fromhex(sig) + b"\x00\x00" + b"\x80" + b"\x01" * 15 + bytes(48) + b"\x55\xaa")
    body = bytearray(os.urandom(0) + bytes((fill + i // 4099) % 251 for i in range(size - 512)))
    return bytes(head + body)


def run(tmp_path, src: bytes, tgt: bytes, extra: str = ":", call: str = "lc_mbr_copy sda sdb") -> tuple[list[str], bytes, bytes]:
    box = tmp_path / "box"
    (box / "dev").mkdir(parents=True)
    (box / "dev" / "sda").write_bytes(src)
    (box / "dev" / "sdb").write_bytes(tgt)
    out = sh(
        f'. {posix(AGENT)}/lib/core/common.sh; DEVROOT={posix(box)}/dev; LOG_FILE={posix(box)}/log; RUN_DIR={posix(box)}; '
        f'. {posix(AGENT)}/lib/restore/writemark.sh; . {posix(AGENT)}/lib/localclone/lcmbr.sh; '
        'assert_target() { :; }; log() { :; }; '
        'blockdev() { stat -c %s "$2"; }; '
        f'{extra}; {call}; echo "rc=$?"; echo "why=$LC_MBR_WHY"; echo "state=$(writemark_mbr_state sdb)"'
    )
    return out.strip().splitlines(), (box / "dev" / "sda").read_bytes(), (box / "dev" / "sdb").read_bytes()


def test_a_bigger_target_gets_every_byte_of_the_source_and_nothing_more(tmp_path):
    src = disk(REAL, 3 * MIB + 1536)
    tgt = b"\xff" * (5 * MIB)
    out, after_src, after_tgt = run(tmp_path, src, tgt)
    assert out[-3:] == ["rc=0", "why=", "state=clean"], out
    assert after_tgt[:len(src)] == src, "byte for byte, signature included"
    assert after_tgt[len(src):] == tgt[len(src):], "the rest of the target is not touched, not grown"
    assert after_src == src, "the source is never written"


@pytest.mark.parametrize("size", [MIB + 512, 2 * MIB, 2 * MIB + 7 * 512])
def test_sizes_around_the_one_mib_boundary_copy_exactly(tmp_path, size):
    src = disk(REAL, size)
    out, _, tgt = run(tmp_path, src, bytes(size + 4096))
    assert out[-3] == "rc=0" and tgt[:size] == src, out


def test_a_smaller_target_is_refused_before_the_first_byte(tmp_path):
    src = disk(REAL, 3 * MIB)
    tgt = b"\xee" * (3 * MIB - 512)
    out, _, after = run(tmp_path, src, tgt)
    assert out[-3:-1] == ["rc=1", "why=target_smaller"], out
    assert after == tgt, "nothing was written"


def test_a_source_that_is_marked_incomplete_is_never_copied(tmp_path):
    tgt = b"\xee" * (3 * MIB)
    out, _, after = run(tmp_path, disk(MARK, 2 * MIB), tgt)
    assert out[-3:-1] == ["rc=1", "why=source_incomplete"], out
    assert after == tgt


def test_a_source_that_could_not_be_measured_is_not_copied(tmp_path):
    tgt = b"\xee" * (3 * MIB)
    out, _, after = run(tmp_path, disk(REAL, 2 * MIB), tgt, extra="blockdev() { return 1; }")
    assert out[-3:-1] == ["rc=1", "why=size_unread"] and after == tgt, out


def test_a_cut_in_the_stream_leaves_the_target_marked(tmp_path):
    """The power falls after sector 0 and some data: the disk says 'incomplete' -- never a full table over half the data."""
    src = disk(REAL, 4 * MIB)
    cut = ('dd() { case "$*" in *"of="*"bs=1048576"*) return 1 ;; esac; command dd "$@"; }')
    out, _, tgt = run(tmp_path, src, bytes(5 * MIB), extra=cut)
    assert out[-3:-1] == ["rc=1", "why=stream_failed"], out
    assert out[-1] == "state=incomplete" and tgt[440:444].hex() == MARK, out


def test_silent_corruption_is_caught_by_the_readback_and_the_mark_stays(tmp_path):
    """The write 'succeeded' (rc 0) and one byte is wrong: exit codes are not evidence (principle 5)."""
    src = disk(REAL, 3 * MIB)
    flip = ('dd() { command dd "$@"; _r=$?; case "$*" in *"of="*"bs=1048576"*) printf Z | command dd of="$DEVROOT/sdb" bs=1 seek=2000000 conv=notrunc 2>/dev/null ;; esac; return $_r; }')
    out, _, tgt = run(tmp_path, src, bytes(4 * MIB), extra=flip)
    assert out[-3:-1] == ["rc=1", "why=readback_differs"], out
    assert out[-1] == "state=incomplete", "a target that did not read back is not marked clean"


def test_the_mark_is_on_the_target_from_the_first_write_of_sector_zero(tmp_path):
    """Order: sector 0 (with the mark) lands before any other byte -- stop the stream and look at what is on the disk."""
    src = disk(REAL, 3 * MIB)
    stop = 'dd() { case "$*" in *"seek=1 "*|*"seek=1") return 1 ;; esac; command dd "$@"; }'
    out, _, tgt = run(tmp_path, src, bytes(4 * MIB), extra=stop)
    assert tgt[:440] == src[:440] and tgt[440:444].hex() == MARK and tgt[444:512] == src[444:512], "sector 0 whole, mark in place of the signature"
    assert hashlib.sha256(tgt[512:3 * MIB]).hexdigest() != hashlib.sha256(src[512:]).hexdigest(), "and no data yet"
