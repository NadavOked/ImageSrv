"""#5388 -- negative control for `server/library/imagefit.py`.

Which partition the restore stretches (`expandable_candidate`), whether a console choice names one that
exists (`validate_expand_choice`), and how many bytes the layout has to lose to fit a drive (`shrink_bytes`).
`test_imagefit_cov.py` pins the common answers.  A mutation run showed what was still free: `is True` on the
`expandable` flag, "two marked = the automatic pick", the LVM branch (the PV and never `/boot`, an LV row
is never a candidate), roles other than windows/linux, a missing or non-whole `start_sector`, the exact error
texts, and every boundary of `shrink_bytes` (`0` = fits, `None` = cannot tell, one byte less = fits).
"""

from __future__ import annotations

import pytest

from server.library.imagefit import (
    EXPAND_AUTO,
    EXPAND_NONE,
    expandable_candidate,
    shrink_bytes,
    validate_expand_choice,
)
from server.library.imagegeom import GPT_TAIL_BYTES

TAIL = GPT_TAIL_BYTES


def p(index, role, start, size=1000, **more):
    return {"index": index, "role": role, "start_sector": start, "size_bytes": size, **more}


def disk(*parts, **more):
    return {"partitions": list(parts), **more}


# ---- expandable_candidate ------------------------------------------------------------------------

def test_the_constants_are_the_words_the_console_and_the_agent_send():
    assert (EXPAND_AUTO, EXPAND_NONE) == ("auto", "none")


def test_exactly_one_marked_partition_wins_even_when_it_is_not_the_last_or_a_system_role():
    marked = p(2, "data", 100, expandable=True)
    assert expandable_candidate(disk(p(1, "esp", 10), marked, p(3, "windows", 500))) is marked


@pytest.mark.parametrize("flag", [1, "true", "yes", None, False, [True]])
def test_only_the_value_true_marks_a_partition(flag):
    auto = p(3, "windows", 500)
    assert expandable_candidate(disk(p(2, "data", 100, expandable=flag), auto)) is auto


def test_two_marked_partitions_fall_back_to_the_automatic_pick_and_not_to_either_mark():
    a, b = p(2, "windows", 100, expandable=True), p(3, "esp", 900, expandable=True)
    last_system = p(4, "linux", 500)
    assert expandable_candidate(disk(a, b, last_system)) is last_system


def test_zero_marked_is_the_automatic_pick():
    last = p(3, "linux", 900)
    assert expandable_candidate(disk(p(1, "windows", 100), last, p(2, "windows", 500))) is last


def test_the_last_system_partition_is_the_one_with_the_highest_start_sector_not_the_last_in_the_list():
    low, high = p(1, "windows", 100), p(2, "windows", 9000)
    assert expandable_candidate(disk(high, low)) is high
    assert expandable_candidate(disk(low, high)) is high
    mid = p(5, "linux", 500)
    assert expandable_candidate(disk(p(1, "windows", 100), p(2, "linux", 9000), mid)) is not mid


@pytest.mark.parametrize("role", ["esp", "recovery", "swap", "data", "boot", "", None, "Windows", "WINDOWS"])
def test_only_windows_and_linux_are_system_roles(role):
    assert expandable_candidate(disk(p(1, role, 100))) is None


def test_a_recovery_partition_after_the_system_is_never_the_candidate():
    system = p(3, "windows", 500)
    assert expandable_candidate(disk(p(1, "esp", 10), system, p(4, "recovery", 9000))) is system


@pytest.mark.parametrize("start", [None, -1, True, 1.5, "5", [], {}])
def test_a_system_partition_with_no_whole_start_is_not_a_candidate(start):
    good = p(3, "linux", 100)
    assert expandable_candidate(disk(p(2, "windows", start), good)) is good
    assert expandable_candidate(disk(p(2, "windows", start))) is None


def test_a_missing_start_sector_key_is_not_a_candidate():
    row = {"index": 2, "role": "windows", "size_bytes": 5}
    assert expandable_candidate(disk(row)) is None


def test_a_start_of_zero_is_a_place():
    zero = p(1, "linux", 0)
    assert expandable_candidate(disk(zero)) is zero


@pytest.mark.parametrize("manifest", [{}, {"partitions": []}, {"partitions": None}, disk("sda1", 5, None)])
def test_no_partitions_or_none_that_are_rows_means_no_candidate(manifest):
    assert expandable_candidate(manifest) is None


