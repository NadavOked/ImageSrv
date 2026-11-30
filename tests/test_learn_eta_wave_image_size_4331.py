"""#4331 (K16): the history of a wave counts only when its image was of a similar size to the one forecast.

28/11, LabRoot: K16 forecast 27 minutes for a wave of 7.5GB that took 3. Its history was the waves of 26/11 on an
18.5GB image, where a slow drive (50MB/s) finished its tail over HTTP some 21 minutes after the first pass:
`fixed_s` = total - first pass = 1430s, taken as a constant. The tail grows with the image (and the drive), so it
is not a number that travels to another image size. `SIZE_RATIO` (2): a sample counts when the bytes written per
drawer are within a factor of 2 of the image forecast, either way; a machine with no such sample is `no_history`
(never a number from a different image), as with a different number of drawers (#1842) or cloners (#3572).

Negative control: see the PR body.
"""

from __future__ import annotations

import pytest

from server import db
from server.learn import eta as learn_eta

from test_learn_eta_1843 import GB, MAC, _drives, _wave

BIG = 18_545_476_822          # the image of 26/11 (brain_decisions id 21845)
SMALL = 7_516_389_888         # the image of 28/11 (id 24137)


def _one(written: int) -> dict:
    return {MAC: {"drawers": 1, "done": 1, "written_bytes": written}}


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def test_a_tail_of_a_big_image_is_not_taken_by_a_wave_of_a_small_one(conn):
    # 26/11: 18.5GB, first pass 400s, the slow drive finishes 1430s later
    _wave(conn, _one(BIG), wall=400, total=1830)
    got = learn_eta.wave(conn, _drives(MAC, 1), SMALL)
    assert got["seconds"] is None and got["why"] == "no_history" and got["missing"] == [MAC], got


def test_a_tail_of_a_small_image_is_not_taken_by_a_wave_of_a_big_one(conn):
    _wave(conn, _one(SMALL), wall=100, total=160)
    got = learn_eta.wave(conn, _drives(MAC, 1), BIG)
    assert got["seconds"] is None and got["why"] == "no_history", got


def test_waves_of_a_similar_image_size_still_give_the_estimate(conn):
    """Guard (passes in both states): 18.5GB history, 12GB forecast (a factor of 1.5)."""
    _wave(conn, _one(BIG), wall=400, total=500)
    got = learn_eta.wave(conn, _drives(MAC, 1), 12 * GB)
    assert got["why"] is None
    (machine,) = got["machines"]
    assert machine["fixed_s"] == 100 and machine["waves"] == 1, got


def test_the_old_big_wave_does_not_hide_the_comparable_ones_behind_it(conn):
    """The window (WINDOW=5 newest) is filled with comparable waves only: a newer incomparable wave is skipped,
    not counted against the window."""
    for _ in range(2):
        _wave(conn, _one(SMALL), wall=100, total=140)           # 75MB/s, fixed 40s
    for _ in range(learn_eta.WINDOW):
        _wave(conn, _one(BIG), wall=400, total=1830)            # newer, a long tail
    got = learn_eta.wave(conn, _drives(MAC, 1), SMALL)
    assert got["why"] is None, got
    (machine,) = got["machines"]
    assert machine["waves"] == 2 and machine["fixed_s"] == 40, got
    assert got["seconds"] == 40 + 100, got


@pytest.mark.parametrize("image, ok", [
    pytest.param(10 * GB, True, id="exactly-half"),
    pytest.param(10 * GB - 1, False, id="just-under-half"),
    pytest.param(40 * GB, True, id="exactly-double"),
    pytest.param(40 * GB + 1, False, id="just-over-double"),
])
def test_the_limit_is_a_factor_of_two_and_includes_the_edge(conn, image, ok):
    _wave(conn, _one(20 * GB), wall=400, total=500)
    got = learn_eta.wave(conn, _drives(MAC, 1), image)
    assert (got["why"] is None) is ok, got


def test_the_brain_records_no_forecast_instead_of_the_inflated_one(conn):
    """K16 on the wave of 28/11: history of the big image only, so UNPREDICTED, not 27 minutes."""
    from server.brain import memory, veto, timeforecast
    veto.forget()
    try:
        _wave(conn, _one(BIG), wall=400, total=1830)
        timeforecast.started(conn, "ses_new", _drives(MAC, 1), SMALL, now=1_700_000_000.0)
        [d] = memory.decisions(conn, rule="K16", limit=5)
    finally:
        veto.forget()
    assert d["verdict"] == "UNPREDICTED" and d["predicted"] is None, d
    assert "גודל אימג' דומה" in d["reason"], d["reason"]
