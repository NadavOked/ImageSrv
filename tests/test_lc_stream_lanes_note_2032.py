"""#2032 -- what the local clone SAYS about how it reads the source must be what it DOES.

The first slice (``lc_stream_note``, lctune.sh, run at ``lc_tune_begin``) records ``shared|...`` in ``$LC/run/stream`` and
in the log: "this build also reads it once for every target". Then the lanes arrived (lclane.sh): a source that is not
mechanical with two targets or more is read once PER target. Nobody changed the record, so on exactly the runs the metal
measurement (#2032 B) compares -- an SSD source, lanes -- the file the report reads said ``shared``, and the log said the
opposite of what ran (principle 5: a record that says something else than what happened is not evidence).

``lc_readers`` (lclane.sh) is where the choice is made, so it is where the record is corrected: ``lanes|<why>``.

Negative control: lclane.sh and lctune.sh back at origin/main -> the SSD/two-target and the forced-each cases keep
``shared|``, and the log still says "reads it once for every target".
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, posix
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")))


def _decide(tmp_path: Path, rotational: str | None, targets: str = "sda sdb", **env) -> tuple[str, str, str]:
    """The agent's own order: lc_tune_begin (writes the first record), then lc_readers (the choice).
    Returns (the record in $LC/run/stream, the log, LC_MODE)."""
    q = tmp_path / "sys" / "block" / "sdc" / "queue"; q.mkdir(parents=True)
    if rotational is not None:
        (q / "rotational").write_text(rotational, newline="\n")
    inv = f'printf "%s\n" {rotational.strip()!r} > "$LC/inv/sdc.rot"; ' if rotational is not None else ""
    out = run(tmp_path, 'LC="$RUN_DIR/lc"; mkdir -p "$LC/inv" "$LC/run"; export LOG_FILE="$RUN_DIR/agent.log"; ' + inv +
              f'lc_tune_begin sdc {targets} > /dev/null; lc_readers sdc $(echo {targets} | wc -w); echo "mode=$LC_MODE"',
              SYSROOT=posix(tmp_path), **env)
    assert out.returncode == 0, out.stderr
    mode = next(l for l in out.stdout.splitlines() if l.startswith("mode=")).split("=")[1]
    kept = (tmp_path / "run" / "lc" / "run" / "stream").read_text(encoding="utf-8")
    return kept, (tmp_path / "run" / "agent.log").read_text(encoding="utf-8"), mode


def test_an_ssd_source_with_two_targets_is_recorded_as_lanes(tmp_path):
    kept, log, mode = _decide(tmp_path, "0\n")
    assert mode == "each", log
    assert kept.startswith("lanes|"), kept
    assert "sdc" in kept and "rotational=0" in kept and "2" in kept, kept   # which source, why, how many readers


def test_the_log_does_not_say_one_read_for_every_target_when_each_target_reads(tmp_path):
    _, log, mode = _decide(tmp_path, "0\n")
    assert mode == "each", log
    assert "reads it once for every target" not in log, log


def test_a_forced_each_on_a_mechanical_source_is_recorded_as_lanes_with_the_force(tmp_path):
    """The measurement knob (LC_READERS=each) is what #2032 B runs on a HDD: the record must say lanes, and why."""
    kept, log, mode = _decide(tmp_path, "1\n", LC_READERS="each")
    assert mode == "each", log
    assert kept.startswith("lanes|") and "LC_READERS=each" in kept, kept


@pytest.mark.parametrize("rot,targets,env", [
    ("1\n", "sda sdb", {}),                          # a HDD: one shared stream, as before
    ("0\n", "sda", {}),                              # one target: nothing to separate
    (None, "sda sdb", {}),                           # not read is not "an SSD" (principle 5)
    ("0\n", "sda sdb", {"LC_READERS": "shared"}),    # forced shared
])
def test_every_other_case_stays_recorded_as_shared(tmp_path, rot, targets, env):
    kept, log, mode = _decide(tmp_path, rot, targets, **env)
    assert mode == "shared", log
    assert kept.startswith("shared|"), kept
