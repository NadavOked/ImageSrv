"""#3996 (metal 22/11, cloner 1): on "how do you want to start the computer?" Enter took a few seconds to show its answer.

The agent now hears the click within a fifth of a second (``lc_boot_nap``, test_boot_choice_3996.py), but what the
person sees is the kiosk's *state file*, and ``cloner_gui_state_loop`` wrote it once, then waited its whole second
(ten ticks of 0.1 s) unless a disk event ended the wait. So the agent's answer -- the boot choice turning into the
local clone screen, the count stopping, the copy's phase changing -- reached the glass up to a second late, on top of
the time one ``lc_gui_state`` takes on a slow cloner.

The loop's wait now also ends when the agent's own turn changes (``lc_gui_sig``: screen, count state, phase). Not
every tick of a copy: those three change a handful of times per session, so the loop does not turn into a spin.

The test drives the real loop with ``lc_gui_state`` replaced by a stub that stamps the time, and turns the file from
outside 0.3 s into the wait: it measures when the next pass begins, not how fast the machine is.
"""

from __future__ import annotations

import pytest
from native import requires_native
from test_agent import AGENT, BASH, posix
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH))


def _gaps(tmp_path, turn: str) -> list[float]:
    """Seconds between pass 1 and pass 2 and pass 2 and 3 of the loop; ``turn`` runs in the background 0.3 s in."""
    gui, lc, passes = tmp_path / "gui", tmp_path / "lc", tmp_path / "passes"
    gui.mkdir()
    lc.mkdir()
    (lc / "screen").write_text("boot\n")
    (lc / "boot").write_text("0|0\n")
    (lc / "phase").write_text("idle\n")
    run_sh(f"""export RUN_DIR={posix(tmp_path)!r} GUI_DIR={posix(gui)!r} LC={posix(lc)!r}
. {posix(AGENT)}/lib/localclone/lcgui.sh
. {posix(AGENT)}/lib/gui/clonergui.sh
n=0; lc_gui_state() {{ n=$((n+1)); echo "pass $n $(date +%s%N)" >> {posix(passes)!r}; [ $n -lt 3 ] || exit 0; }}
( sleep 0.3; {turn} ) &
cloner_gui_state_loop
""", timeout=20)
    t = [int(line.split()[2]) / 1e9 for line in passes.read_text().splitlines()]
    assert len(t) == 3, t
    return [t[1] - t[0], t[2] - t[1]]


@pytest.mark.parametrize("turn", [
    'echo local > "$LC/screen"',      # the boot choice taken: the local clone screen
    'echo "0|1" > "$LC/boot"',        # the count stopped by a touch
    'echo copying > "$LC/phase"',     # the copy's phase
], ids=["screen", "count", "phase"])
def test_the_agents_turn_ends_the_states_wait_at_once(tmp_path, turn):
    first, _ = _gaps(tmp_path, turn)
    assert first < 0.8, f"{first:.2f}s -- the agent's turn did not cut the 1 s wait (before #3996: a whole second)"


def test_with_nothing_turned_the_loop_still_takes_its_second(tmp_path):
    first, _ = _gaps(tmp_path, ':')
    assert first >= 0.9, f"{first:.2f}s -- the loop spins when nothing changed"
