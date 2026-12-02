"""#3672 (A15, the sustained part): the four numbers of the waiting screen's sustained write check are the brain's.

`agent/lib/restore/idlelong.sh` kept four constants -- the size of a segment (`WRITECHECK_LONG_MIB`), the ceiling of the write itself
(`IDLE_WC_LONG_WAIT_S`), `curl --max-time` of the copy out and back (`IDLE_WC_LONG_NET_S`) and the time budget (`IDLE_WC_LONG_BUDGET_S`).
The catalog said it about them: "לא עברו, לא בקבצי המנה". They ride in the `idle_ceilings` object of the hello answer next to the first three
(`server/brain/idleceil.py`, K-IDLE, point A15) and the agent applies them with `idle_long_refresh`, from the last answer.

What is checked:

* the brain's values are the agent's own defaults -- one cannot move without the other (no decision = the values of today);
* the agent applies what the brain said, only a whole number of seconds 0..3600 (0 is a value only for `long_mib` -- no sustained part -- and
  `long_budget_s` -- one segment), and anything else is the value the process loaded: a missing field, a cut answer, an old server, a string,
  a float, a boolean, a number out of range; the environment's value is the value of today, and the brain wins over it;
* a decision that goes away returns to the values of today;
* the decision changes what `idle_long` does: a disk that is too small for the brain's segment is "short check only", and a brain that says
  `long_mib = 0` writes no sustained part at all;
* jq reads the answer once per change, not once per call.

Negative control: `idlelong.sh` and `idleceil.py` back to main, tests kept -- the brain says three numbers, `idle_long_refresh` is not a
command, and the agent keeps the constants of the file whatever the brain said.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from native import requires_native
from test_agent import AGENT, posix
from test_beeps_2067 import BUSYBOX, run_ash
from test_idle_ceilings_3672 import TODAY

from server.brain import idleceil

_ASH = requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")
LONG = ("long_mib", "long_wait_s", "long_net_s", "long_budget_s")
TODAY_LONG = [str(TODAY[k]) for k in LONG]
SHOW = 'echo "$WRITECHECK_LONG_MIB $IDLE_WC_LONG_WAIT_S $IDLE_WC_LONG_NET_S $IDLE_WC_LONG_BUDGET_S"'


def _run(tmp_path: Path, answer: object, env: str = "", after: str = "") -> list[str]:
    """What the agent holds after `idle_long_refresh` against this answer. ``answer``: a dict (json), a str (as is), or None (no file)."""
    run = tmp_path / "run"; run.mkdir(parents=True, exist_ok=True)
    if answer is not None:
        (run / "response.json").write_text(answer if isinstance(answer, str) else json.dumps(answer), newline="\n")
    script = (f'export RUN_DIR={posix(run)!r}; {env} . {posix(AGENT)}/lib/restore/idlelong.sh; '
              f'idle_long_refresh; {after}{SHOW}')
    return run_ash(script, timeout=30).split()


def test_the_brain_says_the_four_numbers_with_the_three_before_them():
    assert idleceil.judge("cloner") == TODAY
    assert [idleceil.judge("cloner")[k] for k in LONG] == [256, 120, 180, 30]
    assert idleceil.judge("build") is None


@_ASH
def test_the_brain_and_the_agent_agree_on_the_values_of_today(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    out = run_ash(f'export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/restore/idlelong.sh; {SHOW}', timeout=30)
    assert out.split() == TODAY_LONG, "the agent's constants and the brain's values moved apart: " + out


@_ASH
def test_the_agent_applies_what_the_brain_said(tmp_path):
    answer = {"idle_ceilings": {"long_mib": 512, "long_wait_s": 200, "long_net_s": 300, "long_budget_s": 45}}
    assert _run(tmp_path, answer) == ["512", "200", "300", "45"]


@_ASH
def test_zero_is_a_value_only_for_the_size_and_the_budget(tmp_path):
    assert _run(tmp_path, {"idle_ceilings": {"long_mib": 0, "long_wait_s": 0, "long_net_s": 0, "long_budget_s": 0}}) == ["0", "120", "180", "0"]


@_ASH
def test_a_missing_answer_or_field_is_the_values_of_today(tmp_path):
    assert _run(tmp_path / "a", None) == TODAY_LONG                                              # no response.json yet
    assert _run(tmp_path / "b", {"schema": 1}) == TODAY_LONG                                     # an old server
    assert _run(tmp_path / "c", "{not json") == TODAY_LONG                                       # an answer cut in the middle
    assert _run(tmp_path / "d", {"idle_ceilings": {"long_net_s": 90}}) == ["256", "120", "90", "30"]   # one of four: the others stay


@_ASH
@pytest.mark.parametrize("bad", [-1, 3601, 1.5, "10", True, None, [], {}, 1e9])
def test_a_value_that_is_not_a_whole_number_of_seconds_in_range_is_no_decision(tmp_path, bad):
    got = _run(tmp_path, {"idle_ceilings": {k: bad for k in LONG}})
    assert got == TODAY_LONG, (bad, got)


@_ASH
@pytest.mark.parametrize("not_an_object", ["slow", 7, [256, 120, 180, 30], None, True])
def test_ceilings_that_are_not_an_object_are_no_decision(tmp_path, not_an_object):
    assert _run(tmp_path, {"idle_ceilings": not_an_object}) == TODAY_LONG


@_ASH
def test_the_environment_is_the_value_of_today_and_the_brain_wins_over_it(tmp_path):
    env = "export WRITECHECK_LONG_MIB=64 IDLE_WC_LONG_WAIT_S=60 IDLE_WC_LONG_NET_S=30 IDLE_WC_LONG_BUDGET_S=10;"
    assert _run(tmp_path / "a", {"schema": 1}, env) == ["64", "60", "30", "10"]
    assert _run(tmp_path / "b", {"idle_ceilings": {"long_mib": 512, "long_wait_s": 200, "long_net_s": 300, "long_budget_s": 45}}, env) == ["512", "200", "300", "45"]


@_ASH
def test_a_decision_that_goes_away_returns_to_the_values_of_today(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    answer = run / "response.json"
    answer.write_text(json.dumps({"idle_ceilings": {"long_net_s": 90}}), newline="\n")
    out = run_ash(f'export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/restore/idlelong.sh; idle_long_refresh; {SHOW}; '
                  f'echo \'{{"schema":1,"pad":"padpadpad"}}\' > {posix(answer)!r}; idle_long_refresh; {SHOW}', timeout=30)
    lines = out.strip().splitlines()[-2:]
    assert lines[0].split() == ["256", "120", "90", "30"] and lines[1].split() == TODAY_LONG, out


@_ASH
def test_the_answer_is_read_by_jq_only_when_it_changed(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    bindir = tmp_path / "bin"; bindir.mkdir()
    count = tmp_path / "jq.count"
    fake = bindir / "jq"
    fake.write_text(f'#!/bin/sh\necho x >> {posix(count)}\nexec "$REAL_JQ" "$@"\n', newline="\n")
    fake.chmod(0o755)
    answer = run / "response.json"
    answer.write_text(json.dumps({"idle_ceilings": {"long_net_s": 90}}), newline="\n")
    show = SHOW + '; wc -l < ' + posix(count)
    out = run_ash(f'export RUN_DIR={posix(run)!r}; REAL_JQ=$(command -v jq); export REAL_JQ; PATH={posix(bindir)!r}:$PATH; '
                  f'. {posix(AGENT)}/lib/restore/idlelong.sh; idle_long_refresh; idle_long_refresh; idle_long_refresh; {show}; '
                  f'echo \'{{"idle_ceilings":{{"long_net_s":95}},"pad":1}}\' > {posix(answer)!r}; idle_long_refresh; {show}', timeout=30)
    lines = out.strip().splitlines()[-4:]
    assert [lines[0].split(), lines[1].strip()] == [["256", "120", "90", "30"], "1"], f"three calls on one answer must run jq once\n{out}"
    assert [lines[2].split(), lines[3].strip()] == [["256", "120", "95", "30"], "2"], f"a changed answer is read once more\n{out}"


def _idle_long(tmp_path: Path, answer: dict | None, disk_mib: int) -> str:
    """`_ic_why` after `idle_long` on a disk of `disk_mib` MiB, with this answer: what the operator is told about the sustained part."""
    run = tmp_path / "run"; run.mkdir(parents=True, exist_ok=True)
    if answer is not None:
        (run / "response.json").write_text(json.dumps(answer), newline="\n")
    out = run_ash(f'export RUN_DIR={posix(run)!r} SYSROOT= DEVROOT={posix(tmp_path)!r}/dev; . {posix(AGENT)}/lib/core/common.sh; '
                  f'. {posix(AGENT)}/lib/restore/idlelong.sh; _ic_why=short-ok; idle_long sda /dev/sda sda-key {disk_mib * 1048576}; '
                  'echo "why=$_ic_why"', timeout=30)
    return next(l for l in out.splitlines() if l.startswith("why="))[4:]


@_ASH
def test_the_brains_segment_decides_whether_the_sustained_part_runs_at_all(tmp_path):
    """A 100 MiB disk has no room for a 256 MiB segment: the check says so. A brain that says no sustained part (0) says nothing of it."""
    assert "בדיקה קצרה בלבד" in _idle_long(tmp_path / "a", None, 100)
    assert "512MiB" in _idle_long(tmp_path / "b", {"schema": 1}, 100)
    assert _idle_long(tmp_path / "c", {"idle_ceilings": {"long_mib": 0}}, 100) == "short-ok"
    assert "בדיקה קצרה בלבד" in _idle_long(tmp_path / "d", {"idle_ceilings": {"long_mib": 64}}, 100)    # 64 MiB needs 128: still no room
    assert "128MiB" in _idle_long(tmp_path / "e", {"idle_ceilings": {"long_mib": 64}}, 100)
