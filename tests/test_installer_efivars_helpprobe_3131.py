"""#3131 -- two installer swallows say what they saw (touch map C-DSK-12, C-SYS-08).

C-DSK-12: `mount -t efivarfs ... 2>/dev/null` threw the kernel's reason away; the progress line said only "not mounted".
C-SYS-08: a GUI whose `--help` failed (or named neither option) silently fell back to `--wizard-cmd`.
Neither decides anything new: the install goes on exactly as before. The real functions are cut out of the real files.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from test_installer_engine import INSTALLER, LINUX_ONLY, SH

pytestmark = pytest.mark.skipif(SH is None, reason="a POSIX sh is required")


def _cut(rel: str, start: str, end: str) -> str:
    text = (INSTALLER / rel).read_text(encoding="utf-8")
    return start + text.split(start, 1)[1].split(end, 1)[0]


def _sh(tmp_path: Path, body: str) -> subprocess.CompletedProcess:
    harness = tmp_path / "harness.sh"
    harness.write_text(body, newline="\n")
    return subprocess.run([SH, str(harness)], text=True, capture_output=True, stdin=subprocess.DEVNULL)


def _efivars(tmp_path: Path, mount_body: str) -> subprocess.CompletedProcess:
    fn = _cut("lib/finish.sh", "mount_target_efivars() {", "\n}\n") + "\n}\n"
    return _sh(tmp_path, f"""TARGET=/t
progress() {{ echo "progress: $*"; }}
mount() {{ {mount_body}; }}
{fn}
mount_target_efivars; echo "rc=$?"
""")


@LINUX_ONLY
def test_a_refused_efivarfs_mount_keeps_the_reason_in_the_progress_line(tmp_path):
    got = _efivars(tmp_path, 'echo "mount: efivarfs: permission denied" >&2; return 32')
    assert got.returncode == 0, got.stderr
    assert "rc=1" in got.stdout
    assert "efivarfs not mounted in the target (mount: efivarfs: permission denied)" in got.stdout
    assert "EFI/BOOT fallback only" in got.stdout


@LINUX_ONLY
def test_a_refusal_with_no_words_says_so_and_a_good_mount_is_silent(tmp_path):
    got = _efivars(tmp_path, "return 1")
    assert "(no reason given)" in got.stdout and "rc=1" in got.stdout
    ok = _efivars(tmp_path, "return 0")
    assert ok.stdout == "rc=0\n"


def _probe(tmp_path: Path, gui_body: str) -> subprocess.CompletedProcess:
    fn = _cut("imagesrv-installer", "gui_cmd_option() {", "\n}\n") + "\n}\n"
    gui = tmp_path / "gui"
    gui.write_text("#!/bin/sh\n" + gui_body + "\n", newline="\n")
    gui.chmod(0o755)
    return _sh(tmp_path, f"""GUI_BIN='{gui.as_posix()}'
note() {{ echo "note: $*"; }}
{fn}
gui_cmd_option; echo "opt=$_opt cwd=$_cwd"
""")


@LINUX_ONLY
def test_the_new_option_is_picked_silently(tmp_path):
    got = _probe(tmp_path, "echo 'usage: --install-cmd X --install-cwd D'")
    assert got.stdout == "opt=--install-cmd cwd=--install-cwd\n"


@LINUX_ONLY
def test_the_old_option_is_picked_silently_when_help_names_it(tmp_path):
    got = _probe(tmp_path, "echo 'usage: --wizard-cmd X'")
    assert got.stdout == "opt=--wizard-cmd cwd=--wizard-cwd\n"


@LINUX_ONLY
def test_a_help_that_fails_or_names_neither_falls_back_out_loud_with_its_exit_code(tmp_path):
    got = _probe(tmp_path, "echo 'boom' >&2; exit 7")
    assert "opt=--wizard-cmd cwd=--wizard-cwd" in got.stdout
    assert "note: the GUI's --help (exit 7) names neither --install-cmd nor --wizard-cmd" in got.stdout
