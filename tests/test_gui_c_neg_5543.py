"""#5543 -- the pointer over a class card and the `end_poweroff` record on the failure card, which a one-shot `--png` cannot reach.

`--png` renders one card with no pointer (`hovered()` is always false there), and `main.c` zeroes `end_poweroff_at` for every card
but the two end cards, so the failure card's `s->end_poweroff_at <= 0` is always true. Both were found as surviving mutants in
#5488 (31 of 31 and 13 of 13 tests still passed). Nothing in production changes here: one small C driver is linked with the real
sources (every `.c` of the GUI but `main.c`, as `test_gui_c_neg_5266.py` and `EMPHASIS_DRIVER` of `test_cloner_gui.py` do), so it
can put the pointer in `App` by hand, parse a state file with `state_parse` (which keeps `end_poweroff_at` as the file says), and
call `screen_class` and `screen_failure` itself.

* class card: a card with no machines is dimmed and **stays plain** under the pointer (`.menu-card.dim:hover`), while a card with
  machines changes under the same pointer -- the second is the guard that the pointer reaches the card at all.
* failure card: "המחשב נשאר דלוק — לא ייכבה לבד" is drawn while the machine is held with no count to power-off (no record, or the
  unlimited `epoch 0 + held 1` of #2024), and is not drawn while #1560 counts to power-off.

Mutants this file kills (one line of production code each, built with the same flags as the driver):
* `native-gui/src/screens_class.c`: `int hov = !dim && hovered(a, c);` -> `int hov = hovered(a, c);`
* `native-gui/src/screens_failure.c`: `s->fail_hold && s->end_poweroff_at <= 0` -> `s->fail_hold`
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_cloner_gui import GUI, _pkgconfig, _png_rgb, posix

GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui is built on the lab only",
)

DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lcui.h"
#include "state.h"
#include "screens_rounds.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
Text __real_text_make(cairo_t *, Font, double, int, const char *, int, Dir);
Text __wrap_text_make(cairo_t *cr, Font f, double px, int w, const char *s, int wp, Dir d) {
    printf("T %s\n", s);
    return __real_text_make(cr, f, px, w, s, wp, d);
}
static App a;
static void paint(cairo_t *cr) { draw_set(cr, a.theme->porcelain); cairo_paint(cr); }
/* argv: <class|failure> <light|dark> <state file> <png> [<index of the class card the pointer is on>] */
int main(int argc, char **argv) {
    if (argc < 5) return 2;
    a.theme = !strcmp(argv[2], "dark") ? &THEME_DARK : &THEME_LIGHT;
    a.scale = 1; a.fixed_clock = 1;
    FILE *f = fopen(argv[3], "r"); if (!f) return 3;
    state_parse(&a.st, f); fclose(f);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s);
    paint(cr);
    if (!strcmp(argv[1], "failure")) {
        screen_failure(&a, cr, 1280, 800, 48);
    } else {
        screen_class(&a, cr, 1280, 800, 48);                    /* the first pass has no pointer: it only finds the cards */
        for (int i = 0; i < a.nhits; i++)
            if (a.hits[i].id >= HIT_CLASS_BASE && a.hits[i].id < HIT_CLASS_BASE + MAX_CLASSES)
                printf("H %d %.0f %.0f %.0f %.0f\n", a.hits[i].id - HIT_CLASS_BASE, a.hits[i].r.x, a.hits[i].r.y, a.hits[i].r.w, a.hits[i].r.h);
        int on = argc > 5 ? atoi(argv[5]) : -1;
        for (int i = 0; on >= 0 && i < a.nhits; i++) {
            if (a.hits[i].id != HIT_CLASS_BASE + on) continue;
            a.ptr_x = a.hits[i].r.x + a.hits[i].r.w / 2; a.ptr_y = a.hits[i].r.y + a.hits[i].r.h / 2; a.ptr_visible = 1;
            a.nhits = 0; paint(cr);
            screen_class(&a, cr, 1280, 800, 48);                /* the second pass, with the pointer on that card */
            break;
        }
    }
    cairo_status_t status = cairo_surface_write_to_png(s, argv[4]);
    cairo_destroy(cr); cairo_surface_destroy(s);
    return status == CAIRO_STATUS_SUCCESS ? 0 : 4;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory):
    d = tmp_path_factory.mktemp("drv5543")
    (d / "driver.c").write_text(DRIVER, encoding="utf-8", newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=GUI, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=30, check=False)
    assert srcs.returncode == 0 and srcs.stdout.split(), srcs.stderr
    build = subprocess.run(
        ["bash", "-c", ('cc -O2 -D_FORTIFY_SOURCE=2 -Wall -Wextra -Werror -std=c11 -D_GNU_SOURCE -I"$1/src" '
                        '$(pkg-config --cflags pangocairo cairo libdrm) -Wl,--wrap=text_make '
                        '-o "$2" "$3" "${@:4}" $(pkg-config --libs pangocairo cairo libdrm) -lm'),
         "_", posix(GUI), posix(d / "driver"), posix(d / "driver.c"),
         *[posix(GUI / s) for s in srcs.stdout.split() if not s.endswith("main.c")]],
        capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL, check=False)
    assert build.returncode == 0, build.stderr
    return d / "driver"


def run_driver(driver: Path, tmp_path: Path, mode: str, theme: str, state: str, on: int | None = None, name: str = "f"):
    """(the lines the driver printed, the PNG it drew). The same state text and the same sizes, so two calls differ only in `on`."""
    source, png = tmp_path / f"{name}.txt", tmp_path / f"{name}.png"
    source.write_text(state, encoding="utf-8", newline="\n")
    args = [str(driver), mode, theme, posix(source), posix(png)] + ([] if on is None else [str(on)])
    run = subprocess.run(args, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, check=False, encoding="utf-8",
                         env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")))
    assert run.returncode == 0, (run.returncode, run.stderr)
    return run.stdout.splitlines(), _png_rgb(png)


# ---- the class card -------------------------------------------------------------------------------------------------------

CLASSES = "class=a|כיתה א|12\nclass=b|כיתה ריקה|0\nclass=c|כיתה ג|7\n"


def _cards(lines: list[str]) -> dict[int, tuple[int, int, int, int]]:
    out = {}
    for line in lines:
        if line.startswith("H "):
            i, x, y, w, h = (int(v) for v in line.split()[1:])
            out[i] = (x, y, w, h)
    return out


def _changed_rows(one, two, rect) -> int:
    """How many pixel rows of `rect` differ between two renders of the same size (0 = the card is identical)."""
    width, _, ch, px1 = one
    px2 = two[3]
    x, y, w, h = rect
    return sum(px1[(yy * width + x) * ch:(yy * width + x + w) * ch] != px2[(yy * width + x) * ch:(yy * width + x + w) * ch]
               for yy in range(y, y + h))


@GUI_BUILD
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_class_with_no_machines_stays_plain_under_the_pointer_and_one_with_machines_does_not(driver, tmp_path, theme):
    lines, off = run_driver(driver, tmp_path, "class", theme, CLASSES, name="off")
    cards = _cards(lines)
    assert sorted(cards) == [0, 1, 2], f"the three cards must be on the screen: {lines}"
    _, on_dim = run_driver(driver, tmp_path, "class", theme, CLASSES, on=1, name="dim")
    dim_rows = _changed_rows(on_dim, off, cards[1])
    assert dim_rows == 0, f"the dimmed card (no machines) must not take the hover look: {dim_rows} of its {cards[1][3]} pixel rows changed"
    assert on_dim == off, "nothing at all changes on the screen when the pointer is on the dimmed card"
    _, on_live = run_driver(driver, tmp_path, "class", theme, CLASSES, on=0, name="live")
    assert _changed_rows(on_live, off, cards[0]) > 0, "guard: the card with machines does change under the same pointer"
    assert _changed_rows(on_live, off, cards[1]) == 0, "and only that card: the pointer is not on the dimmed one"
    assert _changed_rows(on_live, off, cards[2]) == 0


# ---- the failure card -----------------------------------------------------------------------------------------------------

HOLD_WORDS = "המחשב נשאר דלוק — לא ייכבה לבד"
FAIL = "fail=bad|{hold}|הכתיבה נכשלה|the write failed|cloner\n"
FUTURE = 99999999999          # an epoch in the year 5138: "counting to power-off" for as long as the test lives


def _says_hold(driver, tmp_path, state, name):
    lines, _ = run_driver(driver, tmp_path, "failure", "light", state, name=name)
    assert "T הכתיבה נכשלה" in lines, f"the failure card itself must be drawn: {lines}"
    return f"T {HOLD_WORDS}" in lines


@GUI_BUILD
def test_the_held_machine_says_it_will_not_power_off_by_itself_only_while_nothing_counts_to_power_off(driver, tmp_path):
    held = FAIL.format(hold=1)
    assert _says_hold(driver, tmp_path, held, "held"), "held, no end_poweroff record: it stays on"
    assert _says_hold(driver, tmp_path, held + "end_poweroff=0|partial|0|1|1\n", "unlimited"), \
        "#2024: epoch 0 and held 1 is no count: it stays on, so the words stay"
    assert not _says_hold(driver, tmp_path, held + f"end_poweroff={FUTURE}|failed|0|1|0\n", "counting"), \
        "#1560: a count to power-off is running: the machine does not stay on, so the words must go"
    assert not _says_hold(driver, tmp_path, FAIL.format(hold=0), "not-held"), "not held: no words, as before"
    assert not _says_hold(driver, tmp_path, FAIL.format(hold=0) + f"end_poweroff={FUTURE}|failed|0|1|0\n", "not-held-counting")
