"""#2233 -- a cloner drawer whose disk is in use is never written.

The toolbox's wipe tools already refuse a disk that is mounted, active swap or held
(md / dm / LVM) -- `_tools_disk_in_use`. The write path of a round did not: the
drawer gates (`drawer_gates`, drawergate.sh) asked the RAID and split questions and
let the write go. Now `drawer_busy_gate` is their first step: it uses the same
reading, fails an in-use drawer by name, and a source that could not be read is
"not checked" -- not "free" (principle 5). A free drawer goes on to the old gates.

Negative control: drawergate.sh back to main -- the in-use drawers come out of
`drawer_gates` instead of failing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentlib import flat_lib
from native import requires_native
from test_agent import BASH, posix, sh

pytestmark = requires_native(("bash", BASH))

SCENARIOS = {
    "mounted": ('mkdir -p "$SYSROOT/sys/block/sdb/sdb1"; printf "/dev/sdb1 /mnt ext4 rw 0 0\n" > "$SYSROOT/proc/mounts"', "מעוגן"),
    "swap": ('mkdir -p "$SYSROOT/sys/block/sdb/sdb2"; printf "Filename Type Size\n/dev/sdb2 partition 1000 0 -2\n" > "$SYSROOT/proc/swaps"', "swap"),
    "held": (': > "$SYSROOT/sys/block/sdb/holders/dm-0"', "מוחזק"),
}


def gates(tmp_path: Path, setup: str, disks: str = "sda sdb") -> tuple[str, Path]:
    run = tmp_path / "run"
    root = tmp_path / "root"
    lib = posix(flat_lib())
    for d in ("sda", "sdb"):
        (root / "sys/block" / d / "holders").mkdir(parents=True)
    (root / "proc").mkdir()
    (root / "proc/mounts").write_text("", encoding="utf-8")
    (root / "proc/swaps").write_text("Filename Type Size\n", encoding="utf-8")
    (run / "targets").mkdir(parents=True)
    out = sh(
        f"export RUN_DIR={posix(run)!r} SYSROOT={posix(root)!r} IMAGESRV_TEST=1; "
        f". {lib}/common.sh; . {lib}/tools_disk.sh; . {lib}/drawergate.sh; "
        'target_set() { mkdir -p "$RUN_DIR/targets/$1"; echo "$2" > "$RUN_DIR/targets/$1/state"; echo "$3" > "$RUN_DIR/targets/$1/error"; }; '
        'drawer_plan_gate() { shift; printf "%s\n" "$@"; }; drawer_raid_gate() { printf "%s\n" "$@"; }; drawer_share_gate() { shift; printf "%s\n" "$@"; }; '
        f"{setup}; drawer_gates {disks}")
    return out, run


def test_a_free_disk_goes_on_to_the_old_gates(tmp_path):
    out, run = gates(tmp_path, ":")
    assert out.split() == ["sda", "sdb"], out


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_a_disk_in_use_fails_by_name_and_is_not_written(tmp_path, name):
    setup, word = SCENARIOS[name]
    out, run = gates(tmp_path, setup)
    assert out.split() == ["sda"], out   # the free one still goes on
    assert (run / "targets/sdb/state").read_text().strip() == "failed"
    err = (run / "targets/sdb/error").read_text(encoding="utf-8")
    assert "הדיסק בשימוש" in err and word in err, err
    assert not (run / "targets/sda/state").exists()


def test_a_source_that_could_not_be_read_is_not_free(tmp_path):
    out, run = gates(tmp_path, 'rm -f "$SYSROOT/proc/swaps"')
    assert out.split() == [], out
    assert "לא הצלחנו לבדוק" in (run / "targets/sda/error").read_text(encoding="utf-8")
