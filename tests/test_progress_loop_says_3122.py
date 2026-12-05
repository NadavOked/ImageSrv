"""#3122 (B-NET-11): a server that stops taking the progress reports is said once, and once when it is back.

The loop itself never stops on a failed report (a report is repeated in two seconds); what was
missing is any trace. The real `progress_loop` runs here with a scripted `progress_send`.
"""

from __future__ import annotations

import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest
from agentlib import agent_sources

AGENT = Path(__file__).resolve().parent.parent / "agent"
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="bash לא זמין")


def run_loop(tmp_path: Path, rcs: list[int]) -> list[str]:
    """Runs progress_loop over the scripted exit codes; returns the lines `log` wrote."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    script = textwrap.dedent(f"""
        RUN_DIR={run_dir.as_posix()!r}
        . {AGENT.as_posix()}/lib/core/jsonq.sh
        {agent_sources('sysinfo', 'progress', 'failmark', 'reportseq')}
        log() {{ printf '%s\n' "$*"; }}
        RCS="{' '.join(str(r) for r in rcs)}"
        progress_send() {{ set -- $RCS; [ "$#" -gt 0 ] || return 0; _r=$1; shift; RCS="$*"; return "$_r"; }}
        cancel_from_reply() {{ :; }}
        sleep() {{ [ -n "$RCS" ] || exit 0; }}
        progress_loop S MAC http://x
    """)
    out = subprocess.run([BASH, "-c", script], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, check=False)
    assert out.returncode == 0, out.stderr
    return [ln for ln in out.stdout.splitlines() if "progress:" in ln]


def test_failures_are_said_once_not_per_beat(tmp_path: Path) -> None:
    lines = run_loop(tmp_path, [0, 7, 7, 7, 7])
    assert len(lines) == 1, lines
    assert "WARNING" in lines[0] and "rc=7" in lines[0]


def test_the_return_is_said_with_the_count(tmp_path: Path) -> None:
    lines = run_loop(tmp_path, [0, 7, 7, 0, 0])
    assert len(lines) == 2, lines
    assert "WARNING" in lines[0]
    assert "again (2 missed)" in lines[1]


def test_a_healthy_server_says_nothing(tmp_path: Path) -> None:
    assert run_loop(tmp_path, [0, 0, 0]) == []


def test_a_second_outage_is_said_again(tmp_path: Path) -> None:
    lines = run_loop(tmp_path, [7, 0, 7, 0])
    assert len(lines) == 4, lines
