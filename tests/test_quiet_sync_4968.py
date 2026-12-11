"""#4968: every script run_bash runs gets a quiet `sync`, from one place.

A real `sync -f <dir>` is a syncfs of the whole filesystem under it. On the queue that is /work, shared by every
shard, and runs of the real server-upgrade.sh hung in it past run_bash's 120 s, file after file (1193, 1361,
1411, 1894, 3935). The fix used to be per file (#4971, 1193's `_run` only); now `run_bash` puts a `sync` that
does nothing on PATH right after `bindir`. Here the machine's `sync` is replaced by one that leaves a mark and
fails: reaching it is the bug.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from test_installer_1131 import (  # noqa: F401 -- bindir is a fixture
    _fake_repo, _seed_db, bindir, calls, fake_tool, pytestmark, run_bash,
)
from test_server_upgrade_1193 import _run, _success_tools


@pytest.fixture()
def system_sync(tmp_path: Path, monkeypatch) -> Path:
    """The machine's `sync`, as far as PATH goes: writes a mark and exits 99 (the real one blocks on a busy disk)."""
    sysbin = tmp_path / "sysbin"
    sysbin.mkdir()
    mark = tmp_path / "system-sync-ran"
    tool = sysbin / "sync"
    tool.write_text(f'#!/bin/sh\necho "$*" >> "{mark.as_posix()}"\nexit 99\n', encoding="utf-8", newline="\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{sysbin}{os.pathsep}{os.environ.get('PATH', '')}")
    return mark


def test_a_script_run_by_run_bash_never_reaches_the_machines_sync(tmp_path, bindir, system_sync):
    proc = run_bash('sync -f "$PWD"; echo "rc=$?"; sync "$PWD"; echo "rc=$?"', tmp_path, bindir)
    assert proc.stdout.splitlines() == ["rc=0", "rc=0"], (proc.stdout, proc.stderr)
    assert not system_sync.exists(), system_sync.read_text(encoding="utf-8")
    assert calls(tmp_path) == []          # the quiet one logs nothing -- the real one never did


def test_a_test_that_brings_its_own_sync_keeps_it(tmp_path, bindir, system_sync):
    fake_tool(bindir, "sync", "exit 7")
    proc = run_bash('sync -f "$PWD"; echo "rc=$?"', tmp_path, bindir)
    assert proc.stdout.splitlines() == ["rc=7"], (proc.stdout, proc.stderr)
    assert [row.split(" ", 2)[:2] for row in calls(tmp_path)] == [["sync", "-f"]]
    assert not system_sync.exists()


def test_the_real_server_upgrade_finishes_without_the_machines_sync(tmp_path, bindir, system_sync):
    data = tmp_path / "data"
    _seed_db(data)
    repo = _fake_repo(tmp_path, live_ok=True)
    _success_tools(bindir)

    proc = _run(tmp_path, bindir, repo, data)

    assert proc.returncode == 0, (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    assert not system_sync.exists(), system_sync.read_text(encoding="utf-8")
