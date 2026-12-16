"""#5266 -- negative control for `native-gui/src/canceldlg.c`, `lc_pull.c` and `smarttbl.c`: the logic and the words that the
render tests of `test_cancel_drawer_1386_native.py`, `test_native_cloner_pull.py` and `test_native_smart_table_1859.py` leave
alive, because a one-shot `--png` render never presses a key, never clicks, and never reloads the state.

One small C driver is linked with the real sources (every `.c` of the GUI but `main.c`, like `test_native_smart_table_1859.py`):
it builds the `App` and its `State` the way the screens read them, sends events, and prints what the code answered. The
expectations are written from what the files say they do (the comments in the three files and the mockup of #1386), not
copied from the output. The words and the pixels come from `--png` with `IMAGESRV_GUI_TEXTLOG`, as in the existing tests.

canceldlg.c
* `cdlg_open`: refuses a pick that is not in the list (-1 and exactly N), answers 1 when it opened; the picker (X) only when
  there is more than one writer to choose from.
* `cdlg_handle`: nothing when closed; a mouse move is not an answer; Esc keeps writing; **Del** (never Enter) confirms the
  chosen pick; Up/Down move the choice round the list, only with the picker; a click on a card chooses it, on the buttons
  answers; any other key is taken and changes nothing.
* `cdlg_after_reload`: the window follows the drawer it names (by mac and device) when the list moves, and closes when that
  drawer is no longer writing.
* `cdlg_draw`: the title, where the disk is and how far it got, the four consequences, and the writers of the picker once each.

lc_pull.c
* which drawers can be ticked (by place in the list: red SMART is never written, a repeated name or no name is not offered),
  the ports sent to the agent (ticked, still attached, still the disk it was ticked on), the names in the confirm window,
  what "not ready" says, the focus after a reload, and every key and click of the drawer row and of the confirm window.

smarttbl.c
* `S` opens the first drawer that is not green and has a table, else the first with one; Tab and Shift+Tab walk the drawers that
  have one, round; the arrows and the wheel scroll and never go above the first row; the scrim closes it, the panel does not;
  it closes when its disk goes; the keys line says Tab only when there is another table.
* the numbers have their thousands separators and a missing one is a dash; a critical attribute that did not rise is no rise;
  the banner names at most three and counts the rest; only the rows that fit are drawn; a disk with no drawer is named by its
  connection; the dot of an orange tag is not the critical tag's blue; the sample drawer of `--png` without a table.

Equivalent, and not tested (3 of 48 mutants):
* `cdlg_after_reload`, `at = -1` -> `at = -2` (`cancel004`): the only use of it is `at < 0`.
* `sample()` of smarttbl.c, a row's `rose` of -1 -> -2 (`smartt013`, `smartt014`): the table draws a rise only for `rose > 0`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from disk_rules_state import with_rules
from native import requires_native
from test_cancel_drawer_1386_native import BUILD, _drawer
from test_cloner_gui import GUI, _build_gui, _pkgconfig, _png_rgb, _token, posix
from test_native_smart_table_1859 import DISKS, HEAD, ROWS, count, render, state, table
from test_room_screens_lc_design import CDISKS

GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui is built on the lab only",
)

DRIVER = r'''
#include <stdio.h>
#include <string.h>
#include "canceldlg.h"
#include "lcui.h"
#include "screens_rounds.h"
#include "smarttbl.h"
#include "state.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
static App a;
static Event key(int k) { Event e = { .type = UIEV_KEY, .key = k }; return e; }
static Event chr(int c) { Event e = { .type = UIEV_CHAR, .ch = c }; return e; }
static Event click(void) { Event e = { .type = UIEV_CLICK, .x = 10, .y = 10 }; return e; }
static void hit(int id) { a.nhits = 0; a.scale = 1; a.hits[a.nhits].id = id; a.hits[a.nhits].r = (Rect){ 5, 5, 10, 10 }; a.nhits++; }
static void load(const char *path) {
    FILE *f = fopen(path, "r"); if (!f) { printf("no state %s\n", path); return; }
    state_parse(&a.st, f); fclose(f);
    a.theme = &THEME_LIGHT; a.scale = 1; a.signed_in = 1;
    a.screen = SCREEN_STANDBY; a.force_standby = 1; a.force_cloner = 1; a.fixed_clock = 1;
}
static void dlg(const char *what) {
    printf("%s open=%d sel=%d n=%d picker=%d build=%d\n", what, a.cdlg.open, a.cdlg.sel, a.cdlg.n, a.cdlg.picker, a.cdlg.build);
}
static void cancel(char **argv) {
    CancelPick p[MAX_CANCEL_PICKS], done;
    load(argv[2]);
    printf("picks=%d\n", cloner_cancel_picks(&a, p, MAX_CANCEL_PICKS));
    printf("open past the end -> %d\n", cdlg_open(&a, 0, 2, 0)); dlg("after-past-end");
    printf("open -1 -> %d\n", cdlg_open(&a, 0, -1, 0)); dlg("after-minus-1");
    printf("handle closed -> %d done=[%s]\n", cdlg_handle(&a, &(Event){ .type = UIEV_KEY, .key = KEYSYM_DELETE }, &done), done.dev);
    printf("open 0 no picker -> %d\n", cdlg_open(&a, 0, 0, 0)); dlg("opened");
    Event e = key(KEYSYM_DOWN);
    printf("down without picker -> %d\n", cdlg_handle(&a, &e, &done)); dlg("down-no-picker");
    e = key(KEYSYM_UP); cdlg_handle(&a, &e, &done); dlg("up-no-picker");
    printf("open 0 picker -> %d\n", cdlg_open(&a, 0, 0, 1)); dlg("picker");
    e = (Event){ .type = UIEV_MOVE };
    printf("move -> %d\n", cdlg_handle(&a, &e, &done)); dlg("after-move");
    e = key(KEYSYM_DOWN); printf("down -> %d\n", cdlg_handle(&a, &e, &done)); dlg("down");
    e = key(KEYSYM_DOWN); cdlg_handle(&a, &e, &done); dlg("down-wraps");
    e = key(KEYSYM_UP); cdlg_handle(&a, &e, &done); dlg("up-wraps");
    e = key(KEYSYM_UP); cdlg_handle(&a, &e, &done); dlg("up");
    e = key(KEYSYM_ENTER); printf("enter -> %d done=[%s]\n", cdlg_handle(&a, &e, &done), done.dev); dlg("after-enter");
    e = chr('x'); printf("char -> %d\n", cdlg_handle(&a, &e, &done)); dlg("after-char");
    e = key(KEYSYM_ESC); printf("esc -> %d done=[%s]\n", cdlg_handle(&a, &e, &done), done.dev); dlg("after-esc");
    cdlg_open(&a, 0, 1, 1);
    e = key(KEYSYM_DELETE); printf("del -> %d done=[%s]\n", cdlg_handle(&a, &e, &done), done.dev); dlg("after-del");
    /* the mouse */
    cdlg_open(&a, 0, 0, 1);
    hit(HIT_CDLG_PICK_BASE + 1); e = click(); printf("click pick 1 -> %d\n", cdlg_handle(&a, &e, &done)); dlg("after-pick-1");
    hit(HIT_CDLG_PICK_BASE + 2); e = click(); cdlg_handle(&a, &e, &done); dlg("after-pick-2-out-of-range");
    hit(HIT_CDLG_PICK_BASE - 1); e = click(); cdlg_handle(&a, &e, &done); dlg("after-pick-below-base");
    a.nhits = 0; e = click(); printf("click on nothing -> %d\n", cdlg_handle(&a, &e, &done)); dlg("after-nothing");
    hit(HIT_CDLG_GO); e = click(); printf("click go -> %d done=[%s]\n", cdlg_handle(&a, &e, &done), done.dev); dlg("after-go");
    cdlg_open(&a, 0, 0, 1);
    hit(HIT_CDLG_KEEP); e = click(); printf("click keep -> %d done=[%s]\n", cdlg_handle(&a, &e, &done), done.dev); dlg("after-keep");
    /* a reload while it is open */
    cdlg_open(&a, 0, 1, 1);
    cdlg_after_reload(&a); dlg("reload-same");
    load(argv[3]);                       /* only sdb writes now */
    cdlg_after_reload(&a); dlg("reload-only-sdb");
    load(argv[4]);                       /* nothing writes */
    cdlg_after_reload(&a); dlg("reload-none");
    cdlg_after_reload(&a); dlg("reload-closed");
    load(argv[2]); cdlg_open(&a, 0, 0, 1);   /* sda */
    load(argv[3]); cdlg_after_reload(&a); dlg("sda-gone");
    printf("build open without a round -> %d\n", cdlg_open(&a, 1, 0, 1));
}

static IdleDisk disk(int port, const char *dev, const char *smart, const char *key, const char *conn) {
    IdleDisk d; memset(&d, 0, sizeof d);
    d.port = port; snprintf(d.dev, sizeof d.dev, "%s", dev); snprintf(d.smart, sizeof d.smart, "%s", smart);
    snprintf(d.key, sizeof d.key, "%s", key); snprintf(d.conn, sizeof d.conn, "%s", conn);
    return d;
}
static void ticks(const char *what) {
    char ports[200], names[300], raw[MAX_DRAWERS + 1];
    int n = lc_pull_ports(&a, ports, sizeof ports); lc_pull_names(&a, names, sizeof names);
    for (int p = 1; p <= MAX_DRAWERS; p++) raw[p - 1] = (char)('0' + a.pull_sel[p]);
    raw[MAX_DRAWERS] = 0;
    printf("%s n=%d ports=[%s] names=[%s] focus=%d confirm=%d err=[%s] raw=%s\n", what, n, ports, names, a.pull_focus, a.confirm, a.st.form_error, raw);
}
static void pull(void) {
    memset(&a, 0, sizeof a);
    a.theme = &THEME_LIGHT; a.scale = 1; a.force_cloner = 1; a.st.lc.screen = LC_SCREEN_PULL;
    a.st.idisks[0] = disk(1, "sda", "ok", "", "");
    a.st.idisks[1] = disk(2, "sdb", "fail", "", "");
    a.st.idisks[2] = disk(0, "nvme0n1", "warn", "nvme:0000:03:00.0", "NVMe 03:00.0");
    a.st.idisks[3] = disk(3, "sdc", "ok", "", "");
    a.st.idisks[4] = disk(3, "sdd", "ok", "", "");        /* the same name as the one before: not offered */
    a.st.idisks[5] = disk(0, "sde", "ok", "", "");        /* nothing names it: not offered */
    a.st.nidisks = 6;
    snprintf(a.st.images[0].id, sizeof a.st.images[0].id, "img-a");
    snprintf(a.st.images[1].id, sizeof a.st.images[1].id, "img-b"); a.st.images[1].unchecked = 1;
    a.st.nimages = 2;
    printf("selectable:"); for (int p = 0; p <= MAX_DRAWERS + 1; p++) printf(" %d", lc_pull_selectable(&a, p)); printf("\n");
    lc_pull_tick(&a, 0, 1); printf("tick 0 -> sel0=%d\n", a.pull_sel[0]);
    ticks("none");
    lc_pull_tick(&a, 1, 1); lc_pull_tick(&a, 3, 1); lc_pull_tick(&a, 4, 1); ticks("three");
    char small[5]; printf("small n=%d out=[%s]\n", lc_pull_ports(&a, small, sizeof small), small);
    lc_pull_tick(&a, 2, 1); lc_pull_tick(&a, 5, 1); lc_pull_tick(&a, 6, 1); ticks("red-dup-nameless-ticked");
    a.st.idisks[0].port = 2; ticks("place-1-is-another-disk-now");
    a.st.idisks[0].port = 1; ticks("place-1-is-back");
    a.st.idisks[2].smart[0] = 0; snprintf(a.st.idisks[2].smart, sizeof a.st.idisks[2].smart, "fail"); ticks("nvme-went-red");
    snprintf(a.st.idisks[2].smart, sizeof a.st.idisks[2].smart, "warn");
    { Rect area = { 0, 0, 500, 400 }; cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, 600, 400);
      cairo_t *cr = cairo_create(s);
      area.w = 700; printf("height wide=%.0f", lc_pull_drawers(&a, cr, area, 0)); area.w = 500; printf(" mid=%.0f", lc_pull_drawers(&a, cr, area, 0));
      area.w = 100; printf(" tiny=%.0f", lc_pull_drawers(&a, cr, area, 0));
      int keep = a.st.nidisks; a.st.nidisks = 0; area.w = 500; printf(" none=%.0f\n", lc_pull_drawers(&a, cr, area, 0)); a.st.nidisks = keep;
      cairo_destroy(cr); cairo_surface_destroy(s); }
    /* ready */
    a.restore_image_sel = 0; printf("ready image 0 -> %d\n", lc_pull_ready(&a)); ticks("r0");
    a.restore_image_sel = 3; printf("ready image 3 -> %d\n", lc_pull_ready(&a)); ticks("r3");
    a.restore_image_sel = 2; printf("ready unchecked image -> %d\n", lc_pull_ready(&a)); ticks("r2");
    a.restore_image_sel = 1; memset(a.pull_sel, 0, sizeof a.pull_sel); memset(a.pull_tok, 0, sizeof a.pull_tok); a.pull_focus = 0;
    printf("ready no ticks -> %d\n", lc_pull_ready(&a)); ticks("rn");
    /* a reload */
    lc_pull_tick(&a, 1, 1); lc_pull_tick(&a, 3, 1); a.pull_focus = 3;
    printf("ready -> %d\n", lc_pull_ready(&a)); ticks("ready");
    snprintf(a.st.idisks[2].smart, sizeof a.st.idisks[2].smart, "fail"); lc_pull_after_reload(&a); ticks("reload-3-red");
    a.pull_focus = 1; snprintf(a.st.idisks[0].smart, sizeof a.st.idisks[0].smart, "fail"); lc_pull_after_reload(&a); ticks("reload-1-red");
    printf("reload focus=%d\n", a.pull_focus);
}

static void keys(void) {
    Event e;
    pull();
    snprintf(a.st.idisks[0].smart, sizeof a.st.idisks[0].smart, "ok"); snprintf(a.st.idisks[2].smart, sizeof a.st.idisks[2].smart, "warn");
    a.restore_image_sel = 1; a.pull_focus = 0; a.nhits = 0;
    a.force_cloner = 0; e = key(KEYSYM_TAB); printf("inactive -> %d\n", lc_pull_handle(&a, &e)); a.force_cloner = 1;
    a.st.lc.screen = LC_SCREEN_LOCAL; printf("other screen -> %d\n", lc_pull_handle(&a, &e)); a.st.lc.screen = LC_SCREEN_PULL;
    printf("lc_pull_active=%d\n", lc_pull_active(&a));
    e = key(KEYSYM_DOWN); printf("down -> %d\n", lc_pull_handle(&a, &e)); ticks("down-takes-focus");
    e = key(KEYSYM_DOWN); printf("down again -> %d\n", lc_pull_handle(&a, &e)); ticks("down-again");
    e = key(KEYSYM_LEFT); printf("left -> %d\n", lc_pull_handle(&a, &e)); ticks("left-next-disk");
    e = key(KEYSYM_LEFT); lc_pull_handle(&a, &e); ticks("left-again");
    e = key(KEYSYM_RIGHT); lc_pull_handle(&a, &e); ticks("right");
    e = key(KEYSYM_RIGHT); lc_pull_handle(&a, &e); ticks("right-again");
    e = key(KEYSYM_RIGHT); lc_pull_handle(&a, &e); ticks("right-at-the-end");
    e = chr(' '); printf("space -> %d\n", lc_pull_handle(&a, &e)); ticks("space-ticks");
    e = chr(' '); lc_pull_handle(&a, &e); ticks("space-unticks");
    e = key(KEYSYM_UP); printf("up -> %d\n", lc_pull_handle(&a, &e)); ticks("up-leaves-the-row");
    e = chr(' '); printf("space without focus -> %d\n", lc_pull_handle(&a, &e)); ticks("space-nothing");
    e = key(KEYSYM_TAB); printf("tab -> %d\n", lc_pull_handle(&a, &e)); ticks("tab-in");
    e = key(KEYSYM_BACKTAB); printf("backtab -> %d\n", lc_pull_handle(&a, &e)); ticks("backtab-out");
    e = key(KEYSYM_UP); printf("up without focus -> %d\n", lc_pull_handle(&a, &e));
    e = chr('A'); printf("A -> %d\n", lc_pull_handle(&a, &e)); ticks("A-the-healthy-only");
    /* clicks on the drawers */
    memset(a.pull_sel, 0, sizeof a.pull_sel); memset(a.pull_tok, 0, sizeof a.pull_tok); a.pull_focus = 0;
    hit(HIT_PULL_DRAWER_BASE + 1); e = click(); printf("click drawer 1 -> %d\n", lc_pull_handle(&a, &e)); ticks("click-ticks");
    e = click(); lc_pull_handle(&a, &e); ticks("click-unticks");
    hit(HIT_PULL_DRAWER_BASE + 2); e = click(); printf("click the red drawer -> %d\n", lc_pull_handle(&a, &e)); ticks("click-red");
    hit(HIT_PULL_DRAWER_BASE + MAX_DRAWERS + 1); e = click(); printf("click past the last -> %d\n", lc_pull_handle(&a, &e));
    /* ready, confirm, start */
    lc_pull_tick(&a, 1, 1); lc_pull_tick(&a, 4, 1);
    e = key(KEYSYM_ENTER); printf("enter -> %d\n", lc_pull_handle(&a, &e)); ticks("enter-asks");
    e = key(KEYSYM_DOWN); printf("key while asking -> %d\n", lc_pull_handle(&a, &e));
    e = (Event){ .type = UIEV_MOVE }; printf("move while asking -> %d\n", lc_pull_handle(&a, &e));
    e = key(KEYSYM_ESC); printf("esc while asking -> %d\n", lc_pull_handle(&a, &e)); ticks("esc-cancels");
    hit(HIT_RESTORE_START); e = click(); printf("click start -> %d\n", lc_pull_handle(&a, &e)); ticks("start-asks");
    hit(HIT_CONFIRM_CANCEL); e = click(); printf("click cancel -> %d\n", lc_pull_handle(&a, &e)); ticks("cancel-click");
    hit(HIT_RESTORE_START); e = click(); lc_pull_handle(&a, &e);
    hit(HIT_CONFIRM_OK); e = click(); printf("click ok -> %d\n", lc_pull_handle(&a, &e)); ticks("ok-click");
    e = key(KEYSYM_ENTER); lc_pull_handle(&a, &e);
    e = key(KEYSYM_ENTER); printf("enter to erase -> %d\n", lc_pull_handle(&a, &e)); ticks("enter-erases");
    memset(a.pull_sel, 0, sizeof a.pull_sel); memset(a.pull_tok, 0, sizeof a.pull_tok);
    e = key(KEYSYM_ENTER); printf("enter not ready -> %d\n", lc_pull_handle(&a, &e)); ticks("not-ready");
    hit(HIT_RESTORE_START); e = click(); printf("click start not ready -> %d\n", lc_pull_handle(&a, &e)); ticks("not-ready-click");
    a.confirm = CONFIRM_RESTORE; e = key(KEYSYM_ENTER); lc_pull_handle(&a, &e); ticks("erase-nothing");
    /* back */
    lc_pull_tick(&a, 1, 1); a.pull_focus = 1; a.pick_in_folder = 1;
    e = key(KEYSYM_ESC); printf("esc in a folder -> %d\n", lc_pull_handle(&a, &e)); ticks("esc-folder");
    a.pick_in_folder = 0; a.dd_open = 1; printf("esc in a menu -> %d\n", lc_pull_handle(&a, &e)); a.dd_open = 0;
    printf("esc -> %d\n", lc_pull_handle(&a, &e)); ticks("esc-back");
    lc_pull_tick(&a, 1, 1); hit(HIT_BACK); e = click(); printf("click back -> %d\n", lc_pull_handle(&a, &e)); ticks("click-back");
    e = chr('z'); printf("other char -> %d\n", lc_pull_handle(&a, &e));
    a.confirm = CONFIRM_TOOL; e = key(KEYSYM_ENTER); printf("another confirm -> %d\n", lc_pull_handle(&a, &e));
}

static void smt_say(const char *what) { printf("%s open=%d dev=%s top=%d\n", what, a.smt.open, a.smt.dev, a.smt.top); }
static void smt_world(int with_green_head) {
    memset(&a, 0, sizeof a);
    a.theme = &THEME_LIGHT; a.scale = 1; a.screen = SCREEN_STANDBY;
    a.st.idisks[0] = disk(1, "sda", "passed", "", ""); a.st.idisks[1] = disk(2, "sdb", "ok", "", "");
    a.st.idisks[2] = disk(3, "sdc", "fail", "", ""); a.st.idisks[3] = disk(4, "sdd", "warn", "", "");
    a.st.idisks[4] = disk(5, "sde", "ok", "", "");
    a.st.nidisks = 5;
    int k = 0;
    if (with_green_head) a.st.smheads[k++] = (SmHead){ .dev = "sda", .total = 1, .cmp = '0' };
    a.st.smheads[k++] = (SmHead){ .dev = "sdc", .total = 1, .cmp = '0' };     /* red */
    a.st.smheads[k++] = (SmHead){ .dev = "sdd", .total = 1, .cmp = '0' };     /* orange: a later one than the red */
    a.st.nsmheads = k;                                                         /* sdb and sde have no table */
}
static void smt(void) {
    Event e = { .type = UIEV_CHAR, .ch = 's' };
    smt_world(1);
    printf("head of nothing=%d head of empty=%d head of sdc=%d\n", smt_head(&a.st, "nope") != NULL, smt_head(&a.st, "") != NULL, smt_head(&a.st, "sdc") != NULL);
    printf("keys closed=[%s]\n", smt_keys(&a));
    printf("S -> %d\n", smt_handle(&a, &e)); smt_say("S-opens-the-first-that-is-not-green");
    printf("keys many=[%s]\n", smt_keys(&a));
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_TAB }; printf("tab -> %d\n", smt_handle(&a, &e)); smt_say("tab");
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_TAB }; smt_handle(&a, &e); smt_say("tab-wraps");
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_BACKTAB }; smt_handle(&a, &e); smt_say("backtab-wraps");
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_BACKTAB }; smt_handle(&a, &e); smt_say("backtab");
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_UP }; smt_handle(&a, &e); smt_say("up-at-the-top");
    a.smt.top = 4;
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_UP }; smt_handle(&a, &e); smt_say("up");
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_DOWN }; smt_handle(&a, &e); smt_handle(&a, &e); smt_say("down-twice");
    e = (Event){ .type = UIEV_SCROLL, .delta = 1 }; smt_handle(&a, &e); smt_say("wheel-up");
    e = (Event){ .type = UIEV_SCROLL, .delta = -1 }; smt_handle(&a, &e); smt_handle(&a, &e); smt_say("wheel-down-twice");
    e = (Event){ .type = UIEV_SCROLL, .delta = 1 }; for (int i = 0; i < 5; i++) smt_handle(&a, &e); smt_say("wheel-up-past-the-top");
    e = (Event){ .type = UIEV_MOVE }; printf("move -> %d\n", smt_handle(&a, &e));
    hit(HIT_SMT_PANEL); e = (Event){ .type = UIEV_CLICK, .x = 10, .y = 10 }; printf("click the panel -> %d\n", smt_handle(&a, &e)); smt_say("panel-stays");
    hit(HIT_SMT_SCRIM); printf("click the scrim -> %d\n", smt_handle(&a, &e)); smt_say("scrim-closes");
    e = (Event){ .type = UIEV_CHAR, .ch = 'S' }; smt_handle(&a, &e); smt_say("capital-S");
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_ESC }; printf("esc -> %d\n", smt_handle(&a, &e)); smt_say("esc");
    /* clicks on the bays when it is closed */
    hit(HIT_SMT_BASE + 3); e = (Event){ .type = UIEV_CLICK, .x = 10, .y = 10 }; printf("click bay 3 -> %d\n", smt_handle(&a, &e)); smt_say("bay-3");
    a.smt.open = 0; hit(HIT_SMT_BASE + 5); printf("click past the disks -> %d\n", smt_handle(&a, &e)); smt_say("bay-5");
    a.smt.open = 0; hit(HIT_SMT_BASE + MAX_DRAWERS); printf("click past the drawers -> %d\n", smt_handle(&a, &e)); smt_say("bay-max");
    a.smt.open = 0; printf("other char closed -> %d\n", smt_handle(&a, &(Event){ .type = UIEV_CHAR, .ch = 'x' }));
    /* the disk went while it was open */
    a.smt.open = 1; snprintf(a.smt.dev, sizeof a.smt.dev, "sdc"); a.st.nidisks = 2;
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_DOWN }; printf("disk gone -> %d\n", smt_handle(&a, &e)); smt_say("gone");
    smt_world(1); a.smt.open = 1; snprintf(a.smt.dev, sizeof a.smt.dev, "sdb");
    printf("no head -> %d\n", smt_handle(&a, &e)); smt_say("no-head");
    /* only green tables: S opens the first; no tables: nothing */
    smt_world(1); a.st.idisks[2] = disk(3, "sdc", "ok", "", ""); a.st.idisks[3] = disk(4, "sdd", "ok", "", "");
    e = (Event){ .type = UIEV_CHAR, .ch = 's' }; printf("S all green -> %d\n", smt_handle(&a, &e)); smt_say("all-green");
    smt_world(0); a.st.nsmheads = 0; printf("S no tables -> %d\n", smt_handle(&a, &e)); smt_say("no-tables");
    smt_world(1); a.st.nsmheads = 1; a.st.smheads[0] = (SmHead){ .dev = "sdc", .total = 1, .cmp = '0' };
    a.smt.open = 1; snprintf(a.smt.dev, sizeof a.smt.dev, "sdc");
    printf("keys one=[%s]\n", smt_keys(&a));
    e = (Event){ .type = UIEV_KEY, .key = KEYSYM_TAB }; smt_handle(&a, &e); smt_say("tab-with-one");
    a.screen = SCREEN_ROOM; printf("other screen -> %d\n", smt_handle(&a, &e)); smt_say("other-screen");
}

int main(int argc, char **argv) {
    if (argc < 2) return 2;
    if (!strcmp(argv[1], "cancel") && argc == 5) { cancel(argv); return 0; }
    if (!strcmp(argv[1], "pull")) { pull(); return 0; }
    if (!strcmp(argv[1], "keys")) { keys(); return 0; }
    if (!strcmp(argv[1], "smt")) { smt(); return 0; }
    return 3;
}
'''


@pytest.fixture(scope="module")
def driver(tmp_path_factory):
    d = tmp_path_factory.mktemp("drv5266")
    (d / "driver.c").write_text(DRIVER, encoding="utf-8", newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=GUI, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=30, check=False).stdout.split()
    build = subprocess.run(
        ["bash", "-c", ('cc -O2 -D_FORTIFY_SOURCE=2 -Wall -Wextra -Werror -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                    '-o "$2" "$3" "${@:4}" $(pkg-config --libs pangocairo cairo libdrm) -lm'),
         "_", posix(GUI), posix(d / "driver"), posix(d / "driver.c"), *[posix(GUI / s) for s in srcs if not s.endswith("main.c")]],
        capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL, check=False)
    assert build.returncode == 0, build.stderr
    return d / "driver"


def run_driver(driver: Path, *args: str) -> list[str]:
    run = subprocess.run([str(driver), *args], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, check=False,
                         env=dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf")), encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return run.stdout.splitlines()


def _state(tmp_path: Path, name: str, drawers: str) -> str:
    p = tmp_path / f"{name}.txt"
    p.write_text("cloner=office365\n" + CDISKS + drawers + "message=x|y\n", encoding="utf-8", newline="\n")
    ahead = __import__("time").time() + 3600
    os.utime(p, (ahead, ahead))
    return posix(p)


@GUI_BUILD
def test_the_cancel_window_opens_only_on_a_pick_that_exists_and_answers_to_the_right_keys_and_clicks(driver, tmp_path):
    both = _state(tmp_path, "both", _drawer(1, "sda", "writing", .5) + _drawer(2, "sdb", "writing", .25))
    only_sdb = _state(tmp_path, "sdb", _drawer(1, "sda", "done", 1) + _drawer(2, "sdb", "writing", .25))
    none = _state(tmp_path, "none", _drawer(1, "sda", "done", 1) + _drawer(2, "sdb", "done", 1))
    out = run_driver(driver, "cancel", both, only_sdb, none)
    assert "picks=2" in out
    assert "open past the end -> 0" in out and "after-past-end open=0 sel=0 n=0 picker=0 build=0" in out
    assert "open -1 -> 0" in out and "after-minus-1 open=0 sel=0 n=0 picker=0 build=0" in out
    assert "handle closed -> 0 done=[]" in out, "a closed window takes nothing and names nothing"
    assert "open 0 no picker -> 1" in out and "opened open=1 sel=0 n=2 picker=0 build=0" in out
    assert "down without picker -> 1" in out and "down-no-picker open=1 sel=0 n=2 picker=0 build=0" in out
    assert "up-no-picker open=1 sel=0 n=2 picker=0 build=0" in out, "without the picker the arrows choose nothing"
    assert "open 0 picker -> 1" in out and "picker open=1 sel=0 n=2 picker=1 build=0" in out
    assert "move -> 0" in out and "after-move open=1 sel=0 n=2 picker=1 build=0" in out
    assert "down -> 1" in out and "down open=1 sel=1 n=2 picker=1 build=0" in out
    assert "down-wraps open=1 sel=0 n=2 picker=1 build=0" in out and "up-wraps open=1 sel=1 n=2 picker=1 build=0" in out
    assert "up open=1 sel=0 n=2 picker=1 build=0" in out
    assert "enter -> 1 done=[]" in out and "after-enter open=1 sel=0 n=2 picker=1 build=0" in out, "Enter never confirms (mockup: Del)"
    assert "char -> 1" in out and "after-char open=1 sel=0 n=2 picker=1 build=0" in out
    assert "esc -> 1 done=[]" in out and "after-esc open=0 sel=0 n=2 picker=1 build=0" in out
    assert "del -> 1 done=[sdb]" in out and "after-del open=0 sel=1 n=2 picker=1 build=0" in out
    assert "click pick 1 -> 1" in out and "after-pick-1 open=1 sel=1 n=2 picker=1 build=0" in out
    assert "after-pick-2-out-of-range open=1 sel=1 n=2 picker=1 build=0" in out, "a card that is not in the list is not a choice"
    assert "after-pick-below-base open=1 sel=1 n=2 picker=1 build=0" in out
    assert "click on nothing -> 1" in out and "after-nothing open=1 sel=1 n=2 picker=1 build=0" in out
    assert "click go -> 1 done=[sdb]" in out and "after-go open=0 sel=1 n=2 picker=1 build=0" in out
    assert "click keep -> 1 done=[]" in out and "after-keep open=0 sel=0 n=2 picker=1 build=0" in out


@GUI_BUILD
def test_the_cancel_window_follows_its_drawer_through_a_reload_and_closes_when_it_stops_writing(driver, tmp_path):
    both = _state(tmp_path, "both", _drawer(1, "sda", "writing", .5) + _drawer(2, "sdb", "writing", .25))
    only_sdb = _state(tmp_path, "sdb", _drawer(1, "sda", "done", 1) + _drawer(2, "sdb", "writing", .25))
    none = _state(tmp_path, "none", _drawer(1, "sda", "done", 1) + _drawer(2, "sdb", "done", 1))
    out = run_driver(driver, "cancel", both, only_sdb, none)
    assert "reload-same open=1 sel=1 n=2 picker=1 build=0" in out
    assert "reload-only-sdb open=1 sel=0 n=1 picker=1 build=0" in out, "sdb is the first (and only) writer now: the window follows it"
    assert "reload-none open=0 sel=0 n=1 picker=1 build=0" in out and "reload-closed open=0 sel=0 n=1 picker=1 build=0" in out
    assert "sda-gone open=0 sel=0 n=2 picker=1 build=0" in out, "sda stopped writing: it is not swapped for sdb"
    assert "build open without a round -> 0" in out


@GUI_BUILD
def test_the_pull_screen_offers_the_drawers_that_can_be_written_and_sends_the_ones_ticked(driver):
    out = run_driver(driver, "pull")
    assert "selectable: 0 1 0 1 1 0 0 0 0 0" in out, "places 1, 3 and 4 only: red, a repeated name, no name, and past the list are not"
    assert "tick 0 -> sel0=0" in out
    assert "none n=0 ports=[] names=[] focus=0 confirm=0 err=[] raw=00000000" in out
    three = next(line for line in out if line.startswith("three "))
    assert "n=3 ports=[1,nvme:0000:03:00.0,3]" in three, three
    assert three.split("names=[")[1].split("]")[0].count(", ") == 2
    assert "names=[דיסק 1, NVMe 03:00.0, דיסק 3]" in three, "the confirm window names the disks that will be erased, in the order drawn"
    assert "small n=3 out=[1,nv]" in out, "the list is cut to the room it has, and the count is still the truth"
    red = next(line for line in out if line.startswith("red-dup-nameless-ticked"))
    assert "n=3 ports=[1,nvme:0000:03:00.0,3]" in red, "a red, a repeated and a nameless drawer cannot be ticked"
    moved = next(line for line in out if line.startswith("place-1-is-another-disk-now"))
    assert "n=2 ports=[nvme:0000:03:00.0,3]" in moved, "a list that shifted under a tick never moves it to another disk"
    assert "n=3 ports=[1,nvme:0000:03:00.0,3]" in next(line for line in out if line.startswith("place-1-is-back"))
    assert "n=2 ports=[1,3]" in next(line for line in out if line.startswith("nvme-went-red"))
    assert "height wide=54 mid=116 tiny=240 none=0" in out, "four drawn (the red one too): one row of 700, two of 500, one a row at 100"


@GUI_BUILD
def test_the_pull_screen_says_what_is_missing_and_clears_it_when_ready(driver):
    out = run_driver(driver, "pull")
    pick = "err=[בחרו אימג' לשחזור]"
    assert "ready image 0 -> 0" in out and pick in next(line for line in out if line.startswith("r0 "))
    assert "ready image 3 -> 0" in out and pick in next(line for line in out if line.startswith("r3 "))
    assert "ready unchecked image -> 0" in out and pick in next(line for line in out if line.startswith("r2 "))
    assert "ready no ticks -> 0" in out and "err=[סמנו לפחות מגירה אחת לשחזור]" in next(line for line in out if line.startswith("rn "))
    assert "ready -> 1" in out and "err=[]" in next(line for line in out if line.startswith("ready n="))


@GUI_BUILD
def test_a_reload_unticks_what_went_away_and_moves_the_focus_to_a_drawer_that_can_take_it(driver):
    out = run_driver(driver, "pull")
    gone = next(line for line in out if line.startswith("reload-3-red"))
    assert "n=1 ports=[1]" in gone and "focus=1" in gone and gone.endswith("raw=10000000"), gone   # place 2 is red too: the one before is 1
    last = next(line for line in out if line.startswith("reload-1-red"))
    assert "n=0 ports=[]" in last and "focus=4" in last and last.endswith("raw=00000000"), last   # nothing before it: the first that can be chosen
    assert "reload focus=4" in out


@GUI_BUILD
def test_the_drawer_row_keys_and_clicks_and_the_confirm_window(driver):
    out = run_driver(driver, "keys")

    def state(tag: str) -> str:
        return next(line for line in out if line.startswith(tag + " "))
    assert "inactive -> 0" in out and "other screen -> 0" in out and "lc_pull_active=1" in out
    assert "down -> 1" in out and "focus=1" in state("down-takes-focus")
    assert "down again -> 0" in out and "focus=1" in state("down-again"), "Down in the row is not the row's"
    assert "left -> 1" in out and "focus=3" in state("left-next-disk"), "RTL: Left is the next disk number (the red one is skipped)"
    assert "focus=4" in state("left-again") and "focus=3" in state("right") and "focus=1" in state("right-again")
    assert "focus=1" in state("right-at-the-end"), "the first drawer has none before it: the focus stays"
    assert "space -> 1" in out and "n=1 ports=[1]" in state("space-ticks") and "n=0" in state("space-unticks")
    assert "up -> 1" in out and "focus=0" in state("up-leaves-the-row")
    assert "space without focus -> 0" in out and "n=0" in state("space-nothing")
    assert "tab -> 1" in out and "focus=1" in state("tab-in") and "focus=0" in state("backtab-out")
    assert "up without focus -> 0" in out
    assert "A -> 1" in out and "n=2 ports=[1,3]" in state("A-the-healthy-only"), "A ticks the green ones: not the orange, not the red"
    assert "click drawer 1 -> 1" in out and "n=1 ports=[1]" in state("click-ticks") and "focus=1" in state("click-ticks")
    assert "n=0" in state("click-unticks")
    assert "click the red drawer -> 1" in out and "n=0" in state("click-red")
    assert "click past the last -> 0" in out
    assert "enter -> 1" in out and "confirm=1" in state("enter-asks")
    assert "key while asking -> 1" in out and "move while asking -> 0" in out
    assert "esc while asking -> 1" in out and "confirm=0" in state("esc-cancels")
    assert "click start -> 1" in out and "confirm=1" in state("start-asks")
    assert "click cancel -> 1" in out and "confirm=0" in state("cancel-click")
    assert "click ok -> 1" in out and "confirm=0" in state("ok-click")
    assert out.count("lc-pull|img-a|1,3") == 2, "the red button and Enter in the window each send the order once, with the image and the ports"
    assert "enter to erase -> 1" in out and "confirm=0" in state("enter-erases")
    assert "enter not ready -> 1" in out and "confirm=0" in state("not-ready") and "err=[סמנו לפחות מגירה אחת לשחזור]" in state("not-ready")
    assert "click start not ready -> 1" in out and "confirm=0" in state("not-ready-click")
    assert "confirm=0" in state("erase-nothing") and "err=[סמנו" in state("erase-nothing"), "nothing ticked: nothing is sent"
    assert "esc in a folder -> 0" in out and "esc in a menu -> 0" in out
    assert "esc -> 1" in out and "n=0" in state("esc-back") and "focus=0" in state("esc-back")
    assert out.count("lc-back") == 2 and "click back -> 1" in out
    assert "other char -> 0" in out and "another confirm -> 0" in out


@GUI_BUILD
def test_the_smart_table_opens_on_the_first_drawer_that_is_not_green_and_walks_the_drawers_that_have_one(driver):
    out = run_driver(driver, "smt")
    assert "head of nothing=0 head of empty=0 head of sdc=1" in out, "an empty name is no drawer's table"
    assert "keys closed=[]" in out
    assert "S -> 1" in out and "S-opens-the-first-that-is-not-green open=1 dev=sdc top=0" in out, "red sdc before orange sdd, green sda last"
    assert "keys many=[Tab  מגירה הבאה    ↑ ↓  גלילה    Esc  סגירה]" in out
    assert "tab -> 1" in out and "tab open=1 dev=sdd top=0" in out, "sde has no table: it is skipped"
    assert "tab-wraps open=1 dev=sda top=0" in out and "backtab-wraps open=1 dev=sdd top=0" in out and "backtab open=1 dev=sdc top=0" in out
    assert "tab-with-one open=1 dev=sdc top=0" in out and "keys one=[↑ ↓  גלילה    Esc  סגירה]" in out
    assert "all-green open=1 dev=sda top=0" in out and "S all green -> 1" in out, "all green: the first one with a table"
    assert "S no tables -> 0" in out and "no-tables open=0 dev= top=0" in out


@GUI_BUILD
def test_the_smart_table_scrolls_by_keys_and_wheel_closes_on_the_scrim_and_when_its_disk_goes(driver):
    out = run_driver(driver, "smt")
    assert "up-at-the-top open=1 dev=sdc top=0" in out, "never above the first row"
    assert "up open=1 dev=sdc top=3" in out and "down-twice open=1 dev=sdc top=5" in out
    assert "wheel-up open=1 dev=sdc top=2" in out, "the wheel up is three rows up"
    assert "wheel-down-twice open=1 dev=sdc top=8" in out and "wheel-up-past-the-top open=1 dev=sdc top=0" in out
    assert "move -> 0" in out, "a mouse move is nobody's"
    assert "click the panel -> 1" in out and "panel-stays open=1 dev=sdc top=0" in out
    assert "click the scrim -> 1" in out and "scrim-closes open=0 dev=sdc top=0" in out
    assert "capital-S open=1 dev=sdc top=0" in out
    assert "esc -> 1" in out and "esc open=0 dev=sdc top=0" in out
    assert "click bay 3 -> 1" in out and "bay-3 open=1 dev=sdd top=0" in out
    assert "click past the disks -> 0" in out and "bay-5 open=0 dev=sdd top=0" in out
    assert "click past the drawers -> 0" in out and "other char closed -> 0" in out
    assert "disk gone -> 0" in out and "gone open=0 dev=sdc top=0" in out
    assert "no head -> 0" in out and "no-head open=0 dev=sdb top=0" in out
    assert "other screen -> 0" in out and "other-screen open=0 dev=sdc top=0" in out


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5266"))


@GUI_BUILD
def test_the_numbers_of_the_table_have_thousands_separators_and_a_missing_one_is_a_dash(binary, tmp_path):
    rows = [(9, "", 1234567, 1234, "שעות עבודה"), (12, "", 999, 5, "מחזורי הפעלה"), (5, "c", 1000, 2, "סקטורים שהועברו"),
            (170, "", 0, "", "מקום רזרבי פנוי"), (171, "", "", "", "כשלונות כתיבה (SSD)"),
            (250, "", 39765357082, "", "ניסיונות קריאה חוזרים")]
    w = render(binary, tmp_path, HEAD + DISKS + table(rows=rows))["standby-smart-light"]
    for text in ("1,234,567", "+1,234", "999", "+5", "1,000", "+2", "0", "39,765,357,082"):
        assert text in w, (text, w)
    assert "—" in w, "a raw value the agent did not write is a dash, never 0"
    assert not [line for line in w if line.startswith(("1234", "+1234", "3976"))], "no number without its separators"


@GUI_BUILD
def test_a_critical_row_that_did_not_rise_is_not_a_rise_and_the_banner_names_at_most_three(binary, tmp_path):
    flat = [(187, "c", 0, 0, "שגיאות שלא תוקנו"), (5, "", 12, 0, "סקטורים שהועברו")]
    w = render(binary, tmp_path, HEAD + DISKS + table(rows=flat))["standby-smart-light"]
    assert "הושווה לסבב הקודם" in w and "אף מאפיין קריטי לא עלה מאז." in w
    assert "עלה מאז הסבב הקודם — להחליף את הדיסק" not in w, "a critical attribute that stayed where it was did not rise"
    many = [(5, "c", 12, 3, "סקטורים שהועברו"), (197, "c", 7, 7, ""), (198, "c", "", 4, "שם ג"), (187, "c", 9, 1, "רביעי"),
            (9, "", 9487, 31, "שעות עבודה")]
    w = render(binary, tmp_path, HEAD + DISKS + table(rows=many))["standby-smart-light"]
    assert "עלה מאז הסבב הקודם — להחליף את הדיסק" in w
    detail = next(line for line in w if line.startswith("סקטורים שהועברו: "))
    assert detail == "סקטורים שהועברו: מ-9 ל-12 · 197: מ-0 ל-7 · שם ג: עלה ב-4 · ועוד 1", detail


@GUI_BUILD
def test_without_a_table_in_the_state_the_sample_drawer_is_shown(binary, tmp_path):
    """`--png` with disks and no `csmart=`: the mockup's MZ7LN256 (21 attributes) for disk 2, opened first."""
    cards = render(binary, tmp_path, HEAD + DISKS)
    w = cards["standby-smart-light"]
    assert "מאפייני SMART · מגירה 2" in w and "SAMSUNG MZ7LN256HAJQ" in w
    assert "1,077" in w and "15,728,639" in w, "the sample's own numbers, with their separators"


