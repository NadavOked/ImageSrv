"""#4416 (Low, security): a direct send's uploads are bounded BEFORE the manifest.

`INDEX_MAX` / `HEAD_MAX` are the ceiling of one body, and `MAX_UPLOADS` bounds how many are read at once -- nothing
bounded the partition number or the total, until `seal` (after the manifest). A holder of the build machine's task
token could upload indexes for partition numbers without end and fill the server's disk (a full disk hurts the DB and
every other round). Now:

- a partition number outside 1..`MAX_PART` is refused 400 by name, before its body is read, and fails the task;
- a live image keeps the files of at most `MAX_SERVED_PARTITIONS` partitions: the 11th new number is refused by name;
- the bytes one live image keeps are capped (`DirectChunks.total_max`): past it, refused by name;
- a normal send (partitions 1..10, each uploaded again) is untouched.

**Negative control** (the PR's body has the numbers): with `server/rounds/directchunk.py` back at the base commit, the
number 0, 129, the 11th partition and the over-total upload each get 200, and each test fails on its own assertion.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_direct_server import _index, _setup, _token, _upload
from test_server_room import room, room_server  # noqa: F401 -- room_server is a fixture

from server.core.tasks import TOKEN_HEADER
from server.rounds import directchunk


def _state(room_server, task_id: str) -> str:
    return room_server["ctx"].conn.execute("SELECT state FROM tasks WHERE id = ?", (task_id,)).fetchone()["state"]


def _raw_put(room_server, task_id: str, part: int, body: bytes):
    return room_server["anon"].put(f"/api/v1/direct/{task_id}/index/{part}", content=body,
                                   headers={TOKEN_HEADER: _token(room_server, task_id)})


@pytest.mark.parametrize("part", [0, -1, directchunk.MAX_PART + 1, 100000])
def test_a_partition_number_outside_the_range_is_refused_by_name_and_fails_the_task(room_server, part):
    opened = _setup(room_server)
    refused = _raw_put(room_server, opened["task_id"], part, _index())
    assert refused.status_code == 400 and refused.json()["code"] == "bad_part", refused.text
    assert "not a partition number" in refused.json()["error"]
    assert _state(room_server, opened["task_id"]) == "failed"
    assert room_server["ctx"].direct_chunk.store.held(opened["image_id"]) == {}


def test_the_bounds_of_the_range_are_accepted(room_server):
    opened = _setup(room_server)
    for part in (1, directchunk.MAX_PART):
        assert _upload(room_server, opened["task_id"], "index", part, _index()).status_code == 200


def test_the_eleventh_new_partition_is_refused_by_name_and_fails_the_task(room_server):
    opened = _setup(room_server)
    index = _index()
    for part in range(1, directchunk.MAX_SERVED_PARTITIONS + 1):
        assert _upload(room_server, opened["task_id"], "index", part, index).status_code == 200, part
    # a partition that is already held can be uploaded again (a retry), only a new number is refused
    assert _upload(room_server, opened["task_id"], "index", 1, index).status_code == 200
    refused = _upload(room_server, opened["task_id"], "index", directchunk.MAX_SERVED_PARTITIONS + 1, index)
    assert refused.status_code == 400 and "at most" in refused.json()["detail"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"
    held = room_server["ctx"].direct_chunk.store.held(opened["image_id"])
    assert sorted(held) == list(range(1, directchunk.MAX_SERVED_PARTITIONS + 1))


def test_an_upload_past_the_total_of_the_image_is_refused_by_name_and_fails_the_task(room_server):
    opened = _setup(room_server)
    live = room_server["ctx"].direct_chunk
    index = _index()
    assert _upload(room_server, opened["task_id"], "index", 1, index).status_code == 200
    live.total_max = sum(live.store.held(opened["image_id"]).values()) + len(index) - 1   # the next one does not fit
    refused = _raw_put(room_server, opened["task_id"], 2, index)
    assert refused.status_code == 400 and "would pass" in refused.json()["detail"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"
    assert sorted(live.store.held(opened["image_id"])) == [1]
