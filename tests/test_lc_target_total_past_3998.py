"""#3998 (metal 22/11, cloner 1, local clone to two disks), slice 2: the TARGET rows said "100%" too.

Slice 1 (``test_lc_counter_past_total_3998.py``) sent ``lc_run``'s total as unknown when the counter was past it. The photo
also showed "the partition and both targets at 100%": each ``lc_tgt`` line carries its own copy of the run's total (field 8,
``$RUN_DIR/targets/<dev>/total``), and a target's row is drawn as ``bytes / total`` -- 4.95 GB written to each target against
a 0.86 GB total is "100%" and "writing partition 2" for as long as the copy runs. ``lc_gui_run`` now sends a target's total
as ``null`` (the screen draws its bytes in GB, no percent) when what was written to it is past that total by more than the
stream's own headers (5% and 64 MiB), the same rule as the run's.

Not done here (stays open on #3998): why the two scales differ (the agent log of a metal run), and the approved frame of
each stage.
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_cloner_gui import BASH
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))

HEADERS = 861_000_000 // 20 + 67_108_864   # the stream's own headers, as lc_gui_run allows them


def tgt_fields(tmp_path, total: int | str, written: int, dev: str = "sdb") -> list[str]:
    """The ``lc_tgt`` line of one target that was handed ``written`` bytes of a run whose total is ``total``."""
    out = run(tmp_path, f'mkdir -p "$LC/run" "$RUN_DIR/targets/{dev}"; date +%s > "$LC/run/started"; echo sda > "$LC/run/src"; '
              f'echo {dev} > "$LC/run/targets"; echo writing > "$RUN_DIR/targets/{dev}/state"; '
              f'echo {total} > "$RUN_DIR/targets/{dev}/total"; echo {written} > "$RUN_DIR/targets/{dev}/bytes.1"; lc_gui_run')
    assert out.returncode == 0, out.stderr
    line = next(l for l in out.stdout.splitlines() if l.startswith("lc_tgt="))
    return line.split("=", 1)[1].split("|")


def test_a_target_that_took_more_than_the_total_has_no_total_to_be_at_100_percent_of(tmp_path):
    f = tgt_fields(tmp_path, total=861_000_000, written=4_950_000_000)
    assert f[0] == "sdb" and f[2] == "4950000000", f   # what it took is still said
    assert f[7] == "null", f                            # the total is not known: no percent of it


@pytest.mark.parametrize("written", [0, 500_000_000, 861_000_000, 900_000_000, 861_000_000 + HEADERS])
def test_a_target_within_the_streams_own_headers_keeps_its_total(tmp_path, written):
    f = tgt_fields(tmp_path, total=861_000_000, written=written)
    assert f[7] == "861000000" and f[2] == str(written), f


def test_one_byte_past_that_is_not_one_scale(tmp_path):
    assert tgt_fields(tmp_path, total=861_000_000, written=861_000_000 + HEADERS + 1)[7] == "null"


def test_each_target_is_judged_on_its_own_bytes(tmp_path):
    """Two targets of one run: the one that is past the total loses it; the one still within keeps it."""
    out = run(tmp_path, 'mkdir -p "$LC/run" "$RUN_DIR/targets/sdb" "$RUN_DIR/targets/sdc"; date +%s > "$LC/run/started"; echo sda > "$LC/run/src"; '
              'printf "sdb\\nsdc\\n" > "$LC/run/targets"; for d in sdb sdc; do echo writing > "$RUN_DIR/targets/$d/state"; echo 861000000 > "$RUN_DIR/targets/$d/total"; done; '
              'echo 4950000000 > "$RUN_DIR/targets/sdb/bytes.1"; echo 300000000 > "$RUN_DIR/targets/sdc/bytes.1"; lc_gui_run')
    assert out.returncode == 0, out.stderr
    got = {l.split("=", 1)[1].split("|")[0]: l.split("=", 1)[1].split("|")[7] for l in out.stdout.splitlines() if l.startswith("lc_tgt=")}
    assert got == {"sdb": "null", "sdc": "861000000"}, got


@pytest.mark.parametrize("total", ["null", ""])
def test_an_unknown_total_stays_as_it_was(tmp_path, total):
    f = tgt_fields(tmp_path, total=total or "''", written=5)
    assert f[7] == (total or ""), f
