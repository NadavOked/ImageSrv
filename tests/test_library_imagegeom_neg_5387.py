"""#5387 -- negative control for `server/library/imagegeom.py`.

The arithmetic behind "does this image fit that drive" (#82).  `test_cycles_2531b.py` only proves the names
are re-exported, and the sites that use it check one happy manifest.  A mutation run over the file showed
what was still free: every whole-number rule (`bool`, negative, float, string), the 512 default and what
replaces a bad `sector_size`, `0` as a legitimate start or size, "any partition with no geometry makes the
whole layout unknown", LV rows being skipped, the maximum (not the last), and each side of the
`end <= source < need` window.
"""

from __future__ import annotations

import pytest

from server.library import imagegeom
from server.library.imagegeom import (
    GPT_TAIL_BYTES,
    _whole,
    layout_end_bytes,
    required_bytes,
)

TAIL = 256 * 1024


def part(start, size, **more):
    return {"start_sector": start, "size_bytes": size, **more}


def test_the_gpt_tail_is_exactly_256_kib():
    assert GPT_TAIL_BYTES == TAIL == 262144


@pytest.mark.parametrize("value", [0, 1, 7, 512, 2**40])
def test_a_whole_number_is_itself(value):
    assert _whole(value) == value


@pytest.mark.parametrize("value", [-1, -512, True, False, 1.0, 0.0, 2.5, "5", "", None, [], {}, b"1", 1 + 0j])
def test_anything_else_is_not_a_size(value):
    assert _whole(value) is None


def test_zero_is_a_whole_number_and_not_none():
    assert _whole(0) == 0 and _whole(0) is not None


# ---- layout_end_bytes ----------------------------------------------------------------------------

@pytest.mark.parametrize("manifest", [{}, {"partitions": []}, {"partitions": None}, {"sector_size": 4096}])
def test_a_manifest_with_no_partitions_has_no_layout_end(manifest):
    assert layout_end_bytes(manifest) is None


def test_one_partition_ends_at_start_times_512_plus_size_by_default():
    assert layout_end_bytes({"partitions": [part(2048, 1000)]}) == 2048 * 512 + 1000


@pytest.mark.parametrize("sector, expected", [(4096, 4096 * 2048 + 1000), (512, 512 * 2048 + 1000), (1, 2048 + 1000)])
def test_the_sector_size_of_the_manifest_is_the_multiplier(sector, expected):
    assert layout_end_bytes({"sector_size": sector, "partitions": [part(2048, 1000)]}) == expected


@pytest.mark.parametrize("bad", [0, -4096, True, 4096.0, "4096", None])
def test_a_sector_size_that_is_not_a_positive_whole_number_means_512(bad):
    assert layout_end_bytes({"sector_size": bad, "partitions": [part(10, 5)]}) == 10 * 512 + 5


def test_the_end_is_the_largest_end_and_not_the_last_partition():
    parts = [part(100, 5000), part(10, 10), part(5000, 1)]
    assert layout_end_bytes({"partitions": parts}) == max(100 * 512 + 5000, 10 * 512 + 10, 5000 * 512 + 1)
    assert layout_end_bytes({"partitions": [part(5000, 1), part(10, 10)]}) == 5000 * 512 + 1
    assert layout_end_bytes({"partitions": [part(10, 10), part(5000, 1)]}) == 5000 * 512 + 1
    assert layout_end_bytes({"partitions": [part(1, 10_000_000), part(2, 1)]}) == 512 + 10_000_000


def test_a_start_or_a_size_of_zero_is_a_place_and_not_a_missing_value():
    assert layout_end_bytes({"partitions": [part(0, 100)]}) == 100
    assert layout_end_bytes({"partitions": [part(8, 0)]}) == 8 * 512
    assert layout_end_bytes({"partitions": [part(0, 0)]}) == 0


@pytest.mark.parametrize("broken", [
    {"size_bytes": 5}, {"start_sector": 5}, {}, part(None, 5), part(5, None), part(-1, 5), part(5, -1),
    part(True, 5), part(5, True), part(1.5, 5), part(5, 1.5), part("5", 5), part(5, "5"),
])
def test_one_partition_without_geometry_makes_the_whole_layout_unknown(broken):
    assert layout_end_bytes({"partitions": [part(10, 10), broken]}) is None
    assert layout_end_bytes({"partitions": [broken, part(10, 10)]}) is None
    assert layout_end_bytes({"partitions": [broken]}) is None


