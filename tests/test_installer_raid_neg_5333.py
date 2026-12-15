"""#5333 -- negative control for `raid.sh` of the installer: the library is sourced into a real `sh`; the engine's helpers (`fail`,
`must_run`, `write_target`, the disk probes) are recording stubs, so a change in the script changes a line here.
`IMAGESRV_TEST_SH="busybox ash"` runs the same tests under busybox (the shell the installer really runs under).

`virt_kind` (positive evidence only: metal needs both sources read and clean), the default level per disk count, which disks are
eligible, the minimum per level, `validate_raid`'s refusals and what it publishes, the wait / verify helpers, and the exact commands
of `partition_raid`, `raid_target_config` and `raid_extra_esps`.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent.parent / "installer" / "lib" / "raid.sh"
SHELL = shlex.split(os.environ.get("IMAGESRV_TEST_SH", "sh"))
pytestmark = pytest.mark.skipif(shutil.which(SHELL[0]) is None, reason="needs a POSIX sh")

STUBS = r"""
fail() { printf 'FAIL %s: %s\n' "$1" "$2" >&2; exit 2; }
must_run() { _c=$1; _m=$2; shift 2; printf 'RUN %s|%s|%s\n' "$_c" "$_m" "$*"; }
write_target() { printf 'WRITE %s %s\n%s' "$1" "$2" "$3"; }
print_command() { printf 'PRINT %s\n' "$*"; }
partition_node() { printf '/dev/%s%s' "$1" "$2"; }
"""


def sh(body: str, *, env: dict[str, str] | None = None, pre: str = "") -> subprocess.CompletedProcess:
    script = f"{STUBS}\n{pre}\n. {LIB}\n{body}"
    return subprocess.run([*SHELL, "-c", script], capture_output=True, text=True, encoding="utf-8",
                          env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **(env or {})}, stdin=subprocess.DEVNULL,
                          timeout=60, check=False)


def failed(got: subprocess.CompletedProcess) -> str:
    match = re.search(r"^FAIL ([a-z0-9-]+): ", got.stderr, re.MULTILINE)
    return match.group(1) if match else ""


# --- virt_kind --------------------------------------------------------------------------------------------------------

def cpuinfo(root: Path, flags: str | None) -> None:
    (root / "proc").mkdir(parents=True, exist_ok=True)
    text = "processor\t: 0\nvendor_id\t: GenuineIntel\nbugs\t\t: hypervisor_bug\n"
    if flags is not None:
        text += f"flags\t\t: {flags}\n"
    (root / "proc" / "cpuinfo").write_text(text, newline="\n")


def dmi(root: Path, **files: str) -> None:
    d = root / "sys" / "class" / "dmi" / "id"
    d.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (d / name).write_text(value + "\n", newline="\n")


def kind(root: Path) -> str:
    return sh("virt_kind", env={"SYSROOT": str(root)}).stdout


def test_the_cpu_hypervisor_flag_is_virtual_even_when_the_dmi_says_dell(tmp_path):
    cpuinfo(tmp_path, "fpu vme hypervisor lm")
    dmi(tmp_path, sys_vendor="Dell Inc.", product_name="PowerEdge", board_vendor="Dell Inc.")
    assert kind(tmp_path) == "virtual"


def test_a_clean_cpu_and_clean_dmi_is_metal(tmp_path):
    cpuinfo(tmp_path, "fpu vme lm")
    dmi(tmp_path, sys_vendor="Dell Inc.", product_name="PowerEdge R740", board_vendor="Dell Inc.")
    assert kind(tmp_path) == "metal"


def test_one_dmi_file_is_enough_for_metal(tmp_path):
    cpuinfo(tmp_path, "fpu vme")
    dmi(tmp_path, product_name="PowerEdge")
    assert kind(tmp_path) == "metal"


@pytest.mark.parametrize("name", ["VMware", "QEMU", "KVM", "innotek", "VirtualBox", "Xen", "Parallels", "Bochs", "Virtual Machine"])
@pytest.mark.parametrize("where", ["sys_vendor", "product_name", "board_vendor"])
def test_a_hypervisor_name_in_any_dmi_file_is_virtual(tmp_path, name, where):
    cpuinfo(tmp_path, "fpu vme")
    dmi(tmp_path, **{where: f"Acme {name} 1.0"})
    assert kind(tmp_path) == "virtual"


def test_an_unread_cpu_or_unread_dmi_is_unknown_never_metal(tmp_path):
    cpuinfo(tmp_path / "nodmi", "fpu vme")
    assert kind(tmp_path / "nodmi") == "unknown"
    dmi(tmp_path / "nocpu", sys_vendor="Dell Inc.")
    assert kind(tmp_path / "nocpu") == "unknown"
    assert kind(tmp_path / "nothing") == "unknown"


def test_every_answer_of_virt_kind_is_a_success_status(tmp_path):
    # the engine runs under set -e: `kind=$(virt_kind)` must not abort the install on "virtual"
    cpuinfo(tmp_path / "v1", "fpu hypervisor")
    cpuinfo(tmp_path / "v2", "fpu")
    dmi(tmp_path / "v2", sys_vendor="QEMU")
    cpuinfo(tmp_path / "m", "fpu")
    dmi(tmp_path / "m", sys_vendor="Dell Inc.")
    for root, want in (("v1", "virtual"), ("v2", "virtual"), ("m", "metal"), ("none", "unknown")):
        got = sh('virt_kind; echo " rc=$?"', env={"SYSROOT": str(tmp_path / root)})
        assert got.stdout == f"{want} rc=0\n", root


def test_dmi_files_that_hold_nothing_are_not_a_clean_read(tmp_path):
    cpuinfo(tmp_path, "fpu vme")
    d = tmp_path / "sys" / "class" / "dmi" / "id"
    d.mkdir(parents=True)
    for name in ("sys_vendor", "product_name", "board_vendor"):
        (d / name).write_bytes(b"")
    assert kind(tmp_path) == "unknown"


def test_the_word_hypervisor_outside_the_flags_line_does_not_count(tmp_path):
    cpuinfo(tmp_path, None)
    dmi(tmp_path, sys_vendor="Dell Inc.")
    assert kind(tmp_path) == "metal"
    cpuinfo(tmp_path, "fpu hypervisorx")
    assert kind(tmp_path) == "metal"


# --- raid_default / raid_eligible_count / raid_minimum ---------------------------------------------------------------

@pytest.mark.parametrize("n, virt, level", [
    (0, "metal", "none"), (1, "metal", "none"), (2, "metal", "raid1"), (3, "metal", "raid5"), (4, "metal", "raid10"),
    (5, "metal", "raid10"), (12, "metal", "raid10"), (2, "virtual", "none"), (4, "virtual", "none"), (3, "unknown", "none"),
    (4, "unknown", "none"), (4, "", "none")])
def test_the_default_level_per_disk_count(n, virt, level):
    assert sh(f'raid_default {n} "{virt}"').stdout == level


INVENTORY = """\
disk=/dev/sda|model=A|bus=sata|removable=0|size=1|iso=0
disk=/dev/sdb|model=B|bus=nvme|removable=0|size=1|iso=0
disk=/dev/sdc|model=C|bus=usb|removable=0|size=1|iso=0
disk=/dev/sdd|model=D|bus=sata|removable=1|size=1|iso=0
disk=/dev/sde|model=E|bus=sata|removable=0|size=1|iso=1
net=eth0|mac=aa
other line
disk=/dev/sdf|model=F|bus=sas|removable=0|size=1|iso=0
"""


def test_only_internal_non_iso_disks_are_counted(tmp_path):
    f = tmp_path / "inv"
    f.write_text(INVENTORY, newline="\n")
    assert sh(f"raid_eligible_count < {f}").stdout == "3"


def test_an_empty_inventory_counts_zero(tmp_path):
    f = tmp_path / "inv"
    f.write_text("", newline="\n")
    assert sh(f"raid_eligible_count < {f}").stdout == "0"


@pytest.mark.parametrize("level, spares, want", [
    ("raid1", 0, "2"), ("raid1", 1, "3"), ("raid5", 0, "3"), ("raid6", 0, "4"), ("raid10", 0, "4"), ("none", 0, "1"), ("weird", 1, "1")])
def test_the_minimum_disks_per_level(level, spares, want):
    assert sh(f"raid_minimum {level} {spares}").stdout == want


# --- validate_raid ----------------------------------------------------------------------------------------------------

DISKS = (
    "whole_disk_exists() { case \"$1\" in sd[a-d]|sdi|sdr|sdu|sdx|sdm) return 0 ;; *) return 1 ;; esac; }\n"
    "disk_is_iso() { [ \"$1\" = sdi ]; }\n"
    "disk_bus() { case \"$1\" in sdu) echo usb ;; sdx) return 1 ;; *) echo sata ;; esac; }\n"
)


def sysroot(tmp_path: Path) -> dict[str, str]:
    for name in ("sda", "sdb", "sdc", "sdd", "sdi", "sdu", "sdx"):
        d = tmp_path / "sys" / "block" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "removable").write_text("0\n", newline="\n")
    (tmp_path / "sys" / "block" / "sdr").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sys" / "block" / "sdr" / "removable").write_text("1\n", newline="\n")
    (tmp_path / "sys" / "block" / "sdm").mkdir(parents=True, exist_ok=True)
    return {"SYSROOT": str(tmp_path)}


def raid(tmp_path: Path, *, level: str | None = None, disks: str | None = None, spares: str | None = None,
         disk: str = "/dev/sda", virt: str = "metal", show: str = "") -> subprocess.CompletedProcess:
    sets = f"ANSWER_DISK={disk}; "
    sets += f"ANSWER_RAID_LEVEL={level}; " if level is not None else "unset ANSWER_RAID_LEVEL; "
    sets += f"ANSWER_RAID_DISKS={disks}; " if disks is not None else "unset ANSWER_RAID_DISKS; "
    sets += f"ANSWER_RAID_SPARES={spares}; " if spares is not None else "unset ANSWER_RAID_SPARES; "
    body = f'virt_kind() {{ printf {virt}; }}; {sets} validate_raid; echo "rc=$?"; {show}'
    return sh(body, env=sysroot(tmp_path), pre=DISKS)


def test_no_raid_publishes_the_one_chosen_disk_with_the_defaults(tmp_path):
    got = raid(tmp_path, show='echo "$RAID_LEVEL|$RAID_SPARES|[$RAID_MEMBERS]|$BOOT_DISKS"; env | grep "^RAID_LEVEL=\\|^BOOT_DISKS="')
    assert got.stdout.splitlines() == ["rc=0", "none|0|[]|/dev/sda", "RAID_LEVEL=none", "BOOT_DISKS=/dev/sda"]


@pytest.mark.parametrize("kwargs, text", [
    ({"level": "none", "disks": "/dev/sda"}, "raid_disks given without a RAID level"),
    ({"level": "none", "spares": "1"}, "a spare needs a RAID level"),
    ({"spares": "2"}, "raid_spares must be 0 or 1"), ({"spares": "x"}, "raid_spares must be 0 or 1"),
    ({"level": "raid0"}, "unknown RAID level: raid0"),
    ({"level": "raid5", "spares": "1"}, "a spare is offered only with RAID1"),
    ({"level": "raid1", "disks": "sda"}, "RAID disk must be an absolute /dev path: sda"),
    ({"level": "raid1", "disks": "/dev/"}, "RAID disk is not a whole-disk path: /dev/"),
    ({"level": "raid1", "disks": "/dev/a/b"}, "RAID disk is not a whole-disk path: /dev/a/b"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sda"}, "RAID disk listed twice: /dev/sda"),
    ({"level": "raid1", "disks": "/dev/sdb,/dev/sda"}, "the first RAID disk must be the chosen disk (/dev/sda)"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdz"}, "RAID disk does not exist or is not a whole disk: /dev/sdz"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdi"}, "refusing the disk that contains /cdrom: /dev/sdi"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdr"}, "a removable disk cannot be a RAID member: /dev/sdr"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdm"}, "cannot read removable for /dev/sdm"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdu"}, "a USB disk cannot be a RAID member: /dev/sdu"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdx"}, "cannot identify the bus of /dev/sdx"),
    ({"level": "raid1", "disks": "/dev/sda"}, "raid1 needs at least 2 disks, got 1"),
    ({"level": "raid1", "disks": "/dev/sda,/dev/sdb", "spares": "1"}, "raid1 needs at least 3 disks, got 2"),
    ({"level": "raid5", "disks": "/dev/sda,/dev/sdb"}, "raid5 needs at least 3 disks, got 2"),
    ({"level": "raid6", "disks": "/dev/sda,/dev/sdb,/dev/sdc"}, "raid6 needs at least 4 disks, got 3"),
    ({"level": "raid10", "disks": "/dev/sda,/dev/sdb,/dev/sdc"}, "raid10 needs at least 4 disks, got 3"),
    ({"level": "raid1"}, "raid1 needs at least 2 disks, got 0")])
def test_each_refusal_names_the_reason(tmp_path, kwargs, text):
    got = raid(tmp_path, **kwargs)
    assert failed(got) != "" and f": {text}\n" in got.stderr, got.stderr


def test_the_refusals_carry_their_failure_codes(tmp_path):
    assert failed(raid(tmp_path, level="raid1", disks="/dev/sda,/dev/sdi")) == "iso-target"
    assert failed(raid(tmp_path, level="raid1", disks="/dev/sda,/dev/sdb", virt="virtual")) == "raid-virtual"
    assert failed(raid(tmp_path, level="raid0")) == "invalid-raid"
    assert failed(raid(tmp_path, level="none", spares="1")) == "invalid-raid"


def test_an_unknown_virtualization_does_not_stop_a_raid_choice_but_a_virtual_one_does(tmp_path):
    two = "/dev/sda,/dev/sdb"
    assert raid(tmp_path, level="raid1", disks=two, virt="unknown").stdout.startswith("rc=0")
    assert failed(raid(tmp_path, level="raid1", disks=two, virt="virtual")) == "raid-virtual"


SHOW = 'echo "$RAID_LEVEL|$RAID_SPARES|$RAID_MEMBERS|$BOOT_DISKS|$RAID_COUNT"; env | grep "^RAID_\\|^BOOT_DISKS=" | sort'


def test_a_valid_array_publishes_members_boot_disks_and_count_exported(tmp_path):
    got = raid(tmp_path, level="raid5", disks="/dev/sda,/dev/sdb,/dev/sdc", show=SHOW)
    assert got.stdout.splitlines() == [
        "rc=0", "raid5|0|sda sdb sdc|/dev/sda /dev/sdb /dev/sdc|3",
        "BOOT_DISKS=/dev/sda /dev/sdb /dev/sdc", "RAID_COUNT=3", "RAID_LEVEL=raid5", "RAID_MEMBERS=sda sdb sdc", "RAID_SPARES=0"]


def test_raid1_with_a_spare_counts_the_spare_among_the_disks(tmp_path):
    got = raid(tmp_path, level="raid1", disks="/dev/sda,/dev/sdb,/dev/sdc", spares="1", show=SHOW)
    assert got.stdout.splitlines()[:2] == ["rc=0", "raid1|1|sda sdb sdc|/dev/sda /dev/sdb /dev/sdc|3"]


def test_the_minimum_counts_exactly_pass(tmp_path):
    for level, disks in (("raid1", "/dev/sda,/dev/sdb"), ("raid6", "/dev/sda,/dev/sdb,/dev/sdc,/dev/sdd"),
                         ("raid10", "/dev/sda,/dev/sdb,/dev/sdc,/dev/sdd")):
        assert raid(tmp_path, level=level, disks=disks).stdout.startswith("rc=0"), level


# --- wait_node / verify_type ------------------------------------------------------------------------------------------

WAIT = ("n=0; partition_node_ready() { n=$((n + 1)); echo \"ready? $1\" >&2; [ \"$n\" -gt \"$OK_AFTER\" ]; }; "
        "sleep() { echo \"sleep $1\"; }; ")


def wait(dry: int, ok_after: int):
    return sh(f'{WAIT} DRY_RUN={dry}; wait_node /dev/sda1 partition-nodes; echo "rc=$?"', env={"OK_AFTER": str(ok_after)})


def test_wait_node_returns_at_once_in_a_dry_run_without_looking_at_the_node():
    got = wait(1, 99)
    assert got.stdout == "rc=0\n" and got.stderr == ""


def test_wait_node_sleeps_a_second_per_miss_until_the_node_is_ready():
    got = wait(0, 2)
    assert got.stdout == "sleep 1\nsleep 1\nrc=0\n"
    assert wait(0, 0).stdout == "rc=0\n"


def test_wait_node_gives_up_after_five_waits_by_the_name_it_was_given():
    got = wait(0, 99)
    assert got.stdout == "sleep 1\n" * 5
    assert failed(got) == "partition-nodes" and "/dev/sda1 did not appear within 5 seconds" in got.stderr
    assert got.stderr.count("ready?") == 7
    assert wait(0, 5).stdout == "sleep 1\n" * 5 + "rc=0\n"


def verify(dry: int, blkid_type: str, rc: int):
    pre = f'blkid_value() {{ [ "$1" = TYPE ] && [ "$2" = /dev/md0 ] || return 9; printf "%s" "{blkid_type}"; return {rc}; }}'
    return sh(f'DRY_RUN={dry}; verify_type /dev/md0 ext4; echo "rc=$?"', pre=pre)


def test_verify_type_passes_on_the_expected_type_and_skips_a_dry_run():
    assert verify(0, "ext4", 0).stdout == "rc=0\n"
    assert verify(1, "nothing", 5).stdout == "rc=0\n"


def test_verify_type_tells_a_probe_that_failed_from_a_type_that_differs():
    wrong = verify(0, "vfat", 0)
    assert failed(wrong) == "format-verify" and "/dev/md0 is not ext4 after formatting" in wrong.stderr
    probe = verify(0, "ext4", 2)
    assert failed(probe) == "format-probe" and "blkid could not verify /dev/md0" in probe.stderr


# --- partition_raid ---------------------------------------------------------------------------------------------------

def member_lines(name: str) -> list[str]:
    disk = f"/dev/{name}"
    return [
        f"RUN partition-zap|could not erase the old partition table on {disk}|sgdisk --zap-all {disk}",
        (f"RUN partition-create|could not create the GPT partitions on {disk}|sgdisk --new=1:1MiB:+512MiB --typecode=1:EF00 "
         f"--change-name=1:EFI --new=3:0:+1MiB --typecode=3:EF02 --change-name=3:bios_grub --new=2:0:0 --typecode=2:FD00 "
         f"--change-name=2:raid {disk}"),
        f"RUN partition-reread|kernel did not accept the new partition table on {disk}|blockdev --rereadpt {disk}",
        f"WAIT {disk}1 partition-nodes", f"WAIT {disk}2 partition-nodes",
        f"RUN format-esp|mkfs.vfat failed on {disk}1|mkfs.vfat -F 32 -n EFI {disk}1",
        f"VERIFY {disk}1 vfat"]


#: The agent's DEVROOT is the test's own directory, never the host's /dev (tests/test_tests_never_touch_host_dev.py, #5258): the
#: fixture below sets it per test, and `as_dev` reads it back as /dev, as the commands name a drive on a machine.
DEV = "/nonexistent-dev"


@pytest.fixture(autouse=True)
def fake_dev(tmp_path, monkeypatch):
    (tmp_path / "dev").mkdir()
    monkeypatch.setattr(sys.modules[__name__], "DEV", (tmp_path / "dev").as_posix())


def as_dev(got: subprocess.CompletedProcess) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(got.args, got.returncode, got.stdout.replace(DEV, "/dev"), got.stderr.replace(DEV, "/dev"))


def record() -> str:
    return ('wait_node() { printf "WAIT %s %s\\n" "$1" "$2"; }; verify_type() { printf "VERIFY %s %s\\n" "$1" "$2"; }; '
            f"DEVROOT='{DEV}'; ANSWER_HOSTNAME=srv1; DRY_RUN=0; ")


def partition(members: str, level: str, spares: int = 0, show: str = ""):
    count = len(members.split())
    return as_dev(sh(f'{record()} RAID_MEMBERS="{members}"; RAID_LEVEL={level}; RAID_SPARES={spares}; RAID_COUNT={count}; '
                     f"partition_raid; {show}"))


def test_raid1_of_two_disks_runs_every_step_in_order_with_the_exact_commands():
    got = partition("sda sdb", "raid1")
    assert got.returncode == 0, got.stderr
    assert got.stdout.splitlines() == [
        *member_lines("sda"), *member_lines("sdb"),
        "RUN raid-module|the kernel could not load raid1|modprobe raid1",
        ("RUN raid-create|mdadm could not create the raid1 array|mdadm --create /dev/md0 --run --metadata=1.2 --homehost=srv1 "
         "--level=1 --raid-devices=2 /dev/sda2 /dev/sdb2"),
        "WAIT /dev/md0 raid-node",
        "RUN format-root|mkfs.ext4 failed on /dev/md0|mkfs.ext4 -F -L root /dev/md0",
        "VERIFY /dev/md0 ext4"]


@pytest.mark.parametrize("level, module, number, members", [
    ("raid1", "raid1", "1", "sda sdb"), ("raid5", "raid456", "5", "sda sdb sdc"), ("raid6", "raid456", "6", "sda sdb sdc sdd"),
    ("raid10", "raid10", "10", "sda sdb sdc sdd")])
def test_each_level_loads_its_module_and_creates_with_its_number(level, module, number, members):
    got = partition(members, level).stdout.splitlines()
    count = len(members.split())
    parts = " ".join(f"/dev/{m}2" for m in members.split())
    assert f"RUN raid-module|the kernel could not load {module}|modprobe {module}" in got
    assert (f"RUN raid-create|mdadm could not create the {level} array|mdadm --create /dev/md0 --run --metadata=1.2 "
            f"--homehost=srv1 --level={number} --raid-devices={count} {parts}") in got


def test_a_spare_is_left_out_of_the_active_devices_and_named_separately():
    got = partition("sda sdb sdc", "raid1", 1).stdout.splitlines()
    assert ("RUN raid-create|mdadm could not create the raid1 array|mdadm --create /dev/md0 --run --metadata=1.2 "
            "--homehost=srv1 --level=1 --raid-devices=2 --spare-devices=1 /dev/sda2 /dev/sdb2 /dev/sdc2") in got


def test_it_publishes_the_first_esp_the_root_array_and_the_lists_exported():
    show = 'echo "$ESP_NODE|$ROOT_NODE|$ESP_NODES|$RAID_PARTS"; env | grep "^ESP_NODE=\\|^ROOT_NODE=\\|^ESP_NODES=\\|^RAID_PARTS=" | sort'
    got = partition("sda sdb", "raid1", show=show).stdout.splitlines()
    assert got[-5:] == ["/dev/sda1|/dev/md0|/dev/sda1 /dev/sdb1|/dev/sda2 /dev/sdb2", "ESP_NODE=/dev/sda1", "ESP_NODES=/dev/sda1 /dev/sdb1",
                        "RAID_PARTS=/dev/sda2 /dev/sdb2", "ROOT_NODE=/dev/md0"]


def test_the_first_esp_of_three_is_the_boot_one():
    got = partition("sda sdb sdc", "raid5", show='echo "$ESP_NODE|$ESP_NODES"')
    assert got.stdout.splitlines()[-1] == "/dev/sda1|/dev/sda1 /dev/sdb1 /dev/sdc1"


def test_a_dry_run_prints_the_same_commands_and_waits_for_nothing():
    got = as_dev(sh(f"DEVROOT='{DEV}'; " 'ANSWER_HOSTNAME=srv1; DRY_RUN=1; RAID_MEMBERS="sda sdb"; RAID_LEVEL=raid1; RAID_SPARES=0; '
                    "RAID_COUNT=2; partition_raid; echo done"))
    assert got.returncode == 0, got.stderr
    runs = [line.split("|")[0] for line in got.stdout.splitlines()]
    assert runs.count("RUN partition-zap") == 2 and runs.count("RUN format-esp") == 2 and runs[-2:] == ["RUN format-root", "done"]


# --- raid_target_config -----------------------------------------------------------------------------------------------

CONF = ("WRITE 0644 /etc/mdadm/mdadm.conf\n# written by the ImageSrv installer (#1989)\nHOMEHOST <system>\nMAILADDR root\n{scan}\n"
        "RUN raid-initramfs|update-initramfs failed after writing mdadm.conf|chroot /t update-initramfs -u -k all\n"
        "WRITE 0644 /etc/imagesrv/raid\nlevel=raid1\ndisks=/dev/sda,/dev/sdb\nspares=0\narray=/dev/md0\n")
TARGET_ENV = "TARGET=/t; RAID_LEVEL=raid1; ANSWER_RAID_DISKS=/dev/sda,/dev/sdb; RAID_SPARES=0; "


def test_without_a_raid_level_nothing_is_written():
    assert sh("RAID_LEVEL=none; DRY_RUN=0; raid_target_config; echo rc=$?").stdout == "rc=0\n"
    assert sh("unset RAID_LEVEL; DRY_RUN=0; raid_target_config; echo rc=$?").stdout == "rc=0\n"


def test_a_dry_run_prints_the_scan_command_and_writes_a_placeholder_line():
    got = sh(f"{TARGET_ENV} DRY_RUN=1; raid_target_config")
    assert got.stdout == "PRINT mdadm --detail --scan\n" + CONF.format(scan="ARRAY <scan>")


def test_a_real_run_writes_the_arrays_own_line_from_mdadm():
    got = sh(f'{TARGET_ENV} DRY_RUN=0; mdadm() {{ [ "$1 $2 $3" = "--detail --scan " ] && echo "ARRAY /dev/md0 metadata=1.2 UUID=u"; }}; '
             "raid_target_config")
    assert got.returncode == 0, got.stderr
    assert got.stdout == CONF.format(scan="ARRAY /dev/md0 metadata=1.2 UUID=u")


def test_the_health_page_fact_names_the_level_the_disks_and_the_spare():
    got = sh("TARGET=/t; RAID_LEVEL=raid1; ANSWER_RAID_DISKS=/dev/sda,/dev/sdb,/dev/sdc; RAID_SPARES=1; DRY_RUN=1; raid_target_config")
    assert got.stdout.endswith("WRITE 0644 /etc/imagesrv/raid\nlevel=raid1\ndisks=/dev/sda,/dev/sdb,/dev/sdc\nspares=1\narray=/dev/md0\n")


def test_a_scan_that_failed_or_listed_no_array_is_not_written():
    broke = sh(f"{TARGET_ENV} DRY_RUN=0; mdadm() {{ echo 'ARRAY x'; return 1; }}; raid_target_config")
    assert failed(broke) == "raid-scan" and "mdadm --detail --scan failed" in broke.stderr and "WRITE" not in broke.stdout
    empty = sh(f"{TARGET_ENV} DRY_RUN=0; mdadm() {{ echo 'nothing here'; }}; raid_target_config")
    assert failed(empty) == "raid-scan" and "listed no array" in empty.stderr and "WRITE" not in empty.stdout


# --- raid_extra_esps --------------------------------------------------------------------------------------------------

def extra(esps: str):
    return sh(f'TARGET=/t; ESP_NODES="{esps}"; raid_extra_esps; echo done')


def esp_lines(node: str, n: int) -> list[str]:
    mnt = f"/boot/efi{n}"
    return [
        f"RUN esp-dir|could not create {mnt}|mkdir -p /t{mnt}",
        f"RUN mount-esp|could not mount {node}|mount {node} /t{mnt}",
        (f"RUN grub-uefi|UEFI grub-install failed on {node}|chroot /t grub-install --target=x86_64-efi --efi-directory={mnt} "
         "--bootloader-id=debian --force-extra-removable --no-nvram"),
        f"RUN unmount-esp|could not unmount {node}|umount /t{mnt}"]


def test_every_esp_but_the_first_gets_the_loader_mounted_under_its_own_number():
    got = extra("/dev/sda1 /dev/sdb1 /dev/sdc1").stdout.splitlines()
    assert got == [*esp_lines("/dev/sdb1", 2), *esp_lines("/dev/sdc1", 3), "done"]


def test_one_esp_has_nothing_extra_to_do():
    assert extra("/dev/sda1").stdout == "done\n"
    assert extra("").stdout == "done\n"
