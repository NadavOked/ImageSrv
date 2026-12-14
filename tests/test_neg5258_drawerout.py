"""#5258 (child of #5179) -- drawerout.sh: the safe detach of a written disk, by value.

test_line_wait_3181 and test_prodline_newdisk_3181 run it inside a whole production-line round. Here each function
is called alone with the kernel, blockdev, hdparm and dmesg faked, so a line that only changes WHICH call is made,
IN WHAT ORDER, or what the file says is seen by its value (negative control: see the PR body).
"""

from __future__ import annotations

import os
import stat
import subprocess
import time
from pathlib import Path

import pytest

from native import requires_native
from test_agent import AGENT, BASH, posix

pytestmark = requires_native(("bash", BASH), why="the agent's shell")

SCRIPT = r'''
export RUN_DIR="$T/run" SYSROOT="$T/sys" DEVROOT="$T/dev" LOG_FILE="$T/agent.log" CHUNK_DIR="$T/chunk" PATH="$T/bin:$PATH"
mkdir -p "$RUN_DIR/targets" "$CHUNK_DIR" "$T/sys/proc"
log() { echo "$*" >> "$LOG_FILE"; }
prodline_on() { [ -e "$T/prodline" ]; }
target_same() { [ ! -e "$T/notsame.$1" ]; }
target_bound_serial() { echo "SER-$1"; }
drawer_port_gone() { grep -q "PULLED $1" "$2"; }
dmesg() { echo x >> "$T/dmesg.calls"; cat "$T/dmesg.txt"; [ ! -e "$T/dmesg.fail" ]; }   # what it printed before it failed is there
. ''' + "{agent}" + r'''/lib/restore/drawerout.sh
_drawer_out_delete() { echo "delete $1" >> "$T/calls"; [ ! -e "$T/delete.fail" ] || return 1; [ -e "$T/delete.keeps" ] || rm -rf "$SYSROOT/sys/block/$1"; }
'''


def _bin(tmp: Path) -> None:
    b = tmp / "bin"
    b.mkdir(parents=True, exist_ok=True)
    for name, fail in (("blockdev", "BD_FAIL"), ("hdparm", "HD_FAIL")):
        p = b / name
        p.write_text("#!/bin/sh\n"
                     'a=$(printf "%s" "$*" | sed "s|$T/dev|/dev|g")\n'   # DEVROOT is the test's own: the stub says /dev, as on a drive
                     f'echo "{name} $a" >> "$T/calls"\n'
                     f'case " $a " in *" ${fail} "*) exit 1 ;; esac\nexit 0\n', encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IEXEC)


def _disk(tmp: Path, name: str, parts=("1", "2"), rotational: str | None = "0") -> None:
    d = tmp / "sys" / "sys" / "block" / name
    (d / "queue").mkdir(parents=True)
    if rotational is not None:
        (d / "queue" / "rotational").write_text(rotational + "\n")
    for p in parts:
        (d / f"{name}{p}").mkdir()
        (d / f"{name}{p}" / "partition").write_text(p + "\n")
    (d / f"{name}junk").mkdir()   # starts with the disk's name, is not a partition


def _target(tmp: Path, dev: str, **files: str) -> Path:
    t = tmp / "run" / "targets" / dev
    t.mkdir(parents=True, exist_ok=True)
    for k, v in files.items():
        (t / k).write_text(v, encoding="utf-8")
    return t


def _run(tmp: Path, body: str, **env: str) -> subprocess.CompletedProcess:
    _bin(tmp)
    e = dict(os.environ, T=posix(tmp), **env)
    return subprocess.run([BASH, "-c", SCRIPT.replace("{agent}", posix(AGENT)) + body], env=e, capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=60)


def _calls(tmp: Path) -> list[str]:
    f = tmp / "calls"
    return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


def _log(tmp: Path) -> str:
    f = tmp / "agent.log"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_the_kernel_gets_a_few_seconds_to_drop_the_node_by_default(tmp_path):
    assert _run(tmp_path, 'echo "$DRAWER_OUT_GONE_S"').stdout.strip() == "5"


def test_partitions_are_flushed_first_then_the_disk_then_the_kernel_is_asked_to_delete_it(tmp_path):
    _disk(tmp_path, "sda")
    out = _run(tmp_path, '_drawer_out sda; echo rc=$?')
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert _calls(tmp_path) == ["blockdev --flushbufs /dev/sda1", "blockdev --flushbufs /dev/sda2",
                                "blockdev --flushbufs /dev/sda", "delete sda"]