def test_rows_that_are_not_objects_are_ignored_and_the_scan_goes_on():
    good = p(2, "windows", 100)
    assert expandable_candidate(disk("junk", good, None, 7)) is good


def test_an_lv_row_is_never_a_candidate_even_when_marked_or_last():
    lv = p(130, "linux", 10**9, expandable=True)
    real = p(2, "windows", 100)
    assert expandable_candidate(disk(real, lv)) is real
    assert expandable_candidate(disk(lv)) is None


LVM = {"volumes": [{"name": "root"}]}


def test_an_lvm_image_stretches_the_physical_volume_and_never_boot():
    boot = p(2, "linux", 9000, fs="ext4")
    pv = p(3, "data", 500, fs="LVM2_member")
    assert expandable_candidate(disk(p(1, "esp", 10), boot, pv, lvm=LVM)) is pv


def test_the_last_of_several_pvs_is_the_one_stretched():
    first, last = p(2, "data", 100, fs="LVM2_member"), p(3, "data", 900, fs="LVM2_member")
    assert expandable_candidate(disk(last, first, lvm=LVM)) is last
    assert expandable_candidate(disk(first, last, lvm=LVM)) is last


def test_a_pv_with_no_whole_start_is_not_a_candidate_and_the_next_rule_decides():
    pv = p(3, "data", None, fs="LVM2_member")
    fallback = p(2, "linux", 100)
    assert expandable_candidate(disk(pv, fallback, lvm=LVM)) is fallback


def test_an_lvm_image_with_no_pv_row_falls_to_the_system_rule():
    last = p(2, "linux", 700, fs="ext4")
    assert expandable_candidate(disk(p(1, "linux", 100, fs="ext4"), last, lvm=LVM)) is last


@pytest.mark.parametrize("section", [{}, {"volumes": []}, {"volumes": None}, None, "lvm", []])
def test_an_lvm_section_with_no_volumes_is_not_lvm_and_the_pv_rule_does_not_apply(section):
    pv = p(3, "data", 900, fs="LVM2_member")
    system = p(2, "linux", 100, fs="ext4")
    assert expandable_candidate(disk(pv, system, lvm=section)) is system


def test_one_marked_partition_beats_the_pv_rule():
    marked = p(2, "linux", 100, fs="ext4", expandable=True)
    assert expandable_candidate(disk(marked, p(3, "data", 900, fs="LVM2_member"), lvm=LVM)) is marked


def test_a_pv_is_found_by_its_filesystem_and_not_by_its_role():
    pv = p(3, "linux", 100, fs="LVM2_member")
    other = p(2, "data", 900, fs="ext4")
    assert expandable_candidate(disk(pv, other, lvm=LVM)) is pv


# ---- validate_expand_choice --------------------------------------------------------------------------

MANIFEST = disk(p(1, "esp", 10), p(2, "windows", 100), p(3, "linux", 500), p(4, "recovery", 900))


@pytest.mark.parametrize("raw", [None, "auto"])
def test_nothing_or_auto_is_auto(raw):
    assert validate_expand_choice(MANIFEST, raw) == "auto"


def test_none_turns_it_off():
    assert validate_expand_choice(MANIFEST, "none") == "none"


@pytest.mark.parametrize("raw, expected", [(2, "2"), ("2", "2"), (3, "3"), (" 3 ", "3"), ("03", "3")])
def test_a_number_that_names_a_windows_or_linux_partition_is_normalised_to_its_text(raw, expected):
    assert validate_expand_choice(MANIFEST, raw) == expected


@pytest.mark.parametrize("raw", [1, 4, "1", "4"])
def test_a_partition_that_is_not_windows_or_linux_is_refused_by_number(raw):
    with pytest.raises(ValueError) as exc:
        validate_expand_choice(MANIFEST, raw)
    index = int(raw)
    assert str(exc.value) == f"מחיצה {index} אינה מחיצת windows/linux באימג' הזה — אי אפשר לבחור אותה להרחבה"


@pytest.mark.parametrize("raw", [9, "9", 0, -1])
def test_a_partition_that_is_not_in_the_image_is_refused_by_number(raw):
    with pytest.raises(ValueError, match="אינה מחיצת windows/linux באימג' הזה"):
        validate_expand_choice(MANIFEST, raw)


