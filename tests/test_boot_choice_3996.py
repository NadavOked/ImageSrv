"""#3996 (metal 22/11, cloner 1): on "how do you want to start the computer?" the arrows moved at once and
Enter did nothing for a few seconds.

Two things the agent side can say about it, and both are checked here:

1. ``lc_boot_choice`` slept a whole second between two looks at ``boot.decision`` -- the answer a click leaves
   there. ``lc_boot_nap`` (lcwait.sh) now sleeps that second in fifths and stops the moment a decision is there.
   The test replaces ``sleep`` with a function that records what it was asked and leaves the decision on its
   first call, so it measures what the loop asks for, not how loaded the machine is.
2. A click the bridge does not take (``lc_gui_dispatch``: the screen is not the boot choice yet, or one disk
   only) returned 1 and said nothing. It now writes the screen and ``boot.local`` it saw in the log -- the line
   a metal run needs to tell "refused" from "slow".

What stays open on #3996 (not written here): the GUI's own state refresh (about a second, cloner_gui_state_loop),
a visibly grey "local clone" card while it cannot be taken (a design change: needs a mockup), and a metal run.
"""

from __future__ import annotations

from native import requires_native
from test_cloner_pull_agent import BOOT, TRY, run
from test_cloner_gui import BASH

pytestmark = requires_native(("bash", BASH))


def test_the_choice_is_heard_within_a_fifth_of_a_second_not_a_whole_one(tmp_path):
    out = run(tmp_path, BOOT + 'local_clone_arm; attended_start() { :; }; : > "$RUN_DIR/slept"; '
              'sleep() { echo "$1" >> "$RUN_DIR/slept"; echo server > "$LC/boot.decision"; }; '
              'LC_PAUSED=1; lc_boot_choice; echo "choice=$LC_CHOICE"; echo "slept=$(tr "\\n" " " < "$RUN_DIR/slept")"; '
              'kill $_gui_pid', LC_BOOT_S="20")
    assert out.returncode == 0, out.stderr
    assert "choice=server" in out.stdout, out.stdout
    slept = next(l for l in out.stdout.splitlines() if l.startswith("slept=")).split("=", 1)[1].split()
    assert slept and all(float(s) <= 0.2 for s in slept), slept   # before: one `sleep 1`


def test_a_busybox_that_refuses_a_fraction_still_takes_the_whole_second_once(tmp_path):
    out = run(tmp_path, BOOT + 'local_clone_arm; attended_start() { :; }; : > "$RUN_DIR/slept"; '
              'sleep() { echo "$1" >> "$RUN_DIR/slept"; case "$1" in 1) echo server > "$LC/boot.decision" ;; *) return 1 ;; esac; }; '
              'LC_PAUSED=1; lc_boot_choice; echo "slept=$(tr "\\n" " " < "$RUN_DIR/slept")"; kill $_gui_pid', LC_BOOT_S="20")
    assert out.returncode == 0, out.stderr
    assert "slept=0.2 1 " in out.stdout, out.stdout


def test_a_boot_click_that_is_refused_says_why_in_the_log(tmp_path):
    out = run(tmp_path, TRY + 'mkdir -p "$LC"; echo 0 > "$LC/boot.local"; echo boot > "$LC/screen"; try boot-local; '
              'echo none > "$LC/screen"; try boot-server; echo boot > "$LC/screen"; try boot-server')
    lines = out.stdout.splitlines()
    assert "refused boot-local" in lines and "refused boot-server" in lines and "ok boot-server" in lines, lines
    assert any("'boot-local' from the screen was refused -- screen='boot' boot.local='0'" in l for l in lines), lines
    assert any("'boot-server' from the screen was refused -- screen='none' boot.local='0'" in l for l in lines), lines
