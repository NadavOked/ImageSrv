"""מפת המגע (#3118), תחום החומרה -- ה-GUI הנייטיבי: C-HW-05, C-HW-10, C-HW-11.

* C-HW-11: ``run_auth`` כותב ל-stderr ``login command rc=<n> ms=<n>`` (בלי שם משתמש וסיסמה).
* C-HW-10: ``run_bridge`` כותב ``installer bridge '<action>' rc=<n> ms=<n>``, חוץ מ-``progress`` שהצליחה
  (שאילתת סקר כל כמה שניות; כשלה -- נאמר).
* C-HW-05: אחרי ``KDSETMODE KD_GRAPHICS`` ה-VT נקרא בחזרה (``KDGETMODE``): "התקבל" אינו "במצב גרפי".

הקוד האמיתי נבנה מול תחליפים (child בתהליך, ``open``/``ioctl`` עטופים ל-VT) -- אין VT, אין GPU. מה שהפאנל
מציג בפועל נבדק על ברזל, לא כאן.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_fbdev_pan_said_3122 import DRIVER as FB_DRIVER, GUI_DIR, NATIVE, STUB as FB_STUB
from test_native_ceiling_3128 import AUTH, BRIDGE, BRIDGE_DRIVER, CC, SRC, _run, auth_driver  # noqa: F401  (fixture)

BRIDGE_DRIVER_ACTION = BRIDGE_DRIVER.replace('call(&app, &b, "validate", "{}")', 'call(&app, &b, argv[2], "{}")')


@pytest.fixture(scope="module")
def action_driver(tmp_path_factory) -> Path:
    tmp = tmp_path_factory.mktemp("bridge-action")
    assert BRIDGE_DRIVER_ACTION != BRIDGE_DRIVER, "the driver no longer calls validate: update this replace"
    (tmp / "b.c").write_text(BRIDGE_DRIVER_ACTION % {"install_c": (SRC / "install.c").as_posix()}, encoding="utf-8")
    command = ('set -e; cc -O2 -Wall -Wextra -std=c11 -D_GNU_SOURCE $(pkg-config --cflags cairo) '
               '-I"$1" -o "$2" "$3" $(pkg-config --libs cairo) -lm')
    done = subprocess.run(["sh", "-c", command, "_", str(SRC), str(tmp / "b"), str(tmp / "b.c")],
                          capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return tmp / "b"


def _bridge(driver: Path, command: str, action: str) -> tuple[str, str]:
    done = subprocess.run([str(driver), command, action], capture_output=True, encoding="utf-8", timeout=60,
                          stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    return done.stdout, done.stderr


@AUTH
def test_a_login_says_its_rc_and_milliseconds_and_not_the_credentials(auth_driver):
    out, err, _ = _run(auth_driver, "cat >/dev/null; sleep 0.2; echo admin")
    assert out["rc"] == "0"
    m = re.search(r"native-gui: login command rc=0 ms=(\d+)", err)
    assert m and int(m.group(1)) >= 200, err
    assert "admin" not in err.replace("login command", "") and "pw" not in err      # the user and the password are not in the log


@AUTH
def test_a_login_that_failed_says_so_with_its_rc(auth_driver):
    out, err, _ = _run(auth_driver, "cat >/dev/null; exit 1")
    assert out["rc"] == "-1" and re.search(r"login command rc=-1 ms=\d+", err), err


@BRIDGE
def test_a_bridge_action_says_its_rc_and_milliseconds(action_driver):
    out, err = _bridge(action_driver, "cat >/dev/null; sleep 0.2 #", "apply")
    assert "rc=0" in out
    m = re.search(r"installer bridge 'apply' rc=0 ms=(\d+)", err)
    assert m and int(m.group(1)) >= 200, err


@BRIDGE
def test_a_failed_bridge_action_is_said_and_so_is_a_failed_poll(action_driver):
    for action in ("apply", "progress"):
        out, err = _bridge(action_driver, "cat >/dev/null; exit 3 #", action)
        assert "rc=-1" in out
        assert re.search(rf"installer bridge '{action}' rc=-1 ms=\d+", err), err


@BRIDGE
def test_a_poll_that_works_says_nothing(action_driver):
    out, err = _bridge(action_driver, "cat >/dev/null; : #", "progress")
    assert "rc=0" in out and "installer bridge" not in err, err


# --- C-HW-05: the VT read back ---------------------------------------------------------------

VT_STUB = FB_STUB.replace(
    'if (!strncmp(path, "/dev/", 5)) { errno = ENOENT; return -1; }',
    'if (!strcmp(path, "/dev/tty0")) return tty = __real_open("/dev/null", O_RDWR);\n'
    '    if (!strncmp(path, "/dev/", 5)) { errno = ENOENT; return -1; }').replace(
    "static int fb = -1, calls = 0;", "static int fb = -1, calls = 0, tty = -1, vtmode = 0;").replace(
    "    if (fd != fb) return __real_ioctl(fd, req, arg);",
    '    if (fd == tty && fd >= 0) {            /* FAKE_VT = ok | stale (KDSETMODE accepted, never applied) | refuse */\n'
    '        const char *v = getenv("FAKE_VT");\n'
    '        if (req == KDGETMODE) { *(int *)arg = vtmode; return 0; }\n'
    '        if (req == KDSETMODE) {\n'
    '            if (v && !strcmp(v, "refuse")) { errno = EPERM; return -1; }\n'
    '            if (!v || strcmp(v, "stale")) vtmode = (int)(long)arg;\n'
    '            return 0;\n'
    '        }\n'
    '    }\n'
    "    if (fd != fb) return __real_ioctl(fd, req, arg);").replace(
    "#include <sys/ioctl.h>", "#include <sys/ioctl.h>\n#include <linux/kd.h>")


def _vt_lines(tmp_path: Path, mode: str) -> list[str]:
    assert VT_STUB != FB_STUB and "FAKE_VT" in VT_STUB, "the fbdev stub changed shape: update the VT replaces"
    (tmp_path / "stub.c").write_text(VT_STUB, encoding="utf-8")
    (tmp_path / "driver.c").write_text(FB_DRIVER, encoding="utf-8")
    binary = tmp_path / "driver"
    command = ('set -e; cd "$1"; cc -O2 -Wall -Wextra -std=c11 -D_GNU_SOURCE -Isrc $(pkg-config --cflags cairo libdrm) '
               '-Wl,--wrap=open -Wl,--wrap=mmap -Wl,--wrap=ioctl -o "$2" '
               f'{tmp_path / "driver.c"} {tmp_path / "stub.c"} src/backend.c $(pkg-config --libs cairo libdrm) -lm')
    built = subprocess.run(["bash", "-c", command, "_", str(GUI_DIR), str(binary)],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                         env={**os.environ, "FAKE_PAN": "0", "FAKE_VT": mode})
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return [ln for ln in ran.stderr.splitlines() if "KDSETMODE" in ln or "graphics mode" in ln]


@NATIVE
def test_a_vt_that_reads_back_graphics_says_so(tmp_path):
    lines = _vt_lines(tmp_path, "ok")
    assert len(lines) == 1 and "is in graphics mode (read back)" in lines[0], lines


@NATIVE
def test_a_vt_that_accepted_the_mode_but_did_not_take_it_is_said(tmp_path):
    lines = _vt_lines(tmp_path, "stale")
    assert len(lines) == 1 and "accepted but the VT reads back mode 0" in lines[0], lines


@NATIVE
def test_a_vt_that_refuses_keeps_its_old_line(tmp_path):
    lines = _vt_lines(tmp_path, "refuse")
    assert len(lines) == 1 and "KDSETMODE KD_GRAPHICS: Operation not permitted" in lines[0], lines
