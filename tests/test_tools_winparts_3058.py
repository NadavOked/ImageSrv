"""#3058 + #3993 (Nadav 02/12): the Windows reset's partition cards are the installs the agent FOUND, never typed.

`tools_gui_list` writes `$GUI_DIR/tool-winparts` beside `tool-parts`: the rows of tool-parts whose partition has a
Windows\\System32\\config\\SAM that ntfscat could read (the same read-only scan `win-users` runs with no argument).

* No file = not read -- a binary missing, or nothing found while some partition could not be asked. That is unknown, never
  "no Windows here" (principle 5).
* An empty file = every NTFS partition was asked and none had a SAM -- still not proof of no Windows, and the GUI says so.
* The SAM files hold password hashes: none is left behind.
* A machine whose server did not select the reset tool is not scanned at all (the scan is not free).
"""

from __future__ import annotations

import shlex
import shutil
from pathlib import Path

from test_tools_carve_2804 import fake, room, sh
from test_tools_dest_2804 import BLKID

NTFSCAT = r'''echo "$*" >> "$CASE/ntfscat.log"; case "$2" in /dev/sda1|/dev/sdc2) echo SAMDATA ;; *) exit 1 ;; esac'''
RESET = ["win-blank-password", "win-users"]


def station(tmp_path: Path, selection=RESET, *, types=None, rcs=None, ntfscat: str | None = NTFSCAT) -> Path:
    """room(): sda1 (+ the clone stick sdb2, never offered). Added: sdc1, sdc2 -- so there are NTFS partitions with no Windows."""
    case = room(tmp_path, selection)
    blk = case / "sysroot/sys/block/sdc"
    for part in ("sdc1", "sdc2"):
        (blk / part).mkdir(parents=True)
        (blk / part / "partition").write_text("1\n")
        (blk / part / "size").write_text("2048\n")
    fake(case / "bin", "blkid", BLKID)
    for dev, typ in (types or {"sda1": "ntfs", "sdb2": "vfat", "sdc1": "ntfs", "sdc2": "ntfs"}).items():
        (case / f"blkid.{dev}.TYPE").write_text(typ)
    for dev, rc in (rcs or {}).items():
        (case / f"blkid.{dev}.TYPE.rc").write_text(str(rc))
    if ntfscat is not None:
        fake(case / "bin", "ntfscat", ntfscat)
    (case / "gui").mkdir()
    return case


def winparts(case: Path, body: str = "tools_gui_list") -> tuple[int, list[str] | None]:
    gui = shlex.quote((case / "gui").as_posix())
    out = sh(case, f"GUI_DIR={gui}; {body}; echo rc=$?")
    rc = int(out.stdout.splitlines()[-1].removeprefix("rc="))
    path = case / "gui/tool-winparts"
    return rc, path.read_text(encoding="utf-8").splitlines() if path.exists() else None


def test_only_the_partitions_a_windows_was_found_on_are_offered(tmp_path):
    case = station(tmp_path)
    rc, rows = winparts(case)
    assert rc == 0
    assert [r.split("|")[0] for r in rows] == ["/dev/sda1", "/dev/sdc2"], rows          # sdc1 is NTFS with no SAM; the stick is never offered
    parts = (case / "gui/tool-parts").read_text(encoding="utf-8").splitlines()
    assert {r for r in rows} <= set(parts) and len(parts) > len(rows), (parts, rows)    # the same rows, a filtered copy
    assert not list((case / "run").glob("sam.*")), "the SAM files hold hashes: they are removed after the scan"


def test_a_scan_that_found_nothing_is_an_empty_file_not_a_missing_one(tmp_path):
    case = station(tmp_path, ntfscat="exit 1")
    rc, rows = winparts(case)
    assert rc == 0 and rows == [], (rc, rows)


def test_nothing_found_while_a_partition_could_not_be_asked_is_not_read(tmp_path):
    """blkid exit 4 on sdc1: that partition may hold the Windows -- "none" would be a guess."""
    case = station(tmp_path, ntfscat="exit 1", rcs={"sdc1": 4})
    (case / "gui/tool-winparts").write_text("stale\n")
    rc, rows = winparts(case)
    assert rows is None, rows                                                          # and the stale file is gone, not left to be read


def test_one_found_and_one_unasked_still_offers_the_one_that_was_found(tmp_path):
    case = station(tmp_path, rcs={"sdc1": 4})
    rc, rows = winparts(case)
    assert rc == 0 and [r.split("|")[0] for r in rows] == ["/dev/sda1", "/dev/sdc2"], (rc, rows)


def test_a_missing_ntfscat_is_not_read_never_an_empty_list(tmp_path):
    case = station(tmp_path, ntfscat=None)
    for tool in ("rm", "mv"):   # a host that has ntfs-3g installed must not stand in for the missing binary: the PATH is the fake dir
        fake(case / "bin", tool, f'exec "{Path(shutil.which(tool)).as_posix()}" "$@"')
    (case / "gui/tool-winparts").write_text("stale\n")
    rc, rows = winparts(case, 'tools_gui_parts; PATH="$CASE/bin"; tools_gui_winparts')
    assert rc == 1 and rows is None, (rc, rows)


def test_a_machine_that_was_not_given_the_reset_tool_is_not_scanned(tmp_path):
    case = station(tmp_path, selection=["win-users"])
    (case / "gui/tool-winparts").write_text("stale\n")
    rc, rows = winparts(case)
    assert rc == 0 and rows is None, (rc, rows)
    assert not (case / "ntfscat.log").exists(), "the scan ran although the tool is not offered"


def test_the_rows_keep_tool_parts_format_so_the_gui_reads_them_with_the_same_parser(tmp_path):
    case = station(tmp_path)
    (case / "blkid.sda1.LABEL").write_text("Windows")
    rc, rows = winparts(case)
    sda1 = next(r for r in rows if r.startswith("/dev/sda1|"))
    assert sda1.split("|") == ["/dev/sda1", "/dev/sda", str(4 * 512), "ntfs", "Windows"], sda1
