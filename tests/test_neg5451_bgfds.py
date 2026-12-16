"""#5451 (child of #5173) -- bgfds.sh: `bg_detach_fds`, the one place a background job lets go of the descriptors it inherited.

Every OPEN descriptor from 3 to 31 must be pointed at /dev/null (not closed); descriptors that are not open stay not open; 0, 1 and 2 and everything above 31 are not touched.
Run in a script whose descriptors are known: some opened on temp files before the call, the rest closed. After the call each one is read from `/proc/self/fd` and from
what a write to it does. Linux only (`/proc`); the real target is busybox ash; here it runs in bash (dash cannot name fd >= 10 and ends the shell, which is why the file says "ash (measured)").
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), posix=True)

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _run(tmp_path: Path, shell: str, opened: list[int], extra: str = "") -> dict[str, str]:
    """-> {"links": "fd=target,...", "ret": rc, "n": the loop variable, "files": what each file holds after writes through every opened fd}"""
    opens = " ".join(f"exec {n}>{posix(tmp_path)}/f{n};" for n in opened)
    script = (f"{opens} . {posix(AGENT)}/lib/core/bgfds.sh; bg_detach_fds; echo \"ret=$?\"; echo \"n=$_bg_n\"; "
              "for fd in $(ls /proc/self/fd); do t=$(readlink /proc/self/fd/$fd 2>/dev/null); echo \"fd$fd=$t\"; done; " + extra)
    proc = subprocess.run([shell, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out = dict(ln.split("=", 1) for ln in proc.stdout.splitlines() if "=" in ln)
    return out


@pytest.mark.parametrize("opened", [[3], [5, 9], [3, 4, 5, 6, 7, 8, 9]])
def test_the_open_descriptors_become_dev_null_and_the_closed_ones_stay_closed(tmp_path, opened):
    out = _run(tmp_path, BASH, opened)
    assert out["ret"] == "0"
    for n in range(3, 10):
        assert out.get(f"fd{n}", "") == ("/dev/null" if n in opened else ""), f"fd {n}"


def test_high_descriptors_up_to_31_are_covered_and_the_files_behind_them_are_released(tmp_path):
    opened = [10, 11, 20, 31]
    out = _run(tmp_path, BASH, opened, extra="")
    for n in opened:
        assert out[f"fd{n}"] == "/dev/null"


def test_a_write_through_a_released_descriptor_no_longer_reaches_the_file(tmp_path):
    script = (f"exec 7>{posix(tmp_path)}/f7 12>{posix(tmp_path)}/f12; . {posix(AGENT)}/lib/core/bgfds.sh; bg_detach_fds; "
              "echo to7 >&7 && echo w7; echo to12 >&12 && echo w12")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout == "w7\nw12\n", "a released descriptor takes a write and drops it (/dev/null opened for writing, not for reading, not closed)"
    assert (tmp_path / "f7").read_text(encoding="utf-8") == "" and (tmp_path / "f12").read_text(encoding="utf-8") == ""


def test_a_write_before_the_call_is_kept(tmp_path):
    script = (f"exec 7>{posix(tmp_path)}/f7; echo before >&7; . {posix(AGENT)}/lib/core/bgfds.sh; bg_detach_fds; echo after >&7")
    subprocess.run([BASH, "-c", script], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert (tmp_path / "f7").read_text(encoding="utf-8") == "before\n"


def test_descriptors_0_1_2_are_not_touched(tmp_path):
    script = (f". {posix(AGENT)}/lib/core/bgfds.sh; bg_detach_fds; echo out; echo err >&2")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert (proc.stdout, proc.stderr) == ("out\n", "err\n")


def test_stdin_is_not_touched(tmp_path):
    (tmp_path / "in").write_text("line\n", encoding="utf-8")
    script = f". {posix(AGENT)}/lib/core/bgfds.sh; bg_detach_fds; cat"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=(tmp_path / "in").open("rb"), timeout=60, check=False)
    assert proc.stdout == "line\n"


def test_a_descriptor_above_31_is_left_alone(tmp_path):
    out = _run(tmp_path, BASH, [32])
    assert out["fd32"] != "/dev/null" and out["fd32"].endswith("/f32")


def test_the_loop_ends_at_2_and_the_function_returns_0(tmp_path):
    out = _run(tmp_path, BASH, [])
    assert (out["ret"], out["n"]) == ("0", "2")


def test_a_capture_is_not_held_open_by_a_job_that_let_go_first(tmp_path):
    # the point of the file: `$( )` returns when the last writer is gone. fd 10 stands for the parked copy of the capture's pipe that ash leaves in the job
    import time
    script = (f". {posix(AGENT)}/lib/core/bgfds.sh; {{ x=$( exec 10>&1; ( {{ [ -z \"$LETGO\" ] || bg_detach_fds; }}; sleep 4 ) >/dev/null 2>&1 </dev/null & echo captured ); }}; echo \"[$x]\"")
    seen = {}
    for letgo in ("1", ""):
        t0 = time.monotonic()
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False,
                              env={"PATH": "/usr/bin:/bin", "LETGO": letgo})
        seen[letgo] = (proc.stdout, time.monotonic() - t0)
    assert seen["1"][0] == "[captured]\n" and seen["1"][1] < 3, "the capture waited for a job that had let go"
    assert seen[""][1] >= 3, "control: a job that did NOT let go holds the capture open (the test would prove nothing otherwise)"
