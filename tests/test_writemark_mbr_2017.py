"""#2017/#2018 -- the incomplete-write mark on an MBR disk: the 4-byte disk signature.

A GPT carries the mark in its partition names; an MBR has none. The mark is the disk signature
(offset 440): ``49535349`` while the write runs, the real one put back last. Design:
docs/design/mbr-write-mark-2017.md. The disk here is a plain file the size of one sector pair -- the
mark is four bytes in place, so a file shows exactly what a disk would.

Negative control: writemark.sh back to main -- the MBR functions do not exist, and the hello says
"clean" for an MBR disk whose signature is the mark.
"""

from __future__ import annotations

import pytest

from test_agent import AGENT, posix, sh
from test_writemark_1798 import MBR, _hello_disk

MAGIC = "49535349"
REAL = "d1e2f3a4"


def image(sig: str) -> bytes:
    """A 1KiB MBR-looking disk: boot code 'A', the signature, a partition entry, 55aa, then data."""
    body = bytearray(b"A" * 440 + bytes.fromhex(sig) + b"\x00\x00" + b"\x80" + b"\x01" * 15 + bytes(48))
    body += b"\x55\xaa" + b"D" * 512
    return bytes(body)


def run(tmp_path, img: bytes, call: str) -> tuple[str, bytes]:
    box = tmp_path / "box"
    (box / "dev").mkdir(parents=True)
    disk = box / "dev" / "sda"
    disk.write_bytes(img)
    out = sh(f'DEVROOT={posix(box)}/dev LOG_FILE={posix(box)}/log; . {posix(AGENT)}/lib/core/common.sh; '
             f'DEVROOT={posix(box)}/dev; LOG_FILE={posix(box)}/log; '
             f'. {posix(AGENT)}/lib/restore/writemark.sh; assert_target() {{ :; }}; {call}; echo "rc=$?"')
    return out.strip().splitlines()[-1] if out.strip() else "", disk.read_bytes()


def test_the_state_has_three_answers(tmp_path):
    out = sh(f'DEVROOT={posix(tmp_path)}; . {posix(AGENT)}/lib/core/common.sh; DEVROOT={posix(tmp_path)}; '
             f'. {posix(AGENT)}/lib/restore/writemark.sh; writemark_mbr_state nosuch')
    assert out.strip() == "unchecked", "a disk that could not be read is never clean"
    for name, sig, want in (("m", MAGIC, "incomplete"), ("r", REAL, "clean"), ("z", "00000000", "clean")):
        box = tmp_path / name
        (box / "dev").mkdir(parents=True)
        (box / "dev" / "sda").write_bytes(image(sig))
        got = sh(f'. {posix(AGENT)}/lib/core/common.sh; DEVROOT={posix(box)}/dev; . {posix(AGENT)}/lib/restore/writemark.sh; writemark_mbr_state sda')
        assert got.strip() == want, (sig, got)


def test_set_changes_only_the_four_bytes_and_clear_puts_the_real_ones_back(tmp_path):
    before = image(REAL)
    rc, marked = run(tmp_path / "s", before, "writemark_mbr_put sda 49535349")
    assert rc == "rc=0" and marked[440:444].hex() == MAGIC
    assert marked[:440] == before[:440] and marked[444:] == before[444:]
    rc, cleared = run(tmp_path / "c", marked, f"writemark_mbr_clear sda {REAL}")
    assert rc == "rc=0" and cleared == before, "byte for byte what the source had"


@pytest.mark.parametrize("given", ["", "xyz", "d1e2f3", "D1E2F3A4", MAGIC])
def test_clear_never_invents_a_signature(tmp_path, given):
    img = image(MAGIC)
    rc, after = run(tmp_path, img, f"writemark_mbr_clear sda '{given}'")
    assert rc == "rc=1" and after == img, "a marked disk with nothing valid to put back stays marked"


def test_clear_on_a_disk_that_is_not_marked_writes_nothing(tmp_path):
    img = image(REAL)
    rc, after = run(tmp_path, img, "writemark_mbr_clear sda 00000001")
    assert rc == "rc=0" and after == img


def test_the_cut_survives_a_new_process(tmp_path):
    """The reboot: the mark is on the disk, not in /run -- a fresh shell on the same file still says incomplete."""
    _, marked = run(tmp_path / "s", image(REAL), "writemark_mbr_put sda 49535349")
    box = tmp_path / "again"
    (box / "dev").mkdir(parents=True)
    (box / "dev" / "sda").write_bytes(marked)
    got = sh(f'. {posix(AGENT)}/lib/core/common.sh; DEVROOT={posix(box)}/dev; . {posix(AGENT)}/lib/restore/writemark.sh; writemark_mbr_state sda')
    assert got.strip() == "incomplete"


def test_the_hello_says_incomplete_for_a_marked_mbr_and_clean_for_a_real_one(tmp_path):
    marked = _hello_disk(tmp_path / "a", image(MAGIC), None)
    real = _hello_disk(tmp_path / "b", MBR, None)
    assert (marked["write_mark"], real["write_mark"]) == ("incomplete", "clean")
    assert marked["_sgdisk_calls"] == 0, "an MBR is read with dd, never sgdisk"
