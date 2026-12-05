"""#2233, the clone path's write gates (diskbusy.sh): a disk that is mounted, swap or held is not written.

The toolbox's wipe tools already refuse such a disk (test_disk_in_use_gate_2233.py). Here the gates that stand right before
a write ask the same reading (`_tools_disk_in_use`, one place): `disk_fits` -- a restore, a local clone and a USB clone all
call it -- and `write_check`, whose test writes land on the disk. The USB clone has no write of its own: it runs the
local-clone engine, so it is covered through `disk_fits`.

A reading that could not be made is "not checked", and the drawer is not written (principle 5).
Negative control: `diskbusy.sh` calls out of `diskfit.sh`/`writecheck.sh` -- every refusal below writes.
"""

from __future__ import annotations

import pytest

from test_agent import AGENT, BASH, posix, sh

pytestmark = pytest.mark.skipif(BASH is None, reason="needs bash")

IN_USE = "הדיסק בשימוש"
NOT_CHECKED = "לא הצלחנו לבדוק אם הדיסק בשימוש"


def run(tmp_path, setup: str, call: str) -> list[str]:
    root = tmp_path / "root"
    script = (
        f'SYSROOT={posix(root)}; RUN_DIR={posix(tmp_path)}/run; LOG_FILE={posix(tmp_path)}/log; mkdir -p "$RUN_DIR" "$SYSROOT/proc" "$SYSROOT/sys/block/sda/sda1"; '
        ': > "$SYSROOT/proc/mounts"; : > "$SYSROOT/proc/swaps"; mkdir -p "$SYSROOT/sys/block/sda/holders"; '
        f'. {posix(AGENT)}/lib/tools/tools_disk.sh; . {posix(AGENT)}/lib/restore/diskbusy.sh; '
        f'. {posix(AGENT)}/lib/restore/diskfit.sh; . {posix(AGENT)}/lib/restore/writecheck.sh; '
        'log() { :; }; target_set() { echo "SET $1 $2 $3"; }; fail_written_target() { echo "FAILED $1 $2"; }; '
        'raid_member_reason() { :; }; hdd_target_gate() { return 0; }; required_bytes() { echo 1000; }; '
        'blockdev() { echo "BLOCKDEV $*" >> "$RUN_DIR/calls"; echo 1000000; }; dd() { echo "DD $*" >> "$RUN_DIR/calls"; return 1; }; '
        f'{setup}; {call}; echo "rc=$?"; cat "$RUN_DIR/calls" 2>/dev/null; true'
    )
    return sh(script).strip().splitlines()


@pytest.mark.parametrize("gate", ['disk_fits sda "$RUN_DIR/m.json"', 'write_check sda "$RUN_DIR/m.json"'])
@pytest.mark.parametrize("setup, said", [
    ('echo "/dev/sda1 /mnt ext4 rw 0 0" > "$SYSROOT/proc/mounts"', IN_USE),
    ('echo "/dev/sda1 partition 1024 0 -2" > "$SYSROOT/proc/swaps"', IN_USE),
    ('mkdir -p "$SYSROOT/sys/block/sda/sda1/holders/md0"', IN_USE),
    ('rm -rf "$SYSROOT/proc/swaps"', NOT_CHECKED),
])
def test_a_disk_in_use_or_unread_is_failed_by_name_and_nothing_is_written(tmp_path, gate, setup, said):
    out = run(tmp_path, setup, gate)
    assert "rc=1" in out, out
    assert any(ln.startswith("SET sda failed ") and said in ln and "לא נכתב" in ln for ln in out), out
    assert not any(ln.startswith(("DD ", "BLOCKDEV ")) for ln in out), out   # not even a size read, let alone a write


def test_a_free_disk_passes_the_gate_and_reaches_the_next_step(tmp_path):
    out = run(tmp_path, ":", 'disk_busy_gate sda')
    assert out == ["rc=0"], out
    out = run(tmp_path, ":", 'disk_fits sda "$RUN_DIR/m.json"')
    assert any(ln.startswith("BLOCKDEV ") for ln in out), out   # the size is read: the gate let it by


def test_the_reading_missing_is_not_a_pass(tmp_path):
    out = run(tmp_path, "unset -f _tools_disk_in_use", "disk_busy_gate sda")
    assert "rc=1" in out and any(NOT_CHECKED in ln for ln in out), out
