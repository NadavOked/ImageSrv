"""#5316 -- negative control for `server/core/ports.py`, `shutdown.py` and `unreadable.py`: the mutants that survived the
existing tests, each killed here.

* ports: every wave slot has its own pair -- slot 0 is the production Trident, slot n is the n-th pair of the shared
  7720-7729 pool, "six waves at once, not ten" (`ports.py`); a slot outside 0..5 is refused by name
  -> `test_every_wave_slot_has_its_pair_and_the_seventh_has_none`
* shutdown: the flag of a process that did not get the signal is not set at import
  -> `test_a_fresh_process_is_not_going_down`
* unreadable: a value that is not text is counted by what it is (`repr`, never a failing `len`); the same bad value in
  two places is said in both; the id is eight hex characters of its hash; text that cannot be encoded does not stop the
  line -> the five tests at the end

Not pinned, on purpose: `MAX_SEEN = 256` -- the cap is an estimate; the test of the cap sets its own.
"""

from __future__ import annotations

import importlib.util
import logging
import re
import threading
from pathlib import Path

import pytest

from server.core import ports, shutdown, unreadable

ROOT = Path(__file__).resolve().parent.parent


def test_every_wave_slot_has_its_pair_and_the_seventh_has_none():
    first = ports.DIRECT_FIRST   # the pool's own base (a literal port number in a test is #156's to refuse)
    assert [ports.wave_ports(slot) for slot in range(6)] == [
        (ports.TRIDENT_DATA, ports.TRIDENT_CONTROL), (first, first + 1), (first + 2, first + 3), (first + 4, first + 5),
        (first + 6, first + 7), (first + 8, first + 9)]
    assert ports.WAVE_SLOTS == 6
    for slot in (-1, 6, 10):
        with pytest.raises(ValueError):
            ports.wave_ports(slot)


def test_a_fresh_process_is_not_going_down():
    spec = importlib.util.spec_from_file_location("shutdown_fresh", ROOT / "server" / "core" / "shutdown.py")
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert isinstance(fresh.GOING_DOWN, threading.Event) and not fresh.GOING_DOWN.is_set()
    assert isinstance(shutdown.GOING_DOWN, threading.Event)


@pytest.fixture()
def fresh_memory(monkeypatch):
    monkeypatch.setattr(unreadable, "_seen", set())
    monkeypatch.setattr(unreadable, "suppressed", 0)


class Odd:
    """An object whose `repr` and `str` differ in length: the line counts the `repr`."""

    def __repr__(self) -> str:
        return "R" * 10

    def __str__(self) -> str:
        return "S" * 3


def lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if "unreadable value in" in r.getMessage()]


def test_a_value_that_is_not_text_is_counted_by_its_repr_and_named_by_its_type(fresh_memory, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        unreadable.said("a.b", 12345)
        unreadable.said("a.b", Odd())
        unreadable.said("a.b", None)
    int_line, odd_line, none_line = lines(caplog)
    assert "(int, 5 chars," in int_line and "(Odd, 10 chars," in odd_line and "(NoneType, 4 chars," in none_line


def test_the_same_bad_value_in_two_places_is_said_in_both(fresh_memory, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        unreadable.said("table_a.col", "{broken")
        unreadable.said("table_b.col", "{broken")
        unreadable.said("table_a.col", "{broken")
    assert len(lines(caplog)) == 2


def test_the_id_in_the_line_is_eight_hex_characters(fresh_memory, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        unreadable.said("x", "{broken")
    assert re.search(r", id [0-9a-f]{8}\):", lines(caplog)[0])


def test_text_that_cannot_be_encoded_is_still_said(fresh_memory, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        unreadable.said("x", "lone surrogate \ud800")
    assert len(lines(caplog)) == 1


def test_the_line_never_carries_the_value(fresh_memory, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.unreadable"):
        unreadable.said("x", "hunter2-planted-5316")
        unreadable.said("x", 987654321)
    assert "hunter2-planted-5316" not in caplog.text and "987654321" not in caplog.text
