"""#5344 -- negative control for `deploy/boot-payload-release.sh` and `deploy/imagesrv-shutdown-screen.sh`.

`boot-payload-release.sh` is a thin wrapper: five positional arguments, the site CA read from the server's own TLS module, and one
`exec` of `boot-payload.py decide --current-only`. A stub `python3` on PATH logs where it ran and with what, so every argument, the
working directory, the data directory and the exit codes are pinned. (The real decision is tested in `test_boot_payload_speed.py`.)

`imagesrv-shutdown-screen.sh` is the S7 screen of a server going down (#1741): the word is checked, the library and the binary
are looked for, the state file is written whole, and the GUI is exec'd display-only. The GUI is a stub that writes down its
arguments and the state file it was given.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "deploy" / "boot-payload-release.sh"
SHUTDOWN = ROOT / "deploy" / "imagesrv-shutdown-screen.sh"
FAILGUI = ROOT / "installer" / "lib" / "failgui.sh"
BASH, SH = shutil.which("bash"), shutil.which("sh")
pytestmark = pytest.mark.skipif(os.name == "nt" or BASH is None or SH is None, reason="bash and POSIX sh on a POSIX host")


def script(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8", newline="\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


# --- boot-payload-release.sh -----------------------------------------------------------------------------------------------

PYTHON = """#!/usr/bin/env bash
echo "python3|$PWD|$*" >> "$LOG"
if [ "$1" = -m ]; then
  [ -z "${FAKE_CA_FAIL:-}" ] || { echo "tls: boom" >&2; exit "$FAKE_CA_FAIL"; }
  printf '%s\\n' "/the/ca.pem" "a second line that must not travel"
  exit 0
