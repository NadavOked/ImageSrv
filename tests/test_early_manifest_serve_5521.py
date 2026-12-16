"""#5521 (child of #5196, condition 4 of #4280): the receiver READS the early manifest -- the server serves it.

The early manifest (`PUT .../manifest-early`, #5519) was kept and never handed out: a drawer that joins a round whose final manifest
is not there yet (it stays 404 until the stream closes, condition 7) had nothing to read before its GPT is written, and
`do_restore_drawers` died on the 404. `GET /api/v1/images/live_.../manifest-early` is that door: the same gate as the segments
(`source_gate`: lease, registered machine, member of an open round of THIS image; a ceiling per source address), the body exactly as
kept, and `404 no_early` when none was sent -- the final manifest of the image (`.../manifest`) is not this route and stays 404.

**Negative control** (the PR's body has the numbers): with `server/agent/api.py` and `server/rounds/directchunk.py` back at the base the
route does not exist, and each test here fails on its own assertion.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_direct_server import _setup
from test_direct_stream_index_5006 import _early, _get, _on, _send_early
from test_server_room import room, room_server  # noqa: F401 -- room_server is a fixture

from server.agent import identity
from server.rounds import directchunk


def test_the_layout_that_was_sent_is_what_the_receiver_reads(room_server):
    opened = _setup(room_server)
    _on(room_server)
    assert _send_early(room_server, opened["task_id"]).status_code == 200
    got = _get(room_server, f"{opened['image_id']}/manifest-early")
    assert got.status_code == 200, got.text
    assert got.json() == {**_early(), "id": opened["image_id"]}, "the layout as the source sent it, stamped with the image's id"
    assert "total_compressed_bytes" not in got.json() and "sha256" not in got.json()["partitions"][0]


def test_no_early_manifest_is_a_404_by_name_and_the_final_manifest_is_not_it(room_server):
    opened = _setup(room_server)
    _on(room_server)
    none = _get(room_server, f"{opened['image_id']}/manifest-early")
    assert none.status_code == 404 and none.json()["code"] == "no_early", none.text
    _send_early(room_server, opened["task_id"])
    final = _get(room_server, f"{opened['image_id']}/manifest")
    assert final.status_code == 404, "the manifest of a live image stays 404 until it is closed (condition 7)"


def test_the_mode_off_or_an_image_of_the_library_has_none(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    _send_early(room_server, opened["task_id"])
    live.stream_index = lambda: False
    off = _get(room_server, f"{opened['image_id']}/manifest-early")
    assert off.status_code == 404 and off.json()["code"] == "no_early", off.text
    live.stream_index = lambda: True
    lib = _get(room_server, "img_7f3a91/manifest-early")
    assert lib.status_code == 404, lib.text


def test_the_copy_that_is_served_is_not_the_one_that_is_kept(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    _send_early(room_server, opened["task_id"])
    first = _get(room_server, f"{opened['image_id']}/manifest-early").json()
    first["partitions"].clear()
    assert _get(room_server, f"{opened['image_id']}/manifest-early").json() == {**_early(), "id": opened["image_id"]}
    assert live.early.get(opened["image_id"]) == _early()


def test_it_goes_through_the_gate_of_the_segments_and_has_a_ceiling_per_source(room_server, tmp_path):
    opened = _setup(room_server)
    live = _on(room_server)
    _send_early(room_server, opened["task_id"])
    path = f"{opened['image_id']}/manifest-early"
    assert _get(room_server, path).status_code == 200
    live.segment_rate = directchunk.RateCap(2, 60.0)
    answers = [_get(room_server, path).status_code for _ in range(4)]
    assert answers == [200, 200, 429, 429]
    live.segment_rate = directchunk.RateCap(100, 60.0)
    room_server["ctx"].leases = identity.LeaseFile(tmp_path / "no-such-leases")      # the gate cannot say who is asking
    refused = _get(room_server, path)
    assert refused.status_code == 403 and refused.json()["code"] == "identity_unverifiable", refused.text
    assert b"partitions" not in refused.content, "a refused request is not told the layout"
