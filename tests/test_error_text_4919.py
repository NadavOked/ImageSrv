"""#4919: טקסט חריגה גולמי לא מגיע למפעיל ולא ליומן האירועים -- ההמשך של #3091/#4890.

אותה הכרעה (#595, ``SECURITY.md``): המפעיל, יומן האירועים ו-``status.error`` מקבלים משפט
שלנו שמסתיים ב"הפרטים ביומן השרת"; הטקסט הגולמי (stderr, sqlite, OSError) הולך ל-``log``.
כל טסט בודק שלושה דברים, כמו ב-``test_error_text_3021_3091.py``: הגולמי **לא** בתשובה/ביומן,
הוא **כן** ב-log, והכישלון עצמו נשאר גלוי (עיקרון 5).
"""

from __future__ import annotations

import asyncio
import errno
import json
import os
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.db import connect, set_setting

SECRET = "/var/lib/imagesrv/fake-secret-path"
RAW = "fake-strerror"
TAIL = "הפרטים ביומן השרת"
BOOT_A = "11111111-2222-3333-4444-555555555555"
BOOT_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def os_error(code: int = errno.EACCES) -> OSError:
    return OSError(code, RAW, SECRET)


def logged(caplog) -> str:
    return "\n".join(r.getMessage() for r in caplog.records)


def clean(text) -> bool:
    text = json.dumps(text, ensure_ascii=False) if not isinstance(text, str) else text
    return SECRET not in text and RAW not in text


def journal_details(conn, event: str) -> list[str]:
    return [r["detail"] or "" for r in conn.execute(
        "SELECT detail FROM journal WHERE event = ? ORDER BY id", (event,))]


# --- (1)+(2) server/storage/disks.py -- "הוסף כונן" ------------------------------------------

def _add_disk(tmp_path, fake):
    from test_add_disk_1988 import BLANK

    from server.storage import disks

    conn = connect(tmp_path / "imagesrv.db")
    with pytest.raises(disks.AddDiskError) as caught:
        disks.add_disk(conn, fake.as_dict(), tmp_path / "data", device=BLANK["device"],
                       serial=BLANK["serial"], size_bytes=BLANK["size_bytes"], name="big-disk",
                       user="noc")
    return conn, caught.value


def test_an_unexpected_failure_while_adding_a_disk_is_our_sentence(tmp_path, monkeypatch, caplog):
    from test_add_disk_1988 import DiskFake

    from server.storage import disks
    caplog.set_level("WARNING", logger="imagesrv.storage_disks")

    def boom(*_a, **_k):
        raise RuntimeError(f"{RAW} {SECRET}")
    monkeypatch.setattr(disks, "_insert", boom)

    conn, exc = _add_disk(tmp_path, DiskFake())
    assert exc.status == 500                                                  # הכישלון גלוי
    assert TAIL in exc.message and clean(exc.message) and clean(exc.en), (exc.message, exc.en)
    rows = journal_details(conn, "storage_disk_add_failed")
    assert len(rows) == 1 and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in caplog.text and SECRET in caplog.text                      # log.exception: ב-traceback


def test_an_images_folder_that_was_not_created_is_our_sentence(tmp_path, monkeypatch, caplog):
    from test_add_disk_1988 import DiskFake

    from server.storage import disks
    caplog.set_level("WARNING", logger="imagesrv.storage_disks")

    class NoImages(type(Path())):
        def mkdir(self, *args, **kwargs):
            if self.name == "images":
                raise os_error()
            return super().mkdir(*args, **kwargs)
    monkeypatch.setattr(disks, "Path", NoImages)

    conn, exc = _add_disk(tmp_path, DiskFake())
    assert exc.status == 409 and "images/" in exc.message                    # הכישלון גלוי
    assert TAIL in exc.message and clean(exc.message), exc.message
    rows = journal_details(conn, "storage_disk_add_failed")
    assert len(rows) == 1 and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in logged(caplog) and SECRET in logged(caplog)


# --- (3) server/update.py -- שיגור server-upgrade.sh ----------------------------------------

def _launch(tmp_path, err):
    from server import update
    conn = connect(tmp_path / "imagesrv.db")
    hooks = {"describe": lambda _repo: "v0.24.0", "head": lambda _repo: None,
             "run_upgrade": lambda _repo, _tag: (False, err)}
    return conn, update, hooks


def test_an_upgrade_that_did_not_launch_is_our_sentence(tmp_path, caplog):
    caplog.set_level("WARNING", logger="imagesrv.update")
    conn, update, hooks = _launch(tmp_path, f"Failed to start transient service: {RAW} {SECRET}")
    with pytest.raises(update.UpgradeLaunchError) as caught:
        update._apply_in_background(conn, hooks, tmp_path, "v0.25.0", "noc")
    said = str(caught.value)                                                  # -> HTTPException(500, said)
    assert TAIL in said and clean(said), said
    status = update.get_status(conn)
    assert status["state"] == "failed" and TAIL in status["error"] and clean(status), status
    rows = journal_details(conn, "update_apply_failed")
    assert len(rows) == 1 and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in logged(caplog) and SECRET in logged(caplog)


