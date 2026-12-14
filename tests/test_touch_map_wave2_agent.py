"""מפת המגע, גל 2 (#3118, #3125, #3126) -- הסוכן: נקודות מגע שנמדדות.

``agent/lib/core/touch.sh`` כותב שורה אחת לכל נקודה: ``touch <ID>: rc=<n> ms=<n> ...`` אל
``agent.log`` (ה-tail שהשרת שומר). כל טסט כאן מריץ את הפונקציה האמיתית על כלים מזויפים
וקורא את **השורה**, לא את קוד היציאה. ``ms`` הוא הפרש ה-``/proc/uptime`` (10ms); שעון שלא
נקרא הוא ``unknown`` ולא 0.

* ה-helper: ``touch_run``, ``touch_begin``/``touch_end``, ``touch_lap_*``, ו-fallback של common.sh.
* הדיסק: B-DSK-04/11/13/16/17/19/25/35/36/37/41/42/43/46/47/50.
* הרשת: B-NET-01/02/03/05/06/07/23/25/26/27.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from agentlib import flat_lib
from native import requires_native
from test_agent import AGENT, BASH, REPO, _stub, posix

pytestmark = requires_native(("bash", BASH))

LIB = AGENT / "lib"


class Room:
    """חדר: RUN_DIR, SYSROOT עם /proc/uptime מזויף, ותיקיית stubs בראש ה-PATH."""

    def __init__(self, tmp_path: Path, uptime: str | None = "100.00 1.0") -> None:
        self.root = tmp_path / "room"
        self.run = self.root / "run"
        self.sysroot = self.root / "sys"
        self.bin = self.root / "bin"
        for d in (self.run, self.sysroot / "proc", self.bin):
            d.mkdir(parents=True, exist_ok=True)
        if uptime is not None:
            self.set_uptime(uptime)
        self.libs: tuple[str, ...] = ()

    def set_uptime(self, text: str) -> None:
        (self.sysroot / "proc" / "uptime").write_text(text + "\n", newline="\n")

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(f"#!/bin/sh\n{body}\n", newline="\n")
        path.chmod(0o755)

    @property
    def log(self) -> str:
        path = self.run / "agent.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def sh(self, body: str, *libs: str, lib_dir: bool = True, env: str = "") -> subprocess.CompletedProcess:
        flat = posix(flat_lib())
        src = "".join(f". {flat}/{n}.sh; " for n in ("common", *libs))
        script = (f'export PATH="$(cd {posix(self.bin)} && pwd):/usr/bin:/bin:$PATH" RUN_DIR={posix(self.run)!r} '
                  f"SYSROOT={posix(self.sysroot)!r} IMAGESRV_TEST=1 {env}; "
                  + (f"export LIB_DIR={flat!r}; " if lib_dir else "") + src + body)
        return subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL)

    def one(self, ident: str, *, last: bool = False) -> str:
        """``touch <ident>:`` line -- the first (or last); a missing one is a message, not an IndexError."""
        lines = self.touch_lines(ident)
        assert lines, f"no 'touch {ident}:' line was written. agent.log: {self.log!r}"
        return lines[-1 if last else 0]

    def touch_lines(self, ident: str) -> list[str]:
        return [ln for ln in self.log.splitlines() if re.search(rf"\] touch {re.escape(ident)}:", ln)]


@pytest.fixture()
def room(tmp_path):
    return Room(tmp_path)


def ok(proc: subprocess.CompletedProcess) -> str:
    assert proc.returncode == 0, f"rc={proc.returncode}\n{proc.stderr}\n{proc.stdout}"
    return proc.stdout


# --- ה-helper ---------------------------------------------------------------------------------


def test_touch_run_returns_the_commands_rc_and_logs_rc_and_ms(room):
    room.stub("tool", f"printf '100.75 1.0\\n' > {posix(room.sysroot)}/proc/uptime; echo out; exit 3")
    proc = room.sh("touch_run X-1 tool; echo \"rc=$?\"")
    assert ok(proc).splitlines() == ["out", "rc=3"]
    line = room.one("X-1")
    assert line.endswith("touch X-1: rc=3 ms=750"), line


def test_a_decimal_with_a_leading_zero_is_not_read_as_octal(room):
    """busybox ash: ``$((08))`` is an error. ``100.08`` is 80 ms after ``100.00``."""
    room.stub("tool", f"printf '100.08 1.0\\n' > {posix(room.sysroot)}/proc/uptime")
    ok(room.sh("touch_run X-2 tool"))
    assert room.one("X-2").endswith("rc=0 ms=80"), room.log


def test_a_clock_that_cannot_be_read_is_unknown_never_zero(tmp_path):
    room = Room(tmp_path, uptime=None)
    room.stub("tool", "exit 0")
    ok(room.sh("touch_run X-3 tool"))
    assert room.one("X-3").endswith("rc=0 ms=unknown"), room.log


def test_a_clock_that_runs_backwards_is_unknown_never_zero(room):
    room.stub("tool", f"printf '99.00 1.0\\n' > {posix(room.sysroot)}/proc/uptime")
    ok(room.sh("touch_run X-4 tool"))
    assert room.one("X-4").endswith("ms=unknown"), room.log


def test_a_redirect_on_the_touch_run_line_does_not_pull_the_touch_line_into_the_file(room):
    """``touch_run ... >> "$LOG_FILE" 2>&1`` כמו בכל אתר: השורה נכתבת ישירות ל-agent.log, ולא
    מכפילה את עצמה דרך ה-redirect של הקורא."""
    room.stub("tool", "echo from-the-tool; echo err-of-the-tool >&2")
    out = room.root / "caller.out"
    ok(room.sh(f"touch_run X-5 tool >> {posix(out)} 2>&1"))
    assert out.read_text(encoding="utf-8").splitlines() == ["from-the-tool", "err-of-the-tool"]
    assert len(room.touch_lines("X-5")) == 1


def test_begin_and_end_log_a_note_and_the_end_rc(room):
    ok(room.sh(f"touch_begin; printf '101.10 1.0\\n' > {posix(room.sysroot)}/proc/uptime; "
               "touch_end X-6 1 'bytes=5 why=none'"))
    assert room.one("X-6").endswith("touch X-6: rc=1 ms=1100 bytes=5 why=none"), room.log


def test_a_lap_summary_counts_calls_failures_and_the_slowest(room):
    up = f"{posix(room.sysroot)}/proc/uptime"
    ok(room.sh(
        f"touch_lap_reset; touch_lap_begin; printf '100.20 1\\n' > {up}; touch_lap_end 0; "
        f"touch_lap_begin; printf '100.90 1\\n' > {up}; touch_lap_end 1; "
        f"touch_lap_begin; printf '100.95 1\\n' > {up}; touch_lap_end 0; touch_lap_say X-7"))
    assert room.one("X-7").endswith("calls=3 failed=1 ms_total=950 ms_max=700 unmeasured=0"), room.log


def test_a_lap_whose_clock_is_gone_is_unmeasured_not_zero(tmp_path):
    room = Room(tmp_path, uptime=None)
    ok(room.sh("touch_lap_reset; touch_lap_begin; touch_lap_end 0; touch_lap_say X-8"))
    assert room.one("X-8").endswith("calls=1 failed=0 ms_total=0 ms_max=0 unmeasured=1"), room.log


def test_where_touch_sh_is_not_shipped_the_command_still_runs_unmeasured(room):
    """הפולבק של common.sh: בלי LIB_DIR (טסט שטוען ספריות ישירות, או הקשר שלא נארז בו touch.sh) הפקודה
    רצה ו-rc שלה חוזר; פשוט אין שורה."""
    room.stub("tool", "echo ran; exit 4")
    proc = room.sh("touch_run X-9 tool; echo \"rc=$?\"; touch_begin; touch_end X-9 0; touch_lap_begin", lib_dir=False)
    assert ok(proc).splitlines() == ["ran", "rc=4"]
    assert room.touch_lines("X-9") == []


def test_touch_sh_is_a_shipped_lib_that_init_sources_and_common_loads():
    """test_every_lib_file_is_loaded_and_packed דורש `. "$LIB_DIR/touch.sh"` ב-init או ב-imagesrv-agent."""
    init = (AGENT / "init").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/touch.sh"' in init
    common = (LIB / "core" / "common.sh").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/touch.sh"' in common and "touch_run() { shift;" in common


# --- הדיסק -------------------------------------------------------------------------------------


def test_b_dsk_16_ext_grow_logs_fsck_and_resize_and_a_bad_fsck_stops_before_the_resize(room):
    room.stub("e2fsck", "exit ${E2FSCK_RC:-0}")
    room.stub("resize2fs", "exit ${RESIZE_RC:-0}")
    ok(room.sh('grow_filesystem ext4 /dev/sda3', "grow"))
    assert "rc=0" in room.one("B-DSK-16.e2fsck")
    assert "rc=0" in room.one("B-DSK-16.resize2fs")
    room.run.joinpath("agent.log").write_text("", encoding="utf-8")
    proc = room.sh('E2FSCK_RC=4; export E2FSCK_RC; grow_filesystem ext4 /dev/sda3; echo "rc=$?"', "grow")
    assert ok(proc).strip().splitlines()[-1] == "rc=1"
    assert "rc=4" in room.one("B-DSK-16.e2fsck")
    assert room.touch_lines("B-DSK-16.resize2fs") == []                      # אחרי fsck שנכשל לא מותחים


@pytest.mark.parametrize("fs, tool", [("btrfs", "btrfs"), ("xfs", "xfs_growfs")])
def test_b_dsk_17_btrfs_and_xfs_grow_log_the_mount_the_resize_and_the_umount(room, fs, tool):
    room.stub("mount", "exit 0")
    room.stub("umount", "exit ${UMOUNT_RC:-0}")
    room.stub(tool, "exit 0")
    ok(room.sh(f"grow_filesystem {fs} /dev/sda4", "grow"))
    for step in ("mount", tool, "umount"):
        line = room.one(f"B-DSK-17.{step}")
        assert "rc=0" in line, line
    proc = room.sh(f'UMOUNT_RC=32; export UMOUNT_RC; grow_filesystem {fs} /dev/sda4; echo "rc=$? grew=$GROW_GREW"', "grow")
    assert ok(proc).strip().splitlines()[-1] == "rc=1 grew=1"
    assert "rc=32" in room.one("B-DSK-17.umount", last=True)


def test_b_dsk_19_the_ntfs_grow_logs_both_ntfsfix_runs_and_the_resize(room):
    room.stub("ntfs-state", "exit 0")
    room.stub("ntfsfix", "exit 0")
    room.stub("ntfsresize", "echo resized; exit ${RESIZE_RC:-0}")
    ok(room.sh("ntfs_grow_target /dev/sda2", "grow", "ntfsunhib", env="NTFSPROBE=ntfs-state"))
    assert "rc=0" in room.one("B-DSK-19.ntfsfix-b")
    assert "rc=0" in room.one("B-DSK-19.ntfsresize")
    assert "rc=0" in room.one("B-DSK-19.ntfsfix-d")
    room.run.joinpath("agent.log").write_text("", encoding="utf-8")
    proc = room.sh("RESIZE_RC=1; export RESIZE_RC; ntfs_grow_target /dev/sda2; echo \"rc=$?\"", "grow", "ntfsunhib",
                   env="NTFSPROBE=ntfs-state")
    assert ok(proc).strip().splitlines()[-1] == "rc=1"
    assert "rc=1" in room.one("B-DSK-19.ntfsresize")
    assert room.touch_lines("B-DSK-19.ntfsfix-d") == []                      # אחרי resize שנכשל אין ניקוי אחרון


def test_b_dsk_13_the_shrunk_sources_restore_logs_the_resize_and_the_fix(room):
    room.stub("ntfsresize", "exit ${RESIZE_RC:-0}")
    room.stub("ntfsfix", "exit 0")
    body = ("partition_node() { echo /dev/sda1; }; _shrink_gpt() { return 0; }; "
            "_shrink_restore_one sda 1 2048 100 200 TYPE UGUID name 0; echo \"rc=$?\"")
    assert ok(room.sh(body, "shrink")).strip().splitlines()[-1] == "rc=0"
    assert "rc=0" in room.one("B-DSK-13.ntfsresize")
    assert "rc=0" in room.one("B-DSK-13.ntfsfix")
    room.run.joinpath("agent.log").write_text("", encoding="utf-8")
    proc = room.sh("RESIZE_RC=2; export RESIZE_RC; " + body, "shrink")
    assert ok(proc).strip().splitlines()[-1] == "rc=1"
    assert "rc=2" in room.one("B-DSK-13.ntfsresize")
    assert room.touch_lines("B-DSK-13.ntfsfix") == []


def test_b_dsk_25_the_speed_verdict_is_timed_and_its_non_zero_is_not_thrown_away(room):
    body = ("target_set() { :; }; disk_fits() { return 0; }; plan_gate() { return 0; }; write_check() { return 0; }; "
            "write_speed_verdict() { return 1; }; write_check_round /m sda; echo \"rc=$?\"")
    assert ok(room.sh(body, "writecheck")).strip().splitlines()[-1] == "rc=0"          # ההתנהגות: לא משנה את הסבב
    assert "rc=1" in room.one("B-DSK-25")
    assert "write speed verdict: rc=1" in room.log


def test_b_dsk_25_a_green_verdict_logs_the_touch_and_no_warning_line(room):
    body = ("target_set() { :; }; disk_fits() { return 0; }; plan_gate() { return 0; }; write_check() { return 0; }; "
            "write_speed_verdict() { return 0; }; write_check_round /m sda")
    ok(room.sh(body, "writecheck"))
    assert "rc=0" in room.one("B-DSK-25")
    assert "write speed verdict: rc=" not in room.log


def test_b_dsk_04_a_periodic_fsync_is_one_summary_line_not_one_per_beat(room):
    room.stub("dd", "exit 0")
    # `kill -0` is answered by a function: the watcher sees its pipe alive for exactly three beats
    body = ('_n=0; kill() { _n=$((_n + 1)); [ "$_n" -le 3 ]; }; T=$RUN_DIR/t; mkdir -p $T; WRITE_FSYNC_INTERVAL_S=0; '
            "writeback_watch $T /dev/sda1 4242")
    ok(room.sh(body, "writeback"))
    line = room.one("B-DSK-04.sda1")
    assert re.search(r"calls=3 failed=0 ms_total=\d+ ms_max=\d+ unmeasured=\d+$", line), line


def test_b_dsk_04_a_refused_fsync_still_cuts_the_stream_and_says_so_with_the_summary(room):
    room.stub("dd", "echo 'Input/output error' >&2; exit 1")
    body = ("kill() { return 0; }; T=$RUN_DIR/t; mkdir -p $T; echo 99999 > $T/reader.pid; WRITE_FSYNC_INTERVAL_S=0; "
            "writeback_watch $T /dev/sda1 4242")
    ok(room.sh(body, "writeback"))
    line = room.one("B-DSK-04.sda1")
    assert "calls=1 failed=1" in line, line
    assert "periodic fsync failed" in room.log


def test_b_dsk_11_each_reread_try_is_timed_so_the_ebusy_retries_show(room):
    room.stub("blockdev", f"n=$(cat {posix(room.root)}/n 2>/dev/null || echo 0); n=$((n+1)); echo $n > {posix(room.root)}/n; "
                          "[ $n -ge 3 ] && exit 0; echo busy >&2; exit 1")
    assert ok(room.sh("sleep() { :; }; REREAD_TRIES=5; reread_table /dev/sda; echo rc=$?", "waits")).strip() == "rc=0"
    lines = room.touch_lines("B-DSK-11")
    assert [("rc=1" in ln) for ln in lines] == [True, True, False] and "rc=0" in lines[-1], lines


def test_b_dsk_35_the_ntfs_probe_is_timed_with_its_answer(room):
    room.stub("ntfs-3g.probe", "exit 14")
    ok(room.sh("capture_ntfs_hibernation_reason /dev/sda2 /mnt/x >/dev/null; echo rc=$?", "hibernation"))
    assert "rc=14" in room.one("B-DSK-35")


def test_b_dsk_37_the_head_read_behind_an_unknown_filesystem_is_timed(room):
    room.stub("blkid", "exit 2")
    room.stub("dd", "exit 0")
    assert ok(room.sh("_fs_of /dev/sda1", "manifest")).strip() == "unknown"
    assert "rc=0" in room.one("B-DSK-37")
    room.stub("dd", "exit 1")
    assert ok(room.sh("_fs_of /dev/sda1", "manifest")).strip() == "unreadable"
    assert "rc=1" in room.one("B-DSK-37", last=True)


def test_b_dsk_41_the_local_clone_inventory_times_both_sgdisk_calls(room):
    room.stub("sgdisk", "case \"$1\" in -p) echo ' 1   2048  4095 2M EF00 x';; "
                        "-i) echo 'Partition GUID code: C12A7328-F81F-11D2-BA4B-00A0C93EC93B (EFI)'; "
                        "echo 'First sector: 2048 (at 1024.0 KiB)'; echo 'Partition size: 2048 sectors (1.0 MiB)';; esac; exit 0")
    body = (f"DEVROOT={posix(room.root)}/dev; read_unique_guid() {{ echo 11111111-1111-1111-1111-111111111111; }}; "
            f"lc_parts sda {posix(room.root)}/parts.txt; echo rc=$?; cat {posix(room.root)}/parts.txt")
    out = ok(room.sh(body, "lcinv"))
    assert out.splitlines()[0] == "rc=0" and "|2048|2048" in out, out
    assert "rc=0" in room.one("B-DSK-41.p") and "rc=0" in room.one("B-DSK-41.i")


def test_b_dsk_42_and_43_the_windows_mount_and_the_umount_are_timed(room):
    room.stub("ntfs-3g", "exit 0")
    room.stub("umount", "echo busy >&2; exit 32")
    room.stub("sync", "exit 0")
    body = ("partition_node() { echo /dev/sda1; }; _mnt=$RUN_DIR/win; mkdir -p $_mnt; "
            "_mount_windows_one sda 1; echo mount_rc=$?; _umount_checked $_mnt; echo umount_rc=$?")
    out = ok(room.sh(body, "hostname"))
    assert "mount_rc=0" in out and "umount_rc=32" in out, out
    assert "rc=0" in room.one("B-DSK-42")
    assert "rc=0" in room.one("B-DSK-43.sync")
    assert "rc=32" in room.one("B-DSK-43.umount")
    assert "failed (rc=32) -- disk left mounted" in room.log                 # wave 1: still said


def test_b_dsk_46_the_linux_root_mount_is_timed_and_a_refused_mount_keeps_its_code(room):
    room.stub("mount", 'for a; do last=$a; done; [ -n "$MOUNT_RC" ] && exit $MOUNT_RC; mkdir -p "$last/etc"; exit 0')
    body = ("partition_node() { echo /dev/sda1; }; _linux_marked() { :; }; "
            "printf '1|G|linux|ext4|4096|1|p1|y|false|u\\n' > $RUN_DIR/plan; MOUNT_RC=${MOUNT_RC:-}; export MOUNT_RC; "
            "_mount_linux sda /dev/null $RUN_DIR/plan; echo rc=$?")
    out = ok(room.sh(body, "hostname_linux"))
    assert out.strip().splitlines()[-1] == "rc=0"
    assert "rc=0" in room.one("B-DSK-46.mount")
    room.run.joinpath("agent.log").write_text("", encoding="utf-8")
    out = ok(room.sh("MOUNT_RC=32; " + body, "hostname_linux"))
    assert out.strip().splitlines()[-1] == "rc=1"                      # the function's answer did not change
    assert "rc=32" in room.one("B-DSK-46.mount")
    assert "could not mount /dev/sda1" in room.log


def test_b_dsk_50_the_identify_read_says_how_many_mib_it_asked_for_and_how_long(room):
    (room.sysroot / "sys" / "block" / "sda").mkdir(parents=True)
    (room.sysroot / "sys" / "block" / "sda" / "size").write_text("131072\n")             # 64 MiB
    # #5404: the loop is bounded by `date +%s` -- whole seconds. With IDENTIFY_SECONDS=1 the real clock
    # ticking between `_id_end=` and the first `while` test gave a window of 0 s and no read at all
    # (`ms=0 mib=0`). The clock is the room's: it stands at 1000, and the one read moves it past the end.
    now = f"{posix(room.root)}/now"
    (room.root / "now").write_text("1000\n", newline="\n")
    room.stub("date", f'case "$1" in +%s) cat {now} ;; *) exec /bin/date "$@" ;; esac')
    room.stub("dd", f"echo 1001 > {now}; exit 0")
    body = f"DEVROOT={posix(room.root)}/dev; list_drawers() {{ echo sda; }}; IDENTIFY_SECONDS=1; identify_disk sda; echo rc=$?"
    assert ok(room.sh(body, "identify")).strip().splitlines()[-1] == "rc=0"
    line = room.one("B-DSK-50")
    m = re.search(r"rc=0 ms=\d+ sda mib=(\d+)", line)
    assert m and int(m[1]) >= 16 and int(m[1]) % 16 == 0, line


def test_b_dsk_50_a_read_that_fails_is_said_with_what_was_read_before(room):
    (room.sysroot / "sys" / "block" / "sda").mkdir(parents=True)
    (room.sysroot / "sys" / "block" / "sda" / "size").write_text("131072\n")
    room.stub("dd", "exit 1")
    body = f"DEVROOT={posix(room.root)}/dev; list_drawers() {{ echo sda; }}; IDENTIFY_SECONDS=2; identify_disk sda; echo rc=$?"
    assert ok(room.sh(body, "identify")).strip().splitlines()[-1] == "rc=1"
    assert "rc=1" in room.one("B-DSK-50") and "read-failed mib=0" in room.one("B-DSK-50")


def test_b_dsk_47_the_esp_read_is_timed_as_a_whole_with_the_payload_count(tmp_path):
    from test_bootca import FAKE_OPENSSL, SOURCE_CHAIN, blob, make_pe, path_entry, put, toolbox

    esp = tmp_path / "esp"
    put(esp, "/EFI/BOOT/bootx64.efi", make_pe([blob(b"CA2011")]))
    room = Room(tmp_path)
    box = toolbox(tmp_path, FAKE_OPENSSL)
    script = (f"export PATH={path_entry(box)!r}:/usr/bin:/bin; export RUN_DIR={posix(room.run)!r} "
              f"SYSROOT={posix(room.sysroot)!r} LIB_DIR={posix(flat_lib())!r}; export ESPROOT=''; " + SOURCE_CHAIN
              + "node_is_block() { return 0; }; "
              f'mount() {{ eval "_m=\\${{$#}}"; cp -R {posix(esp)!r}/. "$_m"/; }}; '
              "umount() { return 0; }; boot_ca_json /dev/fakeesp")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL)
    assert proc.returncode == 0, proc.stderr
    assert "rc=0" in room.one("B-DSK-47.umount")
    line = room.one("B-DSK-47")
    assert "rc=0" in line and "payloads=1 unreadable=[]" in line, line


# --- הרשת --------------------------------------------------------------------------------------------


def test_b_net_07_the_module_load_says_how_many_loaded_how_many_did_not_and_how_long(room):
    mods = room.root / "etc"
    mods.mkdir()
    (mods / "modules").write_text("good1\nbad\ngood2\n", newline="\n")
    room.stub("modprobe", '[ "$1" = bad ] && exit 1; exit 0')
    body = (f"MOD_DIR={posix(mods)}; SYS_DIR={posix(room.root)}/nosys; _required=' '; _req_fail=''; _opt_fail=''; "
            "platform_module_expected() { return 1; }; poll_tick() { _tk=1; }; mods_load_all; echo rc=$?")
    assert ok(room.sh(body, "initmods")).strip().splitlines()[-1] == "rc=0"
    line = room.one("B-NET-07")
    assert "modules=3 not_loaded=1 required_failed=0" in line, line


def test_b_net_07_a_required_module_that_did_not_load_is_counted_by_name_count(room):
    mods = room.root / "etc"
    mods.mkdir()
    (mods / "modules").write_text("ext4\nbad\n", newline="\n")
    room.stub("modprobe", '[ "$1" = ext4 ] && exit 1; exit 0')
    body = (f"MOD_DIR={posix(mods)}; SYS_DIR={posix(room.root)}/nosys; _required=' ext4 '; _req_fail=''; _opt_fail=''; "
            "platform_module_expected() { return 1; }; poll_tick() { _tk=1; }; mods_load_all")
    ok(room.sh(body, "initmods"))
    assert "required_failed=1" in room.one("B-NET-07"), room.log


def test_b_net_23_the_cable_test_is_timed_with_its_rc(room):
    room.stub("ethtool", "echo 'Operation not supported' >&2; exit 1")
    body = f"ETHTOOL={posix(room.bin)}/ethtool; _np_cable_run eth0"
    out = ok(room.sh(body, "netprobe"))
    assert "unsupported" in out, out
    assert "rc=1" in room.one("B-NET-23.cable")


def test_b_net_26_the_firmware_accept_post_says_the_http_code_and_how_long(room):
    room.stub("curl", "echo ${HTTP_CODE_OUT:-200}")
    body = ("MAC=aa:bb:cc:00:00:01; SERVER=http://127.0.0.1:1; printf '{}' > $RUN_DIR/response.json; "
            "fw_accept_post; echo rc=$?")
    assert ok(room.sh(body, "fwimage")).strip().splitlines()[-1] == "rc=0"
    assert "rc=0" in room.one("B-NET-26") and "http=200" in room.one("B-NET-26")
    room.stub("curl", "echo 403")
    proc = room.sh(body, "fwimage")
    assert ok(proc).strip().splitlines()[-1] == "rc=1"
    assert "rc=1" in room.one("B-NET-26", last=True) and "http=403" in room.one("B-NET-26", last=True)


def test_b_net_26_no_answer_at_all_is_http_none_not_200(room):
    room.stub("curl", "exit 7")
    body = "MAC=aa:bb:cc:00:00:01; SERVER=http://127.0.0.1:1; fw_accept_post; echo rc=$?"
    assert ok(room.sh(body, "fwimage")).strip().splitlines()[-1] == "rc=1"
    assert "http=none" in room.one("B-NET-26")


def test_b_net_27_the_monitor_waiter_says_how_long_it_waited_for_the_frame(room):
    body = ("_monitor_launch() { return 0; }; MONITOR_FB_WAIT_S=3; _monitor_waiter; "
            "i=0; while [ -e $RUN_DIR/monitor.waiter ] && [ $i -lt 50 ]; do sleep 0.2; i=$((i+1)); done; echo waited")
    ok(room.sh(body, "monitor"))
    line = room.one("B-NET-27.frame")
    assert "rc=0" in line and "waited 1s for the GUI frame" in line, line


def test_b_net_27_a_frame_that_never_comes_is_a_failed_touch_not_silence(room):
    body = ("_monitor_launch() { return 1; }; MONITOR_FB_WAIT_S=1; _monitor_waiter; "
            "i=0; while [ -e $RUN_DIR/monitor.waiter ] && [ $i -lt 50 ]; do sleep 0.2; i=$((i+1)); done; echo waited")
    ok(room.sh(body, "monitor"))
    line = room.one("B-NET-27.frame")
    assert "rc=1" in line and "no frame after 1s of 1s" in line, line


def test_b_net_27_the_supervisor_says_how_long_each_helper_run_lasted():
    text = (LIB / "core" / "monitor.sh").read_text(encoding="utf-8")
    assert 'echo "touch B-NET-27: helper ran $(( $(date +%s) - t0 ))s rc=$rc" >&2' in text


# --- init: לא ניתן להריץ כאן, ולכן המבנה (הסדר חשוב: touch.sh לפני initmods ולפני השימוש הראשון) --------


def test_init_sources_touch_sh_before_the_first_touch_and_before_initmods():
    text = (AGENT / "init").read_text(encoding="utf-8")
    source = text.index('. "$LIB_DIR/touch.sh"')
    assert source < text.index('. "$LIB_DIR/initmods.sh"') < text.index("touch_run B-NET-01")
    assert "touch_run() { shift;" in text[source:source + 400], "init must still work where touch.sh is not shipped"


@pytest.mark.parametrize("needle", [
    'touch_run B-NET-01 ip link set lo up',
    'touch_run "B-NET-02.$_n" udhcpc -i "$_n" -n -q',
    'if touch_run "B-NET-03.$_n" udhcpc -i "$_n" -n -t 12',
    'if touch_run "B-NET-05.$_n" ip link set "$_n" down',
    'touch_end B-NET-06 "$([ -n "$IP" ] && echo 0 || echo 1)"',
])
def test_init_times_the_network_steps(needle):
    assert needle in (AGENT / "init").read_text(encoding="utf-8")


def test_the_udhcpc_probe_that_failed_still_continues_to_the_next_nic():
    """ההתנהגות לא השתנתה: אחרי ה-touch_run, rc שאינו 0 (`_prc`, #3126 כבר אומר אותו) עושה `continue`."""
    text = (AGENT / "init").read_text(encoding="utf-8")
    at = text.index('touch_run "B-NET-02.$_n"')
    after = text[at:at + 700]
    assert "_prc=$?" in after and 'if [ "$_prc" != 0 ]' in after
    assert after.index('if [ "$_prc" != 0 ]') < after.index("continue")


# --- משמר: כל נקודה שטופלה היא בקוד, ו-touch.sh עולה בכל הקשר שמריץ אותן ----------------------------------

SITES = {
    "B-DSK-04": "lib/restore/writeback.sh", "B-DSK-11": "lib/core/waits.sh", "B-DSK-13": "lib/shrink/shrink.sh",
    "B-DSK-16": "lib/restore/grow.sh", "B-DSK-17": "lib/restore/grow.sh", "B-DSK-19": "lib/restore/ntfsunhib.sh",
    "B-DSK-25": "lib/restore/writecheck.sh", "B-DSK-35": "lib/capture/hibernation.sh",
    "B-DSK-36": "lib/capture/hibernation.sh", "B-DSK-37": "lib/capture/manifest.sh",
    "B-DSK-41": "lib/localclone/lcinv.sh", "B-DSK-42": "lib/postdeploy/hostname.sh",
    "B-DSK-43": "lib/postdeploy/hostname.sh", "B-DSK-46": "lib/postdeploy/hostname_linux.sh",
    "B-DSK-47": "lib/postdeploy/bootca.sh", "B-DSK-50": "lib/hw/identify.sh",
    "B-NET-01": "init", "B-NET-02": "init", "B-NET-03": "init", "B-NET-05": "init", "B-NET-06": "init",
    "B-NET-07": "lib/core/initmods.sh", "B-NET-23": "lib/hw/netprobe.sh", "B-NET-25": "lib/hw/probe.sh",
    "B-NET-26": "lib/hw/fwimage.sh", "B-NET-27": "lib/core/monitor.sh",
}


@pytest.mark.parametrize("ident, rel", sorted(SITES.items()))
def test_every_handled_touch_id_is_still_in_its_file(ident, rel):
    text = (AGENT / rel).read_text(encoding="utf-8")
    assert re.search(rf'(touch_run |touch_end |touch_lap_say |touch )"?{ident}[".\s]', text), f"{ident} is not touched in {rel}"


def test_a_cloned_arping_conflict_check_is_timed_by_nic():
    text = (LIB / "hw" / "probe.sh").read_text(encoding="utf-8")
    assert 'touch_run "B-NET-25.$_n" "$ARPING" -D -c 2 -I "$_n" "$IP"' in text
    assert "_rc=$?" in text[text.index("B-NET-25"):text.index("B-NET-25") + 200]   # the rc still decides the verdict


def test_no_process_sources_a_touch_lib_without_common_sh_or_its_own_fallback():
    """touch_run בלי הגדרה = `command not found` = הפקודה לא רצה (rc 127) -- הצורה המסוכנת. ההגדרה (או
    הפולבק) יושבת ב-common.sh וב-init. קובץ שטוען ספרייה שמשתמשת בה, בלי אחד משניהם, היה מפעיל פקודות
    ריקות: כאן נבדק שאין כזה."""
    libs = {Path(rel).stem for rel in set(SITES.values()) if rel != "init"}
    offenders = []
    for path in [p for p in AGENT.rglob("*") if p.is_file() and p.suffix in ("", ".sh")]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        loaded = {n for n in libs if f'. "$LIB_DIR/{n}.sh"' in text}
        if loaded and 'LIB_DIR/common.sh"' not in text and "touch_run() { shift;" not in text:
            offenders.append((path.name, sorted(loaded)))
    assert offenders == [], offenders


def test_b_dsk_40_the_partclone_tune_run_already_logs_its_rc_and_seconds():
    """B-DSK-40 is counted as measured **by reading**, not by a change: lctune.sh has logged the rc and the
    seconds of every partclone -b run since before the map. A guard, so the reading stays true."""
    text = (LIB / "localclone" / "lctune.sh").read_text(encoding="utf-8")
    assert 'log "local clone tune: partclone -b partition $_xd_i -> $_xd_t rc=${_xd_rc:-none} in $(( $(date +%s) - _xd_t0 )) s"' in text
