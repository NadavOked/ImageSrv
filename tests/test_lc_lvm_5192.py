"""#5192 -- a local clone of a Linux disk on LVM copies the blocks in use of every volume, not every byte of the PV
partition (Nadav 11/12: "the new engine is not faster than dd?").

Until now the PV partition was `LVM2_member` to partclone -- unknown -- and `lc_raw_why` copied all of it with
partclone.dd: exactly dd. `lclvm.sh` reads the disk the way the capture does (the gate and the nodes are
``agent/lib/lvm/``, not copied) and rewrites the manifest: the PV row becomes its head, each logical volume a row of
``.lvm.volumes`` that the copy loop streams by its own filesystem.

The floor is dd ("never worse than dd", #2017): what cannot be read with certainty stays raw, and says why.

This file is the agent side without disks (bash and jq, stubs for the device layer); the real thing -- loop devices,
a real VG, the engine, the target's VG activated and read -- is ``test_lc_lvm_engine_5192.py`` (root, the Testrunner).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

import hygiene
from agentlib import agent_sources, flat_lib
from native import requires_native
from test_cloner_gui import BASH, posix

REPO = Path(__file__).resolve().parent.parent
LIB = flat_lib()
pytestmark = requires_native(("bash", BASH))

LIBS = ("common", "jsonq", "gptboot", "waits", "sysinfo", "diskinfo", "progress", "restore", "diskfit", "expand", "grow", "ntfsunhib",
        "expandshare", "hostname", "hostname_linux", "writeback", "drawers", "verdict", "failmark", "ntfsboot", "manifest",
        "hibernation", "shrinkplan", "shrink", "shrinkmem", "smart", "lcinv", "lcsize", "lcplan", "lcsnap", "lcsnapcut", "lctune", "lccopy",
        "lcfinish", "lcraw", "lclvm", "lclane", "localclone", "lcboot",
        "lvmgate", "lvmprobe", "lvmnode", "lvmcapture", "lvmrestore", "lvmgrow")

PV_GUID = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
#: the source: an ESP and the PV (index 3, the rest of the disk). What lc_manifest writes for it before lclvm.sh (copy raw).
MANIFEST = {
    "schema": 1, "scheme": "gpt", "sector_size": 512, "disk_guid": "11111111-2222-3333-4444-555555555555",
    "source_disk_bytes": 671088640,
    "partitions": [
        {"index": 1, "type_guid": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "unique_guid": "A", "attrs": "", "uuid": "AAAA-AAAA", "role": "esp",
         "fs": "vfat", "start_sector": 2048, "size_bytes": 33554432, "used_bytes": 1000000, "file": "local:p1", "sha256": None, "expandable": False},
        {"index": 3, "type_guid": PV_GUID, "unique_guid": "B", "attrs": "", "uuid": "pv-uuid", "role": "linux", "fs": "LVM2_member",
         "start_sector": 204800, "size_bytes": 500000000, "used_bytes": 500000000, "file": "local:p3", "sha256": None, "expandable": False,
         "copy": "raw", "raw_why": "מערכת הקבצים LVM2_member אינה נתמכת בהעתקה חכמה"},
    ],
}
#: what lvm_capture_prepare leaves: one VG on PV 3 (pe_start 2048 sectors) and three volumes (ext4 root, swap, data with no filesystem)
PVS = [{"pv_index": 3, "vg": "vg0", "vg_uuid": "VGU", "pv_uuid": "PVU", "pe_start_sectors": 2048, "extent_sectors": 8192}]
VOLS = [
    {"index": 129, "pv_index": 3, "vg": "vg0", "lv": "root", "lv_uuid": "L1", "size_sectors": 614400, "segments": [[0, 614399, 2048]]},
    {"index": 130, "pv_index": 3, "vg": "vg0", "lv": "swap", "lv_uuid": "L2", "size_sectors": 65536, "segments": [[0, 65535, 616448]]},
    {"index": 131, "pv_index": 3, "vg": "vg0", "lv": "data", "lv_uuid": "L3", "size_sectors": 65536, "segments": [[0, 65535, 681984]]},
]

#: the device layer: the reading of the layout and the nodes are stubbed; lclvm.sh and what reads its manifest are the real ones.
#: REASON = the gate's refusal; PREPARE_RC; FS_130 = what blkid says of the third volume
STUBS = r'''
LOG_FILE=$RUN_DIR/agent.log; LC=$RUN_DIR/lc; mkdir -p "$LC/run" "$LC/measure"
lc_src_node() { echo "/dev/src$2"; }
lvm_capture_reason() {
    rm -f "$RUN_DIR/lvm.layout.$1"; echo "reason $1" >> "$RUN_DIR/calls"
    if [ -n "${REASON:-}" ]; then echo "מחיצה $1: $REASON — לא נקלט"; return 0; fi
    echo layout > "$RUN_DIR/lvm.layout.$1"; echo "$1" >> "$RUN_DIR/capture.lvmpv"
}
lvm_capture_prepare() {
    echo prepare >> "$RUN_DIR/calls"
    [ "${PREPARE_RC:-0}" = 0 ] || { LVM_ERROR="צומת של root לא נוצר"; return 1; }
    cp "$FIX/pvs" "$RUN_DIR/lvm.pvs"; cp "$FIX/vols" "$RUN_DIR/lvm.vols"
}
lvm_capture_release() { echo release >> "$RUN_DIR/calls"; rm -f "$RUN_DIR"/lvm.layout.* "$RUN_DIR/lvm.rows" "$RUN_DIR/lvm.vols" "$RUN_DIR/lvm.pvs"; }
lvm_release() { echo lvm_release >> "$RUN_DIR/calls"; }
lvm_node() { echo "/dev/mapper/n$2"; }
_fs_of() { case "$1" in */n129) echo ext4 ;; */n130) echo swap ;; */n131) echo "${FS_131:-unknown}" ;; *) echo vfat ;; esac; }
_uuid_of() { echo "uuid-${1##*/}"; }
_lc_pcl_measure() { echo 4096000; }
_used_bytes() { echo 1234; }
'''


def _fixture(tmp_path: Path) -> Path:
    fx = tmp_path / "fx"; fx.mkdir()
    (fx / "manifest.json").write_text(json.dumps(MANIFEST), newline="\n")
    (fx / "pvs").write_text("".join(json.dumps(p) + "\n" for p in PVS), newline="\n")
    (fx / "vols").write_text("".join(json.dumps(v) + "\n" for v in VOLS), newline="\n")
    return fx


def run(tmp_path: Path, script: str, **env) -> subprocess.CompletedProcess:
    fx = _fixture(tmp_path); run_dir = tmp_path / "run"; run_dir.mkdir(exist_ok=True)
    pre = f'export RUN_DIR={posix(run_dir)!r} FIX={posix(fx)!r} IMAGESRV_TEST=1 MAC=aa:bb:cc:dd:ee:ff; '
    pre += "".join(f'export {k}={v!r}; ' for k, v in env.items())
    pre += agent_sources(*LIBS)
    return hygiene.run_group([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + pre + STUBS + script],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                             stdin=subprocess.DEVNULL, cwd=str(REPO))


def _probe(tmp_path: Path, tail: str = "", **env) -> tuple[subprocess.CompletedProcess, dict, list[str]]:
    """lc_lvm_probe over the fixture manifest; returns the run, the manifest after it and the calls the stubs saw."""
    out = run(tmp_path, f'cp "$FIX/manifest.json" "$LC/run/manifest.json"; lc_lvm_probe sda "$LC/run/manifest.json"; echo "rc=$?"; {tail}', **env)
    m = tmp_path / "run" / "lc" / "run" / "manifest.json"
    calls = tmp_path / "run" / "calls"
    return out, json.loads(m.read_text(encoding="utf-8")) if m.exists() else {}, calls.read_text().split() if calls.exists() else []


def _row(m: dict, index: int) -> dict:
    return next(r for r in m["partitions"] + m.get("lvm", {}).get("volumes", []) if r["index"] == index)


# --- the smart read ------------------------------------------------------------------------------------------------------

def test_the_pv_becomes_its_head_and_every_volume_a_row_of_the_manifest(tmp_path):
    out, m, calls = _probe(tmp_path)
    assert out.returncode == 0 and "rc=0" in out.stdout, out.stdout + out.stderr
    pv = _row(m, 3)
    assert "copy" not in pv and "raw_why" not in pv, pv                      # no longer dd of the whole partition
    assert pv["head_bytes"] == 2048 * 512 and pv["used_bytes"] == 2048 * 512, pv
    assert [v["index"] for v in m["lvm"]["volumes"]] == [129, 130, 131]
    assert m["lvm"]["pvs"] == PVS and m["lvm"]["version"] == 1
    root = _row(m, 129)
    assert (root["fs"], root["role"], root["used_bytes"], root["file"], root["uuid"]) == ("ext4", "linux", 4096000, "local:p129", "uuid-n129"), root
    assert root["size_bytes"] == 614400 * 512 and root["start_sector"] == 2048 and root["sha256"] is None and root["expandable"] is False
    assert "copy" not in root
    assert _row(m, 1) == MANIFEST["partitions"][0]                           # what is not LVM is untouched
    assert "prepare" in calls and "release" not in calls                     # the nodes stay: the copy reads through them


def test_a_swap_volume_is_recreated_not_read(tmp_path):
    _out, m, _calls = _probe(tmp_path)
    swap = _row(m, 130)
    assert (swap["fs"], swap["role"], swap["used_bytes"], swap["file"], swap["uuid"]) == ("swap", "swap", 0, None, "uuid-n130"), swap
    assert "copy" not in swap


def test_a_filesystem_partclone_does_not_know_is_copied_raw_by_name(tmp_path):
    _out, m, _calls = _probe(tmp_path)           # the third volume has no filesystem: partclone.dd, the floor, per volume
    data = _row(m, 131)
    assert data["copy"] == "raw" and data["raw_why"] == "מערכת הקבצים לא מזוהה", data
    assert data["role"] == "data", data                                      # the identity reset mounts every "linux" row: this one has nothing to mount
    assert data["used_bytes"] == data["size_bytes"] == 65536 * 512, data     # raw reads all of it: that is what the total counts
    assert _row(m, 129).get("copy") is None                                  # and the others are still smart


def test_a_volume_that_could_not_be_measured_is_null_not_zero(tmp_path):
    out = run(tmp_path, '_lc_pcl_measure() { return 1; }; _used_bytes() { echo; }; cp "$FIX/manifest.json" "$LC/run/manifest.json"; '
                        'lc_lvm_probe sda "$LC/run/manifest.json"; jq -c ".lvm.volumes[0].used_bytes" "$LC/run/manifest.json"; '
                        'lc_run_total "$LC/run/manifest.json"')
    assert out.stdout.split()[-2:] == ["null", "null"], out.stdout + out.stderr    # min-free says "unchecked" -- never "0 bytes needed"


def test_the_runs_total_counts_the_volumes_and_the_pv_head_not_the_whole_pv(tmp_path):
    out, m, _calls = _probe(tmp_path, tail='lc_run_total "$LC/run/manifest.json"')
    want = 1000000 + 2048 * 512 + 4096000 + 0 + 65536 * 512
    assert out.stdout.split()[-1] == str(want), out.stdout
    assert want < MANIFEST["partitions"][1]["used_bytes"], "the smart total must be smaller than the PV's dd"


# --- the floor: dd, and the reason ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("reason,word", [
    ("LVM שאינו בהיקף (thin-pool)", "thin-pool"),
    ("LVM — pvs/vgs/lvs לא ענו על /dev/src3 (הפרטים ביומן)", "pvs/vgs/lvs"),
])
def test_what_the_gate_refuses_stays_raw_and_says_why(tmp_path, reason, word):
    out, m, calls = _probe(tmp_path, REASON=reason)
    assert "rc=0" in out.stdout, out.stdout + out.stderr
    pv = _row(m, 3)
    assert pv["copy"] == "raw" and pv["raw_why"].startswith("LVM: ") and word in pv["raw_why"], pv
    assert "head_bytes" not in pv and "lvm" not in m
    assert "prepare" not in calls                                            # nothing is built for what is not read


def test_a_pv_that_falls_back_to_raw_counts_all_of_its_bytes_not_the_estimates(tmp_path):
    # the screen's number before the start was the head and the volumes (lc_lvm_estimate); the copy then moves all of the PV
    out = run(tmp_path, 'jq ".partitions[1].used_bytes = 38699008" "$FIX/manifest.json" > "$LC/run/manifest.json"; '
                        'lc_lvm_probe sda "$LC/run/manifest.json"; echo "rc=$?"; jq -c ".partitions[1] | [.copy, .used_bytes, .size_bytes]" "$LC/run/manifest.json"',
              REASON="LVM שאינו בהיקף (thin-pool)")
    assert out.stdout.split()[-1] == '["raw",500000000,500000000]', out.stdout + out.stderr


def test_a_manual_raw_request_is_the_baseline_of_a_timing_and_prepares_nothing(tmp_path):
    out, m, calls = _probe(tmp_path, LC_LVM="raw")
    assert "rc=0" in out.stdout and _row(m, 3)["copy"] == "raw" and "LC_LVM=raw" in _row(m, 3)["raw_why"], m
    assert "lvm" not in m and "prepare" not in calls and "reason" not in calls, calls


def test_a_prepare_that_fails_stays_raw_and_lets_go_of_what_it_built(tmp_path):
    out, m, calls = _probe(tmp_path, PREPARE_RC="1")
    pv = _row(m, 3)
    assert "rc=0" in out.stdout and pv["copy"] == "raw" and "צומת של root לא נוצר" in pv["raw_why"], (out.stdout, pv)
    assert "lvm" not in m and calls.count("release") == 1
    assert not (tmp_path / "run" / "capture.lvmpv").exists()


def test_a_filesystem_that_could_not_be_read_at_all_is_not_guessed(tmp_path):
    # blkid failing is "not checked", never "unknown" -- an unknown filesystem is raw, an unchecked one is the whole PV raw
    out, m, calls = _probe(tmp_path, FS_131="unreadable")
    pv = _row(m, 3)
    assert "rc=0" in out.stdout and pv["copy"] == "raw" and "131" in pv["raw_why"] and "לא נקראה" in pv["raw_why"], (out.stdout, pv)
    assert "lvm" not in m and "release" in calls


def test_an_agent_without_the_lvm_library_copies_as_before(tmp_path):
    out = run(tmp_path, 'unset -f lvm_capture_prepare; cp "$FIX/manifest.json" "$LC/run/manifest.json"; lc_lvm_probe sda "$LC/run/manifest.json"; echo "rc=$?"; '
                        'cmp "$FIX/manifest.json" "$LC/run/manifest.json" && echo same')
    assert "rc=0" in out.stdout and "same" in out.stdout, out.stdout + out.stderr


def test_a_disk_with_no_pv_is_not_touched(tmp_path):
    out = run(tmp_path, 'jq "del(.partitions[1])" "$FIX/manifest.json" > "$LC/run/manifest.json"; cp "$LC/run/manifest.json" "$LC/run/before"; '
                        'lc_lvm_probe sda "$LC/run/manifest.json"; echo "rc=$?"; cmp "$LC/run/before" "$LC/run/manifest.json" && echo same; '
                        'cat "$RUN_DIR/calls" 2>/dev/null | wc -l')
    assert "rc=0" in out.stdout and "same" in out.stdout and out.stdout.split()[-1] == "0", out.stdout + out.stderr


# --- what reads the manifest knows the volumes ---------------------------------------------------------------------------

def test_a_volume_marked_raw_is_marked_in_its_own_row_and_counted(tmp_path):
    out, m, _c = _probe(tmp_path, tail='lc_raw_mark "$LC/run/manifest.json" 129 "partclone סירב"; lc_raw_flags t "$LC/run/manifest.json"')
    m = json.loads((tmp_path / "run" / "lc" / "run" / "manifest.json").read_text(encoding="utf-8"))
    assert _row(m, 129)["copy"] == "raw" and _row(m, 129)["raw_why"] == "partclone סירב"
    assert "copy" not in _row(m, 3) and "copy" not in _row(m, 1)             # the index is the volume's: no partition was marked
    assert out.stdout.split()[-1] == "2,-1", out.stdout                      # data (by name) and root (just now)


def test_the_orange_note_names_a_volume_by_its_vg_and_lv(tmp_path):
    out, _m, _c = _probe(tmp_path, tail='mkdir -p "$RUN_DIR/targets/sdb"; lc_raw_note sdb "$LC/run/manifest.json"')
    assert "כרך vg0/data — מערכת הקבצים לא מזוהה" in out.stdout and "מחיצה 3" not in out.stdout, out.stdout


def test_a_volume_that_is_raw_stops_the_grow_of_the_root_it_would_have_been(tmp_path):
    # the grown one is the PV (3); the root volume is what lvm_grow_pick names after it. A raw root volume has no grower.
    out, _m, _c = _probe(tmp_path, tail=(
        'lvm_grow_pick() { echo "129|vg0|root"; }; mkdir -p "$RUN_DIR/targets/sdb"; echo "3|1|2" > "$RUN_DIR/targets/sdb/expanded"; '
        'lc_raw_nogrow sdb "$LC/run/manifest.json"; echo "after-smart: $(ls "$RUN_DIR/targets/sdb")"; '
        'lc_raw_mark "$LC/run/manifest.json" 129 "partclone סירב"; echo "3|1|2" > "$RUN_DIR/targets/sdb/expanded"; '
        'lc_raw_nogrow sdb "$LC/run/manifest.json"; echo "after-raw: $(ls "$RUN_DIR/targets/sdb")"'))
    assert "after-smart: expanded" in out.stdout and "after-raw: \n" in out.stdout + "\n", out.stdout + out.stderr


def test_the_readback_list_has_the_volumes_and_reads_the_pv_as_far_as_its_head(tmp_path):
    # the filter is the one readbacklc.sh runs, taken from the file: this fails when that line stops counting volumes
    src = (REPO / "agent" / "lib" / "localclone" / "readbacklc.sh").read_text(encoding="utf-8")
    found = re.search(r"jq -r '([^']*select\(\.fs != \"swap\"\)[^']*)'", src)
    assert found, "the readback's jq list is not where this test looks"
    (tmp_path / "list.jq").write_text(found.group(1), newline="\n")
    out, _m, _c = _probe(tmp_path, tail=f'jq -r -f {posix(tmp_path / "list.jq")!r} "$LC/run/manifest.json"')
    rows = [ln for ln in out.stdout.splitlines() if "|" in ln]
    assert rows == ["1|vfat|33554432", "3|LVM2_member|1048576", "129|ext4|314572800", "131|raw|33554432"], rows


def test_the_copy_plan_carries_the_volume_rows_after_the_partitions(tmp_path):
    out, _m, _c = _probe(tmp_path, tail='manifest_plan_all "$LC/run/manifest.json" | cut -d"|" -f1-4,7')
    assert [ln for ln in out.stdout.splitlines() if "|" in ln] == [
        f"1|C12A7328-F81F-11D2-BA4B-00A0C93EC93B|esp|vfat|local:p1",
        f"3|{PV_GUID}|linux|LVM2_member|local:p3",
        f"129|{PV_GUID}|linux|ext4|local:p129",
        f"130|{PV_GUID}|swap|swap|",
        f"131|{PV_GUID}|data|unknown|local:p131",
    ], out.stdout + out.stderr


# --- the number before the start --------------------------------------------------------------------------------------------

#: head 1 MiB + root's used blocks (the stub's partclone measure) + swap 0 + data, a filesystem partclone does not know: all of it
ESTIMATE = 2048 * 512 + 4096000 + 0 + 65536 * 512


def _estimate(tmp_path: Path, **env) -> tuple[str, subprocess.CompletedProcess]:
    out = run(tmp_path, 'lc_lvm_estimate sda 3 500000000; echo "rc=$?"', **env)
    return out.stdout.split()[0] if out.stdout.split() else "", out


def test_the_estimate_before_the_start_is_the_head_and_the_volumes_not_the_whole_pv(tmp_path):
    n, out = _estimate(tmp_path)
    assert n == str(ESTIMATE) and "rc=0" in out.stdout, out.stdout + out.stderr
    assert not (tmp_path / "run" / "lc" / "measure" / "lvm.sda").exists(), "the nodes were not released, so their registry stays"
    assert not list((tmp_path / "run").glob("lvm.*")), "a run's own state was written by an estimate"


@pytest.mark.parametrize("env,why", [
    ({"REASON": "LVM שאינו בהיקף (thin-pool)"}, "the gate refuses"),
    ({"PREPARE_RC": "1"}, "the nodes do not build"),
    ({"FS_131": "unreadable"}, "a volume's filesystem is unreadable"),
    ({"LC_LVM": "raw"}, "a manual raw request"),
])
def test_an_estimate_that_cannot_be_told_is_the_whole_pv_never_less(tmp_path, env, why):
    n, out = _estimate(tmp_path, **env)
    assert n == "500000000", (why, out.stdout, out.stderr)


def test_an_estimate_with_a_volume_not_measured_is_the_whole_pv(tmp_path):
    out = run(tmp_path, '_lc_pcl_measure() { return 1; }; _used_bytes() { echo; }; lc_lvm_estimate sda 3 500000000')
    assert out.stdout.split()[0] == "500000000", out.stdout + out.stderr


def test_an_agent_without_the_lvm_library_estimates_the_whole_pv(tmp_path):
    out = run(tmp_path, 'unset -f lvm_capture_prepare; lc_lvm_estimate sda 3 500000000')
    assert out.stdout.split()[0] == "500000000", out.stdout + out.stderr


COPY_SIZE = ('mkdir -p "$LC/inv"; printf "1|G|U|2048|2048\\n3|G|U|204800|976562\\n" > "$LC/inv/sda.parts"; '
             'partition_node() { echo "/dev/src$2"; }; disk_serial() { echo SER; }; '
             '_fs_of() { case "$1" in /dev/src3) echo LVM2_member ;; */n129) echo ext4 ;; */n130) echo swap ;; */n131) echo unknown ;; *) echo vfat ;; esac; }; ')


def test_what_the_screen_counts_before_the_start_is_the_estimate_of_the_pv(tmp_path):
    # lc_copy_size is the number of the screen's "copies N GB"; before #5192 a PV was partclone.dd: all of its sectors
    out = run(tmp_path, COPY_SIZE + 'lc_copy_size sda; cat "$LC/measure/sda.copy"; cat "$LC/measure/sda.copy.parts"')
    lines = [w for w in out.stdout.split() if "|" in w]   # the agent's log lines go to stdout too
    assert lines[0] == f"{4096000 + ESTIMATE}|" and lines[1:] == ["1|4096000", f"3|{ESTIMATE}"], out.stdout + out.stderr


def test_the_screen_counts_the_whole_pv_when_the_estimate_is_not_there(tmp_path):
    out = run(tmp_path, COPY_SIZE + 'unset -f lc_lvm_estimate; lc_copy_size sda; cat "$LC/measure/sda.copy.parts"')
    assert [w for w in out.stdout.split() if "|" in w] == ["1|4096000", f"3|{976562 * 512}"], out.stdout + out.stderr


# --- the end of the run -----------------------------------------------------------------------------------------------------

def test_the_end_of_a_run_lets_go_of_the_sources_nodes(tmp_path):
    out = run(tmp_path, 'mkdir -p "$RUN_DIR/targets/sda"; echo "3|isv-s-sda-3" > "$RUN_DIR/targets/sda/lvm.nodes"; : > "$RUN_DIR/lvm.vols"; : > "$RUN_DIR/capture.lvmpv"; '
                        'lc_lvm_end sda; echo "rc=$?"; ls "$RUN_DIR"; cat "$RUN_DIR/calls"')
    assert "rc=0" in out.stdout and "lvm_release" in out.stdout and "lvm.vols" not in out.stdout and "capture.lvmpv" not in out.stdout, out.stdout


def test_a_node_that_stays_held_is_said_in_source_restore_and_the_run_still_ends(tmp_path):
    out = run(tmp_path, 'mkdir -p "$RUN_DIR/targets/sda"; echo "3|isv-s-sda-3" > "$RUN_DIR/targets/sda/lvm.nodes"; '
                        'lvm_release() { LVM_RELEASE_ERR="isv-s-sda-3 busy"; return 1; }; lc_lvm_end sda; echo "rc=$?"; cat "$LC/run/source_restore"')
    assert "rc=0" in out.stdout and "isv-s-sda-3 busy" in out.stdout and "אתחלו" in out.stdout, out.stdout + out.stderr


def test_a_run_with_no_lvm_has_nothing_to_release(tmp_path):
    out = run(tmp_path, 'lc_lvm_end sda; echo "rc=$?"; cat "$RUN_DIR/calls" 2>/dev/null | wc -l')
    assert "rc=0" in out.stdout and out.stdout.split()[-1] == "0", out.stdout + out.stderr


# --- the wiring ---------------------------------------------------------------------------------------------------------------

def test_the_agent_loads_the_library_and_the_engine_calls_it_guarded():
    agent = (REPO / "agent" / "imagesrv-agent").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/lclvm.sh"' in agent
    lc = (REPO / "agent" / "lib" / "localclone" / "localclone.sh").read_text(encoding="utf-8")
    assert 'lc_lvm_probe "$_lr_src" "$_lr_r/manifest.json"' in lc and 'lc_lvm_end "$_lr_src"' in lc
    assert lc.count("command -v lc_lvm_") == 2, "both calls are guarded: an agent without the library is the floor"
    assert "manifest_plan_all" in (REPO / "agent" / "lib" / "localclone" / "lccopy.sh").read_text(encoding="utf-8")