fi
echo "decided"
exit "${FAKE_DECIDE_RC:-0}"
"""


class Release:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        script(self.bin / "python3", PYTHON)
        self.repo = tmp_path / "the repo"
        self.repo.mkdir()
        self.log = tmp_path / "log"

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        base = {k: v for k, v in os.environ.items() if k != "IMAGESRV_DATA_DIR"}
        full = {**base, "LOG": str(self.log), "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", **env}
        return subprocess.run([BASH, str(RELEASE), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=60, stdin=subprocess.DEVNULL, check=False, env=full, cwd=self.tmp)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def full(self, **env: str) -> subprocess.CompletedProcess:
        return self.run("v1.2.3", str(self.repo), "flags-file", "payload-dir", "6.12-kernel", **env)


def test_the_arguments_travel_to_decide_in_their_places_and_only_the_first_ca_line(tmp_path):
    box = Release(tmp_path)
    got = box.full(IMAGESRV_DATA_DIR="/data/here")
    assert (got.returncode, got.stdout) == (0, "decided\n"), got.stderr
    decide = (f"python3|{tmp_path}|{box.repo}/deploy/boot-payload.py decide --source {box.repo} --kernel 6.12-kernel"
              " --flags flags-file --agent-ca /the/ca.pem --payload-dir payload-dir --current-only")
    assert box.calls() == [f"python3|{box.repo}|-m server.agent.tls ca --data-dir /data/here", decide]


def test_the_data_directory_defaults_to_the_servers(tmp_path):
    box = Release(tmp_path)
    box.full(IMAGESRV_DATA_DIR="")
    assert box.calls()[0].endswith("-m server.agent.tls ca --data-dir /var/lib/imagesrv")


@pytest.mark.parametrize("rc", [0, 10, 1, 3])
def test_the_decision_is_the_scripts_own_exit_code_and_output(tmp_path, rc):
    box = Release(tmp_path)
    got = box.full(FAKE_DECIDE_RC=str(rc))
    assert (got.returncode, got.stdout) == (rc, "decided\n")


def test_a_ca_that_cannot_be_read_is_exit_2_and_nothing_is_decided(tmp_path):
    box = Release(tmp_path)
    got = box.full(FAKE_CA_FAIL="7")
    assert got.returncode == 2 and "tls: boom" in got.stderr and got.stdout == ""
    assert len(box.calls()) == 1


@pytest.mark.parametrize("given", [0, 1, 2, 3, 4])
def test_every_argument_is_required_and_nothing_runs_without_them(tmp_path, given):
    box = Release(tmp_path)
    got = box.run(*["v1.2.3", str(box.repo), "flags-file", "payload-dir"][:given])
    assert got.returncode != 0 and box.calls() == []
    assert got.stderr != ""


@pytest.mark.parametrize("empty", [0, 1, 2, 3, 4])
def test_an_empty_argument_is_as_missing_as_an_absent_one(tmp_path, empty):
    box = Release(tmp_path)
    args = ["v1.2.3", str(box.repo), "flags-file", "payload-dir", "6.12-kernel"]
    args[empty] = ""
    got = box.run(*args)
    assert got.returncode != 0 and box.calls() == []


# --- imagesrv-shutdown-screen.sh -----------------------------------------------------------------------------------------------

GUI = """#!/bin/sh
printf '%s\\n' "$@" > "$GUI_ARGS"
while [ "$#" -gt 0 ]; do [ "$1" = --state ] && cp "$2" "$GUI_SEEN"; shift; done
exit 0
"""


class Shutdown:
    def __init__(self, tmp_path: Path, *, lib: bool = True, gui: bool | str = True):
        self.tmp = tmp_path
        self.app = tmp_path / "app"
        (self.app / "installer" / "lib").mkdir(parents=True)
        (self.app / "native-gui").mkdir()
        if lib:
            shutil.copy(FAILGUI, self.app / "installer" / "lib" / "failgui.sh")
        self.binary = self.app / "native-gui" / "imagesrv-station-gui"
        if gui is True:
            script(self.binary, GUI)
        elif gui == "not-executable":
            self.binary.write_text(GUI, encoding="utf-8")
            self.binary.chmod(0o644)
        self.state = tmp_path / "s7.state"

    def run(self, *args: str, state: Path | None = None, **env: str) -> subprocess.CompletedProcess:
        full = {**os.environ, "APP_DIR": str(self.app), "SHUTDOWN_SCREEN_STATE": str(state or self.state),
                "GUI_ARGS": str(self.tmp / "gui.args"), "GUI_SEEN": str(self.tmp / "gui.seen"), **env}
        return subprocess.run([SH, str(SHUTDOWN), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=60, stdin=subprocess.DEVNULL, check=False, env=full)

    def args(self) -> list[str]:
        path = self.tmp / "gui.args"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


@pytest.mark.parametrize("word", ["", "Reboot", "REBOOT", "shutdown", "halt", "reboot now", "poweroff2", "kexec"])
def test_only_the_two_words_are_taken_and_anything_else_is_a_usage_error(tmp_path, word):
    box = Shutdown(tmp_path)
    got = box.run(word) if word else box.run()
    assert got.returncode == 2 and got.stderr.strip() == f"usage: {SHUTDOWN} reboot|poweroff", got.stderr
    assert box.args() == [] and not box.state.exists()


@pytest.mark.parametrize("word", ["reboot", "poweroff"])
def test_the_gui_is_exec_d_display_only_on_the_framebuffer_with_the_state_file(tmp_path, word):
    box = Shutdown(tmp_path)
    got = box.run(word)
    assert got.returncode == 0, got.stderr
    assert box.args() == ["--backend", "fbdev", "--no-input", "--theme", "light", "--state", str(box.state)]
    seen = (tmp_path / "gui.seen").read_text(encoding="utf-8")
    assert seen == box.state.read_text(encoding="utf-8") and seen.startswith("fail=inf|0|")


@pytest.mark.parametrize("word, title, action", [("reboot", "השרת מאתחל", "אתחול"), ("poweroff", "השרת נכבה", "כיבוי")])
def test_the_state_file_says_which_of_the_two_it_is(tmp_path, word, title, action):
    box = Shutdown(tmp_path)
    box.run(word)
    text = box.state.read_text(encoding="utf-8")
    other = "השרת נכבה" if word == "reboot" else "השרת מאתחל"
    assert f"|{title}|" in text and other not in text and f"fail_ctx=פעולה|{action}" in text.splitlines()
    assert text.splitlines()[0].endswith("|server") and any(ln.startswith("fail_ctx=התחיל ב|") for ln in text.splitlines())


def test_a_missing_library_is_named_and_exit_1_and_the_gui_is_not_started(tmp_path):
    box = Shutdown(tmp_path, lib=False)
    got = box.run("reboot")
    lib = box.app / "installer" / "lib" / "failgui.sh"
    assert got.returncode == 1 and got.stderr.strip() == f"imagesrv-shutdown-screen: {lib} is missing; the text console stays"
    assert box.args() == [] and not box.state.exists()


@pytest.mark.parametrize("gui", [False, "not-executable"])
def test_no_executable_binary_is_named_and_exit_1_and_no_state_is_written(tmp_path, gui):
    box = Shutdown(tmp_path, gui=gui)
    got = box.run("poweroff")
    assert got.returncode == 1 and got.stderr.strip() == "imagesrv-shutdown-screen: no GUI binary; the text console stays"
    assert not box.state.exists()


def test_a_state_file_that_cannot_be_written_is_named_and_exit_1_and_the_gui_is_not_started(tmp_path):
    box = Shutdown(tmp_path)
    nowhere = tmp_path / "no-such-dir" / "s7.state"
    got = box.run("reboot", state=nowhere)
    assert got.returncode == 1 and got.stderr.strip().splitlines()[-1] == f"imagesrv-shutdown-screen: cannot write {nowhere}; the text console stays"
    assert box.args() == []


STUB_LIB = """failgui_bin() { printf '%s\n' "$@" > "$LIB_ARGS"; [ -z "${NO_BIN:-}" ] && printf '%s\n' "$BIN_TO_RUN"; }
failgui_shutdown() { printf 'word=%s\n' "$1"; [ -z "${SHUTDOWN_FAIL:-}" ]; }
"""


def test_the_binary_is_looked_for_in_the_apps_gui_dir_first_then_in_usr_bin(tmp_path):
    box = Shutdown(tmp_path, gui=False)
    (box.app / "installer" / "lib" / "failgui.sh").write_text(STUB_LIB, encoding="utf-8", newline="\n")
    real = script(tmp_path / "gui-stub", GUI)
    got = box.run("reboot", LIB_ARGS=str(tmp_path / "lib.args"), BIN_TO_RUN=str(real))
    assert got.returncode == 0, got.stderr
    assert (tmp_path / "lib.args").read_text(encoding="utf-8").splitlines() == [
        f"{box.app}/native-gui/imagesrv-station-gui", "/usr/bin/imagesrv-station-gui"]
    assert box.state.read_text(encoding="utf-8") == "word=reboot\n"


def test_a_failing_state_writer_is_a_failed_write_even_when_the_file_was_created(tmp_path):
    box = Shutdown(tmp_path, gui=False)
    (box.app / "installer" / "lib" / "failgui.sh").write_text(STUB_LIB, encoding="utf-8", newline="\n")
    real = script(tmp_path / "gui-stub", GUI)
    got = box.run("poweroff", LIB_ARGS=str(tmp_path / "lib.args"), BIN_TO_RUN=str(real), SHUTDOWN_FAIL="1")
    assert got.returncode == 1 and got.stderr.strip() == f"imagesrv-shutdown-screen: cannot write {box.state}; the text console stays"
    assert box.args() == []


@pytest.mark.skipif(Path("/opt/imagesrv").exists(), reason="this host has an ImageSrv server installed")
def test_the_app_dir_defaults_to_the_servers_install_dir(tmp_path):
    box = Shutdown(tmp_path)
    env = {k: v for k, v in os.environ.items() if k != "APP_DIR"}
    got = subprocess.run([SH, str(SHUTDOWN), "reboot"], capture_output=True, text=True, encoding="utf-8", timeout=60,
                         stdin=subprocess.DEVNULL, check=False, env={**env, "SHUTDOWN_SCREEN_STATE": str(box.state)})
    assert got.returncode == 1
    assert got.stderr.strip() == "imagesrv-shutdown-screen: /opt/imagesrv/installer/lib/failgui.sh is missing; the text console stays"


def test_a_library_that_is_not_a_regular_file_is_named_as_missing(tmp_path):
    box = Shutdown(tmp_path, lib=False)
    (box.app / "installer" / "lib" / "failgui.sh").mkdir()
    got = box.run("reboot")
    assert got.returncode == 1 and got.stderr.strip().endswith("failgui.sh is missing; the text console stays")
    assert not box.state.exists()


def test_an_old_state_file_is_replaced_not_added_to(tmp_path):
    box = Shutdown(tmp_path)
    box.state.write_text("left over from a screen before\n", encoding="utf-8")
    box.run("poweroff")
    text = box.state.read_text(encoding="utf-8")
    assert "left over" not in text and text.startswith("fail=inf|0|")


def test_the_gui_replaces_the_script_so_systemd_kills_one_process_not_two(tmp_path):
    box = Shutdown(tmp_path, gui=False)
    script(box.binary, '#!/bin/sh\necho $$ > "$GUI_PID"\nexit 0\n')
    proc = subprocess.Popen([SH, str(SHUTDOWN), "reboot"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, env={**os.environ, "APP_DIR": str(box.app), "SHUTDOWN_SCREEN_STATE": str(box.state),
                                                           "GUI_PID": str(tmp_path / "gui.pid")})
    assert proc.wait(timeout=60) == 0
    assert (tmp_path / "gui.pid").read_text(encoding="utf-8").strip() == str(proc.pid)
