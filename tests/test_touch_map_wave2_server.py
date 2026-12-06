"""מפת המגע, גל 2 (#3118, #3125, #3126) -- השרת: נקודות מגע שנמדדות, ובליעה שנאמרת.

"נמדד" = ערך (משך, בתים, מונה, קוד) בשורת ``touch <מה>: ...`` של הלוגר ``imagesrv.touch``,
שהוא הלוגר היחיד בשרת שגלוי ב-journal (ל-``imagesrv.*`` אין הגדרת לוגינג, ו-``log.info`` של
כל השאר נשמט -- ראו ``server/core/touch.py``). כל טסט כאן קורא את השורה שנרשמה, לא את
קוד היציאה.

* A-DSK-17/18/22/23: ``remove_tree`` (staging של קליטה, ``disk.raw`` של עדכון VM).
* A-DSK-01/03/06: ``_run`` של מיקומי האחסון (sgdisk, udevadm, iscsiadm ...).
* A-DSK-03/07: ההמתנה ל-by-path ול-מחיצה, ו-OSError של by-path שאינו "אין LUN".
* A-DSK-09/10: "הוסף כונן" -- umount שנכשל נאמר, נעילה שהתיישנה נאמרת, משך הנעילה.
* A-DSK-24: סחיפת אזורי עבודה. A-DSK-31 ו-C-DSK-15: גיבוי המסד (בייטים שנמחקו, ms).
* A-NET-04/15/17/19/23/26/28/30/34/35 ו-C-NET-07: הרשת.
"""

from __future__ import annotations

import io
import logging
import os
import subprocess
import time
import urllib.error
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.core import cleanup, touch
from server.db import connect

TOUCH = "imagesrv.touch"


def touched(caplog, name: str) -> list[str]:
    """שורות ``touch <name>:`` שנרשמו."""
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


def one(caplog, name: str) -> str:
    """השורה היחידה ``touch <name>:`` -- ואם אין, הודעה שאומרת שלא נכתבה (ולא IndexError)."""
    lines = touched(caplog, name)
    assert len(lines) == 1, f"expected exactly one 'touch {name}:' line, got {len(lines)}: {caplog.text!r}"
    return lines[0]


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


# --- ה-helper עצמו ---------------------------------------------------------------------


def test_the_touch_line_reaches_stderr_once_through_the_one_server_handler(capsys):
    """לוגר ``imagesrv.touch`` אינו נושא handler (#3157): ``serverlog.configure`` מגדיר את ה-root,
    והשורה מגיעה ל-stderr -- ופעם אחת בלבד."""
    from server.system import serverlog
    serverlog.configure()
    touch.note("probe", time.monotonic(), k="v")
    err = capsys.readouterr().err
    assert err.count("touch probe: ms=") == 1 and " k=v" in err, err


def test_a_duration_that_was_not_measured_is_unknown_not_zero(seen):
    touch.note("probe", None)
    assert touched(seen, "probe") == ["touch probe: ms=unknown"]


def test_a_failure_inside_timed_is_written_and_still_raised(seen):
    with pytest.raises(ValueError):
        with touch.timed("probe", dev="sda"):
            raise ValueError("boom")
    line = one(seen, "probe")
    assert "failed=ValueError" in line and "dev=sda" in line, line


def test_a_hot_path_meter_writes_one_line_per_window_with_the_failures_counted(seen):
    now = [1000.0]
    meter = touch.Meter("hot", every_s=60, clock=lambda: now[0])
    for failed in (False, True, False):
        started = now[0]
        now[0] += 0.5
        meter.add(started, failed=failed)
    assert touched(seen, "hot") == []                           # עוד בתוך החלון
    started = now[0]
    now[0] += 60
    meter.add(started)
    line = one(seen, "hot")
    assert "calls=4 failed=1" in line and "window_s=61" in line and "ms_max=60000" in line, line


# --- A-DSK-17/18/22/23: remove_tree ----------------------------------------------------


