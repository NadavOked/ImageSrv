"""#4318 (first slice of the audit, `server/rounds/direct*`): a live manifest names its partition files like the library does.

`capture.manifest_problem` lets only `SAFE_FILE` through. `direct.validate_live_manifest` accepted any string, and the
receiver builds `.../images/<id>/files/<file>` from it and splits its manifest line on `|`: `../x`, `a/b`, `p1|x` and a
newline are refused by name now, and the file names the agent really produces still pass.

The open question of #2493 (is a poll of `/control` activity?) is not in this file: Nadav decided on 12/11 that it is not,
and `server/console/auth.py` (`_POLL_PATH`) already holds it.

Negative control: `server/rounds/direct.py` back at the base -- the refused names pass, and the tests fail.
"""

from __future__ import annotations

import pytest

from server.rounds import direct

SHA = "a" * 64


def manifest(name):
    part = {"index": 1, "file": name, "sha256": SHA}
    return {"schema": 1, "partitions": [part], "total_compressed_bytes": 10}


@pytest.mark.parametrize("name", ["p1.esp.pcl.zst", "p2.windows.pcl.zst", "p10.ntfs.pcl.zst"])
def test_the_names_the_agent_produces_pass(name):
    assert direct.validate_live_manifest(manifest(name)) is None


@pytest.mark.parametrize("name", ["../p1.esp.pcl.zst", "a/p1.esp.pcl.zst", "p1.esp.pcl.zst/..", "p1|x.pcl.zst",
                                  "p1.esp.pcl.zst\n", "p1.esp.pcl.zst\nx", "/etc/passwd", "p1.esp.pcl.zst ", "..", "x"])
def test_a_file_name_that_is_not_a_partition_file_is_refused_by_name(name):
    got = direct.validate_live_manifest(manifest(name))
    assert got is not None and "not a partition file name" in got, got


def test_a_partition_without_a_file_is_still_allowed_beside_a_streamed_one():
    m = manifest("p1.esp.pcl.zst")
    m["partitions"].append({"index": 2, "file": None})
    assert direct.validate_live_manifest(m) is None
