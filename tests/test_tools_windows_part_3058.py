"""#3058 (mockup 19, Nadav 01/12): the Windows password tools take a PARTITION, not a typed SAM path.

The agent mounts the partition (ntfs-3g, read-write only for a clean volume), finds
Windows/System32/config/SAM, runs chntpw on it and unmounts on every exit -- all with fake binaries here.
Real Windows 11 + the real chntpw are verified on metal (the issue says so); these tests hold the contract:
refuse a hibernated volume before writing, a failed unmount is a failure, "reset" needs proof the SAM changed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "agent/lib/tools/tools_windows.sh"
SH = shutil.which("sh")
pytestmark = pytest.mark.skipif(not SH or not shutil.which("sha256sum"), reason="POSIX sh and sha256sum are required")


def fake(path: Path, name: str, body: str) -> None:
    target = path / name
    target.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
    target.chmod(0o755)


def lab(tmp_path: Path, *, probe_rc: int = 0, with_sam: bool = True, umount_rc: int = 0, modify: bool = True) -> dict[str, str]:
    bindir, state = tmp_path / "bin", tmp_path / "state"
    bindir.mkdir()
    state.mkdir()
    (tmp_path / "sys/class/block/sda3").mkdir(parents=True)
    fake(bindir, "ntfs-3g.probe", f"exit {probe_rc}")
    fake(bindir, "ntfs-3g", 'for a in "$@"; do last=$a; done; echo "$*" >> "$STATE/mounts"; '
                            + ('mkdir -p "$last/Windows/System32/config"; echo sam > "$last/Windows/System32/config/SAM"; ' if with_sam else ":"))
    fake(bindir, "umount", f'echo "$*" >> "$STATE/umounts"; exit {umount_rc}')
    fake(bindir, "chntpw", 'echo "chntpw $*" >> "$STATE/chntpw"; '
                           + 'case "$1" in -l) printf "student  | 1001 |\n" ;; -u) '
                           + ('for last; do :; done; echo changed >> "$last"; ' if modify else ":") + ";; esac")
    env = os.environ.copy()
    env.update(RUN_DIR=str(tmp_path / "run"), MACHINE_NAME="lab-pc", SYSROOT=str(tmp_path), STATE=str(state))
    env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    return env


def run(tmp_path: Path, env: dict[str, str], tool: str, arg: str, confirm: str = "lab-pc"):
    command = f'. "{SCRIPT.as_posix()}"; cd "{tmp_path.as_posix()}"; tools_windows_run "$1" "$2" "$3"'
    done = subprocess.run([SH, "-c", command, "x", tool, arg, confirm], env=env, text=True, encoding="utf-8",
                          errors="replace", capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    out = tmp_path / "run" / f"tool-{tool}.out"
    return done, out.read_text(encoding="utf-8") if out.exists() else ""


def lines(tmp_path: Path, name: str) -> list[str]:
    path = tmp_path / "state" / name
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def test_users_of_a_partition_are_listed_from_a_read_only_mount_and_it_is_unmounted(tmp_path):
    env = lab(tmp_path)
    done, out = run(tmp_path, env, "win-users", "/dev/sda3")
    assert done.returncode == 0, (done.stderr, out)
    assert "student" in out
    assert [m.split()[1] for m in lines(tmp_path, "mounts")] == ["ro,nosuid,nodev"]
    assert len(lines(tmp_path, "umounts")) == 1


def test_a_hibernated_windows_may_be_listed_read_only_but_is_never_written(tmp_path):
    env = lab(tmp_path, probe_rc=14)
    done, out = run(tmp_path, env, "win-users", "/dev/sda3")
    assert done.returncode == 0, out
    done, out = run(tmp_path, env, "win-blank-password", "/dev/sda3:student")
    assert done.returncode == 2 and "הפעלה מהירה" in out
    assert [m.split()[1] for m in lines(tmp_path, "mounts")] == ["ro,nosuid,nodev"]   # no rw mount, ever
    assert not any("-u" in c for c in lines(tmp_path, "chntpw"))


def test_a_partition_without_windows_is_a_failure_and_still_unmounted(tmp_path):
    env = lab(tmp_path, with_sam=False)
    done, out = run(tmp_path, env, "win-users", "/dev/sda3")
    assert done.returncode == 2 and "לא נמצא Windows" in out
    assert len(lines(tmp_path, "umounts")) == 1


def test_reset_writes_to_a_clean_volume_proves_the_sam_changed_and_unmounts(tmp_path):
    env = lab(tmp_path)
    done, out = run(tmp_path, env, "win-blank-password", "/dev/sda3:student")
    assert done.returncode == 0, (done.stderr, out)
    assert [m.split()[1] for m in lines(tmp_path, "mounts")] == ["rw,nosuid,nodev"]
    assert any(c.startswith("chntpw -u student") for c in lines(tmp_path, "chntpw"))
    assert len(lines(tmp_path, "umounts")) == 1


def test_a_reported_success_with_an_unchanged_sam_is_not_a_reset(tmp_path):
    env = lab(tmp_path, modify=False)
    done, out = run(tmp_path, env, "win-blank-password", "/dev/sda3:student")
    assert done.returncode == 2 and "לא השתנה" in out
    assert len(lines(tmp_path, "umounts")) == 1


def test_a_failed_unmount_fails_the_run_even_when_the_tool_succeeded(tmp_path):
    env = lab(tmp_path, umount_rc=1)
    done, out = run(tmp_path, env, "win-users", "/dev/sda3")
    assert done.returncode == 2 and "ניתוק המחיצה נכשל" in out


def test_the_destructive_tool_is_refused_without_the_confirmation_before_any_mount(tmp_path):
    env = lab(tmp_path)
    done, out = run(tmp_path, env, "win-blank-password", "/dev/sda3:student", confirm="wrong")
    assert done.returncode == 3
    assert not lines(tmp_path, "mounts")


@pytest.mark.parametrize("arg", ["/dev/../etc/passwd", "/dev/nosuch9", "/dev/sda3;x"])
def test_only_a_real_partition_node_is_accepted(tmp_path, arg):
    env = lab(tmp_path)
    done, out = run(tmp_path, env, "win-users", arg)
    assert done.returncode == 2 and not lines(tmp_path, "mounts")
