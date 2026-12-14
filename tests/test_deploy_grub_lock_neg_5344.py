"""#5344 -- negative control for `deploy/grub-lock-host.sh` (#2452): what the existing `test_grub_upgrade_lock_2452.py` leaves open.

That file runs the script for real against a root and pins the flow (the lock lands, an existing password is kept, a lock that
would stop the boot is never applied, update-grub failing is named). These pin the places where a failure of one *step* used to be
able to turn into silence: a library that cannot be read, a file that cannot be written whole, a lock that cannot be taken out again
after a refused menu, a password that cannot be made, and the modes of what is written. Tools that must fail are stubs on a
directory ahead of PATH (`first=`), the way the existing file does it.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from test_grub_server_lock_2450 import SH, needs_sh
from test_grub_upgrade_lock_2452 import HOST, _host, _root

LIB_REL = Path("installer", "lib", "grublock.sh")


def stubs(tmp_path: Path, **bodies: str) -> Path:
    """A directory of stub tools; each body runs instead of the tool."""
    directory = tmp_path / "stubs"
    directory.mkdir()
    for name, body in bodies.items():
        path = directory / name
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8", newline="\n")
        path.chmod(0o755)
    return directory


def run_without_library(tmp_path: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([SH, str(HOST), *args], text=True, capture_output=True, timeout=60,
                          stdin=subprocess.DEVNULL, check=False, env={**os.environ, "IMAGESRV_GRUB_ROOT": str(tmp_path / "root")})


@needs_sh
def test_a_repo_without_the_lock_library_is_named_and_nothing_is_written(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    got = subprocess.run([SH, str(HOST), str(repo)], text=True, capture_output=True, timeout=60, stdin=subprocess.DEVNULL, check=False,
                         env={**os.environ, "IMAGESRV_GRUB_ROOT": str(tmp_path / "root")})
    assert got.returncode == 1
    assert got.stderr.strip() == f"grub-lock-host: grub-lock-source: cannot read {repo / LIB_REL}"
    assert not (tmp_path / "root").exists()


@needs_sh
@pytest.mark.parametrize("args", [[], ["one", "two"]])
def test_exactly_one_argument_or_usage_exit_2(tmp_path, args):
    got = run_without_library(tmp_path, *args)
    assert got.returncode == 2 and got.stderr.strip() == "usage: grub-lock-host.sh <repo-dir>"


@needs_sh
def test_the_lock_is_executable_and_the_recovery_drop_in_says_why(tmp_path):
    root = _root(tmp_path, "iso-1101")
    got, _ = _host(tmp_path, root)
    assert got.returncode == 0, got.stdout + got.stderr
    lock = root / "etc" / "grub.d" / "01_imagesrv_lock"
    defaults = root / "etc" / "default" / "grub.d" / "imagesrv-lock.cfg"
    if os.name == "posix":
        assert stat.S_IMODE(lock.stat().st_mode) == 0o755 and stat.S_IMODE(defaults.stat().st_mode) == 0o644
    assert defaults.read_text(encoding="utf-8") == (
        "# ImageSrv (#2452): Debian's recovery entries boot without the GRUB password.\nGRUB_DISABLE_RECOVERY=true\n")
    assert not [p for p in lock.parent.iterdir() if p.name.endswith(".new")], "no half-written file is left"


@needs_sh
@pytest.mark.parametrize("blocked", ["etc/grub.d/01_imagesrv_lock.new", "etc/default/grub.d/imagesrv-lock.cfg.new"])
def test_a_file_that_cannot_be_written_whole_is_exit_1_by_name_and_update_grub_never_runs(tmp_path, blocked):
    root = _root(tmp_path, "iso-1101")
    (root / blocked).mkdir(parents=True)          # the file next to it cannot be created: it is a directory
    got, ran = _host(tmp_path, root)
    name = "/" + blocked.removesuffix(".new")
    assert got.returncode == 1
    assert got.stderr.strip().splitlines()[-1] == f"grub-lock-host: grub-lock-write: cannot write {name}"
    assert "update-grub" not in ran and "grub-locked:" not in got.stdout


@needs_sh
@pytest.mark.parametrize("stuck, name", [("01_imagesrv_lock", "/etc/grub.d/01_imagesrv_lock"),
                                         ("imagesrv-lock.cfg", "/etc/default/grub.d/imagesrv-lock.cfg")])
def test_what_this_run_added_that_cannot_be_taken_out_is_said_by_name(tmp_path, stuck, name):
    root = _root(tmp_path, "iso-1101")
    real_rm = shutil.which("rm")
    first = stubs(tmp_path, rm=f'for a; do case "$a" in *{stuck}) exit 1;; esac; done\nexec {real_rm} "$@"\n')
    got, ran = _host(tmp_path, root, first=first, HARDCODED_ID="1")
    assert got.returncode == 1 and "update-grub" not in ran
    assert f"grub-lock-host: could not remove {name}" in got.stderr.splitlines(), got.stderr
    assert got.stderr.strip().splitlines()[-1].startswith("grub-lock-host: grub-menu-unlocked: ")


@needs_sh
def test_a_lock_that_was_there_before_is_not_taken_out_and_says_nothing(tmp_path):
    root = _root(tmp_path, "iso-1101")
    first, _ = _host(tmp_path, root)
    assert first.returncode == 0
    real_rm = shutil.which("rm")
    refuse = stubs(tmp_path, rm=f'for a; do case "$a" in *01_imagesrv_lock|*imagesrv-lock.cfg) exit 1;; esac; done\nexec {real_rm} "$@"\n')
    got, _ = _host(tmp_path, root, run="bin-2", first=refuse, HARDCODED_ID="1")
    assert got.returncode == 1 and "could not remove" not in got.stderr
    assert (root / "etc" / "grub.d" / "01_imagesrv_lock").exists()


@needs_sh
def test_a_password_that_cannot_be_made_is_exit_1_by_name_and_nothing_is_written(tmp_path):
    root = _root(tmp_path, "iso-1101")
    real_head = shutil.which("head")
    first = stubs(tmp_path, head=f'[ "$*" = "-c 20" ] && exit 0\nexec {real_head} "$@"\n')
    got, ran = _host(tmp_path, root, first=first)
    assert got.returncode == 1
    assert got.stderr.strip().splitlines()[-1] == "grub-lock-host: grub-password: could not make the GRUB password from /dev/urandom"
    assert not (root / "etc" / "imagesrv" / "grub-password").exists() and "update-grub" not in ran
    assert not (root / "etc" / "grub.d" / "01_imagesrv_lock").exists()


@needs_sh
def test_a_password_directory_that_cannot_be_made_is_exit_1_by_name(tmp_path):
    root = _root(tmp_path, "iso-1101")
    (root / "etc" / "imagesrv").write_text("a file where the directory should be" + chr(10), encoding="utf-8")
    got, ran = _host(tmp_path, root)
    assert got.returncode == 1
    assert got.stderr.strip().splitlines()[-1] == "grub-lock-host: grub-password: cannot create /etc/imagesrv"
    assert "update-grub" not in ran


@needs_sh
@pytest.mark.skipif(os.name == "nt", reason="needs symlinks")
def test_a_password_that_cannot_be_written_and_is_not_there_is_exit_1_by_name(tmp_path):
    """A dangling link in the password's place: nothing is there (-e), and nothing can be written (noclobber)."""
    root = _root(tmp_path, "iso-1101")
    folder = root / "etc" / "imagesrv"
    folder.mkdir(parents=True)
    (folder / "grub-password").symlink_to(tmp_path / "nowhere")
    got, ran = _host(tmp_path, root)
    assert got.returncode == 1
    assert got.stderr.strip().splitlines()[-1] == "grub-lock-host: grub-password: cannot write /etc/imagesrv/grub-password"
    assert "update-grub" not in ran