@GUI_BUILD
def test_the_dot_of_an_orange_tag_is_the_tags_own_colour_not_the_blue_of_the_critical_one(binary, tmp_path):
    render(binary, tmp_path, state())
    both = _png_rgb(tmp_path / "p-standby-smart-light.png")           # row 5: critical and orange
    render(binary, tmp_path, state(patch={5: "c"}))
    critical_only = _png_rgb(tmp_path / "p-standby-smart-light.png")  # row 5: critical, not orange
    blue = _token("--clr-action-fg")
    extra = count(both, (0, 48, 600, 732), blue) - count(critical_only, (0, 48, 600, 732), blue)
    assert extra < 12, f"the orange tag added {extra} pixels of the critical tag's blue"


def _cards(binary: Path, tmp_path: Path, text: str, size: str = "1920x1080") -> dict[str, list[str]]:
    """Every text the GUI drew, by card (`IMAGESRV_GUI_TEXTLOG`), the bidi marks taken out."""
    sf = tmp_path / "card.txt"
    sf.write_text(with_rules(text), encoding="utf-8", newline="\n")
    ahead = time.time() + 3600
    os.utime(sf, (ahead, ahead))
    log = tmp_path / "card.log"
    log.write_text("")
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"), IMAGESRV_GUI_TEXTLOG=posix(log))
    run = subprocess.run([str(binary), "--png", posix(tmp_path / "c"), "--size", size, "--mac", "3C:52:82:A1:00:21",
                          "--ip", "10.10.10.31", "--state", posix(sf)],
                         capture_output=True, text=True, timeout=300, env=env, stdin=subprocess.DEVNULL, check=False)
    assert run.returncode == 0, run.stderr
    cards: dict[str, list[str]] = {}
    cur = None
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("@@ "):
            cur = cards.setdefault(line[3:], [])
        elif cur is not None:
            cur.append(line.translate(BIDI))
    return cards


