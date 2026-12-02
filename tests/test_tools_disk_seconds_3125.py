"""#3125 (B-DSK-49) -- a wipe tool of the technician's toolbox says how long it ran.

The five wipe tools were judged by their exit code and a read-back text; a wipe of four minutes looked like one of a
second. `tools_disk_run` now appends `משך: N שניות` to the tool's output file when the tool ran (rc 0 or 1), nothing
when it was refused (rc 2/3: no tool started), and `משך: לא נמדד` -- never 0 -- when the clock cannot be read. The
real script runs with a `date` the test dictates.
"""

from __future__ import annotations

from pathlib import Path

from test_tools_disk import chmod_all, make_fakes, out_text, run_disk, write_fake

DATE = 'date() { if [ -f "$RUN_DIR/d1" ]; then echo 107; else : > "$RUN_DIR/d1"; echo 100; fi; }; '


def test_a_wipe_that_ran_says_its_seconds(tmp_path: Path):
    r = run_disk(tmp_path, cmd=DATE + "tools_disk_run disk-blkdiscard /dev/sda lab-pc")
    assert r.returncode == 0, (r.stdout, r.stderr)
    body = out_text(tmp_path, "disk-blkdiscard")
    assert "blkdiscard-ok" in body and body.rstrip().endswith("משך: 7 שניות")


def test_a_wipe_that_failed_still_says_how_long_and_keeps_its_exit_code(tmp_path: Path):
    box = tmp_path / "bin"
    box.mkdir()
    make_fakes(box)
    chmod_all(box, [write_fake(box, "blkdiscard", "echo broken", rc=5)])
    r = run_disk(tmp_path, cmd=DATE + "tools_disk_run disk-blkdiscard /dev/sda lab-pc", fakes=False)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert out_text(tmp_path, "disk-blkdiscard").rstrip().endswith("משך: 7 שניות")


def test_a_refused_wipe_has_no_seconds(tmp_path: Path):
    r = run_disk(tmp_path, cmd=DATE + "tools_disk_run disk-blkdiscard /dev/sda wrong-name")
    assert r.returncode == 3
    assert "משך" not in out_text(tmp_path, "disk-blkdiscard")


def test_a_clock_that_cannot_be_read_is_not_measured_not_zero(tmp_path: Path):
    r = run_disk(tmp_path, cmd="date() { return 1; }; tools_disk_run disk-blkdiscard /dev/sda lab-pc")
    assert r.returncode == 0, (r.stdout, r.stderr)
    body = out_text(tmp_path, "disk-blkdiscard")
    assert body.rstrip().endswith("משך: לא נמדד") and "0 שניות" not in body
