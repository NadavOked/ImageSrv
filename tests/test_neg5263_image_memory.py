"""#5263 -- בקרה שלילית ל-`server/brain/image_memory.py` (זיכרון אימג' שנמחק): `summarize` על כל צורה של מניפסט (יחס הדחיסה רק כשכל מחיצה
עם קובץ אומרת כמה היא מחזיקה, ערך שלא נמדד הוא `None` ולא 0) ו-`remember_deleted` ישירות מול `brain_memory`. הטסט הקיים עובר דרך מחיקה
מהקונסולה (שרת מלא), ולכן איטי.
"""

from __future__ import annotations

import logging

import pytest

from server import db
from server.brain import image_memory as IM
from server.brain import memory


def MANIFEST(**over):
    base = {"id": "img_1", "name": "Office", "created": "2026-01-02", "os": "win11", "compression": "zstd",
            "total_compressed_bytes": 1000, "min_target_bytes": 5000, "source_disk_bytes": 9000,
            "partitions": [{"file": "p1.img", "used_bytes": 1500}, {"file": "p2.img", "used_bytes": 500}, {"used_bytes": 99999}]}
    base.update(over)
    return base


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "image_memory.db")


def test_the_source_name():
    assert IM.SOURCE == "image_manifest"


def test_a_full_manifest_is_summed_into_numbers_and_texts():
    nums, texts = IM.summarize(MANIFEST())
    assert nums == {"compression_ratio": 2.0, "total_compressed_bytes": 1000, "min_target_bytes": 5000, "source_disk_bytes": 9000, "partitions": 2.0}
    assert type(nums["partitions"]) is float
    assert texts == {"name": "Office", "created": "2026-01-02", "os": "win11", "compression": "zstd"}


def test_a_partition_without_a_file_is_not_counted_and_a_non_dict_partition_is_ignored():
    nums, _ = IM.summarize(MANIFEST(partitions=[{"file": "a", "used_bytes": 100}, {"used_bytes": 7}, "junk", None, {"file": ""}]))
    assert nums["partitions"] == 1.0 and nums["compression_ratio"] == 0.1


def test_the_ratio_exists_only_when_every_partition_with_a_file_says_how_much_it_holds():
    bitlocker = MANIFEST(partitions=[{"file": "a", "used_bytes": 1500}, {"file": "b", "used_bytes": None}])
    assert IM.summarize(bitlocker)[0]["compression_ratio"] is None
    assert IM.summarize(MANIFEST(partitions=[{"file": "a", "used_bytes": 1500}, {"file": "b"}]))[0]["compression_ratio"] is None
    assert IM.summarize(MANIFEST(partitions=[{"file": "a", "used_bytes": True}]))[0]["compression_ratio"] is None
    assert IM.summarize(MANIFEST(partitions=[{"file": "a", "used_bytes": -5}]))[0]["compression_ratio"] is None
    assert IM.summarize(MANIFEST(partitions=[{"file": "a", "used_bytes": 1.5}]))[0]["compression_ratio"] is None
    assert IM.summarize(MANIFEST(partitions=[{"file": "a", "used_bytes": 0}]))[0]["compression_ratio"] == 0.0


def test_no_partition_with_a_file_or_no_compressed_size_is_no_ratio():
    assert IM.summarize(MANIFEST(partitions=[]))[0]["compression_ratio"] is None
    assert IM.summarize(MANIFEST(partitions=None))[0] == {"compression_ratio": None, "total_compressed_bytes": 1000, "min_target_bytes": 5000,
                                                          "source_disk_bytes": 9000, "partitions": 0.0}
    for compressed in (0, None, -1, True, "1000", 10.5):
        nums = IM.summarize(MANIFEST(total_compressed_bytes=compressed))[0]
        assert nums["compression_ratio"] is None
        assert nums["total_compressed_bytes"] == (0 if compressed == 0 and compressed is not False and type(compressed) is int else None)


def test_a_number_the_manifest_does_not_carry_is_none_and_never_zero():
    nums, texts = IM.summarize({})
    assert nums == {"compression_ratio": None, "total_compressed_bytes": None, "min_target_bytes": None, "source_disk_bytes": None, "partitions": 0.0}
    assert texts == {}
    nums, _ = IM.summarize(MANIFEST(min_target_bytes="5000", source_disk_bytes=-1))
    assert nums["min_target_bytes"] is None and nums["source_disk_bytes"] is None
    assert IM.summarize(MANIFEST(min_target_bytes=0, source_disk_bytes=0))[0]["min_target_bytes"] == 0


def test_only_text_fields_that_are_text_are_kept():
    _, texts = IM.summarize(MANIFEST(name=5, created=None, os="", compression=["zstd"]))
    assert texts == {"os": ""}


# --- remember_deleted ------------------------------------------------------------------------------------------------------------


def test_a_manifest_that_is_about_to_be_deleted_is_summed_into_the_memory_of_the_image(conn):
    assert IM.remember_deleted(conn, MANIFEST()) is True
    got = memory.summary(conn, "image", "img_1")["image_manifest"]
    assert got["rows"] == 1
    assert got["num"]["total_compressed_bytes"]["last"] == 1000 and got["num"]["min_target_bytes"]["last"] == 5000
    assert got["num"]["compression_ratio"]["last"] == 2.0 and got["num"]["partitions"]["last"] == 2.0
    assert got["text"]["name"]["value"] == "Office"
    assert "img_1" in [e["key"] for e in memory.entities(conn, "image")]


def test_a_number_that_was_not_measured_is_not_written_at_all(conn):
    IM.remember_deleted(conn, MANIFEST(min_target_bytes=None, partitions=[{"file": "a", "used_bytes": None}]))
    num = memory.summary(conn, "image", "img_1")["image_manifest"]["num"]
    assert "min_target_bytes" not in num and "compression_ratio" not in num and num["total_compressed_bytes"]["last"] == 1000


def test_the_same_id_uploaded_and_deleted_again_replaces_the_summary(conn):
    IM.remember_deleted(conn, MANIFEST(total_compressed_bytes=1000))
    assert IM.remember_deleted(conn, MANIFEST(total_compressed_bytes=3000)) is True
    got = memory.summary(conn, "image", "img_1")["image_manifest"]
    assert got["rows"] == 1 and got["num"]["total_compressed_bytes"]["last"] == 3000
    assert got["num"]["total_compressed_bytes"]["max"] == 3000, "the first one is not kept next to the second"


@pytest.mark.parametrize("image_id", [None, "", 5, ["x"]])
def test_an_image_without_an_id_is_not_remembered_and_is_said_in_the_log(conn, caplog, image_id):
    with caplog.at_level(logging.WARNING, logger="imagesrv.brain"):
        assert IM.remember_deleted(conn, MANIFEST(id=image_id)) is False
    assert any("an image without an id was deleted and could not be remembered" in r.getMessage() for r in caplog.records)
    assert memory.entities(conn, "image") == []


def test_a_memory_that_cannot_be_written_says_false_and_does_not_raise(conn, monkeypatch):
    monkeypatch.setattr(memory, "remember", lambda *a, **k: False)
    assert IM.remember_deleted(conn, MANIFEST()) is False
