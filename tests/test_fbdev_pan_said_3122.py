"""#3122 (C-HW-03): a failed FBIOPAN_DISPLAY is said, once per change, never per frame.

On a modern i915 the pan is what makes a frame reach the panel (backend.c, the
comment above it). ``backend_present`` threw its return code away, so a pan that
the kernel refused looked exactly like a pan that worked: the panel kept the last
frame and the log said nothing (principle 5). Behaviour that must not change: the
frame is still written, the pan is still tried every frame, and ``present`` still
returns nothing. What is new is the evidence -- one stderr line when the pan
starts failing, one when it works again, and silence while nothing changes (a
line per frame would drown the log at the screen's refresh rate).

``backend.c`` runs here against a stub of fb0 (``open``/``ioctl``/``mmap`` are
wrapped): no framebuffer, no GPU. Whether the real panel then shows the frame is
proven on metal, not here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
GUI_DIR = REPO / "native-gui"


def _pkgconfig(*pkgs: str) -> bool:
    if not shutil.which("pkg-config"):
        return False
    return subprocess.run(["pkg-config", "--exists", *pkgs], stdin=subprocess.DEVNULL).returncode == 0


NATIVE = requires_native(
    ("bash", shutil.which("bash")),
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("cairo/libdrm", _pkgconfig("cairo", "libdrm")),
    posix=True, why="backend.c is built on Linux",
)

STUB = r'''
#include <errno.h>
#include <fcntl.h>
#include <linux/fb.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>

static int fb = -1, calls = 0;

/* only /dev/fb0 exists: no tty, no KMS card -- nothing real is opened */
int __real_open(const char *path, int flags, ...);
int __wrap_open(const char *path, int flags, ...) {
    if (!strcmp(path, "/dev/fb0")) return fb = __real_open("/dev/null", O_RDWR);
    if (!strncmp(path, "/dev/", 5)) { errno = ENOENT; return -1; }
    va_list ap; va_start(ap, flags); int mode = va_arg(ap, int); va_end(ap);
    return __real_open(path, flags, mode);
}
void *__real_mmap(void *a, size_t n, int prot, int fl, int fd, off_t off);
void *__wrap_mmap(void *a, size_t n, int prot, int fl, int fd, off_t off) {
    if (fd == fb) return __real_mmap(NULL, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    return __real_mmap(a, n, prot, fl, fd, off);
}
int __real_ioctl(int fd, unsigned long req, ...);
int __wrap_ioctl(int fd, unsigned long req, ...) {
    va_list ap; va_start(ap, req); void *arg = va_arg(ap, void *); va_end(ap);
    if (fd != fb) return __real_ioctl(fd, req, arg);
    if (req == FBIOGET_VSCREENINFO) {
        struct fb_var_screeninfo *v = arg;
        memset(v, 0, sizeof *v);
        v->xres = 64; v->yres = 32; v->bits_per_pixel = 32;
        v->red.offset = 16; v->green.offset = 8; v->blue.offset = 0;
        return 0;
    }
    if (req == FBIOGET_FSCREENINFO) {
        struct fb_fix_screeninfo *f = arg;
        memset(f, 0, sizeof *f);
        f->smem_len = 64 * 32 * 4; f->line_length = 64 * 4;
        return 0;
    }
    if (req == FBIOPAN_DISPLAY) {           /* FAKE_PAN="0,22,22,0": the errno of each call, 0 = it worked */
        const char *p = getenv("FAKE_PAN");
        for (int i = 0; p && i < calls; i++) { p = strchr(p, ','); if (p) p++; }
        int e = p ? atoi(p) : 0;
        calls++;
        if (e) { errno = e; return -1; }
        return 0;
    }
    errno = ENOTTY; return -1;
}
'''

DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "backend.h"
int main(void) {
    char err[512];
    Backend *b = backend_open("fbdev", NULL, err, sizeof err);
    if (!b) { printf("open: %s\n", err); return 1; }
    const char *p = getenv("FAKE_PAN"); int n = 1;
    for (; p && (p = strchr(p, ',')); p++) n++;
    for (int i = 0; i < n; i++) backend_present(b);
    backend_close(b);
    return 0;
}
'''


def _frames(tmp_path: Path, pan: str) -> list[str]:
    """Run one ``backend_present`` per entry of ``pan``; the pan lines the GUI wrote on stderr."""
    (tmp_path / "stub.c").write_text(STUB, encoding="utf-8")
    (tmp_path / "driver.c").write_text(DRIVER, encoding="utf-8")
    binary = tmp_path / "driver"
    command = (f'set -e; cd "$1"; cc -O2 -Wall -Wextra -std=c11 -D_GNU_SOURCE -Isrc $(pkg-config --cflags cairo libdrm) '
               f'-Wl,--wrap=open -Wl,--wrap=mmap -Wl,--wrap=ioctl -o "$2" '
               f'{tmp_path / "driver.c"} {tmp_path / "stub.c"} src/backend.c $(pkg-config --libs cairo libdrm) -lm')
    built = subprocess.run(["bash", "-c", command, "_", str(GUI_DIR), str(binary)],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                         stdin=subprocess.DEVNULL, env={**os.environ, "FAKE_PAN": pan})
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return [ln for ln in ran.stderr.splitlines() if "FBIOPAN_DISPLAY" in ln]


@NATIVE
def test_a_pan_that_always_works_says_nothing(tmp_path):
    assert _frames(tmp_path, "0,0,0") == []


@NATIVE
def test_a_pan_that_keeps_failing_is_said_once_not_per_frame(tmp_path):
    lines = _frames(tmp_path, "22,22,22,22")
    assert len(lines) == 1, lines
    assert "Invalid argument" in lines[0] and "last frame" in lines[0], lines


@NATIVE
def test_a_pan_that_fails_and_recovers_says_both_changes(tmp_path):
    lines = _frames(tmp_path, "0,22,22,0,0,22")
    assert len(lines) == 3, lines
    assert "Invalid argument" in lines[0]
    assert "works again" in lines[1]
    assert "Invalid argument" in lines[2]