def test_a_removed_tree_says_how_many_bytes_went_and_how_long(seen, tmp_path):
    (tmp_path / "w" / "sub").mkdir(parents=True)
    (tmp_path / "w" / "disk.raw").write_bytes(b"x" * 5000)
    (tmp_path / "w" / "sub" / "f").write_bytes(b"y" * 7)
    assert cleanup.remove_tree(tmp_path / "w", "VM save leftover") is True
    line = one(seen, "cleanup")
    assert "bytes=5007 files=2 removed=true what=VM save leftover" in line and "ms=" in line, line


def test_a_tree_that_stays_is_measured_and_says_removed_false(seen, tmp_path, monkeypatch):
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "f").write_bytes(b"x" * 10)
    monkeypatch.setattr(cleanup.shutil, "rmtree", lambda path, onexc=None, **_kw: None)
    assert cleanup.remove_tree(tmp_path / "w", "capture staging of t1") is False
    line = one(seen, "cleanup")
    assert "bytes=10 files=1 removed=false" in line, line


def test_a_tree_that_was_not_there_is_zero_bytes_not_unknown(seen, tmp_path):
    assert cleanup.remove_tree(tmp_path / "never", "x") is True
    line = one(seen, "cleanup")
    assert "bytes=0 files=0 removed=true" in line, line


def test_a_tree_whose_size_could_not_be_read_says_unknown(seen, tmp_path, monkeypatch):
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "f").write_bytes(b"x")

    class OsWithoutWalk:
        """`os` as ``cleanup`` sees it, with ``walk`` denied. Not ``os.walk`` itself: ``shutil.rmtree`` walks with it too
        on Windows, and a denied walk there fails the deletion and not the size read this test is about (#4642)."""

        def __getattr__(self, name):
            return getattr(os, name)

        @staticmethod
        def walk(path, onerror=None, **_kw):
            raise PermissionError(13, "denied")

    monkeypatch.setattr(cleanup, "os", OsWithoutWalk())
    assert cleanup.remove_tree(tmp_path / "w", "x") is True            # the size was unreadable, the deletion was not
    assert not (tmp_path / "w").exists()
    line = one(seen, "cleanup")
    assert "bytes=unknown files=unknown" in line, line


# --- A-DSK-01/03/06/07: מיקומי האחסון --------------------------------------------------


def test_every_storage_tool_is_timed_by_name_and_never_by_its_command_line(seen, monkeypatch):
    from server.storage import locations as sl

    monkeypatch.setattr(sl.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 5, "", "boom"))
    result = sl._run(["iscsiadm", "-m", "node", "-v", "CHAP-SECRET-123"])
    assert result.status == sl.FAILED
    line = one(seen, "storage")
    assert "tool=iscsiadm status=failed rc=5" in line and "ms=" in line, line
    assert "CHAP-SECRET-123" not in seen.text, seen.text

    seen.clear()
    monkeypatch.setattr(sl.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "out", ""))
    sl._run(["sgdisk", "--zap-all", "/dev/sdz"])
    line = one(seen, "storage")
    assert "tool=sgdisk status=ok rc=0" in line, line


def test_a_missing_storage_tool_is_unchecked_and_has_no_made_up_exit_code(seen, monkeypatch):
    from server.storage import locations as sl

    def absent(cmd, **kw):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(sl.subprocess, "run", absent)
    assert sl._run(["udevadm", "settle"]).status == sl.UNCHECKED
    line = one(seen, "storage")
    assert "tool=udevadm status=unchecked" in line and "rc=" not in line, line


class _FakeBypathDir:
    def __init__(self, error: OSError | None, names=()):
        self.error, self.names = error, names

    def is_dir(self):
        return True

    def iterdir(self):
        if self.error:
            raise self.error
        return iter(self.names)

    def as_posix(self):
        return "/dev/disk/by-path"


