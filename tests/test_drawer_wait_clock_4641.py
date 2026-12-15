"""#4641 (F5, F6, S6) -- three waits of the agent that had no clock.

* F5 `drawer_back all` (drawerback.sh): before the read-back it waited for every completion in the background with
  `while _db_busy; do sleep 1; done` -- no ceiling, and `_chunk_beat` fed the watchdog on every turn, so nothing fired.
* F6 `_dh_finish` (drawerhold.sh): the same wait, ended only by `round_closed`.
* S6 `disk_serial` (diskinfo.sh): `hdparm -I` with no clock, on a disk that has neither serial nor wwid in sysfs.

The clock measures NO PROGRESS, not the total (waits.sh: a slow disk goes on, a stuck one does not): a completion whose
`counter.index` or whose disk's written sectors (`/sys/block/<d>/stat`, `_dh_mark`) change is alive however long it takes. The files of
`back.<d>` are NOT progress: chunkwatch rewrites `dmesg.chunkwatch` there every few seconds, and a writer stopped with `kill -STOP` looked
alive for ever (measured 12/12/2026 on lab-A; `test_f5_a_watcher_rewriting_a_file_in_back_dir_is_not_progress`). Past DRAWER_FILL_STALL_S of silence, or when the round closes,
it is stopped and its drawer fails BY NAME. The real functions run here, in bash, with the agent's helpers faked (`fail_written_target`,
`drawer_catchup_stop`: they record); what is asserted is the trace and how long the wait took.

**Negative control:** reverting `drawerback.sh`, `drawerhold.sh` and `diskinfo.sh` leaves the stuck completion and the stuck hdparm
waiting for ever -- the subprocess times out here and the test fails on it.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import hygiene
from native import requires_native
from test_agent import AGENT, BASH, posix

pytestmark = requires_native(("bash", BASH), why="the agent's shell functions run for real")

#: what a test waits for the function to come back: far above the stall under test, far below "for ever"
LIMIT_S = 45

PRELUDE = r'''
RUN_DIR="$1"; CHUNK_DIR="$1/chunk"; LOG_FILE="$1/agent.log"; STREAM_MODE=chunk; AGENT="$2"
WAIT_DRAWER_S=300; WAIT_STREAM_STALL_S=120; WAIT_HELPER_S=5; WAIT_TIMED_OUT=99; WAIT_POLL_S=1; SMARTCTL_MAX_S=2
log() { echo "$*" >> "$LOG_FILE"; }
_chunk_beat() { :; }
round_closed() { [ -e "$RUN_DIR/session-closed" ]; }
trim() { printf '%s' "$1"; }
fail_written_target() { echo "FAIL $1 $2" >> "$RUN_DIR/trace"; echo failed > "$RUN_DIR/targets/$1/state"; }
drawer_plug_stop() { :; }
. "$AGENT/lib/core/waits.sh"
. "$AGENT/lib/restore/drawerback.sh"
. "$AGENT/lib/restore/drawerhold.sh"
. "$AGENT/lib/hw/diskinfo.sh"
# the helpers below are the real ones in drawerback.sh (kill the tree, wait): faked AFTER it is sourced, so the trace says what was asked
_db_strangers() { :; }
_db_found() { return 1; }
drawer_catchup_stop() {
    read -r _p _ < "$RUN_DIR/targets/$1/catchup"; kill -9 "$_p" 2> /dev/null
    rm -f "$RUN_DIR/targets/$1/catchup"; echo "STOP $1" >> "$RUN_DIR/trace"
}
SYSROOT="$RUN_DIR/root"; mkdir -p "$SYSROOT/sys/block/sda"; echo "0 0 0 0 0 0 100" > "$SYSROOT/sys/block/sda/stat"
mkdir -p "$CHUNK_DIR/back.sda" "$RUN_DIR/targets/sda"; echo writing > "$RUN_DIR/targets/sda/state"; echo 0 > "$RUN_DIR/targets/sda/counter.index"
echo "1|x|x|ntfs|x|x|f|x|x|x|u" > "$RUN_DIR/restore.plan"
'''

#: a completion that is stuck: alive, and nothing it owns changes
STUCK = r'''sleep 60 & echo "$! sda 0" > "$RUN_DIR/targets/sda/catchup"'''
#: a completion that is stuck, with a watcher that rewrites a file of its directory every second (chunkwatch's dmesg.chunkwatch): still no progress
NOISY = STUCK + r'''
( while :; do date +%s%N > "$CHUNK_DIR/back.sda/dmesg.chunkwatch"; sleep 1; done ) &
echo $! > "$RUN_DIR/noise.pid"'''
#: a completion that is slow but alive: its disk's written sectors grow every second for 7 seconds, then it ends whole (counter.index 1 = the plan's one partition)
SLOW = r'''( for _i in 1 2 3 4 5 6 7; do echo "0 0 0 0 0 0 $((100 + _i))" > "$SYSROOT/sys/block/sda/stat"; sleep 1; done; echo 1 > "$RUN_DIR/targets/sda/counter.index" ) &
echo "$! sda 0" > "$RUN_DIR/targets/sda/catchup"'''


def run(tmp_path: Path, body: str, env: str = "") -> tuple[int, float, str, str]:
    """rc, seconds, trace, log -- the script's output goes to files, never a pipe an orphan could hold (CLAUDE.md)."""
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    script = tmp_path / "t.sh"
    script.write_text(PRELUDE + env + "\n" + body + "\n", encoding="utf-8", newline="\n")
    t0 = time.monotonic()
    with open(tmp_path / "out.txt", "w") as out:
        try:
            rc = hygiene.run_group([BASH, posix(script), posix(run_dir), posix(AGENT)], stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.STDOUT, timeout=LIMIT_S).returncode   # the whole group dies on a timeout: a FAILED, not a teardown ERROR
        except subprocess.TimeoutExpired:
            rc = -1
    took = time.monotonic() - t0
    read = lambda name: (run_dir / name).read_text(encoding="utf-8") if (run_dir / name).exists() else ""  # noqa: E731
    return rc, took, read("trace"), read("agent.log") + (tmp_path / "out.txt").read_text(encoding="utf-8", errors="replace")


