"""כיסוי tools/iso/install-test.py: כל מה שאינו QEMU עצמו.

המסוף הטורי (`Serial`) נבדק מול מעטפת אמיתית שמאחורי שקע unix -- בדיוק מה ש-QEMU נותן, בלי הווירטואליזציה.
כלי המערכת (xorriso וכו') הם סקריפטים קטנים על ה-PATH: מה שנבדק כאן הוא ההכרעה של הכלי כשהם עונים כך או אחרת.
מה שדורש QEMU, OVMF ואורח אמיתי (`run` אחרי הבדיקות המקדימות, `drive`, `build_fat32_stick`) אינו כאן.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "iso" / "install-test.py"
_spec = importlib.util.spec_from_file_location("install_test_under_test", SCRIPT)
it = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(it)

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="unix sockets, /bin/sh and executable stand-ins")


def _exe(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


# ---- pure helpers -----------------------------------------------------------------------------------------------

def test_say_prefixes_the_tool_name(capsys):
    it.say("hello")
    assert capsys.readouterr().out == "install-test: hello\n"


def test_shell_line_puts_the_exit_code_between_the_markers():
    assert it.shell_line("true", "ab12") == "true; echo RC$?ab12END"


def test_read_state_takes_only_the_state_files_own_keys_and_strips_the_cr():
    text = "echo cat /tmp/install.state\r\nstate=running\r\npct=40\ntitle=disk\nerror=boom=bad\nnoise=1\n"
    assert it.read_state(text) == {"state": "running", "pct": "40", "title": "disk", "error": "boom=bad"}
    assert it.read_state("nothing here") == {}


def test_answers_text_names_the_nic_and_gives_each_run_new_passwords():
    one, two = it.answers_text("ens3"), it.answers_text("ens3")
    fields = dict(line.split("=", 1) for line in one.splitlines())
    assert fields["servers_if"] == "ens3" and fields["servers_mac"] == it.MAC
    assert fields["role"] == "standalone" and fields["disk"] == "/dev/vda"
    assert len(fields["admin_pass"]) >= 15 and fields["admin_pass"] != fields["root_pass"]
    assert one != two                      # throwaway passwords are drawn per call


# ---- need / tool / sh -------------------------------------------------------------------------------------------

def test_need_finds_a_tool_and_names_the_missing_one(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(it.NotRun, match="missing qemu-img"):
        it.need("qemu-img")
    if sys.platform != "win32":
        _exe(tmp_path, "qemu-img", "exit 0\n")
        assert it.need("qemu-img") == str(tmp_path / "qemu-img")


@posix_only
def test_tool_also_looks_in_sbin_where_a_plain_users_path_does_not(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(it.NotRun, match="missing nosuchtool"):
        it.tool("nosuchtool")
    sbin_tool = next((n for n in ("ldconfig", "sysctl") if os.path.exists(f"/usr/sbin/{n}") or os.path.exists(f"/sbin/{n}")), None)
    if sbin_tool is None:
        pytest.skip("no tool that lives only in sbin on this machine")
    assert it.tool(sbin_tool).endswith(f"/{sbin_tool}")


@posix_only
def test_sh_returns_the_output_and_a_failure_is_not_run_with_the_tail_of_the_output():
    assert it.sh(["sh", "-c", "echo hi"], "echo").strip() == "hi"
    assert it.sh(["cat"], "cat", "from stdin").strip() == "from stdin"
    with pytest.raises(it.NotRun, match=r"boom failed \(3\): oops"):
        it.sh(["sh", "-c", "echo oops; exit 3"], "boom")


@posix_only
def test_extract_returns_the_two_files_and_clears_an_old_pair(monkeypatch, tmp_path):
    bindir, out = tmp_path / "bin", tmp_path / "out"
    bindir.mkdir(), out.mkdir()
    # the stand-in xorriso writes 2 MiB to the two -extract targets, as the real one does
    _exe(bindir, "xorriso", 'while [ $# -gt 0 ]; do [ "$1" = -extract ] && head -c 2097152 /dev/zero > "$3" && shift 2; shift; done\n')
    (out / "vmlinuz").write_bytes(b"old")
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    kernel, initrd = it.extract("x.iso", str(out))
    assert os.path.getsize(kernel) == os.path.getsize(initrd) == 2 * 1024 * 1024


@posix_only
def test_extract_too_small_or_failing_is_not_run(monkeypatch, tmp_path):
    bindir, out = tmp_path / "bin", tmp_path / "out"
    bindir.mkdir(), out.mkdir()
    _exe(bindir, "xorriso", 'echo "no such file" >&2; exit 5\n')
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    with pytest.raises(it.NotRun, match="could not take /live/vmlinuz.*no such file"):
        it.extract("x.iso", str(out))
    # exit 0, but a 10-byte "kernel": still not run -- the size is the evidence, not the exit code
    _exe(bindir, "xorriso", 'while [ $# -gt 0 ]; do [ "$1" = -extract ] && echo tiny > "$3" && shift 2; shift; done\n')
    with pytest.raises(it.NotRun, match="could not take"):
        it.extract("x.iso", str(out))


# ---- run: the checks before QEMU ----------------------------------------------------------------------------------

def _args(**kw):
    base = dict(iso="x.iso", out="o", medium="cdrom", timeout=1, boot_timeout=1, mem_mb=1, smp=1, disk_gb=1)
    base.update(kw)
    return SimpleNamespace(**base)


def test_run_without_qemu_is_not_run(monkeypatch, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(it.NotRun, match="missing qemu-system-x86_64"):
        it.run(_args())


@posix_only
def test_run_without_ovmf_or_the_iso_is_not_run(monkeypatch, tmp_path):
    for t in ("qemu-system-x86_64", "qemu-img"):
        _exe(tmp_path, t, "exit 0\n")
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(it, "OVMF_CODE", str(tmp_path / "no-code.fd"))
    with pytest.raises(it.NotRun, match="no-code.fd"):
        it.run(_args())
    code, variables = tmp_path / "code.fd", tmp_path / "vars.fd"
    code.write_bytes(b"c"), variables.write_bytes(b"v")
    monkeypatch.setattr(it, "OVMF_CODE", str(code))
    monkeypatch.setattr(it, "OVMF_VARS", str(variables))
    with pytest.raises(it.NotRun, match="no ISO: nope.iso"):
        it.run(_args(iso="nope.iso"))


def test_fail_says_why_and_returns_one(capsys):
    assert it.fail(_args(), "nothing happened") == 1
    assert "FAIL: nothing happened" in capsys.readouterr().out


@posix_only
def test_main_exits_two_with_a_reason_when_a_tool_is_missing(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["install-test.py", "--iso", "x.iso", "--out", str(tmp_path / "o")])
    assert it.main() == 2
    assert "NOT RUN: missing qemu-system-x86_64" in capsys.readouterr().out


@posix_only
def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch, tmp_path):
    import runpy
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["install-test.py", "--iso", "x.iso", "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2


# ---- Serial: a shell behind a unix socket ---------------------------------------------------------------------------

@pytest.fixture
def guest_shell():
    """What QEMU's `-serial unix:...,server` gives: a socket with a shell behind it.

    The socket lives in a short directory under /tmp, not in tmp_path: a unix socket path is capped at 108 bytes,
    and the queue's basetemp (/work/q/tmp/<id>/bt/popen-gwN/...) is deeper than that (OSError: AF_UNIX path too long).
    """
    sockdir = tempfile.mkdtemp(prefix="its-", dir="/tmp")
    path = os.path.join(sockdir, "s.sock")
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    srv.listen(1)
    state = {}

    def serve():
        conn, _ = srv.accept()
        proc = subprocess.Popen(["sh"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        state["proc"] = proc

        def pump():
            while True:
                data = proc.stdout.read1(4096)
                if not data:
                    return
                try:
                    conn.sendall(data)
                except OSError:
                    return
        threading.Thread(target=pump, daemon=True).start()
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                proc.stdin.write(data.replace(b"\r", b"\n"))      # a tty turns the CR of Enter into a newline (icrnl)
                proc.stdin.flush()
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    yield path
    srv.close()
    proc = state.get("proc")
    if proc:
        proc.kill()
        proc.wait()
    shutil.rmtree(sockdir, ignore_errors=True)


@posix_only
def test_serial_wait_shell_needs_the_shell_to_expand_the_arithmetic(guest_shell, tmp_path):
    with open(tmp_path / "serial.log", "wb") as log:
        ser = it.Serial(guest_shell, log)
        assert ser.wait_shell(30) is True
    assert b"SH42OK" in (tmp_path / "serial.log").read_bytes()


@posix_only
def test_serial_wait_shell_gives_false_when_the_time_is_up(guest_shell, tmp_path):
    with open(tmp_path / "serial.log", "wb") as log:
        assert it.Serial(guest_shell, log).wait_shell(0) is False


@posix_only
def test_serial_run_returns_the_exit_code_and_the_output_before_the_marker(guest_shell, tmp_path):
    with open(tmp_path / "serial.log", "wb") as log:
        ser = it.Serial(guest_shell, log)
        rc, out = ser.run("echo key=value; (exit 7)")
        assert rc == 7 and "key=value" in out and "RC" not in out
        rc, out = ser.run("true")
        assert rc == 0


@posix_only
def test_serial_run_returns_none_with_what_it_saw_when_the_command_outlasts_the_ceiling(guest_shell, tmp_path):
    with open(tmp_path / "serial.log", "wb") as log:
        ser = it.Serial(guest_shell, log)
        rc, out = ser.run("echo started; sleep 5", seconds=1)
        assert rc is None and "started" in out


# ---- #3991: a secondary, and its first boot ------------------------------------------------------------------------

def test_answers_text_for_a_secondary_names_a_primary_and_a_64_hex_fingerprint():
    fields = dict(line.split("=", 1) for line in it.answers_text("ens33", "secondary").splitlines())
    assert fields["role"] == "secondary" and fields["primary_url"]
    assert len(fields["primary_fingerprint"]) == 64 and set(fields["primary_fingerprint"]) <= set("0123456789abcdef")
    standalone = dict(line.split("=", 1) for line in it.answers_text("ens33").splitlines())
    assert standalone["primary_url"] == "" and standalone["primary_fingerprint"] == ""


_DONE = {"state": "done", "servers_if": "ens33"}
_NET = {"management_interface": "ens33", "interfaces": [{"name": "ens33", "management": True}]}


def test_first_boot_verdict_passes_only_on_all_the_positive_evidence():
    rc, why = it.first_boot_verdict("ens33", _DONE, "10.0.2.15/24", _NET)
    assert rc == 0 and "10.0.2.15/24" in why


@pytest.mark.parametrize("status,addr,net,needle", [
    ({"state": "installing", "servers_if": "ens33"}, "10.0.2.15/24", _NET, "state=done"),
    ({"state": "payload-failed", "message": "boom"}, "10.0.2.15/24", _NET, "boom"),
    ({"state": "done", "servers_if": "eth0"}, "10.0.2.15/24", _NET, "servers_if"),
    (_DONE, "", _NET, "no IPv4 address"),
    (_DONE, "10.0.2.15/24", None, "never read"),
    (_DONE, "10.0.2.15/24", {"management_interface": None, "interfaces": []}, "management_interface"),
    (_DONE, "10.0.2.15/24", {"management_interface": "ens33", "interfaces": [{"name": "ens33", "management": False}]},
     "does not mark"),
])
def test_first_boot_verdict_fails_on_each_missing_piece(status, addr, net, needle):
    rc, why = it.first_boot_verdict("ens33", status, addr, net)
    assert rc == 1 and needle in why


def test_kv_takes_only_the_named_keys_and_strips_the_cr():
    text = chr(10).join(["state=done" + chr(13), "noise=1", "servers_if=ens33"])
    assert it.kv(text, ("state", "servers_if")) == {"state": "done", "servers_if": "ens33"}


def test_installed_cmd_boots_the_disk_alone_with_the_same_mac_and_forwards_the_console():
    cmd = it.installed_cmd(_args(), "tcg", "d.qcow2", "v.fd", "s.sock")
    joined = " ".join(cmd)
    assert f"hostfwd=tcp:127.0.0.1:{it.CONSOLE_PORT}-:443" in joined and f"mac={it.MAC}" in joined
    assert "-kernel" not in cmd and "-cdrom" not in cmd   # the installed disk boots by itself, through OVMF


def test_console_net_config_is_none_when_nothing_answers():
    with socket.socket() as s:                       # a port nobody listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert it.console_net_config("pw", port=port) is None
