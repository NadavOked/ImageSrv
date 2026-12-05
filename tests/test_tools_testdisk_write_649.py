"""#649, mockup 20 (package B), steps 3-5: the partitions the operator picked are written back to the table.

The GUI sends `tool-run|testdisk|/dev/sda:gpt:START-SECTORS-CODE:...|<confirm>` (START and SECTORS in 512-byte
sectors, CODE ms | linux | swap | efi). The agent (`tooldest_table_write`) only writes what it was told:

* the OLD table is copied to the destination first (the first and the last MiB of the disk), and no copy = no write;
* ONE sgdisk call writes all the partitions, and the table is read back with `sgdisk -p` -- rc 0 only when every
  partition came back with the asked start and size and no other (principle 5);
* every bad plan (not GPT, empty, overlapping, outside the disk, an unknown type, a disk with something mounted,
  the clone stick) writes nothing and is rc 2.

HONEST LIMIT: sgdisk, dd and blockdev here are fakes that model the contract (what each is asked, what they
print); a real sgdisk on a real disk is a metal check, listed in the PR.
"""

from __future__ import annotations

import shlex

import pytest

from native import requires_native
from test_tools_carve_2804 import BASH, calls, fake, output, room, sh

pytestmark = requires_native(("bash", BASH))

DISK_SECTORS = 20000

# dd: writes count*bs bytes to of= (a short copy when $CASE/dd.short exists)
DD = r'''
for a in "$@"; do case "$a" in of=*) of=${a#of=} ;; count=*) count=${a#count=} ;; esac; done
printf 'dd %s\n' "$*" >> "$CASE/called"
n=$((count * 512)); [ -f "$CASE/dd.short" ] && n=$((n - 512))
head -c "$n" /dev/zero > "$of"
'''

# sgdisk: -o + -n N:S:E pairs write $CASE/table; -p prints it in sgdisk's own columns
SGDISK = r'''
printf 'sgdisk %s\n' "$*" >> "$CASE/called"
case "$1" in
  -p)
    echo "Disk /dev/sda: 20000 sectors, 9.8 MiB"; echo "Logical sector size: 512 bytes"
    echo "Number  Start (sector)    End (sector)  Size       Code  Name"
    [ -f "$CASE/sg.noread" ] || cat "$CASE/table" 2>/dev/null
    exit 0 ;;
esac
[ -f "$CASE/sg.fail" ] && { echo "sgdisk: could not write" >&2; exit 4; }
: > "$CASE/table"
for a in "$@"; do
  case "$a" in
    [0-9]*:*:*) n=${a%%:*}; r=${a#*:}; s=${r%%:*}; e=${r#*:}
                [ -f "$CASE/sg.alter" ] && s=$((s + 1))
                printf '   %s            %s         %s   1.0 MiB     0700  Basic data partition\n' "$n" "$s" "$e" >> "$CASE/table" ;;
  esac
done
'''
BLOCKDEV = r'''
printf 'blockdev %s\n' "$*" >> "$CASE/called"
[ -f "$CASE/rr.fail" ] && exit 1
exit 0
'''

PLAN = "2048-6000-ms:8192-4000-ms"          # two partitions, GPT
ARG = f"/dev/sda:gpt:{PLAN}"


def wroom(tmp_path):
    case = room(tmp_path, ["testdisk"])
    (case / "sysroot/sys/block/sda/size").write_text(f"{DISK_SECTORS}\n")
    fake(case / "bin", "dd", DD)
    fake(case / "bin", "sgdisk", SGDISK)
    fake(case / "bin", "blockdev", BLOCKDEV)
    return case


def write(case, arg=ARG, confirm="lab-pc", before="", **kw):
    out = sh(case, f'. "$LIB_DIR/waits.sh"; export REREAD_TRIES=1; {before}tools_run testdisk {shlex.quote(arg)} {confirm}; echo rc=$?', **kw)
    return out.stdout.splitlines()[-1] if out.stdout else ""


def sg_calls(case):
    return [line for line in calls(case).splitlines() if line.startswith("sgdisk -o")]


def test_the_chosen_partitions_are_written_with_one_sgdisk_call_and_read_back(tmp_path):
    case = wroom(tmp_path)
    rc = write(case)
    text = output(case, "testdisk")
    assert rc == "rc=0", text
    assert sg_calls(case) == ["sgdisk -o -n 1:2048:8047 -t 1:0700 -n 2:8192:12191 -t 2:0700 /dev/sda"], calls(case)
    assert "נקראה בחזרה: GPT עם 2 מחיצות" in text and "עותק של הטבלה הישנה" in text
    assert "הקרנל קרא את הטבלה מחדש" in text and "blockdev --rereadpt /dev/sda" in calls(case)


