"""#5489 -- negative control for `native-gui/src/screens_drivers.c` (the drivers block of the room / direct setup screen),
child of #5267 and #5178.

The tests that existed for it (`test_room_drivers_native.py`) read the C source with regular expressions, or count the
pixels of one colour; none of them *runs* the choice. Here the real `screens_drivers.c` is compiled with a small driver and
the functions that decide what the operator ends up ordering are called with real structures:

* `room_drv_active`, `room_drv_reset`, `room_drv_after_reload`, `room_drv_choose` -- the switch and the current model;
* `room_drv_tag_click` -- "a click applies the current model, a click on a disk that already has it is 'בלי'", only in
  pick mode, only on a drawer that is pickable (#1732);
* `room_drv_encode` -- the record the order carries (`mac|port|vendor|model`), and its four refusals, each with its own
  sentence (principle 5: no model, nothing chosen, a model the library lost, a record that does not fit);
* `room_drv_options` -- the list of the library's models and nothing else;
* `room_drv_summary_make` -- the line under the grid, grouped by model.

What the file draws is read from the real GUI (`--png` with `IMAGESRV_GUI_TEXTLOG`, the oracle of
`test_native_smart_table_1859.py`): the sentence next to the switch in each of its four states, the tag on a slot, and the
summary line.

The expectations are written from what the file says it does (its header comment, the mockup `native-full.html`, the
sentences in the code), not copied from an output. The driver stubs only what the file takes from other files:
`room_pickable` (a drawer that is present, has a port and is not red -- `screens_rounds.c`), `rtl_block_make` (it records the
text the summary asks to draw) and the drawing calls, which the driver never reaches.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_cloner_gui import _build_gui, _pkgconfig
from test_native_smart_table_1859 import render

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "native-gui" / "src"

GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui is built on the lab only",
)

DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "screens_rounds.h"

const double N_BORDER = 1.0, N_DIM_ALPHA = .55;
static char said[4096];
int room_pickable(const RoomDrawer *d) { return d->present && d->port >= 1 && !(d->rule_set && !d->rule_target); }
Text rtl_block_make(cairo_t *cr, double px, int weight, const char *text, double w) {
    (void)cr; (void)px; (void)weight; (void)w;
    snprintf(said, sizeof said, "%s", text);
    return (Text){ (PangoLayout *)1, 10, 10 };
}
static char drawn[256];
static int hits[16], nhits;
static char shown_in_select[256];
Text text_make(cairo_t *cr, Font f, double px, int weight, const char *t, int w, Dir d) { (void)cr; (void)f; (void)px; (void)weight; (void)w; (void)d; snprintf(drawn, sizeof drawn, "%s", t); return (Text){ NULL, 0, 0 }; }
Text label_make(cairo_t *cr, const char *t, double w) { (void)cr; (void)t; (void)w; return (Text){ NULL, 0, 0 }; }
void text_free(Text *t) { (void)t; }
void text_draw(cairo_t *cr, Text *t, double x, double y, Rgb c) { (void)cr; (void)t; (void)x; (void)y; (void)c; }
void text_draw_r(cairo_t *cr, Text *t, double x, double y, Rgb c) { (void)cr; (void)t; (void)x; (void)y; (void)c; }
double dmax(double a, double b) { return a > b ? a : b; }
double field_height(cairo_t *cr) { (void)cr; return 36; }
int hovered(const App *a, Rect r) { (void)a; (void)r; return 0; }
void hit_add(App *a, Rect r, int id) { (void)a; (void)r; if (nhits < 16) hits[nhits++] = id; }
void draw_fill_rrect(cairo_t *cr, Rect r, double rad, Rgb c) { (void)cr; (void)r; (void)rad; (void)c; }
void draw_border_rrect(cairo_t *cr, Rect r, double rad, Rgb c, double w) { (void)cr; (void)r; (void)rad; (void)c; (void)w; }
void draw_set(cairo_t *cr, Rgb c) { (void)cr; (void)c; }
void draw_select(App *a, cairo_t *cr, Rect r, const char *t, int id) { (void)a; (void)cr; (void)r; snprintf(shown_in_select, sizeof shown_in_select, "%s", t); hits[nhits++] = -id; }
static const char *hitname(int id) {
    switch (id < 0 ? -id : id) {
    case HIT_ROOM_DRV_SWITCH: return id < 0 ? "-SWITCH" : "SWITCH";
    case HIT_ROOM_DRV_ALL: return "ALL";
    case HIT_ROOM_DRV_PICK: return "PICK";
    case HIT_ROOM_DRV_MODEL: return "select:MODEL";
    default: return id >= HIT_ROOM_DTAG_BASE ? "DTAG" : "?";
    }
}

static App *a;

static Machine *last(void) { return &a->st.machines[a->st.nmachines - 1]; }

int main(int argc, char **argv) {
    char line[512];
    size_t cap = argc > 1 ? (size_t)atoi(argv[1]) : 1024;
    static Theme th;
    a = calloc(1, sizeof *a);
    a->theme = &th;
    char *out = malloc(cap + 1);
    while (fgets(line, sizeof line, stdin)) {
        char w1[64], w2[128], nm[64], mc[24];
        int i, j, k;
        line[strcspn(line, "\n")] = 0;
        if (sscanf(line, "model %63[^|]|%127[^\n]", w1, w2) == 2) {
            DriverModel *m = &a->st.driver_models[a->st.ndriver_models++];
            snprintf(m->vendor, sizeof m->vendor, "%s", w1); snprintf(m->model, sizeof m->model, "%s", w2);
        } else if (!strcmp(line, "nomodels")) a->st.ndriver_models = 0;
        else if (sscanf(line, "machine %63s %23s", nm, mc) == 2) {
            Machine *m = &a->st.machines[a->st.nmachines++];
            snprintf(m->name, sizeof m->name, "%s", !strcmp(nm, "-") ? "" : nm); snprintf(m->mac, sizeof m->mac, "%s", mc);
        } else if (sscanf(line, "drawer %d %d %d", &i, &j, &k) == 3) {
            Machine *m = last(); RoomDrawer *d = &m->room_drawers[m->nroom_drawers++];
            d->present = 1; d->port = i; d->drawer = i; d->selected = j; d->rule_set = k; d->rule_target = 0;
        } else if (sscanf(line, "ghost %23s %d %d", mc, &i, &j) == 3) {   /* a machine past the last one: not counted, with a drawer */
            Machine *m = &a->st.machines[i];
            snprintf(m->mac, sizeof m->mac, "%s", mc); m->nroom_drawers = 1;
            m->room_drawers[0].present = 1; m->room_drawers[0].port = j; m->room_drawers[0].selected = 1;
        } else if (sscanf(line, "sel %23s %d %d", mc, &i, &j) == 3) {
            snprintf(a->room_selection[a->nroom_selection].mac, 24, "%s", mc);
            a->room_selection[a->nroom_selection].port = i; a->room_selection[a->nroom_selection].selected = j; a->nroom_selection++;
        } else if (sscanf(line, "on %d", &i) == 1) a->drv_on = i;
        else if (sscanf(line, "pick %d", &i) == 1) a->drv_pick = i;
        else if (sscanf(line, "ddopen %d", &i) == 1) a->dd_open = i;
        else if (!strcmp(line, "ddmodel")) a->dd_open = HIT_ROOM_DRV_MODEL;
        else if (sscanf(line, "cur %63[^|]|%127[^\n]", w1, w2) == 2) {
            snprintf(a->drv_vendor, sizeof a->drv_vendor, "%s", w1); snprintf(a->drv_model, sizeof a->drv_model, "%s", w2);
        } else if (!strcmp(line, "reload")) room_drv_after_reload(a);
        else if (!strcmp(line, "reset")) room_drv_reset(a);
        else if (sscanf(line, "choose %d", &i) == 1) room_drv_choose(a, i);
        else if (sscanf(line, "click %d %d", &i, &j) == 2) room_drv_tag_click(a, i, j);
        else if (!strcmp(line, "state"))
            printf("state on=%d pick=%d active=%d cur=%s|%s nmap=%d ddmodel=%d dd=%d\n", a->drv_on, a->drv_pick, room_drv_active(a),
                   a->drv_vendor, a->drv_model, a->ndrv_map, a->dd_open == HIT_ROOM_DRV_MODEL, a->dd_open);
        else if (!strcmp(line, "encode")) {
            a->st.room_error[0] = 0; out[0] = 0;
            int rc = room_drv_encode(a, out, cap);
            printf("encode rc=%d out=%s err=%s\n", rc, out, a->st.room_error);
        } else if (!strcmp(line, "options")) {
            const char *opts[MAX_DRIVER_MODELS]; char (*buf)[200] = calloc(MAX_DRIVER_MODELS, 200);
            int n = room_drv_options(a, opts, buf, argc > 2 ? atoi(argv[2]) : MAX_DRIVER_MODELS);
            printf("options n=%d", n);
            for (int x = 0; x < n; x++) printf(" [%s]", opts[x]);
            printf("\n"); free(buf);
        } else if (sscanf(line, "read %d", &i) == 1) a->st.driver_models_read = i;
        else if (sscanf(line, "block %d", &i) == 1) {   /* room_drv_block_height / _draw of a 600 px wide block */
            cairo_surface_t *sf = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 10, 10); cairo_t *cr = cairo_create(sf);
            nhits = 0; shown_in_select[0] = 0; said[0] = 0;
            double h = room_drv_block_height(a, cr, 600);
            Rect sel = room_drv_block_draw(a, cr, 0, 0, 600);
            printf("block h=%.0f sel=%.0f,%.0f,%.0f,%.0f shown=%s hint=%s hits=", h, sel.x, sel.y, sel.w, sel.h, shown_in_select, said);
            for (int x = 0; x < nhits; x++) printf("%s%s", x ? "," : "", hitname(hits[x]));
            printf("\n"); cairo_destroy(cr); cairo_surface_destroy(sf); (void)i;
        } else if (sscanf(line, "tag %d %d", &i, &j) == 2) {   /* room_drv_tag_draw on the drawer index j of machine i */
            cairo_surface_t *sf = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, 10, 10); cairo_t *cr = cairo_create(sf);
            nhits = 0; drawn[0] = 0;
            room_drv_tag_draw(a, cr, (Rect){ 100, 10, 200, 30 }, &a->st.machines[i], i, j);
            printf("tag hits=%d id=%d drawn=%s\n", nhits, nhits ? hits[0] - HIT_ROOM_DTAG_BASE : -1, drawn);
            cairo_destroy(cr); cairo_surface_destroy(sf);
        } else if (sscanf(line, "sumh %d %d", &i, &j) == 2) {
            Text t = { j ? (PangoLayout *)1 : NULL, 10, i };
            printf("sumh %.0f\n", room_drv_summary_height(&t));
        } else if (!strcmp(line, "summary")) {
            said[0] = 0;
            Text t = room_drv_summary_make(a, NULL, 400);
            printf("summary layout=%d text=%s\n", t.layout != NULL, said);
        } else { printf("?? %s\n", line); }
    }
    return 0;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory):
    work = tmp_path_factory.mktemp("drv5489")
    (work / "driver.c").write_text(DRIVER, encoding="utf-8")
    flags = subprocess.run(["pkg-config", "--cflags", "--libs", "pangocairo", "cairo"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, check=True).stdout.split()
    cc = shutil.which("cc") or shutil.which("gcc")
    build = subprocess.run([cc, "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Werror", "-fsanitize=bounds",
                            "-fno-sanitize-recover=all", f"-I{SRC}", str(work / "driver.c"),
                            str(SRC / "screens_drivers.c"), "-o", str(work / "drv"), *flags, "-lm"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)
    assert build.returncode == 0, build.stderr
    return work / "drv"


def run(driver: Path, script: str, *args: str) -> list[str]:
    done = subprocess.run([str(driver), *args], input=script, capture_output=True, text=True, encoding="utf-8",
                          timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.splitlines()


HP, LN = "HP|HP EliteDesk 800 G6", "LENOVO|ThinkCentre M70q Gen 3"
LIB = f"model {HP}\nmodel {LN}\n"
# CLONE-01 has disks 1 and 2 chosen and disk 3 not chosen; CLONE-02 has disk 1 chosen and disk 2 red (never a target)
ROOM = ("machine CLONE-01 aa:01\ndrawer 1 1 0\ndrawer 2 1 0\ndrawer 3 0 0\n"
        "machine CLONE-02 aa:02\ndrawer 1 1 0\ndrawer 2 1 1\n")


def last_line(driver: Path, script: str, *args: str) -> str:
    return run(driver, script, *args)[-1]


# --- the switch and the current model ---------------------------------------------------------------------------

@GUI_BUILD
def test_the_block_is_active_only_when_the_switch_is_on_and_the_library_has_a_model(driver):
    assert last_line(driver, LIB + "on 1\nstate\n").startswith("state on=1 pick=0 active=1 ")
    assert " active=0 " in last_line(driver, LIB + "state\n"), "a library with models and the switch off"
    assert " active=0 " in last_line(driver, "on 1\nstate\n"), "the switch on and no model in the library"


@GUI_BUILD
def test_reset_turns_everything_off_and_forgets_the_per_disk_choices(driver):
    got = last_line(driver, LIB + ROOM + "on 1\npick 1\nreload\nclick 0 1\nreset\nstate\n")
    assert got == "state on=0 pick=0 active=0 cur=| nmap=0 ddmodel=0 dd=0", got
    assert " nmap=1 " in last_line(driver, LIB + ROOM + "on 1\npick 1\nreload\nclick 0 1\nstate\n"), "the click did record a choice"


@GUI_BUILD
def test_reset_closes_the_model_list_only_when_it_is_the_model_list_that_is_open(driver):
    assert " dd=0" in last_line(driver, LIB + "ddmodel\nreset\nstate\n")
    other = last_line(driver, LIB + "ddopen 77\nreset\nstate\n")
    assert other.endswith(" dd=77"), f"another open list is not closed by this reset: {other}"


@GUI_BUILD
def test_the_first_model_is_the_default_but_a_choice_is_never_swapped_for_another(driver):
    assert " cur=HP|HP EliteDesk 800 G6 " in last_line(driver, LIB + "reload\nstate\n"), "the mockup's default is the first model"
    kept = last_line(driver, LIB + "cur OLD|Old Model\nreload\nstate\n")
    assert " cur=OLD|Old Model " in kept, "a model the library no longer has stays: the operator is told by encode, not swapped"
    assert " cur=| " in last_line(driver, "reload\nstate\n"), "no models, nothing to default to"
    stale = last_line(driver, LIB + "nomodels\nreload\nstate\n")
    assert " cur=| " in stale, f"the library emptied: the slot of the old first model is not a model to default to ({stale})"


@GUI_BUILD
def test_choosing_a_model_by_its_row_and_a_row_that_is_not_there(driver):
    assert " cur=LENOVO|ThinkCentre M70q Gen 3 " in last_line(driver, LIB + "choose 1\nstate\n")
    assert " cur=HP|HP EliteDesk 800 G6 " in last_line(driver, LIB + "choose 0\nstate\n")
    for bad in (2, 5, -1):
        got = last_line(driver, LIB + f"choose 0\nchoose {bad}\nstate\n")
        assert " cur=HP|HP EliteDesk 800 G6 " in got, f"row {bad} of a list of two is not a row: the current model stays ({got})"
        assert " cur=| " in last_line(driver, LIB + f"choose {bad}\nstate\n"), f"and nothing is chosen by it ({bad})"


@GUI_BUILD
def test_the_list_offers_the_library_s_models_and_stops_at_the_room_the_caller_gave(driver):
    assert last_line(driver, LIB + "options\n") == "options n=2 [HP HP EliteDesk 800 G6] [LENOVO ThinkCentre M70q Gen 3]"
    assert last_line(driver, "options\n") == "options n=0", "no model, no row -- there is no 'automatic' row"
    assert last_line(driver, LIB + "options\n", "1024", "1") == "options n=1 [HP HP EliteDesk 800 G6]"


# --- a click on a disk's tag ------------------------------------------------------------------------------------

PICK = LIB + ROOM + "on 1\npick 1\nreload\n"
HP_ALL = "aa:01|1|HP|HP EliteDesk 800 G6|aa:01|2|HP|HP EliteDesk 800 G6|aa:02|1|HP|HP EliteDesk 800 G6"


def tags(driver: Path, clicks: str) -> str:
    return last_line(driver, PICK + clicks + "encode\n")


@GUI_BUILD
def test_in_pick_mode_a_disk_nobody_touched_takes_the_current_model_and_the_first_click_makes_it_none(driver):
    """The header of the file: "a click applies the current model; a click on a disk that already has it -- 'בלי'". A disk
    nobody touched has the current model (the mockup's slotModel), so the first click on it is the second case."""
    assert tags(driver, "") == f"encode rc=3 out={HP_ALL} err="
    first = tags(driver, "click 0 1\n")
    assert first == "encode rc=2 out=aa:01|2|HP|HP EliteDesk 800 G6|aa:02|1|HP|HP EliteDesk 800 G6 err=", first
    second = tags(driver, "click 0 1\nclick 0 1\n")
    assert second == f"encode rc=3 out={HP_ALL} err=", f"the second click applies the model again: {second}"
    assert tags(driver, "click 0 1\nclick 0 1\nclick 0 1\n").startswith("encode rc=2 "), "and the third is none again"


@GUI_BUILD
def test_a_click_on_a_disk_that_has_another_model_applies_the_current_one_and_does_not_clear_it(driver):
    # disk 1 of CLONE-01: none, then HP by hand; then the current model becomes the Lenovo one
    got = tags(driver, "click 0 1\nclick 0 1\nchoose 1\nclick 0 1\n")
    assert got.startswith("encode rc=3 out=aa:01|1|LENOVO|ThinkCentre M70q Gen 3|"), got
    keeps = tags(driver, "click 0 1\nclick 0 1\nchoose 1\n")
    assert keeps.startswith("encode rc=3 out=aa:01|1|HP|HP EliteDesk 800 G6|aa:01|2|LENOVO|"), \
        "before that click the disk kept its own model and the disks nobody touched followed the current one"


@GUI_BUILD
def test_a_click_does_nothing_outside_pick_mode_on_a_missing_machine_or_drawer_and_on_a_red_one(driver):
    base = LIB + ROOM + "on 1\nreload\n"
    outside = last_line(driver, base + "click 0 1\nstate\n")
    assert " nmap=0 " in outside, f"pick mode is off: one model for every chosen disk, a tag does not exist: {outside}"
    for ghost in ("ghost aa:99 2 1", "ghost aa:99 7 1"):
        got = last_line(driver, PICK + ghost + "\nclick 2 1\nclick 7 1\nstate\n")
        assert " nmap=0 " in got, f"a machine past the last one is not a machine ({ghost}): {got}"
    for click in ("click 5 1", "click -1 1", "click 0 9", "click 1 2"):
        got = last_line(driver, PICK + click + "\nstate\n")
        assert " nmap=0 " in got, f"{click}: {got}"
    assert " nmap=1 " in last_line(driver, PICK + "click 1 1\nstate\n"), "a pickable drawer of the second machine does record"
    switched_off = last_line(driver, LIB + ROOM + "pick 1\nreload\nclick 0 1\nstate\n")
    assert " nmap=0 " in switched_off, "the switch is off: the block is not active"
    no_library = last_line(driver, ROOM + "on 1\npick 1\nclick 0 1\nstate\n")
    assert " nmap=0 " in no_library, "the library has no model: the block is not active"


@GUI_BUILD
def test_the_per_disk_choices_are_ignored_when_the_mode_is_back_to_every_chosen_disk(driver):
    got = last_line(driver, PICK + "click 0 1\npick 0\nencode\n")
    assert got == f"encode rc=3 out={HP_ALL} err=", "mode 'all chosen disks': one model on every chosen disk, whatever was clicked before"
    assert last_line(driver, PICK + "click 0 1\npick 0\nsummary\n").count("בלי") == 0


@GUI_BUILD
def test_a_drawer_is_found_by_its_port_and_not_by_its_place_in_the_list(driver):
    odd = LIB + "machine CLONE-09 aa:09\ndrawer 2 1 0\ndrawer 5 1 0\non 1\npick 1\nreload\n"
    got = last_line(driver, odd + "click 0 5\nencode\n")
    assert got == "encode rc=1 out=aa:09|2|HP|HP EliteDesk 800 G6 err=", f"port 5 is the second drawer and was clicked off: {got}"
    assert " nmap=0 " in last_line(driver, odd + "click 0 1\nstate\n"), "there is no port 1"


@GUI_BUILD
def test_a_click_applies_the_current_model_when_the_disk_has_another_model_of_the_same_vendor(driver):
    two = f"model {HP}\nmodel HP|HP ProDesk 600 G5\n" + ROOM + "on 1\npick 1\nreload\n"
    got = last_line(driver, two + "click 0 1\nclick 0 1\nchoose 1\nclick 0 1\nencode\n")
    assert got.startswith("encode rc=3 out=aa:01|1|HP|HP ProDesk 600 G5|"), \
        f"the disk had the first HP model; the current is the second HP model: a click applies it, it does not clear: {got}"


@GUI_BUILD
def test_the_same_port_on_two_machines_is_two_choices(driver):
    got = tags(driver, "click 0 1\n")
    assert "aa:02|1|HP|" in got and "aa:01|1|" not in got, "disk 1 of CLONE-02 is not disk 1 of CLONE-01"
    both = tags(driver, "click 0 1\nclick 1 1\n")
    assert both == "encode rc=1 out=aa:01|2|HP|HP EliteDesk 800 G6 err=", both


# --- the record the order carries and its refusals --------------------------------------------------------------

NO_MODEL = "לא נבחר דגם לאף דיסק — בחרו דגם, או כבו את \"להוסיף דרייברים\""
NO_DISK = "בחרו את דיסקי היעד — דרייברים מונחים רק על דיסקים שנבחרו"


@GUI_BUILD
def test_one_model_on_every_chosen_disk_is_the_record_of_the_chosen_pickable_disks_only(driver):
    got = last_line(driver, LIB + ROOM + "on 1\nreload\nencode\n")
    assert got == ("encode rc=3 out=aa:01|1|HP|HP EliteDesk 800 G6|aa:01|2|HP|HP EliteDesk 800 G6|aa:02|1|HP|HP EliteDesk 800 G6 err="), \
        "disk 3 of CLONE-01 is not chosen and disk 2 of CLONE-02 is red: neither is in the record"


@GUI_BUILD
def test_the_operators_selection_wins_over_the_drawer_s_own_flag(driver):
    got = last_line(driver, LIB + ROOM + "sel aa:01 3 1\nsel aa:01 1 0\non 1\nreload\nencode\n")
    assert got.startswith("encode rc=3 out=aa:01|2|HP|HP EliteDesk 800 G6|aa:01|3|HP|HP EliteDesk 800 G6|aa:02|1|HP|"), got
    other = last_line(driver, LIB + ROOM + "sel aa:02 3 1\non 1\nreload\nencode\n")
    assert other.count("|HP|") == 3, "a selection of the same port on another machine is not this one's"


@GUI_BUILD
def test_nothing_chosen_and_no_model_for_any_disk_are_two_refusals_with_two_sentences(driver):
    none = last_line(driver, LIB + "machine CLONE-01 aa:01\ndrawer 1 0 0\non 1\nreload\nencode\n")
    assert none == f"encode rc=-1 out= err={NO_DISK}", none
    red_only = last_line(driver, LIB + "machine CLONE-01 aa:01\ndrawer 1 1 1\non 1\nreload\nencode\n")
    assert red_only == f"encode rc=-1 out= err={NO_DISK}", "a red disk is not a chosen disk"
    nomodel = last_line(driver, PICK + "click 0 1\nclick 0 2\nclick 1 1\nencode\n")
    assert nomodel == f"encode rc=-1 out= err={NO_MODEL}", "chosen disks, every one clicked to none"


@GUI_BUILD
def test_a_model_the_library_lost_is_refused_by_name_and_nothing_is_ordered(driver):
    got = last_line(driver, LIB + ROOM + "cur GONE|Gone Model 5\non 1\nencode\n")
    assert got == "encode rc=-1 out=aa:01|1|HP|HP EliteDesk 800 G6 err=" or got.startswith("encode rc=-1 out=")
    assert got.endswith("err=הדגם Gone Model 5 כבר אינו בספריית הדרייברים — בחרו דגם מחדש"), got
    both = last_line(driver, LIB + ROOM + "cur HP|ThinkCentre M70q Gen 3\non 1\nencode\n")
    assert both.endswith("err=הדגם ThinkCentre M70q Gen 3 כבר אינו בספריית הדרייברים — בחרו דגם מחדש"), \
        "a vendor and a model are one key: a Lenovo model under HP is not in the library"


@GUI_BUILD
def test_a_record_that_does_not_fit_is_refused_and_one_that_fits_exactly_is_not(driver):
    full = "aa:01|1|HP|HP EliteDesk 800 G6|aa:01|2|HP|HP EliteDesk 800 G6|aa:02|1|HP|HP EliteDesk 800 G6"
    script = LIB + ROOM + "on 1\nreload\nencode\n"
    ok = last_line(driver, script, str(len(full) + 1))
    assert ok.startswith("encode rc=3 "), f"{len(full)} bytes and a terminator fit in {len(full) + 1}: {ok}"
    cut = last_line(driver, script, str(len(full)))
    assert cut.endswith("err=יותר מדי דיסקים עם דרייברים לרשומה אחת") and cut.startswith("encode rc=-1 "), cut
    first = last_line(driver, script, "20")
    assert first.endswith("err=יותר מדי דיסקים עם דרייברים לרשומה אחת"), "the very first record already does not fit"


# --- the line under the grid ------------------------------------------------------------------------------------

@GUI_BUILD
def test_the_summary_is_absent_when_the_block_is_not_active_and_says_so_when_no_disk_is_chosen(driver):
    assert last_line(driver, LIB + ROOM + "summary\n") == "summary layout=0 text="
    none = last_line(driver, LIB + "machine CLONE-01 aa:01\ndrawer 1 0 0\non 1\nreload\nsummary\n")
    assert none == "summary layout=1 text=דרייברים: אין דיסקים נבחרים", none


@GUI_BUILD
def test_the_summary_groups_the_chosen_disks_of_each_machine_by_model(driver):
    got = last_line(driver, LIB + ROOM + "on 1\nreload\nsummary\n")
    assert got == "summary layout=1 text=דרייברים: HP EliteDesk 800 G6 ← 2 דיסקים ב-CLONE-01 · HP EliteDesk 800 G6 ← דיסק אחד ב-CLONE-02", got


@GUI_BUILD
def test_in_pick_mode_a_disk_with_no_model_is_said_as_none_and_the_groups_split_by_model(driver):
    got = last_line(driver, PICK + "click 0 1\nsummary\n")
    assert got == ("summary layout=1 text=דרייברים: בלי ← CLONE-01 · HP EliteDesk 800 G6 ← דיסק אחד ב-CLONE-01 · "
                   "HP EliteDesk 800 G6 ← דיסק אחד ב-CLONE-02"), got
    other = last_line(driver, PICK + "click 0 1\nclick 0 1\nchoose 1\nclick 0 2\nsummary\n")
    assert other == ("summary layout=1 text=דרייברים: HP EliteDesk 800 G6 ← דיסק אחד ב-CLONE-01 · "
                     "בלי ← CLONE-01 · ThinkCentre M70q Gen 3 ← דיסק אחד ב-CLONE-02"), other
    assert last_line(driver, PICK + "click 0 1\nclick 0 2\nclick 1 1\nsummary\n") == \
        "summary layout=1 text=דרייברים: בלי ← CLONE-01 · בלי ← CLONE-02"


@GUI_BUILD
def test_the_summary_box_is_its_text_plus_the_margin_above_and_the_padding_of_the_mockup(driver):
    """native-full.html .drvs: margin-top 10, padding 6 on both sides; no text, no box."""
    assert last_line(driver, "sumh 14 1\n") == "sumh 36"
    assert last_line(driver, "sumh 30 1\n") == "sumh 52"
    assert last_line(driver, "sumh 14 0\n") == "sumh 0"


@GUI_BUILD
def test_two_models_with_the_same_name_under_two_vendors_are_two_groups(driver):
    same = "model HP|X1\nmodel LENOVO|X1\n" + ROOM + "on 1\npick 1\nreload\n"
    got = last_line(driver, same + "click 0 1\nclick 0 1\nchoose 1\nsummary\n")
    assert got == ("summary layout=1 text=דרייברים: X1 ← דיסק אחד ב-CLONE-01 · X1 ← דיסק אחד ב-CLONE-01 · "
                   "X1 ← דיסק אחד ב-CLONE-02"), f"disk 1 has HP X1 and disk 2 follows the current LENOVO X1: {got}"


@GUI_BUILD
def test_the_line_stays_cut_when_a_shorter_machine_comes_after_the_cut(driver):
    """The room left at the cut depends on the length of the names, so the names are varied: for some of them the short
    machine at the end would fit in what is left after the cut."""
    for pad in range(16, 49, 2):
        names = "".join(f"machine N-{'x' * pad}-{i:02d} aa:{i:02d}\ndrawer 1 1 0\n" for i in range(31))
        script = LIB + names + "machine A aa:99\ndrawer 1 1 0\non 1\nreload\nsummary\n"
        text = last_line(driver, script).split("text=", 1)[1]
        assert text.endswith(" · ועוד"), f"pad {pad}: once the line is cut it ends there, a short machine later does not slip in: ...{text[-70:]}"


@GUI_BUILD
def test_a_machine_without_a_name_is_said_by_its_mac(driver):
    got = last_line(driver, LIB + "machine - aa:77\ndrawer 1 1 0\non 1\nreload\nsummary\n")
    assert got == "summary layout=1 text=דרייברים: HP EliteDesk 800 G6 ← דיסק אחד ב-aa:77", got


@GUI_BUILD
def test_a_summary_too_long_for_the_line_is_cut_and_says_so(driver):
    names = "".join(f"machine NAME-{'x' * 40}-{i:02d} aa:{i:02d}\ndrawer 1 1 0\n" for i in range(32))
    text = last_line(driver, LIB + names + "on 1\nreload\nsummary\n").split("text=", 1)[1]
    assert text.endswith(" · ועוד"), "a cut line says so"
    assert text.startswith("דרייברים: HP EliteDesk 800 G6 ← דיסק אחד ב-NAME-"), text[:60]
    assert len(text.encode()) < 2048, "and it is within the buffer"
    assert 0 < text.count("←") < 32, "some machines fit and not all"
    last = text[: -len(" · ועוד")].rsplit(" · ", 1)[1]
    assert last.endswith(tuple(f"-{i:02d}" for i in range(32))) and last.startswith("HP EliteDesk 800 G6 ← דיסק אחד ב-NAME-"), \
        f"the cut is between machines, never inside one: {last}"
    short = last_line(driver, LIB + "machine NAME-a aa:01\ndrawer 1 1 0\non 1\nreload\nsummary\n")
    assert not short.endswith("ועוד"), "a line that fits is not cut"


# --- the block and the tags, as they are laid out and what they offer to click ---------------------------------------

BLOCK = LIB + "on 1\n"


@GUI_BUILD
def test_the_block_is_one_row_when_off_and_grows_by_the_model_row_when_on_by_the_mockup_s_numbers(driver):
    """native-full.html: .drvr min-height 28, .drv margin-bottom 12, .drvc margin-top 8, the select 2px under its label and
    one field high (the driver's labels have no height: 28 + 8 + 2 + 36 + 12). A disabled block is the row alone."""
    assert last_line(driver, LIB + "block 0\n").startswith("block h=40 sel=0,0,0,0 "), "the switch off: the row and the gap"
    assert last_line(driver, "on 1\nblock 0\n").startswith("block h=40 sel=0,0,0,0 "), "no model in the library: the row and the gap"
    on = last_line(driver, BLOCK + "reload\nblock 0\n")
    assert on.startswith("block h=86 sel=307,38,293,36 "), "the model select is the first column: the right half of 600 px, 14 px gap"


@GUI_BUILD
def test_the_block_offers_the_switch_only_when_there_is_a_model_and_the_rest_only_when_it_is_on(driver):
    assert last_line(driver, LIB + "block 0\n").endswith(" hits=SWITCH"), "off: the switch only"
    assert last_line(driver, "on 1\nblock 0\n").endswith(" hits="), "disabled: nothing to click, drawn dim"
    on = last_line(driver, BLOCK + "reload\nblock 0\n")
    assert on.endswith(" hits=SWITCH,select:MODEL,ALL,PICK"), on


@GUI_BUILD
def test_the_select_shows_the_current_model_or_asks_to_choose_one(driver):
    assert " shown=HP HP EliteDesk 800 G6 " in last_line(driver, BLOCK + "reload\nblock 0\n")
    assert " shown=LENOVO ThinkCentre M70q Gen 3 " in last_line(driver, BLOCK + "reload\nchoose 1\nblock 0\n")
    assert " shown=בחרו דגם… " in last_line(driver, BLOCK + "block 0\n"), "no current model: it says to choose one"


HINT = {"unread": "רשימת הדגמים לא נקראה מהשרת — אי אפשר להוסיף דרייברים כרגע",
        "none": "אין בשרת חבילת דרייברים עם דגם מחשב — מוסיפים חבילה בקונסולה",
        "on": "החבילות שבשרת לדגם שנבחר יונחו על הדיסק אחרי השחזור",
        "off": "כבוי — לא יונחו דרייברים"}


def hint_of(driver: Path, script: str) -> str:
    line = last_line(driver, script + "block 0\n")
    return line.split(" hint=", 1)[1].rsplit(" hits=", 1)[0]


@GUI_BUILD
def test_the_sentence_next_to_the_switch_is_one_of_four_by_what_the_library_and_the_switch_say(driver):
    assert hint_of(driver, "read -1\n") == HINT["unread"], "the list was not read from the server"
    assert hint_of(driver, "read -1\non 1\n") == HINT["unread"], "and the switch does not change that"
    assert hint_of(driver, "read 0\n") == HINT["none"], "read, and it has no model"
    assert hint_of(driver, "read 3\n") == HINT["none"], "a count that says 'read' with no model rows"
    assert hint_of(driver, LIB + "read -1\n") == HINT["off"], "models that arrived are models: the missing count does not make the list unread"
    assert hint_of(driver, LIB) == HINT["off"], "the switch off"
    assert hint_of(driver, LIB + "on 1\n") == HINT["on"], "the switch on"


TAGS = LIB + ROOM + "on 1\npick 1\nreload\n"


@GUI_BUILD
def test_a_tag_wears_the_model_of_its_disk_or_none_and_is_clickable_at_its_own_id(driver):
    """The tag's hit id is HIT_ROOM_DTAG_BASE + machine * MAX_DRAWERS (8) + the drawer's index in the machine."""
    assert last_line(driver, TAGS + "tag 0 0\n") == "tag hits=1 id=0 drawn=HP EliteDesk 800 G6"
    assert last_line(driver, TAGS + "tag 1 1\n") == "tag hits=1 id=9 drawn=HP EliteDesk 800 G6"
    assert last_line(driver, TAGS + "click 0 1\ntag 0 0\n") == "tag hits=1 id=0 drawn=בלי", "a disk clicked to none says so"
    assert last_line(driver, TAGS + "click 0 1\nchoose 1\ntag 0 0\n") == "tag hits=1 id=0 drawn=בלי"


@GUI_BUILD
def test_a_tag_is_drawn_only_in_pick_mode_with_the_switch_on_and_for_a_drawer_that_is_there(driver):
    assert last_line(driver, TAGS + "pick 0\ntag 0 0\n").startswith("tag hits=0 "), "mode 'all chosen disks': no tags"
    assert last_line(driver, TAGS + "on 0\ntag 0 0\n").startswith("tag hits=0 "), "the switch off: no tags"
    assert last_line(driver, TAGS + "nomodels\ntag 0 0\n").startswith("tag hits=0 "), "nothing to put on a disk"
    for index in (3, -1):
        assert last_line(driver, TAGS + f"tag 0 {index}\n").startswith("tag hits=0 "), f"machine 0 has drawers 0..2, not {index}"


# --- what the screen says (the real GUI) ------------------------------------------------------------------------

HEAD = ("machine_name=BUILD-01\nserver_name=imagesrv-ta\nserver_addr=10.44.0.1\nmessage=x|y\nhello_age=4\nhello_rc=200\n")
MAC = "a0:48:1c:8a:18:40"


def room_state(models: int, read: bool = True, extra: str = "") -> str:
    return (HEAD + f"machine=CLONE-01|{MAC}|1|1|2|done|100|1|\nmachine_drawers=0|2\n"
            "room_drawer=0|1|S1|Model A|256060514304|passed|1|1\nroom_drawer=0|2|S2|Model B|256060514304|passed|1|1\n"
            + (f"driver_models={models}\n" if read else "")
            + "driver_model=HP|HP EliteDesk 800 G6\ndriver_model=LENOVO|ThinkCentre M70q Gen 3\n" * (1 if models else 0)
            + "round=office365|1|0|0|2|0|2|-1|-1|-1\n" + extra)


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5489"))


def card(binary, tmp_path, state: str, name: str = "room-drivers-light") -> list[str]:
    return render(binary, tmp_path, state, "1280x800")[name]


UNREAD = "רשימת הדגמים לא נקראה מהשרת — אי אפשר להוסיף דרייברים כרגע"
NONE = "אין בשרת חבילת דרייברים עם דגם מחשב — מוסיפים חבילה בקונסולה"
DRV_ON = "החבילות שבשרת לדגם שנבחר יונחו על הדיסק אחרי השחזור"
DRV_OFF = "כבוי — לא יונחו דרייברים"


@GUI_BUILD
def test_the_switch_says_why_it_is_disabled_in_two_different_sentences(binary, tmp_path):
    unread = card(binary, tmp_path, room_state(0, read=False))
    none = card(binary, tmp_path, room_state(0))
    assert UNREAD in unread and NONE not in unread and "להוסיף דרייברים" in unread, "the list was not read from the server"
    assert NONE in none and UNREAD not in none, "the server was read and has no model"
    assert DRV_ON not in none and DRV_OFF not in none


@GUI_BUILD
def test_with_models_the_card_says_what_the_switch_will_do_and_draws_the_model_row(binary, tmp_path):
    lines = card(binary, tmp_path, room_state(2))
    assert DRV_ON in lines and DRV_OFF not in lines and UNREAD not in lines and NONE not in lines
    for text in ("להוסיף דרייברים", "כל הדיסקים שנבחרו", "לבחור דיסקים", "על אילו דיסקים",
                 "דגם לסימון — לחיצה על תגית של דיסק מחילה אותו"):
        assert text in lines, text
    assert "דגם מחשב" not in lines, "pick mode asks for the model to mark, not the model of the computer"
    for text in ("להוסיף דרייברים", "על אילו דיסקים", "דגם לסימון — לחיצה על תגית של דיסק מחילה אותו"):
        assert lines.count(text) == 2, f"{text}: once when the block is measured and once when it is drawn"


@GUI_BUILD
def test_the_card_shows_the_chosen_model_a_tag_on_each_disk_and_none_on_the_one_that_was_clicked_off(binary, tmp_path):
    lines = card(binary, tmp_path, room_state(2))
    assert lines.count("בלי") == 1, f"CLONE-01's second disk was clicked to none (the card does it itself): {lines}"
    assert lines.count("HP EliteDesk 800 G6") == 1, "and the first disk wears the model"
    summary = next(line for line in lines if line.startswith("דרייברים:"))
    assert summary == "דרייברים: HP EliteDesk 800 G6 ← דיסק אחד ב-CLONE-01 · בלי ← CLONE-01", summary


@GUI_BUILD
def test_with_the_switch_off_the_card_says_nothing_will_be_laid_and_draws_no_tags_and_no_summary(binary, tmp_path):
    lines = card(binary, tmp_path, room_state(2), "room-light")
    assert DRV_OFF in lines and DRV_ON not in lines and UNREAD not in lines and NONE not in lines
    assert "להוסיף דרייברים" in lines
    assert "בלי" not in lines and "HP EliteDesk 800 G6" not in lines, "no tag on a disk while the switch is off"
    assert not any(line.startswith("דרייברים:") for line in lines), "and no summary line"
    for text in ("כל הדיסקים שנבחרו", "לבחור דיסקים", "על אילו דיסקים"):
        assert text not in lines, f"{text}: the model row and the two modes appear only with the switch on"


@GUI_BUILD
def test_the_unread_state_wins_over_no_models_and_a_read_list_with_models_has_no_unread_sentence(binary, tmp_path):
    assert UNREAD in card(binary, tmp_path, room_state(0, read=False))
    assert UNREAD not in card(binary, tmp_path, room_state(2, read=False)), \
        "models that arrived are models: the missing count line does not make the list unread"
