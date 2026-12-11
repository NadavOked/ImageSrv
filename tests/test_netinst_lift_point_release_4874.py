"""#4874: a netinst package whose fix is in `trixie` (a point release), not in trixie-security, is lifted.

The v0.105.1 grype report had seven Debian-package rows with a fix: `sudo 1.9.16p2-3+deb13u2`
(fixed in +deb13u5), `intel-microcode 3.20251111.1~deb13u1` (fixed in 3.20260925.1~deb13u1) and
`locales` / `libc-l10n` +deb13u4. The pool was built with --netinst, but `netinst-lift.py` lifted
only a candidate that comes from a *-security suite, and on the build host (testrunner 1, 10/12)
the candidates of sudo and intel-microcode are in `trixie` only.

The policy texts are the real shape of `apt-cache policy` on that host (10/12/2026), trimmed.
Negative control: see the PR body -- every production file reverted.
"""

from __future__ import annotations

import gzip
import subprocess
import sys
from pathlib import Path

from test_iso_netinst_security_lift_3217 import LIFT, _policy_file
from test_iso_pool_consistency_2520 import DUMPAVAIL, _downloaded, _run_make_pool, needs_bash

NETINST = """\
Package: sudo
Version: 1.9.16p2-3+deb13u2

Package: intel-microcode
Version: 3.20251111.1~deb13u1

Package: hello
Version: 2.10-3

Package: only-backports
Version: 1.0-1
"""

POLICY_SUDO = """\
sudo:
  Installed: (none)
  Candidate: 1.9.16p2-3+deb13u5
  Version table:
     1.9.16p2-3+deb13u5 500
        500 mirror+file:/etc/apt/mirrors/debian.list trixie/main amd64 Packages
"""
# the security suite holds an OLDER intel-microcode than the netinst; the point release has the new one
POLICY_MICROCODE = """\
intel-microcode:
  Installed: (none)
  Candidate: 3.20260925.1~deb13u1
  Version table:
     3.20260925.1~deb13u1 500
        500 mirror+file:/etc/apt/mirrors/debian.list trixie/non-free-firmware amd64 Packages
     3.20250812.1~deb13u1 500
        500 mirror+file:/etc/apt/mirrors/debian-security.list trixie-security/non-free-firmware amd64 Packages
"""
POLICY_HELLO = """\
hello:
  Installed: (none)
  Candidate: 2.10-3
  Version table:
     2.10-3 500
        500 mirror+file:/etc/apt/mirrors/debian.list trixie/main amd64 Packages
"""
POLICY_BACKPORTS = """\
only-backports:
  Installed: (none)
  Candidate: 2.0-1~bpo13+1
  Version table:
     2.0-1~bpo13+1 100
        100 mirror+file:/etc/apt/mirrors/debian.list trixie-backports/main amd64 Packages
"""
POLICY = POLICY_SUDO + POLICY_MICROCODE + POLICY_HELLO + POLICY_BACKPORTS


def _lift(tmp_path: Path, policy: str = POLICY, index: str = NETINST):
    path = tmp_path / "Packages.gz"
    path.write_bytes(gzip.compress(index.encode()))
    return subprocess.run([sys.executable, "-I", str(LIFT), "lift", str(path)], input=policy,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_a_fix_that_is_in_trixie_only_is_lifted(tmp_path):
    proc = _lift(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["intel-microcode=3.20260925.1~deb13u1", "sudo=1.9.16p2-3+deb13u5"], proc.stdout


def test_a_package_with_nothing_newer_is_not_lifted(tmp_path):
    proc = _lift(tmp_path)
    assert "hello" not in proc.stdout


def test_a_candidate_only_a_backports_suite_carries_is_not_lifted(tmp_path):
    """NotAutomatic: never a stable update. The one lifted package above proves the rest still works."""
    proc = _lift(tmp_path)
    assert "only-backports" not in proc.stdout and "sudo=" in proc.stdout


@needs_bash
def test_make_pool_downloads_the_point_release_fix_into_the_pool(tmp_path):
    proc = _run_make_pool(tmp_path, DUMPAVAIL, netinst=NETINST, env_extra=_policy_file(tmp_path, POLICY))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = _downloaded(tmp_path)
    assert {"sudo=1.9.16p2-3+deb13u5", "intel-microcode=3.20260925.1~deb13u1"} <= got, got
    assert not {"hello", "only-backports"} & {g.split("=")[0] for g in got}
    assert any(p.name.startswith("sudo_1.9.16p2-3+deb13u5_") for p in (tmp_path / "out" / "pool").rglob("*.deb"))
