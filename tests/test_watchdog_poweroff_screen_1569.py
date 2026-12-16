"""#1569 cases 14 and 15: two silent exits get a sentence on the screen.

15. The watchdog reboots a cloner after 10 minutes without agent progress; it only wrote to stderr, so the reset looked
    like a crash. watchdog_reboot now draws the one failure screen (failscreen.sh) first -- and never lets it delay the reboot.
14. safe_poweroff syncs before it powers off (seconds on a dying disk); every screen says "מכבה את המחשב…" (the words
    restore and local clone already use) as the toast, until the poweroff comes back (power.fail replaces it).
"""

from __future__ import annotations

import subprocess
import time

from native import requires_native
from test_agent import AGENT, BASH
from test_cloner_gui import posix
from test_lc_poweroff_1483 import FAKE
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))


def _wd(tmp_path, body):
    prefix = f'''
        RUN_DIR={posix(tmp_path)!r}
        WATCHDOG_UPTIME="$RUN_DIR/uptime"
        . {posix(AGENT)!r}/lib/core/watchdog.sh
        reboot() {{ echo "REBOOT $*"; exit 0; }}
        watchdog_log_send() {{ :; }}
        WD_SHOW_S=0
    '''
    t0 = time.monotonic()
    out = subprocess.run([BASH, "--posix", "-c", prefix + body], stdin=subprocess.DEVNULL,
                         capture_output=True, text=True, timeout=20)
    return out, time.monotonic() - t0


# --- 15 ---------------------------------------------------------------------------------

def test_the_watchdog_says_why_on_the_failure_screen_before_it_reboots(tmp_path):
    out, _ = _wd(tmp_path, '''
        WD_SHOW_S=1   # not 0: the drawer runs in the background and is killed when the hold ends, so with 0 it may not have written yet
        fail_screen() { echo "SCREEN $1: $2" >> "$RUN_DIR/calls"; }
        watchdog_reboot
    ''')
    assert out.returncode == 0, out.stderr
    assert "REBOOT -f" in out.stdout
    assert (tmp_path / "calls").read_text().strip() == "SCREEN fatal: no agent progress for 600s"


def test_a_screen_that_hangs_does_not_hold_the_reboot(tmp_path):
    out, took = _wd(tmp_path, '''
        WD_SHOW_S=1
        fail_screen() { while :; do :; done; }
        watchdog_reboot
    ''')
    assert "REBOOT -f" in out.stdout, out.stderr
    assert took < 10, took


def test_no_screen_libraries_still_reboots_and_says_so(tmp_path):
    out, _ = _wd(tmp_path, 'watchdog_reboot')
    assert "REBOOT -f" in out.stdout
    assert "no failure screen available" in out.stderr


def test_the_screen_has_a_hebrew_sentence_for_the_watchdog_line(tmp_path):
    out = subprocess.run([BASH, "-c", f'. {posix(AGENT)!r}/lib/gui/failscreen.sh; '
                          'fail_fatal_he "watchdog: no agent progress for 600s"'],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    assert "10 דקות" in out.stdout and "אין לו הסבר" not in out.stdout, out.stdout


# --- 14 ---------------------------------------------------------------------------------

def test_every_screen_says_powering_off_while_the_sync_runs_and_not_after_a_refusal(tmp_path):
    out = run(tmp_path, FAKE + 'arm_wol() { return 0; }; export LOG_FILE="$RUN_DIR/agent.log"; '
              'sync() { gui_hello_state | grep ^toast=; }; poweroff() { return 0; }; '
              'safe_poweroff t; echo "--- after"; gui_hello_state | grep ^toast=', IMAGESRV_TEST="0")
    during, after = out.stdout.split("--- after", 1)
    assert "toast=מכבה את המחשב…" in during, out.stdout + out.stderr
    assert "מכבה את המחשב" not in after and "לא כובה" in after, after


def test_a_refused_wol_never_says_powering_off(tmp_path):
    out = run(tmp_path, FAKE + 'arm_wol() { return 1; }; send_hello() { :; }; export LOG_FILE="$RUN_DIR/agent.log"; '
              'safe_poweroff t; gui_hello_state | grep ^toast= || echo none', IMAGESRV_TEST="0")
    assert "none" in out.stdout and "מכבה" not in out.stdout, out.stdout
