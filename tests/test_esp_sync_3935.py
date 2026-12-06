"""#3935: an apt upgrade of GRUB or shim reaches every ESP of the server.

VM r2625 (RAID1, 20/11): after `apt-get install` of a newer grub or shim the
ESPs kept the install-day grubx64.efi and shimx64.efi. The installer now writes
``imagesrv-esp-sync`` and an apt DPkg::Post-Invoke hook for it
(``installer/lib/espsync.sh``).

* The real ``write_esp_sync`` runs and the three files it writes are read back:
  the UUIDs of *every* ESP (the first is /boot/efi), the script, the hook.
* The written script runs against stand-in ESPs (mount/umount copy a directory,
  grub-install writes the packages' files into the ESP it is given) and the
  verdict is each ESP's files read back, not grub-install's exit code.

Not measured here: a real apt upgrade, Secure Boot, metal (#3935 "not verified").
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from test_installer_engine import INSTALLER, LINUX_ONLY, SH
from test_grub_server_lock_2450 import sh_path

pytestmark = [pytest.mark.skipif(SH is None, reason="a POSIX sh is required"), LINUX_ONLY]

UUIDS = ["AAAA-0001", "BBBB-0002"]
OLD, NEW = b"old loader\n", b"new loader\n"

# mount/umount: an ESP is a directory under $STORE keyed by its UUID; mounting
# copies it onto the mount point, unmounting copies it back.
FAKES = {
    "mountpoint": '[ -e "$2/.mounted" ]',
    "mount": '[ -z "${MOUNT_FAIL:-}" ] || exit 32\n'
             'u=${1##*/}; mkdir -p "$2"; cp -a "$STORE/$u/." "$2/" || exit 32; touch "$2/.mounted"; echo "$u $2" >> "$LOG/mount"',
    "umount": 'u=$(sed -n "s# $1\\$##p" "$LOG/mount" | tail -n 1); rm -f "$1/.mounted"; cp -a "$1/." "$STORE/$u/" && echo "$u" >> "$LOG/umount"',
    "grub-install": 'for a in "$@"; do case "$a" in --efi-directory=*) d=${a#*=} ;; esac; done\n'
                    'echo "$*" >> "$LOG/grub-install"\n'
                    '[ -z "${GRUB_INSTALL_FAIL_ON:-}" ] || ! grep -q "$GRUB_INSTALL_FAIL_ON" "$d/.uuid" || exit 1\n'
                    'mkdir -p "$d/EFI/debian"; cp "$GRUB_PKG" "$d/EFI/debian/grubx64.efi"; cp "$SHIM_PKG" "$d/EFI/debian/shimx64.efi"',
}


def _script(tmp_path: Path) -> Path:
    """The script exactly as write_esp_sync writes it (the real function, read back)."""
    target = tmp_path / "target"
    target.mkdir()
    harness = tmp_path / "harness.sh"
    harness.write_text(f"""DRY_RUN=0 TARGET='{target.as_posix()}' ESP_NODES='/dev/vda1 /dev/vdb1' ESP_NODE=/dev/vda1
