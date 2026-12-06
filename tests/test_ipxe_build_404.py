"""#404 -- the iPXE the one-time ISO boot loads (ipxe.efi, ipxe.lkrn): ONE generic binary, built once in the
release chain, only copied by the server.

The real build runs in bash with stub `git`, `make` and `xz` (the real one is ~1.5 minutes and needs the
network; it was run on the test runner, see the PR). What the stubs prove is the contract:

* the script embedded in both binaries is the one `boot.iso_serve.embed_script()` renders, not a copy,
  and it holds NO server address: it finds the server from the DHCP (next-server, option 66);
* the iPXE source is the ONE pinned commit: any other HEAD is refused before a single `make`;
* nothing is skipped (principle 5): a failed `make`, a `make` that returns 0 without the file, and a
  binary that does not carry our script each fail by name, and the files already in the out-dir stay
  exactly as they were;
* `ipxe-install.sh` (what firstboot and server-upgrade run) installs only files that match their
  checksums, both or neither, and says "nothing to install" for an ISO that does not carry them;
* the server scripts never build: only `build-iso.sh` does.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from boot import iso_serve
from boot.iso_serve import embed_script
from native import requires_native
from server.core import ports
from test_installer_1131 import BASH, REPO, calls, fake_tool, posix, run_bash

pytestmark = requires_native(("bash", BASH), why="ipxe-build.sh is bash")


@pytest.fixture()
def bindir(tmp_path: Path) -> Path:
    d = tmp_path / "bin"
    d.mkdir()
    return d


TOOL = REPO / "tools" / "ipxe-build.sh"
INSTALL = REPO / "tools" / "ipxe-install.sh"
PINNED = re.search(r'^IPXE_COMMIT="([0-9a-f]{40})"$', TOOL.read_text(encoding="utf-8"), re.M).group(1)

#: `git` that only answers what the script asks: the commit of the "checkout" is $FAKE_HEAD.
GIT = r"""
args=("$@"); [ "${args[0]}" = "-C" ] && args=("${args[@]:2}")
case "${args[0]}" in
  init) mkdir -p "${args[@]: -1}" ;;
  rev-parse) echo "$FAKE_HEAD" ;;
  fetch) [ -z "$FAKE_FETCH_FAIL" ] || { echo "no network" >&2; exit 128; } ;;
  archive) printf 'tar of the pinned source' ;;
esac
exit 0
"""

#: `make` that writes what iPXE would: the embedded script inside the binaries (the .lkrn is compressed
#: in the real build, so only its .tmp image carries the text).
MAKE = r"""
target=""; embed=""
for a in "$@"; do case "$a" in EMBED=*) embed="${a#EMBED=}" ;; bin*) target="$a" ;; esac; done
[ -z "$FAKE_MAKE_FAIL" ] || { echo "make: *** error" >&2; exit 2; }
[ -z "$FAKE_MAKE_NOFILE" ] || exit 0
dir=""; while [ $# -gt 0 ]; do [ "$1" = "-C" ] && dir="$2"; shift; done
mkdir -p "$dir/$(dirname "$target")"
src="$embed"; [ -z "$FAKE_WRONG_EMBED" ] || { src="$dir/wrong"; printf '#!ipxe\nchain http://elsewhere/\n' > "$src"; }
case "$target" in
  *.efi) cp "$src" "$dir/$target" ;;
  *.lkrn) printf 'compressed' > "$dir/$target"; cp "$src" "$dir/$target.tmp" ;;
