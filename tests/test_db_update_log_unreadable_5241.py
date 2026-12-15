"""#5241: a stored `targets_json` that is valid JSON but not a list is "nothing seen yet", not a reason to journal nothing."""
from __future__ import annotations

import pytest

from server import db
from server.agent import db_update_log

MAC = "aa:bb:cc:00:00:01"
SID = "ses_5241"


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


def _target(dev: str, state: str) -> dict:
    return {"dev": dev, "db_update": {"state": state, "reason": f"why {state}", "before": ["a"], "after": ["b"]}}


def _events(conn) -> list[tuple[str, str]]:
    return [(r["event"], r["detail"]) for r in conn.execute(
        "SELECT event, detail FROM journal WHERE event LIKE 'db_update_%' ORDER BY id")]


@pytest.mark.parametrize("previous", ["5", "null", "true", "1.5", '"x"', "{}", '{"dev": "sda"}', "not json", "", None, "[]"])
def test_a_previous_value_that_is_not_a_list_of_targets_does_not_stop_the_new_line(conn, previous):
    db_update_log.journal_new(conn, SID, MAC, previous, [_target("sda", "applied")])
    assert [e for e, _ in _events(conn)] == ["db_update_applied"]
    assert f"{MAC} sda in {SID}" in _events(conn)[0][1]


@pytest.mark.parametrize("previous", ["5", "null", "true"])
def test_every_target_of_the_report_is_journalled_when_the_previous_value_is_unreadable(conn, previous):
    db_update_log.journal_new(conn, SID, MAC, previous, [_target("sda", "applied"), _target("sdb", "failed")])
    assert sorted(e for e, _ in _events(conn)) == ["db_update_applied", "db_update_failed"]


def test_a_readable_previous_report_still_suppresses_the_repeat(conn):
    previous = '[{"dev": "sda", "db_update": {"state": "applied"}}]'
    db_update_log.journal_new(conn, SID, MAC, previous, [_target("sda", "applied"), _target("sdb", "applied")])
    assert [d.split(" in ")[0] for _, d in _events(conn)] == [f"{MAC} sdb"]


@pytest.mark.parametrize("raw", ["5", "null", "true", '"x"', "{}", "not json", "", None])
def test_seen_is_empty_for_everything_that_is_not_a_list(raw):
    assert db_update_log._seen(raw) == {}
