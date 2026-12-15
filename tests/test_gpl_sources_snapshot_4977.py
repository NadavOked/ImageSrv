"""#4977 -- gpl-sources.py: a version that left the Debian archive is fetched, the same version, from snapshot.debian.org.

`run` is injected, so nothing is downloaded. The fake apt answers like the real one: `apt-get source NAME=V` fails (rc 100)
for a version that is not in its archive; the same call through the private snapshot state (`-o Dir::Etc::sourcelist=...`)
succeeds when the snapshot has it. Whether the real snapshot.debian.org serves `apt-get source` by the manifest date is
the part this does not prove (needs a Debian 13 builder with network; marked needs:metal on the Issue).

A security update (`exim4=4.98.2-1+deb13u6`, measured on tr1 14/12 against the v0.105.1 manifest: 215 of 434 downloaded, then
rc 100) is only under `archive/debian-security`, suite `trixie-security`; the fake knows which of the two archives a private
state points at, from the `deb-src` line it wrote.

Negative control: restore tools/iso/gpl-sources.py from main -- fetch() only knows `archive/debian`, so the security-only
version fails and the "debian-security" assertions fall.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "iso" / "gpl-sources.py"
spec = importlib.util.spec_from_file_location("gpl_sources_4977", SCRIPT)
gs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gs)


class FakeApt:
    def __init__(self, archive, snapshot, update_rc=0, security=(), security_update_rc=0):
        self.archive, self.snapshot, self.update_rc = set(archive), set(snapshot), update_rc
        self.security, self.security_update_rc = set(security), security_update_rc
        self.calls, self.seen = [], []

    def __call__(self, argv, cwd):
        self.calls.append(argv)
        in_snapshot = any(a.startswith("Dir::Etc::sourcelist=") for a in argv)
        if in_snapshot:
            # the private state must list the snapshot URL of the pool date, and nothing else
            lists = next(a for a in argv if a.startswith("Dir::Etc::sourcelist=")).split("=", 1)[1]
            self.sourcelist = Path(lists).read_text(encoding="utf-8")
            self.seen.append(self.sourcelist)
            secure = "/archive/debian-security/" in self.sourcelist and " trixie-security main" in self.sourcelist
            if "update" in argv:
                return type("Done", (), {"returncode": self.security_update_rc if secure else self.update_rc})()
        name, _, version = argv[-1].partition("=")
        have = (self.security if secure else self.snapshot) if in_snapshot else self.archive
        if (name, version) not in have:
            return type("Done", (), {"returncode": 100})()
        (Path(cwd) / f"{name}_{version}.dsc").write_text("Source: " + name, encoding="utf-8")
        return type("Done", (), {"returncode": 0})()


SOURCES = {("openssl", "3.5.1-1"): ["libssl3"], ("gdisk", "1.0.10-2"): ["gdisk"]}


def test_a_version_gone_from_the_archive_comes_from_snapshot_and_is_recorded(tmp_path):
    apt = FakeApt(archive={("gdisk", "1.0.10-2")}, snapshot={("openssl", "3.5.1-1")})
    origin = gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date="2026-09-30")
    assert origin == {("openssl", "3.5.1-1"): "snapshot", ("gdisk", "1.0.10-2"): "archive"}
    assert "http://snapshot.debian.org/archive/debian/20260930T235959Z/" in apt.sourcelist
    assert gs.verify(SOURCES, tmp_path / "out") == []
    lines = gs.source_lines(SOURCES, origin)
    assert "openssl 3.5.1-1: libssl3 [source=snapshot]" in lines
    assert "gdisk 1.0.10-2: gdisk [source=archive]" in lines


def test_a_package_the_archive_has_never_goes_to_snapshot(tmp_path):
    apt = FakeApt(archive=set(SOURCES), snapshot=set())
    assert set(gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date="2026-09-30").values()) == {"archive"}
    assert len(apt.calls) == 2, "snapshot (apt-get update included) is touched only for a package the archive lacks"


def test_missing_from_both_fails_naming_the_package_and_the_version_and_asks_for_no_other_version(tmp_path):
    apt = FakeApt(archive={("gdisk", "1.0.10-2")}, snapshot=set())
    with pytest.raises(SystemExit) as stop:
        gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date="2026-09-30")
    assert "openssl=3.5.1-1" in str(stop.value) and "snapshot" in str(stop.value) and "archive" in str(stop.value)
    asked = {a.partition("=")[2] for call in apt.calls for a in call[-1:] if "=" in a and not a.startswith("Dir")}
    assert asked <= {"3.5.1-1", "1.0.10-2"}, "a different version must never be substituted"


def test_a_snapshot_whose_index_could_not_be_read_is_a_failure_not_a_skip(tmp_path):
    apt = FakeApt(archive=set(), snapshot=set(SOURCES), update_rc=100)
    with pytest.raises(SystemExit) as stop:
        gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date="2026-09-30")
    assert "gdisk=1.0.10-2" in str(stop.value) and "rc 100" in str(stop.value)


@pytest.mark.parametrize("bad", ["", None, "2026-9-30", "yesterday"])
def test_without_a_readable_pool_date_snapshot_is_not_guessed(tmp_path, bad):
    apt = FakeApt(archive=set(), snapshot=set(SOURCES))
    with pytest.raises(SystemExit) as stop:
        gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date=bad)
    assert "gdisk=1.0.10-2" in str(stop.value) and "pool_date" in str(stop.value)
    assert len(apt.calls) == 1, "no snapshot call at all"


def test_the_private_apt_state_is_removed_afterwards(tmp_path):
    apt = FakeApt(archive=set(), snapshot=set(SOURCES))
    gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date="2026-09-30")
    listed = next(a for a in apt.calls[-1] if a.startswith("Dir::Etc::sourcelist=")).split("=", 1)[1]
    assert not Path(listed).exists()


def test_a_security_update_found_only_under_debian_security_comes_from_there_and_is_recorded(tmp_path):
    """#4977 on tr1: exim4=4.98.2-1+deb13u6 is not in archive/debian at any date, only in archive/debian-security."""
    exim = {("exim4", "4.98.2-1+deb13u6"): ["exim4-base"], ("openssl", "3.5.1-1"): ["libssl3"], ("gdisk", "1.0.10-2"): ["gdisk"]}
    apt = FakeApt(archive={("gdisk", "1.0.10-2")}, snapshot={("openssl", "3.5.1-1")}, security={("exim4", "4.98.2-1+deb13u6")})
    origin = gs.fetch(exim, tmp_path / "out", run=apt, pool_date="2026-12-07")
    assert origin == {("exim4", "4.98.2-1+deb13u6"): "snapshot-security", ("openssl", "3.5.1-1"): "snapshot",
                      ("gdisk", "1.0.10-2"): "archive"}
    assert any("deb-src http://snapshot.debian.org/archive/debian-security/20261207T235959Z/ trixie-security main" in t for t in apt.seen)
    assert gs.verify(exim, tmp_path / "out") == []
    assert "exim4 4.98.2-1+deb13u6: exim4-base [source=snapshot-security]" in gs.source_lines(exim, origin)


