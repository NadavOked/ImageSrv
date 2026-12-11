"""#3125 (A-DSK-23, מפת המגע): מחיקת אזור הביניים נמדדת -- בייטים, קבצים ומשך -- בשני האתרים שנשארו.

`tasks`/`isos` כבר נמדדים דרך `cleanup.remove_tree`. נשארו שניים: `archive._clear` (ייבוא אימג' מארכיון)
ו-`silent_tasks._drop_staging` (קליטה ששקטה). כל אחד כותב שורת `touch cleanup` אחת עם **מה שהיה שם לפני המחיקה**
(אחריה אין מה לקרוא) ועם הקריאה החוזרת `removed=`. כשל מחיקה לא נבלע: נשארת האזהרה/אירוע היומן הקיימים.

**בקרה שלילית:** `server/library/archive.py` ו-`server/system/silent_tasks.py` חוזרים לבסיס: אין שורת `touch cleanup`,
והטסטים נופלים על ה-assert של השורה (בייטים/קבצים/removed), לא על ייבוא.
"""

from __future__ import annotations

import logging
import re
import types

import pytest

pytest.importorskip("fastapi")

from server import db                                      # noqa: E402
from server.core import cleanup                            # noqa: E402
from server.library import archive                         # noqa: E402
from server.system import silent_tasks                     # noqa: E402

MAC = "aa:bb:cc:00:00:31"


def _touch_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.name == "imagesrv.touch" and r.getMessage().startswith("touch cleanup:")]


def _one(caplog) -> str:
    lines = _touch_lines(caplog)
    assert len(lines) == 1, f"expected one `touch cleanup` line, got {lines}"
    return lines[0]


def _fill(folder, sizes=(10, 25)):
    folder.mkdir(parents=True)
    for i, n in enumerate(sizes):
        (folder / f"p{i}.pcl.zst").write_bytes(b"x" * n)


def _not_deleting(monkeypatch):
    monkeypatch.setattr(cleanup, "shutil", types.SimpleNamespace(rmtree=lambda *a, **k: None))


# --- archive._clear -----------------------------------------------------------------------------------------------------


def test_the_import_staging_delete_says_how_many_bytes_files_and_how_long(tmp_path, caplog):
    staging = tmp_path / ".import-ab12"
    _fill(staging)
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        archive._clear(staging)
    assert not staging.exists()
    line = _one(caplog)
    assert re.search(r"ms=\d+ ", line), line
    assert "bytes=35 files=2 removed=true what=import staging" in line, line


def test_an_import_staging_that_stays_is_measured_as_not_removed_and_warned(tmp_path, caplog, monkeypatch):
    staging = tmp_path / ".import-ab12"
    _fill(staging, (7,))
    _not_deleting(monkeypatch)
    with caplog.at_level(logging.INFO):
        archive._clear(staging)
    assert staging.exists()
    line = _one(caplog)
    assert "bytes=7 files=1 removed=false" in line, line
    assert "import staging left behind at" in caplog.text, caplog.text


# --- silent_tasks._drop_staging -----------------------------------------------------------------------------------------


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _row(conn, task_id="tsk_meas"):
    return conn.execute("SELECT ? AS id, ? AS mac, 'capture' AS type, '' AS updated_at", (task_id, MAC)).fetchone()


def test_a_silent_captures_staging_delete_says_how_many_bytes_files_and_how_long(conn, tmp_path, caplog):
    folder = silent_tasks.staging_dir(tmp_path, "tsk_meas")
    _fill(folder, (100, 5, 1))
    with caplog.at_level(logging.INFO, logger="imagesrv.touch"):
        silent_tasks._drop_staging(conn, tmp_path, _row(conn))
    assert not folder.exists()
    line = _one(caplog)
    assert re.search(r"ms=\d+ ", line), line
    assert "bytes=106 files=3 removed=true what=silent capture staging of tsk_meas" in line, line


def test_a_silent_captures_staging_that_cannot_be_deleted_is_measured_and_still_journaled(conn, tmp_path, caplog, monkeypatch):
    folder = silent_tasks.staging_dir(tmp_path, "tsk_meas")
    _fill(folder, (40,))

    def locked(path, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(silent_tasks.shutil, "rmtree", locked)
    with caplog.at_level(logging.INFO):
        silent_tasks._drop_staging(conn, tmp_path, _row(conn))
    line = _one(caplog)
    assert "bytes=40 files=1 removed=false what=silent capture staging of tsk_meas" in line, line
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'capture_staging_delete_failed'").fetchone()[0] == 1


def test_a_staging_that_was_never_there_writes_no_measurement(conn, tmp_path, caplog):
    with caplog.at_level(logging.INFO):
        silent_tasks._drop_staging(conn, tmp_path, _row(conn))
    assert _touch_lines(caplog) == []
