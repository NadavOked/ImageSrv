"""#4318 (capture review): two partitions of one manifest may not name the same stream file.

`manifest_problem` checked each partition's file name, existence, size and (later) sha256, but never that the files differ
between partitions. A manifest whose partitions 1 and 3 both said `p1.esp.pcl.zst` (with that file's sha256) passed every
check, entered the library, and restored the ESP's bytes onto the Windows partition.
"""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.library.capture import manifest_problem  # noqa: E402

from test_capture import PART_A, PART_B, manifest_for, sha  # noqa: E402


def _folder(tmp_path, files: dict[str, bytes]):
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    return tmp_path


def test_two_partitions_naming_the_same_file_are_refused_by_name(tmp_path):
    manifest = manifest_for()
    manifest["partitions"][1].update(file="p1.esp.pcl.zst", sha256=sha(PART_A), used_bytes=None)
    problem = manifest_problem(manifest, _folder(tmp_path, {"p1.esp.pcl.zst": PART_A}))
    assert problem == "partitions 1 and 3 name the same file: p1.esp.pcl.zst"


def test_a_manifest_whose_files_differ_is_still_accepted(tmp_path):
    manifest = manifest_for()
    manifest["partitions"][1]["used_bytes"] = None
    assert manifest_problem(manifest, _folder(
        tmp_path, {"p1.esp.pcl.zst": PART_A, "p3.windows.pcl.zst": PART_B})) is None


def test_a_swap_partition_with_no_file_is_not_a_duplicate(tmp_path):
    manifest = manifest_for()
    manifest["partitions"][1]["used_bytes"] = None
    swap = {"index": 4, "type_guid": manifest["partitions"][0]["type_guid"], "role": "swap", "fs": "swap",
            "start_sector": 498751488, "size_bytes": 536870912, "used_bytes": None, "file": None,
            "sha256": None, "expandable": False}
    manifest["partitions"].append(swap)
    assert manifest_problem(manifest, _folder(
        tmp_path, {"p1.esp.pcl.zst": PART_A, "p3.windows.pcl.zst": PART_B})) is None
