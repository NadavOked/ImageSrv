"""#3676 (group (b) of #3653), S47: the orphan work areas the server sweeps by itself are a row in `brain_decisions`.

Nadav 01/12: the automatic deletion stays (the 18/10 decision). The Issue's fourth "done" line is that **no automatic deletion in
`work_areas` / `housekeeping` runs without a record in the channel**: until now a sweep wrote only the journal lines
`work_area_swept` / `work_area_kept`, and the brain's history (the one place that says what the server decided and did) had nothing.
This slice is the S47 half: every sweep that deletes something writes one row, rule ``B3676``, action ``WORK_AREA_SWEEP``, verdict
``SWEPT``, entity ``server`` / ``work_areas``. S51 (the retention of tables) is the other deletion and is not here.

Nothing about the deletion changed: the threshold (24 hours of no write), what is swept and what is kept are the tests of
`test_work_areas.py`, and they are not touched.

**Negative control (bakara-shlilit):** `server/library/work_areas.py`, `server/brain/usersetting.py`, `server/brain/say.py` and
`server/brain/catalog.toml` back at the base: the sweep still deletes and still writes the journal, but the history has no row (the
behavioural tests fail on the empty `[row]` / the missing decision), and the catalog test fails on `record_sweep`. The (guard) tests
assert what the base also does: a sweep that deleted nothing records nothing, and a brain that fell does not stop the sweep.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.brain import memory
from server.db import connect
from server.library.work_areas import STALE_AFTER_S, sweep

NOW = "2026-12-06T00:27:28+00:00"
REPO = Path(__file__).resolve().parent.parent


@pytest.fixture()
def conn(tmp_path: Path):
    return connect(tmp_path / "imagesrv.db")


def add_task(conn, task_id: str, state: str) -> None:
    conn.execute(
        "INSERT INTO tasks (id, mac, type, disk, image_id, name, state, created_by, created_at, updated_at)"
        " VALUES (?, 'aa:bb:cc:00:00:10', 'capture', 'sda', 'img_a8df93', 'Windows 11 Base', ?, 'nadav', ?, ?)",
        (task_id, state, NOW, NOW))
    conn.commit()


def make_area(root: Path, name: str, size: int = 4096) -> Path:
    area = root / name
    area.mkdir(parents=True)
    (area / "p1.esp.pcl.zst").write_bytes(b"x" * size)
    return area


def _rows(conn):
    return [d for d in memory.decisions(conn, rule="B3676", limit=50) if d["action"] == "WORK_AREA_SWEEP"]


def _ev(row):
    return dict(e.split("=", 1) for e in row["evidence"] if "=" in e)


def test_a_sweep_that_deleted_work_areas_is_a_decision_with_count_room_and_threshold(conn, tmp_path):
    root = tmp_path / "images"
    for task_id, size in (("tsk_e265", 1024), ("tsk_13c0", 3072)):
        add_task(conn, task_id, "failed")
        make_area(root, f".capture-{task_id}", size=size)

    assert sorted(sweep(conn, root)["swept"]) == ["tsk_13c0", "tsk_e265"]

    [row] = _rows(conn)
    assert (row["rule"], row["mode"], row["verdict"], row["entity_kind"], row["entity_key"]) == (
        "B3676", "enforce", "SWEPT", "server", "work_areas"), row
    ev = _ev(row)
    assert (ev["swept"], ev["freed_bytes"], ev["stale_after_s"]) == ("2", "4096", str(STALE_AFTER_S)), ev
    assert set(ev["ids"].split(",")) == {"tsk_13c0", "tsk_e265"} and "more" not in ev, ev
    assert row["outcome"] and "4.0KB" in row["outcome"], row          # the decision is closed: the deletion already happened


def test_a_sweep_that_deleted_nothing_records_nothing(conn, tmp_path):
    """(guard) A live task's area is kept, and "kept" is the journal's business, not a decision."""
    root = tmp_path / "images"
    add_task(conn, "tsk_live", "running")
    make_area(root, ".capture-tsk_live")

    assert sweep(conn, root)["swept"] == []

    assert _rows(conn) == []
    assert (root / ".capture-tsk_live").is_dir()


def test_a_delete_that_did_not_finish_is_not_a_recorded_deletion(conn, tmp_path, monkeypatch):
    """Principle 5 on the record too: the row counts what the disk says is gone, not what `rmtree` returned."""
    root = tmp_path / "images"
    add_task(conn, "tsk_stuck", "failed")
    make_area(root, ".capture-tsk_stuck")
    monkeypatch.setattr("server.library.work_areas.shutil.rmtree", lambda path: None)   # "succeeds" and deletes nothing

    assert sweep(conn, root)["swept"] == []

    assert _rows(conn) == []


def test_only_the_first_twenty_ids_are_in_the_row_and_the_rest_are_counted(conn, tmp_path):
    root = tmp_path / "images"
    for n in range(23):
        add_task(conn, f"tsk_{n:04d}", "failed")
        make_area(root, f".capture-tsk_{n:04d}", size=10)

    assert len(sweep(conn, root)["swept"]) == 23

    [row] = _rows(conn)
    ev = _ev(row)
    assert ev["swept"] == "23" and len(ev["ids"].split(",")) == 20 and ev["more"] == "3", ev


def test_a_brain_that_fell_does_not_stop_the_sweep(conn, tmp_path):
    """(guard) The deletion is the server's own work and the journal still says it; the record is best effort (`memory.record` -> None)."""
    root = tmp_path / "images"
    add_task(conn, "tsk_1b82", "failed")
    make_area(root, ".capture-tsk_1b82")
    conn.execute("DROP TABLE brain_decisions")
    conn.commit()

    assert sweep(conn, root)["swept"] == ["tsk_1b82"]

    assert not (root / ".capture-tsk_1b82").exists()
    assert "tsk_1b82" in conn.execute("SELECT detail FROM journal WHERE event = 'work_area_swept'").fetchone()[0]