def test_an_upgrade_unit_that_already_runs_is_our_sentence(tmp_path, caplog):
    caplog.set_level("WARNING", logger="imagesrv.update")
    err = f"Unit imagesrv-upgrade.service was already loaded or has a fragment file. {RAW} {SECRET}"
    conn, update, hooks = _launch(tmp_path, err)
    assert update._apply_in_background(conn, hooks, tmp_path, "v0.25.0", "noc") is False
    rows = journal_details(conn, "update_apply_busy")
    assert len(rows) == 1 and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in logged(caplog)


def test_a_missing_tool_is_still_named_to_the_operator(tmp_path):
    """``_NOT_INSTALLED`` הוא משפט שלנו (#1185) -- הוא נשאר מול המפעיל."""
    from server.update import _NOT_INSTALLED
    conn, update, hooks = _launch(tmp_path, f"systemd-run {_NOT_INSTALLED} — (#1185)")
    with pytest.raises(update.UpgradeLaunchError) as caught:
        update._apply_in_background(conn, hooks, tmp_path, "v0.25.0", "noc")
    assert update._NOT_INSTALLED in str(caught.value)


# --- (4) server/rounds/ledger.py -- מזהה אתחול שלא נרשם ----------------------------------------

def test_a_boot_id_that_was_not_recorded_is_our_sentence(tmp_path, monkeypatch, caplog):
    import sqlite3

    from server.rounds import ledger
    caplog.set_level("WARNING", logger="imagesrv.ledger")
    conn = connect(tmp_path / "imagesrv.db")
    mac = "aa:bb:cc:00:49:19"
    conn.execute("INSERT INTO net_devices (mac) VALUES (?)", (mac,))
    conn.commit()
    ledger.note_boot(conn, mac, BOOT_A)
    assert ledger.boot_of(conn, mac) == BOOT_A

    def locked(_conn):
        raise sqlite3.OperationalError(f"{RAW} {SECRET}")
    monkeypatch.setattr(ledger, "writing", locked)

    ledger.note_boot(conn, mac, BOOT_B)
    assert ledger.boot_of(conn, mac) == BOOT_A                               # באמת לא נרשם
    rows = journal_details(conn, "boot_id_not_recorded")
    assert len(rows) == 1 and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in logged(caplog) or RAW in caplog.text


# --- (5)+(6) server/system/housekeeping.py -- ניקוי יומי ---------------------------------------

NOW = datetime(2026, 12, 9, 3, 0)


def test_a_table_that_could_not_be_purged_is_our_sentence(tmp_path, caplog):
    from server.system import housekeeping
    caplog.set_level("WARNING", logger="imagesrv.housekeeping")
    conn = connect(tmp_path / "imagesrv.db")
    conn.execute("DROP TABLE nic_history")                                   # sqlite: "no such table: ..."
    conn.commit()

    result = housekeeping.purge_tables(conn, NOW)
    assert "nic_history" in result["failed"]                                 # הכישלון גלוי
    assert "no such table" not in json.dumps(result["failed"]), result["failed"]
    rows = journal_details(conn, "retention_failed")
    assert len(rows) == 1 and "nic_history" in rows[0] and TAIL in rows[0], rows
    assert "no such table" not in rows[0], rows
    assert "no such table" in logged(caplog)


def test_library_roots_that_could_not_be_read_are_our_sentence(tmp_path, caplog):
    from server.system import housekeeping
    caplog.set_level("WARNING", logger="imagesrv.housekeeping")
    conn = connect(tmp_path / "imagesrv.db")

    def roots():
        raise os_error(errno.ENOENT)

    housekeeping.run(conn, roots, NOW)
    rows = [r for r in journal_details(conn, "retention_failed") if "שורשי הספרייה" in r]
    assert len(rows) == 1 and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in logged(caplog) and SECRET in logged(caplog)


def test_work_areas_that_could_not_be_swept_are_our_sentence(tmp_path, monkeypatch, caplog):
    from server.system import housekeeping
    caplog.set_level("WARNING", logger="imagesrv.housekeeping")
    conn = connect(tmp_path / "imagesrv.db")
    root = tmp_path / "library"
    root.mkdir()

    def sweep(*_a, **_k):
        raise os_error()
    monkeypatch.setattr(housekeeping.work_areas, "sweep", sweep)

    housekeeping.run(conn, lambda: [root], NOW)
    rows = [r for r in journal_details(conn, "retention_failed") if "אזורי העבודה" in r]
    assert len(rows) == 1 and str(root) in rows[0] and TAIL in rows[0] and clean(rows[0]), rows
    assert RAW in logged(caplog) and SECRET in logged(caplog)


# --- (7) server/auto_reboot.py -- הפעלה מחדש מתוזמנת --------------------------------------------

