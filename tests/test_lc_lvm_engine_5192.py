"""#5192 -- the local clone engine on a Linux disk on LVM, on real block devices (root, the Testrunner).

``localclone-fixture.sh setup-lvm``: ESP, /boot, and a PV that holds one VG -- root (ext4, files), swap (a fixed uuid)
and data (random bytes, no filesystem). The source is the only VG of its name that the machine ever activates while
the checks read it; the targets carry the same VG name and uuid, so each is read alone, through a filter that sees that
disk's PV and nothing else (``lvm-check``) -- independently of the engine, the way stock LVM reads a disk:

* the copy is the used blocks: the bytes the source streams are a fraction of the PV (that is the whole point -- it
  was dd), the PV's head arrives byte for byte (VG name, uuid, metadata), every volume is read back;
* the target's VG activates and holds the same volumes, the same data, the same swap uuid, the same files;
* on a larger target the PV and the root volume grow (one step: the filesystem follows its volume);
* what the gate refuses (a snapshot) and the manual floor (``LC_LVM=raw``) copy the PV raw -- the partition is byte
  for byte the source's -- and say so. That is the floor of #2017, "never worse than dd".
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

import lcfx
import test_local_clone_engine as tle
from native import requires_native
from test_local_clone_engine import fanout_bin  # noqa: F401  (the fixture: the engine test's fanout and rescuecat, built once)

pytestmark = requires_native(
    ("sudo -n", tle._sudo_ok()),
    *[(t, tle._tool(t)) for t in ("losetup", "sgdisk", "partclone.ext4", "partclone.fat", "partclone.dd", "mkfs.vfat", "mkfs.ext4", "mkswap",
                                  "pvcreate", "vgcreate", "lvcreate", "lvs", "dmsetup", "blkid", "pv", "gcc", "jq", "curl", "flock")],
    posix=True,
    why="loop devices, device-mapper and LVM as root: the Testrunner",
)

#: make_swap runs /usr/bin/mkswap unless told: the one on this machine, wherever its distribution keeps it
MKSWAP = f"MKSWAP_BIN={tle._tool('mkswap')}"
LVM_LIBS = ("lvmgate", "lvmprobe", "lvmnode", "lvmcapture", "lvmrestore", "lvmgrow", "lclvm")


@pytest.fixture(autouse=True)
def _lvm_libs(monkeypatch):
    # the engine test's own library list, plus what imagesrv-agent loads for LVM (and lclvm.sh)
    monkeypatch.setattr(tle, "LIBS", tuple(dict.fromkeys(tle.LIBS + LVM_LIBS)))


def _no_nodes_left(devs: dict[str, str]) -> None:
    """The engine's own device-mapper nodes (isv-s-<disk>-N on the source, isv-t-<disk>-N on a target) are all gone --
    only those of this test's loops: the Testrunner runs other suites on the same machine."""
    names = "|".join(re.escape(d.rsplit("/", 1)[-1]) for d in devs.values())
    left = [ln for ln in lcfx.root("dmsetup", "ls", timeout=60).stdout.splitlines() if re.match(rf"^isv-[st]-({names})-\d+\b", ln)]
    assert not left, f"device-mapper nodes left behind: {left}"


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _facts(fx: Path, dev: str) -> dict[str, list[str]]:
    """What the VG of `dev` alone holds (localclone-fixture.sh lvm-check), as {what: [values]}."""
    out = lcfx.root("sh", str(lcfx.FIXTURE), "lvm-check", dev, str(fx), timeout=300)
    assert out.returncode == 0 and "activate-failed" not in out.stdout, out.stdout + out.stderr
    facts: dict[str, list[str]] = {}
    for line in out.stdout.splitlines():
        key, _, rest = line.partition(" ")
        facts.setdefault(key, []).append(rest)
    assert "deactivate-failed" not in facts and "root-mount-failed" not in facts, out.stdout
    return facts


def _table(dev: str) -> list[str]:
    """Partition rows of `sgdisk -p`, the independent read of the table."""
    out = lcfx.root("sgdisk", "-p", dev, timeout=60)
    assert out.returncode == 0, out.stderr
    return [re.sub(r"\s+", " ", ln.strip()) for ln in out.stdout.splitlines() if re.match(r"^\s+\d+\s", ln)]


def _run_manifest(fx: Path) -> dict:
    return json.loads((fx / "run" / "lc" / "run" / "manifest.json").read_text(encoding="utf-8"))


def _streamed(fx: Path) -> dict[int, int]:
    """Bytes the source stream counted, per partition (fanout -P: one file per index, only ever grown; a lane per target
    has its own directory under the run's, so the biggest of them)."""
    sizes: dict[int, int] = {}
    for f in (fx / "run" / "lc" / "run").rglob("bytes.*"):
        nums = re.findall(r"\d+", f.read_text())
        sizes[int(f.suffix[1:])] = max(sizes.get(int(f.suffix[1:]), 0), int(nums[-1]) if nums else 0)
    return sizes


