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


# --- the "deleted" tab of the library (#3185, mockup approved 10/12): GET /api/console/images/deleted ---------------------


def _listed(server) -> list[dict]:
    got = server["admin"].get("/api/console/images/deleted")
    assert got.status_code == 200
    return got.json()


def test_a_deleted_image_is_listed_with_what_the_tab_shows_and_who_deleted_it(server, images_root):
    assert _delete(server).status_code == 200
    (row,) = _listed(server)
    assert row["id"] == IMAGE and row["name"] == NAME and row["deleted_by"] == "noc"
    assert row["size_bytes"] == MANIFEST_256["total_compressed_bytes"]
    assert row["min_target_bytes"] == MANIFEST_256["min_target_bytes"]
    assert row["compression_ratio"] == pytest.approx(USED / MANIFEST_256["total_compressed_bytes"])
    assert row["deleted_at"] and row["unreadable"] is False


def test_nothing_deleted_lists_nothing_and_a_live_image_is_not_listed(server, images_root):
    assert _listed(server) == []
    image_memory.remember_deleted(server["ctx"].conn, MANIFEST_256, "noc")       # remembered, but the folder is still there
    assert _listed(server) == []                                                # uploaded again = not deleted any more


def test_a_volume_without_used_bytes_is_listed_with_no_ratio_not_zero(server, images_root):
    manifest = copy.deepcopy(MANIFEST_256)
    manifest["partitions"][1]["used_bytes"] = None
    del manifest["min_target_bytes"]
    conn = server["ctx"].conn
    image_memory.remember_deleted(conn, {**manifest, "id": "img_gone01"}, "noc")
    (row,) = [r for r in image_memory.deleted(conn) if r["id"] == "img_gone01"]
    assert row["compression_ratio"] is None and row["min_target_bytes"] is None
    assert row["size_bytes"] == MANIFEST_256["total_compressed_bytes"]


def test_the_newest_deletion_is_first_and_an_unreadable_summary_is_listed_as_such(server, images_root):
    conn = server["ctx"].conn
    memory.remember(conn, "image", "img_old", image_memory.SOURCE, {"total_compressed_bytes": 5.0}, {"name": "old"},
                    at="2026-01-01T00:00:00+00:00", replace=True)
    memory.remember(conn, "image", "img_new", image_memory.SOURCE, {"total_compressed_bytes": 6.0}, {"name": "new"},
                    at="2026-02-01T00:00:00+00:00", replace=True)
    conn.execute("UPDATE brain_memory SET stats_json = 'not json' WHERE key = 'img_old'")
    conn.commit()
    rows = image_memory.deleted(conn)
    assert [r["id"] for r in rows] == ["img_new", "img_old"]
    assert rows[1]["unreadable"] is True and "name" not in rows[1]


def test_the_deleted_list_needs_a_login(server):
    from fastapi.testclient import TestClient
    assert TestClient(server["app"]).get("/api/console/images/deleted").status_code in (401, 403)
