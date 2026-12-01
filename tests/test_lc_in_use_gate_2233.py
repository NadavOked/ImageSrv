"""#2233 -- the local clone (and the USB clone stick, which runs the same `lc_run`) never writes a disk in use.

`lc_run` checks every target before the source is even read: not the disk that was inventoried,
not an HDD with the switch off, not a red SMART. Now also not a disk that is mounted, active
swap or held (md / dm / LVM) -- `_tools_disk_in_use` (tools_disk.sh), the toolbox's own reading.
A source of that reading that could not be read is "not checked", not "free" (principle 5).
The other target goes on.

Negative control: localclone.sh back to main -- the in-use target reaches the source step.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentlib import flat_lib
from native import requires_native
from test_cloner_gui import BASH
from test_lc_hdd_3064 import _stage
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))

SCENARIOS = {
    "mounted": ('printf "/dev/sdb1 /mnt ext4 rw 0 0\n" > "$SYSROOT/proc/mounts"; mkdir -p "$SYSROOT/sys/block/sdb/sdb1"', "הדיסק בשימוש", "מעוגן"),
    "swap": ('printf "Filename Type Size\n/dev/sdb1 partition 1000 0 -2\n" > "$SYSROOT/proc/swaps"; mkdir -p "$SYSROOT/sys/block/sdb/sdb1"', "הדיסק בשימוש", "swap"),
    "held": (': > "$SYSROOT/sys/block/sdb/holders/dm-0"', "הדיסק בשימוש", "מוחזק"),
    "unreadable": ('rm -f "$SYSROOT/proc/swaps"', "לא נבדק אם הדיסק בשימוש", "swaps"),
}


def lc_run(tmp_path: Path, setup: str) -> dict[str, str]:
    root = tmp_path / "root"
    for d in ("sda", "sdb", "sdc"):
        (root / "sys/block" / d / "holders").mkdir(parents=True)
    (root / "proc").mkdir()
    (root / "proc/mounts").write_text("", encoding="utf-8")
    (root / "proc/swaps").write_text("Filename Type Size\n", encoding="utf-8")
    script = (_stage({"sda": "0", "sdb": "0", "sdc": "0"}, "false")
              + f'export SYSROOT="{root.as_posix()}"; . "{flat_lib().as_posix()}/tools_disk.sh"; {setup}; '
              'for d in sda sdb sdc; do echo "x|$d" > "$LC/inv/$d.line"; done; echo sdc > "$LC/source"; : > "$LC/measure/sdc"; '
              'disk_serial() { printf "S-%s" "$1"; }; '
              'lc_inv_field() { case "$2" in 4) printf "S-%s" "$1" ;; 12) echo 1 ;; *) echo ;; esac; }; '
              'lc_verdict_for() { echo "fits||"; }; lc_measure() { :; }; smart_probe() { echo ok; }; '
              'lc_source_parts() { LC_ERROR=stopped-here; return 1; }; '
              'lc_end() { kill "$_lr_beat" 2>/dev/null; }; ata_capture() { :; }; '
              'lc_run sdc "sda sdb" 0; '
              'for d in sda sdb; do echo "$d=$(cat "$RUN_DIR/targets/$d/state")|$(cat "$RUN_DIR/targets/$d/error")"; done')
    out = run(tmp_path, script)
    assert out.returncode == 0, out.stderr
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if line[:3] in ("sda", "sdb"))


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_a_target_in_use_fails_by_name_and_the_other_goes_on(tmp_path, name):
    setup, head, word = SCENARIOS[name]
    got = lc_run(tmp_path, setup)
    assert got["sdb"].startswith(f"failed|{head}:") and got["sdb"].endswith("— לא נכתב") and word in got["sdb"], got
    if name == "unreadable":   # the source of the reading is gone for every disk: none is "free"
        assert got["sda"].startswith(f"failed|{head}:"), got
    else:
        assert got["sda"].startswith("failed|stopped-here"), got   # sda was free: it reached the source step


def test_free_targets_both_reach_the_source_step(tmp_path):
    got = lc_run(tmp_path, ":")
    assert got["sda"].startswith("failed|stopped-here") and got["sdb"].startswith("failed|stopped-here"), got
