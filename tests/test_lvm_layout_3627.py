"""#3627 -- LVM on capture and restore: the pure parts, on the text of a real Rocky 9 VM (tests/fixtures/lvm3627).

`lvm_layout` turns the text of `pvs`/`vgs`/`lvs --segments` into one layout (VG, segments, sizes) or says "unknown";
`lvm_table` turns a layout into the dm-linear table of one LV. The numbers are the ones `dmsetup table` printed on
the real machine (root at 4196352 sectors into the PV, swap at 2048): a layout that came out differently would build
a node over the wrong bytes, and a restore would write the root filesystem over the swap.

Breaks when: a hole, a second PV or an empty listing is let through as a layout, the table of an LV points at another
offset than the VM's own, the agent's view of a manifest still holds an LV as a partition (every GPT reader of the
agent would then take its relative start for a place on the disk), or a virtual index answers with a made-up /dev path.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from native import requires_native
from test_agent import AGENT, BASH, REPO, posix, sh

pytestmark = requires_native(("bash", BASH))

FIX = REPO / "tests" / "fixtures" / "lvm3627"
LIB = posix(AGENT / "lib")


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def layout(pvs: str, vgs: str, segs: str) -> tuple[str, str]:
    """(stdout, rc) of lvm_layout for the three listings, passed as arguments."""
    done = subprocess.run([BASH, "-c", f'. {LIB}/lvm/lvmprobe.sh; lvm_layout "$1" "$2" "$3"; echo "rc=$?"', "x", pvs, vgs, segs],
                          capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    return "\n".join(lines[:-1]), lines[-1]


ROCKY = (fixture("rocky9-pvs.txt"), fixture("rocky9-vgs.txt"), fixture("rocky9-segs.txt"))


def test_the_rocky_layout_is_what_the_vm_printed():
    out, rc = layout(*ROCKY)
    assert rc == "rc=0"
    assert out.splitlines() == [
        "vg|rlm_rocky3627|sQaC7f-rccm-ctMZ-7V1p-7MMe-AAfh-DmHICs|FaYl45-nDPO-enHt-7l52-Z841-Sxqv-Vv9Yaj|2048|8192",
        "seg|root|zwZDZB-eNVL-173h-kf03-OOen-1AGQ-QDsW0O|0|34414592|4196352",
        "seg|swap|Hys7gn-RUUj-WDbx-9iFR-P0hp-rxtL-HJed1A|0|4194304|2048",
        "lv|root|zwZDZB-eNVL-173h-kf03-OOen-1AGQ-QDsW0O|34414592",
        "lv|swap|Hys7gn-RUUj-WDbx-9iFR-P0hp-rxtL-HJed1A|4194304",
    ]


@pytest.mark.parametrize("lv,want", [("root", "0 34414592 linear /dev/sda3 4196352"),
                                     ("swap", "0 4194304 linear /dev/sda3 2048")])
def test_the_table_of_an_lv_is_the_one_dmsetup_printed_on_the_vm(lv, want):
    out, _ = layout(*ROCKY)
    got = sh(f'. {LIB}/lvm/lvmprobe.sh; . {LIB}/lvm/lvmnode.sh; lvm_table "$(cat <<\'EOF\'\n{out}\nEOF\n)" {lv} /dev/sda3')
    assert got.strip() == want


def test_the_head_node_covers_exactly_the_pe_start():
    out, _ = layout(*ROCKY)
    got = sh(f'. {LIB}/lvm/lvmprobe.sh; . {LIB}/lvm/lvmnode.sh; lvm_head_table "$(cat <<\'EOF\'\n{out}\nEOF\n)" /dev/sda3')
    assert got.strip() == "0 2048 linear /dev/sda3 0"


def _segs(*rows: str) -> str:
    return "\n".join(rows) + "\n"


@pytest.mark.parametrize("why,pvs,vgs,segs", [
    ("empty listings", "", "", ""),
    ("a second PV", ROCKY[0] + "rlm_rocky3627|/dev/sdb3|1|X-Y|2048\n", ROCKY[1].replace("|1|0", "|2|0"), ROCKY[2]),
    ("a missing PV in the VG", ROCKY[0], ROCKY[1].replace("|1|0", "|1|1"), ROCKY[2]),
    ("no segments", ROCKY[0], ROCKY[1], ""),
    ("a hole inside an LV",
     ROCKY[0], ROCKY[1],
     _segs("  rlm_rocky3627|root|-wi-ao----|linear|0|100|/dev/sda3:512-611|zw|34414592",
           "  rlm_rocky3627|root|-wi-ao----|linear|150|100|/dev/sda3:700-799|zw|34414592")),
])
def test_a_listing_that_cannot_be_trusted_is_unknown_never_a_layout(why, pvs, vgs, segs):
    out, rc = layout(pvs, vgs, segs)
    assert rc == "rc=2" and out.startswith("unknown|"), (why, out, rc)


def test_two_segments_of_one_lv_become_two_table_lines():
    segs = _segs("  rlm_rocky3627|swap|-wi-ao----|linear|0|512|/dev/sda3:0-511|Hys7gn-RUUj-WDbx-9iFR-P0hp-rxtL-HJed1A|8388608",
                 "  rlm_rocky3627|swap|-wi-ao----|linear|512|512|/dev/sda3:9000-9511|Hys7gn-RUUj-WDbx-9iFR-P0hp-rxtL-HJed1A|8388608")
    out, rc = layout(ROCKY[0], ROCKY[1], segs)
    assert rc == "rc=0", out
    got = sh(f'. {LIB}/lvm/lvmprobe.sh; . {LIB}/lvm/lvmnode.sh; lvm_table "$(cat <<\'EOF\'\n{out}\nEOF\n)" swap /dev/sda3')
    assert got.splitlines() == ["0 4194304 linear /dev/sda3 2048", "4194304 4194304 linear /dev/sda3 73730048"]


# --- the agent's view of a manifest, and the plan rows --------------------------------------------------------

PART = {"type_guid": "0FC63DAF-8483-4772-8E79-3D69D8477DE4", "unique_guid": "", "attrs": ""}


def manifest(volumes_extra=None, drop_row=None) -> dict:
    rows = [
        {**PART, "index": 1, "role": "esp", "fs": "vfat", "start_sector": 2048, "size_bytes": 1 << 28, "file": "p1.pcl.zst",
         "sha256": "a" * 64, "expandable": False},
        {**PART, "index": 3, "role": "data", "fs": "LVM2_member", "start_sector": 4000000, "size_bytes": 1 << 30,
         "file": "p3.pcl.zst", "sha256": "b" * 64, "expandable": False},
        {**PART, "index": 129, "role": "linux", "fs": "xfs", "start_sector": 4196352, "size_bytes": 34414592 * 512,
         "file": "p129.pcl.zst", "sha256": "c" * 64, "expandable": False, "system": True, "index_xxh64": "d" * 16},
        {**PART, "index": 130, "role": "linux", "fs": "swap", "start_sector": 2048, "size_bytes": 4194304 * 512,
         "file": None, "sha256": None, "expandable": False, "uuid": "11111111-2222-3333-4444-555555555555"},
    ]
    vols = [{"index": 129, "pv_index": 3, "vg": "rl", "lv": "root", "lv_uuid": "u1", "size_sectors": 34414592,
             "segments": [[0, 34414592, 4196352]]},
            {"index": 130, "pv_index": 3, "vg": "rl", "lv": "swap", "lv_uuid": "u2", "size_sectors": 4194304,
             "segments": [[0, 4194304, 2048]]}]
    if drop_row:
        rows = [r for r in rows if r["index"] != drop_row]
    return {"partitions": rows, "lvm": {"version": 1, "pvs": [{"pv_index": 3}], "volumes": vols + (volumes_extra or [])}}


def run_view(tmp_path, m: dict) -> tuple[int, dict]:
    path = tmp_path / "m.json"
    path.write_text(json.dumps(m), encoding="utf-8")
    done = subprocess.run([BASH, "-c", f'export RUN_DIR={posix(tmp_path)} LOG_FILE={posix(tmp_path)}/log; . {LIB}/lvm/lvmrestore.sh; '
                           f'lvm_agent_view {posix(path)}; echo $?'],
                          capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
    assert done.returncode == 0, done.stderr
    return int(done.stdout.strip().splitlines()[-1]), json.loads(path.read_text(encoding="utf-8"))


def test_the_agents_view_moves_the_lv_rows_out_of_partitions_and_into_their_volumes(tmp_path):
    rc, view = run_view(tmp_path, manifest())
    assert rc == 0
    assert [p["index"] for p in view["partitions"]] == [1, 3]
    root = next(v for v in view["lvm"]["volumes"] if v["index"] == 129)
    assert root["file"] == "p129.pcl.zst" and root["fs"] == "xfs" and root["segments"] == [[0, 34414592, 4196352]]
    assert root["index_xxh64"] == "d" * 16, "the stream fields travel with the volume"


@pytest.mark.parametrize("why,m", [
    ("a volume with no stream row", manifest(drop_row=129)),
    ("a stream row with no volume", manifest(volumes_extra=[])),
])
def test_a_manifest_whose_rows_and_volumes_disagree_is_refused_and_left_as_it_was(tmp_path, why, m):
    if why.startswith("a stream row"):
        m["lvm"]["volumes"] = m["lvm"]["volumes"][:1]
    before = json.dumps(m)
    rc, after = run_view(tmp_path, m)
    assert rc != 0, why
    assert json.dumps(after) == before, "a refused manifest is not rewritten"


def test_a_manifest_without_lvm_is_not_touched(tmp_path):
    m = manifest()
    del m["lvm"]
    m["partitions"] = m["partitions"][:2]
    rc, after = run_view(tmp_path, m)
    assert rc == 0 and after == m


def plan(tmp_path, m: dict) -> list[list[str]]:
    path = tmp_path / "v.json"
    path.write_text(json.dumps(m), encoding="utf-8")
    out = sh(f'export RUN_DIR={posix(tmp_path)} LOG_FILE={posix(tmp_path)}/log DEVROOT={posix(tmp_path)}/dev; log() {{ :; }}; '
             f'. {LIB}/restore/restore.sh; . {LIB}/lvm/lvmrestore.sh; . {LIB}/restore/grow.sh 2>/dev/null; '
             f'manifest_plan_all {posix(path)}')
    return [line.split("|") for line in out.splitlines()]


def test_the_plan_of_an_lvm_image_lists_the_partitions_then_the_lv_streams(tmp_path):
    _, view = run_view(tmp_path, manifest())
    rows = plan(tmp_path, view)
    assert [(r[0], r[3]) for r in rows] == [("1", "vfat"), ("3", "LVM2_member"), ("129", "xfs"), ("130", "swap")]
    assert len(rows[0]) == 12 and len(rows[2]) == 12, "the twelve fields every reader of a plan counts on"
    assert rows[2][6] == "p129.pcl.zst" and rows[3][6] == "", "a swap has no file"
    assert rows[3][10] == "11111111-2222-3333-4444-555555555555"


def test_an_image_without_lvm_has_the_plan_it_always_had(tmp_path):
    m = manifest()
    m["partitions"] = m["partitions"][:2]
    del m["lvm"]
    assert [r[0] for r in plan(tmp_path, m)] == ["1", "3"]


# --- partition_node -------------------------------------------------------------------------------------------


def node(tmp_path, disk: str, idx: str, registry: str | None) -> tuple[str, str]:
    targets = tmp_path / "targets" / disk
    targets.mkdir(parents=True, exist_ok=True)
    if registry is not None:
        (targets / "lvm.nodes").write_text(registry, encoding="utf-8")
    script = (f'export RUN_DIR={posix(tmp_path)} LOG_FILE={posix(tmp_path)}/log DEVROOT={posix(tmp_path)}/dev; log() {{ :; }}; '
              f'. {LIB}/restore/restore.sh; . {LIB}/lvm/lvmnode.sh; echo "[$(partition_node {disk} {idx})] rc=$?"')
    done = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=60)
    assert done.returncode == 0, done.stderr
    out = done.stdout.strip().splitlines()[-1]
    return out.split("] ")[0][1:], out.split("] ")[1]


def test_a_registered_lv_answers_with_its_dm_node_and_a_partition_still_with_its_path(tmp_path):
    reg = "129|/dev/mapper/isv-t-sda-129|isv-t-sda-129\n"
    assert node(tmp_path, "sda", "129", reg) == ("/dev/mapper/isv-t-sda-129", "rc=0")
    dev = f"{posix(tmp_path)}/dev"        # DEVROOT of `node()` is the test's own directory, never the host's /dev
    assert node(tmp_path, "sda", "3", reg) == (f"{dev}/sda3", "rc=0")
    assert node(tmp_path, "nvme0n1", "3", None) == (f"{dev}/nvme0n1p3", "rc=0")


def test_an_lv_index_with_no_node_of_ours_answers_with_nothing_never_a_made_up_path(tmp_path):
    assert node(tmp_path, "sdb", "129", None) == ("", "rc=1")
    assert node(tmp_path, "sdb", "130", "129|/dev/mapper/x|x\n") == ("", "rc=1")
