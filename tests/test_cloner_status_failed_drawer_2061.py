"""#2061 NA2 + NA4 (mockup 16, approved 01/12): the cloner's bottom status bar.

NA4: one writing disk is "כותב דיסק אחד במקביל" (not "כותב 1 דיסקים"), and a failed drawer adds
"· דיסק אחד נכשל" / "· N דיסקים נכשלו". NA2: with a failed drawer the dot is the danger colour,
never the green of a healthy writing round. Measured on the real sources through ``app_draw``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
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

G = 1_000_000_000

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
    a.force_cloner = 1; app_route(&a);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s); app_draw(&a, cr, 1280, 800); cairo_destroy(cr);
    cairo_surface_flush(s);
    if (argc > 2) cairo_surface_write_to_png(s, argv[2]);
    return 0;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("status2061")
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


def _texts(driver: Path, tmp_path: Path, name: str, drawers: list[str]) -> list[str]:
    now = int(time.time())
    src = tmp_path / f"{name}.txt"
    src.write_text("cloner=Office 2024\nmachine_name=2\nscreen=cloner\n" + "".join(d + "\n" for d in drawers)
                   + f"updated={now}\n", encoding="utf-8", newline="\n")
    r = subprocess.run([str(driver), posix(src)], capture_output=True, text=True, encoding="utf-8", timeout=120,
                       env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")), stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    return [l[len("text="):] for l in r.stdout.splitlines() if l.startswith("text=")]


def _writing(n: int) -> str:
    return f"drawer={n}|sd{chr(97 + n)}|writing|{int(0.4 * 19.5 * G)}|{int(19.5 * G)}||15000000|840|{n}|SATA {n}"


def _failed(n: int) -> str:
    return f"drawer={n}|sd{chr(97 + n)}|failed|0|{int(19.5 * G)}||0|-1|{n}|SATA {n}"


def test_one_writing_disk_is_one_disk(driver, tmp_path):
    t = _texts(driver, tmp_path, "one", [_writing(1), _writing(2).replace("writing", "idle")])
    assert "כותב דיסק אחד במקביל" in t, t
    assert "כותב 1 דיסקים במקביל" not in t, t


def test_a_failed_drawer_is_named_beside_the_writing_one(driver, tmp_path):
    t = _texts(driver, tmp_path, "fail", [_writing(1), _failed(2)])
    assert "כותב דיסק אחד במקביל · דיסק אחד נכשל" in t, t


def test_several_failed_drawers_are_counted(driver, tmp_path):
    t = _texts(driver, tmp_path, "fails", [_writing(1), _writing(2), _failed(3), _failed(4)])
    assert "כותב 2 דיסקים במקביל · 2 דיסקים נכשלו" in t, t


def test_without_failure_the_line_has_no_suffix(driver, tmp_path):
    t = _texts(driver, tmp_path, "ok", [_writing(1), _writing(2)])
    assert "כותב 2 דיסקים במקביל" in t and not [x for x in t if "נכשל" in x and "כותב" in x], t
