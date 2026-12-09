"""#2949 -- tools/iso/gpl-sources.py: which source packages go next to the ISO.

The reading of a real .deb needs dpkg-deb and a real download needs a Debian builder with
network, so those run in the first Release (the Issue's proof). What is checked here is the
decision: GPL/LGPL in, permissive out, **unreadable copyright in** (unknown is not "not GPL"),
binary -> source name and version, one source package for several binaries, and that a
download that left no .dsc or an empty file is a failure.

Negative control: gpl-sources.py absent -- the import fails.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "iso" / "gpl-sources.py"
spec = importlib.util.spec_from_file_location("gpl_sources", SCRIPT)
gs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gs)


def deb(package, version):
    return {"package": package, "version": version, "path": f"pool/{package}.deb"}


def reader_for(table):
    return lambda d: table[d["package"]]


MANIFEST = {"pool_debs": [
    deb("busybox-static", "1:1.37.0-6+b2"), deb("libfoo1", "2.0-1"), deb("libfoo-dev", "2.0-1"),
    deb("curl", "8.14.1-2"), deb("mystery", "1.0-1+b1"), deb("gdisk", "1.0.10-2")]}
TABLE = {
    "busybox-static": ("busybox (1:1.37.0-6)", "License: GPL-2"),
    "libfoo1": ("foo (2.0-1)", "License: LGPL-2.1+"),
    "libfoo-dev": ("foo (2.0-1)", "see the GNU General Public License"),
    "curl": ("", "curl license (MIT style)"),
    "mystery": ("", None),
    "gdisk": ("", "GPL-2+"),
}


def test_gpl_and_lgpl_are_kept_and_permissive_is_dropped():
    got = gs.plan(MANIFEST, reader_for(TABLE))["sources"]
    assert ("curl", "8.14.1-2") not in got
    assert ("busybox", "1:1.37.0-6") in got and ("gdisk", "1.0.10-2") in got


def test_one_source_package_collects_its_binaries():
    got = gs.plan(MANIFEST, reader_for(TABLE))["sources"]
    assert sorted(got[("foo", "2.0-1")]) == ["libfoo-dev", "libfoo1"]


def test_an_unreadable_copyright_is_included_and_reported():
    got = gs.plan(MANIFEST, reader_for(TABLE))
    assert got["unread"] == ["mystery"]
    assert ("mystery", "1.0-1") in got["sources"], "a binNMU suffix is not part of the source version"


def test_source_field_forms():
    assert gs.source_of("a", "1.0-1+b3", "") == ("a", "1.0-1")
    assert gs.source_of("a", "1.0-1", "b") == ("b", "1.0-1")
    assert gs.source_of("a", "1.0-1+b2", "b (1.0-1)") == ("b", "1.0-1")
    with pytest.raises(ValueError):
        gs.source_of("a", "1", "two words")


def test_verify_names_a_missing_dsc_and_an_empty_file(tmp_path):
    (tmp_path / "foo_2.0-1.dsc").write_text("x", encoding="utf-8")
    (tmp_path / "bar_1.0.orig.tar.xz").write_bytes(b"")
    problems = gs.verify([("foo", "2.0-1"), ("bar", "1.0")], tmp_path)
    assert any("bar: no .dsc" in p for p in problems) and any("bar_1.0.orig.tar.xz: empty" in p for p in problems)
    assert not any(p.startswith("foo") for p in problems)


def test_a_failed_download_stops_with_the_package_named(tmp_path):
    class Done:
        returncode = 100

    with pytest.raises(SystemExit) as stop:
        gs.fetch([("foo", "2.0-1")], tmp_path / "out", run=lambda *a, **k: Done())
    assert "foo=2.0-1" in str(stop.value)


def test_an_empty_pool_is_not_a_clean_result(tmp_path):
    manifest = tmp_path / "m.json"
    manifest.write_text('{"pool_debs": []}', encoding="utf-8")
    assert gs.main(["--manifest", str(manifest), "--tree", str(tmp_path), "--out", str(tmp_path / "o"), "--plan-only"]) == 2


class FakeApt:
    """What apt did on Debian 13 (#4875, v0.105.1): `apt-get source NAME=V` first looks for a *binary* NAME and
    swaps in that binary's source. Binary `fuse` comes from source `fuse3`, so `fuse=2.9.9-9` died with
    "Can not find version '2.9.9-9' of package 'fuse'". `--only-source` turns the swap off and asks for the source."""

    BINARY_FROM = {"fuse": "fuse3"}
    SOURCES = {("fuse", "2.9.9-9"), ("fuse3", "3.17.1-2")}

    def __init__(self):
        self.calls = []

    def __call__(self, argv, cwd):
        self.calls.append(argv)
        name, _, version = argv[-1].partition("=")
        if "--only-source" not in argv:
            name = self.BINARY_FROM.get(name, name)
        if (name, version) not in self.SOURCES:
            return type("Done", (), {"returncode": 100})()
        (Path(cwd) / f"{name}_{version}.dsc").write_text("Source: " + name, encoding="utf-8")
        return type("Done", (), {"returncode": 0})()


def test_a_source_whose_name_is_also_a_binary_of_another_source_is_downloaded(tmp_path):
    """fuse (source 2.9.9-9) next to fuse3: both end with their own .dsc, and the check that follows is clean."""
    sources = {("fuse", "2.9.9-9"): ["fuse"], ("fuse3", "3.17.1-2"): ["fuse3"]}
    apt = FakeApt()
    gs.fetch(sources, tmp_path / "out", run=apt)
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["fuse3_3.17.1-2.dsc", "fuse_2.9.9-9.dsc"]
    assert gs.verify(sources, tmp_path / "out") == []
    assert all(call[:2] == ["apt-get", "--only-source"] and "source" in call for call in apt.calls)
