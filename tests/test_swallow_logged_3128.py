"""#3128 (touch map B-HW-06, C-HW-04): two swallowed failures now say so.

B-HW-06: `smart_preflight` did `disk_failures_refresh || :` -- when the answer of the last hello could
not be read, the previous file stays (principle 5, by design), but the log said nothing: "the server
remembers no failed clone" and "the memory could not be read" looked the same. Now the log names it.
The decision is unchanged: the gate goes on with the previous file, the disk is still written.

C-HW-04: `gui_heartbeat` ignored a failed open/futimens. The watcher (guiparent.sh gui_keep) then sees
no beat and falls back to text -- safe, and silent. Now the GUI says so once on stderr.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from native import requires_native
from test_smart import full, HEALTH_OK, preflight

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
GATE = REPO / "agent" / "lib" / "smart" / "smartgate.sh"


def test_a_failed_failures_refresh_is_said_and_the_gate_goes_on(tmp_path):
    written, _run, err = preflight(tmp_path, full(HEALTH_OK), extra="disk_failures_refresh() { return 1; }; ")
    assert written == "sda", err    # unchanged: the previous file stands, the disk is written
    assert "disk_failures_refresh failed" in err, err


def test_a_failed_learned_refresh_after_a_hello_that_did_not_go_through_is_said(tmp_path):
    """The `else` of the gate: the beat did not reach the server, so the boot answer stands -- and if that
    cannot be read either, the log must not look like "nothing rose"."""
    written, _run, err = preflight(tmp_path, full(HEALTH_OK), extra="smart_learned_refresh() { return 1; }; ")
    assert written == "sda", err
    assert "smart_learned_refresh failed" in err, err


def test_a_good_failures_refresh_says_nothing_of_it(tmp_path):
    _written, _run, err = preflight(tmp_path, full(HEALTH_OK), extra="disk_failures_refresh() { return 0; }; ")
    assert "disk_failures_refresh failed" not in err, err


def _heartbeat_source() -> str:
    source = (SRC / "main.c").read_text(encoding="utf-8")
    start = source.index("static void gui_heartbeat(")
    depth, i = 0, source.index("{", start)
    for j in range(i, len(source)):
        depth += (source[j] == "{") - (source[j] == "}")
        if depth == 0:
            return source[start:j + 1]
    raise AssertionError("unclosed function: gui_heartbeat")


DRIVER = r'''
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/stat.h>

%(heartbeat)s

int main(void) {
    gui_heartbeat(); gui_heartbeat(); gui_heartbeat();
    return 0;
}
'''


def _run_heartbeat(tmp_path: Path, beat: Path) -> subprocess.CompletedProcess:
    source = tmp_path / "beat.c"
    source.write_text(DRIVER % {"heartbeat": _heartbeat_source()}, encoding="utf-8")
    binary = tmp_path / "beat-driver"
    build = subprocess.run(
        [shutil.which("cc") or shutil.which("gcc"), "-O2", "-Wall", "-Wextra", "-std=c11", "-D_GNU_SOURCE",
         "-o", str(binary), str(source)],
        capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    import os
    return subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                          env={**os.environ, "IMAGESRV_GUI_BEAT": str(beat)})


@requires_native(("cc", shutil.which("cc") or shutil.which("gcc")), posix=True, why="gui_heartbeat is built and run on Linux only")
def test_an_unwritable_heartbeat_is_said_once(tmp_path):
    done = _run_heartbeat(tmp_path, tmp_path / "no-such-dir" / "beat")
    assert done.returncode == 0, done.stderr
    lines = [ln for ln in done.stderr.splitlines() if "heartbeat" in ln]
    assert len(lines) == 1, done.stderr    # three beats, one line
    assert "no-such-dir" in lines[0], lines


@requires_native(("cc", shutil.which("cc") or shutil.which("gcc")), posix=True, why="gui_heartbeat is built and run on Linux only")
def test_a_written_heartbeat_says_nothing(tmp_path):
    beat = tmp_path / "beat"
    done = _run_heartbeat(tmp_path, beat)
    assert done.returncode == 0 and done.stderr == "", done.stderr
    assert beat.exists()
