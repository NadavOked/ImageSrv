"""#3996 (mockup 13, owner 01/12): the "שיכפול מקומי" card on "איך להפעיל את המחשב?"
is grey, with its reason, whenever it cannot be chosen -- and the reason is the true one.

``lc_local=1`` -- the card is offered. ``lc_local=0`` -- one disk, "אין לאן להעתיק" (as before).
``lc_local=`` (empty or missing: the agent has not said how many disks it has) is neither of
those, and drawing it as "one disk" told the operator a thing nobody had checked; it is
"המחשב עוד מכין את הרשימה. אפשר לבחור בעוד רגע." And in all three the click and key 2 are
dead exactly when the card is grey (a key that does nothing was the Issue).

Driven through the real production sources; only ``text_make`` is wrapped, to see the words.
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
#include "widgets.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
Text __real_text_make(cairo_t *, Font, double, int, const char *, int, Dir);
Text __wrap_text_make(cairo_t *cr, Font f, double px, int w, const char *s, int wp, Dir d) {
    printf("T %s\n", s);
    return __real_text_make(cr, f, px, w, s, wp, d);
}
int main(int argc, char **argv) {
    static App a; a.theme = &THEME_LIGHT; a.force_cloner = 1;
    FILE *f = fopen(argv[1], "r"); if (!f) return 2;
    state_parse(&a.st, f); fclose(f); lc_after_reload(&a); app_route(&a);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s); app_draw(&a, cr, 1280, 800);
    for (int h = 0; h < a.nhits; h++) if (a.hits[h].id == HIT_LC_BOOT_LOCAL) printf("H local\n");
    cairo_destroy(cr); cairo_surface_destroy(s);
    for (int i = 2; i < argc; i++) {
        Event e; memset(&e, 0, sizeof e); e.type = UIEV_CHAR; e.ch = argv[i][0];
        lc_handle(&a, &e);
    }
    return 0;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("bootcard3996")
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-Wl,--wrap=text_make -o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def run(driver: Path, tmp_path: Path, state: str, *keys: str) -> list[str]:
    path = tmp_path / "state.txt"
    path.write_text(state, encoding="utf-8", newline="\n")
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"))
    out = subprocess.run([str(driver), posix(path), *keys], capture_output=True, text=True, encoding="utf-8",
                         timeout=120, env=env, stdin=subprocess.DEVNULL)
    assert out.returncode == 0, out.stderr
    return [l for l in out.stdout.splitlines() if l]


BOOT = "lc_screen=boot\nlc_boot=2000000000|0|1999999990\n"
WAIT_WORDS = "T המחשב עוד מכין את הרשימה. אפשר לבחור בעוד רגע."
ONE_WORDS = "T במחשב יש דיסק אחד — אין לאן להעתיק."
READY_WORDS = "T הדיסקים שיוגדרו כיעד יימחקו. לפני כן יוצג אישור."


def test_an_agent_that_has_not_said_is_not_a_machine_with_one_disk(driver, tmp_path):
    for state in (BOOT + "lc_local=\n", BOOT):       # "" and no record at all
        out = run(driver, tmp_path, state)
        assert WAIT_WORDS in out, (state, out)
        assert ONE_WORDS not in out and READY_WORDS not in out, out


def test_one_disk_and_two_disks_say_what_they_said_before(driver, tmp_path):
    one = run(driver, tmp_path, BOOT + "lc_local=0\n")
    assert ONE_WORDS in one and WAIT_WORDS not in one, one
    two = run(driver, tmp_path, BOOT + "lc_local=1\n")
    assert READY_WORDS in two and WAIT_WORDS not in two and ONE_WORDS not in two, two


def test_the_card_takes_a_click_only_when_it_is_offered(driver, tmp_path):
    assert "H local" in run(driver, tmp_path, BOOT + "lc_local=1\n")
    for state in (BOOT + "lc_local=\n", BOOT + "lc_local=0\n"):
        assert "H local" not in run(driver, tmp_path, state), state


def test_key_2_sends_nothing_while_the_card_is_grey(driver, tmp_path):
    for state in (BOOT + "lc_local=\n", BOOT + "lc_local=0\n"):
        sent = [l for l in run(driver, tmp_path, state, "2") if l.startswith("boot-")]
        assert "boot-local" not in sent, (state, sent)
    sent = [l for l in run(driver, tmp_path, BOOT + "lc_local=1\n", "2") if l.startswith("boot-")]
    assert "boot-local" in sent, sent
