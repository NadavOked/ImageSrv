"""#3950: the public `tests` run is split into eight shards per Python, not four.

On 20/11 shard 3/4 (3.13) hit the 60 minute wall at 88% (run 44788746976); the run before it took 43:37.
A gate that fails only on time costs an hour per rerun. `test_ci_shard_2952.py` keeps the number of shards
equal in the matrix, `--ci-shard` and the merge; this file keeps the NUMBER itself, on the weights that
`tools/git/ci_shard.py` really deals with (`ci_shard_weights.json`, measured on run 45399911184, 24/11).

What it does NOT claim: one file, `test_gui_takes_the_verdict_3666.py`, weighs ~2,300 s on a worker
(3,036 s on 3.13), so more shards shorten the other shards and not the one that holds it (#4152).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SHARD = REPO / "tools" / "git" / "ci_shard.py"   # a file named whole: ci_shard.py is [public], the directory is not (#646)
sys.path.insert(0, str(SHARD.parent))

import ci_shard  # noqa: E402

MIN_SHARDS = 8
#: planned wall per shard on the measured weights (ci_shard_weights.json, 4 workers, serial phase included), computed with ci_shard.plan:
#: four shards ~1,916 s; six ~1,769 s (over the ceiling, so six was not enough); seven ~1,516 s; eight ~1,327 s.
PLANNED_WALL_CEILING_S = 1400


def _shards_in(workflow: str) -> int:
    text = (REPO / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    matrix = re.findall(r"^\s+shard: \[([\d, ]+)\]$", text, re.MULTILINE)
    assert len(matrix) == 1, f"{workflow}: one shard matrix"
    return len(matrix[0].split(","))


def test_the_public_tests_run_has_at_least_eight_shards():
    assert _shards_in("tests.yml") >= MIN_SHARDS


def test_no_shard_of_the_plan_carries_more_than_the_ceiling_of_wall_time():
    files, serial_s, workers = ci_shard._weights()
    n = _shards_in("tests.yml")
    placed = ci_shard.plan(files, serial_s, workers, n)
    load = [0.0] * n
    load[0] = serial_s * workers                       # shard 1 also runs the serial phase
    for name, k in placed.items():
        load[k - 1] += files[name]
    wall = [round(x / workers) for x in load]
    assert max(wall) <= PLANNED_WALL_CEILING_S, (n, wall)
