"""#3118 -- the boot path's and the installer's configuration touch points that said only "done" or nothing
(touch map B-CFG-02, B-CFG-03, B-CFG-04, B-CFG-07, B-CFG-08, B-CFG-09, B-CFG-11, C-FIL-01, C-FIL-02, C-CFG-05).

* **B-CFG-02 / B-CFG-03 / B-CFG-08** (`boot.http.build_config_text`): one `touch boot menu` line per request -- how long
  the lookup and the render took, and `outcome=served|resolver-failed|bad-mac`.
* **B-CFG-04** (`boot.http.record_step`): the recorder is a database write on the boot path; its time and its answer are said.
* **B-CFG-07** (`/boot/<file>`): the time and the rate of a served file, and a transfer that stopped says after how many bytes.
* **B-CFG-09** (`boot.grub_lock.lock_lines`): a stored hash that GRUB would not accept still locks the editor (safe), and now says so.
* **B-CFG-11** (`agent/init` `fail`): the reboot line says the uptime at which init gave up.
* **C-FIL-01 / C-FIL-02 / C-CFG-05** (`installer write_target`): the file is read back and its size is said and compared;
  never its content (`answers.secret` is the admin password).

**Negative control:** `boot/http.py`, `boot/grub_lock.py`, `agent/init` and `installer/imagesrv-install` back to the base --
every test here fails (no line, or a truncated file that passes).
"""

from __future__ import annotations

import asyncio
import logging
import re
import subprocess

import pytest

from boot import grub_lock, http
from boot.grub_menu import GrubConfig
from test_installer_engine import INSTALLER, LINUX_ONLY, SH

CONFIG = GrubConfig(server_base="http://10.44.12.10:7712")
MAC = "b4:2e:99:07:1a:c4"


def _boot_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "imagesrv.boot"]


# --- B-CFG-02 / B-CFG-03 / B-CFG-08 ---------------------------------------------------------------------------------------


