"""#4521 -- a receiver that never says "listening" leaves evidence of what it was doing.

Public gate 27/11 (#4235): `chunkcast recv` wrote its knobs line and then nothing for 30 s, the agent logged
"never said it listens ... not reported", failed the partition, and nobody could tell whether the process was dead,
blocked or slow. ``chunk_silent_evidence`` (``agent/lib/restore/chunkloss.sh``, called from ``chunkrecv.sh``) appends
to that line: how long it waited, whether the pid is there (kill -0), its state and what it waits on, and what is in
``recv.out``. A thing it could not read says "not read", never an empty field.

**Negative control:** ``chunkrecv.sh`` and ``chunkloss.sh`` back at the base: no evidence on the line, no function.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from test_agent import AGENT, BASH, posix
from test_chunkrecv_2533 import DONE, RECEIVE1, _run

REPO = AGENT.parent
pytestmark = pytest.mark.skipif(not BASH, reason="needs bash")


def _evidence(tmp_path, body: str) -> str:
    script = (f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/restore/chunkloss.sh; cd {posix(tmp_path)!r}; ' + body)
    got = subprocess.run([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + script], capture_output=True, text=True, encoding="utf-8",
                         cwd=str(REPO), stdin=subprocess.DEVNULL, timeout=60)
    assert got.returncode == 0, got.stderr
    return got.stdout


def test_a_receiver_still_alive_is_said_alive_with_what_it_printed(tmp_path):
    out = _evidence(tmp_path, 'printf "chunkcast: recv: knobs a=1\\r\\nline two\\n" > recv.out; command sleep 30 & pid=$!; '
                              'chunk_silent_evidence "$pid" 300 recv.out; kill "$pid"')
    assert out.startswith("; after 30s: pid "), out
    assert " alive (kill -0 rc=0)" in out, out
    assert out.endswith("recv.out: chunkcast: recv: knobs a=1  line two "), repr(out)
    if sys.platform.startswith("linux"):
        assert "state=S threads=1" in out, out                  # asleep in sleep(1): the kernel's word is read


def test_a_receiver_that_is_gone_and_said_nothing_says_so(tmp_path):
    out = _evidence(tmp_path, ': > recv.out; command sleep 0 & pid=$!; wait "$pid"; chunk_silent_evidence "$pid" 12 recv.out')
    assert "after 1s" in out and " gone (kill -0 rc=1)" in out, out
    assert out.endswith("recv.out: empty"), out                  # empty is a finding, not a blank


def test_what_could_not_be_read_says_not_read(tmp_path):
    out = _evidence(tmp_path, 'chunk_silent_evidence 999999 x no-such-file')
    assert "after ?s" in out and "gone" in out and "recv.out: not read" in out, out
    assert "state=" not in out and "threads" not in out, out      # no /proc entry: "not read", not a made-up number


def test_a_long_output_is_cut_not_dumped(tmp_path):
    out = _evidence(tmp_path, 'i=0; while [ $i -lt 200 ]; do echo "line number $i of a very noisy receiver"; i=$((i+1)); done > recv.out; '
                              'chunk_silent_evidence 999999 10 recv.out')
    assert len(out.split("recv.out: ")[1]) <= 400, len(out)


def test_the_agents_own_failure_line_carries_it(tmp_path):
    """The partition's real path: the harness's chunkcast recv ends at once and says nothing (RECV_MUTE)."""
    got = _run(tmp_path, [RECEIVE1, DONE], env="RECV_MUTE=1")
    line = next(ln for ln in got["log"].splitlines() if "never said it listens" in ln)
    assert "(pass 1) -- not reported; after " in line, line
    assert "gone (kill -0 rc=1)" in line and line.endswith("recv.out: empty"), line
    assert got["bodies"] == [] and got["trace"][-1] == "rc=1"     # and the verdict is what it was: failed, not reported