def test_debian_security_is_asked_only_after_snapshot_debian_said_no(tmp_path):
    apt = FakeApt(archive=set(), snapshot=set(SOURCES))
    assert set(gs.fetch(SOURCES, tmp_path / "out", run=apt, pool_date="2026-09-30").values()) == {"snapshot"}
    assert not any("debian-security" in text for text in apt.seen), "debian-security must not even be updated for a package snapshot/debian has"


def test_missing_from_snapshot_debian_and_debian_security_names_all_three_and_the_package_and_version(tmp_path):
    apt = FakeApt(archive=set(), snapshot=set(), security=set())
    with pytest.raises(SystemExit) as stop:
        gs.fetch({("openssl", "3.5.1-1"): ["libssl3"]}, tmp_path / "out", run=apt, pool_date="2026-12-07")
    msg = str(stop.value)
    assert "openssl=3.5.1-1" in msg and "archive" in msg and "snapshot.debian.org" in msg
    assert "debian rc 100" in msg and "debian-security rc 100" in msg


def test_a_debian_security_index_that_could_not_be_read_is_a_failure_not_a_skip(tmp_path):
    apt = FakeApt(archive=set(), snapshot=set(), security={("exim4", "4.98.2-1+deb13u6")}, security_update_rc=100)
    with pytest.raises(SystemExit) as stop:
        gs.fetch({("exim4", "4.98.2-1+deb13u6"): ["exim4-base"]}, tmp_path / "out", run=apt, pool_date="2026-12-07")
    assert "exim4=4.98.2-1+deb13u6" in str(stop.value) and "debian-security rc 100" in str(stop.value)


def test_both_private_states_are_removed_afterwards(tmp_path):
    apt = FakeApt(archive=set(), snapshot=set(), security={("exim4", "4.98.2-1+deb13u6")})
    gs.fetch({("exim4", "4.98.2-1+deb13u6"): ["exim4-base"]}, tmp_path / "out", run=apt, pool_date="2026-12-07")
    listed = {a.split("=", 1)[1] for call in apt.calls for a in call if a.startswith("Dir::Etc::sourcelist=")}
    assert len(listed) == 2 and not any(Path(p).exists() for p in listed)
