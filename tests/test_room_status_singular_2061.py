"""#2061 NA4, the room screen (mockup 16, approved 01/12): the bottom status line of the room says "יעד אחד מחובר", not "1 יעדים מחוברים".

The cloner's line (`כותב דיסק אחד במקביל`) was done in `test_cloner_status_failed_drawer_2061.py`; the room's line, with no round open, counted the
awake machines with `%d יעדים מחוברים` for every number. One awake machine is one target. Measured on the real sources through ``app_draw``
(the text handed to ``text_make``), like the cloner's test.

Negative control: see the PR body -- `native-gui/src/screens.c` at the base.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, GUI, _pkgconfig, posix

pytestmark = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)

DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lcui.h"
#include "state.h"
#include "screens_rounds.h"
#include "text.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
Text __real_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir);
Text __wrap_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir) {
    if (utf8) printf("text=%s\n", utf8);
    return __real_text_make(cr, font, px, weight, utf8, width_px, dir);
}
int main(int argc, char **argv) {
    static App a; a.theme = &THEME_LIGHT;
    if (argc < 2) return 2;
    FILE *f = fopen(argv[1], "r"); if (!f) return 3;
    state_parse(&a.st, f); fclose(f);
    a.signed_in = 1; a.mode = MODE_ROOM; app_route(&a);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s); app_draw(&a, cr, 1280, 800); cairo_destroy(cr);
    return 0;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("room2061")
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=30).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-Wl,--wrap=text_make -o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def _machine(n: int, awake: int) -> str:
    return f"machine=משכפל-{n}|aa:bb:cc:00:00:0{n}|{awake}|0|0|idle|-1|0||0"


def _texts(driver: Path, tmp_path: Path, name: str, awake: list[int]) -> list[str]:
    src = tmp_path / f"{name}.txt"
    src.write_text("screen=room\n" + "".join(_machine(i + 1, a) + "\n" for i, a in enumerate(awake)),
                   encoding="utf-8", newline="\n")
    r = subprocess.run([str(driver), posix(src)], capture_output=True, text=True, encoding="utf-8", timeout=120,
                       env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")), stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    return [l[len("text="):] for l in r.stdout.splitlines() if l.startswith("text=")]


def test_one_awake_target_is_one_target(driver, tmp_path):
    t = _texts(driver, tmp_path, "one", [1, 0])
    assert "יעד אחד מחובר" in t, t
    assert "1 יעדים מחוברים" not in t, t


def test_several_awake_targets_are_counted(driver, tmp_path):
    t = _texts(driver, tmp_path, "three", [1, 1, 1, 0])
    assert "3 יעדים מחוברים" in t, t


def test_none_awake_says_so_with_a_zero(driver, tmp_path):
    t = _texts(driver, tmp_path, "zero", [0, 0])
    assert "0 יעדים מחוברים" in t, t
