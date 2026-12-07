"""#2232 -- a server installed from the ISO, with no network, holds the memory test's files where the server serves them,
at the end of the install (not at the first upgrade from a Release).

The ISO carries Debian's `memtest86+` (tools/iso/packages.txt), the installer puts `/boot/memtest86+x64.{efi,bin}` on the target,
and firstboot.sh copies them through tools/memtest-install.sh. What is proven here, by running the code:

* the script puts `memtest.efi`, `memtest.bin` and `memtest.sha256` in the boot dir, and `server.agent.memtest.unavailable` -- the
  check the server itself makes before it points a machine at them -- accepts the result (None);
* "no package" (exit 3) and "a file missing or empty" (exit 1) change nothing: the files already in the boot dir stay;
* firstboot's own block (cut out of the real file, not a copy) installs on the target's `/boot` and does not fail the install
  when there is no package: the log says so by name.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from native import requires_native
from server.agent import memtest
from test_installer_1131 import BASH, REPO, run_bash

pytestmark = requires_native(("bash", BASH), why="memtest-install.sh and firstboot.sh are bash")

INSTALL = REPO / "tools" / "memtest-install.sh"
FIRSTBOOT = REPO / "tools" / "iso" / "firstboot.sh"
EFI, BIN = b"efi bytes of memtest86+", b"bin bytes of memtest86+"


def posix(path: Path) -> str:
    return path.resolve().as_posix()


@pytest.fixture()
def bindir(tmp_path: Path) -> Path:
    d = tmp_path / "bin"
    d.mkdir()
    return d


def _boot(root: Path, *, efi: bytes | None = EFI, bin_: bytes | None = BIN) -> Path:
    """The target's /boot as the Debian package leaves it."""
    root.mkdir(parents=True, exist_ok=True)
    if efi is not None:
        (root / "memtest86+x64.efi").write_bytes(efi)
    if bin_ is not None:
        (root / "memtest86+x64.bin").write_bytes(bin_)
    return root


def _install(tmp_path: Path, bindir: Path, src: Path, dst: Path):
    return run_bash(f'bash "{posix(INSTALL)}" "{posix(src)}" "{posix(dst)}"', tmp_path, bindir, env={})


def _working_boot_dir(root: Path) -> dict[str, bytes]:
    root.mkdir(parents=True, exist_ok=True)
    files = {"memtest.efi": b"working efi", "memtest.bin": b"working bin", "memtest.sha256": b"working sums\n"}
    for name, data in files.items():
        (root / name).write_bytes(data)
    return files


def test_install_puts_the_three_files_where_the_server_checks_them(tmp_path: Path, bindir: Path):
    dst = tmp_path / "srv-boot"
    proc = _install(tmp_path, bindir, _boot(tmp_path / "boot"), dst)
    assert proc.returncode == 0, proc.stderr
    assert (dst / "memtest.efi").read_bytes() == EFI and (dst / "memtest.bin").read_bytes() == BIN
    assert (dst / "memtest.sha256").read_text(encoding="ascii") == (
        f"{hashlib.sha256(EFI).hexdigest()}  memtest.efi\n{hashlib.sha256(BIN).hexdigest()}  memtest.bin\n")
    assert not list(dst.glob("*.new"))
    # the server's own gate, not the script's: None = both files there and matching memtest.sha256
    assert memtest.unavailable(dst) is None


def test_install_overwrites_old_files_with_the_new_ones_and_matching_sums(tmp_path: Path, bindir: Path):
    dst = tmp_path / "srv-boot"
    _working_boot_dir(dst)
    proc = _install(tmp_path, bindir, _boot(tmp_path / "boot"), dst)
    assert proc.returncode == 0, proc.stderr
    assert (dst / "memtest.efi").read_bytes() == EFI and memtest.unavailable(dst) is None


def test_no_package_is_exit_3_and_changes_nothing(tmp_path: Path, bindir: Path):
    dst = tmp_path / "srv-boot"
    files = _working_boot_dir(dst)
    (tmp_path / "boot").mkdir()
    proc = _install(tmp_path, bindir, tmp_path / "boot", dst)
    assert proc.returncode == 3 and "no memtest86+ to install" in proc.stderr
    assert _install(tmp_path, bindir, tmp_path / "missing", dst).returncode == 3
    assert {n: (dst / n).read_bytes() for n in files} == files and not list(dst.glob("*.new"))


@pytest.mark.parametrize("efi,bin_", [(None, BIN), (EFI, None), (b"", BIN), (EFI, b"")], ids=["no-efi", "no-bin", "empty-efi", "empty-bin"])
def test_half_a_package_is_refused_and_keeps_the_working_files(tmp_path: Path, bindir: Path, efi, bin_):
    dst = tmp_path / "srv-boot"
    files = _working_boot_dir(dst)
    proc = _install(tmp_path, bindir, _boot(tmp_path / "boot", efi=efi, bin_=bin_), dst)
    assert proc.returncode == 1 and "nothing installed" in proc.stderr
    assert {n: (dst / n).read_bytes() for n in files} == files and not list(dst.glob("*.new"))


def _firstboot_block() -> str:
    """The memtest block of the real firstboot.sh: from `memtest_rc=0` to the `esac` that ends its case."""
    text = FIRSTBOOT.read_text(encoding="utf-8")
    match = re.search(r"^memtest_rc=0\n.*?^esac\n", text, re.M | re.S)
    assert match, "firstboot.sh has no memtest block (memtest_rc=0 ... esac)"
    return match.group(0)


def _run_firstboot_block(tmp_path: Path, bindir: Path, kernel_dir: Path, http_root: Path):
    script = (f'set -euo pipefail\nlog() {{ printf "LOG: %s\\n" "$*"; }}\nSRC="{posix(REPO)}"\nHTTP_ROOT="{posix(http_root)}"\n'
              + _firstboot_block() + 'echo "FIRSTBOOT-CONTINUES"\n')
    return run_bash(script, tmp_path, bindir, env={"IMAGESRV_KERNEL_DIR": posix(kernel_dir)})


def test_firstboot_installs_the_memtest_files_of_the_target_into_the_boot_dir(tmp_path: Path, bindir: Path):
    http_root = tmp_path / "srv-boot"
    proc = _run_firstboot_block(tmp_path, bindir, _boot(tmp_path / "boot"), http_root)
    assert proc.returncode == 0, proc.stderr
    assert "LOG: memtest86+ for the memory test installed" in proc.stdout and "FIRSTBOOT-CONTINUES" in proc.stdout
    assert memtest.unavailable(http_root) is None


def test_firstboot_without_the_package_says_so_and_goes_on(tmp_path: Path, bindir: Path):
    (tmp_path / "boot").mkdir()
    proc = _run_firstboot_block(tmp_path, bindir, tmp_path / "boot", tmp_path / "srv-boot")
    assert proc.returncode == 0, proc.stderr
    assert "LOG: memtest86+ for the memory test: not installed on this server" in proc.stdout and "FIRSTBOOT-CONTINUES" in proc.stdout
    assert memtest.unavailable(tmp_path / "srv-boot") is not None


def test_firstboot_with_half_a_package_warns_and_goes_on(tmp_path: Path, bindir: Path):
    boot = _boot(tmp_path / "boot", bin_=b"")
    proc = _run_firstboot_block(tmp_path, bindir, boot, tmp_path / "srv-boot")
    assert proc.returncode == 0, proc.stderr
    assert "LOG: WARNING: memtest86+ for the memory test was NOT installed" in proc.stdout and "FIRSTBOOT-CONTINUES" in proc.stdout