def test_an_unreadable_by_path_is_not_called_no_lun(caplog, monkeypatch):
    """A-DSK-07: ``OSError`` מ-``iterdir`` הוחזר "" -- בדיוק כמו "ה-LUN לא הופיע". ההחזרה
    נשארת (הפולינג ממשיך), אבל הסיבה האמיתית ביומן."""
    from server.storage import locations as sl

    real = sl.Path
    monkeypatch.setattr(sl, "Path", lambda p: _FakeBypathDir(PermissionError(13, "denied"))
                        if p == "/dev/disk/by-path" else real(p))
    with caplog.at_level(logging.WARNING):
        assert sl._iscsi_by_path("10.0.0.5:3260", "iqn.2005-10.org.freenas.ctl:images") == ""
    assert "could not be read" in caplog.text and "denied" in caplog.text and "not proven" in caplog.text, caplog.text


def test_a_by_path_that_is_readable_and_empty_says_nothing_about_a_read_failure(caplog, monkeypatch):
    from server.storage import locations as sl

    real = sl.Path
    monkeypatch.setattr(sl, "Path", lambda p: _FakeBypathDir(None) if p == "/dev/disk/by-path" else real(p))
    with caplog.at_level(logging.WARNING):
        assert sl._iscsi_by_path("10.0.0.5:3260", "iqn.x:y") == ""
    assert "could not be read" not in caplog.text


def test_the_by_path_wait_says_how_long_it_waited_and_how_many_polls(seen, monkeypatch):
    from server.storage import locations as sl

    monkeypatch.setattr(sl, "_run", lambda *a, **k: sl.HookResult(sl.OK, payload={}))
    answers = iter(["", "", "/dev/disk/by-path/ip-x-iscsi-y-lun-0"])
    monkeypatch.setattr(sl, "_iscsi_by_path", lambda p, i: next(answers))
    monkeypatch.setattr(sl.time, "sleep", lambda s: None)
    assert sl._wait_iscsi_by_path("p", "i").endswith("lun-0")
    line = one(seen, "iscsi by-path wait")
    assert "appeared=true polls=3" in line, line


def test_a_by_path_that_never_appears_is_a_timed_no(seen, monkeypatch):
    from server.storage import locations as sl

    monkeypatch.setattr(sl, "_run", lambda *a, **k: sl.HookResult(sl.OK, payload={}))
    monkeypatch.setattr(sl, "_iscsi_by_path", lambda p, i: "")
    monkeypatch.setattr(sl, "ISCSI_BYPATH_WAIT_S", 0.0)
    assert sl._wait_iscsi_by_path("p", "i") == ""
    line = one(seen, "iscsi by-path wait")
    assert "appeared=false polls=1" in line, line


def test_the_partition_wait_after_sgdisk_is_timed(seen, tmp_path):
    from test_add_disk_1988 import _prepare_runner

    from server.storage import locations as sl

    run = _prepare_runner(tmp_path)
    assert sl.prepare_disk("/dev/sdb", "loc_x", run=run, sleep=lambda s: None).status == sl.OK
    line = one(seen, "partition wait")
    assert "appeared=true polls=1" in line, line


# --- A-DSK-09/10: "הוסף כונן" ----------------------------------------------------------


def _add(tmp_path, fake, **kw):
    from test_add_disk_1988 import BLANK

    from server.storage import disks

    conn = connect(tmp_path / "imagesrv.db")
    return disks.add_disk(conn, fake.as_dict(), tmp_path / "data", device=BLANK["device"],
                          serial=BLANK["serial"], size_bytes=BLANK["size_bytes"], name="big-disk",
                          user="noc", **kw)


def test_an_added_disk_says_how_long_the_lock_was_held_and_how_long_the_mount_took(seen, tmp_path):
    from test_add_disk_1988 import DiskFake

    row = _add(tmp_path, DiskFake())
    assert row["name"] == "big-disk"
    added = one(seen, "add disk")
    assert "added=true device=/dev/sdb" in added, added
    mounted = one(seen, "add disk mount")
    assert "status=ok" in mounted, mounted


