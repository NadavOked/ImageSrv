"""#2531 -- the error branches of the two leaves the backup cluster moved out (codecov/patch of PR #4869).

`sysfs_same_disk` and `backup_state` moved unchanged, and the tests of `backup_target` (1956/2916) walk their
happy paths. What no test reached: a stored target that is not JSON, a `slaves/` that cannot be listed, a slave
that cannot be resolved, and a path that cannot be stat-ed. Each one is "not read" and must say so (principle 5):
`None` for the disk question, no stored target for the setting -- never "another disk", never "fine".
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from server import db
from server.system import backup_state, sysfs_same_disk

posix = pytest.mark.skipif(os.name == "nt", reason="symlinks and os.makedev: the server is Linux")


def _sys_with_lvm(root: Path, slave_target: Path | None) -> Path:
    """sda1 (8:1) and dm-0 (253:0) whose only slave is `slave_target` (None = the slave link dangles)."""
    devices = root / "devices"
    (devices / "sda" / "sda1").mkdir(parents=True)
    (devices / "sda" / "sda1" / "partition").write_text("1\n", encoding="utf-8")
    (devices / "dm-0" / "slaves").mkdir(parents=True)
    os.symlink(slave_target if slave_target else devices / "gone", devices / "dm-0" / "slaves" / "slave0")
    block = root / "dev" / "block"
    block.mkdir(parents=True)
    os.symlink(devices / "sda" / "sda1", block / "8:1")
    os.symlink(devices / "dm-0", block / "253:0")
    return root


@posix
def test_a_slave_that_cannot_be_resolved_is_not_read_not_another_disk(tmp_path):
    sys_root = _sys_with_lvm(tmp_path / "sys", None)                  # dm-0's slave points at nothing
    assert sysfs_same_disk._disks(os.makedev(253, 0), sys_root) == set()
    assert sysfs_same_disk.same_disk_devs(os.makedev(253, 0), os.makedev(8, 1), sys_root) is None


@posix
def test_the_same_layout_with_a_resolvable_slave_is_read(tmp_path):
    """The control of the test above: only the dangling link differs, and the answer is True, not None."""
    sys_root = _sys_with_lvm(tmp_path / "sys", tmp_path / "sys" / "devices" / "sda" / "sda1")
    assert sysfs_same_disk._disks(os.makedev(253, 0), sys_root) == {"sda"}
    assert sysfs_same_disk.same_disk_devs(os.makedev(253, 0), os.makedev(8, 1), sys_root) is True


@posix
def test_slaves_that_cannot_be_listed_are_not_read(tmp_path, monkeypatch):
    sys_root = _sys_with_lvm(tmp_path / "sys", tmp_path / "sys" / "devices" / "sda" / "sda1")
    slaves = (sys_root / "devices" / "dm-0" / "slaves").resolve()
    real = Path.iterdir

    def refuse(self):
        if self == slaves:
            raise PermissionError(13, "denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "iterdir", refuse)
    assert sysfs_same_disk._whole(slaves.parent, 0) == set()
    assert sysfs_same_disk.same_disk_devs(os.makedev(253, 0), os.makedev(8, 1), sys_root) is None


def test_a_path_that_cannot_be_stat_ed_is_not_checked_and_a_real_one_is(tmp_path):
    assert sysfs_same_disk.same_disk(tmp_path / "missing", tmp_path) is None
    assert sysfs_same_disk.same_disk(tmp_path, tmp_path / "missing") is None
    assert sysfs_same_disk.same_disk(tmp_path, tmp_path) is True      # one device: no sysfs needed


def test_a_stored_target_that_is_not_json_is_not_a_stored_target(tmp_path):
    conn = db.connect(tmp_path / "imagesrv.db")
    db.set_setting(conn, backup_state.DEST_SETTING, "/mnt/usb")
    db.set_setting(conn, backup_state.TARGET_SETTING, "{not json")
    assert backup_state._stored(conn) is None
    # the folder the operator chose before #1956 still stands, and it is "not checked", not "fine"
    assert backup_state.load(conn) == {"type": "local", "path": "/mnt/usb", "same_disk": None, "dest": "/mnt/usb"}
    assert backup_state.disk_warning(backup_state.load(conn)) == backup_state.NOT_CHECKED


def test_a_stored_target_that_is_json_but_not_an_object_is_not_a_stored_target(tmp_path):
    conn = db.connect(tmp_path / "imagesrv.db")
    db.set_setting(conn, backup_state.TARGET_SETTING, "[1, 2]")
    assert backup_state._stored(conn) is None
    db.set_setting(conn, backup_state.TARGET_SETTING, '{"type": "local", "path": "/mnt/usb", "same_disk": false}')
    assert backup_state._stored(conn) == {"type": "local", "path": "/mnt/usb", "same_disk": False}
