"""#5166 -- `server/disks/writefloor.py`: the write-check floor setting, read and logged.

The brain decides the floor (`floorrule.setting_floor`); this module only reads the setting and writes the log line when it is
damaged. What is asserted is the value that comes back and the exact line that is logged: a damaged setting is the default
WITH a line that names the damaged value and the range (never 0, which would be "no floor"), a good or a missing one is silent.
"""

from __future__ import annotations

import logging

import pytest

from server import db
from server.brain import floorrule
from server.disks import writefloor

LOG = "imagesrv.writefloor"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "t.db")


def lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == LOG]


def test_a_damaged_setting_is_the_default_and_the_log_names_the_value_the_range_and_the_default(conn, caplog):
    db.set_setting(conn, writefloor.SETTING, "fast")
    with caplog.at_level(logging.WARNING, logger=LOG):
        assert writefloor.mbps(conn) == floorrule.DEFAULT == 50
    assert lines(caplog) == ["setting writecheck_min_mbps='fast' is not 10-500 -- using 50"]
    assert [r.levelno for r in caplog.records if r.name == LOG] == [logging.WARNING]


@pytest.mark.parametrize("raw", ["0", "9", "501", "040", "-5", ""])
def test_a_setting_outside_the_range_is_never_zero_and_is_logged(conn, caplog, raw):
    db.set_setting(conn, writefloor.SETTING, raw)
    with caplog.at_level(logging.WARNING, logger=LOG):
        assert writefloor.mbps(conn) == 50
    assert len(lines(caplog)) == 1 and repr(raw) in lines(caplog)[0]


@pytest.mark.parametrize("raw, want", [("10", 10), ("120", 120), ("500", 500)])
def test_a_good_setting_is_returned_as_a_number_and_nothing_is_logged(conn, caplog, raw, want):
    db.set_setting(conn, writefloor.SETTING, raw)
    with caplog.at_level(logging.DEBUG, logger=LOG):
        got = writefloor.mbps(conn)
    assert got == want and isinstance(got, int)
    assert lines(caplog) == []


def test_a_missing_setting_is_the_default_and_nothing_is_logged(conn, caplog):
    with caplog.at_level(logging.DEBUG, logger=LOG):
        assert writefloor.mbps(conn) == floorrule.DEFAULT
    assert lines(caplog) == []


def test_the_value_is_read_from_the_setting_the_learning_writes(conn):
    """`writecheck_min_mbps` is also where the learning (`learn/tuning.py`) keeps its value: another key is not read."""
    assert writefloor.SETTING == "writecheck_min_mbps"
    db.set_setting(conn, "writecheck_min_mbps", "77")
    db.set_setting(conn, "writecheck_min_mbpz", "88")
    assert writefloor.mbps(conn) == 77
