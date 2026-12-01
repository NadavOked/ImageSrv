"""#3122 (B-DSK-34) -- a console partition table that could not be built is said, not swallowed.

capture.sh ran `cd_init ... 2>/dev/null || :` twice (before and after the shrink). A failing
`cd_init` left no trace anywhere. The capture must go on (detail never costs the capture
its bytes -- principle of capturedetail.sh), but the agent log now says it, with the rc.

Negative control: capture.sh and capturedetail.sh back to main -- `cd_init_said` is gone and
the capture flow still calls the swallowing form; the tests fail on the missing log line.
"""

from __future__ import annotations

from pathlib import Path

from agentlib import flat_lib
from native import requires_native
from test_agent import BASH, posix, sh

pytestmark = requires_native(("bash", BASH))

LIB = flat_lib()


def said(tmp_path: Path, cd_init_body: str) -> tuple[str, str]:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    out = sh(
        f"export RUN_DIR={posix(run)!r} IMAGESRV_TEST=1; . {posix(LIB)}/common.sh; . {posix(LIB)}/capturedetail.sh; "
        f"cd_init() {{ {cd_init_body}; }}; cd_init_said sda /nope 512; echo rc=$?")
    log = run / "agent.log"
    return out, log.read_text(encoding="utf-8") if log.exists() else ""


def test_a_failing_cd_init_is_said_with_its_rc_and_the_capture_goes_on(tmp_path):
    out, log = said(tmp_path, "echo boom >&2; return 7")
    assert "rc=0" in out, out
    assert "cd_init failed (rc=7)" in log and "boom" in log, log


def test_a_working_cd_init_says_nothing(tmp_path):
    out, log = said(tmp_path, "return 0")
    assert "rc=0" in out and "cd_init failed" not in log, (out, log)


def test_the_capture_flow_no_longer_swallows_it():
    capture = (LIB / "capture.sh").read_text(encoding="utf-8")
    assert "cd_init " not in capture.replace("cd_init_said", "") and capture.count("cd_init_said") == 2
