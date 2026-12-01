"""#3127 (A-SYS-12) -- an agent function run for the VM says how long it ran and how it ended.

`agent_shell.call` runs the agent's shell functions (partclone, ntfsresize, the grow/shrink steps) for the
image-update VM with a timeout of up to three hours, and judged each by its exit code. The default runner
is now `run_timed`: one journal line per call -- `agent_shell <function>: rc=N in S s`, a warning when it
did not end in 0 or timed out. A runner the caller passes is used as it is; the result is the same
`Call` either way.
"""

from __future__ import annotations

import logging
import subprocess

import pytest

from server.vm import agent_shell

LOGGER = "imagesrv.proc"


def _lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == LOGGER]


def test_the_default_runner_logs_the_function_its_exit_code_and_seconds(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "out", ""))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        done = agent_shell.call("grow_fs", "/dev/loop3", run_dir=tmp_path)
    assert (done.rc, done.out) == (0, "out")                   # the Call is what it was
    (level, line), = _lines(caplog)
    assert level == logging.INFO and line.startswith("agent_shell grow_fs: rc=0 in ") and line.endswith("s"), line


def test_a_function_that_failed_is_a_warning_with_the_same_call_returned(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 4, "", "boom"))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        done = agent_shell.call("ntfs_resize", run_dir=tmp_path)
    assert done.rc == 4 and done.err == "boom"
    (level, line), = _lines(caplog)
    assert level == logging.WARNING and line.startswith("agent_shell ntfs_resize: rc=4 in "), line


def test_a_timeout_is_logged_with_its_limit_and_still_raised(tmp_path, monkeypatch, caplog):
    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)
    with caplog.at_level(logging.INFO, logger=LOGGER), pytest.raises(subprocess.TimeoutExpired):
        agent_shell.call("grow_fs", run_dir=tmp_path, timeout=2)
    (level, line), = _lines(caplog)
    assert level == logging.WARNING and line.startswith("agent_shell grow_fs: timed out after ") and "(limit 2s)" in line, line


def test_a_runner_the_caller_passes_is_used_as_it_is_and_logs_nothing(tmp_path, caplog):
    seen = []

    def runner(argv, **kw):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    with caplog.at_level(logging.INFO, logger=LOGGER):
        agent_shell.call("grow_fs", run_dir=tmp_path, runner=runner)
    assert len(seen) == 1 and not _lines(caplog)
