"""#2862, first slice -- the server refuses a stick that is not of its own version, by name.

Nadav 11/11: "old sticks are not supported". The stick's version is the one the build wrote as the first
line of the data partition's README.txt (`ImageSrv USB <version> -- ...`, tools/build_usb_clone.sh), which the
server already has open read-only. Before anything of the log is read:

* the stick's major.minor equals the server's (Nadav 30/11: only the patch may differ, e.g. v0.102.1 against
  v0.102.2 -- no re-burn): the sync goes on as before;
* the minor or the major differs: `המקל מגרסה X, השרת Y — עדכנו את המקל`, 409 `usb_stick_version`, nothing written;
* the stick's version cannot be read, or one of the two does not parse as `vX.Y.Z` (a bare commit hash from
  `git describe --always` too), or the server's is unknown: also a refusal -- "could not check" is not
  "checked and fine" (principle 5). A `git describe` form (`v0.84.1-3287-g1a2b3c4-dirty`) is read by its tag.

Not in this slice (#2862 stays open): removing the "older server/agent" compatibility layers from the agent and
the native GUI; each of the ~56 places needs a decision whether it is a real bug path or a compatibility layer.

Negative control (bakara-shlilit): check_version put back to the exact string comparison -- the patch tests fall.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.usbstick import sync  # noqa: E402
from test_usb_stick_1920 import BASE, SERVER_VERSION, env, get, sync_now, three_reports  # noqa: E402,F401

REPO = Path(__file__).resolve().parent.parent


def write_readme(env, text: str | None) -> None:
    path = env["fake"].root / "README.txt"
    if text is None:
        path.unlink()
    else:
        path.write_text(text, encoding="utf-8")


def test_a_stick_of_the_servers_version_is_read_and_synced_as_before(env):
    three_reports(env["fake"])
    got = get(env)
    assert got["read_error"] is None and got["plan"]["to_server"]["new"] == 3
    assert sync_now(env).status_code == 200


def test_a_stick_of_another_patch_only_is_synced_without_a_re_burn(env):
    three_reports(env["fake"])
    write_readme(env, "ImageSrv USB v0.99.7-3-g1a2b3c4-dirty -- settings.json and reports/ are written here.\r\n")
    got = get(env)
    assert got["read_error"] is None and got["plan"]["to_server"]["new"] == 3
    assert sync_now(env).status_code == 200


@pytest.mark.parametrize("stick", ["v0.98.0", "v0.100.0", "v1.99.0", "v1.0.0-5-gabc1234"])
def test_a_stick_of_another_minor_or_major_is_refused_with_409(env, stick):
    fake = env["fake"]
    three_reports(fake)
    write_readme(env, f"ImageSrv USB {stick} -- settings.json and reports/ are written here.\r\n")
    before = fake.snapshot()
    got = get(env)
    assert got["plan"] is None and got["read_error"] == f"המקל מגרסה {stick}, השרת {SERVER_VERSION} — עדכנו את המקל"
    r = env["admin"].post(BASE + "/sync", json={"digest": "0" * 32, "confirm": True})
    assert r.status_code == 409 and r.json()["code"] == "usb_stick_version"
    assert fake.snapshot() == before


@pytest.mark.parametrize("stick,server", [("v0.102.1", "v0.102.2"), ("0.102.1", "v0.102.9-4-gabc-dirty"),
                                          ("v0.84.1-3287-g1a2b3c4-dirty", "v0.84.0")])
def test_check_version_passes_a_different_patch_in_any_describe_form(stick, server):
    sync.check_version(stick, server)


@pytest.mark.parametrize("stick,server", [("v0.102.1", "v0.103.0"), ("v0.102.1", "v1.102.1"), ("a1b2c3d", "v0.102.1"),
                                          ("v0.102.1", "a1b2c3d-dirty"), ("v0.102", "v0.102.1")])
def test_check_version_refuses_another_minor_or_major_and_what_does_not_parse(stick, server):
    with pytest.raises(sync.VersionRefused):
        sync.check_version(stick, server)


def test_a_stick_of_another_version_is_refused_by_name_and_nothing_is_written(env):
    fake = env["fake"]
    three_reports(fake)
    write_readme(env, "ImageSrv USB v0.88.0 -- settings.json and reports/ are written here.\r\n")
    before = fake.snapshot()

    got = get(env)
    assert got["plan"] is None and got["rows"] == []
    assert got["read_error"] == f"המקל מגרסה v0.88.0, השרת {SERVER_VERSION} — עדכנו את המקל"

    digest = "0" * 32
    r = env["admin"].post(BASE + "/sync", json={"digest": digest, "confirm": True})
    assert r.status_code == 409 and r.json()["code"] == "usb_stick_version"
    assert "v0.88.0" in r.json()["detail"] and SERVER_VERSION in r.json()["detail"]
    assert fake.snapshot() == before and fake.opens and not any(fake.opens), "the stick was opened for writing"
    assert env["conn"].execute("SELECT COUNT(*) FROM usb_records").fetchone()[0] == 0


@pytest.mark.parametrize("readme", [None, "just some text\r\n", "ImageSrv USB  -- no version\r\n", "ImageSrv USB v0.99.0\r\n"])
def test_a_stick_whose_version_cannot_be_read_is_refused_not_assumed_fine(env, readme):
    three_reports(env["fake"])
    write_readme(env, readme)
    got = get(env)
    assert got["plan"] is None and "מקל ישן אינו נתמך" in got["read_error"] and SERVER_VERSION in got["read_error"]


def test_an_unknown_server_version_refuses_too(tmp_path):
    with pytest.raises(sync.VersionRefused, match="גרסת השרת אינה ידועה"):
        sync.check_version("v0.99.0", "")


def test_the_pattern_reads_the_line_the_build_script_writes():
    """The README line is made by a printf in bash and read by a regex in Python: this holds them together."""
    script = (REPO / "tools" / "build_usb_clone.sh").read_text(encoding="utf-8")
    m = re.search(r"printf '(ImageSrv USB %s -- [^']*)'", script)
    assert m, "build_usb_clone.sh no longer writes the README line that sync.read_stick_version reads"
    line = m.group(1).split("\\r\\n")[0].replace("%s", "v0.102.2-3-gabc123-dirty", 1)
    assert sync._README_VERSION.search(line).group(1) == "v0.102.2-3-gabc123-dirty"