def test_a_umount_that_failed_after_a_failed_add_is_said_not_lost_in_the_disk_was_disconnected(
        seen, caplog, tmp_path):
    from test_add_disk_1988 import FAILED, DiskFake, HookResult

    from server.storage import disks

    fake = DiskFake()
    fake.fstab_status = FAILED
    fake.umount = lambda target: HookResult(FAILED, "target is busy")
    with pytest.raises(disks.AddDiskError):
        _add(tmp_path, fake)
    assert "umount of" in caplog.text and "target is busy" in caplog.text, caplog.text
    assert "may stay mounted" in caplog.text
    um = one(seen, "add disk umount")
    assert "status=failed" in um, um
    added = one(seen, "add disk")
    assert "added=false" in added, added


def test_a_stale_add_lock_that_was_taken_over_is_said_with_its_age(caplog, tmp_path):
    import os

    from test_add_disk_1988 import DiskFake

    from server.storage import disks

    lock = tmp_path / "data" / disks.LOCK_NAME
    lock.parent.mkdir(parents=True)
    lock.write_text("4242", encoding="utf-8")
    old = time.time() - disks.LOCK_STALE_S - 60
    os.utime(lock, (old, old))
    with caplog.at_level(logging.WARNING):
        _add(tmp_path, DiskFake())
    assert "was stale and was removed" in caplog.text, caplog.text


# --- A-DSK-24: סחיפת אזורי עבודה ---------------------------------------------------------


def test_every_sweep_is_timed_and_counted_even_an_empty_one(seen, tmp_path):
    from test_work_areas import add_task, make_area

    from server.library.work_areas import sweep

    conn = connect(tmp_path / "imagesrv.db")
    root = tmp_path / "images"
    root.mkdir()
    sweep(conn, root)
    empty = one(seen, "work areas sweep")
    assert "swept=0 kept=0 freed_bytes=0 planned=0" in empty, empty
    seen.clear()
    add_task(conn, "tsk_0930", "failed")
    make_area(root, ".capture-tsk_0930", size=2048)
    sweep(conn, root)
    full = one(seen, "work areas sweep")
    assert "swept=1 kept=0 freed_bytes=2048 planned=1" in full, full


# --- A-DSK-31 / C-DSK-15: גיבוי המסד ----------------------------------------------------


def _one_box(tmp_path):
    from server import db

    data = tmp_path / "data"
    data.mkdir()
    conn = db.connect(data / "imagesrv.db")
    db.set_setting(conn, "marker", "x")
    return {"data": data, "conn": conn, "dest": data / "backups", "db": data / "backups" / "db"}


def test_a_backup_says_how_many_bytes_the_prune_freed_in_a_line_the_unit_keeps(tmp_path, bytes_are_gb, capsys):
    from test_backup_policy_1956 import FAR, MID, NEW, OLD, db_size, seed, status, tick

    from server import db

    one = _one_box(tmp_path)
    size = db_size(one)
    seed(one, {OLD: 1000, MID: 1000, NEW: 1000})
    db.set_setting(one["conn"], FAR, str(size + 2500))
    assert tick(one) == 0
    written = status(one)
    assert written["pruned"] == [OLD] and written["pruned_bytes"] == 1000, written
    assert isinstance(written["prune_ms"], int) and written["prune_ms"] >= 0
    out = capsys.readouterr().out
    assert "pruned 1 (1000 bytes," in out and " ms)" in out, out   # stdout: `LogLevelMax=notice` does not drop it


def test_a_backup_that_deleted_nothing_says_zero_bytes_not_nothing(tmp_path, bytes_are_gb, capsys):
    from test_backup_policy_1956 import FAR, OLD, db_size, seed, status, tick

    from server import db

    one = _one_box(tmp_path)
    seed(one, {OLD: 1000})
    db.set_setting(one["conn"], FAR, str(db_size(one) + 5000))
    assert tick(one) == 0
    assert status(one)["pruned_bytes"] == 0
    assert "pruned 0 (0 bytes," in capsys.readouterr().out