@needs_sh
def test_grub_mkconfig_failing_is_named_the_lock_is_taken_out_and_the_live_menu_is_untouched(tmp_path):
    root = _root(tmp_path, "iso-1101")
    old = (root / "boot" / "grub" / "grub.cfg").read_text(encoding="utf-8")
    first = stubs(tmp_path, **{"grub-mkconfig": "exit 1\n"})
    got, ran = _host(tmp_path, root, first=first)
    assert got.returncode == 1
    assert got.stderr.strip().splitlines()[-1] == "grub-lock-host: grub-config: grub-mkconfig failed -- the lock was not applied"
    assert "update-grub" not in ran
    assert (root / "boot" / "grub" / "grub.cfg").read_text(encoding="utf-8") == old
    assert not (root / "etc" / "grub.d" / "01_imagesrv_lock").exists()
    assert not (root / "etc" / "default" / "grub.d" / "imagesrv-lock.cfg").exists()


@needs_sh
def test_update_grub_failing_says_its_exit_code_exactly(tmp_path):
    root = _root(tmp_path, "iso-1101")
    got, _ = _host(tmp_path, root, UPDATE_GRUB_FAIL="1")
    assert got.stderr.strip().splitlines()[-1] == "grub-lock-host: grub-config: update-grub failed (exit 1)"


@needs_sh
def test_a_success_leaves_no_side_file_and_the_password_message_says_which_case_it_was(tmp_path):
    root = _root(tmp_path, "iso-1101")
    got, _ = _host(tmp_path, root)
    assert got.returncode == 0, got.stderr
    assert sorted(p.name for p in (root / "boot" / "grub").iterdir()) == ["grub.cfg"]
    assert got.stdout.splitlines() == ["grub-lock-host: made /etc/imagesrv/grub-password (0600)", f"grub-locked: {root.as_posix()}/boot/grub/grub.cfg"]
    again, _ = _host(tmp_path, root, run="bin-2")
    assert again.stdout.splitlines()[0] == "grub-lock-host: /etc/imagesrv/grub-password is there -- kept"


@needs_sh
def test_a_refused_menu_says_the_live_file_was_not_touched_and_where_it_is(tmp_path):
    root = _root(tmp_path, "iso-1101")
    got, _ = _host(tmp_path, root, HARDCODED_ID="1")
    last = got.stderr.strip().splitlines()[-1]
    assert last.endswith(f" -- the lock was not applied, {root.as_posix()}/boot/grub/grub.cfg is not touched"), last


@needs_sh
def test_a_side_file_from_an_earlier_run_is_not_taken_for_this_runs_menu(tmp_path):
    root = _root(tmp_path, "iso-1101")
    first, before = _host(tmp_path, root)
    assert first.returncode == 0, first.stderr
    live = root / "boot" / "grub" / "grub.cfg"
    stale = live.with_name("grub.cfg.imagesrv-lock")
    stale.write_text(live.read_text(encoding="utf-8"), encoding="utf-8")      # a menu that would pass the verdict
    quiet = stubs(tmp_path, **{"grub-mkconfig": "exit 0\n"})              # answers 0 and writes nothing
    got, ran = _host(tmp_path, root, run="bin-2", first=quiet)
    assert got.returncode == 1 and "update-grub" not in ran[len(before):], got.stdout + got.stderr
    assert "grub-locked:" not in got.stdout
