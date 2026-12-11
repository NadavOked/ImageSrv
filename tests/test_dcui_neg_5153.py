"""#5153: `server/dcui/__main__.py` had no test at all.

`main()` decides what the physical server's console does at boot: print the demo, write the sample
frames, refuse to start without root, or run the screen. Each test below fails on one of the
mutations listed in the PR (a mutation run, one at a time).
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest

entry = importlib.import_module("server.dcui.__main__")


@pytest.fixture()
def ran(monkeypatch):
    """`run` replaced by a recorder: the screen itself is never started here."""
    calls: list[tuple] = []
    monkeypatch.setattr(entry, "run", lambda data_dir, text_only=False: calls.append((data_dir, text_only)))
    return calls


def _as(monkeypatch, euid):
    monkeypatch.setattr(os, "geteuid", lambda: euid, raising=False)


def test_render_demo_prints_the_demo_and_never_starts_the_screen(monkeypatch, capsys, ran):
    monkeypatch.setattr(entry, "render_demo", lambda: "THE-FIVE-SCREENS")
    _as(monkeypatch, 1000)                          # no root needed to look at the demo
    assert entry.main(["--render-demo"]) == 0
    assert capsys.readouterr().out == "THE-FIVE-SCREENS\n"
    assert ran == []


def test_gui_frames_writes_the_samples_prints_each_path_and_never_starts_the_screen(monkeypatch, capsys, tmp_path, ran):
    from server.dcui import samples
    asked = []
    monkeypatch.setattr(samples, "write", lambda folder: asked.append(folder) or [Path("a.png"), Path("b.png")])
    _as(monkeypatch, 1000)
    assert entry.main(["--gui-frames", str(tmp_path)]) == 0
    assert asked == [tmp_path]
    assert capsys.readouterr().out.splitlines() == ["a.png", "b.png"]
    assert ran == []


@pytest.mark.parametrize("euid", [1000, 1])
def test_without_root_it_says_so_on_stderr_exits_3_and_does_not_start(monkeypatch, capsys, ran, euid):
    _as(monkeypatch, euid)
    assert entry.main([]) == 3
    out = capsys.readouterr()
    assert "root privileges are required" in out.err and out.out == ""
    assert ran == []


def test_a_platform_with_no_geteuid_is_not_root_either(monkeypatch, capsys, ran):
    monkeypatch.delattr(os, "geteuid", raising=False)
    assert entry.main([]) == 3
    assert "root privileges are required" in capsys.readouterr().err
    assert ran == []


def test_as_root_it_runs_the_screen_with_the_data_dir_and_the_text_flag(monkeypatch, tmp_path, ran):
    _as(monkeypatch, 0)
    assert entry.main(["--data-dir", str(tmp_path)]) == 0
    assert entry.main(["--data-dir", str(tmp_path), "--text"]) == 0
    assert ran == [(tmp_path, False), (tmp_path, True)]


def test_the_data_dir_defaults_to_the_servers_own(monkeypatch, ran):
    _as(monkeypatch, 0)
    assert entry.main([]) == 0
    assert ran == [(Path("/var/lib/imagesrv"), False)]
