"""#5120: the unix socket of the stand-in monitor does not depend on how deep the queue's basetemp is.

`test_stick_install_test_cov.py` binds a real unix socket (what the QEMU monitor gives). A unix socket path is capped at
108 bytes, and the queue's basetemp (`/work/q2/tmp/<id>/bt/popen-gwN/<test>/`) is deeper than that by itself: seven
tests died on tr2 with `OSError: AF_UNIX path too long`, a failure that never shows on a short local path.

The test runs those seven tests in a pytest of their own, under a basetemp and a TMPDIR deeper than the cap, and wants
them passed -- not skipped, not merely "no failure". With the socket back under `tmp_path` they fail on the bind.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SUN_PATH_MAX = 108          # the bytes `sun_path` holds on Linux, including the NUL

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="unix sockets")


def test_the_unix_socket_tests_pass_under_a_basetemp_deeper_than_a_socket_path_allows(tmp_path):
    deep = tmp_path / ("a" * 40) / ("b" * 40) / ("c" * 40)
    deep.mkdir(parents=True)
    basetemp = deep / "bt"
    # the premise, said and not assumed: with this basetemp a socket under tmp_path really is too long
    longest = basetemp / "popen-gw0" / "test_monitor_cmd_sends_one_lin0" / "m.sock"
    assert len(str(longest).encode()) >= SUN_PATH_MAX, longest

    log = tmp_path / "inner.log"
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env.update(TMPDIR=str(deep), PYTHONIOENCODING="utf-8")
    with log.open("wb") as fh:
        rc = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", f"--basetemp={basetemp}",
             "tests/test_stick_install_test_cov.py", "-k", "monitor_cmd or wait_bright or shot_"],
            cwd=str(REPO), env=env, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=240, check=False,
        ).returncode
    out = log.read_text(encoding="utf-8", errors="replace")
    assert rc == 0, out[-3000:]
    assert re.search(r"\b7 passed\b", out) and "skipped" not in out and "failed" not in out, out[-3000:]
