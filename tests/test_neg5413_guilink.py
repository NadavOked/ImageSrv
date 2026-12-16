"""#5413 (child of #5169) -- guilink.sh: `carrier=0|1` for the GUI's state file (#4649), on a sysfs this file builds.

`gui_carrier_records` reads `<root>/class/net/*/carrier`: any interface that reads 1 says `carrier=1` at once, every interface that reads a carrier
reading 0 says `carrier=0`, and none that reads one says nothing (an interface that is down answers EINVAL: "not read" is not "unplugged"). `lo` is never
asked. The existing test (`test_carrier_4649`) reaches it through the state file; here the root, the order and every kind of content are asked alone.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _sysfs(root: Path, nics: dict[str, str | None]) -> Path:
    """{name: content of its carrier file}; None = an interface with no carrier file (down)."""
    for name, value in nics.items():
        d = root / "class" / "net" / name
        d.mkdir(parents=True)
        if value is not None:
            (d / "carrier").write_text(value, encoding="utf-8", newline="\n")
    return root


def _records(env: str) -> tuple[str, int]:
    script = f"{env} . {posix(AGENT)}/lib/gui/guilink.sh; gui_carrier_records; echo rc=$?"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out = proc.stdout.splitlines()
    return "\n".join(out[:-1]), int(out[-1].removeprefix("rc="))


def _via_sysfs_root(tmp_path: Path, nics: dict[str, str | None]) -> tuple[str, int]:
    return _records(f"SYSFS_ROOT={posix(_sysfs(tmp_path / 'sys', nics))!r};")


@pytest.mark.parametrize("nics,expected", [
    ({"eth0": "1\n"}, "carrier=1"),
    ({"eth0": "0\n"}, "carrier=0"),
    ({"eth0": "0\n", "eth1": "0\n"}, "carrier=0"),
    ({"eth0": "0\n", "eth1": "1\n"}, "carrier=1"),
    ({"eth0": "1\n", "eth1": "0\n"}, "carrier=1"),
    ({"eth0": None}, ""),
    ({"eth0": None, "eth1": None}, ""),
    ({"eth0": None, "eth1": "0\n"}, "carrier=0"),
    ({"eth0": "0\n", "eth1": None}, "carrier=0"),
    ({"eth0": None, "eth1": "1\n"}, "carrier=1"),
])
def test_the_record_is_one_when_any_interface_reads_one_zero_when_all_that_read_read_zero_and_none_when_none_reads(tmp_path, nics, expected):
    assert _via_sysfs_root(tmp_path, nics) == (expected, 0)


@pytest.mark.parametrize("content", ["", "2\n", "x\n", "10\n", " 1\n", "01\n", "\n"])
def test_a_carrier_that_is_not_exactly_zero_or_one_is_not_read(tmp_path, content):
    assert _via_sysfs_root(tmp_path, {"eth0": content}) == ("", 0)
    assert _via_sysfs_root(tmp_path / "b", {"eth0": content, "eth1": "0\n"}) == ("carrier=0", 0)


def test_lo_is_never_asked_but_a_name_that_only_starts_or_ends_like_it_is(tmp_path):
    assert _via_sysfs_root(tmp_path, {"lo": "1\n"}) == ("", 0)
    assert _via_sysfs_root(tmp_path / "b", {"lo": "1\n", "eth0": "0\n"}) == ("carrier=0", 0), "lo reading 1 does not make the cable present"
    assert _via_sysfs_root(tmp_path / "c", {"lo1": "1\n"}) == ("carrier=1", 0)
    assert _via_sysfs_root(tmp_path / "d", {"xlo": "1\n"}) == ("carrier=1", 0)
    assert _via_sysfs_root(tmp_path / "e", {"lo": "0\n"}) == ("", 0)


def test_the_first_interface_that_reads_one_ends_the_scan_and_nothing_more_is_printed(tmp_path):
    out, rc = _via_sysfs_root(tmp_path, {"eth0": "1\n", "eth1": "1\n", "eth2": "0\n"})
    assert (out, rc) == ("carrier=1", 0)


def test_a_root_with_no_interfaces_says_nothing(tmp_path):
    (tmp_path / "sys" / "class" / "net").mkdir(parents=True)
    assert _records(f"SYSFS_ROOT={posix(tmp_path / 'sys')!r};") == ("", 0)
    assert _records(f"SYSFS_ROOT={posix(tmp_path / 'nothing-here')!r};") == ("", 0)


@pytest.mark.parametrize("value,expected", [("1\n", "carrier=1"), ("0\n", "carrier=0"), (None, "")])
def test_sysroot_slash_sys_is_the_root_when_sysfs_root_is_not_set(tmp_path, value, expected):
    """Three cases, so the host's own /sys (whatever it reads) cannot give all three answers: a root that ignored SYSROOT would fail one."""
    base = tmp_path / "chroot"
    _sysfs(base / "sys", {"eth0": value})
    assert _records(f"SYSROOT={posix(base)!r};") == (expected, 0)


def test_sysfs_root_wins_over_sysroot_and_an_empty_one_is_not_set(tmp_path):
    base = tmp_path / "chroot"
    _sysfs(base / "sys", {"eth0": "1\n"})
    other = _sysfs(tmp_path / "other", {"eth0": "0\n"})
    assert _records(f"SYSROOT={posix(base)!r}; SYSFS_ROOT={posix(other)!r};") == ("carrier=0", 0)
    assert _records(f"SYSROOT={posix(base)!r}; SYSFS_ROOT=;") == ("carrier=1", 0), "an empty SYSFS_ROOT is not set"
