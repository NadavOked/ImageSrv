"""#3125 (חלק ב') -- נקודות מגע בדיסק בסוכן שלא נמדדו: משך וקוד יציאה לכל מחיקת טבלה, בדיקת תוכנית וכתיבת swap.

כל טסט מריץ את הפונקציה האמיתית על כלים מזויפים וקורא את **השורה** שנרשמה ב-``agent.log``
(``touch <ID>: rc=<n> ms=<n> ...``), לא את קוד היציאה. מה שהסוכן מחליט לא משתנה: אותו קוד חוזר, באותה צורה.

* B-DSK-07: ``wipe_written_gpt`` (``failmark.sh``) -- משך המחיקה, ואם היא הסתיימה; וקריאת הטבלה מחדש.
* B-DSK-08: ``sr_cancelled`` (``srgui.sh``) -- המחיקה, הניסיון השני שלה, וקריאת הטבלה מחדש.
* B-DSK-14: ``direct_send_task`` -- החזרת המקור לגודלו אחרי השידור.
* B-DSK-27: ``rb_flush`` (``readback.sh``) -- fsync לדיסק וריקון המטמון.
* B-DSK-29/31: ``validate_restore_plan`` (``sgdisk --pretend``) ו-``make_swap`` (``mkswap``).
* B-DSK-32: ``sgdisk -p`` / ``sgdisk -i`` של הקליטה.
* B-DSK-58: ה-``kill -9`` של קורא ה-fifo בביטול מגירה.
"""

from __future__ import annotations

import pytest

from agentlib import flat_lib
from native import requires_native
from test_agent import BASH, posix
from test_touch_map_wave2_agent import Room, ok
from test_direct_serial_1955 import TASK_SURROUND, _task_answer, _serial
from test_directsend import direct_run

pytestmark = requires_native(("bash", BASH))


@pytest.fixture()
def room(tmp_path):
    return Room(tmp_path)


def _written(room: Room, disk: str = "sda", serial: str = "S1") -> str:
    """A drawer this run wrote: write_started holds its serial."""
    target = room.run / "targets" / disk
    target.mkdir(parents=True, exist_ok=True)
    (target / "write_started").write_text(serial, newline="\n")
    return f"disk_serial() {{ printf %s {serial!r}; }}; target_same() {{ return 0; }}; DEVROOT={posix(room.root)}/dev; "


# --- B-DSK-07 ---------------------------------------------------------------------------------


def test_b_dsk_07_the_gpt_wipe_says_how_long_it_ran_and_its_code_and_the_reread_is_timed(room):
    room.stub("sgdisk", "sleep 0.2; exit 0")
    room.stub("blockdev", "exit 0")
    out = ok(room.sh(_written(room) + 'wipe_written_gpt sda "restore failure"; echo "rc=$?"', "sysinfo", "waits", "failmark"))
    assert out.strip().splitlines()[-1] == "rc=0"
    zap = room.one("B-DSK-07.zap")
    assert "rc=0" in zap and "timed_out=0" in zap and "ms=unknown" not in zap, zap
    assert "rc=0" in room.one("B-DSK-07.rereadpt")
    assert "wiped primary and backup GPT" in room.log                         # wave 1: still said


def test_b_dsk_07_a_wipe_that_failed_keeps_its_code_and_is_not_reported_wiped(room):
    room.stub("sgdisk", "echo 'Problem' >&2; exit 4")
    room.stub("blockdev", "exit 0")
    out = ok(room.sh(_written(room) + 'wipe_written_gpt sda "restore failure"; echo "rc=$?"', "sysinfo", "waits", "failmark"))
    assert out.strip().splitlines()[-1] == "rc=1"                             # the function's answer did not change
    assert "rc=4" in room.one("B-DSK-07.zap")
    assert room.touch_lines("B-DSK-07.rereadpt") == []                        # no table was wiped, none re-read
    assert "wiped primary and backup GPT" not in room.log


# --- B-DSK-08 ---------------------------------------------------------------------------------


def _cancel_body(room: Room) -> str:
    return (f"DEVROOT={posix(room.root)}/dev; sr_disk_ident() {{ echo X; }}; assert_target() {{ return 0; }}; "
            "target_set() { :; }; sr_gui_message() { :; }; pull_close() { :; }; mkdir -p $RUN_DIR/gui; echo X > $RUN_DIR/gui/restore.disk; "
            'sr_cancelled sda 1; echo "rc=$?"')


