"""#3185 (section 7): how long the server took to prepare an image for a broadcast is kept per image.

The preparation is the index the wave waits for (`indexprep`, "מכין את האימג' לשידור"). When it succeeds the brain's memory gets one
observation (`image/<id>`, source `broadcast_prep`): seconds and compressed bytes, summed like every other source and kept for good.
A preparation that failed is not a duration; a time that is not a number is not written; an image that needed no preparation
(its index was already there) writes nothing, never a 0.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import image_memory, memory
from test_wave_after_capture_3137 import (   # noqa: F401 -- derive is a fixture
    IMAGE, _events, _fresh_capture, _hello, _open, _until_failed, derive, room_server, wait_for)


def _kept(ctx) -> dict:
    return memory.summary(ctx.conn, "image", IMAGE).get(image_memory.PREP_SOURCE) or {}


def test_a_wave_on_a_fresh_capture_keeps_how_long_its_preparation_took(room_server, derive):
    ctx = room_server["ctx"]
    _fresh_capture(ctx)
    wave = _open(room_server)
    _hello(room_server)
    assert wait_for(lambda: _hello(room_server, joining=False)["session"]["state"] == "running")
    assert wait_for(lambda: _kept(ctx).get("rows") == 1), _kept(ctx)
    got = _kept(ctx)["num"]
    assert got["prep_seconds"]["n"] == 1 and got["prep_seconds"]["last"] >= 0
    assert got["compressed_bytes"]["last"] > 0
    ctx.chunk.stop(wave)


def test_a_preparation_that_failed_is_not_a_duration(room_server, derive, monkeypatch):
    from server.library import chunkformat
    ctx = room_server["ctx"]
    _fresh_capture(ctx)

    def broken(*a, **kw):
        raise OSError("the disk went away")
    monkeypatch.setattr(chunkformat, "derive_index", broken)
    _open(room_server)
    _hello(room_server)
    assert _until_failed(room_server)
    assert _events(ctx, "room_index_wait") and not _events(ctx, "room_index_ready")
    assert _kept(ctx) == {}


def test_a_time_that_is_not_a_measurement_is_not_written_and_observations_add_up(tmp_path):
    from server import db
    conn = db.connect(tmp_path / "m.db")
    for bad in (-1.0, float("inf"), float("nan")):
        assert image_memory.remember_prep(conn, "img_x", bad, 10) is False
    assert image_memory.remember_prep(conn, "", 5.0, 10) is False
    assert memory.summary(conn, "image", "img_x") == {}
    assert image_memory.remember_prep(conn, "img_x", 40.0, 1_000_000)
    assert image_memory.remember_prep(conn, "img_x", 20.0, 1_000_000)
    num = memory.summary(conn, "image", "img_x")[image_memory.PREP_SOURCE]["num"]
    assert num["prep_seconds"]["n"] == 2 and num["prep_seconds"]["sum"] == 60.0
    assert (num["prep_seconds"]["min"], num["prep_seconds"]["max"]) == (20.0, 40.0)
    assert image_memory.remember_prep(conn, "img_y", 3.0, 0)                       # size not known: the seconds still count
    assert "compressed_bytes" not in memory.summary(conn, "image", "img_y")[image_memory.PREP_SOURCE]["num"]


def test_deleting_the_image_keeps_its_preparation_times(room_server):
    ctx = room_server["ctx"]
    image_memory.remember_prep(ctx.conn, IMAGE, 12.0, 5_000_000)
    assert room_server["admin"].post(f"/api/console/images/{IMAGE}/delete", json={"confirm_name": "Office 2024 Standard"}).status_code == 200
    assert _kept(ctx)["num"]["prep_seconds"]["last"] == 12.0
    assert [r["id"] for r in room_server["admin"].get("/api/console/images/deleted").json()] == [IMAGE]
