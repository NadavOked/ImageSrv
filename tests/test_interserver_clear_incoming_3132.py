"""#3132 (A-DSK-32, `server/interserver/storage_transfer.py`) -- the removal of a pull's staging folder is measured.

`_clear_incoming` was `rmtree(ignore_errors=True)` and then a warning only when the folder stayed: a removal that worked said
nothing (no bytes, no seconds), and the warning that did come named no size. Now every removal says how many bytes were there,
how many are left, and how long it took; a tree whose size could not be read says so and is never "0 bytes" (principle 5).

The tests run the function on a real folder under `tmp_path` and read the log line it writes.
"""

from __future__ import annotations

import logging
import re

from server.interserver import storage_transfer


def _staging(tmp_path):
    folder = tmp_path / ".incoming" / "img_x"
    (folder / "p1").mkdir(parents=True)
    (folder / "manifest.json").write_bytes(b"m" * 234)
    (folder / "p1" / "part.zst").write_bytes(b"z" * 1000)
    return folder


def _lines(caplog) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == storage_transfer.log.name]


def test_a_removal_that_worked_says_the_bytes_and_the_seconds(tmp_path, caplog):
    folder = _staging(tmp_path)
    with caplog.at_level(logging.INFO, logger=storage_transfer.log.name):
        storage_transfer._clear_incoming(folder)
    assert not folder.exists()
    (line,) = _lines(caplog)
    assert line.levelno == logging.INFO
    assert re.search(r"\(1234 bytes in \d+\.\d\ds\)", line.getMessage()), line.getMessage()


def test_a_folder_that_stays_says_how_much_was_there_and_how_much_is_left(tmp_path, caplog, monkeypatch):
    folder = _staging(tmp_path)

    def removes_one_file(path, ignore_errors=False):
        (path / "p1" / "part.zst").unlink()

    monkeypatch.setattr(storage_transfer.shutil, "rmtree", removes_one_file)
    with caplog.at_level(logging.INFO, logger=storage_transfer.log.name):
        storage_transfer._clear_incoming(folder)
    (line,) = _lines(caplog)
    assert line.levelno == logging.WARNING
    assert "(1234 bytes before, 234 bytes left," in line.getMessage(), line.getMessage()


def test_a_tree_that_could_not_be_read_is_not_zero_bytes(tmp_path, caplog, monkeypatch):
    folder = _staging(tmp_path)

    def unreadable_walk(top, onerror=None, **_kw):
        onerror(PermissionError("denied"))
        return iter(())

    monkeypatch.setattr(storage_transfer.os, "walk", unreadable_walk)
    with caplog.at_level(logging.INFO, logger=storage_transfer.log.name):
        storage_transfer._clear_incoming(folder)
    assert not folder.exists()
    (line,) = _lines(caplog)
    assert "size not read" in line.getMessage() and "0 bytes" not in line.getMessage(), line.getMessage()