def test_b_dsk_08_the_cancel_wipe_and_its_second_try_are_each_timed(room):
    room.stub("sgdisk", 'n=$(cat "$RUN_DIR/n" 2>/dev/null || echo 0); echo $((n+1)) > "$RUN_DIR/n"; [ "$n" = 0 ] && exit 2; exit 0')
    room.stub("blockdev", "exit 0")
    out = ok(room.sh(_cancel_body(room), "srgui"))
    assert out.strip().splitlines()[-1] == "rc=0"
    assert "rc=2" in room.one("B-DSK-08.zap")
    assert "rc=0" in room.one("B-DSK-08.zap-retry")
    assert "rc=0" in room.one("B-DSK-08.rereadpt")


def test_b_dsk_08_a_wipe_that_failed_twice_is_two_lines_and_still_not_wiped(room):
    room.stub("sgdisk", "exit 2")
    room.stub("blockdev", "exit 0")
    out = ok(room.sh(_cancel_body(room), "srgui"))
    assert out.strip().splitlines()[-1] == "rc=1"
    assert "rc=2" in room.one("B-DSK-08.zap") and "rc=2" in room.one("B-DSK-08.zap-retry")
    assert room.touch_lines("B-DSK-08.rereadpt") == []
    assert "GPT could not be wiped" in room.log


# --- B-DSK-27 ---------------------------------------------------------------------------------


def test_b_dsk_27_the_disk_fsync_and_every_flush_are_timed(room):
    room.stub("dd", "exit 0")
    room.stub("blockdev", "exit ${FLUSH_RC:-0}")
    (room.root / "all").write_text("1|x\n2|y\n", newline="\n")
    body = (f"DEVROOT={posix(room.root)}/dev; RB_ALL={posix(room.root)}/all; node() {{ echo /dev/$1$2; }}; "
            'rb_flush sda node; echo "rc=$?"')
    assert ok(room.sh(body, "readback")).strip().splitlines()[-1] == "rc=0"
    assert "rc=0" in room.one("B-DSK-27.fsync")
    assert len(room.touch_lines("B-DSK-27.flushbufs")) == 3                   # the disk and its two partitions


def test_b_dsk_27_a_refused_fsync_keeps_its_code_and_stops_before_the_flush(room):
    room.stub("dd", "exit 5")
    room.stub("blockdev", "exit 0")
    (room.root / "all").write_text("1|x\n", newline="\n")
    body = (f"DEVROOT={posix(room.root)}/dev; RB_ALL={posix(room.root)}/all; node() {{ echo /dev/$1$2; }}; "
            'rb_flush sda node; echo "rc=$? why=$RB_WHY"')
    out = ok(room.sh(body, "readback"))
    assert out.strip().splitlines()[-1].startswith("rc=1 ") and "rc=5" in out, out
    assert "rc=5" in room.one("B-DSK-27.fsync")
    assert room.touch_lines("B-DSK-27.flushbufs") == []


# --- B-DSK-29 / B-DSK-31 ----------------------------------------------------------------------


def test_b_dsk_31_the_mkswap_is_timed_and_a_failure_keeps_its_code(room):
    room.stub("mkswap", "exit ${MKSWAP_RC:-0}")
    body = f"MKSWAP_BIN={posix(room.bin)}/mkswap; make_swap /dev/sda5 11111111-1111-1111-1111-111111111111; echo \"rc=$?\""
    assert ok(room.sh(body, "restore")).strip().splitlines()[-1] == "rc=0"
    assert "rc=0" in room.one("B-DSK-31")
    room.run.joinpath("agent.log").write_text("", encoding="utf-8")
    assert ok(room.sh("MKSWAP_RC=1; export MKSWAP_RC; " + body, "restore")).strip().splitlines()[-1] == "rc=1"
    assert "rc=1" in room.one("B-DSK-31")


def test_b_dsk_29_the_pretend_run_is_timed_and_a_refused_plan_still_refuses(room):
    room.stub("sgdisk", "exit ${PRETEND_RC:-0}")
    room.stub("blockdev", "echo 100000")
    room.stub("json_get_stub", "exit 0")
    plan = ("1|C12A7328-F81F-11D2-BA4B-00A0C93EC93B|esp|vfat|2048|1048576|p1.img|" + "a" * 64 + "|false|||\n")
    (room.root / "plan").write_text(plan, newline="\n")
    body = (f"DEVROOT={posix(room.root)}/dev; manifest_plan() {{ cat {posix(room.root)}/plan; }}; json_get() {{ echo null; }}; "
            'validate_restore_plan sda m.json; echo "rc=$? err=$PLAN_ERROR"')
    out = ok(room.sh(body, "restore"))
    assert out.strip().splitlines()[-1] == "rc=0 err=", out
    assert "rc=0" in room.one("B-DSK-29")
    out = ok(room.sh("PRETEND_RC=2; export PRETEND_RC; " + body, "restore"))
    assert "rc=1" in out and "sgdisk" in out, out
    assert "rc=2" in room.one("B-DSK-29", last=True)


