"""#3656 PR 2 (A17, A18; אפיק #3653): תקרות המקלט ב-`chunkrecv.sh` מגיעות מהמוח דרך השרת, והסוכן מבצע.

שלוש תקרות ישבו כנוסחאות בסוכן: הריגת מקלט שלא התקדם (`kill -9`, קוד 99; A17), שרת שלא ענה (A18) והמתנה שאינה למכונות אחרות (A18).
עכשיו הן שדות ב-`wait_ceilings` (K-WAIT): `recv_quiet_grace_s`, `recv_ask_s`, `recv_server_silent_s`. המוח גוזר אותן מהגדרת הרשת של המשתמש
(`drawer_net_wait_seconds`) בדיוק כמו הנוסחה הישנה, ולכן **הערך אינו משתנה** (420 / 540 / 120 בברירת המחדל); הסוכן קורא אותן ורק מבצע.

מה נבדק:
- המוח: הערכים של היום, הגזירה מהגדרת הרשת, והערך נרשם בראיה של השורה.
- הסוכן: תקרה שהמוח נתן גוברת על הנוסחה (A17: נהרג בתקרה שלו, ושורת היומן נושאת אותה; A18: ההמתנה והשתיקה לפיה); בלי החלטה הנוסחה הישנה, בדיוק.
- הנוסחה הישנה אינה בקוד ההכרעה: היא ברירת המחדל בלבד, `${VAR:-נוסחה}`.

**בקרה שלילית:** בבסיס אין שלושת השדות ו-`chunkrecv.sh` לא קורא את המשתנים: הערך שהמוח נתן לא משפיע, והבדיקות נופלות.
"""

from __future__ import annotations

import re
import subprocess

import pytest

from native import requires_native
from server import db
from server.brain import waitceil
from server.db import set_setting
from test_agent import AGENT, BASH, posix
from test_chunkrecv_2533 import DONE, RECEIVE1, _run

REPO = AGENT.parent
RECV = {"recv_quiet_grace_s": 420, "recv_ask_s": 540, "recv_server_silent_s": 120}
native = requires_native(("bash", BASH), why="the agent's shell")
WAITING = {"ok": True, "action": "wait", "poll": 2}


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "brain.db")


# --- the brain -------------------------------------------------------------------------------------------------------------------------


def test_the_three_receiver_ceilings_are_the_values_of_the_old_formulas_at_the_default_setting():
    """start 600 is not here: the agent holds it (`stream_start_s`). 120 + 300 = 420; 2*120 + 300 = 540; 120."""
    got = waitceil.judge("cloner")
    assert {f: got[f] for f in RECV} == RECV
    assert got["drawer_drain_s"] == 300 and 120 + got["drawer_drain_s"] == RECV["recv_quiet_grace_s"] \
        and 2 * 120 + got["drawer_drain_s"] == RECV["recv_ask_s"]


def test_they_follow_the_users_net_wait_as_the_formulas_did(conn):
    assert {f: v for f, v in waitceil.judge("cloner", 300).items() if f in RECV} == \
        {"recv_quiet_grace_s": 600, "recv_ask_s": 900, "recv_server_silent_s": 300}
    set_setting(conn, "drawer_net_wait_seconds", "90")
    got = waitceil.decide(conn, "aa:bb:cc:00:56:01", "cloner")
    assert (got["recv_quiet_grace_s"], got["recv_ask_s"], got["recv_server_silent_s"]) == (390, 480, 90)
    (row,) = memory_rows(conn)
    assert {"recv_quiet_grace_s=390", "recv_ask_s=480", "recv_server_silent_s=90", "input:drawer_net_wait_seconds=90"} <= set(row["evidence"])


def memory_rows(conn):
    from server.brain import memory
    return memory.decisions(conn, rule="K-WAIT", limit=8)


def test_an_unreadable_setting_leaves_the_defaults_not_a_missing_field(monkeypatch):
    def broken(_conn):
        raise RuntimeError("the settings table is unreadable")
    monkeypatch.setattr(waitceil, "_inputs", broken)
    got = waitceil.decide(None, "aa:bb:cc:00:56:02", "cloner", record=False)
    assert {f: got[f] for f in RECV} == RECV


# --- the agent -------------------------------------------------------------------------------------------------------------------------

A17 = r'''
export RUN_DIR="$1" LOG_FILE="$1/agent.log"; mkdir -p "$RUN_DIR/chunk"
. agent/lib/core/common.sh; . agent/lib/core/jsonq.sh; . agent/lib/core/waits.sh
. agent/lib/restore/chunkledger.sh; . agent/lib/restore/chunkrc.sh; . agent/lib/restore/chunkrecv.sh; . agent/lib/restore/chunkwatch.sh
CHUNK_STATE="$RUN_DIR/chunk/p3.state"; CHUNK_OUT="$RUN_DIR/chunk/recv.out"; : > "$CHUNK_OUT"; CHUNK_DIR="$RUN_DIR/chunk"
chunk_watch_start() { :; }; chunk_watch_end() { :; }; chunk_loss_tell() { :; }; _chunk_counters() { :; }
round_closed() { return 1; }
( command sleep "$LIFE" ) &
t0=$(date +%s)
_chunk_run "the receiver" "$!" 3 sda; echo "RC=$?"
echo "TOOK_S=$(( $(date +%s) - t0 ))"
'''


