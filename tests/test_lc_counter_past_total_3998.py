"""#3998 (metal 22/11, cloner 1, local clone to two disks): "copied 4.96 / 0.86 GB", and "100%" while the copy was
still running.

The total is the manifest's blocks in use (861 MB); the counter is what the copy actually read (4.95 GB). When the
counter is past the total by more than the stream's own headers, the two are not on one scale, and drawing
"4.96 / 0.86 GB" and 100% is a number we know is wrong. ``lc_gui_run`` (lcgui.sh) then sends the total as unknown
(``null``), the way it does for a partition that was not measured (#1440): the screen says "הסך לא ידוע", draws no
percent and no time left, and the counter is still shown.

What is NOT done here, stays open on #3998: why the two scales differ (needs the agent log of a metal run: nothing
was read remotely, the machine had no network), and a named stage with its own bar after the write (a frame:
needs a mockup).
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_cloner_gui import BASH
from test_local_clone_agent import run

pytestmark = requires_native(("bash", BASH))


def record(tmp_path, total: int | str, copied: int) -> list[str]:
    out = run(tmp_path, f'mkdir -p "$LC/run"; date +%s > "$LC/run/started"; echo sdc > "$LC/run/src"; '
              f'echo {total} > "$LC/run/total"; echo {copied} > "$LC/run/bytes.1"; lc_gui_run')
    assert out.returncode == 0, out.stderr
    line = next(l for l in out.stdout.splitlines() if l.startswith("lc_run="))
    return line.split("=", 1)[1].split("|")


def test_the_counter_the_photo_showed_does_not_come_with_the_total_it_was_compared_to(tmp_path):
    f = record(tmp_path, total=861_000_000, copied=4_960_000_000)
    assert f[1] == "null" and f[2] == "4960000000", f   # the total is not known; what was copied is still said


@pytest.mark.parametrize("copied", [0, 500_000_000, 861_000_000, 900_000_000, 861_000_000 + 861_000_000 // 20 + 67_108_864])
def test_a_counter_within_the_streams_own_headers_keeps_its_total(tmp_path, copied):
    f = record(tmp_path, total=861_000_000, copied=copied)
    assert f[1] == "861000000" and f[2] == str(copied), f


def test_one_byte_past_that_is_not_one_scale(tmp_path):
    f = record(tmp_path, total=861_000_000, copied=861_000_000 + 861_000_000 // 20 + 67_108_864 + 1)
    assert f[1] == "null", f


def test_an_unknown_total_stays_unknown(tmp_path):
    assert record(tmp_path, total="null", copied=5)[1] == "null"


def test_a_total_of_zero_is_a_number_not_unknown(tmp_path):
    assert record(tmp_path, total=0, copied=0)[1] == "0"