# --- B-DSK-58 ---------------------------------------------------------------------------------


def test_b_dsk_58_the_kill_of_the_fifo_reader_is_timed_and_its_failure_is_still_a_warning(room):
    target = room.run / "targets" / "sda"
    target.mkdir(parents=True)
    (target / "cancel").write_text("operator", newline="\n")
    (target / "reader.pid").write_text("99999999", newline="\n")             # no such process: kill fails
    body = ("wipe_written_gpt() { return 1; }; target_set() { :; }; wait_pid() { :; }; "
            'cancel_drawer sda live; echo "rc=$?"')
    ok(room.sh(body, "verdict"))
    line = room.one("B-DSK-58.kill")
    assert "rc=1" in line, line
    assert "its fifo's reader was not stopped" in room.log                    # wave 1: still said


# --- B-DSK-14 / B-DSK-32: through the real direct send ---------------------------------------


def test_b_dsk_14_and_32_the_direct_send_times_the_restore_of_the_source_and_both_sgdisk_reads(tmp_path):
    box, run, out = direct_run(
        tmp_path, answer=_task_answer("SERIAL-A"), env={"LIB_DIR": posix(flat_lib())},   # touch.sh, as the agent has it
        pre=TASK_SURROUND.replace("shrink_restore_source() { :; }; ", "shrink_restore_source() { return 3; }; ")
        + _serial("SERIAL-A", ()) + "send_hello; ",
        call="direct_send_task")
    log = (run / "agent.log").read_text(encoding="utf-8", errors="replace")
    lines = [ln for ln in log.splitlines() if "] touch B-DSK-" in ln]
    joined = "\n".join(lines)
    assert "touch B-DSK-14: rc=3 ms=" in joined, log[-1500:]                  # the answer is the warning's, not thrown away
    assert "touch B-DSK-32.p: rc=0" in joined and "touch B-DSK-32.i: rc=0" in joined, joined


# --- B-DSK-59: every registry write is timed, and read back as before -----------------------


def test_b_dsk_59_the_hostname_writes_are_timed_one_line_per_hivewrite(tmp_path):
    from agentlib import flat_lib
    from test_captured_stdout import sh, windows_box
    script, run = windows_box(tmp_path)
    out = sh(f"export LIB_DIR={posix(flat_lib())!r}; " + script + "write_hostname sda /dev/null LAB1-05")
    assert out.returncode == 0, out.stderr
    assert '"ok": true' in out.stdout.replace('"ok":true', '"ok": true'), out.stdout     # the answer did not change
    log = (run / "agent.log").read_text(encoding="utf-8")
    assert "touch B-DSK-59.computername: rc=0 ms=" in log and "touch B-DSK-59.tcpip: rc=0 ms=" in log, log


def test_b_dsk_59_a_refused_registry_write_keeps_its_code_and_the_verify_still_fails(tmp_path):
    from agentlib import flat_lib
    from test_captured_stdout import only_json, sh, windows_box
    from test_hostname_dirty_hive_1821 import HIVEWRITE_FAILS
    script, run = windows_box(tmp_path, hivewrite=HIVEWRITE_FAILS)
    out = sh(f"export LIB_DIR={posix(flat_lib())!r}; " + script + "write_hostname sda /dev/null LAB1-05")
    assert only_json(out)["ok"] is False
    log = (run / "agent.log").read_text(encoding="utf-8")
    assert "touch B-DSK-59.computername: rc=1 ms=" in log, log


def test_b_dsk_59_the_boot_storage_dword_and_the_device_path_writes_are_timed(room):
    room.stub("hivewrite", 'if [ "$1" = -g ]; then echo 0; exit 0; fi; exit ${HW_RC:-0}')
    ok(room.sh('_boot_set_zero h.hive Key Name; echo rc=$?', "bootstorage"))
    assert "rc=0" in room.one("B-DSK-59.dword")
    ok(room.sh('DEVICE_PATH_KEY=K DEVICE_PATH_ENTRY=E; _device_path_add h.hive; echo rc=$?', "postdeploy"))
    assert "rc=0" in room.one("B-DSK-59.devicepath")
    room.run.joinpath("agent.log").write_text("", encoding="utf-8")
    ok(room.sh('HW_RC=3; export HW_RC; _boot_set_zero h.hive Key Name; echo rc=$?', "bootstorage"))
    assert "rc=3" in room.one("B-DSK-59.dword")