@pytest.fixture()
def bytes_are_gb(monkeypatch):
    from server.system import backup_job

    monkeypatch.setattr(backup_job, "GB", 1, raising=False)


# --- A-NET-19: ip addr -------------------------------------------------------------------


def test_an_ip_that_could_not_run_is_not_the_same_as_a_card_with_no_address(caplog, monkeypatch):
    from server.net import dhcp_host

    def broken(*a, **k):
        raise FileNotFoundError("ip")

    monkeypatch.setattr(dhcp_host.subprocess, "run", broken)
    with caplog.at_level(logging.WARNING):
        assert dhcp_host._addresses("eth1") == []                    # ההחזרה לא השתנתה
    assert "could not run" in caplog.text and "not proven" in caplog.text, caplog.text


def test_an_ip_that_answered_with_an_error_code_is_said_with_it(caplog, monkeypatch):
    from server.net import dhcp_host

    monkeypatch.setattr(dhcp_host.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", 'Device "eth9" does not exist.'))
    with caplog.at_level(logging.WARNING):
        assert dhcp_host._addresses("eth9") == []
    assert "rc=1" in caplog.text and "does not exist" in caplog.text, caplog.text


def test_ip_addr_calls_are_metered_not_logged_one_by_one(seen, monkeypatch):
    from server.net import dhcp_host

    now = [100.0]
    monkeypatch.setattr(dhcp_host, "_ADDR_METER", touch.Meter("ip addr", every_s=10, clock=lambda: now[0]))
    out = "2: eth1    inet 10.66.0.1/24 brd 10.66.0.255 scope global eth1\n"
    monkeypatch.setattr(dhcp_host.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, out, ""))
    for _ in range(3):
        assert dhcp_host._addresses("eth1") == ["10.66.0.1/24"]
    assert touched(seen, "ip addr") == []
    now[0] += 11
    dhcp_host._addresses("eth1")
    line = one(seen, "ip addr")
    assert "calls=4 failed=0" in line, line


# --- A-NET-15: WoL --------------------------------------------------------------------------


def test_a_wake_packet_says_how_many_bytes_the_kernel_took(seen):
    from test_wol import MAC1, FakeSocket

    from server.net.wol import broadcast_sender, magic_packet

    made = []

    def factory(family, type_):
        made.append(FakeSocket(family, type_))
        return made[-1]

    broadcast_sender(socket_factory=factory)(magic_packet(MAC1))
    line = one(seen, "wol send")
    assert "bytes=102 of=102 dev=route" in line, line


# --- A-NET-17: מאזין ה-DHCP הזר ---------------------------------------------------------------


def test_every_listening_slice_says_what_it_heard_and_what_the_kernel_dropped(seen, tmp_path):
    import test_rogue_dhcp_2442 as rd_tests

    clock = rd_tests.Clock()
    conn = connect(tmp_path / "imagesrv.db")
    watch, _ = rd_tests.make(conn, clock, [(rd_tests.reply_frame(), rd_tests.BROADCAST)], drops=3)
    rd_tests.run_step(watch)
    line = one(seen, "rogue dhcp slice")
    assert "dev=eth1 frames=1 sources=1 kernel_drops=3" in line, line


def test_a_slice_whose_drop_counter_could_not_be_read_says_unknown(seen, monkeypatch, tmp_path):
    import test_rogue_dhcp_2442 as rd_tests

    conn = connect(tmp_path / "imagesrv.db")
    watch, _ = rd_tests.make(conn, rd_tests.Clock(), [])
    monkeypatch.setattr(type(watch), "_read_drops", lambda self: None)
    rd_tests.run_step(watch)
    line = one(seen, "rogue dhcp slice")
    assert "frames=0 sources=0 kernel_drops=unknown" in line, line


# --- A-NET-26: ממסר המוניטור -----------------------------------------------------------------------


