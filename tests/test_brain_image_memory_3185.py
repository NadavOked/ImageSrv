"""#3185 (section 7): an image that is deleted stays in the brain's memory, in summary.

The manifest on disk carries what the server knows about an image (how much it holds, its compressed size, the smallest disk
it fits). Deleting the image removes the folder, so before the delete the console sums that into ``brain_memory``
(``image/<id>``, source ``image_manifest``). A value the manifest does not carry is not written (never as 0); a ratio needs
every partition's ``used_bytes`` (a BitLocker volume has none); a delete that is refused remembers nothing.
"""

from __future__ import annotations

import copy

import pytest

pytest.importorskip("fastapi")

from conftest import MANIFEST_256

from server.brain import image_memory, memory

IMAGE = "img_7f3a91"
NAME = "Office 2024 Standard"
USED = 31457280 + 84509376512          # the two partitions of MANIFEST_256


def _delete(server, name=NAME):
    return server["admin"].post(f"/api/console/images/{IMAGE}/delete", json={"confirm_name": name})


def _kept(server) -> dict:
    """What the memory says about the image; missing source = ``{}`` so a failing control fails on a value, not a KeyError."""
    return memory.summary(server["ctx"].conn, "image", IMAGE).get(image_memory.SOURCE) or {}


def test_a_deleted_image_is_remembered_with_what_its_manifest_said(server, images_root):
    assert _delete(server).status_code == 200
    got = _kept(server)
    assert got.get("rows") == 1
    num = got.get("num", {})
    assert num["total_compressed_bytes"]["last"] == MANIFEST_256["total_compressed_bytes"]
    assert num["min_target_bytes"]["last"] == MANIFEST_256["min_target_bytes"]
    assert num["compression_ratio"]["last"] == pytest.approx(USED / MANIFEST_256["total_compressed_bytes"])
    assert got["text"]["name"]["value"] == NAME


def test_the_deleted_image_is_still_an_entity_the_brain_can_ask_about(server, images_root):
    _delete(server)
    conn = server["ctx"].conn
    assert IMAGE in [e["key"] for e in memory.entities(conn, "image")]
    assert image_memory.SOURCE in memory.knowledge(conn, "image", IMAGE)["summary"]


def test_a_refused_delete_remembers_nothing(server, images_root):
    assert _delete(server, "not the name").status_code == 400
    assert _kept(server) == {}


def test_an_image_in_use_is_not_remembered_as_deleted(server, images_root):
    ctx = server["ctx"]
    ctx.conn.execute("INSERT OR IGNORE INTO groups (id, label, role, sort) VALUES ('g1', 'g1', 'classroom', 0)")
    ctx.conn.commit()
    ctx.store.open(group_id="g1", image_id=IMAGE, prefix="LAB1", expected_clients=2, opened_by="test")
    assert _delete(server).status_code == 409
    assert _kept(server) == {}


def test_the_same_id_deleted_twice_keeps_the_last_manifest_only(server, images_root):
    conn = server["ctx"].conn
    image_memory.remember_deleted(conn, {**MANIFEST_256, "total_compressed_bytes": 1000})
    image_memory.remember_deleted(conn, MANIFEST_256)
    got = _kept(server)
    assert got["rows"] == 1 and got["num"]["total_compressed_bytes"]["last"] == MANIFEST_256["total_compressed_bytes"]


def test_a_volume_without_used_bytes_gives_no_ratio_and_a_missing_field_is_not_zero():
    manifest = copy.deepcopy(MANIFEST_256)
    manifest["partitions"][1]["used_bytes"] = None                 # BitLocker: not measured
    del manifest["min_target_bytes"]
    nums, _ = image_memory.summarize(manifest)
    assert nums["compression_ratio"] is None                        # a sum that is a lower bound is not a ratio
    assert nums["min_target_bytes"] is None                         # not 0
    assert nums["total_compressed_bytes"] == MANIFEST_256["total_compressed_bytes"]


def test_a_manifest_without_an_id_is_not_remembered(tmp_path):
    from server import db
    conn = db.connect(tmp_path / "m.db")
    assert image_memory.remember_deleted(conn, {"name": "x"}) is False
    assert memory.entities(conn, "image") == []
