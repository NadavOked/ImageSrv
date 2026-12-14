"""#5259 (child of #5179) -- ntfsboot.sh: the backup boot sector of an NTFS partition and the 'hidden sectors' of a moved one,
asked for their sentences, their edges and the writes they do not make.

The existing tests (test_ntfs_backup_boot_1487, test_ntfs_hidden_sectors_2015) run the happy paths and the main refusals.
This file adds the edges: what each unreadable field says, the volumes that need more than 24 bits of sectors, the wrapper
dd that counts the writes (a write that is not needed is not made), the second write that fails after the first, and the
FAT32 backup that is not where the table says. Mutation survivors of the existing tests are the reason this file exists:
each test below fails on a value when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix
from test_ntfs_backup_boot_1487 import make_box, ntfs_part, prelude, sector
from test_ntfs_hidden_sectors_2015 import START, box, dword, fat_part, ntfs_moved
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH))

# dd as a function: it counts the writes (a `seek=` is a write) and fails the ones named in $DD_FAIL; a read goes to the real dd
DD_WRAP = ('dd() { case "$*" in *seek=*) echo "W $*" >> "$BOX/writes" ;; esac; '
           '[ -z "${DD_FAIL:-}" ] || case "$*" in *"$DD_FAIL"*) return 5 ;; esac; command dd "$@"; }\n')
BIG = 25330564            # 0x01828384: every byte of its four is different from the next, and three of them are above 127


def _writes(b: Path) -> list[str]:
    f = b / "writes"
    return f.read_text().splitlines() if f.exists() else []


def _backup(tmp_path: Path, part: bytes, extra: str = "", name: str = "sda3") -> tuple[str, Path, bytes]:
    b = make_box(tmp_path, {name: part})
    out = run_sh(prelude(b) + extra + f'ntfs_backup_boot {posix(b / "dev" / name)!r}; echo "rc=$? err=$NTFS_BOOT_ERROR"')
    return out.strip().splitlines()[-1], b, (b / "dev" / name).read_bytes()


# --- ntfs_backup_boot: what each unreadable or wrong field says ----------------------------------------------------

def test_a_partition_that_cannot_be_read_at_all_says_so_and_a_wrong_one_names_what_it_found(tmp_path):
    out, _, _ = _backup(tmp_path, b"")
    assert "rc=1" in out and "(לא נקרא)" in out, out
    out, _, _ = _backup(tmp_path / "x", bytes([0x45, 0x58, 0x46, 0x41, 0x54]) * 200)
    assert "rc=1" in out and "(" in out and "לא נקרא" not in out, out


def test_a_boot_sector_cut_short_before_its_sector_size_says_the_size_was_not_read(tmp_path):
    out, _, after = _backup(tmp_path, ntfs_part(64, 63)[:12])
    assert "rc=1" in out and "גודל הסקטור לא נקרא מסקטור האתחול" in out, out
    assert len(after) == 12


def test_a_boot_sector_cut_short_before_its_sector_count_says_the_count_was_not_read(tmp_path):
    out, _, after = _backup(tmp_path, ntfs_part(64, 63)[:45])
    assert "rc=1" in out and "מספר הסקטורים לא נקרא מסקטור האתחול" in out, out
    assert len(after) == 45


@pytest.mark.parametrize("bps", [0, 256, 1000, 8192])
def test_a_sector_size_that_is_not_512_1024_2048_or_4096_writes_nothing(tmp_path, bps):
    part = bytearray(ntfs_part(64, 63))
    part[11:13] = bps.to_bytes(2, "little")
    out, _, after = _backup(tmp_path, bytes(part))
    assert "rc=1" in out and f"גודל סקטור {bps} בסקטור האתחול אינו תקין" in out, out
    assert after == bytes(part)


def test_a_size_the_kernel_did_not_give_is_a_size_that_was_not_read_and_nothing_is_written(tmp_path):
    part = ntfs_part(64, 63)
    out, _, after = _backup(tmp_path, part, extra="blockdev() { echo abc; }\n")
    assert "rc=1" in out and "גודל המחיצה לא נקרא (blockdev)" in out and "לא נכתב דבר" in out, out
    assert after == part


def test_a_volume_that_claims_no_sectors_or_all_of_the_partition_or_more_writes_nothing(tmp_path):
    for n, total in enumerate((0, 64, 65)):
        part = ntfs_part(64, total)
        out, _, after = _backup(tmp_path / f"t{n}", part)
        assert "rc=1" in out and f"הווליום מצהיר על {total} סקטורים" in out and "לא נכתב דבר" in out, (total, out)
        assert after == part and len(after) == 64 * 512


@pytest.mark.parametrize("total", [(1 << 24) + 5, (1 << 32) + 10])
def test_the_count_of_sectors_is_read_in_all_its_bytes_and_the_backup_goes_to_the_sector_it_names(tmp_path, total):
    b = make_box(tmp_path, {})
    boot = ntfs_part(2, total)[:512]
    with open(b / "dev" / "sda3", "wb") as f:                     # sparse: only sector 0 and the last byte are real
        f.write(boot)
        f.seek((total + 1) * 512 - 1)
        f.write(b"\0")
    out = run_sh(prelude(b) + f'ntfs_backup_boot {posix(b / "dev" / "sda3")!r}; echo "rc=$? err=$NTFS_BOOT_ERROR"').strip().splitlines()[-1]
    assert out.startswith("rc=0"), out
    with open(b / "dev" / "sda3", "rb") as f:
        f.seek(total * 512)
        assert f.read(512) == boot


def test_a_sector_zero_that_could_not_be_copied_whole_is_a_sector_that_was_not_read_and_leaves_no_file(tmp_path):
    part = ntfs_part(64, 63)
    short = ('dd() { for a in "$@"; do case "$a" in of=*.0) printf x > "${a#of=}"; return 0 ;; esac; done; command dd "$@"; }\n')
    out, b, after = _backup(tmp_path, part, extra=short)
    assert "rc=1" in out and "סקטור 0 לא נקרא" in out, out
    assert after == part and not list((b / "run").glob("ntfsboot.*")), list((b / "run").iterdir())


def test_a_write_that_failed_leaves_the_partition_as_it_was_and_no_copy_of_sector_zero(tmp_path):
    part = ntfs_part(64, 63)
    out, b, after = _backup(tmp_path, part, extra='DD_FAIL=seek=63\n' + DD_WRAP)
    assert "rc=1" in out and "הכתיבה לסקטור 63 נכשלה (dd rc=5)" in out, out
    assert after == part and not list((b / "run").glob("ntfsboot.*"))


def test_no_cache_drop_leaves_no_copy_of_sector_zero_either(tmp_path):
    out, b, _ = _backup(tmp_path, ntfs_part(64, 63), extra='blockdev() { case "$1" in --getsize64) echo 32768 ;; *) return 1 ;; esac; }\n')
    assert "rc=1" in out and "flushbufs" in out, out
    assert not list((b / "run").glob("ntfsboot.*"))


def test_a_read_back_that_failed_is_not_a_comparison_of_a_missing_file(tmp_path):
    out, _, _ = _backup(tmp_path, ntfs_part(64, 63), extra='DD_FAIL=skip=63\n' + DD_WRAP)
    assert "rc=1" in out and "הקריאה החוזרת של סקטור 63 נכשלה (dd rc=5)" in out, out


def test_a_read_back_that_wrote_nothing_is_a_comparison_that_was_not_made_and_is_no_success(tmp_path):
    out, _, _ = _backup(tmp_path, ntfs_part(64, 63), extra='dd() { for a in "$@"; do case "$a" in of=*.back) return 0 ;; esac; done; command dd "$@"; }\n')
    assert "rc=1" in out and "ההשוואה לסקטור 0 לא בוצעה (cmp rc=2)" in out, out


def test_a_backup_that_differs_from_sector_zero_when_read_back_is_not_a_success(tmp_path):
    out, _, _ = _backup(tmp_path, ntfs_part(64, 63), extra='dd() { for a in "$@"; do case "$a" in seek=*) return 0 ;; esac; done; command dd "$@"; }\n')
    assert "rc=1" in out and "סקטור 63 שנקרא בחזרה שונה מסקטור 0" in out, out


# --- ntfs_boot_target ----------------------------------------------------------------------------------------------

def test_a_drawer_that_already_failed_is_not_written_and_says_why_it_failed(tmp_path):
    part = ntfs_part(64, 63)
    b = make_box(tmp_path, {"sda3": part})
    (b / "run" / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    (b / "run" / "targets" / "sda" / "error").write_text("המגירה נכשלה קודם")
    out = run_sh(prelude(b) + 'assert_target() { return 1; }\n'
                 f'DEVROOT={posix(b / "dev")!r}; ntfs_boot_target sda 3 ntfs; echo "rc=$? err=$NTFS_BOOT_ERROR"').strip().splitlines()[-1]
    assert out == "rc=1 err=המגירה נכשלה קודם", out
    assert (b / "dev" / "sda3").read_bytes() == part and not (b / "run" / "targets" / "sda" / "ntfs_boot").exists()


def test_every_partition_that_got_its_backup_is_listed_one_a_line(tmp_path):
    parts = {"sda3": ntfs_part(64, 63), "sda4": ntfs_part(64, 40)}
    b = make_box(tmp_path, parts)
    (b / "run" / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    out = run_sh(prelude(b) + 'assert_target() { return 0; }\n'
                 'ntfs_boot_target sda 3 ntfs; echo "rc3=$?"; ntfs_boot_target sda 4 ntfs; echo "rc4=$?"')
    assert "rc3=0" in out and "rc4=0" in out, out
    assert (b / "run" / "targets" / "sda" / "ntfs_boot").read_text() == "3\n4\n"


def test_a_failed_backup_is_reported_with_its_partition_and_the_reason_after_a_dash(tmp_path):
    b = make_box(tmp_path, {"sda3": ntfs_part(64, 63)})
    (b / "run" / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    out = run_sh(prelude(b) + 'assert_target() { return 0; }\nDD_FAIL=seek=63\n' + DD_WRAP
                 + 'ntfs_boot_target sda 3 ntfs; echo "rc=$? err=$NTFS_BOOT_ERROR"').strip().splitlines()[-1]
    assert out == "rc=1 err=מחיצה 3: סקטור אתחול הגיבוי של NTFS — הכתיבה לסקטור 63 נכשלה (dd rc=5)", out


# --- boot_hidden_target: the edges ---------------------------------------------------------------------------------

def _hidden(tmp_path: Path, part: bytes, *, start: int | str | None = START, fs: str = "ntfs", pre_extra: str = "") -> tuple[str, bytes, Path, str]:
    b, pre = box(tmp_path, part, start=None, fs=fs)
    if start is not None:
        (b / "sys" / "sys" / "block" / "sda" / "sda3" / "start").write_text(f"{start}\n")
    out = run_sh(pre + pre_extra + f'boot_hidden_target sda 3 {fs}; echo "rc=$? err=$BOOT_HIDDEN_ERROR"').strip().splitlines()[-1]
    log = b / "run" / "agent.log"
    return out, (b / "dev" / "sda3").read_bytes(), b, log.read_text(encoding="utf-8") if log.exists() else ""


def test_a_start_the_kernel_gave_that_is_not_a_number_is_a_start_that_was_not_read(tmp_path):
    part = ntfs_moved()
    out, after, _, _ = _hidden(tmp_path, part, start="abc")
    assert "rc=1" in out and "מיקום המחיצה לא נקרא מהקרנל (sysfs)" in out, out
    assert after == part


def test_a_start_whose_four_bytes_are_all_different_and_high_is_written_and_read_back_whole(tmp_path):
    out, after, _, log = _hidden(tmp_path, ntfs_moved(), start=BIG)
    assert "rc=0" in out, out
    assert dword(after, 0x1C) == BIG and sector(after, 63) == sector(after, 0)
    assert f"hidden sectors 10185210 -> {BIG}" in log, log


def test_a_start_that_is_exactly_what_the_four_bytes_hold_is_written(tmp_path):
    out, after, _, _ = _hidden(tmp_path, ntfs_moved(), start=4294967295)
    assert "rc=0" in out and dword(after, 0x1C) == 4294967295, out


def test_a_start_past_what_the_four_bytes_hold_is_left_as_it_is_and_says_so(tmp_path):
    part = ntfs_moved()
    out, after, b, log = _hidden(tmp_path, part, start=4294967296, pre_extra=DD_WRAP)
    assert "rc=0" in out and after == part and _writes(b) == [], out
    assert "starts at 4294967296 -- past what 'hidden sectors' holds; left as it is (#2015)" in log, log


def test_a_partition_that_did_not_move_is_not_written_to_at_all_not_even_with_the_same_bytes(tmp_path):
    part = ntfs_moved(hidden=START)
    out, after, b, log = _hidden(tmp_path, part, pre_extra=DD_WRAP)
    assert "rc=0" in out and after == part and _writes(b) == [], (out, _writes(b))
    assert "hidden sectors" not in log, log


def test_the_backup_that_could_not_be_fixed_after_sector_zero_was_is_named_as_such(tmp_path):
    out, after, _, _ = _hidden(tmp_path, ntfs_moved(), pre_extra="DD_FAIL=seek=63\n" + DD_WRAP)
    assert "rc=1" in out and "סקטור 0 תוקן, אבל סקטור הגיבוי לא — הכתיבה לסקטור 63 נכשלה (dd rc=5)" in out, out
    assert dword(after, 0x1C) == START                            # sector 0 is fixed, and the sentence says the backup is not


def _fat(**kw) -> bytes:
    return fat_part(fat32=kw.pop("fat32", True), **kw)


def _patch(part: bytes, **fields: int) -> bytes:
    p = bytearray(part)
    for off, val in ((14, fields.get("res")), (50, fields.get("bk")), (22, fields.get("f16"))):
        if val is not None:
            p[off:off + 2] = val.to_bytes(2, "little")
    return bytes(p)


def test_a_fat32_without_a_backup_boot_sector_listed_is_written_once_only(tmp_path):
    part = _patch(_fat(), bk=0)
    out, after, b, _ = _hidden(tmp_path, part, fs="vfat", pre_extra=DD_WRAP)
    assert "rc=0" in out and dword(after, 0x1C) == START, out
    assert len(_writes(b)) == 1, _writes(b)                       # sector 0 alone; there is no second copy to write


def test_a_fat32_whose_backup_is_not_inside_the_reserved_sectors_is_written_once_only(tmp_path):
    part = _patch(_fat(), res=6, bk=6)
    out, after, b, _ = _hidden(tmp_path, part, fs="vfat", pre_extra=DD_WRAP)
    assert "rc=0" in out and dword(after, 0x1C) == START, out
    assert len(_writes(b)) == 1 and after[6 * 512:7 * 512] == part[6 * 512:7 * 512], _writes(b)


def test_a_fat16_that_looks_like_it_has_a_backup_has_none_to_write(tmp_path):
    part = _patch(_fat(fat32=False), bk=2, res=4)
    out, after, b, _ = _hidden(tmp_path, part, fs="vfat", pre_extra=DD_WRAP)
    assert "rc=0" in out and dword(after, 0x1C) == START, out
    assert len(_writes(b)) == 1 and after[2 * 512:3 * 512] == part[2 * 512:3 * 512], _writes(b)


def test_a_fat32_backup_that_could_not_be_written_is_named_with_its_sector(tmp_path):
    out, after, _, _ = _hidden(tmp_path, _fat(), fs="vfat", pre_extra="DD_FAIL=seek=6\n" + DD_WRAP)
    assert "rc=1" in out and "סקטור 0 תוקן, אבל סקטור הגיבוי 6 לא — הכתיבה לסקטור 6 נכשלה (dd rc=5)" in out, out
    assert dword(after, 0x1C) == START


# --- boot_hidden_disk ----------------------------------------------------------------------------------------------

def _disk(tmp_path: Path, plan: str | None, parts: dict[str, bytes], starts: dict[str, str]) -> tuple[str, dict[str, bytes], Path]:
    b = make_box(tmp_path, parts)
    for name, s in starts.items():
        d = b / "sys" / "sys" / "block" / "sda" / name
        d.mkdir(parents=True)
        (d / "start").write_text(s + "\n")
    if plan is not None:
        (b / "plan").write_text(plan, encoding="utf-8", newline="\n")
    plan_stub = ('manifest_plan() { return 1; }\n' if plan is None else 'manifest_plan() { cat "$BOX/plan"; }\n')
    pre = (f'export SYSROOT={posix(b / "sys")!r} DEVROOT={posix(b / "dev")!r}\n' + prelude(b) + plan_stub
           + f'export SYSROOT={posix(b / "sys")!r} DEVROOT={posix(b / "dev")!r}\n')
    out = run_sh(pre + 'boot_hidden_disk sda m.json; echo "rc=$? err=$BOOT_HIDDEN_ERROR"').strip().splitlines()[-1]
    return out, {n: (b / "dev" / n).read_bytes() for n in parts}, b


def test_a_plan_that_could_not_be_read_means_the_starts_were_not_checked_and_the_disk_fails(tmp_path):
    out, _, _ = _disk(tmp_path, None, {"sda3": ntfs_moved()}, {"sda3": str(START)})
    assert "rc=1" in out and "לא הצלחנו לקרוא את תוכנית המחיצות" in out, out


def test_the_first_partition_that_fails_stops_the_disk_and_the_ones_after_it_are_not_touched(tmp_path):
    plan = "3|g|windows|ntfs|1|1|p3|y|false|u\n4|g|windows|ntfs|1|1|p4|y|false|u\n"
    parts = {"sda3": ntfs_moved(), "sda4": ntfs_moved()}
    out, after, _ = _disk(tmp_path, plan, parts, {"sda3": "abc", "sda4": str(START)})
    assert "rc=1" in out and "מחיצה 3" in out, out
    assert after["sda4"] == parts["sda4"]


def test_a_blank_line_of_the_plan_is_not_a_partition_and_the_others_are_all_fixed(tmp_path):
    plan = "\n3|g|windows|ntfs|1|1|p3|y|false|u\n\n4|g|windows|ntfs|1|1|p4|y|false|u\n"
    parts = {"sda3": ntfs_moved(), "sda4": ntfs_moved()}
    out, after, _ = _disk(tmp_path, plan, parts, {"sda3": str(START), "sda4": str(START + 8)})
    assert out.startswith("rc=0"), out
    assert dword(after["sda3"], 0x1C) == START and dword(after["sda4"], 0x1C) == START + 8


def test_a_sector_that_came_back_shorter_than_its_size_is_not_a_sector_that_was_read(tmp_path):
    short = 'dd() { command dd "$@"; _r=$?; for a in "$@"; do case "$a" in of=*/hidden.sector) printf x > "${a#of=}" ;; esac; done; return $_r; }\n'
    part = ntfs_moved()
    out, after, _, _ = _hidden(tmp_path, part, pre_extra=short)
    assert "rc=1" in out and "סקטור 0 לא נקרא — לא נכתב דבר" in out, out
    assert after == part


def test_a_cache_that_was_not_dropped_after_the_hidden_sectors_write_is_not_a_read_back_from_the_disk(tmp_path):
    out, _, _, _ = _hidden(tmp_path, _fat(), fs="vfat", pre_extra='blockdev() { [ "$1" = --flushbufs ] && return 1; command blockdev "$@"; }\n')
    assert "rc=1" in out and "המטמון לא רוקן (blockdev --flushbufs) — אין קריאה חוזרת מהדיסק" in out, out


def test_a_plan_line_that_has_no_index_is_not_a_partition_even_when_it_says_ntfs(tmp_path):
    plan = "|g|windows|ntfs|1|1|p|y|false|u\n"
    out, _, _ = _disk(tmp_path, plan, {"sda3": ntfs_moved()}, {"sda3": str(START)})
    assert out.startswith("rc=0"), out