def test_a_spinning_disk_is_stopped_after_the_flush_and_an_ssd_is_not(tmp_path):
    _disk(tmp_path, "sda", rotational="1")
    _disk(tmp_path, "sdb", rotational="0")
    _disk(tmp_path, "sdc", rotational=None)
    _run(tmp_path, '_drawer_out sda; _drawer_out sdb; _drawer_out sdc')
    calls = _calls(tmp_path)
    assert calls.count("hdparm -y /dev/sda") == 1 and not [c for c in calls if c.startswith("hdparm") and c.endswith("sdb")]
    assert not [c for c in calls if c.startswith("hdparm") and c.endswith("sdc")], "unknown = not stopped"
    assert calls.index("blockdev --flushbufs /dev/sda") < calls.index("hdparm -y /dev/sda") < calls.index("delete sda")


def test_a_disk_that_would_not_stop_is_still_detached_and_it_is_said(tmp_path):
    _disk(tmp_path, "sda", rotational="1")
    out = _run(tmp_path, '_drawer_out sda; echo rc=$?', HD_FAIL="-y")
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert "delete sda" in _calls(tmp_path)
    assert "sda: הדיסק לא נעצר (hdparm -y)" in _log(tmp_path)


def test_a_partition_that_would_not_flush_stops_everything_and_is_named(tmp_path):
    _disk(tmp_path, "sda")
    out = _run(tmp_path, '_drawer_out sda; echo "rc=$? why=$DO_WHY"', BD_FAIL="/dev/sda2")
    assert out.stdout.strip() == "rc=1 why=ריקון המטמון של sda2 נכשל", out.stdout
    assert _calls(tmp_path) == ["blockdev --flushbufs /dev/sda1", "blockdev --flushbufs /dev/sda2"]


def test_a_disk_that_would_not_flush_is_not_deleted(tmp_path):
    _disk(tmp_path, "sda")
    out = _run(tmp_path, '_drawer_out sda; echo "rc=$? why=$DO_WHY"', BD_FAIL="/dev/sda")
    assert out.stdout.strip().startswith("rc=1 why=ריקון המטמון של הדיסק נכשל"), out.stdout
    assert "delete sda" not in _calls(tmp_path)


def test_a_kernel_that_refuses_the_delete_is_named(tmp_path):
    _disk(tmp_path, "sda")
    (tmp_path / "delete.fail").write_text("")
    out = _run(tmp_path, '_drawer_out sda; echo "rc=$? why=$DO_WHY"')
    assert out.stdout.strip() == "rc=1 why=הקרנל לא קיבל את בקשת הניתוק (device/delete)", out.stdout


def test_a_node_that_stays_is_a_failure_after_the_whole_wait_and_not_before(tmp_path):
    _disk(tmp_path, "sda")
    (tmp_path / "delete.keeps").write_text("")
    t0 = time.monotonic()
    out = _run(tmp_path, '_drawer_out sda; echo "rc=$? why=$DO_WHY"', DRAWER_OUT_GONE_S="1")
    took = time.monotonic() - t0
    assert out.stdout.strip() == "rc=1 why=ההתקן לא יצא מהקרנל תוך 1 שניות אחרי הניתוק", out.stdout
    assert took >= 0.9, f"gave up after {took:.2f}s: the wait is GONE_S seconds, in tenths"


def test_a_node_that_leaves_a_moment_later_is_a_success(tmp_path):
    _disk(tmp_path, "sda")
    (tmp_path / "delete.keeps").write_text("")
    body = ('( sleep 0.4; rm -rf "$SYSROOT/sys/block/sda" ) & '
            '_drawer_out sda; echo rc=$?; wait')
    out = _run(tmp_path, body, DRAWER_OUT_GONE_S="3")
    assert out.stdout.split() == ["rc=0"], (out.stdout, out.stderr)


# --- drawer_out_detach --------------------------------------------------------------------------------------------

def _line(tmp: Path, dev="sda", state="done", readback="verified", **files: str) -> Path:
    _disk(tmp, dev)
    (tmp / "prodline").write_text("")
    (tmp / "sys" / "proc").mkdir(parents=True, exist_ok=True)
    (tmp / "sys" / "proc" / "uptime").write_text("123.45 678.90\n")
    return _target(tmp, dev, state=state + "\n", readback=readback + "\n", seen="SER|3|ata1\n", **files)


