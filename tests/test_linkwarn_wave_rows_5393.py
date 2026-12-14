"""#5393 -- `linkwarn.started` and `linkwarn.finished` read the rows of a wave with `limit=64`. A wave with more than 64 slow cloners lost the rest:
`started` called twice wrote a second row for the machine its `done` set did not see, and `finished` left the rows it did not read open (no actual ETA
against the forecast, outside the shadow gate). Each scenario below is a wave of N machines with a 100Mb/s card, N on both sides of 64."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from server import db
from server.brain import linkwarn as W
from server.brain import memory, veto

GB = 10 ** 9
WAVE = "w1"


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "wave.db")
    yield c
    veto.forget()


def _machines(count):
    return [f"aa:00:00:00:{i // 256:02x}:{i % 256:02x}" for i in range(count)]


@pytest.fixture()
def slow_cards(monkeypatch):
    monkeypatch.setattr(W.nic_speed, "view", lambda conn, mac: {"speed_mbps": 100, "source": "reported", "why": None})
    monkeypatch.setattr(W.capability, "learned", lambda conn, mac: None)


def _rows(conn):
    return memory.decisions(conn, round_id=WAVE, rule=W.RULE, limit=10_000)


@pytest.mark.parametrize("count", [63, 64, 65, 130])
def test_a_wave_is_recorded_once_per_machine_however_many_machines_it_has(conn, slow_cards, count):
    macs = _machines(count)
    names = {mac: f"M{i}" for i, mac in enumerate(macs)}
    W.started(conn, WAVE, macs, names, 10 * GB)
    assert len(_rows(conn)) == count
    W.started(conn, WAVE, macs, names, 10 * GB)
    rows = _rows(conn)
    assert len(rows) == count, "the second call is the same wave: nothing is added"
    assert sorted(r["entity_key"] for r in rows) == macs, "one row for each machine"


@pytest.mark.parametrize("count", [63, 64, 65, 130])
def test_the_end_of_a_wave_closes_every_row_of_it_however_many_machines_it_has(conn, slow_cards, count):
    macs = _machines(count)
    W.started(conn, WAVE, macs, {mac: mac for mac in macs}, 10 * GB)
    began = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    W.finished(conn, WAVE, began.isoformat(), began + timedelta(seconds=600))
    rows = _rows(conn)
    assert len(rows) == count
    assert [r["entity_key"] for r in rows if r["outcome_state"] == "open"] == [], "no decision of the wave stays open"
    assert {r["outcome"] for r in rows} == {"ETA חזוי 23 דק', בפועל 10 דק' (בפועל/חזוי 0.44)"}
