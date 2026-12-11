"""#5154: what the tests of `agent/lib/usb/usbsurvey.sh` did not pin.

A mutation run (see the PR) left six mutants of `usbsurvey.sh` alive; five are killed here: the length
floor of the scrub list, the "survey stick" log line on a regular stick, the read-only mount of
the boot partition, and the two guards of `_sv_nodata` (a non-numeric exit code, and smartctl's
"device open failed" bit). Each test below fails on one of them.
"""

from __future__ import annotations

import shlex
from pathlib import Path

import pytest
from native import requires_native
from test_cloner_gui import BASH, posix
from test_usb_clone import blkid_stub, run
from test_usb_survey import GONE, SMARTCTL, files, h12, machine, survey

pytestmark = requires_native(("bash", BASH))

START = "=== START OF INFORMATION SECTION ===\nDevice Model: X\n"


def nodata(tmp_path: Path, rc: str, text: str) -> str:
    out_file = tmp_path / "smart.out"
    out_file.write_text(text, newline="\n")
    out = run(tmp_path, f'_sv_nodata {shlex.quote(rc)} {shlex.quote(posix(out_file))}; echo "rc=$?"')
    return out.stdout.strip().splitlines()[-1]


@pytest.mark.parametrize("rc,want", [
    ("0", "rc=1"),          # exit 0 and a section: there is data
    ("4", "rc=1"),          # bit 2 is "SMART says the disk is failing": the data is there
    ("2", "rc=0"),          # bit 1: the device could not be opened -- no data even when text was printed
    ("6", "rc=0"),
    ("abc", "rc=0"),        # not a number: no data, never "there is data"
    ("", "rc=0"),
    ("timeout", "rc=0"),
])
def test_smartctls_exit_code_decides_whether_its_text_is_data(tmp_path, rc, want):
    assert nodata(tmp_path, rc, START) == want


def test_an_exit_code_of_zero_without_a_smart_section_is_still_no_data(tmp_path):
    assert nodata(tmp_path, "0", "Smartctl open device: /dev/sdz failed\n") == "rc=0"


SHORT_SMARTCTL = '''smartctl() {
    eval "_l=\\${$#}"
    case "$_l" in
        */sdd) echo "=== START OF INFORMATION SECTION ==="; echo "Device Model:     WD-DRIVE-1TB"
               echo "=== START OF READ SMART DATA SECTION ==="
               echo "SMART overall-health self-assessment test result: PASSED"; return 0 ;;
    esac
    return 2
}; '''


def test_a_serial_shorter_than_four_characters_is_no_evidence_so_the_raw_output_is_not_kept(tmp_path):
    """Nothing long enough to look for means "cannot verify it holds no serial": the same fail-closed
    answer as no serial at all. Counting "AB" as a name to look for would find none of it in the text and keep the raw output."""
    root = machine(tmp_path)
    sdd = root / "sys/block/sdd/device"
    sdd.mkdir(parents=True)
    (sdd / "serial").write_text("AB" + chr(10), newline=chr(10))
    out, data = survey(tmp_path, root, extra=SMARTCTL + SHORT_SMARTCTL)
    kept = files(data)
    name = next(k for k in kept if k.endswith(f"-x-{h12('AB')}.txt"))
    assert GONE in kept[name] and "WD-DRIVE-1TB" not in kept[name], kept[name]


def _detect(tmp_path: Path, marker: bool) -> tuple[str, str, str]:
    root = machine(tmp_path)
    mk = 'mkdir -p "$_m/imagesrv"; : > "$_m/imagesrv/survey"; ' if marker else ""
    stub = (blkid_stub({"sdb1": "IMGSRV_USB", "sdb2": "IMGSRV_DATA"})
            + f'mount() {{ echo "$*" >> "$RUN_DIR/mount.args"; eval "_m=\\${{$#}}"; {mk}return 0; }}; '
            'umount() { rm -rf "$1/imagesrv"; }; ')
    run(tmp_path, stub + 'usb_survey_detect', SYSROOT=posix(root))
    log = tmp_path / "run/agent.log"
    return ((tmp_path / "run/mount.args").read_text(), log.read_text() if log.exists() else "",
            (tmp_path / "run/usb.survey").read_text().strip())


def test_the_boot_partition_is_mounted_read_only_to_read_the_marker(tmp_path):
    args, _, _ = _detect(tmp_path, marker=True)
    assert "-t vfat -o ro " in args, args


def test_only_the_survey_stick_says_it_keeps_every_disks_smart(tmp_path):
    _, log_on, state_on = _detect(tmp_path, marker=True)
    assert state_on == "1" and "the survey stick -- every disk's SMART is kept on it" in log_on, log_on
    other = tmp_path / "regular"
    other.mkdir()
    _, log_off, state_off = _detect(other, marker=False)
    assert state_off == "0" and "the survey stick" not in log_off, log_off
