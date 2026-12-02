"""#3993 (Nadav 22/11, build-1): "Users is awkward. It should show me a list of usernames."

`win-users` asked the operator to type the path of the SAM file. It takes no input now: it asks every NTFS
partition (blkid says which; ntfscat reads, never writes) for \\Windows\\System32\\config\\SAM and lists the local
users of each install it finds, under the partition's name. A tool that could not look says so -- no chntpw or
ntfscat, a partition blkid could not read, a SAM that chntpw could not open, nothing found -- and never ends
green on a list that may be partial (principle 5).

Not written here, stays open on #3993: picking a user from the list and setting or clearing the password behind
the red confirmation (a screen: needs a mockup), and the metal run on a machine with Windows.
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
pytestmark = pytest.mark.skipif(not SH, reason="POSIX sh is required")


def fake(path: Path, name: str, body: str) -> None:
    target = path / name
    target.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8", newline="\n")
    target.chmod(0o755)


def station(tmp_path: Path, *, blkid: str, ntfscat: str, parts=("sda1", "sda2", "sdb1"),
            chntpw: str = 'echo "users of $2"', missing=()) -> dict[str, str]:
    """A fake /sys with the partitions, and blkid / ntfscat / chntpw that answer by device name."""
    for part in parts:
        disk = part[:3]
        d = tmp_path / "sys" / "block" / disk / part
        d.mkdir(parents=True)
        (d / "partition").write_text("1\n", newline="\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake(bindir, "blkid", blkid)
    fake(bindir, "ntfscat", ntfscat)
    fake(bindir, "chntpw", chntpw)
    for name in missing:
        (bindir / name).unlink()
    env = os.environ.copy()
    env.update(RUN_DIR=(tmp_path / "run").as_posix(), SYSROOT=tmp_path.as_posix(), MACHINE_NAME="lab-pc")
    if missing:
        # a host that has the binary installed must not stand in for the missing one: the PATH is the fake bin dir and
        # wrappers for the few ordinary tools the script calls, nothing else
        for tool in ("rm", "mkdir", "cat", "dirname", "hostname"):
            real = shutil.which(tool)
            if real:
                fake(bindir, tool, f'exec "{Path(real).as_posix()}" "$@"')
        env["PATH"] = str(bindir)
    else:
        env["PATH"] = str(bindir) + os.pathsep + env.get("PATH", "")
    return env


#: sda1 and sdb1 are NTFS, sda2 is ext4
BLKID = ('for last; do :; done; case "$last" in /dev/sda1|/dev/sdb1) echo ntfs ;; /dev/sda2) echo ext4 ;; esac; exit 0')


def run(tmp_path: Path, env: dict[str, str]) -> tuple[subprocess.CompletedProcess[str], str]:
    command = f'. "{SCRIPT.as_posix()}"; tools_windows_run win-users "" ""'
    done = subprocess.run([SH, "-c", command], env=env, text=True, encoding="utf-8", errors="replace",
                          capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    out = tmp_path / "run" / "tool-win-users.out"
    return done, out.read_text(encoding="utf-8") if out.exists() else ""


def test_two_windows_installs_are_both_listed_with_the_partition_they_are_on(tmp_path):
    env = station(tmp_path, blkid=BLKID, ntfscat='echo "SAMDATA of $2"')
    done, text = run(tmp_path, env)
    assert done.returncode == 0, (done.stderr, text)
    assert "במחיצה /dev/sda1" in text and "במחיצה /dev/sdb1" in text, text
    assert text.count("users of ") == 2 and "/dev/sda2" not in text, text   # the ext4 partition is not asked
    assert not list((tmp_path / "run").glob("sam.*")), "the SAM files hold hashes: they are removed after the run"


def test_a_partition_without_a_sam_is_not_an_install_and_not_an_error(tmp_path):
    env = station(tmp_path, blkid=BLKID, ntfscat='case "$2" in /dev/sda1) echo SAM ;; *) exit 1 ;; esac')
    done, text = run(tmp_path, env)
    assert done.returncode == 0, (done.stderr, text)
    assert "במחיצה /dev/sda1" in text and "/dev/sdb1" not in text, text


def test_nothing_found_is_not_checked_and_names_what_was_asked(tmp_path):
    env = station(tmp_path, blkid=BLKID, ntfscat="exit 1")
    done, text = run(tmp_path, env)
    assert done.returncode == 2, text
    assert "לא ניתן לבדוק" in text and "/dev/sda1" in text and "/dev/sdb1" in text, text
    assert "תקין" not in text


def test_a_partition_blkid_could_not_read_makes_the_list_not_whole_even_when_one_install_was_found(tmp_path):
    blkid = ('for last; do :; done; case "$last" in /dev/sda1) echo ntfs; exit 0 ;; /dev/sdb1) exit 4 ;; esac; exit 2')
    env = station(tmp_path, blkid=blkid, ntfscat="echo SAM")
    done, text = run(tmp_path, env)
    assert done.returncode == 2, text
    assert "במחיצה /dev/sda1" in text, text                       # what was read is still shown
    assert "מחיצות שלא נקראו" in text and "/dev/sdb1" in text, text
    assert "אינה כל המשתמשים" in text


def test_a_sam_chntpw_cannot_open_is_not_a_clean_list(tmp_path):
    env = station(tmp_path, blkid=BLKID, ntfscat="echo SAM", chntpw='echo "cannot open" >&2; exit 1')
    done, text = run(tmp_path, env)
    assert done.returncode == 2, text
    assert "קריאת SAM נכשלה במחיצה /dev/sda1" in text, text


@pytest.mark.parametrize("gone", ["ntfscat", "chntpw"])
def test_a_missing_binary_is_could_not_check_never_an_empty_list(tmp_path, gone):
    env = station(tmp_path, blkid=BLKID, ntfscat="echo SAM", missing=(gone,))
    done, text = run(tmp_path, env)
    assert done.returncode == 2, text
    assert "לא ניתן לבדוק" in text and gone in text, text
