"""#4872: make-pool.sh --netinst downloads each netinst package that has a security update by itself.

Same pattern as #4870 (the round loop), in the block before it: `SECLIFT` is the list of
`name=version` that `netinst-lift.py` gives for the netinst packages trixie-security has replaced
(#3217), and it went to ONE `apt-get --download-only ... install`. Two of them that `Conflicts:` each
other (grub-pc / grub-efi-amd64 / grub-efi-ia32, all on the netinst) make apt answer "Unable to
correct problems" and the build stops. Nothing is installed here, only downloaded, so each spec gets
its own call -- and its own `|| die`.

The fake apt-get (test_iso_pool_consistency_2520.FAKES) refuses an install that names two of the
packages in FAKE_APT_CONFLICT (a `name=version` spec counts as its name). Negative control: see the PR body.
"""

from __future__ import annotations

from test_iso_netinst_security_lift_3217 import _policy_file
from test_iso_pool_consistency_2520 import DUMPAVAIL, _downloaded, _run_make_pool, needs_bash

GRUBS = ("grub-pc", "grub-efi-amd64", "grub-efi-ia32")
NETINST = "".join(f"Package: {n}\nVersion: 0.9\n\n" for n in (*GRUBS, "hello"))
#: the real shape of `apt-cache policy` for a netinst package whose candidate is in trixie-security
POLICY = "".join(
    f"{n}:\n  Installed: (none)\n  Candidate: 1.0\n  Version table:\n"
    f"     1.0 500\n        500 mirror+file:/etc/apt/mirrors/debian-security.list trixie-security/main amd64 Packages\n"
    f"     0.9 500\n        500 mirror+file:/etc/apt/mirrors/debian.list trixie/main amd64 Packages\n"
    for n in GRUBS) + (
    "hello:\n  Installed: (none)\n  Candidate: 0.9\n  Version table:\n"
    "     0.9 500\n        500 mirror+file:/etc/apt/mirrors/debian.list trixie/main amd64 Packages\n")
CONFLICT = {"FAKE_APT_CONFLICT": " ".join(GRUBS)}


def _env(tmp_path, **more):
    return {**_policy_file(tmp_path, POLICY), **CONFLICT, **more}


@needs_bash
def test_conflicting_netinst_packages_with_a_security_update_are_each_downloaded(tmp_path):
    proc = _run_make_pool(tmp_path, DUMPAVAIL, netinst=NETINST, env_extra=_env(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = _downloaded(tmp_path)
    assert {f"{n}=1.0" for n in GRUBS} <= got, f"a conflicting netinst package was not lifted: {got}"
    assert "hello" not in {g.split("=")[0] for g in got}, "a netinst package without a security update stays the netinst's"
    for name in GRUBS:
        assert any(p.name.startswith(f"{name}_1.0_") for p in (tmp_path / "out" / "pool").rglob("*.deb")), name


@needs_bash
def test_no_install_call_names_two_conflicting_security_updates(tmp_path):
    proc = _run_make_pool(tmp_path, DUMPAVAIL, netinst=NETINST, env_extra=_env(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    calls = (tmp_path / "log.download").read_text(encoding="utf-8").split("--- call")[1:]
    lifted = [c.split() for c in calls if any(spec.split("=")[0] in GRUBS for spec in c.split())]
    assert len(lifted) == 3 and all(len(c) == 1 for c in lifted), f"one spec per call expected: {lifted}"


@needs_bash
def test_a_security_update_apt_cannot_download_still_stops_the_build(tmp_path):
    """Principle 5: splitting the call must not turn one failed download into a skipped one."""
    proc = _run_make_pool(tmp_path, DUMPAVAIL, netinst=NETINST, env_extra=_env(tmp_path, FAKE_APT_FAIL_ON="grub-efi-ia32=1.0"))
    assert proc.returncode != 0 and "grub-efi-ia32=1.0" in proc.stderr and "נכשל" in proc.stderr, proc.stdout + proc.stderr
    assert not (tmp_path / "out" / "pool" / "main").exists(), "nothing is sorted into the pool after a failed download"


@needs_bash
def test_a_download_that_ends_without_the_deb_still_stops_the_build(tmp_path):
    """Guard (passes in both states): the positive evidence after the downloads stays."""
    proc = _run_make_pool(tmp_path, DUMPAVAIL, netinst=NETINST, env_extra=_env(tmp_path, FAKE_APT_NO_DEB="grub-pc"))
    assert proc.returncode != 0 and "grub-pc 1.0" in proc.stderr, proc.stdout + proc.stderr
