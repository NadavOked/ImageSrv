"""#5157 -- negative control for `agent/lib/tools/toolmany.sh`: eleven mutants survived `test_tools_multi_3995.py`.

Mutants (one at a time, `ship.py --mutate-base`) and the test that now fails on each:

* `shrinking` removed from the busy phases / `cancelled` taken out of the final states / an unreadable-or-unknown drawer
  state no longer counts as writing  -> `test_the_toolbox_is_held_by_a_write_and_not_by_a_finished_one`
* a destroy tool whose input is not a disk accepts a comma list  -> `test_a_destroy_tool_that_does_not_take_a_disk_refuses_a_comma_list`
* the name check `*[!a-z0-9]*` loses its digits  -> `test_a_disk_name_with_digits_runs_and_one_with_other_characters_is_refused`
* an empty list (`,`) is run as zero disks  -> `test_an_empty_list_runs_nothing_and_says_so`
* the sentence "a disk that failed or was not checked did not stop the others" appears for failures only
  -> `test_the_did_not_stop_the_others_sentence_belongs_to_a_run_with_a_bad_disk`
* the disks that did not finish by the ceiling are not killed  -> `test_a_disk_past_the_ceiling_is_killed_and_reported_not_checked`
* the model keeps its sysfs padding  -> `test_the_model_loses_its_sysfs_padding`
* the per-disk line shows a blank line instead of the tool's last text  -> `test_the_line_of_a_disk_is_the_last_line_with_text`
* the per-disk folder of an earlier run is not wiped (`rm -rf` removed)  -> `test_a_folder_of_an_earlier_run_is_emptied_before_this_one_starts`
  (the other stale-result test here holds the sibling case: a result of an earlier run that this run overwrites)
"""

from __future__ import annotations

import time

import pytest
from native import requires_native
from test_tools_framework import BASH, last, sh
from test_tools_multi_3995 import (  # noqa: F401  (SELECTION: the module imports it too)
    SELECTION,
    out_of,
    run_tool,
    world,
)

pytestmark = requires_native(("bash", BASH))

WIPE = ("tools_wipe_list() {{ printf 'disk-blkdiscard|wipe|מחיקה|destroy|disk:הדיסק למחיקה\\n'; }}\n"
        "tools_wipe_run() {{ {body} }}\n")


def wipe_world(tmp_path, body: str, **kw):
    """`world` whose disk-blkdiscard is a module of this test (the real tools_disk.sh is removed)."""
    run, log, pre = world(tmp_path, module_extra={"wipe": WIPE.format(body=body)}, **kw)
    (tmp_path / "lib" / "tools_disk.sh").unlink()
    return run, log, pre


@pytest.mark.parametrize("setup, busy", [
    ("mkdir -p $RUN_DIR/lc; echo copying > $RUN_DIR/lc/phase", True),
    ("mkdir -p $RUN_DIR/lc; echo shrinking > $RUN_DIR/lc/phase", True),
    ("mkdir -p $RUN_DIR/lc; echo verifying > $RUN_DIR/lc/phase", True),
    ("mkdir -p $RUN_DIR/lc; echo idle > $RUN_DIR/lc/phase", False),
    ("mkdir -p $RUN_DIR/lc; echo done > $RUN_DIR/lc/phase", False),
    ("mkdir -p $RUN_DIR/targets/sdb; echo writing > $RUN_DIR/targets/sdb/state", True),
    ("mkdir -p $RUN_DIR/targets/sdb; echo verifying > $RUN_DIR/targets/sdb/state", True),
    ("mkdir -p $RUN_DIR/targets/sdb; echo waiting > $RUN_DIR/targets/sdb/state", True),
    ("mkdir -p $RUN_DIR/targets/sdb; : > $RUN_DIR/targets/sdb/state", True),
    ("mkdir -p $RUN_DIR/targets/sdb; echo done > $RUN_DIR/targets/sdb/state", False),
    ("mkdir -p $RUN_DIR/targets/sdb; echo failed > $RUN_DIR/targets/sdb/state", False),
    ("mkdir -p $RUN_DIR/targets/sdb; echo skipped > $RUN_DIR/targets/sdb/state", False),
    ("mkdir -p $RUN_DIR/targets/sdb; echo cancelled > $RUN_DIR/targets/sdb/state", False),
    ("mkdir -p $RUN_DIR/targets/sdb; echo done > $RUN_DIR/targets/sdb/state; mkdir -p $RUN_DIR/targets/sdc; echo writing > $RUN_DIR/targets/sdc/state", True),
    ("true", False),
])
def test_the_toolbox_is_held_by_a_write_and_not_by_a_finished_one(tmp_path, setup, busy):
    _, _, pre = world(tmp_path)
    r = sh(pre + setup + "; tools_load; tools_busy; echo rc=$?")
    assert last(r) == ("rc=0" if busy else "rc=1"), (setup, r.stdout, r.stderr)


def test_a_destroy_tool_that_does_not_take_a_disk_refuses_a_comma_list(tmp_path):
    # `fsck` is a destroy tool here whose input is a file name, not a disk: a comma is never "several disks"
    text_destroy = "tools_misc_list() { printf 'fsck|misc|בדיקה|destroy|text:שם הקובץ\\n'; }\n" \
                   "tools_misc_run() { printf 'misc %s arg=%s\\n' \"$1\" \"$2\" >> \"$RUN_DIR/called\"; echo ran; return 0; }\n"
    run, _, pre = world(tmp_path, module_extra={"misc": text_destroy})
    r = run_tool(pre, "fsck", "a,b")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    assert "נתמכת רק בכלי מחיקה שבוחר דיסק" in out_of(run, "fsck")
    assert not (run / "called").exists(), "the module was never called"


