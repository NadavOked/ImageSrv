"""#3270 (ברזל 11/12, lab-A): שליפה באמצע כתיבה במחשב הבנייה -- אפור "נשלף", לא אדום "נכשל".

השרת שולח למגירה שנשלפה `state: "failed"` ו-`pulled: true` (`room._pulled`, #3209): `state` נשאר `failed`, כי
ההחלטות והקונסולה קוראות אותו, ו-`pulled` הוא מצב התצוגה. הקונסולה (`drawerPulled`), מסך המשכפל
(`screens_cloner.c`) והגואי של הפצה ישירה (`directgui.sh`) כבר קוראים אותו. **מסך הסבב של מחשב הבנייה לא:**
`guistate.sh` העביר רק את `state`, ו-`screens_room.c` צייר כל `failed` באדום, בנוסח של כשל.

שתי שכבות, כמו בשאר מסכי #3270:

* הסוכן (`guistate.sh`): ברשומת `room_drawer=` המילה של מגירה `failed` + `pulled` היא `pulled`; כל כשל אחר נשאר `failed`;
* המסך (`state.c`, `screens_room.c`, `lcbay.c`): `pulled` שורה אפורה, תג "נשלף", בלי מילה "נכשל".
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

JQ = requires_native(("bash", BASH), "jq", why="guistate.sh קורא את ה-JSON של הסבב ב-jq")
_GUI = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)


# --- הסוכן: המילה של המגירה ב-room_drawer= -------------------------------------------------------------------

def _drawer(dev: str, port: int, state: str, **extra) -> dict:
    return {"dev": dev, "port": port, "serial": f"S{port}", "model": "M", "size_bytes": 256_000_000_000, "fresh": True,
            "selected": True, "state": state, "bytes_written": 40, "bytes_total": 100, **extra}


def _room_records(tmp_path: Path, drawers: list[dict]) -> list[str]:
    """guistate.sh's jq program over a room answer with one cloner: the `room_drawer=` lines it writes."""
    room = {"round": {"image_name": "x", "wave_state": "running"},
            "machines": [{"mac": "aa:bb:cc:00:00:01", "name": "c1", "drawer_count": 4, "drawer_list": drawers}]}
    gui = tmp_path / "gui"; gui.mkdir()
    (gui / "room.json").write_text(json.dumps(room, ensure_ascii=False), encoding="utf-8")
    prog = (AGENT / "lib/gui/guistate.sh").read_text(encoding="utf-8")
    start = prog.index("            jq -r '\n              def clean:")
    end = prog.index("\"$GUI_DIR/room.json\"", start)
    out = sh(f"export GUI_DIR={posix(gui)!r}; " + prog[start:end] + '"$GUI_DIR/room.json"')
    assert out.returncode == 0, out.stderr
    return [l for l in out.stdout.splitlines() if l.startswith("room_drawer=")]


@JQ
def test_the_room_record_says_pulled_for_a_failed_drawer_the_server_calls_pulled(tmp_path):
    lines = _room_records(tmp_path, [
        _drawer("sda", 1, "writing"),
        _drawer("sdb", 2, "failed", pulled=True),     # pulled mid-write, the round waits for it
        _drawer("sdc", 3, "failed", pulled=False),    # a failure of its own
        _drawer("sdd", 4, "failed"),                  # an older server: no field, red as before
    ])
    word = {l.split("|")[1]: l.split("|")[16] for l in (x.partition("=")[2] for x in lines)}
    assert word == {"1": "writing", "2": "pulled", "3": "failed", "4": "failed"}, lines


@JQ
@pytest.mark.parametrize("extra, state, want", [
    ({"pulled": "true"}, "failed", "failed"),      # a string is not the server's word
    ({"pulled": 1}, "failed", "failed"),
    ({"pulled": True}, "writing", "writing"),      # the word is a failure's only
    ({"pulled": True}, "done", "done"),
])
def test_only_a_real_true_on_a_failed_drawer_makes_the_word_pulled(tmp_path, extra, state, want):
    line = _room_records(tmp_path, [_drawer("sda", 1, state, **extra)])[0]
    assert line.partition("=")[2].split("|")[16] == want


# --- המסך: אפור "נשלף" -------------------------------------------------------------------------------------