def test_the_old_table_is_copied_first_and_kept_in_the_destination(tmp_path):
    case = wroom(tmp_path)
    assert write(case) == "rc=0"
    [folder] = (case / "usbdata/recovered/testdisk").glob("*-table")
    assert (folder / "head.bak").stat().st_size == 1048576 and (folder / "tail.bak").stat().st_size == 1048576
    lines = calls(case).splitlines()
    assert [i for i, x in enumerate(lines) if x.startswith("dd ")] and \
        max(i for i, x in enumerate(lines) if x.startswith("dd ")) < min(i for i, x in enumerate(lines) if x.startswith("sgdisk -o"))
    assert "skip=17952 count=2048" in calls(case)                      # the last MiB of a 20000-sector disk


def test_a_short_copy_of_the_old_table_writes_nothing(tmp_path):
    case = wroom(tmp_path)
    (case / "dd.short").write_text("")
    assert write(case) == "rc=2"
    assert sg_calls(case) == [] and "ולכן לא נכתב דבר" in output(case, "testdisk")


def test_no_destination_for_the_copy_writes_nothing(tmp_path):
    case = wroom(tmp_path)
    assert write(case, mode="normal") == "rc=2"                         # a server with no save channel
    assert sg_calls(case) == [] and "אין עותק של הטבלה הישנה" in output(case, "testdisk")


def test_a_full_destination_writes_nothing(tmp_path):
    case = wroom(tmp_path)
    (case / "df.kb").write_text("100")
    assert write(case) == "rc=2" and sg_calls(case) == []


def test_a_table_that_reads_back_different_is_rc1_and_names_the_old_copy(tmp_path):
    case = wroom(tmp_path)
    (case / "sg.alter").write_text("")
    assert write(case) == "rc=1"
    text = output(case, "testdisk")
    assert "שונה ממה שנבחר" in text and "העותק הישן" in text
    assert "נקראה בחזרה: GPT" not in text


def test_a_table_that_cannot_be_read_back_is_not_checked_never_success(tmp_path):
    case = wroom(tmp_path)
    (case / "sg.noread").write_text("")
    assert write(case) == "rc=2"
    assert "אין ראיה שנכתבה" in output(case, "testdisk")


def test_a_failing_sgdisk_is_rc1_and_says_the_table_may_be_partial(tmp_path):
    case = wroom(tmp_path)
    (case / "sg.fail").write_text("")
    assert write(case) == "rc=1"
    text = output(case, "testdisk")
    assert "הטבלה עלולה להיות חלקית" in text and "העותק הישן" in text


def test_a_kernel_that_refuses_the_reread_says_to_reboot_and_is_still_checked_by_the_read_back(tmp_path):
    case = wroom(tmp_path)
    (case / "rr.fail").write_text("")
    assert write(case) == "rc=0"
    assert "המחשב צריך אתחול" in output(case, "testdisk")


BAD = {
    "mbr": f"/dev/sda:dos:{PLAN}",
    "empty-plan": "/dev/sda:gpt:",
    "overlap": "/dev/sda:gpt:2048-6000-ms:4000-4000-ms",
    "before-the-first-usable-sector": "/dev/sda:gpt:10-100-ms",
    "past-the-last-usable-sector": f"/dev/sda:gpt:2048-{DISK_SECTORS}-ms",
    "unknown-type": "/dev/sda:gpt:2048-6000-fat",
    "not-a-number": "/dev/sda:gpt:20x8-6000-ms",
    "no-size": "/dev/sda:gpt:2048--ms",
    "zero-size": "/dev/sda:gpt:2048-0-ms",
    "a-partition-is-not-a-disk": f"/dev/sda1:gpt:{PLAN}",
    "the-clone-stick": f"/dev/sdb:gpt:{PLAN}",
    "not-a-device": f"sda:gpt:{PLAN}",
}


@pytest.mark.parametrize("name", list(BAD))
def test_a_bad_plan_writes_nothing_and_is_not_checked(tmp_path, name):
    case = wroom(tmp_path)
    assert write(case, BAD[name]) == "rc=2", output(case, "testdisk")
    assert sg_calls(case) == [] and "dd " not in calls(case)


def test_a_disk_with_a_mounted_partition_is_not_written(tmp_path):
    case = wroom(tmp_path)
    assert write(case, before='printf "%s /mnt ext4 rw 0 0\\n" "$SYSROOT/dev/sda1" >> "$SYSROOT/proc/mounts"; ') == "rc=2"
    assert sg_calls(case) == [] and "מעוגנת" in output(case, "testdisk")


def test_the_confirmation_guard_is_still_first(tmp_path):
    case = wroom(tmp_path)
    assert write(case, confirm="someone-else") == "rc=3"
    assert calls(case) == ""


def test_the_search_form_of_the_tool_is_unchanged_by_the_write_form(tmp_path):
    """A bare disk is still the read-only search: the write form needs the colon and a plan."""
    case = wroom(tmp_path)
    fake(case / "bin", "testdisk", 'echo "testdisk $*" >> "$CASE/called"; exit 0')
    write(case, "/dev/sda")
    assert sg_calls(case) == [] and "sgdisk" not in calls(case)
