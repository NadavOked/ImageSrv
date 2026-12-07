"""#2558: the agents check against a REAL NTFS volume, with the real `ntfsls` -- and the partition is the same byte for byte after.

`test_capture_agents_2558.py` holds the mechanism with a stub `ntfsls`. A stub cannot answer the two questions the Issue's
"done" asks (its last line: "no write to the source -- control: hash of the partition before and after"):

* does the real `ntfsls -f -p <path>` find a directory on a real volume, and say "no" for a missing one (the stub only
  pretends that exit code); and
* does reading the volume leave it untouched.

The volume is built here with `mkntfs`, and the directories are made through an `ntfs-3g` mount (FUSE), unmounted before the scan.
No Windows image is involved: the list of agents is still the initial one (needs the college's build machine), this is the mechanism.

**Negative control:** see the PR body -- `security_agents_scan` without its control probe reports "clean" for a volume that holds no
Windows at all, and a scan that writes a byte changes the hash.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from native import DECLARED_PREFIX

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "agent/lib/capture/secagents.sh"
SH = shutil.which("sh")
_PATH = os.environ.get("PATH", "") + os.pathsep + "/usr/sbin" + os.pathsep + "/sbin"
MKNTFS, NTFS3G, NTFSLS = (shutil.which(t, path=_PATH) for t in ("mkntfs", "ntfs-3g", "ntfsls"))
UMOUNT = shutil.which("fusermount", path=_PATH) or shutil.which("fusermount3", path=_PATH)

pytestmark = pytest.mark.skipif(
    not (SH and MKNTFS and NTFS3G and NTFSLS and UMOUNT and os.path.exists("/dev/fuse")),
    reason="needs sh, mkntfs, ntfs-3g, ntfsls, fusermount and /dev/fuse (the Windows dev box has none; the test box does)")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _volume(tmp_path: Path, name: str, dirs: list[str]) -> Path:
    """A 16 MiB NTFS volume holding exactly `dirs`. Built through a FUSE mount, unmounted (cleanly) before it is returned."""
    img, mnt = tmp_path / f"{name}.img", tmp_path / f"{name}-mnt"
    mnt.mkdir()
    with open(img, "wb") as f:
        f.truncate(16 * 1024 * 1024)
    subprocess.run([MKNTFS, "-F", "-Q", "-q", str(img)], check=True, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    mounted = subprocess.run([NTFS3G, str(img), str(mnt)], capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    if mounted.returncode != 0:
        # The mount is only the way this test BUILDS its fixture; nothing under test has run yet. A host where an unprivileged FUSE mount is
        # refused (the GitHub runner: ntfs-3g exits 21) cannot build it, so the test says so by name (counted, printed, and not a failure
        # for the gate) instead of failing -- and mkntfs above and everything after the mount still fail for real.
        pytest.skip(f"{DECLARED_PREFIX}: ntfs-3g cannot mount a volume here (rc={mounted.returncode}, "
                    f"{mounted.stderr.decode('utf-8', 'replace').strip()[-300:]!r}); this test needs an unprivileged FUSE mount (the lab box has one)")
    try:
        for d in dirs:
            (mnt / d.lstrip("/")).mkdir(parents=True)
    finally:
        subprocess.run([UMOUNT, "-u", str(mnt)], check=True, capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    return img


def _scan(img: Path) -> tuple[int, str]:
    done = subprocess.run([SH, "-c", f'. "{SCRIPT.as_posix()}"; security_agents_scan "$1"; echo "rc=$?" >&2', "sh", str(img)],
                          env={**os.environ, "PATH": _PATH}, capture_output=True, text=True, encoding="utf-8", timeout=60,
                          stdin=subprocess.DEVNULL)
    rc = int(done.stderr.strip().rsplit("rc=", 1)[1].split()[0])
    return rc, done.stdout.strip()


def test_the_real_ntfsls_finds_the_agents_that_are_there_and_the_volume_is_untouched(tmp_path):
    img = _volume(tmp_path, "agents", ["/Windows/System32", "/Program Files/Sophos",
                                        "/ProgramData/HP/HP Touchpoint Analytics Client"])
    before = _sha(img)
    rc, out = _scan(img)
    assert rc == 0, out
    assert out.splitlines() == ["Sophos (/Program Files/Sophos)",              # the order of the list in secagents.sh
                                "HP Touchpoint Analytics (/ProgramData/HP/HP Touchpoint Analytics Client)"], out
    assert _sha(img) == before, "the scan changed the partition"


def test_a_real_windows_volume_without_agents_is_clean_and_untouched(tmp_path):
    img = _volume(tmp_path, "clean", ["/Windows/System32", "/Program Files/Common Files"])
    before = _sha(img)
    assert _scan(img) == (0, "")
    assert _sha(img) == before


def test_a_real_volume_that_holds_no_windows_is_not_checked_not_clean(tmp_path):
    """The control probe: `ntfsls` exits 1 for a missing path and for an unreadable volume alike, so "no agent" is only
    believable when `/Windows` itself lists. A volume without it must be rc 2 -- even when an agent folder is there."""
    img = _volume(tmp_path, "nowin", ["/Program Files/Sophos"])
    before = _sha(img)
    rc, out = _scan(img)
    assert rc == 2 and "Windows" in out, (rc, out)
    assert _sha(img) == before
