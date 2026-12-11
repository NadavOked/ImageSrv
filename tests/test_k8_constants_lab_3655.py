"""#3655: the opening constants of K8 that the lab's memory can speak for are checked against it, and the ones it cannot are said so.

Zeus 22/11 (on Nadav 14/11): the brain calibrates its thresholds from what it has learned; the opening constants stay only until there is a
measurement. 10/12: the brain's memory on LabRoot (`tests/k8_lab_evidence_1210.py`, read-only, 621 decisions on 184 waves, 15-30/11) was read for
all eight constants left in `chunk_rate`. It speaks for three: `WRITE_HELD_PERCENT`, `STALE_HOURS` and `BEHIND_PERMILLE`. For each, the observed
waves leave a gap on either side of the value and the value stays; this file replays every one of them through the real functions, so a
change of the constant that flips a recorded wave fails here, with its numbers, until someone re-reads the memory.

What this does NOT say: that the value is right for the college. Every wave is from one lab (a few drives, one SSD in most of them), and the
decisions were made BY these thresholds -- the gap shows how far the waves sit from the line, not that the line is where the drive's behaviour
changes. The other five (`LOSS_PERMILLE`, `CUT_PERCENT`, `STEP_MBPS`, `PROBE_DIFF_PERCENT`, `RELEASE_WAVES`) have no evidence of their own: see the
catalog items and the PR body.
"""

from __future__ import annotations

import datetime as dt

import pytest

import k8_lab_evidence_1210 as lab
from server.rounds import chunk_rate

CFG = chunk_rate.Config()
SERIAL = "naa.lab"
HELD_KBPS = 1_000_000
THEN = "2026-11-20T10:00:00+00:00"
CHUNK = chunk_rate.CHUNK_BYTES


def _then() -> float:
    return dt.datetime.fromisoformat(THEN).timestamp()


def _prev(**over) -> dict:
    got = {"session_id": "ses_lab", "at": THEN, "write_kbps": HELD_KBPS, "write_serials": [SERIAL], "lost_chunks": 0,
           "paced_ms": {"wire": 1000, "disk": 0}, "first_pass_s": 100.0, "behind": {}, "skipped": {SERIAL: 0}}
    got.update(over)
    return got


def _share(disk_ms: int, pass_ms: int) -> float:
    return disk_ms / pass_ms


def _behind_share(drives) -> float:
    return max(n / (b // CHUNK + n) for b, n in drives)


# --- what the data is -------------------------------------------------------------------------------------------------

def test_the_evidence_is_the_size_the_pr_says():
    assert (lab.DECISIONS, lab.WAVES) == (621, 184)
    assert len(lab.HELD) == 46 and len(lab.BEHIND) == 67
    assert {w for *_, w in lab.HELD} == {"kept_up_and_held_by_cap", "at_proven_ceiling", "cap_did_not_hold_sender"}
    assert {w for _, w in lab.BEHIND} == {"behind_negligible", "drive_behind"}


# --- WRITE_HELD_PERCENT: the cap held the sender, or it did not --------------------------------------------------------

@pytest.mark.parametrize("disk,pass_ms,why", lab.HELD)
def test_every_recorded_wave_gets_its_recorded_word_on_whether_the_cap_held_the_sender(disk, pass_ms, why):
    prev = _prev(paced_ms={"wire": 1000, "disk": disk}, first_pass_s=pass_ms / 1000)
    ceiling = HELD_KBPS if why == "at_proven_ceiling" else None          # that decision stood on a proven ceiling at the rate it held
    got = chunk_rate.write_next(prev, HELD_KBPS, [SERIAL], ceiling, CFG, _then() + 60)
    assert got["why"] == why, f"{disk}ms of {pass_ms}ms = {100 * disk / pass_ms:.1f}% at WRITE_HELD_PERCENT={CFG.write_held_percent}"


def test_write_held_percent_stands_in_the_gap_the_lab_left():
    did_not = max(_share(d, p) for d, p, w in lab.HELD if w == "cap_did_not_hold_sender")
    held = min(_share(d, p) for d, p, w in lab.HELD if w != "cap_did_not_hold_sender")
    assert 0.22 < did_not < 0.2205 and 0.268 < held < 0.2681, (did_not, held)        # the numbers the PR quotes
    assert did_not < CFG.write_held_percent / 100 <= held


# --- STALE_HOURS: how old a learned start may be before the write check is asked again ----------------------------------

@pytest.mark.parametrize("age,stale", lab.STALE)
def test_every_recorded_age_is_stale_or_not_as_it_was_then(age, stale):
    got = chunk_rate.write_next(_prev(), HELD_KBPS, [SERIAL], None, CFG, _then() + age * 3600)
    assert (got["why"] == "stale") is stale, f"{age}h at STALE_HOURS={CFG.stale_hours}"


def test_stale_hours_stands_in_the_gap_the_lab_left():
    fresh = max(a for a, s in lab.STALE if not s)
    old = min(a for a, s in lab.STALE if s)
    assert (fresh, old) == (11.4, 15.73) and sum(1 for _, s in lab.STALE if not s) == 134 and sum(1 for _, s in lab.STALE if s) == 8
    assert fresh < CFG.stale_hours <= old


# --- BEHIND_PERMILLE: a drive that fell behind but whose skipped chunks were a hiccup, not a rate -----------------------

@pytest.mark.parametrize("drives,why", lab.BEHIND)
def test_every_recorded_lagging_wave_is_a_cut_or_not_as_it_was_then(drives, why):
    kinds = [chunk_rate._lag({"bytes": b, "seconds": 300.0}, n, HELD_KBPS, CFG)[0] for b, n in drives]
    assert all(k == "negligible" for k in kinds) is (why == "behind_negligible"), (
        f"{1000 * _behind_share(drives):.3f} permille at BEHIND_PERMILLE={CFG.behind_permille}")


def test_behind_permille_stands_between_the_lab_waves_but_does_not_stand_on_a_gap_of_its_own():
    """The waves split at 1 permille because the decision was made at 1 permille: 40 negligible (the most 0.93), 27 cut (the least 1.15), and
    nothing between. What this proves: no value from 0.94 to 1.15 would have changed one of the 67. What it does not: that 1 is where the
    drive stops keeping up -- the shares of the 67 run on from 0.05 to 530 with no break of their own."""
    low = max(_behind_share(d) for d, w in lab.BEHIND if w == "behind_negligible") * 1000
    high = min(_behind_share(d) for d, w in lab.BEHIND if w == "drive_behind") * 1000
    assert round(low, 2) == 0.93 and round(high, 2) == 1.15
    assert sum(1 for _, w in lab.BEHIND if w == "behind_negligible") == 40 and sum(1 for _, w in lab.BEHIND if w == "drive_behind") == 27
    assert low < CFG.behind_permille <= high
