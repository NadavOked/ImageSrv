"""#4728 -- K3 (`DRAWER_HOLD`): `T_redo` is the wave as it was measured, not the stream's nominal rate, and both sides cover the same work.

In enforce the brain wrote `DROP` ("completing is slower than writing again") on three runs whose completion then ended fine, every
disk whole (c931638ec, lab-B, 03/12). Rows of `brain_decisions`: `T_continue` 130 / 114 / 70 s against `T_redo` 69-70 s, a constant
(the whole image at the nominal stream rate), while a whole wave of the same runs took 165-205 s (loss, repair passes). The two sides
also covered different work: `T_continue` includes the partitions after this one, `T_redo` stopped at the image.

What is checked: (1) the engine hands the brain the wave's measured pace (seconds since the wave began, chunks sent) and the brain
replays the three rows as CONTINUE; (2) without the measurement `T_redo` is what it was (the guard: an over-broad "fix" that rejects
every DROP fails it); (3) a drive that really is slower than the whole wave is still DROP; (4) the rest of the wave counts on the redo
side too.

Negative control: (1) goes through the real engine and the real brain, so on the old code it fails on the verdict (`DROP`, not
`CONTINUE`), not on an import.
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import drawerhold as H, memory

from test_chunksend_2533 import SID, rig, wait_for   # noqa: F401 -- rig is a fixture
from test_chunksend_2533 import _fetching_count, _one_machine_left_to_fetch

# the three `DROP` rows of the issue: (wave seconds before the fetch, seconds the fetch ran, T_continue as the brain wrote it)
ROWS = [(190, 87, 130), (180, 76, 114), (175, 47, 70)]


def _evidence(row, key):
    return next(float(item.split("=", 1)[1]) for item in row["evidence"] if item.startswith(key + "="))


@pytest.mark.parametrize("wave_s,fetch_s,t_continue", ROWS)
def test_replay_of_the_issue_rows_through_the_engine_the_completion_continues(rig, tmp_path, wave_s, fetch_s, t_continue):
    """(neg) One chunk wave of 10 chunks; `c` has 3 left and grew 2 in `fetch_s` seconds (T_continue = 1.5 x fetch_s, the issue's number)
    while the wave as a whole has taken `wave_s` (10 chunks in that time: a rewrite is the same). A completion shorter than a rewrite
    CONTINUES; the old `T_redo` (the image at the nominal rate, ~0 s here) said DROP."""
    conn = db.connect(tmp_path / "imagesrv.db")
    conn.execute("PRAGMA foreign_keys = OFF")
    hold = H.DrawerHold(conn, mode_fn=lambda: "shadow", hold=lambda: "on")
    hold.gap(SID, 0.0)                                         # the overhead per partition was measured: 0 s
    engine = _one_machine_left_to_fetch(rig)
    engine.drawer_hold, engine.drawer_held = hold.evaluate, hold.executed
    with engine._lock:                                         # the clock the lab ran: the wave began wave_s ago, the fetch fetch_s ago
        engine._wave.began -= wave_s + fetch_s
        engine._wave.fetching[(3, "c")][0] -= fetch_s
    assert _fetching_count(rig, 7, ((0, 6),), received=2) == {"ok": True, "action": "wait"}
    (row,) = [d for d in memory.decisions(conn, rule="K3", limit=20) if d["action"] == "DRAWER_HOLD"]
    assert abs(_evidence(row, "t_continue_s") - t_continue) <= 1.5, row["evidence"]
    assert row["verdict"] == "CONTINUE", (row["verdict"], row["evidence"])
    assert _evidence(row, "t_redo_s") == pytest.approx(wave_s, abs=1.5), row["evidence"]
    assert rig.named("chunk_disk_failed") == [], rig.named("chunk_disk_failed")


# --- the pure judgment ----------------------------------------------------------------------------------------------

IMG = dict(chunks_total=10, zbytes_total=10, bits=700 * 10 ** 6, parts=1)


def _judge(**over):
    base = dict(remaining=3, grown=2, received=None, elapsed_s=87.0, later_chunks=0, overhead_s=0.0, **IMG)
    return H.judge(**{**base, **over})


def test_without_the_wave_measurement_t_redo_is_what_it_was_and_the_drop_stands():
    """The guard (passes before and after): a caller that gives no wave pace gets the old `T_redo`; 130 s against ~0 s is a DROP."""
    j = _judge()
    assert j.verdict == H.DROP and j.t_continue_s == pytest.approx(130.5) and j.t_redo_s < 1, j
    assert not any(item.startswith("wave_") for item in j.evidence)


def test_a_drive_slower_than_the_whole_wave_is_still_a_drop():
    """The guard against a fix that never drops: 10 chunks took 190 s, so a rewrite is 190 s; a completion of 3 chunks at 0.005 a second
    (600 s) is longer than that."""
    j = _judge(grown=1, elapsed_s=200.0, wave_s=190.0, wave_chunks=10)
    assert j.t_continue_s == pytest.approx(600.0) and j.t_redo_s == pytest.approx(190.0) and j.verdict == H.DROP, j


def test_the_rest_of_the_wave_is_on_the_redo_side_too():
    """Same work on both sides. The partition is the first of two (10 chunks each), 100 s in: the wave's pace is 0.1 chunk a second.
    Completing: 3 left + 10 in the partition after = 13 chunks at 2 in 40 s = 260 s. Rewriting: the 10 chunks of this wave still to go,
    and then the 20 of the next one = 300 s. CONTINUE; counting only the next wave (200 s) it would be a DROP."""
    j = _judge(chunks_total=20, parts=2, later_chunks=10, remaining=3, grown=2, elapsed_s=40.0, wave_s=100.0, wave_chunks=10)
    assert j.t_continue_s == pytest.approx(260.0) and j.t_redo_s == pytest.approx(300.0) and j.verdict == H.CONTINUE, j
    assert "wave_rate_chunks_s=0.10" in j.evidence and "t_redo_wave_s=300" in j.evidence


@pytest.mark.parametrize("bad", [(None, 10), (100.0, None), (0, 10), (100.0, 0), (float("nan"), 10), (-1.0, 10), (True, 10)])
def test_a_wave_pace_that_was_not_measured_does_not_lower_or_raise_anything(bad):
    """Principle 5: no usable pace = the old `T_redo`, and the evidence does not claim a wave rate."""
    j = _judge(wave_s=bad[0], wave_chunks=bad[1])
    assert j.t_redo_s < 1 and not any(item.startswith("wave_") for item in j.evidence), j
