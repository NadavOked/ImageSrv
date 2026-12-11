"""#3627 -- the LVM code of the agent against REAL LVM, on loop devices (root, lvm2, sgdisk, losetup).

Not a stub: a VG with a root and a two-segment swap is built on a loop disk, the root LV is filled with random bytes;
`lvm_capture_prepare` builds the read-only dm nodes the capture streams from; the streams go to a second, bigger loop
disk through `lvm_restore_prepare`'s nodes; and then the stock LVM tools activate the restored copy and the root LV is
compared byte for byte with the source. The script (`lvm3627_real.sh`) prints one `OK <name>` per proof. Without root,
or without the tools, the test is skipped BY NAME -- this is the one test of the change that touches the kernel, and a
skip is "not checked", not "checked".

Breaks when: a node is built over the wrong sectors (the bytes differ), a node survives its release, a restore over a PV
that is too small builds anything, or the capture nodes are writable (the source disk must never be written).
"""

from __future__ import annotations

import os
import shutil
import subprocess

import lcfx
from native import requires_native
from test_agent import AGENT, BASH, REPO, posix
from test_local_clone_engine import _sudo_ok

TOOLS = ("sgdisk", "losetup", "dmsetup", "pvcreate", "vgcreate", "lvcreate", "mkswap", "blkid", "jq", "partx")
SBIN = ("/usr/sbin", "/sbin")
WANT = ["reason-is-empty", "layout-kept", "prepare-rc0", "two-volume-rows", "swap-has-two-segments",
        "root-node-reads-the-lv", "swap-node-is-swap", "head-node-is-pe-start", "source-nodes-read-only", "json-rc0",
        "section-has-both-volumes", "release-rc0", "no-node-left-after-capture", "view-rc0", "view-took-the-rows-out",
        "restore-prepare-rc0", "restore-nodes-rw", "restore-release-rc0", "no-node-left-after-restore",
        "too-small-pv-refused", "too-small-leaves-no-node", "root-bytes-equal-source", "swap-uuid-kept",
        "grow-prepare-rc0", "grow-rc0", "root-node-is-longer", "grow-asked-for-the-filesystem-of-the-root-node",
        "grow-kept-the-root-bytes", "grow-rebuilt-every-node", "grow-release-rc0", "no-node-left-after-grow",
        "stock-lvm-sees-the-bigger-root"]   # #5127: the last nine -- pvresize + lvextend + the nodes, on real LVM


def _is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _tool(name: str) -> str | None:
    return shutil.which(name) or shutil.which(name, path=":".join(SBIN))


# Root, or `sudo -n` (the public runner is not root but has sudo, as the local-clone tests use it): without either the
# test is "not checked" -- and under IMAGESRV_REQUIRE_NATIVE=1 that is a named failure, not a skip.
pytestmark = requires_native(("bash", BASH), ("root or sudo -n", _is_root() or _sudo_ok()),
                             *[(t, _tool(t)) for t in TOOLS], posix=True)


def test_capture_and_restore_through_real_lvm(tmp_path):
    argv = [BASH, str(REPO / "tests" / "lvm3627_real.sh"), posix(tmp_path), posix(AGENT / "lib")]
    env = {**os.environ, "PATH": os.environ.get("PATH", "") + ":/usr/sbin:/sbin"}
    try:
        if _is_root():
            done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
                                  timeout=600, env=env, check=False)
        else:       # root's children are killed by PID on a timeout; what root wrote under tmp_path is root's to remove
            done = lcfx.root(*argv, timeout=600)
    finally:
        if not _is_root():
            lcfx.root("rm", "-rf", "--", posix(tmp_path), timeout=120)
    lines = done.stdout.splitlines()
    failed = [line for line in lines if line.startswith("FAIL ")]
    got = {line[3:].strip() for line in lines if line.startswith("OK ")}
    assert not failed, f"{failed}\n{done.stderr[-2000:]}"
    assert set(WANT) <= got, f"proofs that never ran: {sorted(set(WANT) - got)}\n{done.stdout[-1500:]}\n{done.stderr[-1500:]}"
    assert done.returncode == 0, done.stderr[-1500:]
