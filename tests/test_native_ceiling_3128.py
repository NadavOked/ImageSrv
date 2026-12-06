"""#3128 (C-HW-10, C-HW-11): the installer bridge and the login command have a ceiling on the wait.

`run_bridge` (install.c) and `run_auth` (main.c) read the child's answer to EOF with no limit: a hung
bridge froze the installer screen, a hung login command froze the login. Each now polls with a
ceiling (3600 s for a bridge, 120 s for a login: generous estimates, the brain catalog says so, metal
calibrates them), stops the child at the ceiling and fails by name on stderr.

The drivers build the REAL functions with the ceiling constant swapped for 2 seconds (the swap is
asserted, so a renamed constant fails here and does not silently test 3600).

Breaks when: a silent child blocks the call past the ceiling, the stop is not named, or a child that
answers in time stops answering through.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
CC = shutil.which("cc") or shutil.which("gcc")


def _pkgconfig(*pkgs: str) -> bool:
    return bool(shutil.which("pkg-config")) and subprocess.run(
        ["pkg-config", "--exists", *pkgs], stdin=subprocess.DEVNULL).returncode == 0


AUTH = requires_native(("cc", CC), posix=True, why="run_auth is built and run on Linux only")
BRIDGE = requires_native(("cc", CC), ("cairo", _pkgconfig("cairo")), posix=True,
                         why="install.c is built and run on Linux only")

AUTH_CEILING = "const int ceiling_s = 120;"
BRIDGE_CEILING = "const int ceiling_s=3600;"

AUTH_DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>
#include <poll.h>
#include <time.h>
#include <sys/types.h>
#include <sys/wait.h>
static void theme_login_answer(const char *buf, char *role, size_t n, char *saved, size_t sn) {
    if (n) { size_t len = strcspn(buf, "\r\n"); if (len >= n) len = n - 1; memcpy(role, buf, len); role[len] = 0; }
    if (sn) saved[0] = 0;
}
%(run_auth)s
int main(int argc, char **argv) {
    signal(SIGPIPE, SIG_IGN);
    char role[64] = "", saved[16] = "";
    int rc = run_auth(argv[1], "admin", "pw", role, sizeof role, saved, sizeof saved);
    printf("rc=%%d\nrole=%%s\n", rc, role);
    return 0;
}
'''

BRIDGE_DRIVER = r'''
#include "%(install_c)s"
#include <stdio.h>
int app_hit(const App *a, double x, double y) { (void)a; (void)x; (void)y; return 0; }
static App app;
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    InstallBridge b = { argv[1], NULL, 0 };
    int rc = call(&app, &b, "validate", "{}");
    printf("rc=%%d\nerror=%%s\n", rc, app.install.error);
    return 0;
}
'''


def _function(source: str, signature: str) -> str:
    start = source.index(signature)
    depth, i = 0, source.index("{", start)
    for j in range(i, len(source)):
        depth += (source[j] == "{") - (source[j] == "}")
        if depth == 0:
            return source[start:j + 1]
    raise AssertionError(f"unclosed function: {signature}")


@pytest.fixture(scope="module")
def auth_driver(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("auth-ceiling")
    body = _function((SRC / "main.c").read_text(encoding="utf-8"), "static int run_auth(")
    assert AUTH_CEILING in body, "the login ceiling constant is gone or renamed"
    (tmp / "a.c").write_text(AUTH_DRIVER % {"run_auth": body.replace(AUTH_CEILING, "const int ceiling_s = 2;")},
                             encoding="utf-8")
    done = subprocess.run([CC, "-O2", "-Wall", "-Wextra", "-std=c11", "-D_GNU_SOURCE", "-o", str(tmp / "a"), str(tmp / "a.c")],
                          capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return tmp / "a"


@pytest.fixture(scope="module")
def bridge_driver(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("bridge-ceiling")
    text = (SRC / "install.c").read_text(encoding="utf-8")
    assert BRIDGE_CEILING in text, "the bridge ceiling constant is gone or renamed"
    (tmp / "install_2s.c").write_text(text.replace(BRIDGE_CEILING, "const int ceiling_s=2;"), encoding="utf-8")
    (tmp / "b.c").write_text(BRIDGE_DRIVER % {"install_c": (tmp / "install_2s.c").as_posix()}, encoding="utf-8")
    command = ('set -e; cc -O2 -Wall -Wextra -std=c11 -D_GNU_SOURCE $(pkg-config --cflags cairo) '
               '-I"$1" -o "$2" "$3" $(pkg-config --libs cairo) -lm')
    done = subprocess.run(["sh", "-c", command, "_", str(SRC), str(tmp / "b"), str(tmp / "b.c")],
                          capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return tmp / "b"


def _run(driver: Path, command: str):
    started = time.monotonic()
    done = subprocess.run([str(driver), command], capture_output=True, encoding="utf-8", timeout=60,
                          stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return dict(line.split("=", 1) for line in done.stdout.splitlines()), done.stderr, time.monotonic() - started


@AUTH
def test_a_login_command_that_never_answers_fails_at_the_ceiling_and_says_so(auth_driver):
    out, err, seconds = _run(auth_driver, "cat >/dev/null; exec sleep 30")   # exec: no orphan holds the pipe of the test
    assert out["rc"] == "-1" and out["role"] == ""
    assert 1.5 <= seconds < 15, seconds                       # stopped at ~2 s, not after the 30 s sleep
    assert "login command gave no answer within 2 s" in err


@AUTH
def test_a_login_command_that_answers_in_time_still_signs_in(auth_driver):
    out, err, seconds = _run(auth_driver, "cat >/dev/null; echo admin")
    assert out == {"rc": "0", "role": "admin"} and "gave no answer" not in err


@BRIDGE
def test_a_bridge_that_never_answers_fails_at_the_ceiling_and_says_so(bridge_driver):
    out, err, seconds = _run(bridge_driver, "cat >/dev/null; exec sleep 30 #")      # the action is appended to the command: a comment keeps it away from sleep
    assert out["rc"] == "-1"
    assert 1.5 <= seconds < 15, seconds
    assert "installer bridge 'validate' gave no answer within 2 s" in err


@BRIDGE
def test_a_bridge_that_answers_in_time_still_succeeds(bridge_driver):
    out, err, seconds = _run(bridge_driver, "cat >/dev/null; :")
    assert out == {"rc": "0", "error": ""} and "gave no answer" not in err
