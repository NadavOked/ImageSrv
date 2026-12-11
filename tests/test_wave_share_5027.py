"""#5027 (S of #3898): the network budget is split between the live waves -- a brain rule, in shadow.

`waveshare.split` is the pure part: every wave gets a share, the shares never add up above the ceiling (a network that must not be
congested), a wave that asks for less than its share keeps what it asked and the rest goes to the bigger ones, and an unknown ceiling
or ask is `NOT_MEASURED` / "asks for the rest" -- never "everyone gets all of it". The engine writes one `K-WAVESHARE` row per wave
the moment a second wave is alive (`brain_decisions`, mode shadow) and changes no command.

**Negative control:** `waveshare.py` is mutated (the split gives every wave the whole ceiling) and `chunksend.py` returns to the base
(no `_note_share`): the pure tests fail on the sum (`assert 2000 <= 1000`) and the engine test on the missing row (`assert 0 == 2`)."""

from __future__ import annotations

import itertools

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import budget, veto, waveshare as W
from test_brain_netpassive_4440 import conn  # noqa: F401
from test_chunk_waves_5024 import rig, wait_for  # noqa: F401

CEILING = 100_000_000


def test_two_waves_that_ask_for_the_whole_card_share_it_and_never_pass_it():
    got = W.split(CEILING, {"a": CEILING, "b": CEILING})
    assert got.verdict == W.CUT
    assert [s.share_bps for s in got.shares] == [CEILING // 2, CEILING // 2]
    assert sum(s.share_bps for s in got.shares) <= CEILING


def test_a_small_wave_keeps_what_it_asked_and_the_rest_goes_to_the_big_one():
    got = W.split(CEILING, {"small": 10_000_000, "big": CEILING})
    shares = {s.session_id: s.share_bps for s in got.shares}
    assert shares == {"small": 10_000_000, "big": 90_000_000}


def test_waves_that_fit_together_all_get_what_they_asked():
    got = W.split(CEILING, {"a": 30_000_000, "b": 40_000_000})
    assert got.verdict == W.SPLIT and [s.share_bps for s in got.shares] == [30_000_000, 40_000_000]


def test_the_shares_never_pass_the_ceiling_in_any_combination():
    asks = [None, 1, 7_000_000, 33_333_333, CEILING, 3 * CEILING]
    for n in (2, 3, 4):
        for combo in itertools.product(asks, repeat=n):
            got = W.split(CEILING, {f"w{i}": a for i, a in enumerate(combo)})
            total = sum(s.share_bps for s in got.shares)
            assert total <= CEILING, (combo, total)
            assert all(s.share_bps <= (s.asked_bps or CEILING) for s in got.shares), combo


def test_a_wave_whose_ask_is_not_known_asks_for_the_rest_and_is_not_counted_as_zero():
    got = W.split(CEILING, {"known": 20_000_000, "unknown": None})
    assert {s.session_id: s.share_bps for s in got.shares} == {"known": 20_000_000, "unknown": 80_000_000}


@pytest.mark.parametrize("ceiling", [None, 0, -5, True, "100"])
def test_no_known_ceiling_splits_nothing(ceiling):
    got = W.split(ceiling, {"a": 5_000_000, "b": 5_000_000})
    assert got.verdict == W.NOT_MEASURED and all(s.share_bps is None for s in got.shares)


def _rows(conn):
    return [dict(r) for r in conn.execute("SELECT round_id, verdict, mode, outcome, evidence_json FROM brain_decisions WHERE rule = ? "
                                          "ORDER BY id", (W.RULE,))]


def _two_waves(rig, conn):
    db.set_setting(conn, budget.SETTING, str(CEILING // 1_000_000))
    engine = rig.make()
    engine.brain_conn = conn
    rig.run("S-1")
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    return engine


def test_the_second_live_wave_writes_one_shadow_row_for_each_wave_and_changes_no_command(rig, conn):
    _two_waves(rig, conn)
    assert _rows(conn) == []                                          # one wave: the budget is its own, nothing to split
    rig.run("S-2")
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    rows = _rows(conn)
    assert [r["round_id"] for r in rows] == ["S-2"]                   # the first wave had already started: its command was complete
    assert rows[0]["mode"] == "shadow" and rows[0]["outcome"] == W.OUTCOME
    assert rows[0]["verdict"] in (W.SPLIT, W.CUT)
    assert f"ceiling_bps={CEILING}" in rows[0]["evidence_json"] and "waves=2" in rows[0]["evidence_json"]
    first, second = rig.runner.commands
    assert first[first.index("--kbps") + 1] == second[second.index("--kbps") + 1]        # shadow: the sender's rate was not touched


def test_the_switch_off_writes_nothing(rig, conn):
    db.set_setting(conn, veto.SETTING, "off")
    _two_waves(rig, conn)
    rig.run("S-2")
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    assert _rows(conn) == []
