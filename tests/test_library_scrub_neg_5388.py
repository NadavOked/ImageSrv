"""#5388 -- negative control for `server/library/library_scrub.py`.

Re-verifying stored images against their manifests (#972, #1215).  `test_library_scrub.py` pins the four
file states.  A mutation run showed what was still free: the shape of each file row (which keys exist in which
state), `unavailable` as its own state that never means "intact", the id check and the `KeyError`, the order
and the `intact` verdict over all images, the log line and the console text of an unreadable file, what is saved
to the database (and what must not be: an image that could not be checked), that a newer result replaces an older
one, and `forget_scrub`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os

import pytest
from conftest import ESP_GUID, LINUX_GUID, SWAP_GUID

from server.library import library_scrub
from server.library.images import ImageLibrary
from server.library.library_scrub import (
    CHUNK,
    UNREADABLE,
    _sha256,
    forget_scrub,
    last_scrubs,
    scrub_library,
)

DATA = {"p1.esp.pcl.zst": b"esp", "p2.root.pcl.zst": b"root"}


def write_image(root, image_id, *, swap=True, contents=None):
    folder = root / image_id
    folder.mkdir()
    contents = DATA if contents is None else contents
    kinds = [("esp", ESP_GUID, "vfat"), ("linux", LINUX_GUID, "ext4")]
    partitions = [
        {"index": index, "type_guid": guid, "role": role, "fs": fs, "start_sector": index * 2048,
         "size_bytes": 1024, "file": name, "sha256": hashlib.sha256(data).hexdigest()}
        for index, ((name, data), (role, guid, fs)) in enumerate(zip(contents.items(), kinds), 1)
    ]
    if swap:
        partitions.append({"index": 3, "type_guid": SWAP_GUID, "role": "swap", "fs": "swap", "start_sector": 6144,
                           "size_bytes": 1024, "file": None, "sha256": None})
    manifest = {"schema": 1, "id": image_id, "name": f"Image {image_id}", "family": 256,
                "min_target_bytes": 4 * 1024 * 1024, "partitions": partitions}
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for name, data in contents.items():
        (folder / name).write_bytes(data)
    return folder


@pytest.fixture()
def root(tmp_path):
    # a sub-folder: the `server` fixture keeps its own images under tmp_path, and they must not join the scan
    folder = tmp_path / "lib"
    folder.mkdir()
    return folder


def library(root):
    return ImageLibrary(root)


# ---- constants and the hash -----------------------------------------------------------------------------------

def test_the_chunk_and_the_console_text():
    assert CHUNK == 1024 * 1024
    assert UNREADABLE == "הקובץ לא נקרא — הפרטים ביומן השרת"


@pytest.mark.parametrize("size", [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 2 * CHUNK + 5])
def test_the_hash_is_the_sha256_of_the_whole_file_at_every_size_around_a_chunk(root, size):
    data = bytes(range(256)) * (size // 256) + b"\x07" * (size % 256)
    path = root / "f"
    path.write_bytes(data)
    assert _sha256(path) == hashlib.sha256(data).hexdigest()


def test_a_small_chunk_still_reads_to_the_end(root, monkeypatch):
    path = root / "f"
    path.write_bytes(b"0123456789")
    monkeypatch.setattr(library_scrub, "CHUNK", 3)
    assert _sha256(path) == hashlib.sha256(b"0123456789").hexdigest()


# ---- one image --------------------------------------------------------------------------------------------------------

def test_a_healthy_image_row_has_exactly_the_documented_keys(root):
    write_image(root, "img_abc123")
    result = scrub_library(library(root))
    assert list(result) == ["intact", "images"] and result["intact"] is True
    image, = result["images"]
    assert list(image) == ["id", "state", "files"] and image["id"] == "img_abc123" and image["state"] == "intact"
    first, second = image["files"]
    assert list(first) == ["index", "file", "expected_sha256", "actual_sha256", "state"]
    assert first == {"index": 1, "file": "p1.esp.pcl.zst", "expected_sha256": hashlib.sha256(b"esp").hexdigest(),
                     "actual_sha256": hashlib.sha256(b"esp").hexdigest(), "state": "ok"}
    assert second["index"] == 2 and second["file"] == "p2.root.pcl.zst"


def test_a_mismatch_carries_both_hashes_and_the_image_is_drift(root):
    folder = write_image(root, "img_abc123")
    (folder / "p1.esp.pcl.zst").write_bytes(b"Esp")
    image, = scrub_library(library(root))["images"]
    bad = image["files"][0]
    assert bad["state"] == "mismatch" and bad["expected_sha256"] != bad["actual_sha256"]
    assert bad["actual_sha256"] == hashlib.sha256(b"Esp").hexdigest()
    assert image["state"] == "drift" and image["files"][1]["state"] == "ok"


def test_a_missing_file_has_no_actual_hash_and_no_error_key(root):
    folder = write_image(root, "img_abc123")
    (folder / "p2.root.pcl.zst").unlink()
    row = scrub_library(library(root))["images"][0]["files"][1]
    assert row == {"index": 2, "file": "p2.root.pcl.zst", "expected_sha256": hashlib.sha256(b"root").hexdigest(),
                   "state": "missing"}


def test_a_file_that_cannot_be_read_says_so_in_the_console_words_and_the_log_has_the_os_text(root, monkeypatch, caplog):
    write_image(root, "img_abc123")

    def cannot_read(path):
        raise OSError("simulated read failure")

    monkeypatch.setattr(library_scrub, "_sha256", cannot_read)
    with caplog.at_level(logging.WARNING, logger="imagesrv.library_scrub"):
        image, = scrub_library(library(root))["images"]
    row = image["files"][0]
    assert row["state"] == "unreadable" and row["error"] == UNREADABLE and "actual_sha256" not in row
    assert "simulated read failure" not in json.dumps(image, ensure_ascii=False)
    assert "scrub of img_abc123: p1.esp.pcl.zst unreadable: simulated read failure" in caplog.text
    assert image["state"] == "drift"


def test_an_image_whose_files_are_all_ok_but_one_unreadable_is_drift_not_intact(root, monkeypatch):
    write_image(root, "img_abc123")
    real = library_scrub._sha256

    def flaky(path):
        if path.name.startswith("p2"):
            raise OSError("boom")
        return real(path)

    monkeypatch.setattr(library_scrub, "_sha256", flaky)
    image, = scrub_library(library(root))["images"]
    assert [f["state"] for f in image["files"]] == ["ok", "unreadable"] and image["state"] == "drift"


def test_the_swap_row_has_no_file_and_is_not_a_row_of_the_result(root):
    write_image(root, "img_abc123", swap=True)
    assert [f["index"] for f in scrub_library(library(root))["images"][0]["files"]] == [1, 2]


def test_an_image_with_no_stored_file_has_nothing_that_drifted(root, monkeypatch):
    write_image(root, "img_abc123")
    lib = library(root)
    found = lib.scan()
    found["img_abc123"] = {**found["img_abc123"], "partitions": [
        {"index": 1, "role": "swap", "file": None, "sha256": None}]}
    monkeypatch.setattr(lib, "scan", lambda: found)
    image, = scrub_library(lib)["images"]
    assert image["files"] == [] and image["state"] == "intact"


def test_a_file_name_that_steps_out_of_the_folder_is_missing_and_never_read(root, monkeypatch):
    write_image(root, "img_abc123")
    (root / "outside.bin").write_bytes(b"esp")
    lib = library(root)
    found = lib.scan()
    rows = [dict(r) for r in found["img_abc123"]["partitions"]]
    rows[0]["file"] = "../outside.bin"
    found["img_abc123"] = {**found["img_abc123"], "partitions": rows}
    monkeypatch.setattr(lib, "scan", lambda: found)
    image, = scrub_library(lib)["images"]
    assert image["files"][0]["state"] == "missing" and "actual_sha256" not in image["files"][0]


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_a_symlink_where_a_file_should_be_is_missing_and_not_followed(root):
    folder = write_image(root, "img_abc123")
    target = root / "elsewhere"
    target.write_bytes(b"esp")
    (folder / "p1.esp.pcl.zst").unlink()
    (folder / "p1.esp.pcl.zst").symlink_to(target)
    assert scrub_library(library(root))["images"][0]["files"][0]["state"] == "missing"


def test_a_directory_where_a_file_should_be_is_missing(root):
    folder = write_image(root, "img_abc123")
    (folder / "p1.esp.pcl.zst").unlink()
    (folder / "p1.esp.pcl.zst").mkdir()
    assert scrub_library(library(root))["images"][0]["files"][0]["state"] == "missing"


# ---- unavailable ----------------------------------------------------------------------------------------------------------

def scanned_with(lib, monkeypatch, **changes):
    found = lib.scan()
    found = {k: {**v, **changes} for k, v in found.items()}
    monkeypatch.setattr(lib, "scan", lambda: found)


@pytest.mark.parametrize("changes", [{"_available": False}, {"_dir": ""}, {"_dir": None}])
def test_an_image_that_cannot_be_reached_is_its_own_state_and_never_intact(root, monkeypatch, changes):
    write_image(root, "img_abc123")
    lib = library(root)
    scanned_with(lib, monkeypatch, **changes)
    result = scrub_library(lib)
    assert result == {"intact": False, "images": [{"id": "img_abc123", "state": "unavailable", "files": []}]}


def test_a_reachable_image_with_no_availability_flag_is_checked(root, monkeypatch):
    write_image(root, "img_abc123")
    lib = library(root)
    found = {k: {kk: vv for kk, vv in v.items() if kk != "_available"} for k, v in lib.scan().items()}
    monkeypatch.setattr(lib, "scan", lambda: found)
    assert scrub_library(lib)["images"][0]["state"] == "intact"


def test_an_image_with_no_folder_key_at_all_is_unavailable(root, monkeypatch):
    write_image(root, "img_abc123")
    lib = library(root)
    found = {k: {kk: vv for kk, vv in v.items() if kk != "_dir"} for k, v in lib.scan().items()}
    monkeypatch.setattr(lib, "scan", lambda: found)
    assert scrub_library(lib)["images"][0]["state"] == "unavailable"


# ---- one or all -----------------------------------------------------------------------------------------------------------------

def test_every_image_is_checked_in_id_order_and_intact_needs_all_of_them(root):
    write_image(root, "img_bbb222")
    drifted = write_image(root, "img_aaa111")
    write_image(root, "img_ccc333")
    result = scrub_library(library(root))
    assert [i["id"] for i in result["images"]] == ["img_aaa111", "img_bbb222", "img_ccc333"] and result["intact"]
    (drifted / "p1.esp.pcl.zst").write_bytes(b"x")
    result = scrub_library(library(root))
    assert result["intact"] is False and [i["state"] for i in result["images"]] == ["drift", "intact", "intact"]


def test_an_empty_library_is_intact_with_no_images(root):
    assert scrub_library(library(root)) == {"intact": True, "images": []}


def test_one_image_is_checked_alone(root):
    write_image(root, "img_aaa111")
    bad = write_image(root, "img_bbb222")
    (bad / "p1.esp.pcl.zst").write_bytes(b"x")
    result = scrub_library(library(root), "img_aaa111")
    assert [i["id"] for i in result["images"]] == ["img_aaa111"] and result["intact"] is True


@pytest.mark.parametrize("bad", ["", "../x", "img_aaa111/..", "IMG", " img_aaa111", "img_aaa111\n"])
def test_an_id_that_is_not_an_image_id_is_refused_before_anything_is_read(root, bad):
    write_image(root, "img_aaa111")
    with pytest.raises(ValueError) as exc:
        scrub_library(library(root), bad)
    assert str(exc.value) == "מזהה אימג' לא תקין"


def test_a_valid_id_that_is_not_in_the_library_is_a_key_error_naming_it(root):
    write_image(root, "img_aaa111")
    with pytest.raises(KeyError) as exc:
        scrub_library(library(root), "img_999999")
    assert exc.value.args == ("img_999999",)


# ---- what is saved -----------------------------------------------------------------------------------------------------------

@pytest.fixture()
def conn(server):
    server["ctx"].conn.execute("DELETE FROM image_scrubs")
    return server["ctx"].conn


def test_without_a_connection_nothing_is_saved(root, conn):
    write_image(root, "img_aaa111")
    scrub_library(library(root))
    assert last_scrubs(conn) == {}


def test_with_a_connection_each_images_last_result_is_saved_with_a_timestamp(root, conn):
    write_image(root, "img_aaa111")
    bad = write_image(root, "img_bbb222")
    (bad / "p1.esp.pcl.zst").write_bytes(b"x")
    scrub_library(library(root), conn=conn)
    saved = last_scrubs(conn)
    assert set(saved) == {"img_aaa111", "img_bbb222"}
    assert saved["img_aaa111"]["state"] == "intact" and saved["img_bbb222"]["state"] == "drift"
    assert list(saved["img_aaa111"]) == ["ts", "state"]
    assert saved["img_aaa111"]["ts"] and saved["img_aaa111"]["ts"] == saved["img_bbb222"]["ts"]


def test_scrubbing_one_image_saves_only_that_one(root, conn):
    write_image(root, "img_aaa111")
    write_image(root, "img_bbb222")
    scrub_library(library(root), "img_bbb222", conn)
    assert set(last_scrubs(conn)) == {"img_bbb222"}


def test_a_newer_result_replaces_the_older_one_for_the_same_image(root, conn, monkeypatch):
    folder = write_image(root, "img_aaa111")
    (folder / "p1.esp.pcl.zst").write_bytes(b"x")
    stamps = iter(["2026-01-01T00:00:00", "2026-02-02T00:00:00"])
    monkeypatch.setattr(library_scrub, "now_iso", lambda: next(stamps))
    scrub_library(library(root), conn=conn)
    assert last_scrubs(conn) == {"img_aaa111": {"ts": "2026-01-01T00:00:00", "state": "drift"}}
    (folder / "p1.esp.pcl.zst").write_bytes(b"esp")
    scrub_library(library(root), conn=conn)
    assert last_scrubs(conn) == {"img_aaa111": {"ts": "2026-02-02T00:00:00", "state": "intact"}}
    assert conn.execute("SELECT COUNT(*) FROM image_scrubs").fetchone()[0] == 1


def test_an_image_that_could_not_be_checked_is_not_saved_and_does_not_overwrite_the_last_real_result(root, conn, monkeypatch):
    folder = write_image(root, "img_aaa111")
    (folder / "p1.esp.pcl.zst").write_bytes(b"x")
    scrub_library(library(root), conn=conn)
    lib = library(root)
    scanned_with(lib, monkeypatch, _available=False)
    result = scrub_library(lib, conn=conn)
    assert result["images"][0]["state"] == "unavailable"
    assert last_scrubs(conn)["img_aaa111"]["state"] == "drift"


def test_a_pass_where_every_image_is_unavailable_saves_nothing_and_does_not_fail(root, conn, monkeypatch):
    write_image(root, "img_aaa111")
    lib = library(root)
    scanned_with(lib, monkeypatch, _available=False)
    scrub_library(lib, conn=conn)
    assert last_scrubs(conn) == {}


def test_forgetting_an_image_removes_its_result_and_only_its_result(root, conn):
    write_image(root, "img_aaa111")
    write_image(root, "img_bbb222")
    scrub_library(library(root), conn=conn)
    forget_scrub(conn, "img_aaa111")
    assert set(last_scrubs(conn)) == {"img_bbb222"}
    forget_scrub(conn, "img_ffffff")                       # nothing there: not an error
    assert set(last_scrubs(conn)) == {"img_bbb222"}


def test_an_image_never_scrubbed_is_not_in_the_answer(conn):
    assert last_scrubs(conn) == {}


def test_a_hash_that_differs_only_in_case_is_a_mismatch_the_manifest_is_compared_as_written(root, monkeypatch):
    write_image(root, "img_abc123")
    lib = library(root)
    found = lib.scan()
    rows = [dict(r) for r in found["img_abc123"]["partitions"]]
    rows[0]["sha256"] = rows[0]["sha256"].upper()
    found["img_abc123"] = {**found["img_abc123"], "partitions": rows}
    monkeypatch.setattr(lib, "scan", lambda: found)
    image, = scrub_library(lib)["images"]
    assert image["files"][0]["state"] == "mismatch" and image["state"] == "drift"


def test_the_images_are_checked_in_id_order_whatever_order_the_scan_returns_them(root, monkeypatch):
    for image_id in ("img_aaa111", "img_bbb222", "img_ccc333"):
        write_image(root, image_id)
    lib = library(root)
    found = lib.scan()
    backwards = {key: found[key] for key in sorted(found, reverse=True)}
    monkeypatch.setattr(lib, "scan", lambda: backwards)
    assert [i["id"] for i in scrub_library(lib)["images"]] == ["img_aaa111", "img_bbb222", "img_ccc333"]
