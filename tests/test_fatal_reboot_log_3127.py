"""#3127 (B-SYS-07): the agent's fatal reboot (`die_local`, common.sh) says what its sync and reboot did.

The fail-safe reboot ran a bare `sync` and `reboot -f`: a sync that failed or took a minute, and a `reboot -f` that came
back (a machine that is still on, in the loop the server's menu budget is there to break, #75), left no line. Now the log has
`fatal: sync rc=N after Ns` and, only when reboot came back, `fatal: reboot -f returned rc=N ... (after Ns)` -- the same
words the other power paths use (poweroff.sh, #4450). A clock that cannot be read says `?`, never a made-up number.
What the function does is the same: it still returns reboot's own code.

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


def _run(tmp_path, body: str, clock: str = CLOCK):
    run = tmp_path / "run"
    run.mkdir()
    script = (f"export PATH=/usr/bin:$PATH RUN_DIR={shlex.quote(posix(run))} IMAGESRV_TEST=0; "
              f". {shlex.quote(posix(AGENT / 'lib/core/common.sh'))}; {clock}"
              f"sleep() {{ :; }}; {body}")
    proc = subprocess.run([BASH, "-c", script], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    return (run / "agent.log").read_text(encoding="utf-8"), proc.stdout.strip().splitlines()[-1]


def test_a_reboot_that_came_back_says_sync_rc_reboot_rc_and_seconds(tmp_path):
    log, last = _run(tmp_path, 'sync() { return 5; }; reboot() { return 4; }; die_local "no network"; echo "rc=$?"')
    assert "fatal: sync rc=5 after 7s" in log, log
    assert "fatal: reboot -f returned rc=4 -- the machine is still on (after 7s)" in log, log
    assert last == "rc=4"                                                   # the function still answers with reboot's code


def test_a_sync_that_worked_and_a_reboot_that_took_the_machine_say_only_the_sync(tmp_path):
    log, _ = _run(tmp_path, 'sync() { return 0; }; reboot() { exit 0; }; die_local "no network"')
    assert "fatal: sync rc=0 after 7s" in log, log
    assert "returned" not in log, log                                       # reboot never came back: nothing to say after it


def test_an_unreadable_clock_says_a_question_mark_not_a_number(tmp_path):
    log, _ = _run(tmp_path, 'sync() { return 0; }; reboot() { return 1; }; die_local "no network"', NO_CLOCK)
    assert "fatal: sync rc=0 after ?s" in log and "(after ?s)" in log, log
    assert not re.search(r"after \d+s", log), log
