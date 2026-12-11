"""#3627 -- the wiring of LVM into capture.sh, on the entries capture.sh calls (capturegate.sh, manifest.sh, hibernation.sh).

The kernel part is proven on real LVM in `test_lvm_real_3627.py`; here the shell glue around it: what the gate says
about an LVM2_member partition, that a disk with no PV costs capture nothing, that a PV's head is named LVM2_member
although blkid cannot name a view of exactly `pe_start` bytes, that a manifest section is only built when every volume
the capture prepared came out of the loop as a row, and that nothing is stretched on an LVM disk.

Breaks when: LVM2_member is streamed as a raw partition with no layout (the gate lets it through, or the library is not
loaded and nobody says so), an LV row is marked expandable (restore would move the PV and grow /boot), or a section that
promises a volume the capture never streamed is written into a manifest.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from native import requires_native
from test_agent import AGENT, BASH, posix

pytestmark = requires_native(("bash", BASH))

LIB = posix(AGENT / "lib")


def run(tmp_path, script: str, pre: str = "") -> list[str]:
    """Runs `script` with RUN_DIR=tmp_path and the libs sourced; returns its stdout lines."""
    head = (f'export RUN_DIR={posix(tmp_path)} LOG_FILE={posix(tmp_path)}/log DEVROOT={posix(tmp_path)}/dev; mkdir -p "$RUN_DIR/targets/sda"; '
            'log() { :; }; ' + pre +
            f'. {LIB}/capture/capturegate.sh; . {LIB}/capture/manifest.sh; . {LIB}/capture/hibernation.sh 2>/dev/null; ')
    done = subprocess.run([BASH, "-c", head + script], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


def test_the_gate_hands_an_lvm_partition_to_the_lvm_library(tmp_path):
    out = run(tmp_path, 'capture_fs_reason 3 LVM2_member /dev/sda3',
              pre='lvm_capture_reason() { echo "REASON $1 $2"; }; ')
    assert out == ["REASON 3 /dev/sda3"]


def test_without_the_lvm_library_a_pv_is_refused_by_name_not_streamed_raw(tmp_path):
    out = run(tmp_path, 'capture_fs_reason 3 LVM2_member /dev/sda3')
    assert len(out) == 1 and "ספריית ה-LVM" in out[0] and "לא נקלט" in out[0], out


def test_a_pv_head_is_named_by_the_gate_because_blkid_cannot(tmp_path):
    out = run(tmp_path, '_fs_of() { echo "fs-of:$1"; }; echo 3 > "$RUN_DIR/capture.lvmpv"; capture_fs_of 3 /dev/mapper/head; capture_fs_of 1 /dev/sda1')
    assert out == ["LVM2_member", "fs-of:/dev/sda1"]


def test_a_disk_with_no_pv_costs_capture_nothing(tmp_path):
    out = run(tmp_path, 'capture_lvm_prepare sda; echo "prep=$?"; capture_lvm_rows "$RUN_DIR/parts"; echo "rows=$?"; '
                        'capture_lvm_json \'{"index":1}\' sda; echo "json=$? [$LVM_SECTION_JSON] [$LVM_PARTS_JSON]"',
              pre='lvm_capture_prepare() { echo CALLED; }; lvm_capture_json() { echo CALLED; }; lvm_capture_release() { echo CALLED; }; ')
    assert out == ["prep=0", "rows=0", 'json=0 [] [{"index":1}]']


def test_a_pv_that_passed_the_gate_is_prepared_and_a_failure_names_the_disk(tmp_path):
    out = run(tmp_path, ': > "$RUN_DIR/lvm.layout.3"; capture_lvm_prepare sda; echo "rc=$? err=$LVM_ERROR"',
              pre='lvm_capture_prepare() { echo "prepare $1"; LVM_ERROR=boom; return 1; }; ')
    assert out == ["prepare sda", "rc=1 err=boom"]


def test_a_section_that_promises_a_volume_the_loop_never_streamed_fails_the_capture(tmp_path):
    (tmp_path / "lvm.vols").write_text(
        json.dumps({"index": 129, "pv_index": 3, "vg": "rl", "lv": "root", "lv_uuid": "u", "size_sectors": 8,
                    "segments": [[0, 8, 2048]]}) + "\n", encoding="utf-8")
    (tmp_path / "lvm.pvs").write_text(json.dumps({"pv_index": 3, "vg": "rl"}) + "\n", encoding="utf-8")
    pre = f'. {LIB}/lvm/lvmcapture.sh; lvm_capture_release() {{ echo RELEASED; }}; '
    # the loop produced rows for the partitions only: volume 129 has no row
    out = run(tmp_path, 'capture_lvm_json \'{"index":1},{"index":3}\' sda; echo "rc=$? [$LVM_SECTION_JSON] $LVM_ERROR"', pre=pre)
    assert out[-1].startswith("rc=1 []") and "RELEASED" not in out, out
    out = run(tmp_path, 'capture_lvm_json \'{"index":1},{"index":3},{"index":129}\' sda; echo "rc=$?"; echo "$LVM_SECTION_JSON"', pre=pre)
    assert out[0] == "RELEASED" and out[1] == "rc=0", out
    section = json.loads("{" + out[2].lstrip(",") + "}")["lvm"]
    assert section["version"] == 1 and section["volumes"][0]["index"] == 129 and section["pvs"][0]["pv_index"] == 3


PARTS = ('{"index":1,"role":"linux","fs":"xfs","start_sector":2048,"expandable":false},'
         '{"index":3,"role":"data","fs":"LVM2_member","start_sector":900000,"expandable":false},'
         '{"index":129,"role":"linux","fs":"xfs","start_sector":4096,"expandable":false}')


def test_nothing_is_stretched_on_an_lvm_disk(tmp_path):
    out = run(tmp_path, f"_mark_expandable '{PARTS}'")
    assert "true" not in out[0], out
    plain = PARTS.replace("LVM2_member", "ntfs")
    out = run(tmp_path, f"_mark_expandable '{plain}'")
    assert out[0].count('"expandable":true') == 1 and '"index":1,' in out[0].split('"expandable":true')[0].rsplit("{", 1)[1], out


def test_a_volume_row_is_never_the_one_that_is_stretched(tmp_path):
    only_lv = '{"index":2,"role":"windows","fs":"ntfs","start_sector":10,"expandable":false},{"index":129,"role":"linux","fs":"xfs","start_sector":99999,"expandable":false}'
    out = run(tmp_path, f"_mark_expandable '{only_lv}'")
    assert out[0].count('"expandable":true') == 1 and '"index":2,' in out[0].split('"expandable":true')[0].rsplit("{", 1)[1], out
