"""#3131 (C-SYS-06) -- the install log survives the reboot: a copy of it is put on the installed server.

The gui-bridge runs the engine with its stdout in `/run/imagesrv/install.log`, the live system's tmpfs,
and nothing copied it: an install the operator is asked about next week left no log on the server.
`keep_install_log` (installer/lib/finish.sh, called by the engine after the clock check and before the
target is released) copies what the log holds to `/var/log/imagesrv-install.log` (0600); the bridge hands
the engine the path as INSTALL_LOG. Losing the copy never fails an install that worked, but it is said.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

from test_installer_engine import INSTALLER, LINUX_ONLY, SH
from test_installer_gui_bridge import FORM, _machine, bridge

pytestmark = pytest.mark.skipif(SH is None, reason="a POSIX sh is required")


def _keep(tmp_path: Path, *, log: str | None, dry_run: int = 0, set_var: bool = True):
    target = tmp_path / "target"
    target.mkdir()
    install_log = tmp_path / "install.log"
    if log is not None:
        install_log.write_text(log, encoding="utf-8")
    harness = tmp_path / "harness.sh"
    var = f"INSTALL_LOG='{install_log.as_posix()}'\n" if set_var else ""
    harness.write_text(f"""DRY_RUN={dry_run} TARGET='{target.as_posix()}'
{var}. '{(INSTALLER / "lib" / "finish.sh").as_posix()}'
keep_install_log
echo "rc=$?"
""", newline="\n")
    got = subprocess.run([SH, str(harness)], text=True, capture_output=True, stdin=subprocess.DEVNULL)
    return got, target / "var" / "log" / "imagesrv-install.log"


def test_the_log_is_copied_into_the_target_and_says_so(tmp_path):
    got, kept = _keep(tmp_path, log="progress: partitioning\ndebootstrap: ok\n")
    assert got.returncode == 0, got.stderr
    assert "rc=0" in got.stdout and "the install log is kept in the installed system: /var/log/imagesrv-install.log" in got.stdout
    assert kept.read_text(encoding="utf-8") == "progress: partitioning\ndebootstrap: ok\n"
    if os.name != "nt":
        assert stat.S_IMODE(kept.stat().st_mode) == 0o600


def test_a_log_that_cannot_be_read_is_said_and_the_install_goes_on(tmp_path):
    got, kept = _keep(tmp_path, log=None)                 # the file the bridge named is not there
    assert "rc=0" in got.stdout                           # never a failure of an install that worked
    assert "the install log could not be copied to" in got.stderr and "lost at the reboot" in got.stderr
    assert not kept.exists()


def test_an_engine_started_by_hand_has_no_log_file_and_says_nothing(tmp_path):
    got, kept = _keep(tmp_path, log="x\n", set_var=False)
    assert got.stdout.strip() == "rc=0" and got.stderr == "" and not kept.exists()


def test_a_dry_run_prints_the_step_and_writes_nothing(tmp_path):
    got, kept = _keep(tmp_path, log="x\n", dry_run=1)
    assert "+ keep-install-log " in got.stdout and "/var/log/imagesrv-install.log" in got.stdout
    assert not kept.exists()


def test_the_engine_keeps_the_log_after_the_clock_check_and_before_the_target_is_released():
    engine = (INSTALLER / "imagesrv-install").read_text(encoding="utf-8")
    assert engine.index("\ncheck_clock") < engine.index("\nkeep_install_log") < engine.index("cleanup_mounts\n")


@LINUX_ONLY
@pytest.mark.skipif(shutil.which("jq") is None, reason="the bridge needs jq")
def test_the_bridge_hands_the_engine_the_path_of_its_log(tmp_path):
    m = _machine(tmp_path)
    seen = tmp_path / "install-log-seen"
    engine = Path(m["engine"])
    engine.write_text(f"""#!/bin/sh
[ "$2" = --dry-run ] && exit 0
printf '%s\\n' "${{INSTALL_LOG:-unset}}" > {seen}
printf 'state=partitioning\\npct=5\\ntitle=partitioning\\n' > "$4"
""")
    engine.chmod(0o755)
    rc, out, err = bridge(m, "apply", FORM)
    assert rc == 0 and "job" in out, err
    for _ in range(100):
        if seen.exists() and seen.read_text():
            break
        time.sleep(0.1)
    assert seen.read_text().strip() == str(m["run"] / "install.log")
