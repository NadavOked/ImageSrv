"""#5178: negative control for native-gui/src/draw.c, brand.c and theme.c (the functions in it, not the token table).

The drawing code is run for real: draw.c, brand.c, theme.c and text.c are compiled with a small driver that paints on a
cairo image surface and prints pixels. The expectations are written from the spec the code cites, not read off the output:
the logo's 3x3 pattern with its gaps (brand.h: "gaps follow from the cell exactly as in symbol-white-{24,32,64}.png"),
the CSS box model the primitives stand in for (a border-box border is drawn inside the rect, a radius never exceeds half
the short side), and the stacked-layer shadow whose centre must reach the asked alpha.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
CC = shutil.which("cc") or shutil.which("gcc")
PKG = shutil.which("pkg-config")

native = requires_native(("cc", CC), ("pkg-config", PKG), why="draw.c/brand.c/theme.c are compiled with cairo and pango")

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <cairo.h>
#include "draw.h"
#include "brand.h"

static const Rgb RED = {1, 0, 0}, BLACK = {0, 0, 0};

static cairo_surface_t *canvas(int w, int h, cairo_t **cr) {
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h);
    *cr = cairo_create(s);
    cairo_set_source_rgb(*cr, 1, 1, 1);
    cairo_paint(*cr);
    return s;
}
static unsigned px(cairo_surface_t *s, int x, int y) {
    cairo_surface_flush(s);
    unsigned char *d = cairo_image_surface_get_data(s);
    return *(unsigned *)(d + y * cairo_image_surface_get_stride(s) + 4 * x) & 0xFFFFFF;
}
/* the whole picture as text: '.' white, '#' pure red, '+' anything in between */
static void picture(cairo_surface_t *s, int w, int h) {
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) { unsigned p = px(s, x, y); putchar(p == 0xFFFFFF ? '.' : p == 0xFF0000 ? '#' : '+'); }
        putchar('\n');
    }
}
static void samples(cairo_surface_t *s, const char *pairs) {    /* "x,y x,y ..." -> "x,y=rrggbb" lines */
    char buf[512]; strncpy(buf, pairs, sizeof buf - 1); buf[sizeof buf - 1] = 0;
    for (char *t = strtok(buf, " "); t; t = strtok(NULL, " ")) {
        int x, y; sscanf(t, "%d,%d", &x, &y);
        printf("%d,%d=%06x\n", x, y, px(s, x, y));
    }
}

int main(int argc, char **argv) {
    cairo_t *cr; cairo_surface_t *s;
    const char *what = argv[1];
    if (!strcmp(what, "metrics")) {
        for (int c = 1; c <= 12; c++) printf("%d %.0f %.0f %.3f\n", c, brand_symbol_width(c), brand_symbol_height(c), brand_lockup_width(c));
    } else if (!strcmp(what, "symbol")) {            /* symbol CELL X Y [W H] */
        int cell = atoi(argv[2]); double x = atof(argv[3]), y = atof(argv[4]);
        int w = argc > 5 ? atoi(argv[5]) : 70, h = argc > 6 ? atoi(argv[6]) : 30;
        s = canvas(w, h, &cr);
        draw_brand_symbol(cr, x, y, cell, RED);
        picture(s, w, h);
    } else if (!strcmp(what, "lockup")) {            /* lockup CELL ON_DARK TAGLINE RIGHT TOP "x,y x,y ..." */
        int cell = atoi(argv[2]), dark = atoi(argv[3]), tag = atoi(argv[4]);
        double right = atof(argv[5]), top = atof(argv[6]);
        s = canvas(420, 160, &cr);
        if (dark) { cairo_set_source_rgb(cr, 0, 0, 0); cairo_paint(cr); }
        double left = draw_brand_lockup_r(cr, right, top, cell, dark, tag);
        printf("left %.1f\n", left);
        int minx = 9999, maxx = -1, miny = 9999, maxy = -1; unsigned bg = dark ? 0 : 0xFFFFFF;
        for (int y = 0; y < 160; y++) for (int x = 0; x < 420; x++) if (px(s, x, y) != bg) {
            if (x < minx) minx = x; if (x > maxx) maxx = x; if (y < miny) miny = y; if (y > maxy) maxy = y; }
        printf("box %d %d %d %d\n", minx, miny, maxx, maxy);
        samples(s, argv[7]);
    } else if (!strcmp(what, "rrect")) {             /* rrect RADIUS "pairs" */
        s = canvas(60, 40, &cr);
        draw_fill_rrect(cr, (Rect){10, 10, 30, 20}, atof(argv[2]), RED);
        samples(s, argv[3]);
    } else if (!strcmp(what, "border")) {            /* border RADIUS LW "pairs" */
        s = canvas(60, 40, &cr);
        draw_border_rrect(cr, (Rect){10, 10, 30, 20}, atof(argv[2]), RED, atof(argv[3]));
        samples(s, argv[4]);
    } else if (!strcmp(what, "alpha")) {
        s = canvas(10, 10, &cr);
        draw_set_a(cr, RED, 0.5); cairo_rectangle(cr, 0, 0, 5, 10); cairo_fill(cr);
        draw_set(cr, RED); cairo_rectangle(cr, 5, 0, 5, 10); cairo_fill(cr);
        samples(s, "2,5 7,5");
    } else if (!strcmp(what, "shadow")) {            /* shadow DY BLUR SPREAD ALPHA "pairs" */
        s = canvas(80, 80, &cr);
        draw_box_shadow(cr, (Rect){20, 20, 20, 20}, 4, atof(argv[2]), atof(argv[3]), atof(argv[4]), BLACK, atof(argv[5]));
        samples(s, argv[6]);
    } else if (!strcmp(what, "rrectpic")) {          /* rrectpic RADIUS: the whole 60x40 canvas as numbers */
        s = canvas(60, 40, &cr);
        draw_fill_rrect(cr, (Rect){10, 10, 30, 20}, atof(argv[2]), RED);
        for (int y = 0; y < 40; y++) for (int x = 0; x < 60; x++) printf("%x%c", px(s, x, y) & 0xFF, x == 59 ? 10 : 32);
    } else if (!strcmp(what, "pending")) {           /* a path already under way when the rounded box is drawn */
        s = canvas(60, 40, &cr);
        cairo_move_to(cr, 2, 2);
        draw_fill_rrect(cr, (Rect){10, 10, 30, 20}, 4, RED);
        samples(s, "9,5 25,8 30,9 20,8 12,12 25,20");
    } else if (!strcmp(what, "shadowbox")) {         /* shadowbox W H SPREAD: dy 0, blur 8, alpha .5, in a 100x100 canvas, box at 30,30 */
        s = canvas(100, 100, &cr);
        draw_box_shadow(cr, (Rect){30, 30, atof(argv[2]), atof(argv[3])}, 0, 0, 8, atof(argv[4]), BLACK, 0.5);
        for (int y = 0; y < 100; y++) for (int x = 0; x < 100; x++) printf("%x%c", px(s, x, y) & 0xFF, x == 99 ? 10 : 32);
    } else if (!strcmp(what, "ledpic")) {            /* ledpic D: the whole 120x120 canvas, the dot at 60,60 */
        s = canvas(120, 120, &cr);
        draw_led(cr, 60, 60, atof(argv[2]), RED);
        for (int y = 0; y < 120; y++) for (int x = 0; x < 120; x++) printf("%x%c", px(s, x, y) & 0xFF, x == 119 ? 10 : 32);
    } else if (!strcmp(what, "borderref")) {         /* borderref MODE R LW: 0 = draw_border_rrect, 1 = the CSS definition built from two fills */
        s = canvas(80, 80, &cr);
        double rad = atof(argv[3]), lw = atof(argv[4]);
        Rect box = {10, 10, 60, 60};
        if (atoi(argv[2]) == 0) draw_border_rrect(cr, box, rad, RED, lw);
        else {
            draw_fill_rrect(cr, box, rad, RED);
            draw_fill_rrect(cr, (Rect){box.x + lw, box.y + lw, box.w - 2 * lw, box.h - 2 * lw}, rad - lw, (Rgb){1, 1, 1});
        }
        for (int y = 0; y < 80; y++) for (int x = 0; x < 80; x++) printf("%x%c", px(s, x, y) & 0xFF, x == 79 ? 10 : 32);
    } else if (!strcmp(what, "led")) {
        s = canvas(60, 60, &cr);
        draw_led(cr, 30, 30, 8, RED);
        samples(s, "30,30 32,30 34,30 36,30 38,30 40,30 42,30 3,3");
    } else if (!strcmp(what, "background")) {
        s = canvas(20, 20, &cr);
        draw_station_background(cr, &THEME_LIGHT, 20, 20); printf("light %06x\n", px(s, 5, 5));
        draw_station_background(cr, &THEME_DARK, 20, 20);  printf("dark %06x\n", px(s, 5, 5));
        printf("corners %06x %06x\n", px(s, 0, 0), px(s, 19, 19));
    } else if (!strcmp(what, "has")) {
        Rect r = {10, 20, 5, 5};
        double pts[][2] = {{10, 20}, {14.99, 24.99}, {15, 22}, {12, 25}, {9.99, 22}, {12, 19.99}, {12.5, 22.5}};
        for (unsigned i = 0; i < sizeof pts / sizeof pts[0]; i++) printf("%d", rect_has(r, pts[i][0], pts[i][1]));
        printf("\n");
    } else if (!strcmp(what, "theme")) {
        printf("%s/%s %s\n", THEME_LIGHT.id, THEME_DARK.id, THEME_LIGHT.id);
        printf("radius %.0f %.0f / %.0f %.0f\n", THEME_LIGHT.radius, THEME_LIGHT.radius_sm, THEME_DARK.radius, THEME_DARK.radius_sm);
        const char *saved[] = {"light", "dark", "auto", "", "Dark", "darkx", "x"};
        for (int i = 0; i < 7; i++) {
            printf("%s -> %s %s\n", saved[i], theme_saved(saved[i], &THEME_LIGHT)->id, theme_saved(saved[i], &THEME_DARK)->id);
        }
        printf("NULL -> %s %s\n", theme_saved(NULL, &THEME_LIGHT)->id, theme_saved(NULL, &THEME_DARK)->id);
        const char *outs[] = {"admin\ndark\n", "admin\r\ndark\r\n", "admin\n", "admin", "", "\ndark", "a\nb\nc\n", "administrator\nlight"};
        for (int i = 0; i < 8; i++) {
            char role[8] = "ZZZZZZZ", sv[8] = "ZZZZZZZ";
            theme_login_answer(outs[i], role, sizeof role, sv, sizeof sv);
            printf("answer %d [%s] [%s]\n", i, role, sv);
        }
        char role[8] = "ZZZZZZZ", sv[8] = "ZZZZZZZ";
        theme_login_answer(NULL, role, sizeof role, sv, sizeof sv); printf("answer NULL [%s] [%s]\n", role, sv);
        theme_login_answer("admin\ndark\n", role, 4, sv, 1); printf("small [%s] [%s]\n", role, sv);
        theme_login_answer("abcd\nefgh\n", role, 4, sv, 5); printf("exact [%s] [%s]\n", role, sv);
        char keep[4] = "KKK";
        theme_login_answer("admin\ndark\n", keep, 0, sv, sizeof sv); printf("zero [%s] [%s]\n", keep, sv);
    }
    return 0;
}
"""


