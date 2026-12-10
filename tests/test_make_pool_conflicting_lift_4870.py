"""#4870: make-pool.sh --netinst downloads each package that is in skew by itself.

The v0.105.1 ISO build (07/12) stopped in make-pool.sh: trixie carried grub-common 2.12-9+deb13u4,
the 13.7.0 netinst carried grub-efi / grub-pc at +deb13u2 pinned to it (`grub-common (= ...u2)`), so
check-pool.py named six netinst packages as the skew -- among them grub-pc, grub-efi-amd64 and
grub-efi-ia32, which `Conflicts:` each other. The round loop gave all six to ONE `apt-get install`,
and apt answered "Unable to correct problems". Nothing is installed here, only downloaded, so each
package gets its own call.

The fake apt-get (test_iso_pool_consistency_2520.FAKES) refuses an install that names two of the
packages in FAKE_APT_CONFLICT, which is the shape of that answer. Negative control: see the PR body.
"""

from __future__ import annotations

from test_iso_pool_consistency_2520 import (
    DUMPAVAIL, _downloaded, _run_make_pool, needs_bash,
)

# grub-common is in the base (important), so the download carries a new one; the netinst's grub-* pin the old.
DUMPAVAIL_GRUB = DUMPAVAIL + "\nPackage: grub-common\nPriority: important\n"
NETINST_GRUB = """\
Package: grub-common
Version: 0.9

Package: grub-pc
Version: 0.9
Depends: grub-common (= 0.9)
Conflicts: grub-efi-amd64, grub-efi-ia32

Package: grub-efi-amd64
Version: 0.9
Depends: grub-common (= 0.9)
Conflicts: grub-pc, grub-efi-ia32

Package: grub-efi-ia32
Version: 0.9
Depends: grub-common (= 0.9)
Conflicts: grub-pc, grub-efi-amd64

Package: hello
Version: 0.9
"""
CONFLICT = {"FAKE_APT_CONFLICT": "grub-pc grub-efi-amd64 grub-efi-ia32"}


@needs_bash
def test_the_grub_installers_in_skew_are_each_downloaded_in_their_own_call(tmp_path):
    proc = _run_make_pool(tmp_path, DUMPAVAIL_GRUB, netinst=NETINST_GRUB, env_extra=CONFLICT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = _downloaded(tmp_path)
    assert {"grub-pc", "grub-efi-amd64", "grub-efi-ia32"} <= got, f"a conflicting netinst package was not lifted: {got}"
    assert "hello" not in got, "a netinst package that pins nothing we lifted stays the netinst's"
    for name in ("grub-pc", "grub-efi-amd64", "grub-efi-ia32"):
        assert any(p.name.startswith(f"{name}_") for p in (tmp_path / "out" / "pool").rglob("*.deb")), name
    assert "consistent" in proc.stdout, proc.stdout


@needs_bash
def test_no_install_call_names_two_conflicting_packages(tmp_path):
    proc = _run_make_pool(tmp_path, DUMPAVAIL_GRUB, netinst=NETINST_GRUB, env_extra=CONFLICT)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    calls = (tmp_path / "log.download").read_text(encoding="utf-8").split("--- call")[1:]
    lifted = [c.split() for c in calls if {"grub-pc", "grub-efi-amd64", "grub-efi-ia32"} & set(c.split())]
    assert len(lifted) == 3 and all(len(c) == 1 for c in lifted), f"one package per call expected: {lifted}"


@needs_bash
def test_a_package_apt_cannot_download_still_stops_the_build(tmp_path):
    """Principle 5: splitting the call must not turn one failed download into a skipped one."""
    proc = _run_make_pool(tmp_path, DUMPAVAIL_GRUB, netinst=NETINST_GRUB,
                          env_extra={**CONFLICT, "FAKE_APT_FAIL_ON": "grub-efi-ia32"})
    assert proc.returncode != 0 and "grub-efi-ia32" in proc.stderr and "נכשל" in proc.stderr, proc.stdout + proc.stderr
    assert not (tmp_path / "out" / "pool" / "main").exists(), "nothing is sorted into the pool after a failed download"
