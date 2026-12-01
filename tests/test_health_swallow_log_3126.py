"""#3126 (A-NET-32, A-NET-33) -- the health page's probes that could not run say so in the journal.

`health._run` turned a missing `ss` or a timeout into `""` and `_http_probe` turned every error
into `None`: the page then showed a red or an unknown, and the journal had nothing. The answers
are unchanged; one warning per command and reason (not one per refresh) names what failed.

Breaks when: a failed `_run` or `_http_probe` is silent again, or the warning repeats on every call.
"""

from __future__ import annotations

import logging
import subprocess

import pytest

from server.system import health


@pytest.fixture(autouse=True)
def _fresh():
    getattr(health, "_said", set()).clear()        # absent in the base: the control must fail on behaviour, not on this
    yield
    getattr(health, "_said", set()).clear()


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.name == "imagesrv.health" and r.levelno == logging.WARNING]


def test_a_command_that_could_not_run_is_named_once(monkeypatch, caplog):
    def boom(*a, **k):
        raise FileNotFoundError("ss")

    monkeypatch.setattr(subprocess, "run", boom)
    with caplog.at_level(logging.WARNING, logger="imagesrv.health"):
        assert health._run(["ss", "-ulnp"]) == ""              # the answer callers get is unchanged
        assert health._run(["ss", "-ulnp"]) == ""
    said = _warnings(caplog)
    assert len(said) == 1 and "ss -ulnp could not run" in said[0] and "FileNotFoundError" in said[0]


def test_a_different_reason_is_a_new_line(monkeypatch, caplog):
    def pick(*a, **k):
        raise (FileNotFoundError("x") if pick.n == 0 else subprocess.TimeoutExpired("ss", 5))

    pick.n = 0
    monkeypatch.setattr(subprocess, "run", pick)
    with caplog.at_level(logging.WARNING, logger="imagesrv.health"):
        health._run(["ss", "-ltnp"])
        pick.n = 1
        health._run(["ss", "-ltnp"])
    assert len(_warnings(caplog)) == 2


def test_a_command_that_ran_says_nothing(monkeypatch, caplog):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 3, "inactive\n", ""))
    with caplog.at_level(logging.WARNING, logger="imagesrv.health"):
        assert health._run(["systemctl", "is-active", "x"]) == "inactive\n"
    assert _warnings(caplog) == []


def test_an_http_probe_that_failed_is_none_and_named(monkeypatch, caplog):
    def refuse(*a, **k):
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(health.urllib.request, "urlopen", refuse)
    with caplog.at_level(logging.WARNING, logger="imagesrv.health"):
        assert health._http_probe("http://127.0.0.1:1/boot/menu") is None
    said = _warnings(caplog)
    assert len(said) == 1 and "http probe http://127.0.0.1:1/boot/menu could not run" in said[0]
