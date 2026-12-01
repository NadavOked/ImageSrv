"""#3122 (B-FIL-05) -- a tune that could not record its lock owner says so in the agent log.

`_rb_lock` wrote the owner's pid into `beep.lock/pid` with `|| :`. A pid that could not be written
leaves a lock that `_rb_unlock` will not release (it releases only a lock whose pid is its own) and
a waiter cannot judge: both then wait out BEEP_LOCK_WAIT_S, and nothing named why. The tune still
plays (a speaker is never a reason to stop); the log now has one line for the lock.
"""

from __future__ import annotations

from test_beeps_2067 import expected, frequencies, log_lines, prelude, run_ash

import test_beeps_2067  # noqa: F401  -- the module's pytestmark (busybox, POSIX) is applied below

pytestmark = test_beeps_2067.pytestmark


def test_a_pid_that_cannot_be_written_is_one_log_line_and_the_tune_still_plays(tmp_path):
    run_ash(prelude(tmp_path) + """
        # A directory named pid inside the fresh lock: the redirection into it fails, even as root.
        mkdir() { command mkdir "$@" && command mkdir "$RUN_DIR/beep.lock/pid"; }
        event_beep failure; wait
    """, timeout=10)
    assert frequencies(tmp_path) == expected("failure")
    assert "beep failure: the speaker lock's owner pid was not written -- the lock outlives this tune" in log_lines(tmp_path)


def test_a_pid_that_was_written_says_nothing(tmp_path):
    run_ash(prelude(tmp_path) + "event_beep failure; wait", timeout=10)
    assert frequencies(tmp_path) == expected("failure")
    assert not any("owner pid" in line for line in log_lines(tmp_path))
    assert not (tmp_path / "beep.lock").exists()
