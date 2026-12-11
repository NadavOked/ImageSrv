"""#5001 -- a capture cut in the middle does not upload again the partitions that were uploaded and verified.

Partition level (blocks are the second slice). The rules, each of them a test below:

1. A capture that went silent (cable, power) keeps the partitions that are **whole**: the file and a
   `.upload-sha256` the server wrote at the end of a successful upload, whose sha256 the server computes again now.
   A partition that was in the middle of its upload has no record and is not kept. Every other failure (no room,
   a cancel) deletes everything, as before.
2. The new capture of the same machine **and** the same disk serial is offered those partitions and adopts them only
   when the sha256 the agent computed from the disk, the record and a re-read of the file are all equal. A file that
   does not match is deleted. Another serial, another machine, no serial: nothing.
3. The kept partitions live `RESUME_TTL_S` and then go (on use, and in the daily work-area sweep).
"""

from __future__ import annotations

import json
import os
import time
import types

import pytest

pytest.importorskip("fastapi")

from server.core.tasks import TOKEN_HEADER, staging_dir  # noqa: E402
from server.library import capture_resume, work_areas  # noqa: E402
from test_capture import (  # noqa: E402
    PART_A, PART_B, make_task, manifest_for, setup_build_machine, sha, task_token, wait_verified,
)
from test_silent_task_2905 import _sweep, _went_quiet  # noqa: E402

SERIAL = "S3Z9NB0K123456"
P1, P3 = "p1.esp.pcl.zst", "p3.windows.pcl.zst"


def _set_serial(ctx, task_id, serial=SERIAL):
    ctx.conn.execute("UPDATE tasks SET disk_serial = ? WHERE id = ?", (serial, task_id))
    ctx.conn.commit()


def _head(server, task_id):
    return {TOKEN_HEADER: task_token(server, task_id)}


def _put(server, task_id, name, data):
    return server["anon"].put(f"/api/v1/capture/{task_id}/files/{name}", content=data,
                              headers=_head(server, task_id))


def _kept_dirs(root):
    return sorted(p for p in root.iterdir() if p.name.startswith(capture_resume.RESUME_PREFIX))


def _cut_capture(server, *, serial=SERIAL, mac="aa:bb:cc:00:00:10"):
    """A capture whose p1 arrived whole, whose p3 was cut in the middle (no record), and whose machine went quiet."""
    ctx = server["ctx"]
    setup_build_machine(server, mac)
    task_id = make_task(server, mac).json()["id"]
    _set_serial(ctx, task_id, serial)
    assert _put(server, task_id, P1, PART_A).status_code == 200
    folder = staging_dir(ctx.library.root, task_id)
    (folder / P3).write_bytes(PART_B[:5])             # in the middle of its upload: the record is written only at the end
    _went_quiet(ctx, task_id)
    _sweep(ctx)
    return task_id


def _next_capture(server, serial=SERIAL, mac="aa:bb:cc:00:00:10"):
    task_id = make_task(server, mac).json()["id"]
    _set_serial(server["ctx"], task_id, serial)
    return task_id


def _offer(server, task_id):
    r = server["anon"].get(f"/api/v1/capture/{task_id}/resume", headers=_head(server, task_id))
    assert r.status_code == 200, r.text
    return r.json()["have"]


def _adopt(server, task_id, name, digest):
    r = server["anon"].post(f"/api/v1/capture/{task_id}/resume/{name}?sha256={digest}", headers=_head(server, task_id))
    assert r.status_code == 200, r.text
    return r.json()


def test_a_silent_capture_keeps_only_the_partitions_that_were_whole(server):
    root = server["ctx"].library.root
    task_id = _cut_capture(server)

    assert server["ctx"].conn.execute("SELECT state FROM tasks WHERE id = ?", (task_id,)).fetchone()["state"] == "failed"
    assert not staging_dir(root, task_id).exists(), "the work area of a failed capture is still deleted"
    (kept,) = _kept_dirs(root)
    assert (kept / P1).read_bytes() == PART_A
    assert (kept / (P1 + capture_resume.UPLOAD_SHA)).read_text().strip() == sha(PART_A)
    assert not (kept / P3).exists(), "a partition cut in the middle of its upload must not be kept"