@pytest.mark.parametrize("not_a_dict", ["sda1", 5, None, [1, 2], (1, 2)])
def test_a_row_that_is_not_an_object_makes_the_layout_unknown(not_a_dict):
    assert layout_end_bytes({"partitions": [part(10, 10), not_a_dict]}) is None


def test_lv_rows_are_not_places_on_the_disk_and_do_not_count():
    lv = part(0, 10**12, index=129)
    assert layout_end_bytes({"partitions": [part(10, 10), lv]}) == 10 * 512 + 10
    assert layout_end_bytes({"partitions": [lv]}) is None
    broken_lv = {"index": 129}
    assert layout_end_bytes({"partitions": [part(10, 10), broken_lv]}) == 10 * 512 + 10


def test_a_partition_row_with_a_small_index_is_a_partition():
    assert layout_end_bytes({"partitions": [part(10, 10, index=1)]}) == 10 * 512 + 10
    assert layout_end_bytes({"partitions": [part(10, 10, index=128)]}) == 10 * 512 + 10
    assert layout_end_bytes({"partitions": [part(10, 10, index=True)]}) == 10 * 512 + 10


# ---- required_bytes -------------------------------------------------------------------------------

def disk(end_start=2048, size=10_000_000, **more):
    return {"partitions": [part(end_start, size)], **more}


def test_with_a_layout_the_need_is_its_end_plus_the_gpt_tail():
    manifest = disk()
    end = 2048 * 512 + 10_000_000
    assert required_bytes(manifest) == end + TAIL


def test_without_a_layout_the_declared_minimum_is_the_answer_and_only_if_whole():
    assert required_bytes({"min_target_bytes": 5_000_000}) == 5_000_000
    assert required_bytes({"min_target_bytes": 0}) == 0
    for bad in (-1, True, 1.5, "5", None):
        assert required_bytes({"min_target_bytes": bad}) is None
    assert required_bytes({}) is None
    assert required_bytes({"partitions": [part(None, 5)], "min_target_bytes": 777}) == 777


def test_a_layout_wins_over_the_declared_minimum():
    manifest = disk(min_target_bytes=1)
    assert required_bytes(manifest) == 2048 * 512 + 10_000_000 + TAIL


def test_a_source_disk_that_held_this_layout_and_is_smaller_than_the_tail_rule_is_the_need():
    end = 2048 * 512 + 10_000_000
    need = end + TAIL
    assert required_bytes(disk(source_disk_bytes=end + 1000)) == end + 1000
    assert required_bytes(disk(source_disk_bytes=end)) == end                      # end <= source
    assert required_bytes(disk(source_disk_bytes=need - 1)) == need - 1            # source < need
    assert required_bytes(disk(source_disk_bytes=need)) == need                    # not below the tail rule: no change
    assert required_bytes(disk(source_disk_bytes=need + 1)) == need
    assert required_bytes(disk(source_disk_bytes=10**13)) == need


def test_a_source_disk_smaller_than_the_layout_is_not_evidence_and_is_ignored():
    end = 2048 * 512 + 10_000_000
    assert required_bytes(disk(source_disk_bytes=end - 1)) == end + TAIL
    assert required_bytes(disk(source_disk_bytes=0)) == end + TAIL


@pytest.mark.parametrize("bad", [None, True, -5, 1.5, "100", [], {}])
def test_a_source_disk_size_that_is_not_whole_is_ignored(bad):
    assert required_bytes(disk(source_disk_bytes=bad)) == 2048 * 512 + 10_000_000 + TAIL


def test_the_sector_size_reaches_the_need():
    assert required_bytes(disk(sector_size=4096)) == 4096 * 2048 + 10_000_000 + TAIL


def test_the_module_is_what_images_minfree_and_imagefit_re_export():
    from server.library import imagefit, images, minfree
    assert images.required_bytes is required_bytes and imagefit.required_bytes is required_bytes
    assert minfree.required_bytes is required_bytes
    assert imagegeom.GPT_TAIL_BYTES == TAIL


def test_an_lv_row_before_a_real_partition_is_skipped_and_the_scan_goes_on():
    lv = part(0, 10**12, index=129)
    assert layout_end_bytes({"partitions": [lv, part(10, 10)]}) == 10 * 512 + 10
    assert required_bytes({"partitions": [lv, part(10, 10)]}) == 10 * 512 + 10 + TAIL


def test_a_layout_that_ends_at_byte_zero_is_still_a_layout_and_the_minimum_is_not_used():
    manifest = {"partitions": [part(0, 0)], "min_target_bytes": 999}
    assert layout_end_bytes(manifest) == 0
    assert required_bytes(manifest) == TAIL