def _a17(tmp_path, settings: str) -> dict:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "run.sh").write_text(A17, encoding="utf-8", newline="\n")
    proc = subprocess.run([BASH, "-c", f"LIFE=25 {settings} . {posix(tmp_path / 'run.sh')!r} {posix(tmp_path)!r}"], capture_output=True,
                          text=True, encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL, timeout=120)
    out = proc.stdout
    assert "RC=" in out, proc.stdout + proc.stderr
    log = (tmp_path / "agent.log").read_text(encoding="utf-8") if (tmp_path / "agent.log").exists() else ""
    return {"rc": int(out.split("RC=")[1].split()[0]), "took": int(out.split("TOOK_S=")[1].split()[0]), "log": log}


@native
def test_a_receiver_with_no_progress_is_killed_at_the_ceiling_the_brain_gave_and_the_log_says_which(tmp_path):
    """The formula would wait 1 + 100 + 100 s (the receiver is gone by itself at 25): the brain's grace is 2, so 1 + 2 = 3 s."""
    got = _a17(tmp_path, "STREAM_START_CEILING=1 WAIT_STREAM_STALL_S=100 WAIT_DRAWER_S=100 CHUNK_QUIET_GRACE_S=2")
    assert got["rc"] == 99 and got["took"] < 15, got
    assert "פג הזמן" in got["log"] and "תקרה 3 ש'" in got["log"], got["log"]


@native
def test_with_no_decision_the_old_formula_is_the_ceiling_exactly(tmp_path):
    got = _a17(tmp_path / "a", "STREAM_START_CEILING=1 WAIT_STREAM_STALL_S=1 WAIT_DRAWER_S=1")
    assert got["rc"] == 99 and got["took"] < 15 and "תקרה 3 ש'" in got["log"], got
    long = _a17(tmp_path / "b", "STREAM_START_CEILING=1 WAIT_STREAM_STALL_S=100 WAIT_DRAWER_S=100 CHUNK_QUIET_GRACE_S=''")   # an empty value is no decision
    assert long["rc"] != 99 and long["took"] >= 20, long


def test_a_pass_the_server_says_to_wait_for_is_closed_at_the_ceiling_the_brain_gave(tmp_path):
    """Not for other machines: the formula (2*1 + 1 = 3) closes the pass after ~4 questions; a brain that says 100 waits for the `done`."""
    answers = [RECEIVE1, *[WAITING] * 9, DONE]
    formula = _run(tmp_path / "a", answers)["trace"]
    assert any(t.startswith("FAIL sda") for t in formula) and "DONE sda" not in formula, formula
    brain = _run(tmp_path / "b", answers, env="CHUNK_ASK_S=100")["trace"]
    assert "DONE sda" in brain and not any(t.startswith("FAIL") for t in brain) and brain[-1] == "rc=0", brain
    assert "DONE sda" in _run(tmp_path / "d", [RECEIVE1, *[WAITING] * 7, DONE])["trace"], "7 waits are under the formula's 3: only the brain's 1 closes them"
    short = _run(tmp_path / "c", [RECEIVE1, *[WAITING] * 7, DONE], env="CHUNK_ASK_S=1")["trace"]
    assert any(t.startswith("FAIL sda") for t in short) and "DONE sda" not in short, short


def test_a_server_that_stops_answering_is_given_up_on_at_the_silence_the_brain_gave(tmp_path):
    got = _run(tmp_path, [RECEIVE1, DONE], env="SERVER_GONE_AFTER=1 CHUNK_SILENT_S=3 CHUNK_ASK_S=100")
    # the seconds are counted from the clock too (a second may tick between two questions): over the brain's 3, and not the formula's 1 (which says 2)
    said = [int(m.group(1)) for t in got["trace"] if t.startswith("FAIL sda") and (m := re.search(r"השרת לא ענה במשך (\d+) שניות", t))]
    assert said and all(4 <= n <= 8 for n in said), got["trace"]
    assert got["trace"][-1] == "rc=1"


# --- the formula is the fallback, not the decision --------------------------------------------------------------------------------------


def test_no_old_formula_is_left_as_a_timer_in_the_receiver():
    # the silent server's ceiling is computed in chunksilent.sh since #5523 (chunkrecv.sh was at its warning line): both files are the receiver's code
    text = "\n".join((AGENT / "lib" / "restore" / name).read_text(encoding="utf-8") for name in ("chunkrecv.sh", "chunksilent.sh"))
    code = "\n".join(line.split("#")[0] for line in text.splitlines())
    for var in ("CHUNK_QUIET_GRACE_S", "CHUNK_ASK_S", "CHUNK_SILENT_S"):
        assert re.search(r"\$\{" + var + r":-", code), f"{var}: the ceiling is the server's, with the old formula only as its default"
    bare = [ln for ln in code.splitlines() if re.search(r"WAIT_STREAM_STALL_S|WAIT_DRAWER_S", ln) and "CHUNK_" not in ln
            and re.search(r"-(gt|le|ge|lt)", ln)]
    assert bare == [], f"a ceiling that is decided here, not by the brain: {bare}"


# --- #5103 (the agent's report of its own constants): a derived ceiling has none ------------------------------------------------------------


def test_the_old_constants_match_is_over_the_ceilings_that_have_a_constant_not_the_derived_three(conn):
    """The agent reports `[own, applied, src]` for a ceiling whose own value is a whole number; the three derived ones have none (the formula is
    not a constant), so they are not reported. They must not keep the match at "not measured" for ever."""
    mac = "aa:bb:cc:00:56:03"
    decided = waitceil.decide(conn, mac, "cloner")
    report = {f: [v, v, "o"] for f, v in decided.items() if f not in waitceil.DERIVED}
    assert len(report) == len(decided) - 3
    assert waitceil.note_applied(conn, mac, report) is True
    (row,) = memory_rows(conn)
    assert row["matched"] == 1
