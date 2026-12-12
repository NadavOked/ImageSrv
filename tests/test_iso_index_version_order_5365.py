"""#5365 -- the ISO's apt index lists the newest version of a package last, because debootstrap takes the last.

v0.106.0 installed libssl3t64, openssl and openssl-provider-legacy at 3.5.7 although the pool had 3.5.10.
`dpkg-scanpackages -m` writes the versions of a name in string order (`sort { $a->{Version} cmp $b->{Version} }`,
checked on tr1, 12/12: 1.9.16p2-3+deb13u5, 3.5.10-1~deb13u1, 3.5.7-1~deb13u2 come out in that order), so 3.5.10 came
before 3.5.7, and debootstrap's `pkgdetails` keeps the last stanza of a name. Three guards:

* `check-pool.py --sort` writes each name's stanzas in dpkg order, newest last, and changes nothing else.
* `make-pool.sh` runs it on what dpkg-scanpackages wrote (the whole index step, with a fake scanner that
  writes the real string order).
* `check-pool.py --order`, which `build-iso.sh` passes, fails on a name whose last stanza is not its newest.

Negative control (bakara-shlilit): make-pool.sh, build-iso.sh and check-pool.py reverted to origin/main.
"""

from __future__ import annotations

import gzip
import subprocess
import sys
from pathlib import Path

import pytest

from test_iso_pool_consistency_2520 import (BASH, CHECK, MAKE_POOL, _index, _run_gate, _sh_dir, needs_bash)

# What dpkg-scanpackages -m wrote for the v0.106.0 pool: the pool's 3.5.10 first, the netinst's 3.5.7 last.
STRING_ORDER = """\
Package: libssl3t64
Version: 3.5.10-1~deb13u1
Filename: pool/main/imagesrv/libssl3t64_3.5.10-1~deb13u1_amd64.deb

Package: libssl3t64
Version: 3.5.7-1~deb13u2
Filename: pool/main/o/openssl/libssl3t64_3.5.7-1~deb13u2_amd64.deb

Package: openssl
Version: 3.5.10-1~deb13u1
Depends: libc6 (>= 2.34), libssl3t64 (>= 3.5.0)
Filename: pool/main/imagesrv/openssl_3.5.10-1~deb13u1_amd64.deb

Package: openssl
Version: 3.5.7-1~deb13u2
Depends: libc6 (>= 2.34), libssl3t64 (>= 3.5.0)
Filename: pool/main/o/openssl/openssl_3.5.7-1~deb13u2_amd64.deb

Package: openssl-provider-legacy
Version: 3.5.10-1~deb13u1
Filename: pool/main/imagesrv/openssl-provider-legacy_3.5.10-1~deb13u1_amd64.deb

Package: openssl-provider-legacy
Version: 3.5.7-1~deb13u2
Filename: pool/main/o/openssl/openssl-provider-legacy_3.5.7-1~deb13u2_amd64.deb

Package: sudo
Version: 1.9.16p2-3+deb13u5
Filename: pool/main/s/sudo/sudo_1.9.16p2-3+deb13u5_amd64.deb

"""

THREE = ["libssl3t64", "openssl", "openssl-provider-legacy"]


def _run(*args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(CHECK), *args], capture_output=True,
                          input=stdin if stdin is not None else b"", timeout=60)


def _versions(text: str, name: str) -> list[str]:
    out, current = [], None
    for line in text.splitlines():
        if line.startswith("Package: "):
            current = line.split(": ", 1)[1]
        elif line.startswith("Version: ") and current == name:
            out.append(line.split(": ", 1)[1])
    return out


def _blocks(text: str) -> list[str]:
    return sorted(b for b in text.split("\n\n") if b.strip())


# --- check-pool.py --order -----------------------------------------------------------

def test_order_names_the_three_openssl_packages_of_v0106(tmp_path):
    proc = _run("--order", str(_index(tmp_path / "Packages.gz", STRING_ORDER)))
    out = proc.stdout.decode()
    assert proc.returncode == 1, out + proc.stderr.decode()
    lines = [x for x in out.splitlines() if x.startswith("check-pool: order:")]
    assert [x.split(": ")[2] for x in lines] == THREE, out
    assert "last stanza is 3.5.7-1~deb13u2, the newest is 3.5.10-1~deb13u1" in lines[1], lines


def test_without_order_the_check_is_what_it_was(tmp_path):
    """make-pool judges the netinst's own index with this call: no new reason to fail there."""
    proc = _run(str(_index(tmp_path / "Packages.gz", STRING_ORDER)))
    assert proc.returncode == 0, proc.stdout.decode() + proc.stderr.decode()


def test_order_passes_when_the_newest_is_last(tmp_path):
    sorted_text = _run("--sort", stdin=STRING_ORDER.encode()).stdout.decode()
    proc = _run("--order", str(_index(tmp_path / "Packages.gz", sorted_text)))
    assert proc.returncode == 0, proc.stdout.decode() + proc.stderr.decode()
    assert "check-pool: consistent:" in proc.stdout.decode()