def test_the_history_line_of_a_sweep_is_in_hebrew(conn, tmp_path):
    root = tmp_path / "images"
    add_task(conn, "tsk_db79", "failed")
    make_area(root, ".capture-tsk_db79", size=5 * 1024 * 1024)
    sweep(conn, root)

    [row] = _rows(conn)
    assert "WORK_AREA_SWEEP" not in row["line_he"] and "SWEPT" not in row["line_he"], row["line_he"]
    assert "5.0MB" in row["reason"] or "5.0MB" in row["line_he"], row


def test_the_server_that_comes_up_records_the_sweep_it_made(tmp_path, images_root):
    """End to end (the same path as `test_work_areas.py::test_the_server_sweeps_when_it_comes_up`): the startup sweep reaches the history."""
    from server.app import create_app

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    before = connect(data_dir / "imagesrv.db")
    add_task(before, "tsk_0930", "failed")
    make_area(images_root, ".capture-tsk_0930", size=7168)

    app = create_app(data_dir, images_root, "http://10.44.12.10:7712")

    [row] = _rows(app.state.ctx.conn)
    assert _ev(row)["ids"] == "tsk_0930" and _ev(row)["freed_bytes"] == "7168", row


def test_the_catalog_says_where_the_sweep_is_recorded():
    with (REPO / "server" / "brain" / "catalog.toml").open("rb") as f:
        items = {it["id"]: it for it in tomllib.load(f)["item"]}
    where = {(a["file"], a["symbol"]) for a in items["B3676"]["also"]}
    assert ("server/brain/usersetting.py", "record_sweep") in where, where
    assert ("server/library/work_areas.py", "sweep") in where, where
    assert "record_sweep" in (REPO / "server" / "brain" / "usersetting.py").read_text(encoding="utf-8")
