"""#3663 (G2, "done" 2): "the link is low" is ONE threshold, the brain's (`linkwarn.link_low`, `SLOW_MBPS`).

The banner (`link_verdict.banner`) asked `linkwarn.link_low`, and the server's journal line `nic_link_low` / `nic_link_back` asked
`nic_live.is_low`, which held a copy of the 100 Mb/s floor of its own (`LOW_FLOOR_MBPS`). Two places could disagree the day one of
them moved. Now `nic_live.is_low` only asks `linkwarn.link_low`.

Breaks when: `nic_live` decides "low" by a number of its own -- moving `linkwarn.SLOW_MBPS` then moves the banner and not the journal.
"""

from __future__ import annotations

import pytest

from server.brain import linklow, linkwarn
from server.rounds import nic_live

MAC = "aa:bb:cc:00:00:63"
GRID = [(m, t) for m in (10, 100, 101, 1000, 2500) for t in (None, 100, 1000, 2500)]


@pytest.fixture(autouse=True)
def _forget():
    nic_live.forget()
    yield
    nic_live.forget()


def test_the_journal_and_the_banner_answer_the_same_for_every_speed_and_maximum():
    for mbps, top in GRID:
        assert nic_live.is_low(mbps, top) is linkwarn.link_low(mbps, top), (mbps, top)


def test_the_value_of_today_is_unchanged_100_and_below_is_low_101_with_no_maximum_is_not():
    assert nic_live.is_low(100, None) is True
    assert nic_live.is_low(101, None) is False
    assert nic_live.is_low(None, 1000) is False          # not read: not low, and not "fine" either (the caller)


def test_moving_the_brains_threshold_moves_the_journal_too(monkeypatch):
    monkeypatch.setattr(linklow, "SLOW_MBPS", 50)
    assert nic_live.is_low(100, None) is False           # 100 is no longer at or below the line
    assert nic_live.is_low(40, None) is True
    monkeypatch.setattr(linklow, "SLOW_MBPS", 1000)
    assert nic_live.is_low(1000, None) is True           # a card with no stated maximum, now low at 1000


def test_the_transition_the_hello_journals_follows_the_brains_threshold(monkeypatch):
    monkeypatch.setattr(linklow, "SLOW_MBPS", 500)
    link = lambda mbps, at: nic_live.note(MAC, {"iface": "eth0", "speed_mbps": mbps}, None, now=at)  # noqa: E731
    assert link(400, 1) == ("low", 400, None)            # first sight, already low by the brain's line
    assert link(600, 2) == ("back", 600, None)
    assert link(400, 3) == ("low", 400, None)
