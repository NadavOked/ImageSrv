"""#3104 (capture._verify_failed / _verify, the "gone" answers): a verification that finds its task already decided touches nothing.

`_verify_failed` writes `failed` only `WHERE state = 'verifying'`, and answers `gone` when no row changed: if someone else
decided the task first (the operator cancelled it, a restart finished it), the late verifier must not turn a `done` task
`failed`, delete its staging area, or journal a failure that did not happen. mutmut removed the `AND state = 'verifying'`
and flipped the `if not changed` branch; no test noticed (#3104). Both tests read the value that the other path would
change: the task row, the staging directory, the journal.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from server.library import capture  # noqa: E402
from server.core.tasks import staging_dir  # noqa: E402

from test_capture_verify_branches_3104 import verifying  # noqa: E402,F401 -- fixture
from test_capture_verify_1470 import _journal, _task_row  # noqa: E402


def _decide_elsewhere(server, tid: str) -> None:
    """Another path decided the task between the verifier's read and its write: `verifying` -> `done`."""
    with capture._write_lock:
        server["ctx"].conn.execute("UPDATE tasks SET state = 'done', error = NULL WHERE id = ?", (tid,))
        server["ctx"].conn.commit()


def test_a_verification_of_a_task_that_is_no_longer_verifying_changes_nothing(server, images_root, verifying):
    tid, _image_id = verifying
    _decide_elsewhere(server, tid)

    assert capture.run_verification(server["ctx"].conn, images_root, tid) == "gone"

    row = _task_row(server, tid)
    assert row["state"] == "done" and not row["error"], row
    assert staging_dir(images_root, tid).is_dir(), "the staging area of a task that is not ours was deleted"
    assert not any(tid in d for d in _journal(server["ctx"], "capture_failed"))


def test_a_late_failure_does_not_overwrite_a_task_someone_else_decided(server, images_root, verifying):
    """`_verify_failed` itself, called after the task left `verifying`: `gone`, not `failed`."""
    tid, _image_id = verifying
    _decide_elsewhere(server, tid)

    assert capture._verify_failed(server["ctx"].conn, images_root, tid, "a reason that came too late") == "gone"

    row = _task_row(server, tid)
    assert row["state"] == "done" and "too late" not in (row["error"] or ""), row
    assert staging_dir(images_root, tid).is_dir(), "the staging area was deleted by a verifier that lost the race"
    assert not any(tid in d for d in _journal(server["ctx"], "capture_failed"))


def test_the_same_call_on_a_verifying_task_does_fail_it(server, images_root, verifying):
    """The positive control: both tests above pass for a `_verify_failed` that does nothing at all, and this one does not."""
    tid, _image_id = verifying

    assert capture._verify_failed(server["ctx"].conn, images_root, tid, "the reason") == "failed"

    row = _task_row(server, tid)
    assert row["state"] == "failed" and "the reason" in row["error"], row
    assert not staging_dir(images_root, tid).exists()
    assert any(tid in d and "the reason" in d for d in _journal(server["ctx"], "capture_failed"))
