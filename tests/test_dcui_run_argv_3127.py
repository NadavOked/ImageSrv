"""#3127 (A-SYS-06) -- a DCUI command that could not run says so in the journal, with its duration.

`run_argv` turned a timeout or a missing binary into `CommandResult(None, ...)`, and every screen
showed "unknown": the journal had nothing. The result is unchanged; one stderr line (the DCUI
service's stderr is the journal) names the command, the seconds and the reason.
"""

from __future__ import annotations

import subprocess

from server.dcui import data


def test_a_timeout_is_one_journal_line_and_the_same_none_result(monkeypatch, capsys):
    def slow(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)
    result = data.run_argv(["systemctl", "is-active", "imagesrv-server"])
    assert result.returncode is None and "timed out" in result.stderr       # the answer callers see is unchanged
    lines = [line for line in capsys.readouterr().err.splitlines() if line.startswith("imagesrv-dcui: ")]
    assert len(lines) == 1
    assert lines[0].startswith("imagesrv-dcui: systemctl is-active: could not run (after ")
    assert "timed out" in lines[0]


def test_a_missing_binary_is_named_too(monkeypatch, capsys):
    result = data.run_argv(["/no/such/binary-3127", "--x"])
    assert result.returncode is None
    err = capsys.readouterr().err
    assert "imagesrv-dcui: /no/such/binary-3127 --x: could not run" in err


def test_a_command_that_ran_prints_nothing(monkeypatch, capsys):
    monkeypatch.setattr(subprocess, "run", lambda argv, **k: subprocess.CompletedProcess(argv, 3, "inactive\n", ""))
    result = data.run_argv(["systemctl", "is-active", "x"])
    assert (result.returncode, result.stdout) == (3, "inactive\n")          # rc 3 is an answer, not a failure to run
    assert capsys.readouterr().err == ""
