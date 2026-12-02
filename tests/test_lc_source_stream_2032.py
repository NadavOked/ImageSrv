"""#2032 (Nadav 22/10), first slice -- the local clone says how it reads the SOURCE, by what the source is.

One read of the source feeds every target (fanout), so the slowest target sets the pace for all. That is
the right way for a mechanical (HDD) source, where several readers would seek and slow every one; the
issue asks that the choice be automatic and written in the log. The evidence is ``$LC/inv/<dev>.rot``
(``lc_inv_disk``, from ``queue/rotational``): 1 = mechanical, 0 = not, and anything else is "not read" --
which is not "not mechanical" (principle 5): it is said so, and the source stays on the single read.

The choice is in the log (one line per copy) and in ``$LC/run/stream`` (``shared|<why>``), so a later
reader -- the screen, the metal run's report -- has one place to ask.

**Negative control:** the call in ``lc_tune_begin`` (``lctune.sh``) removed -> no line, no file.
"""

from __future__ import annotations

import shutil

import pytest

from native import requires_native
from test_cloner_gui import BASH
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")))

PRE = 'LC="$RUN_DIR/lc"; mkdir -p "$LC/inv" "$LC/run"; export LOG_FILE="$RUN_DIR/agent.log"; '


def _begin(tmp_path, rot: str | None, targets: str = "sda sdb") -> tuple[str, str]:
    """Runs lc_tune_begin for source sdc; returns (the log's stream line, the $LC/run/stream file)."""
    stage = PRE + (f"printf '%s\\n' {rot!r} > \"$LC/inv/sdc.rot\"; " if rot is not None else "")
    out = run(tmp_path, stage + f"lc_tune_begin sdc {targets} > /dev/null; true")
    assert out.returncode == 0, out.stderr
    log = (tmp_path / "run" / "agent.log").read_text(encoding="utf-8")
    line = [l for l in log.splitlines() if "local clone stream:" in l]
    assert len(line) == 1, log
    return line[0], (tmp_path / "run" / "lc" / "run" / "stream").read_text(encoding="utf-8")


def test_a_mechanical_source_is_said_to_be_one_read_at_the_slowest_pace(tmp_path):
    line, kept = _begin(tmp_path, "1")
    assert "source sdc is mechanical (rotational=1)" in line and "slowest one's pace" in line, line
    assert "(2 target(s))" in line, line
    assert kept.startswith("shared|source sdc is mechanical"), kept


def test_a_source_that_is_not_mechanical_is_said_so(tmp_path):
    line, kept = _begin(tmp_path, "0")
    assert "source sdc is not mechanical (rotational=0)" in line, line
    assert kept.startswith("shared|source sdc is not mechanical"), kept


@pytest.mark.parametrize("rot,shown", [(None, "no file"), ("", "no file"), ("x", "x"), ("2", "2")])
def test_a_source_that_was_not_read_is_not_taken_for_a_ssd(tmp_path, rot, shown):
    """Not read is a third state: said as such, and the source stays on the single read."""
    line, kept = _begin(tmp_path, rot)
    assert f"rotational not read ({shown})" in line, line
    assert "not mechanical" not in line, line
    assert kept.startswith("shared|source sdc: rotational not read"), kept


def test_the_count_is_the_targets_of_this_copy(tmp_path):
    line, _ = _begin(tmp_path, "1", targets="sda")
    assert line.endswith("(1 target(s))"), line
