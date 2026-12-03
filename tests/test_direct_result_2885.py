"""#2885 (חבילת 01/12 פריט 3) -- מה קרה לכל מגירה אחרי סבב ישיר, בדוק המשימות.

`/tasks[].round.drawers`: נכתב ואומת / נכשל + סיבה / בוטל / המשכפל הפסיק לדווח -- לפי `written_serials`, `skipped_serials`,
`cancelled_serials` ו-`session_members.targets_json`. מגירה בלי ראיה אינה "נכתבה". סבב פעיל = `null`. וגם: מי פתח את הסבב ומתי.
"""

from __future__ import annotations

import json

from test_direct_task_targets_2885 import _task  # noqa: F401
from test_directsend import MAC  # noqa: F401

SLOTS = [{"mac": "aa:bb:cc:00:09:01", "ports": [1, 2, 3, 4],
          "expect": {"1": "W1", "2": "F2", "3": "S3", "4": "C4"}}, {"mac": "aa:bb:cc:00:09:02", "ports": [1], "expect": {}}]


def _round(server, state="closed", written=("W1",), skipped=("S3",), cancelled=("C4",), targets=None, slots=SLOTS):
    conn = server["ctx"].conn
    _task(server, state="done")
    conn.execute(
        "INSERT INTO room_rounds (id, image_id, target_drives, written_drives, written_serials, skipped_serials, cancelled_serials,"
        " target_slots_json, state, failed_reason, opened_by, created_at, source_kind, source_task_id, wave_session_id)"
        " VALUES ('room_r', 'live_1', 5, ?, ?, ?, ?, ?, ?, NULL, 'admin', '2026-12-01T09:00:00+00:00', 'build_disk', 'tsk_2885', 'ses_w')",
        (len(written), json.dumps(list(written)), json.dumps(list(skipped)), json.dumps(list(cancelled)), json.dumps(slots), state))
    if targets is not None:
        conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                     " last_join_at) VALUES ('ses_w', 'grp_CLONERS', 'live_1', 'ROOM', 1, 60, 'closed', 'admin', 'x', 0)")
        conn.execute("INSERT INTO session_members (session_id, mac, state, targets_json, updated_at) VALUES ('ses_w', 'aa:bb:cc:00:09:01',"
                     " 'done', ?, 'x')", (json.dumps(targets),))
    conn.commit()


def _drawers(server):
    (row,) = [t for t in server["admin"].get("/api/console/tasks").json() if t["id"] == "tsk_2885"]
    return row["round"]


def test_each_drawer_has_its_own_result_and_reason(server):
    _round(server, targets=[{"serial": "F2", "state": "failed", "error": "אבדו בייטים בבלוק 41,200"}])
    got = _drawers(server)
    states = [(d["state"], d["reason"]) for d in got["drawers"]]
    assert states == [("written", ""), ("failed", "אבדו בייטים בבלוק 41,200"), ("failed", "המגירה דולגה כאדומה ולא נכתבה"),
                      ("cancelled", ""), ("unknown", "")]
    assert got["opened_by"] == "admin" and got["created_at"] == "2026-12-01T09:00:00+00:00"


def test_a_drawer_nobody_reported_is_silent_never_written(server):
    _round(server, written=(), skipped=(), cancelled=(), slots=SLOTS[:1])
    assert [d["state"] for d in _drawers(server)["drawers"]] == ["silent"] * 4
    assert _drawers(server)["drawers"][0]["reason"] == "המשכפל הפסיק לדווח לפני שהאימות הסתיים"


def test_an_active_round_has_no_result_yet(server):
    _round(server, state="active")
    assert _drawers(server)["drawers"] is None


def test_a_damaged_selection_is_no_result_not_an_error(server):
    _round(server, slots=[])
    assert _drawers(server)["drawers"] == [] or _drawers(server)["drawers"] is None


def test_the_drawer_number_follows_the_machines_stored_drawer_map(server):
    """`machines.drawer_slots` is a JSON string: it reached `effective` as a list, and the first stored map raised TypeError."""
    conn = server["ctx"].conn
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at, drawer_slots) VALUES (?, '09', 'grp_CLONERS', 'x', ?)",
                 ("aa:bb:cc:00:09:01", json.dumps(["sata:3", "sata:1", "sata:2", "sata:4"])))
    conn.commit()
    _round(server, targets=[])
    assert [d["drawer"] for d in _drawers(server)["drawers"]][:4] == [2, 3, 1, 4]
