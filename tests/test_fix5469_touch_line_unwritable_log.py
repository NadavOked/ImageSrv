"""#5469 -- `_touch_line` (agent/lib/core/touch.sh): a log that cannot be opened is quiet, as the header of the file says ("the line goes to the agent log only").

`echo ... >> "$LOG" 2>/dev/null` reports a failed open on stderr, because the shell opens the files in order and the `2>/dev/null` is not yet in force when `>>` fails.
Every measured thing then wrote a line of shell error to the console. Here the real functions run in bash with a log path that cannot be opened.

Negative control: on the code before the fix the stderr rows are not empty (the rows of a log that opens are the same on both).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _run(tmp_path: Path, log_path: str, body: str) -> subprocess.CompletedProcess[str]:
    root = tmp_path / "root"
    (root / "proc").mkdir(parents=True)
    (root / "proc" / "uptime").write_text("100.00 0\n", encoding="utf-8", newline="\n")
    script = f"SYSROOT={posix(root)!r}; LOG_FILE={log_path!r}; . {posix(AGENT)}/lib/core/touch.sh; {body}; echo \"|rc=$?\""
    return subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)


BODIES = [
    pytest.param("_touch_line 'B-X-1: rc=0 ms=5'", id="the-line"),
    pytest.param("touch_run B-X-1 true", id="touch_run"),
    pytest.param("touch_begin; touch_end B-X-1 0 note", id="begin-end"),
    pytest.param("touch_lap_reset; touch_lap_begin; touch_lap_end 0; touch_lap_say B-LAP-1", id="lap"),
]


@pytest.mark.parametrize("body", BODIES)
@pytest.mark.parametrize("where", ["missing-directory", "a-directory"])
def test_a_log_that_cannot_be_opened_says_nothing_on_stderr(tmp_path, body, where):
    path = f"{posix(tmp_path)}/nowhere/agent.log" if where == "missing-directory" else posix(tmp_path)
    done = _run(tmp_path, path, body)
    assert done.stderr == ""


@pytest.mark.parametrize("body", ["touch_run B-X-1 true", "touch_begin; touch_end B-X-1 0 note"])
def test_the_measuring_calls_of_a_flow_still_succeed_when_the_log_cannot_be_opened(tmp_path, body):
    done = _run(tmp_path, f"{posix(tmp_path)}/nowhere/agent.log", body)
    assert done.stdout.endswith("|rc=0\n") and done.stderr == ""


def test_a_command_measured_with_an_unwritable_log_still_returns_its_rc_and_output(tmp_path):
    done = _run(tmp_path, f"{posix(tmp_path)}/nowhere/agent.log", "touch_run B-X-1 sh -c 'echo out; exit 5'")
    assert done.stdout == "out\n|rc=5\n" and done.stderr == ""


def test_a_log_that_opens_still_gets_the_line(tmp_path):
    log = tmp_path / "agent.log"
    done = _run(tmp_path, posix(log), "touch_run B-X-1 true")
    assert done.stderr == "" and done.stdout.endswith("|rc=0\n")
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1 and lines[0].endswith("touch B-X-1: rc=0 ms=0") and lines[0].startswith("[")
