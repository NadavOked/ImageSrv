"""#1445 (חבילת 01/12 פריט 10, B48, צל) -- הכרטיס "גלים לפי יכולת" בדף הסבב.

המוח כבר רושם ``B48/WAVE_SPLIT`` לכל גל (`tests/test_brain_wave_split_1445.py`). כאן: `Plan` נושא את ה-ETA של כל גל, ההחלטה נרשמת איתו,
ו-`GET /room` מגיש אותה ל-`round.wave_split` **רק כשיש בחדר יותר מיכולת אחת**. הסבב עצמו לא משתנה (``ran`` תמיד ``"one"``).
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import memory, wavesplit as W  # noqa: E402
from test_brain_wave_split_1445 import CHUNKS, G1, G10, ZBYTES, _fleet  # noqa: E402,F401
from test_round_suggest_3897 import add, mac, open_with  # noqa: E402
from test_server_room import room_server  # noqa: E402,F401


def test_plan_carries_the_eta_of_each_wave_of_the_best_split():
    p = W.plan(CHUNKS, ZBYTES, G10, _fleet(1, 5), remaining=18)
    assert p.verdict == W.SPLIT and p.fast_s is not None and p.rest_s is not None
    assert p.fast_s < p.rest_s                         # the 10Gb/s wave is shorter than the 1Gb/s one
    assert W.plan(CHUNKS, ZBYTES, G1, _fleet(0, 6), remaining=0).fast_s is None   # one capacity: nothing to split


def _round(rs):
    add(rs, 1)
    assert open_with(rs, 3, [{"mac": mac(1), "ports": [1, 2, 3]}]).status_code == 200
    return rs["deploy"].get("/api/console/room").json()["round"]


def _record(conn, wave, evidence):
    memory.record(conn, mode="shadow", rule=W.RULE, action=W.ACTION, verdict=W.SPLIT, reason="x", evidence=evidence,
                  round_id=wave, entity=("round", wave), outcome="הקוד הקיים ביצע: גל אחד")


SPLIT_EVIDENCE = ("one_s=1860", "waves_one=1", "split_s=1200", "waves_split=2", "fast_s=360", "rest_s=840", "fast=aa:bb:cc:00:03:01",
                  "cloner=aa:bb:cc:00:03:01:9000Mb/s:reported:3:behind=0", "cloner=aa:bb:cc:00:03:02:900Mb/s:reported:15:behind=0")


def test_the_round_view_carries_the_card_only_when_the_brain_found_more_than_one_capability(room_server):
    rs = room_server
    rnd = _round(rs)
    assert rnd["wave_split"] is None                   # nothing recorded: no card
    _record(rs["ctx"].conn, rnd["wave_session_id"], SPLIT_EVIDENCE)
    card = rs["deploy"].get("/api/console/room").json()["round"]["wave_split"]
    assert card["ran"] == "one" and card["mode"] == "shadow" and card["one_s"] == 1860 and card["split_s"] == 1200
    fast, slow = card["waves"]
    assert (fast["kind"], fast["eta_s"], [m["mbps"] for m in fast["machines"]], fast["machines"][0]["drawers"]) == ("fast", 360, [9000], 3)
    assert (slow["kind"], slow["eta_s"], slow["machines"][0]["drawers"]) == ("slow", 840, 15)


def test_one_capability_has_no_card(room_server):
    rs = room_server
    rnd = _round(rs)
    _record(rs["ctx"].conn, rnd["wave_session_id"],
            ("one_s=1860", "waves_one=1", "split_s=none", "waves_split=none", "cloner=aa:bb:cc:00:03:01:900Mb/s:reported:3:behind=0"))
    assert rs["deploy"].get("/api/console/room").json()["round"]["wave_split"] is None


def test_a_damaged_row_is_no_card_not_an_error(room_server):
    rs = room_server
    rnd = _round(rs)
    _record(rs["ctx"].conn, rnd["wave_session_id"], ("split_s=oops", "one_s=1"))
    assert rs["deploy"].get("/api/console/room").json()["round"]["wave_split"] is None
