"""#5548: `localclone-fixture.sh files` waits out a device that udev still holds, and still says a real failure.

On the public runner the read-back of the copy (`test_inline_readback_2023`, `test_local_clone_engine`) failed with
`<idx> mount-failed` and `ntfs-3g-mount: mount failed: Device or resource busy`: the copy had just closed the disk, udev's
probe still had it open, and ntfs-3g opens its device exclusively. The fixture mounted once and gave up.

The fixture runs here with stubs for `mount`, `umount`, `udevadm` and `sleep` on PATH (no root, no loop device), so what
is judged is the loop: busy then fine = the files are listed and nothing says `mount-failed`; busy for good = bounded
retries, then `mount-failed` and the mount's own words; any other error = said at the first try.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURE = Path(__file__).resolve().parent / "localclone-fixture.sh"
pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX sh and its stubs on PATH")

MOUNT_STUB = r'''#!/bin/sh
# $COUNT_FILE: one line per call. The first $FAIL_FIRST calls fail with $FAIL_TEXT, the next ones succeed
# and put one file into the mount point (the last argument).
echo x >> "$COUNT_FILE"
n=$(wc -l < "$COUNT_FILE")
if [ "$n" -le "${FAIL_FIRST:-0}" ]; then echo "$FAIL_TEXT" >&2; exit 32; fi
for last; do :; done
mkdir -p "$last/data" && echo hello > "$last/data/hello.txt"
'''


def _run(tmp_path: Path, *, fail_first: int, text: str = "ntfs-3g-mount: mount failed: Device or resource busy"):
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, body in (("mount", MOUNT_STUB), ("umount", "#!/bin/sh\nexit 0\n"), ("udevadm", "#!/bin/sh\nexit 0\n"),
                       ("sleep", "#!/bin/sh\nexit 0\n")):
        (stubs / name).write_text(body, encoding="utf-8", newline="\n")
        (stubs / name).chmod(0o755)
    count = tmp_path / "count"
    count.write_text("", encoding="utf-8")
    env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "COUNT_FILE": str(count),
           "FAIL_FIRST": str(fail_first), "FAIL_TEXT": text}
    done = subprocess.run([shutil.which("sh") or "sh", str(FIXTURE), "files", "/dev/loop99", str(tmp_path / "fx"), "3:ntfs-3g"],
                          capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=60, check=False)
    return done, len(count.read_text(encoding="utf-8").splitlines())


def test_a_device_that_is_busy_for_a_moment_is_mounted_and_its_files_listed(tmp_path):
    done, calls = _run(tmp_path, fail_first=3)
    assert done.returncode == 0, done.stderr
    assert "mount-failed" not in done.stdout + done.stderr
    assert calls == 4
    assert done.stdout.split()[0] == "3" and done.stdout.split()[2] == "data/hello.txt", done.stdout


def test_a_device_that_stays_busy_is_said_after_a_bounded_number_of_tries(tmp_path):
    done, calls = _run(tmp_path, fail_first=10_000)
    assert done.stdout.splitlines() == ["3 mount-failed"], done.stdout
    assert calls == 25
    assert "Device or resource busy" in done.stderr and "after 25 tries" in done.stderr, done.stderr


def test_an_error_that_is_not_busy_is_said_at_the_first_try(tmp_path):
    done, calls = _run(tmp_path, fail_first=10_000, text="mount: wrong fs type, bad option, bad superblock")
    assert done.stdout.splitlines() == ["3 mount-failed"], done.stdout
    assert calls == 1
    assert "wrong fs type" in done.stderr, done.stderr
