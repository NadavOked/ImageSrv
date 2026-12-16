"""#3118 (the touch map, domain sys, 08/12): six touch points that were an exit code or a silence, now one journal line.

Each test runs the code and reads the line it wrote; nothing here greps a source file for the sentence.

* B-SYS-05  `usbclone.sh`: the stick's reboot / power-off says sync's rc and seconds (the `sync` was bare).
* B-SYS-12  `diskuevent.sh`: a helper that died and was started again is a line, and so is the start.
* B-SYS-02  `agent/init`: an efivarfs that would not mount says mount's rc.
* C-SYS-16/19  `server-tools-build.sh`: how long the chunkcast build and its checks took (and a failed gcc, after how long).
* C-SYS-20  `server-upgrade.sh`: the server's GRUB lock says its exit code and seconds.
* C-SYS-21  `timesync-swap.sh`: a `timedatectl` that cannot be read is said as that, not as "yes".
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

import hygiene
from agentlib import flat_lib
from native import requires_native
from test_agent import AGENT, BASH, posix, sh
from test_grub_upgrade_lock_2452 import _upgrade, native_bash
from test_installer_1131 import fake_tool
from test_security_pool_1411 import POSIX
from test_server_tools_build_2533 import REPO, SCRIPT, needs_gcc
from test_timesync_swap_1773 import Box

needs_bash = requires_native(("bash", BASH))

# +%s: 7 s more on every read (a counter in a file); anything else is the log's HH:MM:SS.
CLOCK = ('date() { if [ "$1" != +%s ]; then echo 00:00:00; return; fi; n=$(cat "$RUN_DIR/clk" 2>/dev/null || echo 0); '
         'n=$((n + 7)); echo $n > "$RUN_DIR/clk"; echo $n; }; ')


# --- B-SYS-05: the stick's sync before reboot -f / poweroff -f ----------------------------------


def _usb(tmp_path: Path, body: str) -> str:
    run = tmp_path / "run"
    run.mkdir()
    src = " ".join(f". {posix(flat_lib())}/{n}.sh;" for n in ("common", "usbclone"))
    sh(f"export RUN_DIR={posix(run)!r} USB_DATA_DIR=/media/stick IMAGESRV_TEST=0; {src} {CLOCK}"
       "umount() { return 0; }; _lc_req() { :; }; " + body)
    return (run / "agent.log").read_text(encoding="utf-8")


@needs_bash
def test_the_sticks_reboot_says_sync_rc_and_seconds(tmp_path):
    log = _usb(tmp_path, "sync() { return 5; }; reboot() { echo FAKE-reboot; }; lc_reboot")
    assert "usb reboot: sync rc=5 after 7s" in log, log


@needs_bash
def test_the_sticks_power_off_says_sync_rc_and_seconds_and_still_powers_off(tmp_path):
    log = _usb(tmp_path, "sync() { return 0; }; poweroff() { echo FAKE-poweroff >> \"$RUN_DIR/calls\"; }; "
                         "usb_offline; safe_poweroff job; :")
    assert "job (USB): sync rc=0 after 7s" in log, log
    assert "FAKE-poweroff" in (tmp_path / "run" / "calls").read_text(encoding="utf-8")


@needs_bash
def test_a_sync_that_failed_does_not_stop_the_stick_from_rebooting(tmp_path):
    """The line is evidence, not a gate: the reboot the person asked for still happens."""
    log = _usb(tmp_path, "sync() { return 1; }; reboot() { echo FAKE-reboot >> \"$RUN_DIR/calls\"; }; lc_reboot")
    assert "sync rc=1" in log and "FAKE-reboot" in (tmp_path / "run" / "calls").read_text(encoding="utf-8")


# --- B-SYS-12: the disk uevent helper ---------------------------------------------------------------


@needs_bash
def test_a_uevent_helper_that_died_is_said_and_started_again(tmp_path):
    run, fake = tmp_path / "run", tmp_path / "bin"
    run.mkdir()
    fake.mkdir()
    helper = fake / "imagesrv-uevent"
    helper.write_text("#!/bin/sh\nexit 3\n", newline="\n")
    helper.chmod(helper.stat().st_mode | stat.S_IEXEC)
    src = " ".join(f". {posix(flat_lib())}/{n}.sh;" for n in ("common", "diskuevent"))
    sh(f"export PATH={posix(fake)!r}:\"$PATH\" RUN_DIR={posix(run)!r} GUI_DIR={posix(run)!r} D_ROLE=cloner; {src} "
       "disk_uevent_start; first=$_disk_uevent_pid; wait \"$first\" 2>/dev/null; "
       "disk_uevent_start; wait \"$_disk_uevent_pid\" 2>/dev/null; :")
    log = (run / "agent.log").read_text(encoding="utf-8")
    assert len(re.findall(r"disk uevent: the helper started \(pid \d+\)", log)) == 2, log
    assert re.search(r"disk uevent: the helper \(pid \d+\) is gone -- starting it again", log), log


@needs_bash
def test_a_live_uevent_helper_is_not_started_twice(tmp_path):
    run, fake = tmp_path / "run", tmp_path / "bin"
    run.mkdir()
    fake.mkdir()
    helper = fake / "imagesrv-uevent"
    helper.write_text("#!/bin/sh\nsleep 5\n", newline="\n")
    helper.chmod(helper.stat().st_mode | stat.S_IEXEC)
    src = " ".join(f". {posix(flat_lib())}/{n}.sh;" for n in ("common", "diskuevent"))
    # The pid is the subshell's; touch_run (#3127) runs the helper as its child, so the `kill` ends the subshell and not
    # the helper (a `sleep 5` would outlive the test: #1736). run_group ends the whole process group when the script does.
    script = (f"export PATH={posix(fake)!r}:\"$PATH\" RUN_DIR={posix(run)!r} GUI_DIR={posix(run)!r} D_ROLE=cloner; {src} "
              "disk_uevent_start; disk_uevent_start; disk_uevent_start; kill \"$_disk_uevent_pid\" 2>/dev/null; :")
    done = hygiene.run_group([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + script], capture_output=True, text=True,
                             encoding="utf-8", cwd=str(REPO), timeout=60, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, f"script failed:\n{done.stderr}\n{done.stdout}"
    log = (run / "agent.log").read_text(encoding="utf-8")
    assert log.count("the helper started") == 1 and "is gone" not in log, log


# --- B-SYS-02: efivarfs ------------------------------------------------------------------------------


@needs_bash
def test_an_efivarfs_that_would_not_mount_says_mount_rc():
    """The two statements of init's efivars block, run with a `mount` that fails the way a missing module does."""
    lines = (AGENT / "init").read_text(encoding="utf-8").splitlines()
    at = next(i for i, line in enumerate(lines) if "mount -t efivarfs" in line)
    block = "\n".join(lines[at:at + 2])
    # touch_run as the measuring wraps it: runs the command and returns its own rc (touch.sh); the id is not part of the command
    stub = "touch_run() { shift; \"$@\"; }; "
    out = sh(stub + "mount() { return 32; }; " + block)
    assert "efivarfs would not mount (mount rc=32) -- SecureBoot state unknown" in out, out
    assert sh(stub + "mount() { return 0; }; " + block).strip() == ""


