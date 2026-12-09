"""#2531 (מקבץ הגיבוי): `backup_job` ו-`backup_target` אינם מייבאים זה את זה בכיוון חוזר, גם לא בתוך פונקציה.

`backup_target` צריך את הקבועים והמדיניות של `backup_job` (ייבוא ברמת המודול), ו-`backup_job` ייבא ממנו בתוך פונקציות שני דברים: את בדיקת
"אותו דיסק" (`_require_other_disk`) ואת הקריאה והאזהרה של היעד (`health_check`). זה המעגל ש-CodeQL ספר (`py/cyclic-import`). שני הדברים עברו
למודולי עלה, `sysfs_same_disk` ו-`backup_state`, ושני הצדדים קוראים אותם משם. אין שינוי התנהגות: אותו קוד, אותן תשובות.

Negative control: see the PR body -- `backup_job.py` and `backup_target.py` back to main (the two leaves are new files and are kept).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from server.system import backup_job, backup_state, backup_target, sysfs_same_disk

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ROOT / "server" / "system"


def _imports(name: str) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse((SYSTEM / name).read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
    return found


def test_backup_job_does_not_import_backup_target_anywhere():
    assert not {i for i in _imports("backup_job.py") if "backup_target" in i}


@pytest.mark.parametrize("leaf", ["sysfs_same_disk.py", "backup_state.py"])
def test_the_leaves_import_neither_the_job_nor_the_target(leaf):
    assert not {i for i in _imports(leaf) if "backup_job" in i or "backup_target" in i}


def test_the_sysfs_leaf_imports_nothing_from_the_server():
    assert not {i for i in _imports("sysfs_same_disk.py") if i.split(".")[0] == "server"}


def test_every_name_that_moved_is_still_there_and_is_the_leafs_object():
    for name in ("same_disk", "same_disk_devs"):
        assert getattr(backup_target, name) is getattr(sysfs_same_disk, name)
    for name in ("load", "disk_warning", "legacy_display", "KIND_LABELS", "SAME_DISK", "NOT_CHECKED", "LEFTOVER", "_stored"):
        assert getattr(backup_target, name) is getattr(backup_state, name)
    assert backup_job.load is backup_state.load and backup_job.disk_warning is backup_state.disk_warning
    assert backup_job.same_disk is sysfs_same_disk.same_disk
    # the settings keep their keys, under the names the job always had
    assert (backup_job.SETTING, backup_job.TARGET_SETTING, backup_job.LEGACY_KINDS) == ("backup_dest", "backup_target", ("smb", "nfs"))
    assert backup_target.SETTING == "backup_target"


@pytest.mark.parametrize("target, warning", [
    ({"type": "default"}, backup_state.SAME_DISK),
    ({"type": "local", "same_disk": True}, backup_state.SAME_DISK),
    ({"type": "local", "same_disk": None}, backup_state.NOT_CHECKED),
    ({"type": "local", "same_disk": False}, None),
])
def test_the_orange_warning_is_what_it_was(target, warning):
    assert backup_state.disk_warning(target) == warning


def test_a_removed_network_target_is_still_warned_about_by_name():
    legacy = {"type": "smb", "server": "10.44.10.20", "share": "dbbackup"}
    text = backup_state.disk_warning({"type": "default", "legacy": legacy})
    assert text and "SMB" in text and "//10.44.10.20/dbbackup" in text and "הוסר" in text


@pytest.mark.parametrize("verdict, refused", [(True, True), (None, True), (False, False)])
def test_the_backup_asks_the_leaf_and_refuses_unless_the_folder_is_on_another_disk(tmp_path, monkeypatch, verdict, refused):
    """The refusal the 2574 tests hold, asked through the leaf: same disk -> refused, not read -> refused (principle 5), another -> goes on."""
    dest, data = tmp_path / "usb", tmp_path / "data"
    dest.mkdir()
    data.mkdir()
    monkeypatch.setattr(backup_job, "same_disk", lambda path, data_dir: verdict)
    if refused:
        with pytest.raises(backup_job.BackupError):
            backup_job._require_other_disk(dest, data)
    else:
        backup_job._require_other_disk(dest, data)
