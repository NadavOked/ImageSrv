"""#1569 case 13: a finished task on a machine that could not arm Wake-on-LAN.

The build machine's capture / direct send ends in finish_and_stop and then
task_done_stays_on. The text it echoes goes to the tty, which the live GUI
hides (owner 17/10: no text screen). The GUI says what is in power.fail, as a
toast on every screen (guistate.sh gui_hello_state) -- and a WoL refusal wrote
nothing there on this path, so the screen showed "done" and never why the
machine stayed on. The poweroff-came-back case already writes power.fail
(safe_poweroff); these tests hold both.
"""
from __future__ import annotations

from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, posix
from test_local_clone_agent import LIB, run

pytestmark = requires_native(("bash", BASH))

FAKE = ('export SYSROOT="$RUN_DIR/sys" DEVROOT="$RUN_DIR/dev"; mkdir -p "$SYSROOT" "$DEVROOT"; '
        'mkdir -p "$LC" "$RUN_DIR/gui"; GUI_DIR="$RUN_DIR/gui"; ')


def _end_of_task(tmp_path: Path, arm_rc: int) -> str:
    """The real finish_and_stop + task_done_stays_on (a build machine, no
    after-task file), then what the live GUI would be handed."""
    out = run(tmp_path, FAKE + f'. {posix(LIB)}/task.sh; ui_clear() {{ :; }}; ui_header() {{ :; }}; '
              f'arm_wol() {{ return {arm_rc}; }}; send_hello() {{ :; }}; sync() {{ :; }}; poweroff() {{ return 0; }}; '
              'export LOG_FILE="$RUN_DIR/agent.log" D_ROLE=build AFTER_TASK_FILE=/nonexistent/after-task; '
              'finish_and_stop; task_done_stays_on "Capture complete." > /dev/null; '
              'echo "why=$POWEROFF_WHY"; gui_hello_state',
              IMAGESRV_TEST="0")
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_a_wol_refusal_at_the_end_of_a_task_is_a_toast_on_the_gui(tmp_path):
    out = _end_of_task(tmp_path, arm_rc=1)
    assert "why=wol" in out, out
    toasts = [line for line in out.splitlines() if line.startswith("toast=")]
    assert toasts, out
    assert "לא כובה" in toasts[0] and "Wake-on-LAN" in toasts[0], toasts


def test_a_poweroff_that_came_back_keeps_its_own_toast_not_the_wol_one(tmp_path):
    out = _end_of_task(tmp_path, arm_rc=0)
    assert "why=poweroff" in out, out
    toasts = [line for line in out.splitlines() if line.startswith("toast=")]
    assert toasts and "rc=0" in toasts[0] and "Wake-on-LAN" not in toasts[0], toasts
