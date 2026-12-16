"""#2901 -- the failed drawer's card says the sentence, and the tools' own words go under "פרטים טכניים".

The agent's reason for a failed write is one line with its tools' output inside it
(lccopy.sh lc_judge): ``(partclone rc=1, ממסר rc=0)``, `` — <fanout's line>``, `` · <partclone's
last log line>``. The result card drew all of it as the main line. A person who is looking at a
red drawer reads "partclone rc=1" and cannot do anything with it; the log has it for whoever can.

A driver loads the agent's state into the real parser (``lc_state.c``), draws the real result
screen and prints every text it laid out (``text_make`` wrapped at link time), as
test_lc_end_list_2131 does -- the code before the change builds too, so the negative control
fails on the words and not on a missing symbol. The ``lcdone`` sample of the mockup goes
through the same split (``lc_text.c``), so the PNG scenarios show what a real run shows.

**Negative control:** with ``lc_text.c``, ``lc_state.c``, ``localclone.h``, ``lcui.h`` and
``screens_lcrun.c`` put back as they were on origin/main (b49c030bf) the tests that look for
the sentence without the tools' words fail on the raw line; the guards (a reason with no
technical words, a reason with no Hebrew, a done card) pass in both.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, GUI, _pkgconfig, posix
from test_native_local_clone import DISKS, FITS

pytestmark = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)

DRIVER = r'''
#include <stdio.h>
#include <string.h>
#include "lcui.h"
#include "state.h"
#include "text.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
Text __real_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir);
Text __wrap_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir) {
    if (utf8) printf("text=%s\n", utf8);
    return __real_text_make(cr, font, px, weight, utf8, width_px, dir);
}
int main(int argc, char **argv) {
    (void)argc; static App a; a.theme = &THEME_LIGHT; a.force_cloner = 1;
    if (!strncmp(argv[1], "card:", 5)) lc_png_setup(&a, argv[1] + 5);
    else { FILE *f = fopen(argv[1], "r"); if (!f) return 2; state_parse(&a.st, f); fclose(f); lc_after_reload(&a); }
    app_route(&a);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s); app_draw(&a, cr, 1280, 800); cairo_destroy(cr);
    cairo_surface_destroy(s);
    return 0;
}
'''

LRI, PDI, RLM = "\u2066", "\u2069", "\u200f"
RAW = ("lc_tgt=sdb|failed|91600000000|3|2||{err}|148600000000|0|||0\n")
OK = "lc_tgt=sda|done|148600000000|0|4||||148600000000|1|||0\n"
WRITE = ("מחיצה 2: הכתיבה נכשלה אחרי 3.2 GB" + RLM + " (partclone rc=1, ממסר rc=0) · "
         "Elapsed: 00:01:03, Remaining: 00:00:41, Rate: 3.10GB/min")
FANOUT = "מחיצה 3: שגיאת כתיבה אחרי 91.6 GB — fanout: stalled with no write progress · partclone rc=1"
READ = "מחיצה 1: קריאת המקור נכשלה (partclone rc=1) — המקור לא שונה"


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("lcerr")
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -Werror -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-Wl,--wrap=text_make -o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def run(driver: Path, arg: str) -> list[str]:
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"))
    r = subprocess.run([str(driver), arg], capture_output=True, text=True, encoding="utf-8", timeout=120, env=env,
                       stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    return [l[len("text="):].replace(LRI, "").replace(PDI, "") for l in r.stdout.splitlines() if l.startswith("text=")]


def texts(driver: Path, tmp_path: Path, err: str, extra: str = "") -> list[str]:
    state = (DISKS.replace("lc_phase=idle", "lc_phase=done") + FITS +
             "lc_run=sdc|148600000000|148600000000|1065|0|sent|5|\n" + OK + RAW.format(err=err) + extra)
    p = tmp_path / "state.txt"
    p.write_text(state, encoding="utf-8", newline="\n")
    return run(driver, posix(p))


def details(got: list[str]) -> list[str]:
    return [t for t in got if t.startswith("פרטים טכניים:")]


def sentences(got: list[str], head: str) -> list[str]:
    return [t for t in got if t.startswith(head)]


def test_the_write_failure_says_the_sentence_and_the_tools_words_are_the_details(driver, tmp_path):
    got = texts(driver, tmp_path, WRITE)
    line = sentences(got, "מחיצה 2: הכתיבה נכשלה אחרי")
    assert line, got
    assert all(w not in line[0] for w in ("partclone", "rc=", "Elapsed", "ממסר")), line
    assert details(got) == ["פרטים טכניים: partclone rc=1, ממסר rc=0 · Elapsed: 00:01:03, Remaining: 00:00:41, Rate: 3.10GB/min"], got


def test_fanouts_line_and_partclones_rc_leave_the_main_line(driver, tmp_path):
    got = texts(driver, tmp_path, FANOUT)
    line = sentences(got, "מחיצה 3: שגיאת כתיבה אחרי")
    assert line and "fanout" not in line[0] and "rc=" not in line[0], got
    assert line[0].rstrip().endswith("91.6 GB"), line
    assert details(got) == ["פרטים טכניים: fanout: stalled with no write progress · partclone rc=1"], got


def test_a_source_read_failure_keeps_its_hebrew_ending_and_moves_only_the_rc(driver, tmp_path):
    got = texts(driver, tmp_path, READ)
    assert "מחיצה 1: קריאת המקור נכשלה — המקור לא שונה" in got, got
    assert details(got) == ["פרטים טכניים: partclone rc=1"], got


def test_no_text_of_the_screen_outside_the_details_carries_a_tools_word(driver, tmp_path):
    for err in (WRITE, FANOUT, READ):
        for t in texts(driver, tmp_path, err):
            if not t.startswith("פרטים טכניים:"):
                assert "partclone" not in t and "fanout" not in t and "rc=" not in t, (err, t)


def test_the_mockups_failed_card_is_split_the_same_way(driver):
    for card in ("lcdone", "lcprogress-fail"):
        got = run(driver, "card:" + card)
        assert not [t for t in got if "fanout" in t and not t.startswith("פרטים טכניים:")], (card, got)
    assert details(run(driver, "card:lcdone")) == ["פרטים טכניים: fanout: write: Input/output error · partclone rc=1"]


# --- guards: true before the change and after it ---------------------------------------------------

def test_a_reason_with_no_technical_words_has_no_details_line(driver, tmp_path):
    got = texts(driver, tmp_path, "מחיצה 3: שגיאת כתיבה אחרי 91.6 GB")
    assert sentences(got, "מחיצה 3: שגיאת כתיבה אחרי") and not details(got), got


def test_a_reason_with_no_hebrew_in_it_stays_whole_and_is_not_hidden(driver, tmp_path):
    got = texts(driver, tmp_path, "write error (rc=1)")
    assert "write error (rc=1)" in got and not details(got), got


def test_a_done_card_with_a_deferred_grow_is_not_split(driver, tmp_path):
    err = "הושלם, אך ההרחבה נדחתה: מחיצה 3 (ntfs) — chkdsk /f"
    state = (DISKS.replace("lc_phase=idle", "lc_phase=done") + FITS + "lc_run=sdc|148600000000|148600000000|1065|0|sent|5|\n" +
             f"lc_tgt=sda|done|148600000000|4|4|3,468952547328,224897344000,0|{err}|148600000000|2||0,-1|1\n")
    p = tmp_path / "done.txt"
    p.write_text(state, encoding="utf-8", newline="\n")
    got = run(driver, posix(p))
    assert err in got and not details(got), got
