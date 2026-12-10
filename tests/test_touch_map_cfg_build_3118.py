"""#3118 -- `tools/build_initramfs.sh` (touch map C-CFG-06): the module lists are counted, and an empty NIC list stops the build.

`modules.nic` was built with `find ... 2>/dev/null`: a tree the build could not read gave an empty list, and `agent/init`
loads EVERY module when the split lists are empty (#1702) -- a wrong, slow boot with no trace in the build. The real
`check_module_lists` is cut out of the script and run on a directory of lists.

**Negative control:** `tools/build_initramfs.sh` back to the base -- the function does not exist, every test fails on the
extraction (and the empty-NIC build is no longer stopped).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="bash is required")


def _function() -> str:
    text = (ROOT / "tools" / "build_initramfs.sh").read_text(encoding="utf-8")
    return "check_module_lists() {" + text.split("\ncheck_module_lists() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


def _run(tmp_path: Path, nic: str | None, phy: str = "r8169\n", every: str = "ext4\nr8169\ne1000e\n"):
    lists = tmp_path / "imagesrv"
    lists.mkdir()
    (lists / "modules").write_text(every, newline="\n")
    (lists / "modules.phy").write_text(phy, newline="\n")
    if nic is not None:
        (lists / "modules.nic").write_text(nic, newline="\n")
    script = tmp_path / "s.sh"
    script.write_text("set -euo pipefail\n" + _function() + f'check_module_lists "{lists.as_posix()}"\necho after\n', newline="\n")
    return subprocess.run([BASH, str(script)], text=True, capture_output=True, stdin=subprocess.DEVNULL)


def test_the_counts_of_the_three_lists_are_said(tmp_path):
    got = _run(tmp_path, nic="e1000e\niwlwifi\n")
    assert got.returncode == 0, got.stderr
    assert "build_initramfs: modules: 3 listed, 2 NIC, 1 PHY\n" in got.stdout and got.stdout.endswith("after\n")


def test_an_empty_nic_list_stops_the_build_and_says_why(tmp_path):
    got = _run(tmp_path, nic="")
    assert got.returncode == 1 and "after" not in got.stdout
    assert "no NIC driver under kernel/drivers/net" in got.stderr, got.stderr


def test_a_list_that_cannot_be_counted_stops_the_build_instead_of_counting_zero(tmp_path):
    got = _run(tmp_path, nic=None)                       # modules.nic was never written
    assert got.returncode == 1 and "cannot count the module lists" in got.stderr, got.stderr