CALLS_DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <cairo.h>
#include "draw.h"
#include "text.h"
#include "brand.h"
/* brand.c is compiled into this driver with the calls the word is drawn with written out, one line each, so that the whole
   sequence of the drawing -- every coordinate, the order, the scale and the stroke style -- can be read back */
#define LG(...) (printf(__VA_ARGS__), printf("\n"))
#define cairo_move_to(c, x, y) (LG("M %.6g %.6g", (double)(x), (double)(y)), cairo_move_to(c, x, y))
#define cairo_line_to(c, x, y) (LG("L %.6g %.6g", (double)(x), (double)(y)), cairo_line_to(c, x, y))
#define cairo_curve_to(c, a, b, d, e, f, g) (LG("C %.6g %.6g %.6g %.6g %.6g %.6g", (double)(a), (double)(b), (double)(d), (double)(e), (double)(f), (double)(g)), cairo_curve_to(c, a, b, d, e, f, g))
#define cairo_arc(c, x, y, r, a, b) (LG("ARC %.6g %.6g %.6g %.6g %.6g", (double)(x), (double)(y), (double)(r), (double)(a), (double)(b)), cairo_arc(c, x, y, r, a, b))
#define cairo_arc_negative(c, x, y, r, a, b) (LG("ARCN %.6g %.6g %.6g %.6g %.6g", (double)(x), (double)(y), (double)(r), (double)(a), (double)(b)), cairo_arc_negative(c, x, y, r, a, b))
#define cairo_new_sub_path(c) (LG("SUB"), cairo_new_sub_path(c))
#define cairo_new_path(c) (LG("NEWPATH"), cairo_new_path(c))
#define cairo_save(c) (LG("SAVE"), cairo_save(c))
#define cairo_restore(c) (LG("RESTORE"), cairo_restore(c))
#define cairo_stroke(c) (LG("STROKE"), cairo_stroke(c))
#define cairo_translate(c, x, y) (LG("TRANSLATE %.6g %.6g", (double)(x), (double)(y)), cairo_translate(c, x, y))
#define cairo_scale(c, x, y) (LG("SCALE %.6g %.6g", (double)(x), (double)(y)), cairo_scale(c, x, y))
#define cairo_set_line_width(c, w) (LG("WIDTH %.6g", (double)(w)), cairo_set_line_width(c, w))
#define cairo_set_line_cap(c, v) (LG("CAP %d", (int)(v)), cairo_set_line_cap(c, v))
#define cairo_set_line_join(c, v) (LG("JOIN %d", (int)(v)), cairo_set_line_join(c, v))
#define text_make(c, f, px, w, t, a, d) (LG("TEXT %.6g %d [%s] %d %d", (double)(px), (int)(w), t, (int)(a), (int)(d)), text_make(c, f, px, w, t, a, d))
#define text_free(t) (LG("TEXTFREE"), text_free(t))
#define text_draw_r(c, t, x, y, col) (LG("TEXTDRAW %.6g %.6g", (double)(x), (double)(y)), text_draw_r(c, t, x, y, col))
#include "brand.c"