def test_f5_a_completion_that_does_not_move_is_stopped_by_name_and_the_wait_ends(tmp_path):
    rc, took, trace, log = run(tmp_path, STUCK + '\ndrawer_back all "" srv img sda; echo "rc=$?"', "DRAWER_FILL_STALL_S=3")
    assert rc == 0 and "rc=" in log, (rc, log)
    assert took < 30, took
    lines = trace.splitlines()
    assert lines[0] == "STOP sda" and lines[1].startswith("FAIL sda המגירה חזרה, וההשלמה של המגירה לא התקדמה 3 שניות"), lines
    assert (tmp_path / "run" / "targets" / "sda" / "back_failed").exists()


def test_f5_a_watcher_rewriting_a_file_in_back_dir_is_not_progress(tmp_path):
    """The lab-A finding: dmesg.chunkwatch of back.<d> is rewritten every few seconds; the disk's sectors do not move."""
    rc, took, trace, log = run(tmp_path, NOISY + '\ndrawer_back all "" srv img sda; echo "rc=$?"; kill $(cat "$RUN_DIR/noise.pid") 2>/dev/null',
                               "DRAWER_FILL_STALL_S=3")
    assert rc == 0 and "rc=" in log, (rc, log)
    assert took < 30, took
    lines = trace.splitlines()
    assert lines[0] == "STOP sda" and lines[1].startswith("FAIL sda המגירה חזרה, וההשלמה של המגירה לא התקדמה 3 שניות"), lines


def test_f5_a_slow_completion_that_keeps_moving_is_not_cut_at_the_stall(tmp_path):
    """7 seconds in all, 3 of silence allowed: it moves every second, so it is waited for to its end."""
    rc, took, trace, log = run(tmp_path, SLOW + '\ndrawer_back all "" srv img sda; echo "rc=$?"', "DRAWER_FILL_STALL_S=3")
    assert rc == 0 and trace == "", (rc, trace, log)
    assert 5 < took < 30, took
    assert "המגירה sda הושלמה עד הסוף ברקע" in log, log
    assert (tmp_path / "run" / "targets" / "sda" / "state").read_text().strip() == "writing"


def test_f5_the_round_closing_stops_the_completion_by_name_at_once(tmp_path):
    rc, took, trace, log = run(tmp_path, STUCK + '\n: > "$RUN_DIR/session-closed"\ndrawer_back all "" srv img sda; echo "rc=$?"',
                               "DRAWER_FILL_STALL_S=300")
    assert rc == 0 and took < 25, (rc, took, log)
    assert trace.splitlines()[1].startswith("FAIL sda המגירה חזרה, והשרת סגר את הסבב"), trace


def test_f6_dh_finish_stops_a_stuck_completion_and_returns_to_its_caller(tmp_path):
    # F6 is main's (#3660): its clock is WAIT_DRAWER_S with no progress, not DRAWER_FILL_STALL_S (that one is F5's, drawer_back)
    rc, took, trace, log = run(tmp_path, STUCK + '\n_dh_finish sda; echo "finish=$?"', "WAIT_DRAWER_S=3")
    assert rc == 0 and "finish=0" in log and took < 30, (rc, took, log)
    assert trace.splitlines()[0] == "STOP sda" and "לא התקדמה 3 שניות" in trace, trace


def test_f6_dh_finish_still_leaves_at_once_when_the_round_closes(tmp_path):
    rc, took, trace, log = run(tmp_path, STUCK + '\n: > "$RUN_DIR/session-closed"\n_dh_finish sda; echo "finish=$?"',
                               "DRAWER_FILL_STALL_S=300")
    assert "finish=1" in log and took < 25, (rc, took, log)


def _fake_hdparm(tmp_path: Path, body: str) -> str:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    hdparm = bin_dir / "hdparm"
    hdparm.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8", newline="\n")
    hdparm.chmod(0o755)
    return f'PATH="{posix(bin_dir)}:$PATH"; SYSROOT=""; DEVROOT="$RUN_DIR/dev"; TMPDIR="$RUN_DIR"\n'


def test_s6_hdparm_that_never_answers_is_cut_at_the_clock_and_the_serial_is_empty(tmp_path):
    env = _fake_hdparm(tmp_path, "exec sleep 60")
    rc, took, _, log = run(tmp_path, '_s=$(disk_serial nosuchdisk); echo "serial=[$_s]"', env)
    assert rc == 0 and "serial=[]" in log and took < 30, (rc, took, log)
    assert "פג הזמן" in log, log        # said, not silent: a serial that was not read is not a disk that has none


def test_s6_hdparm_that_answers_still_gives_the_serial(tmp_path):
    env = _fake_hdparm(tmp_path, "echo '	Serial Number:      WD-X123  '")
    rc, took, _, log = run(tmp_path, '_s=$(disk_serial nosuchdisk); echo "serial=[$_s]"', env)
    assert rc == 0 and "serial=[WD-X123]" in log, (rc, log)
    assert "פג הזמן" not in log, log

