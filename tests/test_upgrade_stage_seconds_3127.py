"""#3127 (C-SYS-18) -- the upgrade log says how long each stage took, and which stage failed after how long.

The status document (#1301) carries a timestamp for when each stage began; the log had only the start
and end of the whole run. A slow stage (the initrd build, `payload`, is most of a run) could be told
from a fast one only by subtracting stamps by hand. One line per stage that ends:
`server-upgrade: stage <name> took <n> s`; the stage that fails gets `failed after <n> s` instead.
Nothing decides from them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from native import requires_native
from test_installer_1131 import BASH
from test_server_upgrade_1193 import _run, _success_tools
from test_server_upgrade_1301 import TAG, _setup

pytestmark = requires_native(("bash", BASH), why="server-upgrade.sh is bash")


@pytest.fixture()
def bindir(tmp_path: Path) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    return path


def _log(tmp_path: Path) -> str:
    return (tmp_path / "upgrade.log").read_text(encoding="utf-8")


def test_every_stage_of_a_good_run_says_how_long_it_took(tmp_path, bindir):
    data, repo = _setup(tmp_path)
    _success_tools(bindir)

    proc = _run(tmp_path, bindir, repo, data, TAG)

    assert proc.returncode == 0, _log(tmp_path)
    took = re.findall(r"^server-upgrade: stage (\w+) took (\d+) s$", _log(tmp_path), re.M)
    assert [name for name, _seconds in took] == ["fetch", "verify", "install", "payload", "restart"]
    assert "failed after" not in _log(tmp_path)


def test_the_stage_that_fails_says_failed_after_and_not_took(tmp_path, bindir):
    data, repo = _setup(tmp_path)
    (repo / "tools" / "boot-payload-build.sh").write_text('#!/usr/bin/env bash\nexit 1\n', encoding="utf-8", newline="\n")
    _success_tools(bindir)

    _run(tmp_path, bindir, repo, data, TAG)

    log = _log(tmp_path)
    assert re.search(r"^server-upgrade: stage payload failed after \d+ s$", log, re.M), log
    assert not re.search(r"stage payload took", log)
    assert re.search(r"^server-upgrade: stage install took \d+ s$", log, re.M)      # the one before it ended normally