def _scheduler(tmp_path, hook):
    from server import auto_reboot
    conn = connect(tmp_path / "imagesrv.db")
    set_setting(conn, "auto_reboot", "daily")
    set_setting(conn, "auto_reboot_time", "03:00")
    rt = SimpleNamespace(conn=conn, data_dir=tmp_path, vmupdate=None)
    return conn, auto_reboot, auto_reboot.Scheduler(rt, hook, lambda: NOW)


def test_a_reboot_that_failed_is_our_sentence(tmp_path, monkeypatch, caplog):
    import subprocess
    caplog.set_level("WARNING", logger="imagesrv.auto_reboot")

    def reboot():
        raise subprocess.CalledProcessError(1, ["systemctl", "reboot"], stderr=f"{RAW} {SECRET}")
    conn, auto_reboot, job = _scheduler(tmp_path, reboot)
    monkeypatch.setattr(auto_reboot, "busy_reason", lambda rt: None)

    assert job.tick() == "failed"                                             # הכישלון גלוי
    rows = journal_details(conn, "auto_reboot")
    assert rows == [f"נכשל — CalledProcessError. {TAIL}"], rows
    assert "CalledProcessError" in logged(caplog)


def test_a_busy_check_that_raised_is_our_sentence(tmp_path, monkeypatch, caplog):
    caplog.set_level("WARNING", logger="imagesrv.auto_reboot")
    conn, auto_reboot, job = _scheduler(tmp_path, lambda: None)

    def broken(_rt):
        raise os_error()
    monkeypatch.setattr(auto_reboot, "busy_reason", broken)

    assert job.tick() == "deferred"
    rows = journal_details(conn, "auto_reboot")
    assert rows[0] == f"תקלה: PermissionError. {TAIL}" and all(clean(r) for r in rows), rows
    assert RAW in logged(caplog) and SECRET in logged(caplog)


def test_a_scheduler_loop_failure_is_our_sentence(tmp_path, monkeypatch, caplog):
    from server import auto_reboot
    caplog.set_level("WARNING", logger="imagesrv.auto_reboot")
    conn = connect(tmp_path / "imagesrv.db")
    rt = SimpleNamespace(conn=conn, data_dir=tmp_path, vmupdate=None)
    calls = []

    def tick(_self):
        calls.append(1)
        if len(calls) == 1:
            raise os_error()
        raise asyncio.CancelledError
    monkeypatch.setattr(auto_reboot.Scheduler, "tick", tick)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(auto_reboot.run(rt, interval=0))
    assert journal_details(conn, "auto_reboot") == [f"תקלה: PermissionError. {TAIL}"]
    assert RAW in logged(caplog) and SECRET in logged(caplog)


# --- (8) server/app_net.py -- כתיבה מחדש של חומת האש אחרי שדרוג --------------------------------

def test_a_firewall_rewrite_that_raised_is_our_sentence(tmp_path, caplog):
    from server.app_net import _rewrite_stale_firewall
    caplog.set_level("WARNING", logger="imagesrv.app")
    conn = connect(tmp_path / "imagesrv.db")

    def boom(_nic):
        raise os_error(errno.ENOENT)
    ctx = SimpleNamespace(nic_services=SimpleNamespace(hooks={"firewall": boom}))

    _rewrite_stale_firewall(ctx, conn, {"firewall_stale": lambda: "old conf"})
    rows = journal_details(conn, "firewall_rewrite_failed")
    assert rows == [f"old conf — FileNotFoundError. {TAIL}"], rows
    assert journal_details(conn, "firewall_rewritten") == []
    assert RAW in logged(caplog) and SECRET in logged(caplog)


# --- (9) server/system/silent_tasks.py -- אזור ביניים שלא נמחק ----------------------------------

def test_a_staging_area_that_was_not_deleted_is_our_sentence(tmp_path, monkeypatch, caplog):
    from server.core.tasks import staging_dir
    from server.system import silent_tasks
    caplog.set_level("WARNING", logger="imagesrv.silent_tasks")
    conn = connect(tmp_path / "imagesrv.db")
    folder = staging_dir(tmp_path, "tsk_4919")
    folder.mkdir(parents=True)
    (folder / "part.bin").write_bytes(b"x")
    row = conn.execute("SELECT 'tsk_4919' AS id, 'aa:bb:cc:00:49:19' AS mac").fetchone()

    def locked(*_a, **_k):
        raise PermissionError(errno.EACCES, RAW, SECRET)
    monkeypatch.setattr(silent_tasks.shutil, "rmtree", locked)

    silent_tasks._drop_staging(conn, tmp_path, row)
    rows = journal_details(conn, "capture_staging_delete_failed")
    assert len(rows) == 1 and "tsk_4919" in rows[0] and str(folder) in rows[0], rows   # נתיב שלנו מותר
    assert "PermissionError" in rows[0] and TAIL in rows[0] and clean(rows[0]), rows
    assert os.path.exists(folder)                                            # הכשל אמיתי
    assert RAW in logged(caplog) and SECRET in logged(caplog)
