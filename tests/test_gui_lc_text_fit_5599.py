"""#5599 -- two lines of the native local-clone screens that were laid out with no width and hung out of their place.

Found on a QEMU stick at 1280x800 while the source was not measured (16/12):

1. the progress screen's "הזמן שנותר לא ידוע — הסך לא נמדד" sits under the big "—" and was drawn from the number's right edge to the
   LEFT, as wide as it is: out of the window (x=188 down to x<0);
2. the source screen's "כמה יועתק: לא נמדד — <why>" (the why is up to 200 bytes) sat at the left and ran on to the right, over the
   lead ("בחרו איזה דיסק הוא המקור...") that owns the rest of the row.

The real screens are drawn (`app_draw` of a state file, as test_lc_ntfs_note_gui_2009.py does) and the binary logs where each string is
drawn (`IMAGESRV_GUI_BOXLOG`, `text_draw`): the test reads boxes, so a string cut by the window or drawn over another is a number, not a
guess. What it does not do: look at a PNG (the new screenshot is attached to the PR), run on 1920x1080, or reach `lc_hero_eta`'s other
callers (`screens_room.c`, `screens_cloner.c`), which draw the same function.

Mutants this file kills (one line of production code each):
* `native-gui/src/lcbay.c`: `text_make_capped(cr, FONT_SANS, stack ? 12 : 13, 400, l1, 250, DIR_RTL)` -> `text_make(cr, FONT_SANS, stack ? 12 : 13, 400, l1, 0, DIR_RTL)`
* `native-gui/src/lcbay.c`: `x0 + ew - tlt.w` -> `x0 + tb.w - tlt.w`
* `native-gui/src/screens_local.c`: `text_make_capped(cr, FONT_SANS, 16, 600, s2, 318, DIR_RTL)` -> `text_make(cr, FONT_SANS, 16, 600, s2, 0, DIR_RTL)`
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, GUI, _pkgconfig, posix
from test_native_local_clone import DISKS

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
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
/* argv: <state file> <width> <height>        -- a whole screen of a state file
 *       hero <x0> <xr> <the end line>        -- lc_hero_eta alone, a "—" for the big number and that line under it
 * The boxes of the strings go where IMAGESRV_GUI_BOXLOG says. */
int main(int argc, char **argv) {
    static App a; a.theme = &THEME_LIGHT; a.force_cloner = 1;
    cairo_surface_t *s; cairo_t *cr;
    if (argc >= 5 && !strcmp(argv[1], "hero")) {
        s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 400); cr = cairo_create(s);
        const LcEta e = { "", argv[4], "", 0 };
        lc_hero_eta(&a, cr, atof(argv[2]), atof(argv[3]), 20, "שיכפול מקומי", "מעתיק דיסק 1", "המקור נקרא פעם אחת", "—", &e, 0);
        printf("hero\n");
    } else {
        if (argc < 4) return 2;
        FILE *f = fopen(argv[1], "r"); if (!f) return 3; state_parse(&a.st, f); fclose(f); lc_after_reload(&a);
        app_route(&a);
        int w = atoi(argv[2]), h = atoi(argv[3]);
        s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, w, h); cr = cairo_create(s); app_draw(&a, cr, w, h);
        printf("view=%d\n", lc_view(&a));
    }
    cairo_destroy(cr); cairo_surface_destroy(s);
    return 0;
}
'''

HEAD = "lc_screen=local\nlc_inv=done\n"
WHY_SHORT = "אין גישה לדיסק"
# 174 bytes of Hebrew: a long reason, under the 200 bytes src_copy_why holds
WHY_LONG = ("מחיצה 3 אינה נקראת: מערכת הקבצים שלה אינה מוכרת, והמחיצה לא נמדדה. "
            "ההעתקה תמשיך בגודל המחיצה כולה")
VIEW_PROGRESS = 1   # lcui.h LCVIEW_PROGRESS
PROGRESS_TEXT = "הזמן שנותר לא ידוע — הסך לא נמדד"
SOURCE_LEAD = "בחרו איזה דיסק הוא המקור"
BIDI = dict.fromkeys(range(0x2066, 0x206A)) | {0x200E: None, 0x200F: None}


def source_state(why: str) -> str:
    return DISKS + f"lc_src=sdc|done|-1|{why}\nlc_fit=sda|fits|480103981056|\nlc_fit=sdb|fits|480103981056|\n"


def progress_state() -> str:
    """Copying, the total not measured (`lc_run`'s second field is `null`): the hero says so under a "—"."""
    return (DISKS.replace("lc_phase=idle", "lc_phase=copying") + "lc_src=sdc|done\nlc_fit=sda|fits|480103981056|\n"
            "lc_run=sdc|null|55100000000|399|0||3|\nlc_tgt=sda|writing|55100000000|3|2||||||||\n")


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("lcfit5599")
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=30, check=False).stdout.split()
    assert srcs, "no GUI sources listed"
    build = subprocess.run([BASH, "-c", 'cc -O2 -D_FORTIFY_SOURCE=2 -Wall -Wextra -Werror -std=c11 -D_GNU_SOURCE -I"$1/src" '
                            '$(pkg-config --cflags pangocairo cairo libdrm) -o "$2" "$3" ${@:4} '
                            '$(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"),
                            *[posix(GUI / s) for s in srcs if not s.endswith("main.c")]],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL, check=False)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def _run(driver: Path, tmp_path: Path, args: list[str], name: str):
    log = tmp_path / f"{name}.boxes"
    log.unlink(missing_ok=True)
    run = subprocess.run([str(driver), *args], capture_output=True, text=True, encoding="utf-8", timeout=120,
                         stdin=subprocess.DEVNULL, check=False,
                         env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"), IMAGESRV_GUI_BOXLOG=posix(log)))
    assert run.returncode == 0, run.stderr
    return run, log


def hero(driver: Path, tmp_path: Path, x0: int, xr: int, line: str, name: str = "h"):
    """The boxes of `lc_hero_eta` alone, drawn between x0 and xr with a "—" for its big number and <line> under it."""
    run, log = _run(driver, tmp_path, ["hero", str(x0), str(xr), line], name)
    return run.stdout, _read(log)


def boxes(driver: Path, tmp_path: Path, state: str, size: str = "1280x800", name: str = "s"):
    """[(x0, y0, x1, y1, text)] of every string the screen drew."""
    st = tmp_path / f"{name}.txt"
    st.write_text(state, encoding="utf-8", newline="\n")
    w, h = size.split("x")
    run, log = _run(driver, tmp_path, [posix(st), w, h], name)
    return run.stdout, _read(log)


def _read(log: Path):
    out = []
    for line in log.read_text(encoding="utf-8").splitlines():
        if "\t" in line and not line.startswith("@@"):
            box, text = line.split("\t", 1)
            x0, y0, x1, y1 = (int(v) for v in box.split())
            out.append((x0, y0, x1, y1, text.translate(BIDI)))
    return out


def overlap(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1


def only(found, needle, exact=False):
    hits = [b for b in found if (b[4] == needle if exact else needle in b[4])]
    assert len(hits) == 1, (needle, [b[4][:50] for b in found])
    return hits[0]


# ---- 1. the end side of the hero (the progress screen's "time left" line) ------------------------------------------------

#: x0 = 20 is a window whose content starts near the edge, as the stick's 640x480 / 800x600 do (x0 24 / 62), and as the 1280x800 of
#: 16/12 did for a long line: the line is wider than the number it hangs from.
TIME_LEFT = PROGRESS_TEXT
LONGER = "הזמן שנותר לא ידוע — מחיצה 3 לא נמדדה, ולכן אי אפשר לחשב אותו עד שהיא תיקרא; ההעתקה ממשיכה"


@pytest.mark.parametrize("line", [TIME_LEFT, LONGER], ids=["unmeasured-total", "very-long"])
def test_the_end_line_never_starts_left_of_the_hero(driver, tmp_path, line):
    _, found = hero(driver, tmp_path, 20, 620, line)
    text = only(found, line)
    assert text[0] >= 20, f"the line is drawn from x={text[0]}, the hero starts at x=20 (a line wider than the number hung out to the left)"
    assert text[2] <= 620, text


@pytest.mark.parametrize("line", [TIME_LEFT, LONGER], ids=["unmeasured-total", "very-long"])
def test_the_end_line_ends_where_the_big_number_ends(driver, tmp_path, line):
    """Right-aligned under the number, as every line of that column is -- also when it is wider than the number, and when it wrapped."""
    _, found = hero(driver, tmp_path, 20, 620, line)
    text, number = only(found, line), only(found, "—", exact=True)
    assert abs(text[2] - number[2]) <= 6, (text, number)   # a wrapped paragraph's box starts 4px in (text_align_start); a hang was 100px+


def test_a_line_longer_than_its_room_wraps_instead_of_taking_the_title_block(driver, tmp_path):
    _, found = hero(driver, tmp_path, 20, 620, LONGER)
    text = only(found, LONGER)
    assert text[3] - text[1] >= 30, f"{text[3] - text[1]}px high is one line: it did not wrap"
    assert text[2] - text[0] <= 252, f"{text[2] - text[0]}px wide: more than the 250px the end side has"


def test_a_short_end_line_is_where_it_was(driver, tmp_path):
    """The column is as wide as its wider line; when that is the number (a line shorter than it) nothing moves: the number is at x0."""
    _, found = hero(driver, tmp_path, 20, 620, "נבדק")
    number = only(found, "—", exact=True)
    assert number[0] == 20, number


def test_the_progress_screen_with_an_unmeasured_total_is_in_the_window_and_off_the_title(driver, tmp_path):
    out, found = boxes(driver, tmp_path, progress_state())
    assert f"view={VIEW_PROGRESS}" in out, f"the state did not route to the progress screen: {out}"
    line = only(found, PROGRESS_TEXT)
    assert line[0] >= 0 and line[2] <= 1280, f"the line is drawn from x={line[0]} to x={line[2]} in a 1280 window"
    assert not [b[4][:40] for b in found if b is not line and overlap(line, b)]


# ---- 2. the source screen's "how much will be copied" line -------------------------------------------------------------

@pytest.mark.parametrize("size", ["1280x800", "1024x768"])
def test_a_long_reason_wraps_beside_the_lead_and_does_not_run_over_it(driver, tmp_path, size):
    _, found = boxes(driver, tmp_path, source_state(WHY_LONG), size)
    amount = only(found, "כמה יועתק: לא נמדד")
    assert WHY_LONG[:30] in amount[4] and WHY_LONG[-12:] in amount[4], "the reason is said in full, not cut to fit"
    assert amount[3] - amount[1] >= 30, f"one line of 16px is 20-24: this is {amount[3] - amount[1]} high, so it did not wrap"
    clash = [b[4][:40] for b in found if b is not amount and overlap(amount, b)]
    assert not clash, f"drawn over: {clash}"
    lead = only(found, SOURCE_LEAD)
    assert amount[2] <= lead[0] + 1, (amount, lead)


def test_a_short_reason_is_the_one_line_it_always_was(driver, tmp_path):
    _, found = boxes(driver, tmp_path, source_state(WHY_SHORT))
    amount = only(found, "כמה יועתק: לא נמדד")
    assert amount[3] - amount[1] <= 26, amount                      # one line
    _, found_long = boxes(driver, tmp_path, source_state(WHY_LONG), name="long")
    assert amount[0] == only(found_long, "כמה יועתק: לא נמדד")[0], "the line starts where it always did, short or long"
    lead = only(found, SOURCE_LEAD)
    assert amount[2] <= lead[0] + 1, (amount, lead)