def test_the_volumes_are_copied_by_their_used_blocks_and_the_targets_vg_is_the_sources(tmp_path, fanout_bin):
    fx = tmp_path / "fx"
    with lcfx.fixture_dir(fx, "setup-lvm") as fx:
        devs = dict(line.split() for line in (fx / "devs").read_text().splitlines())
        src_facts = _facts(fx, devs["src"])
        assert src_facts["lvs"] == ["data,root,swap,"] and src_facts["swapuuid"] == ["11111111-2222-3333-4444-555555555555"]
        src_before = _sha(fx / "src.img")
        src_table = _table(devs["src"])

        out = tle._engine(tmp_path, fx, fanout_bin, "same big", 0, env=(MKSWAP,))

        assert out["phase"].strip() == "done" and out["restore"].strip() == "", out["raw"][-3000:]
        assert _sha(fx / "src.img") == src_before, "the source was written"
        _no_nodes_left(devs)
        for name in ("same", "big"):
            t = out["target"][name]
            assert t["state"] == "done", (name, t, out["raw"][-2500:])
            # the orange line of a done target (lc_raw_note) names the one volume copied raw, by name -- and nothing else
            assert "כרך lcvg5192/data" in t["error"] and "מחיצה" not in t["error"] and "LVM:" not in t["error"], (name, t["error"])
            assert {"1", "2", "3", "129", "130", "131"} <= set(t["ok"]), (name, t["ok"])   # the partitions, then the volumes

        m = _run_manifest(fx)
        pv = next(p for p in m["partitions"] if p["index"] == 3)
        vols = {v["lv"]: v for v in m["lvm"]["volumes"]}
        assert "copy" not in pv and pv["head_bytes"] > 0, pv                                  # smart: the head, not all of the PV
        assert vols["root"]["fs"] == "ext4" and "copy" not in vols["root"]
        assert vols["swap"]["fs"] == "swap" and vols["data"]["copy"] == "raw" and vols["data"]["raw_why"]
        streamed = _streamed(fx)
        assert streamed[3] < 4 * pv["head_bytes"] < pv["size_bytes"] // 20, (streamed, pv["head_bytes"])
        assert sum(streamed.values()) < pv["size_bytes"] // 3, f"{streamed}: that is not the used blocks, it is dd"   # PV 500MB+, used ~70MB
        assert streamed[vols["root"]["index"]] < vols["root"]["size_bytes"] // 2            # root: a 300MB volume, a few MB of ext4
        assert vols["swap"]["index"] not in streamed or streamed[vols["swap"]["index"]] == 0   # a swap is recreated, never read

        # the number before the start (lc_copy_size, the screen's "copies N GB") is the same used blocks, not the PV's size
        said = re.findall(r"copies (\d+) bytes \(partclone's used blocks", out["raw"])
        assert said and int(said[-1]) < pv["size_bytes"] // 3, (said, pv["size_bytes"])
        # the read-back went through the volumes' own nodes on the source and on each target (a swap is not read)
        read = {t.parent.name: {int(ln.split()[0]) for ln in t.read_text().splitlines() if ln.strip()}
                for t in (fx / "run" / "readback").glob("*/got")}
        assert len(read) >= 3, (read, out["raw"][-2500:])                                       # the source and both targets
        want = {1, 2, 3, vols["root"]["index"], vols["data"]["index"]}
        assert all(want <= rows and vols["swap"]["index"] not in rows for rows in read.values()), (want, read)

        same = _facts(fx, devs["same"])
        assert _table(devs["same"]) == src_table                                              # the partition table, row for row
        for key in ("vguuid", "lvs", "rootsectors", "datasha", "swapuuid", "root"):
            assert same[key] == src_facts[key], (key, same[key], src_facts[key])

        big = _facts(fx, devs["big"])
        for key in ("vguuid", "lvs", "datasha", "swapuuid", "root"):                          # the VG, the data and the swap, as they were
            assert big[key] == src_facts[key], (key, big[key], src_facts[key])
        why = "\n".join([str(big["rootsectors"]), "table=" + out["target"]["big"]["table"],
                         *[ln for ln in out["raw"].splitlines() if re.search("grow|expand|lvm|LVM|WARNING", ln)][-25:]])
        assert int(big["rootsectors"][0]) > int(src_facts["rootsectors"][0]) + 2 * 1024 * 1000, why   # root grew with the PV
        assert int(big["rootblocks"][0]) > int(src_facts["rootblocks"][0]), "the filesystem did not follow its volume"


@pytest.mark.parametrize("env,setup", [(("LC_LVM=raw",), ()), ((), ("snap",))], ids=["manual-floor", "gate-refuses-snapshot"])
def test_what_is_not_read_smart_is_the_pv_raw_and_named(tmp_path, fanout_bin, env, setup):
    fx = tmp_path / "fx"
    with lcfx.fixture_dir(fx, "setup-lvm", *setup) as fx:
        devs = dict(line.split() for line in (fx / "devs").read_text().splitlines())
        out = tle._engine(tmp_path, fx, fanout_bin, "same", 0, env=(*env, MKSWAP))

        t = out["target"]["same"]
        assert out["phase"].strip() == "done" and t["state"] == "done", (t, out["raw"][-3000:])
        assert {"1", "2", "3"} <= set(t["ok"]) and not any(int(i) > 128 for i in t["ok"]), t["ok"]   # no volume rows: it is one partition
        m = _run_manifest(fx)
        pv = next(p for p in m["partitions"] if p["index"] == 3)
        assert pv["copy"] == "raw" and pv["raw_why"].startswith("LVM:") and "lvm" not in m, pv
        assert "מחיצה 3" in t["error"] and "LVM:" in t["error"], t["error"]                  # the orange line says why, in the gate's words
        same = lcfx.root("cmp", f"{devs['src']}p3", f"{devs['same']}p3", timeout=120)
        assert same.returncode == 0, "raw is dd: the PV partition is the source's, byte for byte: " + same.stdout + same.stderr
        _no_nodes_left(devs)
