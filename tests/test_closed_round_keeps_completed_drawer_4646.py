"""#4646 -- the server closes the round after a drawer that was pulled, came back and completed; the agent does not wipe it.

Metal 02/12 (d25-return, cloner 1, one drawer): the drawer completed partition 3 over HTTP after its pull ("a pulled drawer is
back and completed"), the server then failed the round ("no live machine with a disk left"), and the agent -- told the round was
closed -- failed every live drawer and wiped the GPT of the disk that had just completed (`wiped primary and backup GPT after
restore failure`). A failure of the ROUND is not the failure of a drawer that completed what it was sent.

The real `chunk_partition_drawers`, `drawer_back`, `drawer_hold`, `_fail_alive` and `wipe_written_gpt` run here against the harness
of test_chunkrecv_2533.py (`chunkcast`, the server and sysfs are fakes; `sgdisk` only traces what it would wipe).

**Negative control:** reverting `verdict.sh`, `failmark.sh` and `progress.sh` to the base fails the first test (the wipe of the
completed drawer is traced); the guard -- drawers that did NOT complete anything are wiped on the same close, as they were --
passes in both states.
"""

from __future__ import annotations

from native import requires_native
from test_agent import BASH
from test_chunk_drawer_hold_3140 import LAST_PULLED
from test_chunkrecv_2533 import RECEIVE1, _run

pytestmark = requires_native(("bash", BASH), "jq", why="התשובות של השרת נקראות ב-jq, כמו בסוכן")

CLOSED = {"ok": True, "action": "closed"}
WAIT = {"ok": True, "action": "wait"}
WIPE = "sgdisk --zap-all /dev/"


def _wiped(trace: list[str]) -> list[str]:
    return [t.rsplit("/", 1)[-1] for t in trace if t.startswith(WIPE)]


def test_a_drawer_back_and_completed_is_not_wiped_when_the_server_closes_the_round(tmp_path):
    # the answers, in the order of the machine's questions: listening, `ended` inside the hold, `ended` after it -- closed
    got = _run(tmp_path, [RECEIVE1, WAIT, CLOSED], env=f"{LAST_PULLED} RECV_BACK_LATE=4:sdc DRAWER_HOLD_S=60")
    trace, log = got["trace"], got["log"]
    assert "a pulled drawer is back and completed" in log and "DONE sdc" in trace, got      # it did complete partition 3
    assert any(t.startswith("FAIL sdc") for t in trace), trace                              # the round failed for it, by the server's word
    assert "sdc" not in _wiped(trace), trace                                                # ... and its table was not touched
    assert "GPT NOT wiped after" in log and "server closed the round" in log, log           # and it is said, by name


def test_drawers_that_completed_nothing_are_wiped_on_the_same_close_as_they_were(tmp_path):
    """The guard: no pull, no completion -- the round closes under two drawers that wrote part of a partition."""
    got = _run(tmp_path, [RECEIVE1, CLOSED])
    # #4968: the whole trace and log, not pytest's repr of `got` -- that cut off the only failure seen (queue, 09/12, sda not
    # wiped) before the line that would say why, and its tmp_path was gone with the run
    assert sorted(_wiped(got["trace"])) == ["sda", "sdb"], "\n".join(got["trace"]) + "\n--- agent.log\n" + got["log"]