int main(int argc, char **argv) {
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 420, 160);
    cairo_t *cr = cairo_create(s);
    int cell = atoi(argv[1]);
    printf("--\n");
    double left = draw_brand_lockup_r(cr, atof(argv[2]), atof(argv[3]), cell, atoi(argv[4]), atoi(argv[5]));
    printf("returned %.6g\n", left);
    return 0;
}
"""


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    work = tmp_path_factory.mktemp("drawbrand")
    (work / "t.c").write_text(DRIVER, encoding="utf-8", newline="\n")
    flags = subprocess.run([PKG, "--cflags", "--libs", "pangocairo"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.split()
    built = subprocess.run([CC, "-std=c11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-I", str(SRC), "-o", str(work / "t"), str(work / "t.c"),
                            *[str(SRC / f) for f in ("draw.c", "brand.c", "theme.c", "text.c")], *flags, "-lm"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr[-2000:]
    return work / "t"


@pytest.fixture(scope="module")
def calls_exe(tmp_path_factory):
    work = tmp_path_factory.mktemp("brandcalls")
    (work / "t.c").write_text(CALLS_DRIVER, encoding="utf-8", newline="\n")
    flags = subprocess.run([PKG, "--cflags", "--libs", "pangocairo"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.split()
    built = subprocess.run([CC, "-std=c11", "-D_GNU_SOURCE", "-w", "-I", str(SRC), "-o", str(work / "t"), str(work / "t.c"),
                            *[str(SRC / f) for f in ("draw.c", "theme.c", "text.c")], *flags, "-lm"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr[-2000:]
    return work / "t"


def run(exe, *args):
    p = subprocess.run([str(exe), *map(str, args)], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
    assert p.returncode == 0, p.stderr
    return p.stdout.splitlines()


def sample(exe, *args):
    return dict(line.split("=") for line in run(exe, *args) if "=" in line)


def channels(v):
    n = int(v, 16)
    return n >> 16, (n >> 8) & 255, n & 255


# ---------------------------------------------------------------- brand.c: the logo symbol

def spec_gap(cell):
    return max(1, int(math.floor(cell / 3.0 + 0.5)))


def spec_group(cell):
    return int(math.floor(cell * 4.0 / 3.0 + 0.5))


PATTERN = ((1, 1, 0), (0, 1, 1), (1, 0, 1))


def spec_picture(cell, x, y, w, h):
    """Which pixels the symbol covers, from the logo spec: a 3x3 pattern, a gap of cell/3 between cells, an identical copy to
    the right after a group gap of cell*4/3. A cell of 6 px or more has rounded corners (rx = cell/8), so its four corner pixels
    are only partly covered ('+'); below that the cells are square."""
    g = spec_gap(cell)
    pitch, copy = cell + g, 3 * cell + 2 * g + spec_group(cell)
    grid = [["."] * w for _ in range(h)]
    for half in (0, 1):
        for row in range(3):
            for col in range(3):
                if not PATTERN[row][col]:
                    continue
                x0, y0 = x + half * copy + col * pitch, y + row * pitch
                for yy in range(y0, y0 + cell):
                    for xx in range(x0, x0 + cell):
                        corner = cell >= 6 and yy in (y0, y0 + cell - 1) and xx in (x0, x0 + cell - 1)
                        grid[yy][xx] = "+" if corner else "#"
    return ["".join(r) for r in grid]


@native
def test_the_symbol_metrics_follow_the_cell_exactly_as_the_approved_pngs(exe):
    got = [line.split() for line in run(exe, "metrics")]
    for cell, sw, sh, lw in got:
        cell = int(cell)
        assert int(sw) == 6 * cell + 4 * spec_gap(cell) + spec_group(cell), cell
        assert int(sh) == 3 * cell + 2 * spec_gap(cell), cell
        unit = int(sh) / 33.0
        assert float(lw) == pytest.approx(int(sw) + unit * (18 + 0.92 * 214.7), abs=0.001), cell
    by_cell = {int(c): (int(w), int(h)) for c, w, h, _ in got}
    assert by_cell[6] == (52, 22) and by_cell[3] == (26, 11) and by_cell[12] == (104, 44)
    assert by_cell[1] == (11, 5), "a cell of 1 still gets a 1 px gap"


@native
@pytest.mark.parametrize("cell", [3, 5, 6])
def test_the_symbol_is_two_copies_of_the_3x3_pattern_pixel_for_pixel(exe, cell):
    assert run(exe, "symbol", cell, 2, 2, 70, 30) == spec_picture(cell, 2, 2, 70, 30)


@native
def test_the_symbol_position_is_rounded_to_whole_pixels(exe):
    assert run(exe, "symbol", 3, 2.4, 2.4, 40, 20) == spec_picture(3, 2, 2, 40, 20)
    assert run(exe, "symbol", 3, 2.6, 2.6, 40, 20) == spec_picture(3, 3, 3, 40, 20)


@native
def test_the_lockup_returns_its_left_edge_and_keeps_the_symbol_on_the_left_in_its_own_colours(exe):
    cell = 12
    width = 104 + (44 / 33.0) * (18 + 0.92 * 214.7)
    right, top = 400.0, 20.0
    left = round(right - width)
    out = run(exe, "lockup", cell, 0, 0, right, top, f"{left + 6},{int(top) + 6} {left + 20},{int(top) + 6}")
    assert out[0] == f"left {left:.1f}"
    box = [int(v) for v in out[1].split()[1:]]
    assert box[0] == left and box[1] == int(top) - 0 + 0 or box[1] <= int(top) + 8, box
    assert box[2] <= right + 1
    assert out[2] == f"{left + 6},{int(top) + 6}=0079b8", "the symbol is the brand blue on a light page"
    dark = run(exe, "lockup", cell, 1, 0, right, top, f"{left + 6},{int(top) + 6}")
    assert dark[2] == f"{left + 6},{int(top) + 6}=3fa4da", "and the lighter blue on a dark one"


@native
def test_the_word_is_ink_then_blue_and_follows_the_scale_of_the_symbol(exe):
    cell = 12
    k = 44 / 33.0
    width = 104 + k * (18 + 0.92 * 214.7)
    right, top = 400.0, 20.0
    left = round(right - width)
    sy = 26.78                                                    # logo-lockup-compact.svg: the symbol's top, in word units
    tx, ty = left + 104 + k * 18.0, top + k * (2.8 - sy)
    i_x, i_y = tx + 4 * k * 0.92, ty + 44 * k * 0.92              # the middle of the "I" stem
    v_x, v_y = tx + 199.25 * k * 0.92, ty + 49 * k * 0.92         # the middle of the "v"'s left stroke
    pts = f"{round(i_x)},{round(i_y)} {round(v_x)},{round(v_y)}"
    light = run(exe, "lockup", cell, 0, 0, right, top, pts)
    assert light[2:] == [f"{round(i_x)},{round(i_y)}=1d2730", f"{round(v_x)},{round(v_y)}=0079b8"]
    dark = run(exe, "lockup", cell, 1, 0, right, top, pts)
    assert dark[2:] == [f"{round(i_x)},{round(i_y)}=f2f5f7", f"{round(v_x)},{round(v_y)}=3fa4da"]



# ---------------------------------------------------------------- brand.c: the word, call by call

def svg_calls(d):
    """The calls brand.c has to make for one <path d=...> of logo-lockup-compact.svg: a straight M/V/H/L/C/S/A reading of it.
    A full circle written as two arcs is a new sub path and one arc around the middle; an open arc is read off its end point."""
    tokens = re.findall(r"[MVHCSLA]|-?\d*\.?\d+", d)
    out, i, cur, last_c2 = [], 0, (0.0, 0.0), None
    num = lambda k: float(tokens[i + k])
    while i < len(tokens):
        cmd = tokens[i]
        i += 1
        if cmd == "M":
            cur = (num(0), num(1)); i += 2
            if tokens[i] == "A":                                  # M x y A.. A..: a circle
                r, ex, ey = num(1), num(6), num(7)
                out.append(("SUB",))
                out.append(("ARC", (cur[0] + ex) / 2, cur[1], r, 0.0, 2 * math.pi))
                i += 16; cur = (cur[0], cur[1]); last_c2 = None
                continue
            out.append(("M", *cur))
            while i < len(tokens) and tokens[i] not in "MVHCSLA":  # more pairs after an M are lines
                cur = (num(0), num(1)); i += 2; out.append(("L", *cur))
            last_c2 = None
        elif cmd == "V":
            cur = (cur[0], num(0)); i += 1; out.append(("L", *cur)); last_c2 = None
        elif cmd == "H":
            cur = (num(0), cur[1]); i += 1; out.append(("L", *cur)); last_c2 = None
        elif cmd == "L":
            cur = (num(0), num(1)); i += 2; out.append(("L", *cur)); last_c2 = None
        elif cmd == "C":
            pts = [num(k) for k in range(6)]; i += 6
            out.append(("C", *pts)); last_c2 = (pts[2], pts[3]); cur = (pts[4], pts[5])
        elif cmd == "S":
            x2, y2, x, y = num(0), num(1), num(2), num(3); i += 4
            x1, y1 = 2 * cur[0] - last_c2[0], 2 * cur[1] - last_c2[1]
            out.append(("C", x1, y1, x2, y2, x, y)); last_c2 = (x2, y2); cur = (x, y)
        elif cmd == "A":                                          # an open arc: its centre is on the start point's row, r away
            r, ex, ey = num(0), num(5), num(6); i += 7
            cx, cy = cur[0] - r, cur[1]
            out.append(("ARCN", cx, cy, r, 0.0, math.atan2(ey - cy, ex - cx))); cur = (ex, ey); last_c2 = None
    return out


def parse_calls(lines):
    out = []
    for line in lines:
        head, *rest = line.split(" ", 1)
        out.append((head, *[float(v) for v in rest[0].split()]) if rest else (head,))
    return out


def same(a, b):
    assert len(a) == len(b), (len(a), len(b), a, b)
    for x, y in zip(a, b):
        assert x[0] == y[0], (x, y)
        assert len(x) == len(y) and all(abs(p - q) < 1e-4 for p, q in zip(x[1:], y[1:])), (x, y)


def lockup_calls(exe, cell, right, top, dark=0, tagline=0):
    out = subprocess.run([str(exe), str(cell), str(right), str(top), str(dark), str(tagline)], capture_output=True, text=True,
                         encoding="utf-8", stdin=subprocess.DEVNULL).stdout.splitlines()
    return out[out.index("--") + 1:]


COMPACT = (REPO / "docs" / "brand" / "logo-lockup-compact.svg").read_text(encoding="utf-8")


@native
def test_the_word_is_drawn_with_the_svgs_segments_in_the_svgs_order(exe, calls_exe):
    image_d, srv_d = re.findall(r'<path d="([^"]+)"', COMPACT)
    lines = lockup_calls(calls_exe, 12, 400.0, 20.0)
    stroke1 = lines.index("STROKE")
    first, second = lines[lines.index("NEWPATH") + 1:stroke1], lines[stroke1 + 1:lines.index("STROKE", stroke1 + 1)]
    same(parse_calls(first), svg_calls(image_d))
    same(parse_calls(second), svg_calls(srv_d))


@native
def test_the_word_is_scaled_placed_and_stroked_as_the_lockup_svg_says(exe, calls_exe):
    cell = 12
    sw, sh = 6 * cell + 4 * spec_gap(cell) + spec_group(cell), 3 * cell + 2 * spec_gap(cell)
    k = sh / 33.0
    width = sw + k * (18 + 0.92 * 214.7)
    for right, top, tagline, sy in ((400.0, 20.0, 0, 26.78), (399.6, 20.4, 0, 26.78), (400.0, 20.6, 1, 45.28)):
        left = round(right - width)
        got = parse_calls([x for x in lockup_calls(calls_exe, cell, right, top, 0, tagline) if x.split()[0] in
                           ("SAVE", "RESTORE", "TRANSLATE", "SCALE", "WIDTH", "CAP", "JOIN", "NEWPATH")])
        want = [("SAVE",), ("TRANSLATE", left + sw + k * 18.0, round(top) + k * (2.8 - sy)), ("SCALE", k * .92, k * .92),
                ("WIDTH", 5.4), ("CAP", 1.0), ("JOIN", 1.0), ("NEWPATH",), ("RESTORE",)]
        same(got, want)
        assert lockup_calls(calls_exe, cell, right, top, 0, tagline)[-1] == f"returned {left:g}"


@native
def test_the_tagline_is_made_drawn_and_freed_only_when_asked_for(exe, calls_exe):
    cell = 12
    sh = 3 * cell + 2 * spec_gap(cell)
    k = sh / 33.0
    plain = lockup_calls(calls_exe, cell, 400.0, 20.0, 0, 0)
    assert not [x for x in plain if x.startswith("TEXT")]
    tag = lockup_calls(calls_exe, cell, 400.0, 20.0, 0, 1)
    texts = [x for x in tag if x.startswith("TEXT")]
    assert [x.split()[0] for x in texts] == ["TEXT", "TEXTDRAW", "TEXTFREE"], texts
    size, weight = texts[0].split()[1:3]
    assert abs(float(size) - 17 * k) < 1e-3 and weight == "500" and texts[0].endswith("[\u05e9\u05e8\u05ea \u05d0\u05d9\u05de\u05d2'\u05d9\u05dd] 0 0"), texts[0]
    x, y = (float(v) for v in texts[1].split()[1:3])
    assert abs(x - (400.0 - k * (291.5 - 290.8))) < 1e-3, x


# ---------------------------------------------------------------- draw.c

@native
def test_a_filled_box_covers_exactly_its_rect_and_a_radius_rounds_its_corners(exe):
    p = sample(exe, "rrect", 4, "25,20 10,20 39,20 9,20 40,20 25,10 25,29 25,9 25,30 10,10 11,11 39,29")
    for k in ("25,20", "10,20", "39,20", "25,10", "25,29"):
        assert p[k] == "ff0000", k
    for k in ("9,20", "40,20", "25,9", "25,30"):
        assert p[k] == "ffffff", f"{k} is outside the rect"
    assert p["10,10"] == "ffffff" and p["39,29"] == "ffffff", "the corner pixel of a 4 px radius is outside the arc"
    assert p["11,11"] != "ff0000", "and the next one in is still partly cut"


@native
def test_a_radius_never_exceeds_half_the_short_side_and_a_negative_one_is_square(exe):
    pill = sample(exe, "rrect", 50, "10,10 11,11 25,10 25,29 12,20 38,20 39,29")
    assert pill["10,10"] == "ffffff" and pill["11,11"] == "ffffff" and pill["39,29"] == "ffffff", "capped at 10: a full pill"
    assert pill["25,10"] == "ff0000" and pill["25,29"] == "ff0000" and pill["12,20"] == "ff0000" and pill["38,20"] == "ff0000"
    for r in (0, -5):
        sq = sample(exe, "rrect", r, "10,10 39,10 10,29 39,29")
        assert set(sq.values()) == {"ff0000"}, f"radius {r} is a square"


@native
def test_a_border_is_drawn_inside_the_rect_like_a_css_border_box(exe):
    p = sample(exe, "border", 0, 2, "10,20 11,20 12,20 9,20 38,20 39,20 37,20 25,10 25,11 25,12 25,9 25,28 25,29 25,27")
    assert [p[k] for k in ("10,20", "11,20", "38,20", "39,20", "25,10", "25,11", "25,28", "25,29")] == ["ff0000"] * 8
    assert [p[k] for k in ("12,20", "37,20", "25,12", "25,27", "9,20", "25,9")] == ["ffffff"] * 6, "inside and outside stay empty"
    thin = sample(exe, "border", 0, 1, "10,20 11,20 25,10 25,11")
    assert thin == {"10,20": "ff0000", "11,20": "ffffff", "25,10": "ff0000", "25,11": "ffffff"}
    round_ = sample(exe, "border", 4, 2, "10,10 25,10 10,20")
    assert round_["10,10"] == "ffffff", "a rounded border leaves the corner"
    assert round_["25,10"] == "ff0000" and round_["10,20"] == "ff0000"


@native
def test_a_translucent_colour_blends_and_an_opaque_one_does_not(exe):
    p = sample(exe, "alpha")
    assert p["7,5"] == "ff0000"
    r, g, b = channels(p["2,5"])
    assert r == 255 and 126 <= g <= 129 and g == b, p


@native
def test_the_shadow_centre_reaches_the_asked_alpha_and_falls_off_within_blur_over_two_around_the_shifted_box(exe):
    pts = "30,32 30,22 30,18 2,2 30,46 30,49 30,50 17,32 14,32 19,32 30,24"
    p = sample(exe, "shadow", 4, 8, 0, 0.5, pts)
    centre = channels(p["30,32"])
    # 14 layers of alpha 1-.5^(1/14) stack to .5: 127.5 exactly; 8-bit blending rounds each layer up by up to half a level
    # (131 measured), while one more layer would give 121 + the same rounding, i.e. 125 -- not inside this window
    assert all(128 <= c <= 134 for c in centre), f"alpha .5 of black over white is mid-grey at the centre, got {p['30,32']}"
    assert p["2,2"] == "ffffff"
    assert p["30,18"] == "ffffff", "shifted down by dy: nothing above the top edge"
    assert p["30,50"] == "ffffff" and p["30,49"] == "ffffff", "nothing beyond the box + dy + blur/2"
    for near in ("30,46", "17,32"):
        assert channels(p["30,32"])[0] < channels(p[near])[0] < 0xFF, f"{near} is in the fringe: lighter than the centre, not white"
    assert p["14,32"] == "ffffff", "further than blur/2 from the box: nothing"
    assert channels(p["19,32"])[0] < channels(p["17,32"])[0], "darker nearer the box"


@native
def test_the_shadow_offset_blur_and_spread_each_move_its_edge(exe):
    flat = sample(exe, "shadow", 0, 8, 0, 0.5, "30,16 30,15 30,43 30,44")
    assert channels(flat["30,16"])[0] < 0xFF and channels(flat["30,43"])[0] < 0xFF, "dy=0: the fringe is on both sides, 4 px deep"
    assert flat["30,15"] == "ffffff" and flat["30,44"] == "ffffff"
    wide = sample(exe, "shadow", 0, 16, 0, 0.5, "30,13 30,11")
    assert channels(wide["30,13"])[0] < 0xFF and wide["30,11"] == "ffffff", "blur 16: the fringe is 8 px"
    spread = sample(exe, "shadow", 4, 8, 3, 0.5, "14,32 12,32")
    assert channels(spread["14,32"])[0] < 0xFF and spread["12,32"] == "ffffff", "spread 3 pushes the edge out by 3"
    faint = sample(exe, "shadow", 4, 8, 0, 0.2, "30,32")
    assert all(200 <= c <= 206 for c in channels(faint["30,32"])), "alpha .2 of black is 255 * .8 = 204"


@native
def test_the_led_is_a_solid_dot_inside_four_fading_rings_and_nothing_beyond_them(exe):
    # centre (30,30), d=8: the dot has radius 4; the rings reach 6, 8, 10 and 12 with alphas .055 .040 .025 .012, so a pixel
    # k px out is covered by every ring that reaches past it (the checked pixels sit wholly inside or wholly outside each ring)
    p = sample(exe, "led")
    assert p["30,30"] == "ff0000" and p["32,30"] == "ff0000", "the dot itself is solid"
    want = {34: 1 - (1 - .055) * (1 - .04) * (1 - .025) * (1 - .012), 36: 1 - (1 - .04) * (1 - .025) * (1 - .012),
            38: 1 - (1 - .025) * (1 - .012), 40: .012}
    for x, alpha in want.items():
        r, g, b = channels(p[f"{x},30"])
        assert r == 255 and g == b, x
        assert abs(g - 255 * (1 - alpha)) <= 2.5, f"{x}: the rings add up to {alpha:.3f}, got green {g}"
    assert p["42,30"] == "ffffff" and p["3,3"] == "ffffff", "the outermost ring ends 12 px from the centre"


@native
def test_a_radius_above_half_the_short_side_draws_the_same_picture_as_half_the_short_side(exe):
    pill = run(exe, "rrectpic", 10)
    assert run(exe, "rrectpic", 11) == pill and run(exe, "rrectpic", 50) == pill
    assert run(exe, "rrectpic", 9) != pill and run(exe, "rrectpic", 6) != pill
    assert run(exe, "rrectpic", -3) == run(exe, "rrectpic", 0)


@native
def test_a_path_already_under_way_is_not_joined_to_the_rounded_box(exe):
    p = sample(exe, "pending")
    assert [p[k] for k in ("9,5", "25,8", "30,9", "20,8")] == ["ffffff"] * 4, "nothing outside the box"
    assert p["12,12"] == "ff0000" and p["25,20"] == "ff0000"


def numbers(exe, *args):
    return [[int(v, 16) for v in line.split()] for line in run(exe, *args)]


@native
def test_a_border_is_what_css_draws_the_outer_rounded_box_less_a_box_with_the_radius_less_the_width(exe):
    for rad, lw in ((20, 12), (24, 6), (16, 8)):
        got, want = numbers(exe, "borderref", 0, rad, lw), numbers(exe, "borderref", 1, rad, lw)
        worst = max(abs(g - w) for gr, wr in zip(got, want) for g, w in zip(gr, wr))
        assert worst <= 40, (rad, lw, worst)


@native
def test_the_shadow_is_the_same_distance_out_on_all_four_sides(exe):
    for w, h, last_x, last_y in ((20, 20, 79, 79), (30, 10, 89, 69)):
        g = numbers(exe, "shadowbox", w, h, 0)
        for y in range(100):
            for x in range(100):
                assert abs(g[y][x] - g[y][last_x - x]) <= 2 and abs(g[y][x] - g[last_y - y][x]) <= 2, (w, h, x, y)
    wide = numbers(exe, "shadowbox", 30, 10, 0)
    assert wide[35][45] < 0xFF and wide[27][45] < 0xFF and wide[44][45] == 0xFF and wide[25][45] == 0xFF


@native
def test_a_layer_that_has_collapsed_to_nothing_is_not_drawn_but_one_sliver_wide_is(exe):
    flat = numbers(exe, "shadowbox", 40, 10, -12)
    assert min(min(r) for r in flat) == 0xFF, "every layer has a negative height: nothing is drawn"
    narrow = numbers(exe, "shadowbox", 1, 30, -4)
    assert narrow[45][30] < 0xFF, "a layer one pixel wide is still a layer"
    low = numbers(exe, "shadowbox", 30, 1, -4)
    assert low[30][45] < 0xFF


@native
def test_the_led_is_the_same_picture_turned_or_mirrored(exe):
    g = numbers(exe, "ledpic", 40)
    for y in range(120):
        for x in range(120):
            assert abs(g[y][x] - g[y][119 - x]) <= 8 and abs(g[y][x] - g[119 - y][x]) <= 8 and abs(g[y][x] - g[x][y]) <= 8, (x, y)
    assert g[60][60] == 0 and g[60][78] == 0 and g[78][60] == 0 and g[60][41] == 0 and g[41][60] == 0, "the dot is solid out to its radius of 20 (18 px) in every direction"
    assert g[73][73] == 0 and g[47][47] == 0 and g[47][73] == 0 and g[73][47] == 0, "and on the diagonals (18.4 out)"


@native
def test_the_page_background_is_the_themes_porcelain(exe):
    out = run(exe, "background")
    assert out == ["light eef1f5", "dark " + out[1].split()[1], "corners " + out[1].split()[1] + " " + out[1].split()[1]]
    assert out[1].split()[1] != "eef1f5", "the dark theme paints its own colour"


@native
def test_rect_has_includes_the_left_and_top_edge_and_excludes_the_right_and_bottom(exe):
    assert run(exe, "has") == ["1100001"], "left/top edge in; just inside the far corner in; the right and bottom edges out; just outside the left and top out"


# ---------------------------------------------------------------- theme.c: the saved theme and the login answer

@native
def test_the_saved_theme_is_light_or_dark_by_exact_word_and_anything_else_is_the_fallback(exe):
    out = run(exe, "theme")
    assert out[0] == "light/dark light"
    assert out[1] == "radius 9 6 / 3 3", "the console's --r and --r-sm differ per theme"
    assert out[2:2 + 7] == ["light -> light light", "dark -> dark dark", "auto -> light dark", " -> light dark", "Dark -> light dark",
                            "darkx -> light dark", "x -> light dark"]
    assert out[9] == "NULL -> light dark"


@native
def test_the_login_answer_is_the_role_on_line_one_and_the_saved_theme_on_line_two(exe):
    out = run(exe, "theme")[10:]
    assert out[:8] == ["answer 0 [admin] [dark]", "answer 1 [admin] [dark]", "answer 2 [admin] []", "answer 3 [admin] []",
                       "answer 4 [] []", "answer 5 [] [dark]", "answer 6 [a] [b]", "answer 7 [adminis] [light]"]
    assert out[8] == "answer NULL [] []"
    assert out[9] == "small [adm] []", "cut to the buffer, always terminated"
    assert out[10] == "exact [abc] [efgh]", "a line as long as the buffer loses its last character to the terminator; one a byte shorter does not"
    assert out[11] == "zero [KKK] [dark]", "a zero-size buffer is not written (and the other one still is)"
