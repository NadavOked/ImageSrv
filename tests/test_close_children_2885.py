"""#2885 -- a task the server closes itself closes its targets too.

tsk_2976 (work server, 11/11): the task was `done`, and the only entry in `targets_json` (the source
disk) stayed `waiting` -- the dock drew a bar that looked stuck. The agent now closes its own target and
`reports._ingest_task` closes any target still open when an agent's final report arrives
(tests/test_direct_task_targets_2885.py). The two other places where the SERVER ends a task, with no
report from the agent, did not: `ups.stop_all_work` (the UPS battery is low) and
`reconcile_on_start` (the server came back and the run was lost). A parent in a final state closes its
children there too, with the parent's own state, and a target that is already final does not move.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.rounds import reconcile
from server.system import ups

MAC = "aa:bb:cc:00:00:2b"


def _task(conn, task_id: str, kind: str, state: str, targets, image: str = "live_2885") -> None:
    stored = None if targets is None else json.dumps(targets)
    conn.execute(
        "INSERT INTO tasks (id, mac, type, disk, image_id, name, state, created_by, created_at, updated_at, token,"
        " targets_json) VALUES (?, ?, ?, 'sda', ?, 'n', ?, 'admin', 'x', 'x', ?, ?)",
        (task_id, MAC, kind, image, state, "t" * 48, stored))
    conn.commit()


def _targets(conn, task_id: str):
    raw = conn.execute("SELECT targets_json FROM tasks WHERE id = ?", (task_id,)).fetchone()["targets_json"]
    return None if raw is None else json.loads(raw)


def _states(conn, task_id: str) -> list[str]:
    return [t["state"] for t in _targets(conn, task_id)]


def _state(conn, task_id: str) -> str:
    return conn.execute("SELECT state FROM tasks WHERE id = ?", (task_id,)).fetchone()["state"]


# --- the UPS stops the work ----------------------------------------------------------------------


def test_stop_all_work_closes_the_open_targets_of_a_running_task_with_its_own_state(server):
    conn = server["ctx"].conn
    _task(conn, "tsk_dir", "direct_send", "running", [{"dev": "sda", "state": "waiting"}])
    _task(conn, "tsk_cap", "capture", "running", [
        {"dev": "sda1", "state": "writing", "bytes_written": 5}, {"dev": "sda2", "state": "done"},
        {"dev": "sda3", "state": "failed", "error": "x"}])
    ups.stop_all_work(server["ctx"], "סוללת ה-UPS נמוכה")
    assert _state(conn, "tsk_dir") == "failed" and _states(conn, "tsk_dir") == ["failed"]
    assert _states(conn, "tsk_cap") == ["failed", "done", "failed"]
    # the target keeps what it reported, only its state moves
    assert _targets(conn, "tsk_cap")[0]["bytes_written"] == 5 and _targets(conn, "tsk_cap")[2]["error"] == "x"


def test_stop_all_work_leaves_a_task_that_was_not_running_alone(server):
    conn = server["ctx"].conn
    _task(conn, "tsk_done", "direct_send", "done", [{"dev": "sda", "state": "waiting"}])
    ups.stop_all_work(server["ctx"], "סוללת ה-UPS נמוכה")
    assert _state(conn, "tsk_done") == "done" and _states(conn, "tsk_done") == ["waiting"]


@pytest.mark.parametrize("stored", [None, "not json", json.dumps({"dev": "sda"})])
def test_a_task_with_no_usable_targets_is_failed_and_its_targets_stay_as_they_were(server, stored):
    conn = server["ctx"].conn
    _task(conn, "tsk_odd", "capture", "running", None)
    if stored is not None:
        conn.execute("UPDATE tasks SET targets_json = ? WHERE id = 'tsk_odd'", (stored,))
        conn.commit()
    ups.stop_all_work(server["ctx"], "סוללת ה-UPS נמוכה")
    assert _state(conn, "tsk_odd") == "failed"
    assert conn.execute("SELECT targets_json FROM tasks WHERE id = 'tsk_odd'").fetchone()["targets_json"] == stored


# --- the server came back --------------------------------------------------------------------------


def test_a_capture_the_restart_lost_closes_its_targets_as_failed(server, tmp_path: Path):
    conn = server["ctx"].conn
    _task(conn, "tsk_lost", "capture", "running", [{"dev": "sda1", "state": "writing"}, {"dev": "sda2", "state": "done"}])
    _task(conn, "tsk_ver", "capture", "verifying", [{"dev": "sda1", "state": "verifying"}], image="gone_img")
    reconcile.reconcile_on_start(conn, tmp_path)
    assert _state(conn, "tsk_lost") == "failed" and _states(conn, "tsk_lost") == ["failed", "done"]
    assert _state(conn, "tsk_ver") == "failed" and _states(conn, "tsk_ver") == ["failed"]


def test_a_capture_whose_image_landed_closes_its_targets_as_done(server, tmp_path: Path):
    conn = server["ctx"].conn
    (tmp_path / "img_landed").mkdir()
    (tmp_path / "img_landed" / "manifest.json").write_text("{}", encoding="utf-8")
    _task(conn, "tsk_ok", "capture", "running", [{"dev": "sda1", "state": "writing"}], image="img_landed")
    reconcile.reconcile_on_start(conn, tmp_path)
    assert _state(conn, "tsk_ok") == "done" and _states(conn, "tsk_ok") == ["done"]
