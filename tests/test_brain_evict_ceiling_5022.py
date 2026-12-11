"""#5022 (K-EVICT, A29): the drawer-eviction ceiling the brain would give, against `drawer_disk_wait_seconds`, in shadow.

The source of the value is a measurement: `stall=waiting_disk` / `stall_s` in the progress reports of the agent (stall.sh), the
longest per drawer in the wave, and what became of the drawer (`done` = survived, `failed` = evicted). A terminal report writes ONE
`K-EVICT/EVICT_CEILING` row, `mode=shadow`, `outcome='n/a: shadow'`: `AGREES` (the brain gives the setting), `WOULD_RAISE` (a drawer
survived a longer stand than the setting), `NO_STALL_SEEN` (nothing to judge). An evicted drawer is recorded and not judged: the eviction
cut the measurement. The switch `off` writes nothing; a corrupt report does not raise.

**Negative control:** with `server/brain/evictceil.py` and `server/agent/reports.py` back at the base commit no `K-EVICT` row is ever
written, so every test that reads the row fails on its VALUE (`rows == []`); the tests never import `evictceil`.
"""

from __future__ import annotations

import pytest

from server import db
from server.agent import reports
from server.brain import memory, veto

MAC = "78:ac:c0:9b:18:85"
OTHER = "78:ac:c0:9b:18:86"


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "imagesrv.db")
    c.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
              " opened_by, created_at, last_join_at, started_at) VALUES ('ses_w', 'grp_CLONERS', 'img', 'p', 2, 300,"
              " 'running', 't', ?, 0, ?)", (db.now_iso(), db.now_iso()))
    for mac in (MAC, OTHER):
        c.execute("INSERT INTO session_members (session_id, mac, state, updated_at) VALUES ('ses_w', ?, 'writing', ?)", (mac, db.now_iso()))
    c.commit()
    yield c
    veto.forget()


def _report(conn, state, targets, mac=MAC):
    assert reports.ingest(conn, {"session_id": "ses_w", "mac": mac, "state": state, "targets": targets})["ok"]


def _stand(dev, secs, kind="waiting_disk"):
    return {"dev": dev, "state": "writing", "stall": kind, "stall_s": secs, "stall_limit_s": 120}


def _rows(conn):
    return [d for d in memory.decisions(conn, rule="K-EVICT", limit=100) if d["action"] == "EVICT_CEILING"]


def _one(conn):
    [row] = _rows(conn)
    return row


def test_a_drawer_that_stood_and_came_back_agrees_with_the_setting(conn):
    """(neg) 40 s on the disk, then done: the brain gives the setting (120), and the evidence carries what was seen."""
    _report(conn, "writing", [_stand("sda", 40)])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    row = _one(conn)
    assert row["verdict"] == "AGREES" and row["mode"] == "shadow" and row["outcome"] == "n/a: shadow", row
    for part in ("setting_s=120", "would_give_s=120", "longest_survived_s=40", "survived=1", "evicted=0", "stalled=1"):
        assert part in row["evidence"], (part, row["evidence"])
    assert row["entity_kind"] == "machine" and row["entity_key"] == MAC and row["round_id"] == "ses_w" and row["point"] == "A29"
    assert "תקרת הפינוי של מגירה שלא כותבת" in row["line_he"] and "המוח נותן את ההגדרה" in row["line_he"], row["line_he"]   # say.py: words, not codes


def test_the_longest_stand_is_kept_not_the_last(conn):
    """(neg) 90 s, then 30 s, then done: the longest survived stand is 90."""
    _report(conn, "writing", [_stand("sda", 90)])
    _report(conn, "writing", [_stand("sda", 30)])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    assert "longest_survived_s=90" in _one(conn)["evidence"]


def test_a_stand_longer_than_the_setting_that_came_back_raises_the_ceiling(conn):
    """(neg) the agent held a longer ceiling than the setting (lowered mid-wave): 150 s and still survived -> WOULD_RAISE, 150."""
    _report(conn, "writing", [_stand("sda", 150)])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    row = _one(conn)
    assert row["verdict"] == "WOULD_RAISE", row
    assert "would_give_s=150" in row["evidence"] and "setting_s=120" in row["evidence"], row["evidence"]