BIDI = dict.fromkeys([0x200E, 0x200F, *range(0x2066, 0x206A)])   # the marks the GUI puts round a name

IMPACTS = ["הכתיבה לדיסק הזה נעצרת מיד. מה שכבר נכתב — נזרק.",
           "טבלת המחיצות שלו נמחקת והוא יוצג ריק, בלי מערכת. אי אפשר לבטל את זה.",
           "שאר המגירות ממשיכות באותו זרם, בלי עצירה.",
           "בסבב הבא הדיסק ייבחר ככתיבה רגילה (ירוק) — זה לא נחשב כשל."]


def _window(card: list[str], title: str) -> tuple[list[str], list[str]]:
    """(title and where it is, the picker rows): the head is drawn before the four consequences, the rows after them."""
    at = card.index(title)
    last = card.index(IMPACTS[3], at)
    return card[at:card.index(IMPACTS[0], at)], card[last + 1:card.index("המשך לכתוב", last)]


@GUI_BUILD
def test_the_cancel_window_says_which_disk_where_and_how_far_and_lists_every_writer_once(binary, tmp_path):
    cloner = "cloner=office365\n" + CDISKS + _drawer(1, "sda", "writing", .5) + _drawer(2, "sdb", "writing", .25) + "message=x|y\n"
    cl = _cards(binary, tmp_path, cloner)["cloner-cancel-light"]
    head, rows = _window(cl, "לבטל את הכתיבה לדיסק 2?")
    assert head == ["לבטל את הכתיבה לדיסק 2?", "מגירה 2 · WDC WD5000AAKX · 500 GB · עכשיו ב-25%"]
    assert rows == [], "the cloner's own screen has no picker: no rows between the consequences and the buttons"
    at = cl.index(IMPACTS[0])
    assert cl[at:at + 4] == IMPACTS, "the four consequences, red then green, in this order"
    assert "בטל את דיסק 2" in cl and "הגל ממשיך. רק הדיסק הזה יוצא." in cl
    room = _cards(binary, tmp_path, BUILD.format(s1="writing", s2="writing", c1="|0"))["room-cancel-light"]
    head, rows = _window(room, "לבטל את הכתיבה לדיסק 1?")
    assert head == ["לבטל את הכתיבה לדיסק 1?", "מחשב שיכפול 1 · מגירה 1 · Samsung SSD 870 EVO · 466 GB · עכשיו ב-37%"]
    assert rows == ["מחשב שיכפול 1 · מגירה 1 · דיסק 1", "37%", "מחשב שיכפול 1 · מגירה 2 · דיסק 2", "41%"], "X: the two writers, once each"
    assert "בטל את דיסק 1" in room


@GUI_BUILD
def test_only_the_rows_that_fit_are_drawn_and_a_disk_with_no_drawer_is_named_by_its_connection(binary, tmp_path):
    w = render(binary, tmp_path, state())["standby-smart-light"]
    assert "מדד שחיקה" in w and "מוצגות 16 מתוך 21" in w, "the sixteenth row is the last on show"
    assert "סה״כ נכתב" not in w, "the seventeenth row is below the foot: it is not drawn"
    nvme = HEAD + "cdisk=0|nvme0n1|Samsung 980|500107862016|passed||||||NVMe 03:00.0\n" + table(dev="nvme0n1", rows=ROWS[:3])
    title = next(line for line in render(binary, tmp_path, nvme)["standby-smart-light"] if line.startswith("מאפייני SMART"))
    assert title.startswith("מאפייני SMART · ") and "מגירה" not in title, title
