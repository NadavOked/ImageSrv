"""כיסוי tools/usb/stick-install-test.py (#2062): מה שאינו QEMU עצמו.

מסך המוניטור של QEMU מוחלף בשרת unix אמיתי שמדבר כמוהו (באנר, שורת פקודה, `screendump` שכותב קובץ PPM) --
הקוד שנבדק כאן הוא ההכרעה שלו על מה שהמוניטור החזיר. ההרצה עצמה, מ-`cp` של הדיסק עד `it.drive`, דורשת QEMU, OVMF
ואורח שעולה; היא אינה כאן.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import socket
import stat
import struct
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "usb" / "stick-install-test.py"
_spec = importlib.util.spec_from_file_location("stick_install_test_under_test", SCRIPT)
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="unix sockets and executable stand-ins")


def _exe(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _mbr(parts):
    """A 512-byte MBR whose four partition entries carry (start LBA, sector count)."""
    mbr = bytearray(512)
    for i, (start, size) in enumerate(parts):
        struct.pack_into("<II", mbr, 446 + 16 * i + 8, start, size)
    return bytes(mbr)


# ---- partitions / part_sha ------------------------------------------------------------------------------------------

def test_partitions_reads_start_and_size_of_all_four_entries(tmp_path):
    img = tmp_path / "s.img"
    img.write_bytes(_mbr([(2048, 100), (4096, 200), (8192, 0), (0, 0)]))
    assert st.partitions(str(img)) == [(2048, 100), (4096, 200), (8192, 0), (0, 0)]


def test_part_sha_is_the_sha256_of_exactly_that_partition(tmp_path):
    img = tmp_path / "s.img"
    data = bytes(range(256)) * 8                       # 2048 bytes = 4 sectors
    img.write_bytes(b"\0" * 512 + data + b"tail")
    assert st.part_sha(str(img), 1, 4) == hashlib.sha256(data).hexdigest()


def test_part_sha_over_a_short_file_hashes_what_is_there_and_stops(tmp_path):
    img = tmp_path / "s.img"
    img.write_bytes(b"\0" * 512 + b"abc")
    assert st.part_sha(str(img), 1, 4) == hashlib.sha256(b"abc").hexdigest()


def test_part_sha_reads_a_big_partition_in_blocks(tmp_path):
    img = tmp_path / "s.img"
    data = b"x" * (3 * (1 << 20) // 2)
    data += bytes(-len(data) % 512)
    img.write_bytes(data)
    assert st.part_sha(str(img), 0, len(data) // 512) == hashlib.sha256(data).hexdigest()


# ---- ppm_mean / wait_log --------------------------------------------------------------------------------------------

def test_ppm_mean_is_the_mean_of_a_sample_of_the_pictures_bytes(tmp_path):
    body = bytearray(1000)
    body[0], body[997] = 200, 100                      # the sample is every 997th byte
    ppm = tmp_path / "a.ppm"
    ppm.write_bytes(b"P6\n10 10\n255\n" + bytes(body))
    assert st.ppm_mean(str(ppm)) == 150.0


def test_ppm_mean_of_a_file_that_is_not_a_ppm_is_zero(tmp_path):
    other = tmp_path / "a.ppm"
    other.write_bytes(b"GIF89a....")
    assert st.ppm_mean(str(other)) == 0.0
    empty = tmp_path / "b.ppm"
    empty.write_bytes(b"P6\n1 1\n255\n")               # a header and no pixels
    assert st.ppm_mean(str(empty)) == 0.0


def test_wait_log_finds_the_needle_and_gives_up_on_a_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)
    log = tmp_path / "serial.log"
    assert st.wait_log(str(log), "usbclone: boot media on", 0.2) is False       # no file yet: OSError, not a crash
    log.write_bytes(b"x\nusbclone: boot media on /dev/sdb\n")
    assert st.wait_log(str(log), "usbclone: boot media on", 5) is True
    assert st.wait_log(str(log), "never printed", 0.2) is False


def test_say_prefixes_the_tool_name(capsys):
    st.say("hi")
    assert capsys.readouterr().out == "stick-install-test: hi\n"


# ---- Monitor: a QEMU-monitor-like unix server ---------------------------------------------------------------------------

def _monitor_server(path, bright, banner=True, answer=True):
    """Speaks like the QEMU monitor: a banner, a command line in, `screendump FILE` writes a PPM."""
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    srv.listen(8)
    got, held = [], []

    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            if banner:
                conn.sendall(b"QEMU monitor\n(qemu) ")
            conn.settimeout(5)
            try:
                line = conn.recv(4096).decode().strip()
            except OSError:
                line = ""
            got.append(line)
            if line.startswith("screendump "):
                value = 250 if bright() else 0
                Path(line.split(" ", 1)[1]).write_bytes(b"P6\n1 1\n255\n" + bytes([value]) * 1000)
            if answer:
                conn.sendall(b"ok\n(qemu) ")
                conn.close()
            else:
                held.append(conn)       # a monitor that is busy: the line is read and nothing comes back

    threading.Thread(target=serve, daemon=True).start()
    return srv, got


@pytest.fixture
def sock_path():
    """Where the stand-in monitor's unix socket lives: a short directory under /tmp, not tmp_path.

    A unix socket path is capped at 108 bytes, and the queue's basetemp (/work/q2/tmp/<id>/bt/popen-gwN/<test>/) is
    deeper than that on its own (#5120: OSError: AF_UNIX path too long). The directory is removed afterwards.
    """
    sockdir = tempfile.mkdtemp(prefix="sit-", dir="/tmp")
    yield os.path.join(sockdir, "m.sock")
    shutil.rmtree(sockdir, ignore_errors=True)


@pytest.fixture
def fast_sockets(monkeypatch):
    """The monitor's 5-second timeouts, shortened: a silent server must not cost the suite ten seconds."""
    class Fast(socket.socket):
        def settimeout(self, value):
            super().settimeout(0.2)

    monkeypatch.setattr(st, "socket", SimpleNamespace(socket=Fast, AF_UNIX=socket.AF_UNIX, timeout=socket.timeout))
    monkeypatch.setattr(st.time, "sleep", lambda _s: None)


@posix_only
def test_monitor_cmd_sends_one_line_to_the_monitor(sock_path, fast_sockets):
    srv, got = _monitor_server(sock_path, lambda: True)
    try:
        st.Monitor(sock_path).cmd("sendkey f4")
    finally:
        srv.close()
    assert got == ["sendkey f4"]


@posix_only
def test_monitor_cmd_survives_a_monitor_that_says_nothing(sock_path, fast_sockets):
    srv, got = _monitor_server(sock_path, lambda: True, banner=False, answer=False)
    try:
        st.Monitor(sock_path).cmd("sendkey ret")
    finally:
        srv.close()
    assert got == ["sendkey ret"]


@posix_only
def test_monitor_cmd_survives_a_monitor_that_greets_and_then_says_nothing(sock_path, fast_sockets):
    srv, got = _monitor_server(sock_path, lambda: True, answer=False)
    try:
        st.Monitor(sock_path).cmd("sendkey tab")
    finally:
        srv.close()
    assert got == ["sendkey tab"]


@posix_only
def test_wait_bright_is_true_when_the_screen_is_light_and_removes_its_probe(tmp_path, sock_path, fast_sockets):
    srv, got = _monitor_server(sock_path, lambda: True)
    try:
        assert st.Monitor(sock_path).wait_bright(str(tmp_path), 30) is True
    finally:
        srv.close()
    assert not (tmp_path / "probe.ppm").exists() and got[0].startswith("screendump ")


@posix_only
def test_wait_bright_is_false_when_the_screen_stays_dark_until_the_ceiling(tmp_path, sock_path, fast_sockets):
    srv, _got = _monitor_server(sock_path, lambda: False)
    try:
        assert st.Monitor(sock_path).wait_bright(str(tmp_path), 0.5) is False
    finally:
        srv.close()


@posix_only
def test_shot_without_pnmtopng_keeps_the_ppm(tmp_path, sock_path, fast_sockets, monkeypatch, capsys):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    srv, _got = _monitor_server(sock_path, lambda: True)
    try:
        st.Monitor(sock_path).shot(str(tmp_path), "1-clone-screen")
    finally:
        srv.close()
    assert (tmp_path / "1-clone-screen.ppm").exists() and not (tmp_path / "1-clone-screen.png").exists()
    assert "screendump 1-clone-screen" in capsys.readouterr().out


@posix_only
def test_shot_with_pnmtopng_writes_a_png_and_drops_the_ppm(tmp_path, sock_path, fast_sockets, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _exe(bindir, "pnmtopng", 'printf "\\211PNG-from-stand-in"\n')
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    srv, _got = _monitor_server(sock_path, lambda: True)
    try:
        st.Monitor(sock_path).shot(str(tmp_path), "2-settings")
    finally:
        srv.close()
    assert (tmp_path / "2-settings.png").read_bytes().endswith(b"PNG-from-stand-in")
    assert not (tmp_path / "2-settings.ppm").exists()


# ---- main: every way it stops before QEMU ----------------------------------------------------------------------------------

def _run_main(monkeypatch, tmp_path, stick, extra=()):
    monkeypatch.setattr(sys, "argv", ["stick-install-test.py", "--stick", str(stick), "--out", str(tmp_path / "out"), *extra])
    return st.main()


@posix_only
def test_main_without_the_tools_is_not_run(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert _run_main(monkeypatch, tmp_path, tmp_path / "s.img") == 2
    assert "NOT RUN: missing qemu-system-x86_64" in capsys.readouterr().out


@posix_only
def test_main_a_stick_without_a_third_partition_is_not_run(monkeypatch, tmp_path, capsys):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("qemu-system-x86_64", "qemu-img", "mtype"):
        _exe(bindir, tool, "exit 0\n")
    monkeypatch.setenv("PATH", str(bindir))
    stick = tmp_path / "s.img"
    stick.write_bytes(_mbr([(2048, 100), (4096, 100), (0, 0), (0, 0)]))
    assert _run_main(monkeypatch, tmp_path, stick) == 2
    assert "no third partition" in capsys.readouterr().out


@posix_only
def test_main_a_kernel_that_mtype_cannot_take_out_is_not_run(monkeypatch, tmp_path, capsys):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("qemu-system-x86_64", "qemu-img"):
        _exe(bindir, tool, "exit 0\n")
    _exe(bindir, "mtype", 'echo "Can not open" >&2; exit 1\n')
    monkeypatch.setenv("PATH", str(bindir))
    stick = tmp_path / "s.img"
    stick.write_bytes(_mbr([(2048, 100), (4096, 100), (8192, 100), (0, 0)]))
    assert _run_main(monkeypatch, tmp_path, stick) == 2
    assert "could not take /imagesrv/a/vmlinuz out of the stick: Can not open" in capsys.readouterr().out


@posix_only
def test_main_an_initrd_that_comes_out_tiny_is_not_run(monkeypatch, tmp_path, capsys):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("qemu-system-x86_64", "qemu-img"):
        _exe(bindir, tool, "exit 0\n")
    _exe(bindir, "mtype", "echo tiny\n")                 # rc 0, ten bytes: the exit code is not the evidence
    monkeypatch.setenv("PATH", str(bindir))
    stick = tmp_path / "s.img"
    stick.write_bytes(_mbr([(2048, 100), (4096, 100), (8192, 100), (0, 0)]))
    assert _run_main(monkeypatch, tmp_path, stick) == 2
    assert "could not take /imagesrv/a/vmlinuz" in capsys.readouterr().out


@posix_only
def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch, tmp_path):
    import runpy
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(sys, "argv", ["stick-install-test.py", "--stick", "x", "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2


# ---- main: QEMU that dies, or never makes its sockets, is a failed run with the reason (#4612) -----------------------

def _qemu_stand_in_env(monkeypatch, tmp_path, qemu_body):
    """PATH with a stand-in QEMU, a qemu-img that does nothing and an mtype that yields a 1.1 MB file; a short sleep."""
    import importlib.util as ilu
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _exe(bindir, "qemu-system-x86_64", qemu_body)
    _exe(bindir, "qemu-img", "exit 0\n")
    _exe(bindir, "mtype", "head -c 1100000 /dev/zero\n")
    monkeypatch.setenv("PATH", os.pathsep.join([str(bindir), "/usr/bin", "/bin"]))
    spec = ilu.spec_from_file_location("install_test_for_stick_4612", REPO / "tools" / "iso" / "install-test.py")
    it = ilu.module_from_spec(spec)
    spec.loader.exec_module(it)
    (tmp_path / "vars.fd").write_bytes(b"vars")
    it.OVMF_VARS = str(tmp_path / "vars.fd")
    monkeypatch.setattr(st, "load_install_test", lambda repo: it)
    real_sleep = st.time.sleep
    monkeypatch.setattr(st.time, "sleep", lambda _s: real_sleep(0.05))      # the 60 s wait for the sockets, 3 s here
    stick = tmp_path / "s.img"
    stick.write_bytes(_mbr([(2048, 100), (4096, 100), (8192, 100), (0, 0)]))
    return stick


@posix_only
def test_main_a_qemu_that_dies_before_its_sockets_fails_with_the_reason_and_the_log(monkeypatch, tmp_path, capsys):
    stick = _qemu_stand_in_env(monkeypatch, tmp_path, 'echo "qemu-system-x86_64: -accel kvm: no such device" >&2; exit 3\n')
    assert _run_main(monkeypatch, tmp_path, stick) == 1
    out = capsys.readouterr().out
    assert "FAIL: QEMU exited (3) before the sockets" in out and "-accel kvm: no such device" in out
    assert "no such device" in (tmp_path / "out" / "qemu.log").read_text(encoding="utf-8")


@posix_only
def test_main_a_qemu_that_stays_alive_without_sockets_fails_and_is_killed(monkeypatch, tmp_path, capsys):
    stick = _qemu_stand_in_env(monkeypatch, tmp_path, 'echo "starting" >&2; exec sleep 60\n')
    assert _run_main(monkeypatch, tmp_path, stick) == 1
    out = capsys.readouterr().out
    assert "FAIL: the QEMU sockets did not appear within 60 s" in out and "starting" in out