class _Frames:
    """קורא שמחזיר שתי מסגרות ואז EOF."""

    def __init__(self):
        self.left = [b"frame", b"frame2"]

    async def read(self, _n):
        return self.left.pop(0) if self.left else b""


def test_a_monitor_session_says_how_long_and_how_many_bytes_each_way(seen):
    from test_touch_map_swallows_server import _bridge, _Ws

    assert _bridge(_Ws(), _Frames()) == "machine"
    line = one(seen, "monitor relay")
    assert "outcome=machine bytes_up=0 bytes_down=11" in line and "ms=" in line, line


def test_the_monitor_failure_lines_are_info_and_never_reach_the_console_journal(caplog):
    """#3603: a machine that went off mid-view is routine. The line is written (INFO, journald), and
    serverlog's JournalBridge -- WARNING and above -- takes nothing from it."""
    import logging as _logging
    from test_touch_map_swallows_server import _bridge, _Reader, _Ws
    from server.system import serverlog

    bridge = serverlog.JournalBridge(None, start=False)
    root = _logging.getLogger()
    root.addHandler(bridge)
    try:
        with caplog.at_level(_logging.INFO, logger="imagesrv.monitor"):
            _bridge(_Ws(), _Reader(ConnectionResetError("reset by peer")))
    finally:
        root.removeHandler(bridge)
    rec = [r for r in caplog.records if "read from the machine failed" in r.getMessage()]
    assert rec and rec[0].levelno == _logging.INFO, caplog.text
    assert bridge._queue.empty(), "the monitor's failure line reached the console journal"


# --- A-NET-28: OAuth -------------------------------------------------------------------------------


class _Resp:
    def __init__(self, status, body):
        self.status, self._body = status, body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_an_oauth_token_request_says_the_code_and_the_duration_and_never_the_host_or_the_secret(seen, monkeypatch):
    from server.system import email_oauth

    monkeypatch.setattr(email_oauth.urllib.request, "urlopen",
                        lambda req, timeout=None: _Resp(200, b'{"access_token":"t"}'))
    status, body = email_oauth.http_post("https://idp.example.test/token", {"client_secret": "SECRET-1"})
    assert status == 200 and body == {"access_token": "t"}
    line = one(seen, "oauth token request")
    assert "status=200 bytes=20" in line, line
    assert "idp.example" not in seen.text and "SECRET-1" not in seen.text, seen.text


def test_an_oauth_4xx_and_an_oauth_network_failure_are_both_timed(seen, monkeypatch):
    from server.system import email_oauth

    def refuse(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b'{"error":"invalid_grant"}'))

    monkeypatch.setattr(email_oauth.urllib.request, "urlopen", refuse)
    assert email_oauth.http_post("https://idp.example.test/token", {})[0] == 400
    assert "status=400" in one(seen, "oauth token request")

    seen.clear()

    def down(req, timeout=None):
        raise urllib.error.URLError(OSError(101, "unreachable"))

    monkeypatch.setattr(email_oauth.urllib.request, "urlopen", down)
    with pytest.raises(email_oauth.OAuthError):
        email_oauth.http_post("https://idp.example.test/token", {})
    assert "failed=URLError" in one(seen, "oauth token request")


# --- A-NET-30: חתימת התג ------------------------------------------------------------------------------


def test_the_release_tag_check_says_signed_or_not_and_how_long(seen, monkeypatch):
    from server import update

    monkeypatch.setattr(update.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "signed: key\n", ""))
    assert update._verify_installed_tag("/opt/x", "v1.2.3") is True
    assert "tag=v1.2.3 ran=true rc=0 signed=true" in one(seen, "release tag verify")
    seen.clear()
    monkeypatch.setattr(update.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "unsigned\n", ""))
    assert update._verify_installed_tag("/opt/x", "v1.2.3") is False
    assert "ran=true rc=1 signed=false" in one(seen, "release tag verify")