@pytest.mark.parametrize("readback", ["verified", "sampled"])
def test_a_done_and_read_back_disk_is_detached_and_stamped_with_the_uptime_it_happened_at(tmp_path, readback):
    t = _line(tmp_path, readback=readback)
    out = _run(tmp_path, "drawer_out_detach sda; echo rc=$?")
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert (t / "detached").read_text() == "123.45\n"
    assert not (t / "detach_failed").exists()
    assert "sda (serial SER-sda, חריץ 3): נותק בבטחה -- אפשר להוציא" in _log(tmp_path)
    assert "delete sda" in _calls(tmp_path)


def test_without_an_uptime_the_detach_is_still_marked_with_an_empty_file(tmp_path):
    t = _line(tmp_path)
    (tmp_path / "sys" / "proc" / "uptime").unlink()
    _run(tmp_path, "drawer_out_detach sda")
    assert (t / "detached").exists() and (t / "detached").read_text() == ""


def test_outside_a_production_line_nothing_is_detached(tmp_path):
    t = _line(tmp_path)
    (tmp_path / "prodline").unlink()
    out = _run(tmp_path, "drawer_out_detach sda; echo rc=$?")
    assert out.stdout.split() == ["rc=0"] and _calls(tmp_path) == [] and not (t / "detached").exists()


@pytest.mark.parametrize("state", ["writing", "verifying", "failed", "cancelled"])
def test_a_drawer_that_is_not_done_is_left_alone_and_not_marked(tmp_path, state):
    t = _line(tmp_path, state=state)
    _run(tmp_path, "drawer_out_detach sda")
    assert _calls(tmp_path) == [] and not (t / "detached").exists() and not (t / "detach_failed").exists()


@pytest.mark.parametrize("mark", ["detached", "detach_failed"])
def test_a_drawer_already_decided_is_not_detached_again(tmp_path, mark):
    t = _line(tmp_path, **{mark: "1.0\n"})
    _run(tmp_path, "drawer_out_detach sda")
    assert _calls(tmp_path) == [] and (t / mark).read_text() == "1.0\n"


@pytest.mark.parametrize("readback", ["", "failed", "none"])
def test_a_disk_that_was_not_read_back_stays_attached_and_is_marked_failed_once(tmp_path, readback):
    t = _line(tmp_path, readback=readback)
    _run(tmp_path, "drawer_out_detach sda; drawer_out_detach sda")
    assert _calls(tmp_path) == [] and (t / "detach_failed").exists() and not (t / "detached").exists()
    assert _log(tmp_path).count("sda: נכתב, ולא אומת בקריאה חוזרת") == 1


def test_a_name_that_is_another_disk_now_is_never_deleted(tmp_path):
    t = _line(tmp_path)
    (tmp_path / "notsame.sda").write_text("")
    _run(tmp_path, "drawer_out_detach sda")
    assert _calls(tmp_path) == [] and (t / "detach_failed").exists() and not (t / "detached").exists()
    assert "sda: הדיסק שבשם הזה אינו הדיסק שנכתב -- אינו מנותק" in _log(tmp_path)


def test_a_failed_detach_is_marked_with_the_reason_in_the_log_and_never_says_detached(tmp_path):
    t = _line(tmp_path)
    (tmp_path / "delete.fail").write_text("")
    _run(tmp_path, "drawer_out_detach sda")
    assert (t / "detach_failed").exists() and not (t / "detached").exists()
    log = _log(tmp_path)
    assert "sda: הניתוק הבטוח נכשל -- הקרנל לא קיבל את בקשת הניתוק (device/delete). הדיסק נכתב, ואינו מוצע להוצאה" in log
    assert "נותק בבטחה" not in log


def test_each_target_is_decided_on_its_own(tmp_path):
    a = _line(tmp_path, "sda")
    b = _line(tmp_path, "sdb", readback="none")
    _run(tmp_path, "drawer_out_detach sda sdb")
    assert (a / "detached").exists() and (b / "detach_failed").exists() and not (b / "detached").exists()


def test_the_slot_a_disk_was_chosen_in_is_the_middle_field_of_seen_and_unknown_is_a_question_mark(tmp_path):
    _target(tmp_path, "sda", seen="SERIAL|7|ata3\n")
    _target(tmp_path, "sdb")
    out = _run(tmp_path, 'echo "[$(disk_port_kept sda)][$(disk_port_kept sdb)][$(disk_port_kept sdz)]"')
    assert out.stdout.strip() == "[7][?][?]", out.stdout


