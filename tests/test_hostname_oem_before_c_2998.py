"""#2998 -- the computer name lands on C:, not on the small partition in front of it.

Split from #1875 (item 4, "not checked"): after restoring an image whose first
NTFS partition is a small OEM/tools one, the name must be written into the hive
of C: (`hostname.sh: _mount_windows`). `test_system_partition_1875.py` covers
the image Vm (the largest windows partition is C:). Two more ways the OEM
partition can sit in front of C: are covered here, both on the agent's own
`write_hostname` with a stub `ntfs-3g`/`hivewrite`/`umount` (no disk, no root):

1. **Doubt about which one is the system** (two windows partitions of the same
   size, no mark from capture -- `system_partition` says `ambiguous`): the
   evidence decides. p1 is mounted, has no `Windows\\System32`, is released, and
   only then p2 is mounted and written. Nothing is written into p1.
2. **The OEM partition is the larger one**, and capture marked C: with
   `"system": true`: the mark beats the size and the OEM partition is never
   mounted at all.

What this does NOT cover (stays #2998's metal part): a real Windows that comes
up from a drawer and answers `hostname`.
"""

from __future__ import annotations

import json

from agentlib import flat_lib
from test_agent import _stub, posix, sh
from test_system_partition_1875 import GIB, HIVEWRITE, NTFS3G, UMOUNT, needs_shell, vm

#: umount that also records which mount point it released (the real one is `umount "$mnt"`).
UMOUNT_LOGGED = 'echo "$1" >> "$RUN_DIR/umount.calls"\n' + UMOUNT


def _name(tmp_path, manifest: dict) -> tuple[dict, list[str], list[str], list[str]]:
    """write_hostname on drawer sda: (result, ntfs-3g mounts, partitions written, umounts)."""
    box = tmp_path / "box"
    stubs = box / "stubs"
    run = box / "run"
    stubs.mkdir(parents=True)
    run.mkdir(parents=True)
    path = box / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    out = sh(_stub(stubs / "ntfs-3g", NTFS3G) + _stub(stubs / "hivewrite", HIVEWRITE)
             + _stub(stubs / "umount", UMOUNT_LOGGED)
             + f'export PATH="$(cd {posix(stubs)!r} && pwd):$PATH"; '
             f"export RUN_DIR={posix(run)!r} DEVROOT={posix(box / 'dev')!r} LOG_FILE={posix(run / 'log')!r}; "
             + "".join(f". {posix(flat_lib())}/{lib}.sh; " for lib in
                       ("common", "jsonq", "restore", "diskfit", "hostname", "unattend"))
             + f"write_hostname sda {posix(path)!r} LAB1-05 || true")
    result = json.loads(out.strip().splitlines()[-1])
    mounts = [m.split()[-2] for m in (run / "ntfs-3g.calls").read_text().splitlines()]
    written = (run / "hive.writes").read_text().split() if (run / "hive.writes").exists() else []
    umounts = (run / "umount.calls").read_text().split() if (run / "umount.calls").exists() else []
    return result, mounts, written, umounts


@needs_shell
def test_two_equal_windows_partitions_the_oem_one_is_released_and_c_is_named(tmp_path):
    dev = f"{posix(tmp_path / 'box' / 'dev')}"
    # Same size on both: capture's size rule cannot tell them apart (ambiguous).
    result, mounts, written, umounts = _name(tmp_path, vm({1: {"size_bytes": 223392075264}}))
    assert result == {"ok": True, "hostname": "LAB1-05", "method": "offline-registry"}, result
    assert mounts == [f"{dev}/sda1", f"{dev}/sda2"], mounts   # p1 looked at (no System32), then p2
    assert written == [f"{dev}/sda2"] * 2, written            # both hive values went into C:'s hive
    assert len(umounts) == 2, umounts                         # the OEM partition was released, not left mounted


@needs_shell
def test_a_larger_oem_partition_does_not_win_over_the_marked_system_partition(tmp_path):
    dev = f"{posix(tmp_path / 'box' / 'dev')}"
    # p1 (OEM) is 300 GiB, bigger than C: -- only the capture's mark says where the system is.
    result, mounts, written, umounts = _name(tmp_path, vm({1: {"size_bytes": 300 * GIB}, 2: {"system": True}}))
    assert result == {"ok": True, "hostname": "LAB1-05", "method": "offline-registry"}, result
    assert mounts == [f"{dev}/sda2"], mounts                  # the OEM partition was never mounted
    assert written == [f"{dev}/sda2"] * 2, written
    assert len(umounts) == 1, umounts
