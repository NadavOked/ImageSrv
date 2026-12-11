"""#3627 -- the server side of an LVM image: what `lvm` may say, and what a manifest that has it may not do.

An LVM image is a GPT image plus virtual rows (index 129..255, one per logical volume) and an `lvm` section that says
where each volume lies in its physical volume. The server takes it only when the two agree: a volume with no stream
row, a row with no volume, a segment that leaves the PV partition or a hole between segments would be built into a
dm-linear node over the wrong bytes at restore, and the filesystem written there.

Breaks when: any of those is let through `ImageLibrary._validate`, a virtual row's relative start is read as a place on
the disk (overlap / "outside the target disk" refusals of a good image), or the live capture table drops an LVM disk.
"""

from __future__ import annotations

import copy

import pytest
from test_manifest_schema_2579 import _example

from server.library.capture_detail import clean_partitions
from server.library.images import FILESYSTEMS, ImageLibrary
from server.library.lvm_manifest import gpt_partitions, lvm_problem

GUID = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"


def lvm_manifest() -> dict:
    """The contract's own example, with its second partition turned into the PV of a Rocky-like layout."""
    m = _example()
    base = m["partitions"][-1]
    pv_start = base["start_sector"] + base["size_bytes"] // 512 + 2048
    pv = {**base, "index": 7, "role": "data", "fs": "LVM2_member", "start_sector": pv_start, "size_bytes": 1 << 30,
          "file": "p7.data.pcl.zst", "sha256": "e" * 64, "expandable": False}
    for key in ("uuid", "unique_guid", "system", "used_bytes"):
        pv.pop(key, None)
    root = {**base, "index": 129, "role": "linux", "fs": "xfs", "start_sector": 2048 + 4096, "size_bytes": 600 * (1 << 20),
            "file": "p129.linux.pcl.zst", "sha256": "f" * 64, "expandable": False, "type_guid": GUID}
    swap = {**base, "index": 130, "role": "linux", "fs": "swap", "start_sector": 2048, "size_bytes": 2048 * 512,
            "file": None, "sha256": None, "expandable": False, "type_guid": GUID}
    for row in (root, swap):
        for key in ("uuid", "unique_guid", "system", "used_bytes", "index_xxh64", "chunk_b3"):
            row.pop(key, None)
    m["partitions"] = [*m["partitions"], pv, root, swap]
    m["min_target_bytes"] = max(m["min_target_bytes"], (pv_start + (1 << 30) // 512) * 512 + (1 << 20))
    m["lvm"] = {"version": 1,
                "pvs": [{"pv_index": 7, "vg": "rl", "vg_uuid": "vg-uuid", "pv_uuid": "pv-uuid",
                         "pe_start_sectors": 2048, "extent_sectors": 8192}],
                "volumes": [{"index": 129, "pv_index": 7, "vg": "rl", "lv": "root", "lv_uuid": "lv-root",
                             "size_sectors": 600 * 2048, "segments": [[0, 600 * 2048, 4096]]},
                            {"index": 130, "pv_index": 7, "vg": "rl", "lv": "swap", "lv_uuid": "lv-swap",
                             "size_sectors": 2048, "segments": [[0, 1024, 2048], [1024, 1024, 900000]]}]}
    return m


def test_a_well_formed_lvm_manifest_is_accepted():
    assert ImageLibrary._validate(lvm_manifest()) is None


def test_the_pv_type_is_a_filesystem_the_server_knows():
    assert "LVM2_member" in FILESYSTEMS


def test_the_relative_start_of_a_volume_is_not_a_place_on_the_disk():
    """The root row starts at sector 6144 of the PV -- on the disk that is inside the first partition."""
    m = lvm_manifest()
    assert m["partitions"][-2]["start_sector"] < m["partitions"][0]["start_sector"] + m["partitions"][0]["size_bytes"] // 512
    assert ImageLibrary._validate(m) is None
    assert [p["index"] for p in gpt_partitions(m)] == [p["index"] for p in m["partitions"][:-2]]


def mutate(fn):
    m = lvm_manifest()
    fn(m)
    return m


@pytest.mark.parametrize("why,fn,word", [
    ("virtual rows with no lvm section", lambda m: m.pop("lvm"), "lvm section"),
    ("a volume with no stream row", lambda m: m["partitions"].pop(-2), "no stream row"),
    ("a stream row with no volume", lambda m: m["lvm"]["volumes"].pop(0), "have no volume"),
    ("a PV that is not a PV partition", lambda m: m["lvm"]["pvs"][0].update(pv_index=1), "not a LVM2_member"),
    ("a segment past the end of the PV", lambda m: m["lvm"]["volumes"][0].update(segments=[[0, 600 * 2048, 1 << 30]]),
     "past the end"),
    ("a hole between segments", lambda m: m["lvm"]["volumes"][1].update(segments=[[0, 1000, 2048], [1048, 1000, 9000]]),
     "hole"),
    ("segments that do not add up", lambda m: m["lvm"]["volumes"][1].update(segments=[[0, 1024, 2048]]), "cover"),
    ("a size that differs from its row", lambda m: m["lvm"]["volumes"][0].update(size_sectors=600 * 2048 + 8), "size differs"),
    ("a volume index below the virtual range", lambda m: m["lvm"]["volumes"][0].update(index=100), "between 129"),
    ("an unknown version", lambda m: m["lvm"].update(version=2), "version"),
    ("no volumes", lambda m: m["lvm"].update(volumes=[]), "non-empty"),
])
def test_a_manifest_whose_lvm_section_cannot_be_trusted_is_refused_by_name(why, fn, word):
    got = ImageLibrary._validate(mutate(fn))
    assert got is not None and word in got, (why, got)


def test_a_real_partition_can_not_use_a_virtual_index_without_the_section():
    m = copy.deepcopy(_example())
    m["partitions"][0]["index"] = 130
    assert "lvm section" in (ImageLibrary._validate(m) or "")


def test_the_problem_function_is_quiet_for_an_image_without_lvm():
    assert lvm_problem(_example()) is None


def test_the_live_capture_table_keeps_an_lvm_disk():
    """capture_detail threw the whole list away for an index above 128: the console drew no table for an LVM capture."""
    rows = [{"index": 3, "role": "data", "fs": "LVM2_member", "size_bytes": 10, "used_bytes": 5, "state": "done"},
            {"index": 129, "role": "linux", "fs": "xfs", "size_bytes": 10, "used_bytes": 5, "state": "reading"}]
    assert [r["index"] for r in clean_partitions(rows) or []] == [3, 129]