@pytest.mark.parametrize("raw", ["abc", "", "1.5", "none ", "AUTO", [], {}, (1, 2)])
def test_a_value_that_is_no_choice_is_refused_in_its_repr(raw):
    with pytest.raises(ValueError) as exc:
        validate_expand_choice(MANIFEST, raw)
    assert str(exc.value) == f"בחירת הרחבה לא מוכרת: {raw!r}"


def test_a_manifest_with_no_partitions_refuses_a_number_and_does_not_crash():
    for manifest in ({}, {"partitions": None}, {"partitions": []}, disk("junk", None)):
        with pytest.raises(ValueError, match="אינה מחיצת windows/linux"):
            validate_expand_choice(manifest, 2)


def test_rows_that_are_not_objects_do_not_hide_a_partition_after_them():
    assert validate_expand_choice(disk("junk", p(2, "linux", 5)), 2) == "2"


def test_the_choice_is_checked_before_any_role_check_for_auto_and_none():
    assert validate_expand_choice({}, "auto") == "auto" and validate_expand_choice({}, "none") == "none"


# ---- shrink_bytes ---------------------------------------------------------------------------------------

def sized(end_start=2048, size=10_000_000, **more):
    return {"partitions": [p(1, "windows", end_start, size)], **more}


END = 2048 * 512 + 10_000_000
NEED = END + TAIL


def test_a_drive_exactly_the_need_fits_as_is_and_one_byte_less_loses_one_byte():
    assert shrink_bytes(sized(), NEED) == 0
    assert shrink_bytes(sized(), NEED + 1) == 0
    assert shrink_bytes(sized(), NEED - 1) == 1
    assert shrink_bytes(sized(), NEED - 1000) == 1000
    assert shrink_bytes(sized(), 0) == NEED


def test_the_loss_is_the_end_of_the_layout_plus_the_tail_minus_the_drive():
    floor = 5_000_000
    assert shrink_bytes(sized(), floor) == END + TAIL - floor


@pytest.mark.parametrize("floor", [None, -1, True, False, 1.5, "100", [], {}])
def test_a_floor_that_is_not_a_byte_count_is_unknown_and_not_zero(floor):
    assert shrink_bytes(sized(), floor) is None


def test_a_floor_of_zero_is_a_number_and_not_unknown():
    assert shrink_bytes(sized(), 0) == NEED


def test_a_manifest_that_cannot_say_what_it_needs_is_unknown():
    assert shrink_bytes({}, 1000) is None
    assert shrink_bytes({"partitions": []}, 1000) is None
    assert shrink_bytes({"partitions": [{"index": 1}]}, 1000) is None


def test_a_manifest_without_geometry_that_declares_a_minimum_is_unknown_when_it_does_not_fit_and_zero_when_it_does():
    manifest = {"partitions": [{"index": 1}], "min_target_bytes": 5000}
    assert shrink_bytes(manifest, 4999) is None                    # does not fit, and where to shrink is unknown
    assert shrink_bytes(manifest, 5000) == 0
    assert shrink_bytes(manifest, 6000) == 0


def test_the_loss_never_comes_from_used_bytes_or_the_declared_minimum_when_the_geometry_is_there():
    manifest = sized(min_target_bytes=1, used_bytes=1)
    assert shrink_bytes(manifest, NEED - 7) == 7


def test_a_source_disk_that_held_the_layout_lowers_the_need_but_not_the_loss_formula():
    manifest = sized(source_disk_bytes=END + 1000)                  # need = END + 1000, below END + TAIL
    assert shrink_bytes(manifest, END + 1000) == 0
    assert shrink_bytes(manifest, END + 999) == TAIL - 999


def test_the_loss_is_measured_from_the_layout_end_with_the_sector_size_of_the_manifest():
    manifest = sized(sector_size=4096)
    end = 4096 * 2048 + 10_000_000
    assert shrink_bytes(manifest, end) == TAIL
    assert shrink_bytes(manifest, end + TAIL) == 0


def test_a_data_partition_is_refused_by_number_even_though_it_exists():
    manifest = disk(p(1, "esp", 10), p(2, "data", 100), p(3, "windows", 500))
    with pytest.raises(ValueError, match="מחיצה 2 אינה מחיצת windows/linux"):
        validate_expand_choice(manifest, 2)


def test_the_refusal_names_the_number_and_not_the_text_it_came_from():
    with pytest.raises(ValueError) as exc:
        validate_expand_choice(MANIFEST, " 04 ")
    assert str(exc.value).startswith("מחיצה 4 אינה מחיצת windows/linux")