def test_the_next_capture_of_the_same_disk_adopts_the_kept_partition_and_finishes(server):
    ctx = server["ctx"]
    _cut_capture(server)
    task_id = _next_capture(server)

    assert _offer(server, task_id) == [f"{P1} {sha(PART_A)}"]
    assert _adopt(server, task_id, P1, sha(PART_A)) == {"adopted": True, "bytes": len(PART_A)}
    assert (staging_dir(ctx.library.root, task_id) / P1).read_bytes() == PART_A
    resumed = [r["detail"] for r in ctx.conn.execute("SELECT detail FROM journal WHERE event = 'capture_resumed'")]
    assert resumed == [f"{task_id} {P1} bytes={len(PART_A)}"], "the bytes that were not sent again are counted on the server"

    assert _put(server, task_id, P3, PART_B).status_code == 200      # only the missing partition travels
    r = server["anon"].put(f"/api/v1/capture/{task_id}/manifest", content=json.dumps(manifest_for()).encode(),
                           headers=_head(server, task_id))
    assert r.status_code == 202, r.text
    assert wait_verified(server, task_id) == "done"
    assert not _kept_dirs(ctx.library.root) or not (_kept_dirs(ctx.library.root)[0] / P1).exists()


def test_a_sha256_that_the_disk_did_not_give_is_not_adopted_and_the_file_is_deleted(server):
    root = server["ctx"].library.root
    _cut_capture(server)
    task_id = _next_capture(server)

    assert _adopt(server, task_id, P1, sha(b"the disk changed")) == {"adopted": False}

    assert not (staging_dir(root, task_id) / P1).exists()
    assert _offer(server, task_id) == [], "a kept file that did not match is not offered again"


def test_the_server_reads_the_file_again_it_does_not_trust_its_own_record(server):
    root = server["ctx"].library.root
    _cut_capture(server)
    (kept,) = _kept_dirs(root)
    (kept / P1).write_bytes(b"rotted on the server disk")           # the record still says sha(PART_A)
    task_id = _next_capture(server)

    assert _adopt(server, task_id, P1, sha(PART_A)) == {"adopted": False}
    assert not (staging_dir(root, task_id) / P1).exists()


def test_a_file_that_rotted_before_the_keep_is_not_kept(server):
    ctx = server["ctx"]
    setup_build_machine(server)
    task_id = make_task(server, "aa:bb:cc:00:00:10").json()["id"]
    _set_serial(ctx, task_id)
    assert _put(server, task_id, P1, PART_A).status_code == 200
    (staging_dir(ctx.library.root, task_id) / P1).write_bytes(b"bit rot")   # the record is now a lie
    _went_quiet(ctx, task_id)
    _sweep(ctx)

    assert _kept_dirs(ctx.library.root) == []


def test_another_disk_serial_gets_nothing(server):
    _cut_capture(server)
    task_id = _next_capture(server, serial="OTHER-DISK-SERIAL")

    assert _offer(server, task_id) == []
    assert _adopt(server, task_id, P1, sha(PART_A)) == {"adopted": False}


def test_another_machine_gets_nothing(server):
    _cut_capture(server)
    setup_build_machine(server, "aa:bb:cc:00:00:11")
    task_id = _next_capture(server, mac="aa:bb:cc:00:00:11")

    assert _offer(server, task_id) == []


def test_a_capture_without_a_disk_serial_keeps_nothing(server):
    root = server["ctx"].library.root
    _cut_capture(server, serial=None)

    assert _kept_dirs(root) == [], "no serial = no way to bind the partitions to the disk"


def test_a_failure_that_is_not_a_cut_deletes_everything(server, monkeypatch):
    """No room (507) is the server's own refusal: the partitions that arrived are not worth keeping."""
    import server.library.capture as capmod
    ctx = server["ctx"]
    setup_build_machine(server)
    task_id = make_task(server, "aa:bb:cc:00:00:10").json()["id"]
    _set_serial(ctx, task_id)
    assert _put(server, task_id, P1, PART_A).status_code == 200
    monkeypatch.setattr(capmod.shutil, "disk_usage", lambda path: types.SimpleNamespace(total=10 ** 12, used=10 ** 12 - 4, free=4))

    assert _put(server, task_id, P3, PART_B).status_code == 507

    assert _kept_dirs(ctx.library.root) == []


def test_the_kept_partitions_expire(server):
    root = server["ctx"].library.root
    _cut_capture(server)
    (kept,) = _kept_dirs(root)
    task_id = _next_capture(server)
    later = time.time() + capture_resume.RESUME_TTL_S + 60

    doomed, _ = work_areas.plan(server["ctx"].conn, root, now=later)
    assert [p for p, _label in doomed if p == kept], "the daily sweep removes an expired keep"
    before, _ = work_areas.plan(server["ctx"].conn, root, now=time.time())
    assert not [p for p, _label in before if p == kept], "and does not touch one that is within its time"

    mac = server["ctx"].conn.execute("SELECT mac FROM tasks WHERE id = ?", (task_id,)).fetchone()["mac"]
    assert capture_resume.offer(root, mac, SERIAL, now=later) == {}
    assert not kept.exists(), "an offer after the TTL deletes it too"