def test_order_is_judged_per_index_file(tmp_path):
    """debootstrap reads each component's index on its own: the same name in two files is not an order problem."""
    a = _index(tmp_path / "main" / "Packages", "Package: p\nVersion: 3.5.10\n\n", gz=False)
    b = _index(tmp_path / "contrib" / "Packages", "Package: p\nVersion: 3.5.7\n\n", gz=False)
    assert _run("--order", str(a), str(b)).returncode == 0


# --- check-pool.py --sort ------------------------------------------------------------

def test_sort_puts_the_newest_last_and_changes_nothing_else():
    out = _run("--sort", stdin=STRING_ORDER.encode())
    assert out.returncode == 0, out.stderr.decode()
    text = out.stdout.decode()
    for name in THREE:
        assert _versions(text, name) == ["3.5.7-1~deb13u2", "3.5.10-1~deb13u1"], name
    assert _versions(text, "sudo") == ["1.9.16p2-3+deb13u5"]
    assert _blocks(text) == _blocks(STRING_ORDER), "a stanza changed, appeared or went missing"
    first_appearance = [x.split(": ", 1)[1] for x in text.splitlines() if x.startswith("Package: ")]
    assert list(dict.fromkeys(first_appearance)) == ["libssl3t64", "openssl", "openssl-provider-legacy", "sudo"]
    assert text.endswith("\n\n") and not text.endswith("\n\n\n")


@pytest.mark.parametrize("versions,expected", [
    (["2.0", "1:1.0", "9.9"], ["2.0", "9.9", "1:1.0"]),               # an epoch beats any upstream version
    (["2.0", "2.0~rc1", "2.0~~a"], ["2.0~~a", "2.0~rc1", "2.0"]),     # a tilde sorts before the end
    (["2.41-12+b1", "2.41-12", "2.41-9"], ["2.41-9", "2.41-12", "2.41-12+b1"]),
    (["10", "9", "100", "1"], ["1", "9", "10", "100"]),               # numbers, not strings
])
def test_sort_follows_dpkg_ordering(versions, expected):
    text = "".join(f"Package: p\nVersion: {v}\n\n" for v in versions)
    assert _versions(_run("--sort", stdin=text.encode()).stdout.decode(), "p") == expected


def test_sort_keeps_a_stanza_without_version_and_the_empty_index():
    text = "Package: a\nVersion: 2\n\nDescription: no name\n\nPackage: a\nVersion: 10\n\nPackage: b\nVersion: 1\n\n"
    out = _run("--sort", stdin=text.encode()).stdout.decode()
    assert _versions(out, "a") == ["2", "10"] and "Description: no name" in out and _versions(out, "b") == ["1"]
    empty = _run("--sort", stdin=b"")
    assert empty.returncode == 0 and empty.stdout == b""


def test_sort_that_cannot_read_its_input_is_not_a_sorted_index():
    proc = _run("--sort", stdin=b"Package: \xff\xfe\n")
    assert proc.returncode == 2 and b"not sorted" in proc.stderr, proc.stderr


# --- make-pool.sh: the index step sorts what dpkg-scanpackages wrote ------------------

@needs_bash
def test_make_pool_writes_the_index_with_the_newest_last(tmp_path):
    bindir, root = tmp_path / "bin", tmp_path / "iso"
    bindir.mkdir()
    (root / "pool" / "main").mkdir(parents=True)
    (tmp_path / "scan.txt").write_text(STRING_ORDER, encoding="utf-8", newline="\n")
    fakes = {"dpkg-scanpackages": f"#!/bin/sh\ncat '{(tmp_path / 'scan.txt').as_posix()}'\n",
             "python3": f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n'}
    for name, body in fakes.items():
        (bindir / name).write_text(body, encoding="utf-8", newline="\n")
        (bindir / name).chmod(0o755)
    script = f"PATH='{_sh_dir(bindir)}':\"$PATH\"\nexec bash '{MAKE_POOL.as_posix()}' --index-only '{root.as_posix()}'\n"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    index = root / "dists" / "trixie" / "main" / "binary-amd64" / "Packages.gz"
    text = gzip.decompress(index.read_bytes()).decode("utf-8")
    for name in THREE:
        assert _versions(text, name)[-1] == "3.5.10-1~deb13u1", (name, _versions(text, name))
    assert _blocks(text) == _blocks(STRING_ORDER)
    assert _run("--order", str(index)).returncode == 0


# --- build-iso.sh: an index in string order stops the build ---------------------------

@needs_bash
def test_build_iso_stops_on_an_index_whose_last_stanza_is_not_the_newest(tmp_path):
    proc = _run_gate(tmp_path, STRING_ORDER)
    assert proc.returncode != 0, f"build-iso went on with openssl 3.5.7 last:\n{proc.stdout}"
    assert "GATE_PASSED" not in proc.stdout
    assert "check-pool: order: openssl:" in proc.stderr, proc.stderr


@needs_bash
def test_build_iso_goes_on_when_the_index_is_sorted(tmp_path):
    sorted_text = _run("--sort", stdin=STRING_ORDER.encode()).stdout.decode()
    proc = _run_gate(tmp_path, sorted_text)
    assert proc.returncode == 0 and "GATE_PASSED" in proc.stdout, proc.stdout + proc.stderr