# --- C-SYS-16/19: the chunkcast build ----------------------------------------------------------------


def _slow_gcc(tmp_path: Path) -> dict[str, str]:
    """A gcc that waits 2 s and then is the real one, so "how long" cannot be a made-up zero."""
    real = subprocess.run(["bash", "-c", "command -v gcc"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
    fake = tmp_path / "slowbin"
    fake.mkdir()
    (fake / "gcc").write_text(f"#!/bin/sh\nsleep 2\nexec {shlex.quote(real)} \"$@\"\n", newline="\n")
    (fake / "gcc").chmod(0o755)
    return {**os.environ, "PATH": f"{posix(fake)}{os.pathsep}{os.environ['PATH']}"}


@needs_gcc
def test_the_build_says_how_long_it_took(tmp_path):
    done = subprocess.run(["bash", str(SCRIPT), "--source", str(REPO), "--bin-dir", str(tmp_path / "bin")],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, env=_slow_gcc(tmp_path))
    assert done.returncode == 0, done.stdout + done.stderr
    seconds = re.search(r"chunkcast is ready \(chunkcast .*\) -- built and checked in (\d+) s", done.stdout)
    assert seconds and int(seconds.group(1)) >= 2, done.stdout


@needs_gcc
def test_a_compile_that_failed_says_after_how_long(tmp_path):
    broken = tmp_path / "src" / "agent"
    broken.mkdir(parents=True)
    for name in ("fanout.c",):
        (broken / name).write_bytes((REPO / "agent" / name).read_bytes())
    shutil.copytree(REPO / "agent" / "blake3", broken / "blake3")
    (broken / "chunkcast.c").write_text("int main(void) { return not_a_symbol; }\n", encoding="ascii")
    done = subprocess.run(["bash", str(SCRIPT), "--source", str(tmp_path / "src"), "--bin-dir", str(tmp_path / "bin")],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, env=_slow_gcc(tmp_path))
    assert done.returncode != 0
    seconds = re.search(r"server-tools-build: gcc failed after (\d+) s", done.stderr)
    assert seconds and int(seconds.group(1)) >= 2, done.stderr
    assert "did not compile; the previous one is untouched" in done.stderr


# --- C-SYS-20: the GRUB lock in the upgrade ---------------------------------------------------------


@native_bash
def test_the_upgrade_says_the_grub_locks_exit_code_and_seconds(tmp_path):
    _, _, text, _, _ = _upgrade(tmp_path)
    assert re.search(r"^server-upgrade: grub lock: exit 0 after \d+ s$", text, re.M), text


@native_bash
def test_a_failed_grub_lock_says_its_exit_code_too(tmp_path):
    _, _, text, _, _ = _upgrade(tmp_path, FAKE_GRUB_LOCK="fail")
    assert re.search(r"^server-upgrade: grub lock: exit 1 after \d+ s$", text, re.M), text


# --- C-SYS-21: the clock before the swap ------------------------------------------------------------


@POSIX
def test_a_timedatectl_that_cannot_be_read_is_said_as_that_and_still_counts_as_yes(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    box = Box(tmp_path, bindir)
    fake_tool(bindir, "timedatectl", "exit 1")           # after Box's own: this one cannot be read
    done = box.run(FAKE_UNSYNCED="1")                    # chrony does not sync; "unknown" is the strict "yes" -> back out
    assert "מסונכרן לפני: לא נקרא (נחשב כן)" in done.stdout, done.stdout
    assert done.returncode == 2, done.stdout + done.stderr          # the strict direction is unchanged


@POSIX
def test_a_timedatectl_that_answers_is_quoted_as_it_answered(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    box = Box(tmp_path, bindir)
    done = box.run(FAKE_WAS_SYNCED="no")
    assert "מסונכרן לפני: no)" in done.stdout, done.stdout