DRIVER = r'''
#include <stdio.h>
#include "lcui.h"
#include "state.h"
#include "text.h"
#include "theme.h"
#include "screens_rounds.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
Text __real_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir);
Text __wrap_text_make(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px, Dir dir) {
    if (utf8) printf("text=%s\n", utf8);
    return __real_text_make(cr, font, px, weight, utf8, width_px, dir);
}
Text __real_text_make_ltr(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px);
Text __wrap_text_make_ltr(cairo_t *cr, Font font, double px, int weight, const char *utf8, int width_px) {
    if (utf8) printf("text=%s\n", utf8);
    return __real_text_make_ltr(cr, font, px, weight, utf8, width_px);
}
void __real_lc_bay_draw(App *a, cairo_t *cr, Rect b, const LcBay *g);
void __wrap_lc_bay_draw(App *a, cairo_t *cr, Rect b, const LcBay *g) {
    printf("bay=%d|%s|%s\n", g->kind, g->pill ? g->pill : "", g->line);
    __real_lc_bay_draw(a, cr, b, g);
}
#define SAME(p, q) ((p).r == (q).r && (p).g == (q).g && (p).b == (q).b)
void __real_sb_led(cairo_t *cr, double cx, double cy, double d, Rgb c, Rgb soft, int ring, double alpha);
void __wrap_sb_led(cairo_t *cr, double cx, double cy, double d, Rgb c, Rgb soft, int ring, double alpha) {
    printf("led=%d|%d\n", SAME(c, THEME_LIGHT.led_idle), SAME(c, THEME_LIGHT.danger));
    __real_sb_led(cr, cx, cy, d, c, soft, ring, alpha);
}
int main(int argc, char **argv) {
    (void)argc; static App a; a.theme = &THEME_LIGHT; a.fixed_clock = 1;
    FILE *f = fopen(argv[1], "r"); if (!f) return 2; state_parse(&a.st, f); fclose(f);
    a.mode = MODE_ROOM; a.st.has_round = 1; a.signed_in = 1; a.admin = 1;   /* the "room-live" card of main.c */
    app_route(&a);
    cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 1280, 800);
    cairo_t *cr = cairo_create(s); app_draw(&a, cr, 1280, 800); cairo_destroy(cr);
    cairo_surface_destroy(s);
    return 0;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("roompulled3270")
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    wraps = "text_make,text_make_ltr,lc_bay_draw,sb_led"
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            f'-Wl,--wrap={wraps.replace(",", ",--wrap=")} -o "$2" "$3" ${{@:4}} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def run_driver(driver: Path, tmp_path: Path, state: str) -> list[str]:
    p = tmp_path / "state.txt"
    p.write_text(state, encoding="utf-8", newline="\n")
    r = subprocess.run([str(driver), posix(p)], capture_output=True, text=True, encoding="utf-8", timeout=120,
                       env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")), stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    return r.stdout.splitlines()


def room(word: str) -> str:
    """One cloner of the round, two drawers: sda writing, sdb <word> (the record's own target state, field 17)."""
    return ("room_label=מחשבי שיכפול\n"
            "machine=1|3c:52:82:a1:00:21|1|1|0|writing|20|1|\nmachine_drawers=0|2\n"
            "room_drawer=0|1|S1|Samsung SSD 870 EVO|500107862016|passed|0|1||||ok||||37|writing\n"
            f"room_drawer=0|2|S2|Samsung SSD 860 EVO|250059350016|passed|0|1||||ok||||16|{word}\n"
            "round=office365|1|0|0|2|0|2|192|68000000|300|running\n")


def bays(lines: list[str]) -> list[list[str]]:
    return [l[4:].split("|", 2) for l in lines if l.startswith("bay=")]


@_GUI
def test_a_pulled_drawer_of_the_build_machine_room_is_grey_not_failed(driver, tmp_path):
    got = run_driver(driver, tmp_path, room("pulled"))
    first, second = bays(got)
    assert first[0] == "1" and first[1] == "", first                                 # sda: writing, no tag
    assert second[1:] == ["נשלף", "נשלף · ממתין להחזרה"], second                     # sdb: the cloner screen's tag and words
    assert not any("נכשל" in l for l in got), [l for l in got if "נכשל" in l]
    # the header counts it in the process's own words, not among the failures: "נשלף — ממתין להחזרה", "השאר ממשיכים"
    assert any(l.startswith("text=דיסק אחד נשלף — ממתין להחזרה; השאר ממשיכים") for l in got), [l for l in got if "משדר" in l or "ממשיכים" in l]
    leds = [l for l in got if l.startswith("led=")]
    assert "led=1|0" in leds and not any(l.endswith("|1") for l in leds), leds   # a grey dot, and no red one


@_GUI
def test_a_failed_drawer_of_the_same_room_stays_red(driver, tmp_path):
    """The control of the grey: the same state with the word `failed` is the red failure it always was."""
    got = run_driver(driver, tmp_path, room("failed"))
    assert bays(got)[1][1] == "נכשל" and bays(got)[1][2].startswith("נכשל"), bays(got)
    assert any(l == "led=0|1" for l in got)
