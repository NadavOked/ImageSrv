"""#5578: `_chunk_why` and `_chunk_verdicts` of the chunk receiver are in `agent/lib/restore/chunkverdicts.sh`.

`chunkrecv.sh` was at 279 lines, one under the warning line (280, `tests/sizelimit.py`, #483): the public gate failed on it once
already (#5523, `assert 280 < 280`), and the next PR to touch the file would fail it again. The split is the pattern of #5129 and
#5523 and changes NOTHING a drawer sees, so the room runs the function itself (the real `chunkverdicts.sh`, the stubs of a pass)
and pins what it does: a target chunkcast failed fails by name, with the operator's sentence for its reason, and a beep; one that
is ok, or that has no line in the state file, is left alone.

Negative control: `agent/lib/restore/chunkrecv.sh` and `agent/imagesrv-agent` back to the base, and `chunkverdicts.sh` (a new file:
removed) -- `chunkrecv.sh` is 279 lines again, and nothing sources the new file.
"""

import re
import subprocess
from pathlib import Path

from native import requires_native
from sizelimit import WARN_LINES, count_lines

ROOT = Path(__file__).resolve().parents[1]
RESTORE = ROOT / "agent/lib/restore"
FLOOR = 260   # the issue's own number: below it, the next PR has room

SCRIPT = r'''
. agent/lib/restore/chunkverdicts.sh
_chunk_live() { echo "diskA diskB diskC "; }
partition_node() { echo "$1-p$2"; }
_chunk_line() { case "$1" in
    diskA-p3) echo "diskA-p3 failed 5 - write error at chunk 3: Input/output error" ;;
    diskB-p3) echo "diskB-p3 ok 9 0-8" ;;
    *) return 1 ;; esac; }
log() { echo "log $*"; }
event_beep() { echo "beep $*"; }
fail_written_target() { echo "failed $1|$2"; }
_chunk_verdicts 3 diskA diskB diskC
'''


def test_chunkrecv_is_below_the_floor_of_the_issue():
    assert count_lines(RESTORE / "chunkrecv.sh") < FLOOR


def test_the_new_file_is_small_and_the_agent_loads_it_before_the_receiver():
    assert count_lines(RESTORE / "chunkverdicts.sh") < WARN_LINES
    agent = (ROOT / "agent/imagesrv-agent").read_text(encoding="utf-8")
    sourced = re.findall(r'\. "\$LIB_DIR/(chunk\w+)\.sh"', agent)
    assert "chunkverdicts" in sourced and sourced.index("chunkverdicts") < sourced.index("chunkrecv"), sourced


@requires_native("sh")
def test_a_target_chunkcast_failed_fails_by_name_with_the_sentence_and_a_beep():
    result = subprocess.run(["sh", "-c", SCRIPT], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, cwd=ROOT)
    out = result.stdout.splitlines()
    assert result.returncode == 0, result.stderr
    assert "failed diskA|מחיצה 3: שגיאת כתיבה לדיסק (write_error)" in out, out
    assert "beep failure" in out, out
    assert [line for line in out if line.startswith("failed ")] == ["failed diskA|מחיצה 3: שגיאת כתיבה לדיסק (write_error)"], out
