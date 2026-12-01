"""#4252 -- `room._fresh` on a stamp with no time zone.

A `last_seen` with no offset (an imported DB, an old build) used to make
`datetime.now(timezone.utc) - seen` raise TypeError (naive minus aware), and the
`except ValueError` did not catch it, so every caller (`local_copy_now`, the
machines list, the monitor) fell over instead of saying "not fresh".
A stamp with no zone is not proof that the machine spoke just now: not fresh.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from server.rounds import room  # noqa: E402


def _stamp(seconds_ago: float, aware: bool) -> str:
    t = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return (t if aware else t.replace(tzinfo=None)).isoformat(timespec="seconds")


def test_naive_stamp_is_not_fresh_and_does_not_raise():
    assert room._fresh(_stamp(1, aware=False)) is False


def test_naive_stamp_does_not_break_local_copy_now():
    assert room.local_copy_now("copying", _stamp(1, aware=False)) is False


def test_aware_recent_stamp_is_still_fresh():
    assert room._fresh(_stamp(1, aware=True)) is True


def test_aware_old_stamp_is_not_fresh():
    assert room._fresh(_stamp(room.AWAKE_SECONDS + 60, aware=True)) is False
