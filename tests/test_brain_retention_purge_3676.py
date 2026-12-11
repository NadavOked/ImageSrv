"""#3676 (group (b) of #3653), S51: the retention purge of the server's tables is a row in `brain_decisions`.

Nadav 18/10: the purge is automatic (90 days for the measurement tables, the journal a year) and the Issue says it is not widened.
The Issue's fourth "done" line is that **no automatic deletion in `work_areas` / `housekeeping` runs without a record in the channel**.
The S47 half (a sweep of orphan work areas) is `test_brain_work_area_sweep_3676.py`; this is the other deletion. Until now a purge
wrote only the journal line `retention_purged`; now a purge that deleted something also writes one row, rule ``B3676``, action
``RETENTION_PURGE``, verdict ``PURGED``, entity ``server`` / ``retention``, with the rows that left each table.

Nothing about the purge changed: what is deleted and for how long are the tests of the tables' own files, and they are not touched.

**Negative control (bakara-shlilit):** `server/system/housekeeping.py`, `server/brain/usersetting.py`, `server/brain/say.py` and
`server/brain/catalog.toml` back at the base: the purge still deletes and still writes the journal, but the history has no row (the
behavioural tests fail on the empty `[row]`), and the catalog test fails on `record_purge`. The (guard) tests assert what the base
also does: a purge that deleted nothing records nothing, and a brain that fell does not stop the purge.
"""

from __future__ import annotations

import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from server import db
from server.brain import memory
from server.system import housekeeping

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
REPO = Path(__file__).resolve().parent.parent
MAC = "aa:bb:cc:00:00:10"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def ago(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat(timespec="seconds")


def pxe(conn, days: float, n: int = 1) -> None:
    for i in range(n):
        conn.execute("INSERT INTO pxe_events (mac, kind, at) VALUES (?, 'discover', ?)", (MAC, ago(days + i / 1000)))
    conn.commit()


def old_journal(conn, days: float, event: str = "image_deleted") -> None:
    conn.execute("INSERT INTO journal (ts, user, event, detail) VALUES (?, '', ?, 'x')", (ago(days), event))
    conn.commit()


def _rows(conn):
    return [d for d in memory.decisions(conn, rule="B3676", limit=50) if d["action"] == "RETENTION_PURGE"]


def _ev(row):
    return dict(e.split("=", 1) for e in row["evidence"] if "=" in e)


def test_a_purge_that_deleted_rows_is_a_decision_with_the_rows_of_each_table(conn):
    pxe(conn, days=20, n=3)                         # pxe_events keep 14 days
    old_journal(conn, days=400)                     # the journal keeps a year
    pxe(conn, days=1)                               # a recent row stays

    result = housekeeping.purge_tables(conn, NOW)

    assert result["deleted"] == {"pxe_events": 3, "journal": 1}, result
    [row] = _rows(conn)
    assert (row["rule"], row["mode"], row["verdict"], row["entity_kind"], row["entity_key"]) == (
        "B3676", "enforce", "PURGED", "server", "retention"), row
    ev = _ev(row)
    assert (ev["tables"], ev["rows"], ev["pxe_events"], ev["journal"]) == ("2", "4", "3", "1"), ev
    assert (ev["retention_days"], ev["journal_days"]) == (str(housekeeping.RETENTION_DAYS), str(housekeeping.JOURNAL_DAYS)), ev
    assert row["outcome"], row                      # closed: the deletion already happened


def test_a_purge_that_deleted_nothing_records_nothing(conn):
    """(guard) A server whose tables are all inside the retention has nothing to say in the channel."""
    pxe(conn, days=1)

    assert housekeeping.purge_tables(conn, NOW)["deleted"] == {}

    assert _rows(conn) == []


def test_the_row_of_a_purge_is_not_deleted_by_the_next_purge_and_does_not_make_one(conn):
    """The record is a new row in a table that the purge itself prunes: the purge that follows must find nothing to delete."""
    pxe(conn, days=20)
    housekeeping.purge_tables(conn, NOW)
    assert len(_rows(conn)) == 1

    assert housekeeping.purge_tables(conn, NOW)["deleted"] == {}

    assert len(_rows(conn)) == 1


def test_a_table_that_failed_is_not_counted_as_a_deletion(conn):
    """Principle 5 on the record too: the row counts what the database says is gone, and the failed table is the journal's `retention_failed`."""
    pxe(conn, days=20, n=2)
    old_journal(conn, days=400)
    conn.execute("DROP TABLE nic_history")           # one rule of the purge cannot run
    conn.commit()

    result = housekeeping.purge_tables(conn, NOW)

    assert "nic_history" in result["failed"], result
    [row] = _rows(conn)
    ev = _ev(row)
    assert "nic_history" not in ev and (ev["tables"], ev["rows"]) == ("2", "3"), ev


def test_a_brain_that_fell_does_not_stop_the_purge(conn):
    """(guard) The deletion is the server's own work and the journal still says it; the record is best effort (`memory.record` -> None)."""
    pxe(conn, days=20, n=2)
    conn.execute("DROP TABLE brain_decisions")
    conn.commit()

    result = housekeeping.purge_tables(conn, NOW)

    assert result["deleted"] == {"pxe_events": 2}, result
    assert "pxe_events=2" in conn.execute("SELECT detail FROM journal WHERE event = 'retention_purged'").fetchone()[0]


def test_the_history_line_of_a_purge_is_in_hebrew(conn):
    pxe(conn, days=20, n=2)
    housekeeping.purge_tables(conn, NOW)

    [row] = _rows(conn)
    assert "RETENTION_PURGE" not in row["line_he"] and "PURGED" not in row["line_he"], row["line_he"]
    assert "2" in row["reason"] and "90" in row["reason"] and "365" in row["reason"], row["reason"]


def test_the_daily_round_records_the_purge_it_made(conn, tmp_path):
    """End to end (`housekeeping.run` is what the room clock calls once a day): the round reaches the history."""
    pxe(conn, days=20)
    # `run` takes the wall clock when no `now` is given, so the old row is made old against it
    conn.execute("UPDATE pxe_events SET at = ?", ((datetime.now(timezone.utc) - timedelta(days=20)).isoformat(timespec="seconds"),))
    conn.commit()

    housekeeping.run(conn, lambda: [])

    [row] = _rows(conn)
    assert _ev(row)["pxe_events"] == "1", row


def test_the_catalog_says_where_the_purge_is_recorded():
    with (REPO / "server" / "brain" / "catalog.toml").open("rb") as f:
        items = {it["id"]: it for it in tomllib.load(f)["item"]}
    where = {(a["file"], a["symbol"]) for a in items["B3676"]["also"]}
    assert ("server/brain/usersetting.py", "record_purge") in where, where
    assert ("server/system/housekeeping.py", "purge_tables") in where, where
    assert "def record_purge" in (REPO / "server" / "brain" / "usersetting.py").read_text(encoding="utf-8")