def test_a_signature_check_that_could_not_run_is_not_called_unsigned(seen, caplog, monkeypatch):
    from server import update

    def broken(cmd, **kw):
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(update.subprocess, "run", broken)
    assert update._verify_installed_tag("/opt/x", "v1.2.3") is False    # ההחזרה לא השתנתה
    assert "could not run" in caplog.text and "not proven unsigned" in caplog.text, caplog.text
    assert "ran=false failed=FileNotFoundError" in one(seen, "release tag verify")


# --- A-NET-34: macvtap ------------------------------------------------------------------------------------


def test_macvtap_up_is_timed_with_its_verdict(seen, tmp_path):
    from test_vmnet_1468 import MAC, SHOWN, _ip, _sysfs

    from server.vm import vmnet

    sysfs, devdir = _sysfs(tmp_path)
    run, _calls = _ip(SHOWN)
    path, why = vmnet.macvtap_up("eth0", MAC, run=run, sysfs=sysfs, dev=devdir)
    assert why is None and path == devdir / "tap42"
    line = one(seen, "macvtap up")
    assert "ok=true lower=eth0" in line, line
    seen.clear()
    run, _calls = _ip(SHOWN, fail="add")
    path, why = vmnet.macvtap_up("eth0", MAC, run=run, sysfs=sysfs, dev=devdir)
    assert path is None
    assert "ok=false lower=eth0" in one(seen, "macvtap up")


def test_macvtap_up_does_not_write_a_bad_interface_name_into_the_line(seen):
    from server.vm import vmnet

    path, why = vmnet.macvtap_up("eth0; rm -rf /", "0a:1b:2c:3d:4e:5f")
    assert path is None and why
    line = one(seen, "macvtap up")
    assert "ok=false" in line and "rm" not in line, line


# --- C-NET-07: מונה ההפעלות מחדש של dnsmasq ----------------------------------------------------------------------


def test_the_dnsmasq_restart_count_is_read_from_systemd_and_unknown_is_not_zero(monkeypatch):
    from server.system import dnsmasq_dropin as dd

    monkeypatch.setattr(dd, "_systemctl", lambda *a: subprocess.CompletedProcess(a, 0, "7\n", ""))
    assert dd._restarts() == "7"
    monkeypatch.setattr(dd, "_systemctl", lambda *a: subprocess.CompletedProcess(a, 1, "", "no such unit"))
    assert dd._restarts().startswith("unknown (systemctl show rc=1")

    def gone(*a):
        raise FileNotFoundError("systemctl")

    monkeypatch.setattr(dd, "_systemctl", gone)
    assert dd._restarts() == "unknown (FileNotFoundError)"


def test_the_line_every_server_start_prints_carries_the_dnsmasq_restart_count(tmp_path, monkeypatch, capsys):
    from server.system import dnsmasq_dropin as dd

    repo = tmp_path / "repo"
    (repo / "deploy").mkdir(parents=True)
    (repo / "deploy" / "dnsmasq-imagesrv-restart.conf").write_text("[Service]\nRestart=on-failure\n")
    units = tmp_path / "units"
    monkeypatch.setenv("IMAGESRV_UNIT_DIR", str(units))
    target = units / "dnsmasq.service.d" / "imagesrv-restart.conf"
    conn = connect(tmp_path / "imagesrv.db")
    hooks = {"dropins": lambda: [str(target)], "daemon_reload": lambda: None, "restarts": lambda: "4"}
    dd.apply_on_start(conn, hooks, repo)                 # נכתב ונטען
    assert "dnsmasq restarts: 4" in capsys.readouterr().out
    dd.apply_on_start(conn, hooks, repo)                 # כבר תקין
    assert "up to date" in (out := capsys.readouterr().out) and "dnsmasq restarts: 4" in out
    dd.apply_on_start(conn, {k: v for k, v in hooks.items() if k != "restarts"}, repo)   # hooks של טסט ישן
    assert "dnsmasq restarts: not read" in capsys.readouterr().out
