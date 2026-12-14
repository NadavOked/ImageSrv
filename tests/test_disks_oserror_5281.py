"""#5281: the two OSErrors of `server/storage/disks.py` that still reached an HTTP answer in their own words
(the lock file of `_acquire`, 503; the write/read-back check of `readback`, 409). The raw text -- a path, an errno
sentence -- stays in the server log; the answer is one sentence of ours ending in "הפרטים ביומן השרת" (as #4919 and #5277).

**Negative control** (the PR's body has the numbers): with `disks.py` back at the base, each test fails on its assertion
that the raw text is not in the answer.
"""

from __future__ import annotations

import logging

import pytest

from server.storage import disks as storage_disks

RAW_PATH = "/srv/secret-mount-5281/.add-disk.lock"
OURS = "הפרטים ביומן השרת"


def test_a_lock_file_that_could_not_be_created_is_503_in_our_words_and_the_raw_text_is_in_the_log(tmp_path, monkeypatch, caplog):
    def refuse(path, flags, mode=0o777, **kwargs):
        raise PermissionError(13, "Permission denied", RAW_PATH)

    monkeypatch.setattr(storage_disks.os, "open", refuse)
    with caplog.at_level(logging.WARNING), pytest.raises(storage_disks.AddDiskError) as err:
        storage_disks._acquire(tmp_path)
    exc = err.value
    assert exc.status == 503 and OURS in exc.message
    for text in (exc.message, exc.en):
        assert "Permission denied" not in text and RAW_PATH not in text and "Errno" not in text
    assert "Permission denied" in caplog.text and RAW_PATH in caplog.text      # the failure stays visible, in the log
    monkeypatch.undo()
    storage_disks._release(storage_disks._acquire(tmp_path))                  # and the thread lock was let go


def test_a_read_back_that_could_not_run_says_so_in_our_words_and_the_raw_text_is_in_the_log(tmp_path, caplog):
    target = tmp_path / "no-such-mount-5281"
    with caplog.at_level(logging.WARNING):
        problem = storage_disks.readback(target)
    assert problem is not None and OURS in problem and "כתיבה וקריאה חוזרת נכשלו" in problem
    assert str(target) not in problem and "No such file" not in problem and "Errno" not in problem
    assert str(target) in caplog.text and "FileNotFoundError" in caplog.text


def test_a_read_back_that_works_is_still_none_and_leaves_no_probe_file(tmp_path):
    assert storage_disks.readback(tmp_path) is None
    assert not (tmp_path / storage_disks.READBACK_NAME).exists()