esac
"""


def _stubs(bindir: Path) -> None:
    fake_tool(bindir, "git", GIT)
    fake_tool(bindir, "make", MAKE)
    fake_tool(bindir, "xz", "cat")


def _run(tmp_path: Path, bindir: Path, *, port: str = "", out: Path | None = None, env: dict | None = None):
    _stubs(bindir)
    out = out if out is not None else tmp_path / "out"
    out.mkdir(exist_ok=True)
    full = {"FAKE_HEAD": PINNED, "FAKE_FETCH_FAIL": "", "FAKE_MAKE_FAIL": "", "FAKE_MAKE_NOFILE": "",
            "FAKE_WRONG_EMBED": "", "PYTHONPATH": posix(REPO), "TMPDIR": posix(tmp_path), **(env or {})}
    flag = f' --boot-port "{port}"' if port else ""
    proc = run_bash(f'bash "{posix(TOOL)}" --out-dir "{posix(out)}"{flag}', tmp_path, bindir, env=full)
    return proc, out


def _seed_old(out: Path) -> dict:
    old = {"ipxe.efi": b"old efi", "ipxe.lkrn": b"old lkrn", "ipxe.sha256": b"old sums\n"}
    for name, data in old.items():
        (out / name).write_bytes(data)
    return old


def _untouched(out: Path, old: dict) -> None:
    assert {p.name: p.read_bytes() for p in out.iterdir()} == old, "the previous files must stay exactly as they were"


# --- the script: generic, no server baked in --------------------------------------------------------


def test_the_embedded_script_holds_no_server_address_and_finds_the_server_from_dhcp():
    text = embed_script()
    assert text.startswith("#!ipxe\ndhcp || goto failed\n")
    assert not re.search(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", text), "an address inside the script is a server baked in"
    for source in ("${proxydhcp/next-server}", "${next-server}", "${66:string}"):
        assert f"isset {source} || goto " in text and f"set bootsrv {source} || goto failed" in text, source
    # Measured on iPXE 2.0.0 (QEMU, 01/12): a script stops silently at the first failing command with no `||`
    # (an `isset` of an empty setting fails), and the machine then goes on to the next boot device.
    for line in text.splitlines():
        if line.startswith(("isset ", "set ", "chain ", "dhcp")):
            assert "||" in line, f"a command that can fail must have a ||: {line}"
    assert "chain http://${bootsrv}:7711/boot/ipxe?mac=${net0/mac} || goto failed" in text
    assert text.rstrip().endswith("reboot") and ":failed" in text, "no server found = a visible failure, then a restart"


def test_the_embedded_port_is_the_products_boot_port_and_can_be_built_for_another():
    assert iso_serve.BOOT_PORT == ports.BOOT, "boot/ cannot import server/: the two numbers must be kept equal here"
    assert ":9000/boot/ipxe?mac=" in embed_script(9000)
    assert ":7711" not in embed_script(9000)


def test_the_script_asks_for_what_the_products_dhcp_actually_sends():
    """Positive evidence from the DHCP renderer: dhcp-boot puts the server in next-server (siaddr) and
    `option:tftp-server` is option 66, which are the two things the script reads."""
    text = (REPO / "server" / "net" / "dhcp.py").read_text(encoding="utf-8")
    assert "option:tftp-server" in text and "dhcp-boot=tag:" in text
    assert "${next-server}" in embed_script() and "${66:string}" in embed_script()


# --- the build -----------------------------------------------------------------------------------


def test_both_binaries_carry_the_script_of_embed_script_and_the_checksums_say_so(tmp_path: Path, bindir: Path):
    proc, out = _run(tmp_path, bindir)
    assert proc.returncode == 0, proc.stderr
    want = embed_script().encode("ascii")
    assert (out / "ipxe.efi").read_bytes() == want
    sums = dict(reversed(line.split()) for line in (out / "ipxe.sha256").read_text(encoding="utf-8").splitlines())
    assert set(sums) == {"ipxe.efi", "ipxe.lkrn"}
    for name, digest in sums.items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    info = (out / "ipxe.build-info").read_text(encoding="utf-8")
    assert f"ipxe_commit={PINNED}" in info and "boot_port=7711" in info and "ipxe_tag=v2.0.0" in info
    assert "boot_base" not in info, "no server address is recorded: there is none"
    assert (out / "ipxe-source.tar.xz").read_bytes() == b"tar of the pinned source"
    assert hashlib.sha256((out / "ipxe-source.tar.xz").read_bytes()).hexdigest() in info
    assert not list(out.glob("*.new")), "a half-installed file is left behind"


def test_a_build_for_another_boot_port_embeds_that_port(tmp_path: Path, bindir: Path):
    proc, out = _run(tmp_path, bindir, port="9000")
    assert proc.returncode == 0, proc.stderr
    assert b":9000/boot/ipxe?mac=" in (out / "ipxe.efi").read_bytes()
    assert "boot_port=9000" in (out / "ipxe.build-info").read_text(encoding="utf-8")


def test_a_boot_port_that_is_not_a_port_is_refused_before_anything_runs(tmp_path: Path, bindir: Path):
    for bad in ("0", "70000", "abc", "7711;ls", "-1"):
        proc, _ = _run(tmp_path, bindir, port=bad)
        assert proc.returncode != 0 and "--boot-port" in proc.stderr, bad
    assert not calls(tmp_path)


def test_the_source_is_fetched_by_the_pinned_commit_never_a_branch(tmp_path: Path, bindir: Path):
    proc, _ = _run(tmp_path, bindir)
    assert proc.returncode == 0, proc.stderr
    fetch = [c for c in calls(tmp_path) if " fetch " in c]
    assert len(fetch) == 1 and fetch[0].endswith(f"https://github.com/ipxe/ipxe.git {PINNED}")
    assert not any("master" in c or "main" in c for c in calls(tmp_path) if c.startswith("git"))


def test_a_source_at_another_commit_is_refused_before_any_build(tmp_path: Path, bindir: Path):
    proc, out = _run(tmp_path, bindir, env={"FAKE_HEAD": "0" * 40})
    assert proc.returncode != 0
    assert "not the pinned" in proc.stderr and PINNED in proc.stderr
    assert not any(c.startswith("make") for c in calls(tmp_path))
    assert not list(out.iterdir())


def test_a_failed_fetch_fails_by_name(tmp_path: Path, bindir: Path):
    proc, out = _run(tmp_path, bindir, env={"FAKE_FETCH_FAIL": "1"})
    assert proc.returncode != 0 and "could not fetch iPXE" in proc.stderr
    assert not any(c.startswith("make") for c in calls(tmp_path))


def test_a_failed_make_fails_and_keeps_the_old_files(tmp_path: Path, bindir: Path):
    (tmp_path / "out").mkdir()
    old = _seed_old(tmp_path / "out")
    proc, out = _run(tmp_path, bindir, env={"FAKE_MAKE_FAIL": "1"})
    assert proc.returncode != 0 and "iPXE build failed" in proc.stderr
    _untouched(out, old)


def test_make_returning_zero_without_the_binary_is_refused(tmp_path: Path, bindir: Path):
    """The negative control of the whole step: no binary, no success -- the exit code of make is not the evidence."""
    (tmp_path / "out").mkdir()
    old = _seed_old(tmp_path / "out")
    proc, out = _run(tmp_path, bindir, env={"FAKE_MAKE_NOFILE": "1"})
    assert proc.returncode != 0
    assert "missing or empty" in proc.stderr
    _untouched(out, old)


def test_a_binary_without_our_script_is_not_installed(tmp_path: Path, bindir: Path):
    (tmp_path / "out").mkdir()
    old = _seed_old(tmp_path / "out")
    proc, out = _run(tmp_path, bindir, env={"FAKE_WRONG_EMBED": "1"})
    assert proc.returncode != 0 and "does not carry the embedded script" in proc.stderr
    _untouched(out, old)


# --- ipxe-install.sh: what the server does -----------------------------------------------------------


def _ready(root: Path, *, efi: bytes = b"efi bytes", lkrn: bytes = b"lkrn bytes") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "ipxe.efi").write_bytes(efi)
    (root / "ipxe.lkrn").write_bytes(lkrn)
    sums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                   for name, data in (("ipxe.efi", efi), ("ipxe.lkrn", lkrn)))
    (root / "ipxe.sha256").write_text(sums, encoding="utf-8", newline="\n")
    (root / "ipxe.build-info").write_text("boot_port=7711\n", encoding="utf-8")
    return root


def _install(tmp_path: Path, bindir: Path, src: Path, dst: Path):
    return run_bash(f'bash "{posix(INSTALL)}" "{posix(src)}" "{posix(dst)}"', tmp_path, bindir, env={})


def test_install_copies_both_files_and_says_what_it_installed(tmp_path: Path, bindir: Path):
    src, dst = _ready(tmp_path / "iso"), tmp_path / "boot"
    proc = _install(tmp_path, bindir, src, dst)
    assert proc.returncode == 0, proc.stderr
    assert (dst / "ipxe.efi").read_bytes() == b"efi bytes" and (dst / "ipxe.lkrn").read_bytes() == b"lkrn bytes"
    assert (dst / "ipxe.sha256").is_file() and (dst / "ipxe.build-info").is_file()
    assert hashlib.sha256(b"efi bytes").hexdigest() in proc.stderr + proc.stdout
    assert not list(dst.glob("*.new"))


def test_install_of_an_iso_without_ipxe_says_nothing_to_install_and_changes_nothing(tmp_path: Path, bindir: Path):
    (tmp_path / "iso").mkdir()
    dst = tmp_path / "boot"
    dst.mkdir()
    (dst / "ipxe.efi").write_bytes(b"working")
    proc = _install(tmp_path, bindir, tmp_path / "iso", dst)
    assert proc.returncode == 3 and "no iPXE to install" in proc.stderr
    assert _install(tmp_path, bindir, tmp_path / "missing", dst).returncode == 3
    assert (dst / "ipxe.efi").read_bytes() == b"working"


def test_install_refuses_a_file_that_does_not_match_its_checksum_and_keeps_the_working_ones(tmp_path: Path, bindir: Path):
    src = _ready(tmp_path / "iso")
    (src / "ipxe.lkrn").write_bytes(b"tampered")
    dst = tmp_path / "boot"
    dst.mkdir()
    (dst / "ipxe.efi").write_bytes(b"working efi")
    (dst / "ipxe.lkrn").write_bytes(b"working lkrn")
    proc = _install(tmp_path, bindir, src, dst)
    assert proc.returncode == 1 and "does not match" in proc.stderr
    assert (dst / "ipxe.efi").read_bytes() == b"working efi" and (dst / "ipxe.lkrn").read_bytes() == b"working lkrn"
    assert not list(dst.glob("*.new"))


def test_install_refuses_a_missing_or_empty_file_and_a_sums_file_that_names_something_else(tmp_path: Path, bindir: Path):
    dst = tmp_path / "boot"
    src = _ready(tmp_path / "a")
    (src / "ipxe.lkrn").write_bytes(b"")
    assert _install(tmp_path, bindir, src, dst).returncode == 1
    src = _ready(tmp_path / "b")
    (src / "ipxe.efi").unlink()
    assert _install(tmp_path, bindir, src, dst).returncode == 1
    src = _ready(tmp_path / "c")
    (src / "ipxe.sha256").write_text(
        (src / "ipxe.sha256").read_text(encoding="utf-8") + f"{'0' * 64}  something-else\n", encoding="utf-8", newline="\n")
    proc = _install(tmp_path, bindir, src, dst)
    assert proc.returncode == 1 and "does not list exactly" in proc.stderr
    assert not dst.exists() or not any(dst.iterdir())


# --- who builds and who only copies ---------------------------------------------------------------


def _text(*parts: str) -> str:
    return (REPO.joinpath(*parts)).read_text(encoding="utf-8")


def test_only_the_release_chain_builds_and_the_server_scripts_only_install():
    iso = _text("tools", "iso", "build-iso.sh")
    assert 'bash "$REPO/tools/ipxe-build.sh" --out-dir "$PREBUILT"' in iso, "the ISO build builds it once, into the payload dir"
    assert iso.index("tools/ipxe-build.sh") < iso.index("מטען iPXE חסר"), "and checks that the files are there"
    for script in (("tools", "iso", "firstboot.sh"), ("tools", "server-upgrade.sh")):
        text = _text(*script)
        assert "ipxe-install.sh" in text, script
        assert "ipxe-build.sh" not in text, script
    assert "ipxe" not in _text("tools", "boot-payload-build.sh").lower(), "the payload build on a server must not build iPXE"