def test_a_served_menu_says_how_long_it_took(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        http.build_config_text(MAC, "10.10.10.31", lambda mac, ip: {"schema": 1, "known": True, "role": "classroom"}, CONFIG)
    line = next(m for m in _boot_lines(caplog) if m.startswith("touch boot menu:"))
    assert re.search(r"ms=\d+ outcome=served mac=", line), line


def test_a_resolver_that_failed_is_a_measured_outcome_and_still_serves_the_local_disk(caplog):
    def broken(mac, ip):
        raise RuntimeError("db is down")
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        text = http.build_config_text(MAC, "10.10.10.31", broken, CONFIG)
    assert "set default=local" in text or "local" in text
    line = next(m for m in _boot_lines(caplog) if m.startswith("touch boot menu:"))
    assert "outcome=resolver-failed" in line, line


def test_a_bad_mac_is_a_measured_outcome(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        http.build_config_text("not-a-mac", "10.10.10.31", lambda mac, ip: {}, CONFIG)
    line = next(m for m in _boot_lines(caplog) if m.startswith("touch boot menu:"))
    assert "outcome=bad-mac" in line, line


# --- B-CFG-04 -------------------------------------------------------------------------------------------------------------


def test_a_recorded_step_says_the_recorders_time_and_answer(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        assert http.record_step(lambda mac, step: True, MAC, "menu", "10.10.10.31") is True
    line = next(m for m in _boot_lines(caplog) if m.startswith("touch boot step:"))
    assert re.search(r"ms=\d+ step=menu recorded=yes mac=", line), line


def test_a_recorder_that_raised_says_after_how_long(caplog):
    def broken(mac, step):
        raise RuntimeError("locked")
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        assert http.record_step(broken, MAC, "menu", "10.10.10.31") is False
    assert any(re.search(r"could not record boot step menu for .* after \d+ ms", m) for m in _boot_lines(caplog))


# --- B-CFG-07 -------------------------------------------------------------------------------------------------------------


def _fetch(tmp_path, send_fails_at: int | None = None):
    (tmp_path / "initrd.img").write_bytes(b"x" * 4096)
    app = http.create_boot_asgi(resolve=lambda mac, ip: {}, config=CONFIG, boot_dir=tmp_path)
    scope = {"type": "http", "method": "GET", "path": "/initrd.img", "root_path": "", "query_string": b"",
             "headers": [], "client": ("10.10.10.31", 51321)}
    bodies = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message["type"] == "http.response.body":
            bodies.append(message)
            if send_fails_at is not None and len(bodies) == send_fails_at:
                raise ConnectionResetError("station went away")

    asyncio.run(app(scope, receive, send))


def test_a_served_file_says_seconds_and_rate(tmp_path, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        _fetch(tmp_path)
    line = next(m for m in _boot_lines(caplog) if m.startswith("served boot file initrd.img"))
    assert re.search(r"\(4096 bytes\) to 10\.10\.10\.31 in \d+\.\d s \(\d+\.\d MB/s\)", line), line


def test_a_transfer_that_stopped_says_after_how_many_bytes_and_still_raises(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(http, "FILE_CHUNK", 1024)
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        with pytest.raises(ConnectionResetError):
            _fetch(tmp_path, send_fails_at=2)
    assert any("boot file initrd.img to 10.10.10.31 stopped after 1024 of 4096 bytes" in m and "ConnectionResetError" in m
               for m in _boot_lines(caplog)), _boot_lines(caplog)
    assert not any(m.startswith("served boot file") for m in _boot_lines(caplog))


# --- B-CFG-09 -------------------------------------------------------------------------------------------------------------


def test_a_hash_grub_would_not_accept_still_locks_and_is_said_without_its_value(caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        lines = grub_lock.lock_lines("PLANTED-not-a-hash")
    assert lines == ['set superusers="imagesrv"']
    said = [m for m in _boot_lines(caplog) if "GRUB lock" in m]
    assert said and "18 chars" in said[0] and "PLANTED" not in said[0], said


def test_a_good_hash_and_no_hash_say_nothing(caplog):
    good = grub_lock.pbkdf2_hash("pw", salt=b"s" * 8, iterations=1000)
    with caplog.at_level(logging.INFO, logger="imagesrv.boot"):
        assert len(grub_lock.lock_lines(good)) == 2
        assert len(grub_lock.lock_lines("")) == 1
    assert not [m for m in _boot_lines(caplog) if "GRUB lock" in m]


# --- B-CFG-11: agent/init ---------------------------------------------------------------------------------------------------


def _init_fail(body: str) -> subprocess.CompletedProcess:
    from test_agent import REPO
    text = (REPO / "agent" / "init").read_text(encoding="utf-8")
    fail = "fail() {" + text.split("\nfail() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
    script = f"sleep() {{ :; }}\nsync() {{ :; }}\nreboot() {{ echo \"reboot $*\"; exit 0; }}\n{body}\n{fail}\nfail 'no NIC appeared'\n"
    return subprocess.run([SH, "-c", script], text=True, capture_output=True, stdin=subprocess.DEVNULL)


@LINUX_ONLY
def test_the_reboot_line_says_the_uptime_it_gave_up_at():
    got = _init_fail("")
    assert got.returncode == 0, got.stderr
    assert re.search(r"^ImageSrv: no NIC appeared -- rebooting in 5s \(uptime [0-9]+\.[0-9]+s\)\nreboot -f\n$", got.stdout), got.stdout


@LINUX_ONLY
def test_an_unreadable_uptime_is_a_question_mark_not_zero():
    got = _init_fail("cut() { return 1; }")
    assert "rebooting in 5s (uptime ?s)" in got.stdout, got.stdout


# --- C-FIL-01 / C-FIL-02 / C-CFG-05: installer write_target -------------------------------------------------------------------


def _write_target_functions() -> str:
    text = (INSTALLER / "imagesrv-install").read_text(encoding="utf-8")
    return "write_target() {" + text.split("\nwrite_target() {", 1)[1].split("\nwrite_target_secret() {", 1)[0] + "\n"


def _installer(tmp_path, body: str, prelude: str = "") -> subprocess.CompletedProcess:
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    harness = tmp_path / "harness.sh"
    harness.write_text(f"""DRY_RUN=0
TARGET='{target.as_posix()}'
fail() {{ echo "fail $1: $2" >&2; exit 2; }}
chown() {{ :; }}
{prelude}
{_write_target_functions()}
{body}
""", newline="\n")
    return subprocess.run([SH, str(harness)], text=True, capture_output=True, stdin=subprocess.DEVNULL)


@LINUX_ONLY
def test_a_written_file_is_read_back_and_its_size_is_said_but_never_its_content(tmp_path):
    got = _installer(tmp_path, 'write_target 0600 /etc/imagesrv/answers.secret "admin_pass=PLANTED\n"')
    assert got.returncode == 0, got.stderr
    assert "installer: write-target /etc/imagesrv/answers.secret 19 bytes, mode 0600 (read back)\n" in got.stdout, got.stdout
    assert "PLANTED" not in got.stdout and "PLANTED" not in got.stderr
    assert (tmp_path / "target" / "etc" / "imagesrv" / "answers.secret").read_text() == "admin_pass=PLANTED\n"


@LINUX_ONLY
def test_a_file_that_is_shorter_on_the_disk_than_what_was_written_fails_by_name(tmp_path):
    # a disk that lost the tail: the chmod right after the write finds an empty file
    got = _installer(tmp_path, 'write_target 0644 /etc/fstab "UUID=a / ext4 defaults 0 1\n"; echo "never reached"',
                     prelude='chmod() { : > "$2"; }')
    assert got.returncode == 2, got.stdout
    assert "fail target-readback: /etc/fstab: 0 bytes on the disk, 27 written" in got.stderr, got.stderr
    assert "never reached" not in got.stdout


@LINUX_ONLY
def test_a_dry_run_writes_and_reads_nothing(tmp_path):
    got = _installer(tmp_path, 'DRY_RUN=1; write_target 0644 /etc/fstab "x"')
    assert got.returncode == 0 and got.stdout.startswith("+ write-target mode=0644 "), got.stdout
    assert "read back" not in got.stdout