fail() {{ echo "fail $*" >&2; exit 2; }}
print_command() {{ :; }}
write_target() {{ mkdir -p "$TARGET${{2%/*}}" && printf '%s' "$3" > "$TARGET$2" && chmod "$1" "$TARGET$2"; }}
filesystem_uuid() {{ case "$1" in /dev/vda1) printf '%s' '{UUIDS[0]}' ;; *) printf '%s' '{UUIDS[1]}' ;; esac; }}
. '{(INSTALLER / "lib" / "espsync.sh").as_posix()}'
write_esp_sync
""", newline="\n")
    got = subprocess.run([SH, str(harness)], text=True, capture_output=True, stdin=subprocess.DEVNULL)
    assert got.returncode == 0, got.stderr
    return target


def test_the_installer_writes_every_esp_the_script_and_the_hook(tmp_path):
    target = _script(tmp_path)
    assert (target / "etc/imagesrv/esps").read_text() == "\n".join(UUIDS) + "\n"   # both ESPs, not only /boot/efi
    script = target / "usr/local/sbin/imagesrv-esp-sync"
    assert script.read_text().startswith("#!/bin/sh\n")
    assert os.access(script, os.X_OK)
    hook = (target / "etc/apt/apt.conf.d/99imagesrv-esp-sync").read_text()
    assert 'DPkg::Post-Invoke { "/usr/local/sbin/imagesrv-esp-sync --hook"; };' in hook


class Sync:
    def __init__(self, tmp_path: Path, esps_in_sync: bool = False):
        self.tmp = tmp_path
        script = _script(tmp_path)
        self.script = script / "usr/local/sbin/imagesrv-esp-sync"
        self.list = script / "etc/imagesrv/esps"
        self.log = tmp_path / "log"; self.log.mkdir()
        self.state = tmp_path / "var" / "esp-sync.state"          # the file the server screen reads
        self.store = tmp_path / "store"
        self.grub_pkg = tmp_path / "grub.signed"; self.grub_pkg.write_bytes(NEW)
        self.shim_pkg = tmp_path / "shim.signed"; self.shim_pkg.write_bytes(NEW)
        for uuid in UUIDS:
            deb = self.store / uuid / "EFI" / "debian"
            deb.mkdir(parents=True)
            for name in ("grubx64.efi", "shimx64.efi"):
                (deb / name).write_bytes(NEW if esps_in_sync else OLD)
            (self.store / uuid / ".uuid").write_text(uuid)
        self.bin = tmp_path / "bin"; self.bin.mkdir()
        for name, body in FAKES.items():
            (self.bin / name).write_text("#!/bin/sh\n" + body + "\n", newline="\n")
            (self.bin / name).chmod(0o755)

    def run(self, *args: str, **extra: str):
        env = {**os.environ, "PATH": f"{sh_path(self.bin)}:{os.environ['PATH']}", "STORE": str(self.store),
               "LOG": str(self.log), "ESP_LIST": str(self.list), "ESP_GRUB_PKG": str(self.grub_pkg),
               "ESP_SHIM_PKG": str(self.shim_pkg), "ESP_MNT_BASE": str(self.tmp / "mnt" / "efi"),
               "GRUB_PKG": str(self.grub_pkg), "SHIM_PKG": str(self.shim_pkg), "ESP_STATE": str(self.state), **extra}
        return subprocess.run([SH, str(self.script), *args], text=True, capture_output=True, env=env,
                              stdin=subprocess.DEVNULL)

    def esp(self, uuid: str, name: str) -> bytes:
        return (self.store / uuid / "EFI" / "debian" / name).read_bytes()

    def logged(self, name: str) -> list[str]:
        f = self.log / name
        return f.read_text().splitlines() if f.exists() else []


def test_every_stale_esp_gets_the_packages_loader(tmp_path):
    s = Sync(tmp_path)
    got = s.run()
    assert got.returncode == 0, got.stderr
    for uuid in UUIDS:
        assert s.esp(uuid, "grubx64.efi") == NEW and s.esp(uuid, "shimx64.efi") == NEW, uuid
    calls = s.logged("grub-install")
    assert len(calls) == 2
    assert "--no-nvram" not in calls[0] and "--no-nvram" in calls[1]    # the NVRAM entry is /boot/efi's alone
    assert s.logged("umount") == UUIDS                                   # what it mounted, it unmounted


def test_esps_already_in_sync_are_left_alone(tmp_path):
    s = Sync(tmp_path, esps_in_sync=True)
    assert s.run().returncode == 0
    assert s.logged("grub-install") == []


def test_one_esp_that_stays_stale_fails_the_run_by_name_and_the_others_are_still_done(tmp_path):
    s = Sync(tmp_path)
    got = s.run(GRUB_INSTALL_FAIL_ON=UUIDS[1])
    assert got.returncode == 1
    assert UUIDS[1] in got.stderr
    assert s.esp(UUIDS[0], "grubx64.efi") == NEW and s.esp(UUIDS[1], "grubx64.efi") == OLD


def test_the_apt_hook_names_the_failure_but_does_not_fail_apt(tmp_path):
    s = Sync(tmp_path)
    got = s.run("--hook", GRUB_INSTALL_FAIL_ON=UUIDS[1])
    assert got.returncode == 0
    assert UUIDS[1] in got.stderr                                        # not silent


def test_an_unreadable_esp_list_is_not_checked_not_ok(tmp_path):
    s = Sync(tmp_path)
    s.list.unlink()
    got = s.run()
    assert got.returncode == 2 and "no ESP was checked" in got.stderr
    assert s.logged("grub-install") == []


def test_an_esp_that_cannot_be_mounted_is_not_checked_not_ok(tmp_path):
    s = Sync(tmp_path)
    got = s.run(MOUNT_FAIL="1")
    assert got.returncode == 2 and UUIDS[0] in got.stderr
    assert s.esp(UUIDS[0], "grubx64.efi") == OLD                         # nothing was claimed


# --- the verdict is written down, for the server's own screen (mockup 15, #3935) -----------------

def _state(s: Sync) -> dict[str, str]:
    return dict(line.split("=", 1) for line in s.state.read_text().splitlines())


def test_a_run_that_left_every_esp_in_sync_writes_ok(tmp_path):
    s = Sync(tmp_path)
    assert s.run().returncode == 0
    got = _state(s)
    assert (got["result"], got["esps"], got["failed"]) == ("ok", "2", "") and got["at"].isdigit(), got


def test_the_hook_that_exits_0_still_leaves_the_failure_where_the_screen_reads_it(tmp_path):
    """The hook must not fail apt, so the exit code says nothing: the file is the only trace."""
    s = Sync(tmp_path)
    assert s.run("--hook", GRUB_INSTALL_FAIL_ON=UUIDS[1]).returncode == 0
    got = _state(s)
    assert (got["result"], got["esps"], got["failed"]) == ("failed", "2", "2"), got


def test_an_esp_that_could_not_be_checked_is_unchecked_and_names_no_drive(tmp_path):
    s = Sync(tmp_path)
    s.run("--hook", MOUNT_FAIL="1")
    got = _state(s)
    assert (got["result"], got["failed"]) == ("unchecked", ""), got


def test_an_unreadable_list_is_unchecked_too(tmp_path):
    s = Sync(tmp_path)
    s.list.unlink()
    s.run()
    assert _state(s)["result"] == "unchecked"


def test_a_state_file_that_cannot_be_written_is_said_and_does_not_change_the_verdict(tmp_path):
    s = Sync(tmp_path)
    s.state.parent.parent.joinpath("var").write_text("a file where the directory should be")
    got = s.run()
    assert got.returncode == 0 and "cannot write" in got.stderr, got.stderr
