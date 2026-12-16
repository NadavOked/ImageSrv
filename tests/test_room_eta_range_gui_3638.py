"""#3638/#3667: the room screen of the machine says the end as a range -- the server's, not a number of its own.

PR #4606 made the console say "נותרו בערך 6 עד 11 דקות" (`round.eta_range_s`, Nadav 01/12: "the time is shown as a range") and left the
machine's own screen with the exact figure, because the state record did not carry the range. Now `guistate.sh` writes it as fields 12 and 13 of
`round=` (low, high; -1, -1 = none) and `screens_room.c` words it as the console does (the low end rounded down, the high end up). The screen does no
arithmetic: an old server (no `eta_range_s`), or a range that does not read, is the figure as it was ("כ-8 דק' נותרו"); and an `eta_s` that is not
measured stays "הזמן שנותר טרם נמדד" -- a range never revives it.

Negative control: see the PR body (`agent/lib/gui/guistate.sh`, `native-gui/src/state.c`, `native-gui/src/screens_room.c` at the base).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import AGENT, BASH, GUI, _pkgconfig, posix
from test_slot_names_704_gui import sh

JQ = requires_native(("bash", BASH), "jq", why="the GUI state writers read the room JSON with jq")
_GUI = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)

# --- the agent: GET /room .round.eta_range_s -> round= fields 12, 13 ------------------------------------------


def _round_record(tmp_path: Path, round_: dict) -> list[str]:
    gui = tmp_path / "gui"; gui.mkdir(exist_ok=True)
    room = {"group_label": "חדר", "machines": [], "round": round_}
    (gui / "room.json").write_text(json.dumps(room, ensure_ascii=False), encoding="utf-8")
    prog = (AGENT / "lib/gui/guistate.sh").read_text(encoding="utf-8")
    start = prog.index("            jq -r '\n              def clean:")
    end = prog.index("\"$GUI_DIR/room.json\"", start)
    out = sh(f"export GUI_DIR={posix(gui)!r}; " + prog[start:end] + '"$GUI_DIR/room.json"')
    assert out.returncode == 0, out.stderr
    got = [l for l in out.stdout.splitlines() if l.startswith("round=")]
    assert len(got) == 1, out.stdout
    return got[0][len("round="):].split("|")


BASE_ROUND = {"image_name": "office365", "wave_number": 1, "wave_state": "running", "written_drives": 0, "target_drives": 4,
              "ready_drives": 0, "remaining_drives": 4, "elapsed_s": 192, "rate_bps": 68_000_000, "eta_s": 500}


@JQ
def test_the_servers_range_is_the_last_two_fields_of_the_round_record(tmp_path):
    f = _round_record(tmp_path, dict(BASE_ROUND, eta_range_s={"low_s": 390, "high_s": 821}))
    assert f[9:] == ["500", "running", "390", "821"], f


@JQ
@pytest.mark.parametrize("range_", [None, "no", [1, 2], {}, {"low_s": None, "high_s": None}])
def test_no_range_or_one_that_does_not_read_is_minus_one_not_zero(tmp_path, range_):
    round_ = dict(BASE_ROUND) if range_ == "no" else dict(BASE_ROUND, eta_range_s=range_)
    f = _round_record(tmp_path, round_)
    assert f[9:] == ["500", "running", "-1", "-1"], f   # an old server has no field at all: the same


# --- the screen: round= -> the hero's time line ---------------------------------------------------------------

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

STATE = ("screen=room\nroom_label=מחשבי שיכפול\n"
         "machine=1|3c:52:82:a1:00:21|1|1|0|writing|37|0||0\nmachine_drawers=0|2\n"
         "room_drawer=0|1|S1|Samsung SSD 870 EVO|500107862016|passed|0|1||||ok||||37|writing|sda|\n"
         "room_drawer=0|2|S2|WDC WD5000AAKX|500107862016|passed|0|1||||ok||||41|writing|sdb||0\n"
         "round=office365|1|0|0|4|0|4|192|{rate}|{eta}|running{tail}\n")


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("room3638")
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


def _texts(driver: Path, tmp_path: Path, name: str, *, eta: int = 500, rate: int = 68_000_000, tail: str = "") -> list[str]:
    src = tmp_path / f"{name}.txt"
    src.write_text(STATE.format(eta=eta, rate=rate, tail=tail), encoding="utf-8", newline="\n")
    r = subprocess.run([str(driver), posix(src)], capture_output=True, text=True, encoding="utf-8", timeout=120,
                       env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")), stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    got = [l[len("text="):] for l in r.stdout.splitlines() if l.startswith("text=")]
    return got


EXACT = "כ-8 דק' נותרו"


@_GUI
def test_the_range_is_said_as_the_console_says_it_and_the_exact_figure_is_gone(driver, tmp_path):
    t = _texts(driver, tmp_path, "range", tail="|390|821")   # 6.5 min -> 6 (down), 13.7 min -> 14 (up)
    assert "נותרו בערך 6 עד 14 דקות" in t, t
    assert EXACT not in t, t


@_GUI
@pytest.mark.parametrize("low,high,want", [
    (120, 120, "נותרו בערך 2 דקות"),            # both ends in the same minute: one number
    (20, 45, "פחות מדקה נותרה"),                # the high end under a minute
    (30, 90, "נותרו בערך 1 עד 2 דקות"),         # the low end never below one minute
    (60, 60, "נותרה בערך דקה"),
])
def test_the_edges_of_the_wording(driver, tmp_path, low, high, want):
    t = _texts(driver, tmp_path, f"edge{low}_{high}", tail=f"|{low}|{high}")
    assert want in t, t
    assert EXACT not in t, t


@_GUI
@pytest.mark.parametrize("tail", ["", "|-1|-1", "|900|600", "|abc|def"])
def test_no_range_or_one_that_does_not_read_is_the_exact_figure_as_it_was(driver, tmp_path, tail):
    t = _texts(driver, tmp_path, "none" + str(abs(hash(tail)) % 1000), tail=tail)   # an eleven-field record (an old agent) is the first
    assert EXACT in t, t
    assert not any("בערך" in x and "דקות" in x for x in t), t


@_GUI
def test_a_range_never_revives_a_time_that_was_not_measured(driver, tmp_path):
    t = _texts(driver, tmp_path, "unmeasured", eta=-1, tail="|390|821")
    assert "הזמן שנותר טרם נמדד" in t, t
    assert not any("בערך" in x and "דקות" in x for x in t), t
