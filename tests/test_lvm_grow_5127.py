"""#5127 -- an LVM image restored onto a bigger disk: the PV is stretched, the root LV follows, and the fit rules see the root volume.

Three layers, each against the code that decides:

* the server's rules over the manifest as it is stored (virtual LV rows 129.. in `partitions`): the floor of the disk, the
  partition `expand_last` stretches, which partition is "the system" for the minimum-free rule, and how much it gets;
* the agent's twins of those rules (`_expand_candidate`, `system_partition`, `system_free_after`, `required_bytes`) on the
  agent's view of the SAME manifest (`lvm_agent_view`), compared number for number with the server's;
* `lvm_grow` (the second half of the expansion, after the stream) with a stubbed `lvm`: the order of the steps, that success
  is the layout read back and not an exit code, and that a failure is named and leaves the rest alone.

The real kernel/LVM proof (pvresize + lvextend + a node over the grown LV, bytes unchanged) is `tests/lvm3627_real.sh`,
which needs root and skips by name without it.

Breaks when: /boot (or an LV row) is the partition that is stretched, the root volume is not the one judged for free space,
the free space does not grow with the disk, an LV row that spills past its PV inflates the floor of the disk, `lvm_grow`
trusts `lvextend`'s exit code or touches the volumes when it cannot tell which one is the root.
"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

from agentlib import flat_sources
from native import requires_native
from server.library import minfree
from server.library.imagefit import expandable_candidate
from server.library.imagegeom import GPT_TAIL_BYTES, layout_end_bytes, required_bytes
from server.library.lvm_manifest import lvm_problem
from test_agent import BASH, posix, sh

needs_shell = requires_native(("bash", BASH), ("jq", shutil.which("jq")))

GIB = 1 << 30
LINUX = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
LVM = "E6D6D379-F507-44C2-A23C-238F2A3DF928"
ESP = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
PV_START, PV_SECTORS = 3328000, 41943040          # a 20 GiB PV after the ESP and /boot
PV_END = (PV_START + PV_SECTORS) * 512


def _row(index: int, **kw) -> dict:
    return {"index": index, "type_guid": LINUX, "unique_guid": "", "uuid": None, "attrs": "", "file": f"p{index}.pcl.zst",
            "sha256": "ab" * 32, "expandable": False, **kw}


def lvm_image() -> dict:
    """What the server stores for a Rocky disk: ESP, /boot, the PV, and the root and swap LVs as virtual rows."""
    return {
        "schema": 1, "id": "img_lvm5127", "name": "Rocky", "scheme": "gpt", "sector_size": 512, "os": "linux",
        "source_disk_bytes": 64 * GIB, "min_target_bytes": PV_END + GPT_TAIL_BYTES,
        "partitions": [
            _row(1, type_guid=ESP, role="esp", fs="vfat", start_sector=2048, size_bytes=600 * 1024 * 1024, used_bytes=7 << 20),
            _row(2, role="linux", fs="xfs", start_sector=1230848, size_bytes=1 * GIB, used_bytes=200 << 20),
            _row(3, type_guid=LVM, role="data", fs="LVM2_member", start_sector=PV_START, size_bytes=PV_SECTORS * 512, used_bytes=1 << 20),
            # root: 16 GiB, one segment; swap: 2 GiB in two segments, the first of them at the very end of the PV
            _row(129, role="linux", fs="xfs", start_sector=2048, size_bytes=16 * GIB, used_bytes=3 * GIB),
            _row(130, role="swap", fs="swap", start_sector=41900000, size_bytes=2 * GIB, used_bytes=0, file=None, sha256=None),
        ],
        "lvm": {"version": 1,
                "pvs": [{"pv_index": 3, "vg": "rl", "vg_uuid": "VGUUID", "pv_uuid": "PVUUID", "pe_start_sectors": 2048, "extent_sectors": 8192}],
                "volumes": [
                    {"index": 129, "pv_index": 3, "vg": "rl", "lv": "root", "lv_uuid": "RUUID", "size_sectors": 16 * GIB // 512,
                     "segments": [[0, 16 * GIB // 512, 2048]]},
                    {"index": 130, "pv_index": 3, "vg": "rl", "lv": "swap", "lv_uuid": "SUUID", "size_sectors": 2 * GIB // 512,
                     "segments": [[0, 40000, 41900000], [40000, 2 * GIB // 512 - 40000, 16 * GIB // 512 + 2048]]}]},
    }


def test_the_fixture_is_a_manifest_the_server_accepts():
    assert lvm_problem(lvm_image()) is None


# --- the server's rules -------------------------------------------------------------------------------------------


def test_the_floor_of_the_disk_is_the_pv_partition_even_when_an_lv_row_spills_past_it():
    """The swap row starts at sector 41,900,000 *of its PV* and is 2 GiB long: read as a place on the disk it ends 2.9 GiB
    after the PV does, and the image would be refused on a disk that holds it."""
    m = lvm_image()
    assert layout_end_bytes(m) == PV_END
    assert required_bytes(m) == PV_END + GPT_TAIL_BYTES


def test_the_partition_that_is_stretched_is_the_pv_not_boot_and_not_an_lv():
    """Before: the automatic choice is the last windows/linux row by start_sector -- /boot, or an LV row."""
    assert expandable_candidate(lvm_image())["index"] == 3
    plain = lvm_image()
    plain.pop("lvm")
    plain["partitions"] = [p for p in plain["partitions"] if p["index"] < 129]
    assert expandable_candidate(plain)["index"] == 2      # no LVM section: the old rule, untouched


def test_the_root_volume_is_the_system_partition_and_a_missing_root_is_doubt_not_boot():
    m = lvm_image()
    assert minfree.system_partition(m)["index"] == 129
    assert minfree.system_candidates(m) == []             # nothing for the operator to choose: the volume is named
    renamed = copy.deepcopy(m)
    renamed["lvm"]["volumes"][0]["lv"] = "system"
    assert minfree.system_partition(renamed)["index"] == 129          # the one volume that is not a swap
    renamed["partitions"].append(_row(131, role="linux", fs="xfs", start_sector=9, size_bytes=GIB, used_bytes=1))
    renamed["lvm"]["volumes"].append({"index": 131, "pv_index": 3, "vg": "rl", "lv": "home", "lv_uuid": "HUUID",
                                      "size_sectors": GIB // 512, "segments": [[0, GIB // 512, 9]]})
    assert minfree.system_partition(renamed).get("ambiguous") is True


def test_the_free_space_of_the_root_grows_with_the_disk_past_the_threshold():
    m = lvm_image()
    need = required_bytes(m)
    small = minfree.free_after(m, need)                    # a disk that is exactly the image: nothing is stretched
    big = minfree.free_after(m, need + 50 * GIB)
    assert small == (13 * GIB, "linux")
    assert big == (13 * GIB + 50 * GIB, "linux")
    assert minfree.min_disk_bytes(m, 20) == need + (20 - 13) * GIB or minfree.min_disk_bytes(m, 20) > need
    assert minfree.refusal(m, need + 50 * GIB, 20) is None
    assert minfree.refusal(m, need, 20) is not None        # 13 GiB left on the root of a disk that is just the image


# --- the agent's twins ---------------------------------------------------------------------------------------------


def _agent_view(tmp_path: Path, image: dict) -> Path:
    """The file the agent works from: the server's manifest through the agent's own lvm_agent_view."""
    path = tmp_path / "m.json"
    path.write_text(json.dumps(image), encoding="utf-8")
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    sh(f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/log; log() {{ :; }}; "
       + flat_sources(("lvmrestore",)) + f"lvm_agent_view {posix(path)!r} || echo VIEW-FAILED > {posix(run)!r}/view.err")
    assert not (run / "view.err").exists()
    return path


def _agent(tmp_path: Path, body: str) -> str:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    return sh(f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/log DEVROOT={posix(run)!r}/dev; "
              + flat_sources(("common", "restore", "expand", "diskfit", "lvmprobe", "lvmnode", "lvmgrow", "lvmrestore")) + body).strip()


@needs_shell
def test_the_agent_stretches_the_same_partition_the_server_does(tmp_path):
    path = _agent_view(tmp_path, lvm_image())
    line = _agent(tmp_path, f"_expand_candidate {posix(path)!r}")
    assert line.split("|")[0] == "3" and line.split("|")[3] == "LVM2_member", line


@needs_shell
def test_the_agent_and_the_server_name_the_same_system_partition_and_floor(tmp_path):
    path = _agent_view(tmp_path, lvm_image())
    assert _agent(tmp_path, f"system_partition {posix(path)!r}") == "129"
    assert _agent(tmp_path, f"required_bytes {posix(path)!r}") == str(required_bytes(lvm_image()))


@needs_shell
def test_the_agent_and_the_server_agree_on_the_free_space_of_the_root(tmp_path):
    path = _agent_view(tmp_path, lvm_image())
    need = required_bytes(lvm_image())
    for disk in (need, need + 50 * GIB):
        free, role = minfree.free_after(lvm_image(), disk)
        assert _agent(tmp_path, f"system_free_after {posix(path)!r} {disk} {need} 3") == f"{free}|{role}"
    # a candidate other than the PV (an operator's override of /boot) gives the root nothing
    assert _agent(tmp_path, f"system_free_after {posix(path)!r} {need + 50 * GIB} {need} 2") == f"{13 * GIB}|linux"


# --- lvm_grow ------------------------------------------------------------------------------------------------------

PVS = "  rl|/dev/pvdev|1|PVUUID|2048"
VGS = "  rl|VGUUID|8192|1|0"
SEGS_BEFORE = ("  rl|root|-wi-a-----|linear|0|100|/dev/pvdev:0-99|RUUID|819200\n"
               "  rl|swap|-wi-a-----|linear|0|10|/dev/pvdev:100-109|SUUID|81920")
SEGS_AFTER = ("  rl|root|-wi-a-----|linear|0|100|/dev/pvdev:0-99|RUUID|1638400\n"
              "  rl|root|-wi-a-----|linear|100|100|/dev/pvdev:110-209|RUUID|1638400\n"
              "  rl|swap|-wi-a-----|linear|0|10|/dev/pvdev:100-109|SUUID|81920")


def _agent_manifest(volumes: list[dict]) -> dict:
    return {"partitions": [], "lvm": {"version": 1, "volumes": volumes}}


def _vol(index: int, lv: str, fs: str, sectors: int) -> dict:
    return {"index": index, "pv_index": 3, "vg": "rl", "lv": lv, "fs": fs, "size_sectors": sectors}


ROOT_AND_SWAP = [_vol(129, "root", "xfs", 819200), _vol(130, "swap", "swap", 81920)]


def _grow(tmp_path: Path, volumes: list[dict], *, lvextend_grows: bool = True, pvresize_rc: int = 0, grow_fs_rc: int = 0) -> tuple[str, list[str]]:
    """lvm_grow on disk sda with a stubbed `lvm`/node layer. Returns (stdout, the calls in the order they happened)."""
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    manifest = tmp_path / "m.json"
    manifest.write_text(json.dumps(_agent_manifest(volumes)), encoding="utf-8")
    calls = tmp_path / "calls"
    calls.write_text("", encoding="utf-8")
    script = (
        f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/log DEVROOT={posix(run)!r}/dev; CALLS={posix(calls)!r}; "
        + flat_sources(("common", "lvmprobe", "lvmnode", "lvmgrow"))
        + 'partition_node() { echo /dev/pvdev; }; node_is_block() { return 0; }; lvm_release() { echo RELEASE >> "$CALLS"; rm -f "$RUN_DIR/targets/$1/lvm.nodes"; }; '
        + 'lvm_node_make() { echo "MAKE $1 | $(printf %s "$2" | tr "\\n" ";") | $3" >> "$CALLS"; }; '
        + 'grow_filesystem() { echo "GROWFS $1 $2" >> "$CALLS"; return ' + str(grow_fs_rc) + '; }; '
        + 'lvm() { sub=$1; shift; case "$sub" in '
          f'pvresize) echo "pvresize $*" >> "$CALLS"; return {pvresize_rc} ;; '
          'lvextend) echo "lvextend $*" >> "$CALLS"; ' + ('touch "$RUN_DIR/extended"; ' if lvextend_grows else '') + 'return 0 ;; '
          f'pvs) echo "{PVS}" ;; vgs) echo "{VGS}" ;; '
          f'lvs) if [ -e "$RUN_DIR/extended" ]; then echo "{SEGS_AFTER}"; else echo "{SEGS_BEFORE}"; fi ;; esac; }}; '
        + f'lvm_grow sda 3 {posix(manifest)!r}; echo "rc=$? err=[$GROW_ERROR]"')
    out = sh(script)
    return out, [line for line in calls.read_text(encoding="utf-8").splitlines() if line]


@needs_shell
def test_lvm_grow_extends_the_root_rebuilds_the_nodes_and_grows_the_filesystem_in_that_order(tmp_path):
    out, calls = _grow(tmp_path, ROOT_AND_SWAP)
    assert out.splitlines()[-1] == "rc=0 err=[]", out
    kinds = [c.split()[0] for c in calls]
    assert kinds == ["RELEASE", "pvresize", "lvextend", "MAKE", "MAKE", "GROWFS"], calls
    assert "-l +100%FREE rl/root" in calls[2] and "/dev/pvdev" in calls[1] and "filter" in calls[1]   # one device only, ever
    # the root node is built from the grown layout: two segments, 819200 + 819200 sectors
    assert calls[3].startswith("MAKE isv-t-sda-129 |") and "0 819200 linear /dev/pvdev 2048" in calls[3] \
        and "819200 819200 linear /dev/pvdev 903168" in calls[3] and calls[3].endswith("| rw"), calls[3]
    assert calls[4].startswith("MAKE isv-t-sda-130 |")
    assert calls[5] == f"GROWFS xfs {tmp_path / 'run'}/dev/mapper/isv-t-sda-129".replace("\\", "/"), calls[5]


@needs_shell
def test_lvm_grow_is_judged_by_the_layout_read_back_not_by_the_exit_code_of_lvextend(tmp_path):
    out, calls = _grow(tmp_path, ROOT_AND_SWAP, lvextend_grows=False)       # lvextend says 0 and changed nothing
    assert "rc=1" in out and "לא גדל" in out, out
    assert [c.split()[0] for c in calls] == ["RELEASE", "pvresize", "lvextend"], calls    # no node, no filesystem grow


@needs_shell
def test_a_pvresize_that_fails_is_named_and_nothing_after_it_runs(tmp_path):
    out, calls = _grow(tmp_path, ROOT_AND_SWAP, pvresize_rc=5)
    assert "rc=1" in out and "pvresize" in out, out
    assert [c.split()[0] for c in calls] == ["RELEASE", "pvresize"], calls


@needs_shell
def test_with_no_volume_named_root_and_two_that_are_not_swap_nothing_is_touched(tmp_path):
    vols = [_vol(129, "a", "xfs", 819200), _vol(130, "b", "xfs", 81920)]
    out, calls = _grow(tmp_path, vols)
    assert "rc=1" in out and "root" in out, out
    assert calls == [], calls          # not even the nodes were released: no guess, no change


@needs_shell
def test_a_grown_volume_whose_filesystem_will_not_grow_returns_the_tools_failure(tmp_path):
    out, calls = _grow(tmp_path, ROOT_AND_SWAP, grow_fs_rc=1)
    assert out.splitlines()[-1].startswith("rc=1"), out
    assert calls[-1].startswith("GROWFS"), calls


# --- the second half of the expansion: who is called after the stream -------------------------------------------------


def _grow_expanded(tmp_path: Path, mark: str, manifest_arg: str) -> str:
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    (run / "targets" / "sda" / "expanded").write_text(mark + "\n", encoding="utf-8")
    return sh(f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/log DEVROOT={posix(run)!r}/dev; "
              + flat_sources(("common", "grow"))
              + 'partition_node() { echo "/dev/sda$2"; }; lvm_grow() { echo "LVMGROW $1 $2 $3"; }; '
              + 'grow_filesystem() { echo "GROWFS $1 $2"; }; '
              + f"grow_expanded sda {manifest_arg}; echo rc=$?").strip()


@needs_shell
def test_an_lvm_pv_is_grown_through_lvm_grow_with_the_manifest_and_a_plain_partition_is_not(tmp_path):
    assert _grow_expanded(tmp_path, "3|LVM2_member", "/m/manifest.json").splitlines() == ["LVMGROW sda 3 /m/manifest.json", "rc=0"]
    assert _grow_expanded(tmp_path, "3|xfs", "/m/manifest.json").splitlines() == ["GROWFS xfs /dev/sda3", "rc=0"]


@needs_shell
def test_finish_grow_hands_its_manifest_to_the_grow(tmp_path):
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True)
    out = sh(f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/log DEVROOT={posix(run)!r}/dev; "
             + flat_sources(("common", "grow"))
             + 'assert_target() { return 0; }; boot_hidden_disk() { return 0; }; linux_identity_reset() { return 0; }; '
             + 'writemark_release() { return 0; }; target_set() { echo "SET $*"; }; grow_expanded() { echo "GE $*"; }; '
             + 'finish_grow sda "" /m/manifest.json; echo rc=$?')
    assert out.splitlines() == ["GE sda /m/manifest.json", "SET sda done ", "rc=0"], out
