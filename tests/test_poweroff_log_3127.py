"""#3127 (B-SYS-03/04): the power path's log says what it did, its exit code and how many seconds it took.

safe_poweroff and the reboot branch of finish_and_stop run real `sync` / `poweroff -f` / `reboot -f`; the log used to say
"powering off" and, only if poweroff came back, its rc. Now: `sync rc=N after Ns`, and for the command that returns
(a machine that is still on) `rc=N ... (after Ns)`. A clock that cannot be read says `?`, never a made-up number.
The commands and the clock are shell functions that return what the test says; the library is the real common.sh.
"""

import re
import shlex
import subprocess

from native import requires_native
from test_agent import AGENT, BASH, posix

pytestmark = requires_native(("bash", BASH))

# +%s: 7 s more on every read (a counter in a file -- $(...) is a subshell); anything else is the log's HH:MM:SS.
CLOCK = ('date() { if [ "$1" != +%s ]; then echo 00:00:00; return; fi; n=$(cat "$RUN_DIR/clk" 2>/dev/null || echo 0); '
         'n=$((n + 7)); echo $n > "$RUN_DIR/clk"; echo $n; }; ')
NO_CLOCK = 'date() { [ "$1" = +%s ] && return 1; echo 00:00:00; }; '


def _run(tmp_path, body: str, clock: str = CLOCK) -> str:
    run = tmp_path / "run"
    run.mkdir()
    script = (f"export PATH=/usr/bin:$PATH RUN_DIR={shlex.quote(posix(run))} IMAGESRV_TEST=0; "
              f". {shlex.quote(posix(AGENT / 'lib/core/common.sh'))}; {clock}"
              f"arm_wol() {{ :; }}; {body}")
    subprocess.run([BASH, "-c", script], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    return (run / "agent.log").read_text(encoding="utf-8")


def test_poweroff_that_came_back_says_sync_rc_poweroff_rc_and_seconds(tmp_path):
    log = _run(tmp_path, "sync() { return 5; }; poweroff() { return 3; }; safe_poweroff job")
    assert "job: sync rc=5 after 7s" in log, log
    assert "job: poweroff -f returned rc=3 -- the machine is still on (after 7s)" in log, log


def test_reboot_that_came_back_says_sync_rc_reboot_rc_and_seconds(tmp_path):
    after = tmp_path / "after-task"
    after.write_text("reboot\n", newline="\n")
    log = _run(tmp_path, f"AFTER_TASK_FILE={shlex.quote(posix(after))}; sync() {{ return 0; }}; "
                         "reboot() { return 4; }; finish_and_stop")
    assert "reboot: sync rc=0 after 7s" in log, log
    assert "reboot -f returned rc=4 -- the machine is still on (after 7s)" in log, log


def test_an_unreadable_clock_says_a_question_mark_not_a_number(tmp_path):
    log = _run(tmp_path, "sync() { return 0; }; poweroff() { return 1; }; safe_poweroff job", NO_CLOCK)
    assert "sync rc=0 after ?s" in log and "(after ?s)" in log, log
    assert not re.search(r"after \d+s", log), log
