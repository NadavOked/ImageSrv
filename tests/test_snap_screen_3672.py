"""#3672 (mockup 14, owner 01/12): the local clone's result screen says who decided the memory of the source's shrink.

The brain sets the shrink's reserve (L2, ``lc_snap_refresh``). Two things the operator was never told:

* **The brain refused** -- not enough memory for a safe shrink. The run did not start, no target was written, and the
  screen says "השיכפול לא התחיל — המקור והיעדים לא נכתבו" and the numbers: needed 2,304 MB, allowed 1,024 MB.
* **The brain did not answer** -- the copy goes on with the usual value, and the last line says so, so that "did not
  answer" never reads as "agreed".

The agent writes ``snap_brain`` (answered|silent, reserve) and, on a refusal for lack of memory, ``snap_short``
(needed, had); ``lc_gui_run`` sends them as ``lc_snap=``. A value that is not digits says nothing -- the screen then
draws what it drew before (principle 5: not said is not "answered").

Negative control: with the four screen/state files and the agent files back at the base, none of the new sentences is
drawn, ``lc_snap=`` is never sent, and ``LC_SNAP_BRAIN`` does not exist.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import requires_native
from test_agent import AGENT, BASH, posix, sh
from test_beeps_2067 import BUSYBOX, run_ash
from test_cloner_gui import GUI
from test_lc_pulled_gui_2045 import driver, pytestmark as _native  # noqa: F401 -- the fixture and the native requirement
from test_local_clone_agent import run
from test_native_local_clone import DISKS, FITS

pytestmark = _native
_ASH = requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")

HEAD_REFUSED = "השיכפול לא התחיל — המקור והיעדים לא נכתבו"
HEAD_FAILED = "השיכפול נכשל — אף יעד לא הושלם"
BRAIN_REFUSED = ("דיסק 3 (המקור) נקרא בלבד ולא שונה. המוח קבע שאין מספיק זיכרון לכיווץ בטוח: "
                 "נדרשים \u20682,304 MB\u2069, ומותר להקצות \u20681,024 MB\u2069.")
NOT_ANSWERED = ("דיסק 3 (המקור) נקרא בלבד ולא שונה — הכיווץ נעשה על עותק בזיכרון. "
                "המוח לא ענה, ולכן נעשה שימוש בערך הרגיל: \u20681,024 MB\u2069.")
PLAIN_SNAPSHOT = "דיסק 3 (המקור) נקרא בלבד ולא שונה — הכיווץ נעשה על עותק בזיכרון."
WHY = "לא נכתב: לא היה מקום לכווץ את המחיצות בזיכרון של המקור. אפשר לנסות שוב אחרי אתחול, או לבחור יעד גדול מהמקור."
FAILED_TGT = "lc_tgt={dev}|failed|0|0|0||" + WHY + "|0|0|||0\n"


def texts(driver: Path, tmp_path: Path, run_line: str, tgts: str, snap: str = "") -> list[str]:
    state = DISKS.replace("lc_phase=idle", "lc_phase=done") + FITS + run_line + snap + tgts
    p = tmp_path / "state.txt"
    p.write_text(state, encoding="utf-8", newline="\n")
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"))
    r = subprocess.run([str(driver), posix(p)], capture_output=True, text=True, encoding="utf-8", timeout=120, env=env,
                       stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    return [l[len("text="):] for l in r.stdout.splitlines() if l.startswith("text=")]


REFUSED_RUN = "lc_run=sdc|148600000000|0|14|0||0||refused\n"
SNAP_RUN = "lc_run=sdc|148600000000|148600000000|372|1||0||snapshot\n"
OK_TGT = "lc_tgt=sdb|done|148600000000|0|4||||0|||0\n"
BOTH_FAILED = FAILED_TGT.format(dev="sda") + FAILED_TGT.format(dev="sdb")


# --- the screen ---------------------------------------------------------------------------------

def test_the_brain_refused_says_so_with_the_numbers_and_that_nothing_was_written(driver, tmp_path):
    got = texts(driver, tmp_path, REFUSED_RUN, BOTH_FAILED, "lc_snap=answered|1024|2304|1024\n")
    assert HEAD_REFUSED in got and HEAD_FAILED not in got, got
    assert BRAIN_REFUSED in got, got


def test_the_brain_did_not_answer_is_said_and_never_reads_as_agreed(driver, tmp_path):
    got = texts(driver, tmp_path, SNAP_RUN, OK_TGT, "lc_snap=silent|1024||\n")
    assert NOT_ANSWERED in got, got
    assert PLAIN_SNAPSHOT not in got, got


def test_a_refusal_under_the_usual_value_does_not_say_the_brain_decided_it(driver, tmp_path):
    got = texts(driver, tmp_path, REFUSED_RUN, BOTH_FAILED, "lc_snap=silent|1024|2304|1024\n")
    assert HEAD_REFUSED in got, got
    assert not any("המוח קבע" in t for t in got), got
    assert any("נדרשים \u20682,304 MB\u2069, ומותר להקצות \u20681,024 MB\u2069. המוח לא ענה" in t for t in got), got


@pytest.mark.parametrize("snap", ["", "lc_snap=\n", "lc_snap=answered|1024|2304\n", "lc_snap=maybe|1024|2304|1024\n",
                                  "lc_snap=answered|10x4|2304|1024\n", "lc_snap=answered|1024|2304|\n",
                                  "lc_snap=answered||2304|1024\n", "lc_snap=answered|1024|1234567890|1024\n"])
def test_a_record_that_is_not_whole_says_nothing_and_the_screen_is_what_it_was(driver, tmp_path, snap):
    got = texts(driver, tmp_path, SNAP_RUN, OK_TGT, snap)
    assert PLAIN_SNAPSHOT in got, (snap, got)
    assert not any("המוח" in t for t in got), (snap, got)


def test_the_headline_of_a_failure_that_wrote_something_is_not_did_not_start(driver, tmp_path):
    """Both targets failed, but one got bytes: the run did start -- the old headline stays."""
    wrote = "lc_tgt=sda|failed|3000000000|2|1||מחיצה 2: שגיאת כתיבה|0|0|||0\n"
    got = texts(driver, tmp_path, REFUSED_RUN, wrote + FAILED_TGT.format(dev="sdb"), "lc_snap=answered|1024|2304|1024\n")
    assert HEAD_FAILED in got and HEAD_REFUSED not in got, got


def test_a_run_without_the_record_draws_the_plain_sentences(driver, tmp_path):
    """An agent older than the kiosk: no lc_snap at all."""
    assert PLAIN_SNAPSHOT in texts(driver, tmp_path, SNAP_RUN, OK_TGT)


# --- the agent ----------------------------------------------------------------------------------

def _gui(tmp_path: Path, files: dict[str, str]) -> list[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    box = "".join(f'printf %s {shlex.quote(v)} > "$LC/run/{k}"; ' for k, v in files.items())
    out = run(tmp_path, f'mkdir -p "$LC/run"; date +%s > "$LC/run/started"; echo sdc > "$LC/run/src"; {box}lc_gui_run')
    assert out.returncode == 0, out.stderr
    return [l for l in out.stdout.splitlines() if l.startswith("lc_snap=")]


def test_the_agent_sends_what_it_wrote_and_nothing_it_did_not(tmp_path):
    assert _gui(tmp_path / "a", {"snap_brain": "answered|1024\n", "snap_short": "2304|1024\n"}) == ["lc_snap=answered|1024|2304|1024"]
    assert _gui(tmp_path / "b", {"snap_brain": "silent|512\n"}) == ["lc_snap=silent|512||"]
    assert _gui(tmp_path / "c", {}) == []                                    # the stick, or an old run: no word


@pytest.mark.parametrize("brain,short", [("answered|10x4", ""), ("maybe|1024", ""), ("answered|1024", "2304|ten"), ("answered|", "")])
def test_a_broken_file_is_not_sent_on(tmp_path, brain, short):
    files = {"snap_brain": brain + "\n"}
    if short:
        files["snap_short"] = short + "\n"
    assert _gui(tmp_path, files) == []


@_ASH
@pytest.mark.parametrize("answer,want", [
    ({"lc_snap": {"fit_mb": 512, "reserve_mb": 2048}}, "answered"),
    ({"lc_snap": {"reserve_mb": 2048}}, "answered"),
    ({"schema": 1}, "silent"), ({"lc_snap": {"fit_mb": 0, "reserve_mb": -1}}, "silent"), ({"lc_snap": "slow"}, "silent"), (None, "silent")])
def test_the_agent_knows_whether_the_brain_answered(tmp_path, answer, want):
    r = tmp_path / "run"; r.mkdir()
    if answer is not None:
        (r / "response.json").write_text(json.dumps(answer), newline="\n")
    script = f'export RUN_DIR={posix(r)!r}; . {posix(AGENT)}/lib/localclone/lcsnap.sh; lc_snap_refresh; echo "$LC_SNAP_BRAIN"'
    assert run_ash(script, timeout=30).split() == [want]


def test_a_drawer_that_had_no_room_in_memory_says_what_to_do():
    reason = "אין עותק לקריאה בלבד: מחיצה 3: להזזת \u2066400 MB\u2069 נדרשים \u20662304 MB\u2069 זיכרון, ויש \u20661024 MB\u2069 — המקור לא נכתב"
    out = sh(f"export RUN_DIR=/nonexistent LOG_FILE=/dev/null; " + agent_sources("common", "sysinfo", "progress", "failmark", "opsay")
             + f"op_say sdb {shlex.quote(reason)} lc")
    assert out.strip() == WHY, out