# --- drawer_out_tick ----------------------------------------------------------------------------------------------

def _dmesg(tmp: Path, *lines: str) -> None:
    (tmp / "dmesg.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_a_detached_disk_is_removed_by_a_line_the_kernel_said_after_the_detach(tmp_path):
    t = _target(tmp_path, "sda", detached="100.00\n")
    _dmesg(tmp_path, "[   99.50] PULLED sda", "[  120.25] PULLED sda")
    out = _run(tmp_path, "drawer_out_tick; echo rc=$?")
    assert out.stdout.split() == ["rc=0"], out.stderr
    assert (t / "removed").exists()
    assert "sda (חריץ ?): הדיסק שנותק הוצא מהמגירה" in _log(tmp_path)


def test_lines_before_the_detach_are_not_its_pull_and_the_stamp_itself_counts(tmp_path):
    t = _target(tmp_path, "sda", detached="100.00\n")
    _dmesg(tmp_path, "[   99.99] PULLED sda", "[   12.00] PULLED sda")
    _run(tmp_path, "drawer_out_tick")
    assert not (t / "removed").exists(), "what the kernel said before the delete is the round's own write"
    _dmesg(tmp_path, "[  100.00] PULLED sda")
    _run(tmp_path, "drawer_out_tick")
    assert (t / "removed").exists(), "a line stamped at the very second of the detach was after it"


def test_a_line_about_another_disk_removes_nobody(tmp_path):
    a = _target(tmp_path, "sda", detached="1.0\n")
    b = _target(tmp_path, "sdb", detached="1.0\n")
    _dmesg(tmp_path, "[  50.00] PULLED sdb")
    _run(tmp_path, "drawer_out_tick")
    assert not (a / "removed").exists() and (b / "removed").exists()


def test_a_disk_never_detached_or_with_an_empty_stamp_is_not_looked_for(tmp_path):
    n = _target(tmp_path, "sda")
    e = _target(tmp_path, "sdb", detached="")
    _dmesg(tmp_path, "[  50.00] PULLED sda", "[  50.00] PULLED sdb")
    out = _run(tmp_path, "drawer_out_tick; echo rc=$?")
    assert out.stdout.split() == ["rc=0"]
    assert not (n / "removed").exists() and not (e / "removed").exists()
    assert not (tmp_path / "dmesg.calls").exists(), "nothing to look for: the kernel log is not read"


def test_when_every_detached_disk_is_removed_the_kernel_log_is_not_read_again(tmp_path):
    _target(tmp_path, "sda", detached="1.0\n", removed="")
    _dmesg(tmp_path, "[  50.00] PULLED sda")
    _run(tmp_path, "drawer_out_tick")
    assert not (tmp_path / "dmesg.calls").exists()


def test_a_kernel_log_that_was_not_read_is_not_a_pull_and_is_asked_again(tmp_path):
    t = _target(tmp_path, "sda", detached="1.0\n")
    (tmp_path / "dmesg.fail").write_text("")
    _dmesg(tmp_path, "[  50.00] PULLED sda")
    out = _run(tmp_path, "drawer_out_tick; echo rc=$?")
    assert out.stdout.split() == ["rc=0"] and not (t / "removed").exists()
    (tmp_path / "dmesg.fail").unlink()
    _run(tmp_path, "drawer_out_tick")
    assert (t / "removed").exists()


def test_the_scratch_files_of_the_tick_are_cleaned(tmp_path):
    _target(tmp_path, "sda", detached="1.0\n")
    _dmesg(tmp_path, "[  50.00] PULLED sda")
    _run(tmp_path, "drawer_out_tick")
    assert not (tmp_path / "chunk" / "dmesg.out").exists() and not (tmp_path / "chunk" / "dmesg.out.after").exists()


# --- drawer_out_json ----------------------------------------------------------------------------------------------

def test_the_report_says_detached_and_removed_each_only_when_it_is_so(tmp_path):
    _target(tmp_path, "sda")
    _target(tmp_path, "sdb", detached="1.0\n")
    _target(tmp_path, "sdc", detached="1.0\n", removed="")
    out = _run(tmp_path, 'echo "[$(drawer_out_json sda)][$(drawer_out_json sdb)][$(drawer_out_json sdc)]"')
    assert out.stdout.strip() == '[][,"detached":true][,"detached":true,"removed":true]', out.stdout