def test_an_evicted_drawer_is_recorded_and_not_judged(conn):
    """(neg) failed at 120 s: it was cut by the ceiling, nobody knows if it would have come back -> AGREES, with `evicted=1`."""
    _report(conn, "writing", [_stand("sda", 119), _stand("sdb", 20)])
    _report(conn, "failed", [{"dev": "sda", "state": "failed", "error": "evicted"}, {"dev": "sdb", "state": "done"}])
    row = _one(conn)
    assert row["verdict"] == "AGREES", row
    for part in ("evicted=1", "evicted_stall_s=119", "survived=1", "longest_survived_s=20", "stalled=2"):
        assert part in row["evidence"], (part, row["evidence"])
    assert "אינה ראיה להאריך או לקצר" in row["reason"], row["reason"]


def test_the_setting_is_read_not_assumed(conn):
    """(neg) the user's setting is 300: the evidence says 300, and a 150 s survivor is no reason to differ."""
    db.set_setting(conn, "drawer_disk_wait_seconds", "300")
    _report(conn, "writing", [_stand("sda", 150)])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    row = _one(conn)
    assert row["verdict"] == "AGREES" and "setting_s=300" in row["evidence"] and "would_give_s=300" in row["evidence"], row


def test_no_drawer_stood_is_not_seen_never_right(conn):
    """(neg) nothing waited on a disk: NO_STALL_SEEN, with no `would_give_s` invented."""
    _report(conn, "writing", [{"dev": "sda", "state": "writing"}])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    row = _one(conn)
    assert row["verdict"] == "NO_STALL_SEEN", row
    assert "stalled=0" in row["evidence"] and not any(e.startswith("would_give_s") for e in row["evidence"]), row["evidence"]


@pytest.mark.parametrize("bad", [
    _stand("sda", 40, "waiting_net"),           # the network, not the disk
    {**_stand("sda", 40), "stall_s": "40"},     # a string
    {**_stand("sda", 40), "stall_s": True},     # a bool is not a number
    {**_stand("sda", 40), "stall_s": -5},
    {**_stand("sda", 40), "state": "done"},     # only a drawer that is writing stands
])
def test_a_stand_that_is_not_a_whole_number_of_seconds_on_the_disk_is_not_seen(conn, bad):
    """(neg) the network, a string, a bool, a negative, a drawer that is not writing: none is a measurement."""
    _report(conn, "writing", [bad])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    assert _one(conn)["verdict"] == "NO_STALL_SEEN"


def test_one_machines_stand_is_not_anothers(conn):
    """(neg) the same device name on two machines of the wave: each row counts its own drawers only."""
    _report(conn, "writing", [_stand("sda", 100)], mac=MAC)
    _report(conn, "done", [{"dev": "sda", "state": "done"}], mac=OTHER)
    _report(conn, "done", [{"dev": "sda", "state": "done"}], mac=MAC)
    rows = {r["entity_key"]: r for r in _rows(conn)}
    assert rows[OTHER]["verdict"] == "NO_STALL_SEEN" and "longest_survived_s=100" in rows[MAC]["evidence"], rows


def test_a_progress_report_and_the_switch_off_record_nothing(conn):
    _report(conn, "writing", [_stand("sda", 40)])
    assert _rows(conn) == []
    db.set_setting(conn, veto.SETTING, "off")
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    assert _rows(conn) == []


def test_a_second_terminal_report_does_not_write_a_second_row(conn):
    _report(conn, "writing", [_stand("sda", 40)])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    _report(conn, "done", [{"dev": "sda", "state": "done"}])
    assert len(_rows(conn)) == 1


def test_a_device_that_is_not_a_name_is_not_seen_and_does_not_raise(conn):
    """(neg) `dev` is a number: no measurement is kept for it, both reports are ingested, and the row says nothing was seen."""
    _report(conn, "writing", [{"dev": 3, "state": "writing", "stall": "waiting_disk", "stall_s": 4}])
    _report(conn, "done", [{"dev": 3, "state": "done"}])
    assert _one(conn)["verdict"] == "NO_STALL_SEEN"
