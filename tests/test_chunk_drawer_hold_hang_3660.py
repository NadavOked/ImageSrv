"""#3660 (F6 of #4641) -- the wait for a drawer's completion in the background has a clock: no progress for WAIT_DRAWER_S.

`_dh_finish` (drawerhold.sh) waited for the completion's pid with `kill -0` and nothing else, and fed the watchdog itself:
a completion whose `chunkcast apply` never returned held the machine in the round for ever -- past the server's window for
`ended`. Now the drain ceiling of the drawer (WAIT_DRAWER_S, the brain's K-WAIT value) without progress stops it, fails the
drawer by name, and the machine leaves the round as it does for a drawer that did not come back.

The real `drawer_hold`, `drawer_back` and `drawer_catchup_stop` run against the harness of test_chunkrecv_2533.py. Faked, as
there: `chunkcast`, the server, sysfs. The extra fake is the hang: `chunkcast apply` reads its input and never returns.
The seconds are margins only (#2118).

**Negative control:** reverting `drawerhold.sh` to the base leaves the machine in the hold until the harness's own timeout
(`rc` never arrives): the behavioural test fails.
"""

from __future__ import annotations

from native import requires_native
from test_agent import BASH, posix
from test_chunk_drawer_hold_3140 import LAST_PULLED
from test_chunkrecv_2533 import DONE, RECEIVE1, _run

pytestmark = requires_native(("bash", BASH), "jq", why="התשובות של השרת נקראות ב-jq, כמו בסוכן")

HANG = r'''
eval "_orig_$(declare -f chunkcast)"
chunkcast() {
    if [ "$1" = apply ]; then
        cat > "$RUN_DIR/apply.stdin"; trace "chunkcast apply $* [HANGS]"
        [ -z "${APPLY_MOVES:-}" ] || { for _i in 1 2 3 4 5 6; do command sleep 1; echo "$_i" > "$RUN_DIR/targets/sdc/counter.index"; done; _orig_chunkcast "$@"; return; }
        command sleep 600
        return 0
    fi
    _orig_chunkcast "$@"
}
'''
BASE = f"{LAST_PULLED} RECV_BACK_LATE=2:sdc DRAWER_HOLD_S=60 TEST_DRAWER_S=3"


def _extra(tmp_path, env: str) -> str:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "extra.sh").write_text(HANG, encoding="utf-8", newline="\n")
    return f"{env} HARNESS_EXTRA={posix(tmp_path / 'extra.sh')!r}"


def test_a_completion_that_never_returns_is_stopped_at_the_ceiling_and_the_drawer_fails_by_name(tmp_path):
    got = _run(tmp_path, [RECEIVE1, DONE], env=_extra(tmp_path, BASE))
    trace, log = got["trace"], got["log"]
    assert trace[-1] == "rc=1" and "PART-RETURNED rc=1" in trace, got              # the machine left; it did not hang
    assert any("[HANGS]" in t and "/dev/sdc3" in t for t in trace), trace
    assert "made no progress in" in log and "s -- stopped, and the drawer fails by name (#3660)" in log, log
    assert "its GPT was wiped (cancel)" in log, log                                  # the completion was stopped, not left running
    assert (tmp_path / "targets" / "sdc" / "back_failed").exists()                  # once: not tried again
    assert (tmp_path / "targets" / "sdc" / "state").read_text().strip() == "failed"
    assert not any(t.startswith("DONE sdc") for t in trace), trace
