"""#4651 -- a drawer pulled AGAIN while it completes gets a new window, up to three returns in a round.

Metal 02/12 (#2528, cloner 1): the drawer was pulled at 17:06:42 and came back at 17:08:33, inside the 180 s of
`drawerhold.sh`. Its completion over HTTP began at 17:08:37, and the operator pulled it again at 17:10:28, 2590 of 7548
chunks in. The agent failed the round three seconds later ("no drawer completed") without the window of 180 s a pull is
given: the completion's failure was a `back_failed` -- "once: not tried again" -- and `drawer_hold` returned on the first
completion that did not end whole. Owner, 03/12: every pull gets a window of its own, up to three returns in a round;
after that the drawer fails openly, with the rule in its reason.

The real `chunk_partition_drawers`, `drawer_hold`, `drawer_back` run here against the harness of test_chunkrecv_2533.py.
Faked, as there: `chunkcast`, the server, sysfs and dmesg. The extra fake is the second pull itself: the completion's
`chunkcast apply` marks its drawer the way `drawer_dead_mark` (verdict.sh) does -- `dead`, `pulled`, failed -- takes the
node out of sysfs and fails, and the disk is pushed back later under the next name.

What is asserted is what the operator and the server see: the machine stays, the drawer is found again and signed done
-- and the fourth pull fails it by name. The seconds are only margins (#2118).

**Negative control:** reverting `drawerback.sh` and `drawerhold.sh` to the base fails the behavioural tests here (the
machine leaves at the second pull: rc=1, "no drawer completed").
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_agent import BASH, posix
from test_chunk_drawer_hold_3140 import GONE, LAST_PULLED
from test_chunkrecv_2533 import DONE, RECEIVE1, _run

pytestmark = requires_native(("bash", BASH), "jq", why="התשובות של השרת נקראות ב-jq, כמו בסוכן")

#: the completion's apply is pulled again at its first PULLS runs; the disk returns RETURN_S seconds later under the next name
EXTRA = r'''
eval "_orig_$(declare -f chunkcast)"
chunkcast() {
    if [ "$1" = apply ]; then
        _pn=$(cat "$RUN_DIR/pulls.done" 2>/dev/null || echo 0)
        if [ "$_pn" -lt "${PULLS:-0}" ]; then
            _node=$(echo "$*" | tr ' ' '\n' | sed -n 's|^/dev/\(sd[a-z]*\)3$|\1|p' | head -n 1); [ -n "$_node" ] || return 2
            cat > "$RUN_DIR/apply.stdin"; echo $((_pn + 1)) > "$RUN_DIR/pulls.done"; date +%s > "$RUN_DIR/pulled_at"
            trace "chunkcast apply $* [PULLED AGAIN]"
            # what drawer_dead_mark does for a drawer the kernel lost, and the node going from sysfs
            echo "הכונן נעלם מהמערכת (נשלף או נותק)" > "$RUN_DIR/targets/$_node/dead"; : > "$RUN_DIR/targets/$_node/pulled"
            rm -rf "$SYSROOT/sys/block/$_node"; fail_written_target "$_node" "מחיצה 3: הכונן נעלם מהמערכת (נשלף או נותק)"
            _next=$(echo "sdd sde sdf sdg" | cut -d' ' -f$((_pn + 1)))
            [ -n "${RETURN_S:-}" ] && ( command sleep "$RETURN_S"; _back "$_node" "$_next" SER-sda ) > /dev/null 2>&1 &
            return 5
        fi
    fi
    _orig_chunkcast "$@"
}
'''
BASE = f"{LAST_PULLED} RECV_BACK_LATE=2:sdc DRAWER_HOLD_S=12"


def _extra(tmp_path, env: str) -> str:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "extra.sh").write_text(EXTRA, encoding="utf-8", newline="\n")
    return f"{env} HARNESS_EXTRA={posix(tmp_path / 'extra.sh')!r}"


def _applies(trace):
    return [t for t in trace if t.startswith("chunkcast apply")]


def test_a_second_pull_during_the_completion_gets_a_new_window_and_the_drawer_is_done(tmp_path):
    """The Issue. The first return completes; the drawer is pulled again inside the completion and comes back; the machine
    was waiting all along, finds it under the new name, completes the rest, and signs it done."""
    got = _run(tmp_path, [RECEIVE1, DONE], env=_extra(tmp_path, f"{BASE} PULLS=1 RETURN_S=3"))
    trace, log = got["trace"], got["log"]
    assert trace[-1] == "rc=0" and "PART-RETURNED rc=0" in trace, got
    assert any("[PULLED AGAIN]" in t and "/dev/sdc3" in t for t in trace), trace      # the second pull, inside the completion
    assert trace.index("BACK sdc") < trace.index("BACK sdd") < trace.index("SET sdd writing"), trace
    assert trace.index("SET sdd writing") < trace.index("ntfs_boot sdd 3 ntfs") < trace.index("DONE sdd"), trace
    assert len(_applies(trace)) == 2 and "/dev/sdd3" in _applies(trace)[1], _applies(trace)   # the pulled run, and the one that ended
    assert "no drawer came back" not in log and "no drawer is left" in log, log
    assert "the drawer was pulled again while it completed -- a new window" in log, log
    assert "המגירה sdd הושלמה עד הסוף ברקע" in log, log
    assert not (tmp_path / "targets" / "sdd" / "back_failed").exists()
    assert (tmp_path / "targets" / "sdd" / "backs").read_text().strip() == "2"          # two returns, counted by the drawer itself


def test_the_new_window_is_counted_from_the_second_pull_and_ends_there(tmp_path):
    """DRAWER_HOLD_S per pull: the machine leaves 12 s after the SECOND pull -- not at it (the old code), and not
    12 s after the first window began. Said by name, the evidence is the log line and the seconds' margin."""
    got = _run(tmp_path, [RECEIVE1, DONE], env=_extra(tmp_path, f"{BASE} PULLS=1"))        # no RETURN_S: it never comes back again
    trace, log = got["trace"], got["log"]
    assert trace[-1] == "rc=1" and "PART-RETURNED rc=1" in trace, got
    assert "no drawer came back in 12s -- the machine leaves the round" in log, log
    after_pull = int((tmp_path / "returned_at").read_text()) - int((tmp_path / "pulled_at").read_text())
    assert 12 - 2 <= after_pull <= 12 + 15, after_pull


