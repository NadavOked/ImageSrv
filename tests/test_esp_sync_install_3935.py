"""#3935, what the installer's hook never reached: a server installed BEFORE `imagesrv-esp-sync` existed.

`installer/lib/espsync.sh` writes the apt hook for a freshly installed server. A server that was installed earlier has
no hook, and its ESPs keep the install-day GRUB and shim. `deploy/esp-sync-install.sh` writes the same three files
(the installer's own `write_esp_sync`) for such a server, and `tools/server-upgrade.sh` (step 3ה) and
`deploy/setup-boot-server.sh` run it.

Against stand-ins for `findmnt`, `lsblk` and `blkid` and a fake /sys (so the real script runs on any host):
* one ESP, and a RAID server whose list holds the ESP of every member disk, the mounted one first;
* what it does not understand it does not write: a member disk without exactly one ESP, a mounted ESP that is no member's,
  a failed `findmnt` -- exit 2 and no file; a BIOS-boot server (findmnt exit 1) is exit 0 with nothing written;
* the real `server-upgrade.sh` runs the step from the new tag's tree, says so by name when the tag lacks it, and a failure is a
  warning in the status, never a rollback.

Negative control: see the PR's body.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_installer_1131 import BASH, _fake_repo, _seed_db, _status, _upgrade_env, calls, fake_tool, posix, run_bash
from test_server_upgrade_1193 import _git_shim

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "deploy" / "esp-sync-install.sh"
SETUP = REPO / "deploy" / "setup-boot-server.sh"
UPGRADE = REPO / "tools" / "server-upgrade.sh"
ESP_TYPE = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"      # lsblk prints it in capitals on some builds; the script lower-cases

pytestmark = requires_native(("bash", BASH), why="the installer module and the script are sh, run here by bash")

FINDMNT = 'case "${FAKE_FINDMNT_RC:-0}" in 0) echo "${FAKE_FIRST:-/dev/sda1}" ;; *) exit "$FAKE_FINDMNT_RC" ;; esac'
# lsblk -rno NAME,PARTTYPE /dev/<disk>: the disk's partitions, from $FAKE_PARTS (lines "disk name type")
LSBLK = ('d=${3##*/}; [ -z "${FAKE_LSBLK_FAIL:-}" ] || [ "$FAKE_LSBLK_FAIL" != "$d" ] || exit 1\n'
         'awk -v d="$d" \'$1 == d { print $2, $3 }\' "$FAKE_PARTS"')
BLKID = 'n=${5##*/}; echo "UUID-$n"'


@pytest.fixture()
def box(tmp_path):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for name, body in (("findmnt", FINDMNT), ("lsblk", LSBLK), ("blkid", BLKID)):
        fake_tool(bin_, name, body)
    sysfs = tmp_path / "sys"
    (tmp_path / "root" / "etc" / "imagesrv").mkdir(parents=True)
    return tmp_path, bin_, sysfs


def _raid(tmp_path, sysfs, members=("sda2", "sdb2"), parts=None):
    (tmp_path / "root" / "etc" / "imagesrv" / "raid").write_text("level=1\ndisks=sda sdb\narray=/dev/md0\n", encoding="utf-8")
    for m in members:
        (sysfs / "block" / "md0" / "slaves" / m).mkdir(parents=True)
    lines = parts if parts is not None else [f"sda sda1 {ESP_TYPE}", "sda sda2 0fc63daf-8483-4772-8e79-3d69d8477de4",
                                             f"sdb sdb1 {ESP_TYPE}", "sdb sdb2 0fc63daf-8483-4772-8e79-3d69d8477de4"]
    (tmp_path / "parts.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run(box, **env):
    tmp_path, bin_, sysfs = box
    (tmp_path / "parts.txt").touch()
    full = {"ESP_ROOT": posix(tmp_path / "root"), "ESP_SYSFS": posix(sysfs), "FAKE_PARTS": posix(tmp_path / "parts.txt"), **env}
    return run_bash(f'sh "{posix(SCRIPT)}" "{posix(REPO)}"', tmp_path, bin_, env=full)


def _written(tmp_path):
    root = tmp_path / "root"
    return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*") if p.is_file())


def test_one_esp_gets_the_list_the_script_and_the_hook(box):
    tmp_path, _bin, _sysfs = box
    got = _run(box)
    assert got.returncode == 0, got.stderr
    root = tmp_path / "root"
    assert (root / "etc/imagesrv/esps").read_text() == "UUID-sda1\n"
    assert (root / "usr/local/sbin/imagesrv-esp-sync").read_text().startswith("#!/bin/sh\n")
    assert 'DPkg::Post-Invoke { "/usr/local/sbin/imagesrv-esp-sync --hook"; };' in (
        root / "etc/apt/apt.conf.d/99imagesrv-esp-sync").read_text()
    assert not list(root.rglob("*.new")), "a half-written file was left behind"


def test_a_raid_server_gets_the_esp_of_every_member_disk_the_mounted_one_first(box):
    tmp_path, _bin, sysfs = box
    _raid(tmp_path, sysfs)
    got = _run(box, FAKE_FIRST="/dev/sdb1")                  # the server boots from the second disk's ESP
    assert got.returncode == 0, got.stderr
    assert (tmp_path / "root/etc/imagesrv/esps").read_text() == "UUID-sdb1\nUUID-sda1\n"


@pytest.mark.parametrize("how", ["a disk without an ESP", "a disk with two ESPs", "a mounted ESP that no member has",
                                 "lsblk failing", "no members", "no raid file array"])
def test_what_it_does_not_understand_it_does_not_write(box, how):
    tmp_path, _bin, sysfs = box
    env = {}
    if how == "a disk without an ESP":
        _raid(tmp_path, sysfs, parts=[f"sda sda1 {ESP_TYPE}", "sdb sdb2 0fc63daf-8483-4772-8e79-3d69d8477de4"])
    elif how == "a disk with two ESPs":
        _raid(tmp_path, sysfs, parts=[f"sda sda1 {ESP_TYPE}", f"sda sda3 {ESP_TYPE}", f"sdb sdb1 {ESP_TYPE}"])
    elif how == "a mounted ESP that no member has":
        _raid(tmp_path, sysfs)
        env["FAKE_FIRST"] = "/dev/sdc1"
    elif how == "lsblk failing":
        _raid(tmp_path, sysfs)
        env["FAKE_LSBLK_FAIL"] = "sdb"
    elif how == "no members":
        _raid(tmp_path, sysfs, members=())
        (sysfs / "block" / "md0" / "slaves").mkdir(parents=True)
    else:
        (tmp_path / "root/etc/imagesrv/raid").write_text("level=1\n", encoding="utf-8")
    got = _run(box, **env)
    assert got.returncode == 2 and "nothing was written" in got.stderr, (how, got.stderr)
    assert _written(tmp_path) == ["etc/imagesrv/raid"] or _written(tmp_path) == [], _written(tmp_path)


def test_a_bios_boot_server_is_a_clean_exit_and_a_failed_findmnt_is_not(box):
    tmp_path, _bin, _sysfs = box
    bios = _run(box, FAKE_FINDMNT_RC="1")
    assert bios.returncode == 0 and "BIOS-boot" in bios.stderr and _written(tmp_path) == []
    broken = _run(box, FAKE_FINDMNT_RC="3")
    assert broken.returncode == 2 and "findmnt failed (rc=3)" in broken.stderr and _written(tmp_path) == []


def test_setup_boot_server_runs_it_after_the_packages_and_a_failure_is_a_warning():
    text = SETUP.read_text(encoding="utf-8")
    line = next(row for row in text.splitlines() if row.startswith('run sh "$APP_DIR/deploy/esp-sync-install.sh"'))
    assert '|| warn "' in line
    assert text.index(line) > text.index('apt-get install -y -qq --no-install-recommends "${PKGS[@]}"')


# --- the upgrade: the real server-upgrade.sh against recorders ------------------------------------------------------

def _upgrade(tmp_path: Path, with_script: bool, first_rc: str = "0"):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    data = tmp_path / "data"
    _seed_db(data)
    fake_tool(bindir, "git", _git_shim())
    fake_tool(bindir, "systemctl", 'case "$*" in show*) echo "IMAGESRV_URL=http://10.10.10.8:7712 X=y" ;; esac\nexit 0')
    fake_tool(bindir, "curl", "exit 0")
    for name, body in (("findmnt", FINDMNT), ("lsblk", LSBLK), ("blkid", BLKID)):
        fake_tool(bindir, name, body)
    repo = _fake_repo(tmp_path, live_ok=True)
    if with_script:
        shutil.copy(SCRIPT, repo / "deploy" / SCRIPT.name)
        (repo / "installer" / "lib").mkdir(parents=True)
        shutil.copy(REPO / "installer" / "lib" / "espsync.sh", repo / "installer" / "lib" / "espsync.sh")
    (tmp_path / "units").mkdir(exist_ok=True)
    (tmp_path / "root").mkdir(exist_ok=True)
    (tmp_path / "parts.txt").write_text("", encoding="utf-8")
    env = {**_upgrade_env(tmp_path, repo, data), "FAKE_TAG": "v0.53.0", "ESP_ROOT": posix(tmp_path / "root"),
           "FAKE_PARTS": posix(tmp_path / "parts.txt"), "FAKE_FINDMNT_RC": first_rc}
    proc = run_bash(f'bash "{posix(repo / "tools" / "server-upgrade.sh")}" v0.53.0 "{posix(repo)}"', tmp_path, bindir, env=env)
    return proc, data


def test_the_upgrade_installs_the_hook_for_a_server_that_was_installed_without_it(tmp_path):
    proc, data = _upgrade(tmp_path, with_script=True)
    log = (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    assert proc.returncode == 0, log
    assert (tmp_path / "root/etc/imagesrv/esps").read_text() == "UUID-sda1\n"
    assert (tmp_path / "root/usr/local/sbin/imagesrv-esp-sync").is_file()
    status = _status(data)
    assert status["state"] == "done" and "#3935" not in status.get("warning", "")


def test_a_failed_step_is_a_warning_in_the_status_never_a_rollback(tmp_path):
    proc, data = _upgrade(tmp_path, with_script=True, first_rc="3")
    assert proc.returncode == 0, (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    status = _status(data)
    assert status["state"] == "done"
    assert "עדכוני GRUB ו-shim מ-apt עלולים לא להגיע לכל ה-ESP (#3935)" in status.get("warning", ""), status
    assert "findmnt failed (rc=3)" in status["warning"]
    assert not (tmp_path / "root/etc/imagesrv/esps").exists()


def test_a_tag_without_the_script_skips_the_step_by_name(tmp_path):
    proc, _ = _upgrade(tmp_path, with_script=False)
    assert proc.returncode == 0
    assert not any(row.startswith("findmnt ") for row in calls(tmp_path))
    assert "גרסה בלי סנכרון ESP לעדכוני GRUB" in (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    assert not (tmp_path / "root/etc/imagesrv/esps").exists()