def test_a_disk_name_with_digits_runs_and_one_with_other_characters_is_refused(tmp_path):
    run, log, pre = world(tmp_path, disks=("nvme0n1", "sda"))
    r = run_tool(pre, "disk-blkdiscard", "/dev/nvme0n1,/dev/sda")
    assert last(r) == "rc=0", (r.stdout, r.stderr)
    assert "דיסק nvme0n1 (Model nvme0n1): הסתיים." in out_of(run, "disk-blkdiscard")
    assert sorted(l for l in log.read_text(encoding="utf-8").splitlines() if l.startswith("START")) == \
        ["START /dev/nvme0n1", "START /dev/sda"]
    for bad in ("/dev/sda,/dev/SDB", "/dev/sda,/dev/sd-b", "/dev/sda,/dev/sd_b", "/dev/sda,/dev/sd.b"):
        sub = tmp_path / f"w{abs(hash(bad))}"
        sub.mkdir()
        run2, log2, pre2 = world(sub)
        r2 = run_tool(pre2, "disk-blkdiscard", bad)
        assert last(r2) == "rc=2", (bad, r2.stdout, r2.stderr)
        assert "אינו דיסק" in out_of(run2, "disk-blkdiscard") and log2.read_text(encoding="utf-8") == "", bad


def test_an_empty_list_runs_nothing_and_says_so(tmp_path):
    # tools_run only routes a list with a comma here, and a bare "," is refused as an element first; the function itself
    # still has to refuse a list with no disk in it (called directly, as the dispatch of another caller would)
    _, log, pre = world(tmp_path)
    r = sh(pre + "tools_load; tools_run_many disk-blkdiscard '' lab-pc 'x|y|z|destroy|disk:d'; echo rc=$?")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    assert "לא נבחר דיסק. לא הורץ דבר." in r.stdout and "סיכום" not in r.stdout
    assert log.read_text(encoding="utf-8") == ""


def test_the_did_not_stop_the_others_sentence_belongs_to_a_run_with_a_bad_disk(tmp_path):
    run, _, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=0" and "לא עצר את האחרים" not in out_of(run, "disk-blkdiscard"), (r.stdout, r.stderr)
    sub = tmp_path / "unchecked"
    sub.mkdir()
    run2, _, pre2 = world(sub)
    r2 = run_tool(pre2, "disk-blkdiscard", "/dev/sda,/dev/sdz")          # sdz: not checked, nothing failed
    assert last(r2) == "rc=2", (r2.stdout, r2.stderr)
    text = out_of(run2, "disk-blkdiscard")
    assert "0 נכשלו" in text and "לא עצר את האחרים" in text, text


def test_a_disk_past_the_ceiling_is_killed_and_reported_not_checked(tmp_path):
    run, _, pre = wipe_world(tmp_path, 'sleep 4; echo late > "$RUN_DIR/tool-$1.out"; return 0;')
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb", env="WAIT_TOOLS_MULTI_S=1; export WAIT_TOOLS_MULTI_S; ")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): לא הצלחנו לבדוק." in text and "דיסק sdb (Model sdb): לא הצלחנו לבדוק." in text
    time.sleep(6)                                                          # past the 4 s the module would have taken
    assert not list(run.glob("multi-*/rc")), "a killed disk never writes its rc afterwards"


def test_the_model_loses_its_sysfs_padding(tmp_path):
    run, _, pre = world(tmp_path)
    (tmp_path / "sysroot" / "sys" / "block" / "sda" / "device" / "model").write_text("Samsung SSD 860    \n", newline="\n")
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=0", (r.stdout, r.stderr)
    assert "דיסק sda (Samsung SSD 860): הסתיים." in out_of(run, "disk-blkdiscard")


def test_the_line_of_a_disk_is_the_last_line_with_text(tmp_path):
    run, _, pre = wipe_world(tmp_path, "printf 'first\\nthe last result\\n\\n  \\n' > \"$RUN_DIR/tool-$1.out\"; return 0;")
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=0", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): הסתיים. the last result" in text and "דיסק sdb (Model sdb): הסתיים. the last result" in text


def test_a_stale_result_of_an_earlier_run_is_not_read_as_this_ones(tmp_path):
    run, _, pre = wipe_world(tmp_path, 'sleep 1; echo "boom" > "$RUN_DIR/tool-$1.out"; return 1;')
    stale = run / "multi-disk-blkdiscard-1"
    stale.mkdir()
    (stale / "rc").write_text("0\n")
    (stale / "tool-disk-blkdiscard.out").write_text("stale success\n")
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=1", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): נכשל. boom" in text and "stale success" not in text, text


def test_a_folder_of_an_earlier_run_is_emptied_before_this_one_starts(tmp_path):
    run, _, pre = wipe_world(tmp_path, "return 1;")             # this run's tool writes nothing at all
    for n in (1, 2):
        stale = run / f"multi-disk-blkdiscard-{n}"
        stale.mkdir()
        (stale / "tool-disk-blkdiscard.out").write_text("stale success\n")
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=1", (r.stdout, r.stderr)
    assert "stale success" not in out_of(run, "disk-blkdiscard")
