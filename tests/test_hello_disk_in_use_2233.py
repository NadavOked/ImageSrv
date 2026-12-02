"""#2233 (mockup 12, approved 01/12) -- the hello says, per disk, whether the disk is in use.

``disk_use_json`` (diskinfo.sh) adds ``in_use`` to every disk entry of the hello, from the one reading the write gates and
the wipe tools already use (``_tools_disk_in_use``): true (+ ``in_use_why``) for a mounted partition, active swap or a holder;
false when all three sources were read and none names the disk; null when a source could not be read -- "not checked",
never "free" (principle 5). The console draws the badges from it (test_console_disk_in_use_2233.py).

Negative control: diskinfo.sh back to main -- the entry has no ``in_use`` field at all.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix, sh
from test_internal_disk_1807_1832 import _machine

pytestmark = requires_native(("bash", BASH))


def _entry(box: Path, name: str, setup: str = ":") -> dict:
    out = sh(f'chmod 0755 {posix(box)}/stubs/readlink; export PATH="$(cd {posix(box)!r}/stubs && pwd):$PATH" '
             f'LINKS={posix(box / "links")!r} SYSROOT={posix(box)!r} DEVROOT={posix(box / "dev")!r} '
             f'RUN_DIR={posix(box)!r} LOG_FILE={posix(box)}/log; log() {{ :; }}; '
             f'{agent_sources("common", "sysinfo", "diskinfo", "tools_disk")}{setup}; build_disk_entry {name}')
    return json.loads(out.strip().splitlines()[-1])


def _box(tmp_path: Path, mounts: str = "", swaps: str = "Filename Type Size\n", holders: bool = True) -> Path:
    box = _machine(tmp_path, {"sda": ("0", "sata"), "sdb": ("0", "sata")})
    for d in ("sda", "sdb"):
        if holders:
            (box / "sys/block" / d / "holders").mkdir()
    (box / "proc").mkdir()
    (box / "proc/mounts").write_text(mounts, encoding="utf-8", newline="\n")
    (box / "proc/swaps").write_text(swaps, encoding="utf-8", newline="\n")
    return box


def test_a_free_disk_says_false(tmp_path):
    assert _entry(_box(tmp_path), "sdb")["in_use"] is False


def test_a_mounted_partition_says_true_and_where(tmp_path):
    box = _box(tmp_path, mounts="/dev/sda1 /boot/efi vfat rw 0 0\n")
    (box / "sys/block/sda/sda1").mkdir()
    e = _entry(box, "sda")
    assert e["in_use"] is True and "/boot/efi" in e["in_use_why"], e
    assert _entry(box, "sdb")["in_use"] is False


def test_active_swap_says_true(tmp_path):
    box = _box(tmp_path, swaps="Filename Type Size\n/dev/sdb2 partition 1000 0 -2\n")
    (box / "sys/block/sdb/sdb2").mkdir()
    e = _entry(box, "sdb")
    assert e["in_use"] is True and "swap" in e["in_use_why"], e


def test_a_holder_says_true(tmp_path):
    box = _box(tmp_path)
    (box / "sys/block/sdb/holders/dm-0").write_text("", newline="\n")
    assert _entry(box, "sdb")["in_use"] is True


@pytest.mark.parametrize("what", ["holders", "mounts"])
def test_a_source_that_could_not_be_read_is_null_not_false(tmp_path, what):
    box = _box(tmp_path, holders=what != "holders")
    if what == "mounts":
        (box / "proc/mounts").unlink()
    e = _entry(box, "sdb")
    assert e["in_use"] is None and e["in_use_why"], e
