"""#3104 (capture._verify_failed mutmut_30..38, _verify mutmut_189..226): the journal lines of the background
verification say WHICH machine and WHOM they are about, and the finished one says how many bytes it verified.

A `capture_failed` / `capture_done` row without `machine` is invisible in the machine's own history (#1296), and a
`done` that does not say the verified byte count is a verification the operator cannot read back. The tests above
(#3104 branches, gone, crash) read the task row and the staging area; these read the journal row itself."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from server.library import capture  # noqa: E402
from server.core.tasks import staging_dir  # noqa: E402

from test_capture_verify_branches_3104 import verifying  # noqa: E402,F401 -- fixture
from test_capture_verify_1470 import _task_row  # noqa: E402


def _rows(server, event: str, needle: str) -> list[dict]:
    return [dict(r) for r in server["ctx"].conn.execute(
        "SELECT user, detail, machine FROM journal WHERE event = ?", (event,)) if needle in r["detail"]]


def _task(server, tid: str) -> dict:
    return dict(server["ctx"].conn.execute(
        "SELECT mac, created_by, image_id, name FROM tasks WHERE id = ?", (tid,)).fetchone())


def test_a_failed_verification_is_journaled_on_the_machine_it_ran_for(server, images_root, verifying):
    tid, _image_id = verifying
    # the partition file itself, not its `.upload-sha256` sidecar: `iterdir` order is the filesystem's (#4911)
    next(p for p in staging_dir(images_root, tid).iterdir() if p.name.startswith("p1.") and p.suffix == ".zst").unlink()

    assert capture.run_verification(server["ctx"].conn, images_root, tid) == "failed"

    task = _task(server, tid)
    rows = _rows(server, "capture_failed", tid)
    assert len(rows) == 1, rows
    assert task["mac"] and rows[0]["machine"] == task["mac"], (task, rows)
    assert "partition file was never uploaded" in rows[0]["detail"], rows


def test_a_verified_capture_is_journaled_with_its_machine_its_author_and_its_byte_count(
        server, images_root, verifying):
    tid, image_id = verifying

    assert capture.run_verification(server["ctx"].conn, images_root, tid) == "done"

    task, row = _task(server, tid), _task_row(server, tid)
    total = row["verify_total"]
    assert total and row["verify_bytes"] == total, row
    done = _rows(server, "capture_done", image_id)
    assert len(done) == 1, done
    assert done[0]["machine"] == task["mac"] and done[0]["user"] == task["created_by"], (task, done)
    assert done[0]["detail"].startswith(f'{image_id} "{task["name"]}" verified {total} bytes in '), done
    assert done[0]["detail"].endswith("s"), done
