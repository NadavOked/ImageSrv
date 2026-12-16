"""#2993: the end tune's outcome is in the report that follows it -- not "asked, outcome not known".

The end tune is asked before the final report and plays in the background; the report left with `requested` only, so the
server's one journal row of the round (`round_beeps`) said "asked, outcome not known" -- also for a machine with no speaker,
which knew the answer within milliseconds (the build machine of 12/11: "אם אין רמקול, זה נרשם ביומן השרת"). `round_beep` and
`round_beep_result` (`agent/lib/core/roundbeep.sh`) now wait, at most `BEEP_SETTLE_S`, in `beep_settle` (`agent/lib/core/
beepsettle.sh`) until every tune asked has its outcome line. A tune with no outcome by then is still reported as asked, never
as heard (principle 5), and the log says so.

The tune is held by a gate file, so the room is not a race: the real `_rb_play` (or a fake one) runs only after the settle's own
nap lets it, and a settle that does not wait leaves the notes it copied at the return of `round_beep` without an outcome.

**Negative control**: `agent/lib/core/roundbeep.sh` and `agent/imagesrv-agent` back at the base and `beepsettle.sh` removed (a new
file) -- `round_beep` returns at once with `requested` alone, and the log has no word about it.
"""

from __future__ import annotations

import re
from pathlib import Path

from test_beeps_2067 import BUSYBOX, prelude, run_ash
from native import requires_native

ROOT = Path(__file__).resolve().parents[1]
ASH = requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")

#: the settle's nap opens the gate; whoever never naps never lets the tune go (and copies the notes at the return)
GATED = r'''
. "$LIB_DIR/beepsettle.sh"
sleep() { : > "$RUN_DIR/go"; }
_rb_lock() { until [ -e "$RUN_DIR/go" ]; do :; done; }
at_return() { cp "$RUN_DIR/beeps" "$RUN_DIR/beeps.at-return"; : > "$RUN_DIR/go"; wait; }
'''


def _at_return(tmp_path: Path) -> list[tuple[str, str]]:
    lines = (tmp_path / "beeps.at-return").read_text(encoding="utf-8").splitlines()
    return [tuple(line.split("|", 2)[1:]) for line in lines]


@ASH
def test_a_machine_without_a_speaker_says_so_before_the_report_leaves(tmp_path):
    run_ash(prelude(tmp_path, speaker=False) + GATED + "round_beep failure; at_return")
    assert _at_return(tmp_path) == [("failure", "requested"), ("failure", "unheard:no PC speaker (pcspkr)")]


@ASH
def test_a_tune_that_played_is_in_the_report_before_it_leaves(tmp_path):
    fake = '_rb_play() { _rb_note "$1" played; }\n'
    run_ash(prelude(tmp_path) + GATED + fake + "round_beep success; at_return")
    assert _at_return(tmp_path) == [("success", "requested"), ("success", "played")]


@ASH
def test_the_result_of_a_job_waits_for_its_tune_too(tmp_path):
    fake = '_rb_play() { _rb_note "$1" played; }\nend_tally() { _et_n=2; _et_ok=2; }\n'
    run_ash(prelude(tmp_path) + GATED + fake + "round_beep_result sda sdb; at_return")
    assert _at_return(tmp_path) == [("success", "requested"), ("success", "played")]


@ASH
def test_a_tune_without_an_outcome_is_reported_as_asked_after_the_ceiling_and_the_log_says_so(tmp_path):
    run_ash(prelude(tmp_path) + GATED + "BEEP_SETTLE_S=1\n_rb_play() { :; }\nround_beep success; at_return")
    assert _at_return(tmp_path) == [("success", "requested")], "a tune nobody played must not be reported as played"
    log = (tmp_path / "agent.log").read_text(encoding="utf-8")
    assert "beep: no outcome for 1 tune(s) after 1 s" in log, log


@ASH
def test_nothing_waits_when_there_is_nothing_asked(tmp_path):
    run_ash(prelude(tmp_path) + ". \"$LIB_DIR/beepsettle.sh\"\nsleep() { echo napped > \"$RUN_DIR/napped\"; }\nbeep_settle; echo rc=$? > \"$RUN_DIR/rc\"")
    assert (tmp_path / "rc").read_text(encoding="utf-8").strip() == "rc=0"
    assert not (tmp_path / "napped").exists()


def test_the_agent_loads_the_settle_where_round_beep_is_defined():
    agent = (ROOT / "agent/imagesrv-agent").read_text(encoding="utf-8")
    sourced = re.findall(r'\. "\$LIB_DIR/(\w+)\.sh"', agent)
    assert "beepsettle" in sourced and "roundbeep" in sourced, sourced
