"""#5519 (child of #5196, condition 4 of #4280): the layout of a live image is committed before its data.

A drawer writes the GPT before the final manifest exists, and the final manifest of the segments mode closes only the INDEX
(`index_chain`). So the layout (partitions, file systems, types) is sent first, as an early manifest, and:

- it is the final manifest minus what the data decides (`earlymanifest.LATE_TOP`, `LATE_PART`): one of those in it is refused by
  name; it is final (the same body is the same, another fails the task); the restore gate (#381) runs on it already;
- a stream does not open without it, and it is not taken after a stream opened;
- the final manifest of a stream must be it, field by field -- changed, added, gone, a partition more or less, each by name,
  with nothing kept -- and a final manifest with no early one before it is refused.

**Negative control** (the PR's body has the numbers): with `server/rounds/earlymanifest.py`, `directchunk.py` and `direct.py`
back at the base, the route is 404 and a stream opens with no layout and closes with another.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from test_direct_server import _live_manifest, _put_manifest, _setup
from test_direct_stream_index_5006 import _early, _header, _on, _open, _put, _send_early, _state
from test_server_room import room_server  # noqa: F401 -- room_server is a fixture

from server.rounds import earlymanifest as em


def _task_error(room_server, task_id: str) -> str:
    return room_server["ctx"].conn.execute("SELECT error FROM tasks WHERE id = ?", (task_id,)).fetchone()["error"] or ""


def _final(early: dict | None = None, **top) -> dict:
    """What the final manifest is: the early one plus what only the data decides (a chain that is not the segments' -- these
    tests are about the layout, which is looked at before the chain)."""
    manifest = {**(early if early is not None else _early()), "total_compressed_bytes": 4096, **top}
    manifest["partitions"] = [{**p, "sha256": "ab" * 32, "index_chain": "cd" * 32, "chunk_b3": "ef" * 32}
                              for p in manifest["partitions"]]
    return manifest


# ---- the shape of an early manifest -------------------------------------------------------------------------------------


def test_the_layout_is_an_early_manifest():
    assert em.early_refusal(_early()) is None


@pytest.mark.parametrize("field", sorted(em.LATE_TOP))
def test_what_the_data_decides_is_refused_by_name_at_the_top(field):
    why = em.early_refusal({**_early(), field: 4096})
    assert why is not None and field in why and "before the data" in why


@pytest.mark.parametrize("field", sorted(em.LATE_PART))
def test_what_the_data_decides_is_refused_by_name_in_a_partition(field):
    early = _early()
    early["partitions"][0][field] = "ab" * 32
    why = em.early_refusal(early)
    assert why is not None and field in why and "partition 1" in why


@pytest.mark.parametrize("damage", ["schema", "none", "empty", "twice", "bool_index", "bad_file", "no_file", "not_dict"])
def test_a_manifest_that_is_not_a_layout_is_refused(damage):
    early = _early()
    if damage == "schema":
        early["schema"] = 2
    elif damage == "none":
        early.pop("partitions")
    elif damage == "empty":
        early["partitions"] = []
    elif damage == "twice":
        early["partitions"].append(dict(early["partitions"][0]))
    elif damage == "bool_index":
        early["partitions"][0]["index"] = True
    elif damage == "bad_file":
        early["partitions"][0]["file"] = "../p1.esp.pcl.zst"
    elif damage == "no_file":
        early["partitions"][0]["file"] = None          # a swap only: nothing streams
    else:
        early["partitions"] = ["p1"]
    assert em.early_refusal(early) is not None
    assert em.early_refusal([early]) is not None


# ---- the final manifest is the early one ----------------------------------------------------------------------------------


def test_the_final_manifest_is_the_early_one_plus_what_the_data_decides():
    assert em.layout_mismatch(_early(), _final()) is None


def test_a_changed_field_is_named_at_the_top_and_in_a_partition():
    early = _early()
    assert "disk_guid" in em.layout_mismatch(early, _final(disk_guid="047B3400-0000-0000-0000-0000003AEE01"))
    final = _final()
    final["partitions"][0]["fs"] = "ntfs"
    assert em.layout_mismatch(early, final) == "partition 1: fs differs from the early manifest"


def test_a_field_that_was_added_or_dropped_is_named():
    early = _early()
    assert "boot_ca" in em.layout_mismatch(early, _final(boot_ca=["x"]))
    dropped = _final()
    dropped.pop("family")
    assert "family" in em.layout_mismatch(early, dropped)
    extra = _final()
    extra["partitions"][0]["attrs"] = "0000000000000000"
    assert em.layout_mismatch(early, extra) == "partition 1: attrs differs from the early manifest"


def test_a_partition_more_or_less_is_named():
    early = _early()
    more = _final()
    more["partitions"].append({**more["partitions"][0], "index": 2, "file": "p2.win.pcl.zst"})
    assert em.layout_mismatch(early, more) == "partition 2 is not in the early manifest"
    less = _final()
    less["partitions"] = []
    assert em.layout_mismatch(early, less) == "partition 1 is in the early manifest and not in this one"


@pytest.mark.parametrize("was, now", [(True, 1), (1, 1.0), (0, False), ("1", 1)])
def test_values_are_compared_as_json_so_true_is_not_one(was, now):
    early = {**_early(), "x": was}
    assert em.layout_mismatch(early, _final(early, x=now)) == "the manifest differs from the early manifest in x"


def test_a_partition_that_cannot_be_compared_is_refused_and_not_passed():
    final = _final()
    final["partitions"] = [final["partitions"][0], final["partitions"][0]]
    assert "malformed" in em.layout_mismatch(_early(), final)


# ---- what the server keeps -------------------------------------------------------------------------------------------------


def test_the_server_keeps_one_early_manifest_to_an_image_and_hands_out_copies():
    kept = em.EarlyManifests()
    assert kept.put("live_aaaaaaaa", _early(), started=False) == "stored"
    assert kept.put("live_aaaaaaaa", _early(), started=True) == "same", "a retry after the stream opened is the same body"
    assert kept.put("live_aaaaaaaa", {**_early(), "x": 1}, started=False) == "changed"
    got = kept.get("live_aaaaaaaa")
    got["partitions"].clear()
    assert kept.get("live_aaaaaaaa") == _early(), "what was handed out is a copy"
    kept.forget("live_aaaaaaaa")
    assert kept.get("live_aaaaaaaa") is None and not kept.has("live_aaaaaaaa")


def test_an_early_manifest_after_a_stream_opened_is_late_and_the_table_is_capped():
    kept = em.EarlyManifests()
    assert kept.put("live_aaaaaaaa", _early(), started=True) == "late"
    for k in range(em.IMAGES_MAX):
        assert kept.put(f"live_{k:08x}", _early(), started=False) == "stored"
    assert kept.put("live_ffffffff", _early(), started=False) == "full"
    assert len(kept.images()) == em.IMAGES_MAX


# ---- the route ---------------------------------------------------------------------------------------------------------------


def test_the_route_is_off_with_the_mode_and_takes_the_layout_with_it(room_server):
    opened = _setup(room_server)
    off = _send_early(room_server, opened["task_id"])
    assert off.status_code == 404 and off.json()["code"] == "no_stream_index", off.text
    live = _on(room_server)
    taken = _send_early(room_server, opened["task_id"])
    assert taken.status_code == 200 and taken.json() == {"ok": True, "status": "stored"}, taken.text
    assert live.early.get(opened["image_id"]) == _early()
    again = _send_early(room_server, opened["task_id"])
    assert again.json() == {"ok": True, "status": "same"}
    assert _state(room_server, opened["task_id"]) != "failed"


def test_another_layout_fails_the_task_by_name_and_the_first_stays(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    assert _send_early(room_server, opened["task_id"]).status_code == 200
    other = _early()
    other["partitions"][0]["fs"] = "ntfs"
    refused = _send_early(room_server, opened["task_id"], other)
    assert refused.status_code == 409 and refused.json()["code"] == "early_changed", refused.text
    assert _state(room_server, opened["task_id"]) == "failed" and "final" in _task_error(room_server, opened["task_id"])
    assert live.early.get(opened["image_id"]) == _early()


@pytest.mark.parametrize("what", ["sha256", "total_compressed_bytes"])
def test_a_late_field_in_the_early_manifest_fails_the_task_by_name_and_keeps_nothing(room_server, what):
    opened = _setup(room_server)
    live = _on(room_server)
    body = _early()
    if what == "sha256":
        body["partitions"][0]["sha256"] = "ab" * 32
    else:
        body[what] = 4096
    refused = _send_early(room_server, opened["task_id"], body)
    assert refused.status_code == 400 and refused.json()["code"] == "bad_early" and what in refused.json()["error"]
    assert _state(room_server, opened["task_id"]) == "failed" and what in _task_error(room_server, opened["task_id"])
    assert not live.early.has(opened["image_id"])


def test_a_layout_that_is_not_json_is_refused_and_keeps_nothing(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    bad = _put(room_server, opened["task_id"], "manifest-early", b"{not json")
    assert bad.status_code == 400 and bad.json()["code"] == "bad_early"
    assert not live.early.has(opened["image_id"]) and _state(room_server, opened["task_id"]) == "failed"


def test_a_layout_over_the_cap_is_refused_before_it_is_read(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    big = _put(room_server, opened["task_id"], "manifest-early", b" " * (em.EARLY_MAX + 1))
    assert big.status_code == 413 and big.json()["code"] == "too_big" and not live.early.has(opened["image_id"])


def test_the_restore_gate_runs_on_the_layout_before_any_stream(room_server):
    """#381: a layout bound to another machine is refused when it is sent, not when the data is already on the wire."""
    opened = _setup(room_server)
    live = _on(room_server)
    refused = _send_early(room_server, opened["task_id"], {**_early(), "machine_mac": "aa:bb:cc:00:00:99"})
    assert refused.status_code == 400 and "aa:bb:cc:00:00:99" in refused.json()["error"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed" and not live.early.has(opened["image_id"])


def test_another_task_s_token_cannot_send_the_layout(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    refused = _put(room_server, opened["task_id"], "manifest-early", json.dumps(_early()).encode(), token="not-the-token")
    assert refused.status_code in (401, 403), refused.text
    assert not live.early.has(opened["image_id"])


def test_a_stream_does_not_open_without_the_layout(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    refused = _put(room_server, opened["task_id"], "segments/1", json.dumps(_header()).encode())
    assert refused.status_code == 409 and refused.json()["code"] == "no_early", refused.text
    assert live.open_indexes.parts_of(opened["image_id"]) == []
    assert _state(room_server, opened["task_id"]) == "failed" and "early manifest" in _task_error(room_server, opened["task_id"])


def test_the_layout_after_a_stream_opened_is_refused_and_the_stream_stays_without_one(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    live.open_indexes.open(opened["image_id"], 1, _header())       # a stream that opened some other way: the layout is late
    refused = _send_early(room_server, opened["task_id"])
    assert refused.status_code == 409 and refused.json()["code"] == "early_late", refused.text
    assert not live.early.has(opened["image_id"]) and _state(room_server, opened["task_id"]) == "failed"


def test_the_layout_is_not_taken_after_the_manifest(room_server):
    opened = _setup(room_server)
    _on(room_server)
    assert _put_manifest(room_server, opened["task_id"], _live_manifest()).status_code == 200
    late = _send_early(room_server, opened["task_id"])
    assert late.status_code == 409 and late.json()["code"] == "sealed", late.text


# ---- the final manifest of a stream ------------------------------------------------------------------------------------------


def _opened(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    assert _open(room_server, opened["task_id"], _header()).status_code == 200      # `_open` sends the layout first
    return opened, live


def test_a_final_manifest_with_another_layout_fails_the_task_by_name_and_keeps_nothing(room_server):
    opened, live = _opened(room_server)
    final = _final()
    final["partitions"][0]["fs"] = "ntfs"
    done = _put_manifest(room_server, opened["task_id"], final)
    assert done.status_code == 400 and "partition 1: fs differs from the early manifest" in done.json()["detail"], done.text
    assert _state(room_server, opened["task_id"]) == "failed"
    assert live.store.index_bytes(opened["image_id"], 1) is None and not live.early.has(opened["image_id"])
    assert live.open_indexes.parts_of(opened["image_id"]) == [], "a refused manifest leaves no open stream behind"


def test_a_final_manifest_with_a_partition_more_is_refused_by_name(room_server):
    opened, _live = _opened(room_server)
    final = _final()
    final["partitions"].append({**final["partitions"][0], "index": 2, "file": "p2.win.pcl.zst"})
    done = _put_manifest(room_server, opened["task_id"], final)
    assert done.status_code == 400 and "partition 2 is not in the early manifest" in done.json()["detail"], done.text


def test_a_final_manifest_with_no_layout_before_it_is_refused_by_name(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    live.open_indexes.open(opened["image_id"], 1, _header())       # a stream with no layout: only a server that lost it gets here
    done = _put_manifest(room_server, opened["task_id"], _final())
    assert done.status_code == 400 and "no early manifest" in done.json()["detail"], done.text
    assert _state(room_server, opened["task_id"]) == "failed"
