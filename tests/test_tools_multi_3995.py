"""#3995 (mockup 9, package B): a destructive disk tool takes several disks in one run.

The GUI sends `tool-run|<id>|/dev/sda,/dev/sdc|<confirm>`; `tools_run` hands a comma list to `tools_run_many`
(agent/lib/tools/tooldest.sh), which runs the module itself on every disk, at the same time, in its own RUN_DIR.
What is enforced here, with the real `tools_disk.sh` and fake binaries (nothing is wiped):

* every disk is run and reported on its own line, and one disk failing or unchecked does not stop the others;
* the rc is the worst one -- 1 a disk failed, else 2 one could not be checked, else 0 -- and "could not check" is
  never folded into "done" (principle 5);
* the clone stick is still refused when it is one of several (the list is copied into each disk's RUN_DIR);
* a comma anywhere but a destructive disk tool is refused, a bad element stops the run before any disk starts, and
  the framework's confirmation guard still comes first;
* the disks run at the same time (the issue's "במקביל").
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from native import requires_native
from test_tools_framework import AGENT, BASH, last, msys, posix, setup, sh

pytestmark = requires_native(("bash", BASH))

SELECTION = ["disk-blkdiscard", "disk-wipefs-all", "fsck"]
NOTDISK_MODULE = """\
tools_misc_list() { printf 'fsck|misc|בדיקה|rw|שם הקובץ\\n'; }
tools_misc_run() { printf 'misc %s arg=%s\\n' "$1" "$2" >> "$RUN_DIR/called"; echo ran; return 0; }
"""
# blkdiscard: logs START/END with its device, sleeps so that parallel runs overlap, and fails on /dev/sdb when asked
BLKDISCARD = """\
echo "START $1" >> "$FAKE_LOG"
sleep 1
if [ -n "$FAIL_DEV" ] && [ "$1" = "$FAIL_DEV" ]; then echo "blkdiscard: $1: Operation not supported" >&2; echo "END $1" >> "$FAKE_LOG"; exit 1; fi
echo "END $1" >> "$FAKE_LOG"
echo discard-ok
"""


def world(tmp_path: Path, *, disks=("sda", "sdb", "sdc"), module_extra: dict[str, str] | None = None):
    modules = {"misc": NOTDISK_MODULE, **(module_extra or {})}
    lib, run, gui, pre = setup(tmp_path, modules, fakes={"blkdiscard": BLKDISCARD, "wipefs": "echo wiped $2 >> \"$FAKE_LOG\"\n", "hostname": "echo lab-pc\n"},
                               selection=SELECTION)
    shutil.copy(AGENT / "lib" / "tools" / "tools_disk.sh", lib / "tools_disk.sh")
    root = tmp_path / "sysroot"
    for d in disks:
        (root / "sys" / "block" / d / "holders").mkdir(parents=True)
        (root / "sys" / "block" / d / "size").write_text("1000215216\n", newline="\n")
        (root / "sys" / "block" / d / "device").mkdir()
        (root / "sys" / "block" / d / "device" / "model").write_text(f"Model {d}\n", newline="\n")
    (root / "proc").mkdir()
    (root / "proc" / "mounts").write_text("tmpfs /run tmpfs rw 0 0\n", newline="\n")
    (root / "proc" / "swaps").write_text("Filename Type Size Used Priority\n", newline="\n")
    log = tmp_path / "touched.log"
    log.write_text("", encoding="utf-8")
    pre += (f"export MACHINE_NAME=lab-pc SYSROOT={posix(root)!r} FAKE_LOG={posix(log)!r} FAIL_DEV=''; "
            f"IFS_SAVE=$IFS; ")
    return run, log, pre


def run_tool(pre: str, tool: str, arg: str, confirm: str = "lab-pc", env: str = ""):
    return sh(pre + env + f"tools_run {tool} '{arg}' '{confirm}'; echo rc=$?")


def out_of(run: Path, tool: str) -> str:
    return (run / f"tool-{tool}.out").read_text(encoding="utf-8")


def test_two_disks_run_and_each_is_reported_on_its_own_line(tmp_path):
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdc")
    assert last(r) == "rc=0", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): הסתיים." in text and "דיסק sdc (Model sdc): הסתיים." in text
    assert "sdb" not in text, "a disk that was not ticked is not touched, and not named"
    assert "סיכום: 2 דיסקים — 2 הסתיימו, 0 לא נבדקו, 0 נכשלו." in text
    started = [l for l in log.read_text(encoding="utf-8").splitlines() if l.startswith("START")]
    assert sorted(started) == ["START /dev/sda", "START /dev/sdc"]


def test_the_disks_run_at_the_same_time(tmp_path):
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb,/dev/sdc")
    assert last(r) == "rc=0", (r.stdout, r.stderr)
    events = [l.split()[0] for l in log.read_text(encoding="utf-8").splitlines() if l.split()[0] in ("START", "END")]
    assert events[:3] == ["START"] * 3, f"all three started before the first one ended: {events}"


def test_a_disk_that_fails_does_not_stop_the_others_and_the_rc_is_one(tmp_path):
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb,/dev/sdc", env="FAIL_DEV=/dev/sdb; export FAIL_DEV; ")
    assert last(r) == "rc=1", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): הסתיים." in text and "דיסק sdc (Model sdc): הסתיים." in text
    assert "דיסק sdb (Model sdb): נכשל." in text
    assert "1 נכשלו" in text and "לא עצר את האחרים" in text
    ends = [l for l in log.read_text(encoding="utf-8").splitlines() if l.startswith("END")]
    assert len(ends) == 3, "the failing disk did not cut the others short"


def test_a_disk_that_could_not_be_checked_is_orange_not_done(tmp_path):
    # sdz is not a disk the kernel lists: the module refuses it with rc 2 -- "not checked", never "done"
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdz")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): הסתיים." in text
    assert "דיסק sdz: לא הצלחנו לבדוק." in text
    assert "1 לא נבדקו" in text and "0 נכשלו" in text
    assert "START /dev/sdz" not in log.read_text(encoding="utf-8")


def test_a_run_that_left_no_rc_is_not_a_success(tmp_path):
    """A disk whose run died without writing its rc (killed, or the subshell lost) is "could not check"."""
    mod = ("tools_wipe_list() { printf 'disk-blkdiscard|wipe|מחיקה|destroy|disk:הדיסק למחיקה\\n'; }\n"
           "tools_wipe_run() { echo \"started $2\" >> \"$FAKE_LOG\"; case \"$2\" in */sdb) kill -9 $BASHPID ;; esac; echo ok > \"$RUN_DIR/tool-$1.out\"; return 0; }\n")
    lib_run, log, pre = world(tmp_path, module_extra={"wipe": mod})
    (tmp_path / "lib" / "tools_disk.sh").unlink()           # the fake `wipe` module owns the id for this test
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    text = out_of(lib_run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): הסתיים." in text and "דיסק sdb (Model sdb): לא הצלחנו לבדוק." in text


def test_the_clone_stick_is_refused_even_as_one_of_several(tmp_path):
    run, log, pre = world(tmp_path)
    (run / "usb-media.disks").write_text("sdb\n", newline="\n")
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    text = out_of(run, "disk-blkdiscard")
    assert "דיסק sda (Model sda): הסתיים." in text and "דיסק sdb (Model sdb): לא הצלחנו לבדוק." in text
    assert "START /dev/sdb" not in log.read_text(encoding="utf-8"), "the stick was never wiped"


def test_a_comma_in_any_other_tool_is_refused_and_nothing_runs(tmp_path):
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "fsck", "a,b")
    assert last(r) == "rc=2", (r.stdout, r.stderr)
    assert "נתמכת רק בכלי מחיקה שבוחר דיסק" in out_of(run, "fsck")
    assert not (run / "called").exists(), "the module was never called"


def test_a_bad_element_stops_the_run_before_any_disk_starts(tmp_path):
    for bad in ("/dev/sda,../etc", "/dev/sda,/dev/", "/dev/sda,sdb", "/dev/sda,/dev/sd a"):
        sub = tmp_path / f"w{abs(hash(bad))}"
        sub.mkdir()
        run, log, pre = world(sub)
        r = run_tool(pre, "disk-blkdiscard", bad)
        assert last(r) == "rc=2", (bad, r.stdout, r.stderr)
        assert "לא הורץ דבר" in out_of(run, "disk-blkdiscard"), bad
        assert log.read_text(encoding="utf-8") == "", f"{bad}: a disk started although one element was bad"


def test_a_disk_named_twice_runs_once(tmp_path):
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sda")
    assert last(r) == "rc=0", (r.stdout, r.stderr)
    assert log.read_text(encoding="utf-8").count("START /dev/sda") == 1
    assert "סיכום: 1 דיסקים" in out_of(run, "disk-blkdiscard")


def test_the_confirmation_guard_still_comes_first(tmp_path):
    run, log, pre = world(tmp_path)
    r = run_tool(pre, "disk-blkdiscard", "/dev/sda,/dev/sdb", confirm="not-the-name")
    assert last(r) == "rc=3", (r.stdout, r.stderr)
    assert log.read_text(encoding="utf-8") == "", "nothing ran without the confirmation"


def test_the_bridge_accepts_a_comma_list_and_still_refuses_anything_else(tmp_path):
    run, log, pre = world(tmp_path)
    ok = sh(pre + "tools_on() { return 0; }; tools_gui_prep 'tool-run|disk-blkdiscard|/dev/sda,/dev/sdc|lab-pc'; echo rc=$? arg=$_arg")
    assert last(ok) == "rc=0 arg=/dev/sda,/dev/sdc", (ok.stdout, ok.stderr)
    for evil in ("/dev/sda;reboot", "/dev/sda,$(id)", "/dev/sda,`id`", "/dev/sda sdb"):
        bad = sh(pre + f"tools_on() {{ return 0; }}; tools_gui_prep 'tool-run|disk-blkdiscard|{evil}|lab-pc'; echo rc=$?")
        assert last(bad) == "rc=1", (evil, bad.stdout, bad.stderr)
