"""#3131 -- every `must_run` step of the installer engine says how long it ran, and a failed one after how long.

`must_run` (installer/imagesrv-install) judged each partitioning, RAID, mount, chroot and grub-install
step by its exit code alone (touch map C-DSK-02/06/08/09, C-SYS-05, C-CFG-01, ...): a step that took
four minutes looked the same as one that took a second. The real function is cut out of the engine and run
here with a `date` whose answers the test dictates, so the seconds are exact and the test never sleeps.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from test_installer_engine import INSTALLER, LINUX_ONLY, SH

pytestmark = pytest.mark.skipif(SH is None, reason="a POSIX sh is required")


def _engine_functions() -> str:
    text = (INSTALLER / "imagesrv-install").read_text(encoding="utf-8")
    return "must_run() {" + text.split("\nmust_run() {", 1)[1].split("\nwrite_target() {", 1)[0] + "\n"


def _run(tmp_path: Path, body: str, *, dates: str = "100 107") -> subprocess.CompletedProcess:
    """`date +%s` answers the words of `dates` in turn, kept in a file (each call is a subshell)."""
    (tmp_path / "dates").write_text(dates + "\n", encoding="utf-8", newline="\n")
    harness = tmp_path / "harness.sh"
    harness.write_text(f"""DRY_RUN=0
fail() {{ echo "fail $1: $2" >&2; exit 2; }}
print_command() {{ echo "+ $*"; }}
date() {{
    set -- $(cat '{(tmp_path / "dates").as_posix()}')
    [ "$#" -gt 0 ] || return 1
    printf '%s\\n' "$1"; shift; echo "$*" > '{(tmp_path / "dates").as_posix()}'
}}
{_engine_functions()}
{body}
""", newline="\n")
    return subprocess.run([SH, str(harness)], text=True, capture_output=True, stdin=subprocess.DEVNULL)


@LINUX_ONLY
def test_a_step_that_worked_says_how_many_seconds_it_ran(tmp_path):
    got = _run(tmp_path, 'must_run partition "could not partition" true; echo "after: ok"')
    assert got.returncode == 0, got.stderr
    assert "installer: partition took 7 s\n" in got.stdout and got.stdout.endswith("after: ok\n")


@LINUX_ONLY
def test_a_step_that_failed_says_after_how_long_and_still_fails_by_name(tmp_path):
    got = _run(tmp_path, 'must_run mkfs "could not make the filesystem" sh -c "exit 3"; echo "never reached"')
    assert got.returncode == 2
    assert "installer: mkfs failed after 7 s\n" in got.stdout
    assert "fail mkfs: could not make the filesystem" in got.stderr and "never reached" not in got.stdout


@LINUX_ONLY
def test_a_clock_that_cannot_be_read_is_a_question_mark_not_zero_and_the_step_still_runs(tmp_path):
    got = _run(tmp_path, 'must_run partition "m" true; echo "after: ok"', dates="")      # `date` fails every time
    assert got.returncode == 0, got.stderr
    assert "installer: partition took ? s\n" in got.stdout and "after: ok" in got.stdout


@LINUX_ONLY
def test_a_dry_run_prints_the_command_and_measures_nothing(tmp_path):
    got = _run(tmp_path, 'DRY_RUN=1; must_run partition "m" sgdisk --zap-all /dev/vda')
    assert got.returncode == 0 and got.stdout == "+ sgdisk --zap-all /dev/vda\n"