@pytest.mark.parametrize("pulls", [2])
def test_three_returns_are_accepted(tmp_path, pulls):
    """Pulled at the first completion, again at the second: the third return is the last one allowed, and it completes."""
    got = _run(tmp_path, [RECEIVE1, DONE], env=_extra(tmp_path, f"{BASE} PULLS={pulls} RETURN_S=2"))
    trace = got["trace"]
    assert trace[-1] == "rc=0", got
    assert trace.index("BACK sde") < trace.index("DONE sde"), trace
    assert (tmp_path / "targets" / "sde" / "backs").read_text().strip() == "3"


def test_the_fourth_pull_fails_the_drawer_by_name_with_the_rule(tmp_path):
    """After three returns the next pull is not waited for: failed openly, the rule in the reason, `back_failed` set, and the
    machine does not stay up for a window it will not use."""
    got = _run(tmp_path, [RECEIVE1, DONE], env=_extra(tmp_path, f"{BASE} PULLS=3 RETURN_S=2"))
    trace, log = got["trace"], got["log"]
    assert trace[-1] == "rc=1" and "PART-RETURNED rc=1" in trace, got
    rule = [t for t in trace if t.startswith("FAIL sde") and "3 חזרות" in t and "חלון חזרה חדש" in t]
    assert rule, trace                                                               # failed by name, with the rule
    assert (tmp_path / "targets" / "sde" / "back_failed").exists()
    assert not any(t.endswith(" sdf writing") or t == "DONE sdf" for t in trace), trace   # a 4th return is not joined (the machine has left)
    assert len(_applies(trace)) == 3 and all("[PULLED AGAIN]" in t for t in _applies(trace)), _applies(trace)   # three completions, each pulled; never a 4th
    assert "no drawer came back" not in log, log                                     # not a window that ran out: a limit that was reached
    assert GONE in "\n".join(t for t in trace if t.startswith("FAIL sdc")), trace
