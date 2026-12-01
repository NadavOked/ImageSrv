"""#3127 (A-SYS-11) -- the command that starts the image-update VM host says how long it took and how it ended.

`vmhost._run` handed its caller `(ok, text)`: a `systemd-run` that took 29 of its 30 seconds, or timed out,
left nothing in the journal. It now goes through `run_timed` (one line: `vmhost systemd-run: rc=N in S s`; a
warning on a non-zero exit, a timeout or a binary that is not there). What the caller gets is unchanged.
"""

from __future__ import annotations

import logging
import subprocess

from server.vm import vmhost

LOGGER = "imagesrv.proc"
ARGV = ["systemd-run", "--unit=imagesrv-vmhost", "--collect", "/bin/true"]


def _lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == LOGGER]


def test_a_launch_that_worked_is_one_line_and_the_same_answer(monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 0, "Running as unit", ""))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        assert vmhost._run(ARGV) == (True, "Running as unit")
    (level, line), = _lines(caplog)
    assert level == logging.INFO and line.startswith("vmhost systemd-run: rc=0 in "), line


def test_a_launch_that_failed_is_a_warning_and_the_same_answer(monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "Unit already exists"))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        assert vmhost._run(ARGV) == (False, "Unit already exists")
    (level, line), = _lines(caplog)
    assert level == logging.WARNING and line.startswith("vmhost systemd-run: rc=1 in "), line


def test_a_timeout_is_a_warning_with_its_limit_and_the_same_answer(monkeypatch, caplog):
    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)
    with caplog.at_level(logging.INFO, logger=LOGGER):
        ok, text = vmhost._run(ARGV)
    assert ok is False and "timed out" in text
    (level, line), = _lines(caplog)
    assert level == logging.WARNING and line.startswith("vmhost systemd-run: timed out after ") and "(limit 30s)" in line, line


def test_a_binary_that_is_not_there_is_a_warning_and_the_same_answer(caplog):
    with caplog.at_level(logging.INFO, logger=LOGGER):
        ok, text = vmhost._run(["/no/such/systemd-run-3127", "--x"])
    assert ok is False and text
    (level, line), = _lines(caplog)
    assert level == logging.WARNING and line.startswith("vmhost /no/such/systemd-run-3127: could not start"), line
