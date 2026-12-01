"""#3123: the brain reads the NUMBER of a numbered cloner (`cloner-N`, `משכפל-N`), not only the digits of an old suffix.

B24 (`brain/line.py`, #3064 G13) keeps the cloners on "by the number, lowest first" (Nadav 14/11: "לפי השם שלו"). Since #3123 the
suffix of a numbered cloner is the technical name ``cloner-3``; `room._line_cloners` took the number only from a suffix that is
all digits (``"03"``), so every numbered cloner came to the brain with ``number=None`` and was ordered last, by NAME -- where
``cloner-10`` comes before ``cloner-2``. The brain "read" nothing of what the operator typed.

**Negative control:** see the body of the PR.
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import line as brain_line
from server.rounds import room

MACS = {"cloner-2": "aa:00:00:00:00:02", "cloner-10": "aa:00:00:00:00:10", "03": "aa:00:00:00:00:03", "build-4": "aa:00:00:00:00:04"}


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    c = db.connect(tmp_path / "line.db")
    c.execute("PRAGMA foreign_keys = OFF")
    for suffix, mac in MACS.items():
        c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, ?, 'g', '2026-11-30T00:00:00+00:00')", (mac, suffix))
    c.commit()
    monkeypatch.setattr(room.prodline, "machine_drawers", lambda conn_, mac: 2)
    monkeypatch.setattr(room.held, "is_held", lambda conn_, mac: False)
    return c


def numbers(conn, roster):
    return {c.mac: c.number for c in room._line_cloners(conn, None, roster)}


def test_a_numbered_cloner_comes_to_the_brain_with_its_number(conn):
    got = numbers(conn, list(MACS.values()))
    assert got[MACS["cloner-2"]] == 2 and got[MACS["cloner-10"]] == 10


def test_an_old_digit_suffix_still_has_its_number_and_a_name_without_one_has_none(conn):
    got = numbers(conn, list(MACS.values()))
    assert got[MACS["03"]] == 3
    assert got[MACS["build-4"]] is None, "בנייה-4 אינה משכפל: אין לה מספר בסבב משכפלים"


def test_the_lowest_number_stays_on_not_the_lowest_name(conn):
    """By name ``cloner-10`` sorts before ``cloner-2``: with a number, cloner 2 is the one that stays."""
    cloners = room._line_cloners(conn, None, [MACS["cloner-10"], MACS["cloner-2"]])
    found = brain_line.power(2, cloners)
    assert found.verdict == brain_line.KEEP and found.keep == (MACS["cloner-2"],), found
