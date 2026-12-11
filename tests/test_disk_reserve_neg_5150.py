"""#5150: what the tests of `server/storage/disk_reserve.py` did not pin.

A mutation run (see the PR) left four mutants of this file alive: the unit of `gb`, the boundary of
`StreamGuard.check` (exactly the reserve is allowed), the counter reset of `StreamGuard.wrote`, and the
"missing" figure of the refusal text. Each test below fails on exactly one of them.
"""

from __future__ import annotations

import pytest

from server.storage import disk_reserve as dr

#: the reserve is zero in most tests (conftest); here it is the real 10 GiB
pytestmark = pytest.mark.system_reserve


def test_gb_is_decimal_like_the_rest_of_the_ingest_numbers():
    assert dr.gb(5_000_000_000) == "5.0 GB"
    assert dr.gb(dr.SYSTEM_RESERVE_BYTES) == "10.7 GB"        # the docstring's "10.7 GB", not 10.0


def test_a_stream_with_exactly_the_reserve_left_is_not_stopped():
    """`free < reserve` stops; `free == reserve` does not (the refusal side of the same boundary is pinned for `refusal`)."""
    guard = dr.StreamGuard(lambda: dr.reserve(), "הקליטה")
    guard.check()
    with pytest.raises(dr.ReserveReached):
        dr.StreamGuard(lambda: dr.reserve() - 1, "הקליטה").check()


def test_the_byte_counter_restarts_after_each_check():
    """Without the reset every batch after the first would measure again: a `statvfs` per write."""
    measured: list[int] = []

    def free_of() -> int:
        measured.append(1)
        return dr.reserve() * 2

    guard = dr.StreamGuard(free_of, "הקליטה", every=100)
    guard.wrote(60)
    assert measured == []
    guard.wrote(60)                 # 120 >= 100: one measurement, the counter restarts
    assert len(measured) == 1
    guard.wrote(60)                 # 60 since the last one: not yet
    assert len(measured) == 1
    guard.wrote(60)                 # 120: the second
    assert len(measured) == 2


def test_the_refusal_says_how_much_is_missing_not_how_much_was_asked():
    need, free = 5_000_000_000, 12_000_000_000
    missing = need + dr.reserve() - free
    text = dr.refusal(free, need, "העלאת האימג'")
    assert text is not None
    assert f"חסרים {dr.gb(missing)}" in text and dr.gb(missing) != dr.gb(need)
