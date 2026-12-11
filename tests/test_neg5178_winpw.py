"""#5178: negative control for native-gui/src/winpw.c -- the Windows password reset's reading of `chntpw -l`, and the steps around it.

winpw.c is the part of the reset tool with no drawing, so it is compiled alone (with a stub for the one function it calls in
another file, tool_output_set) and driven through the real App structure: the table text goes in as the tool's output lines,
and what comes out is the user list the second step shows, the step the screen is on, and what is said when nothing could be read.
The expected values come from the format the file's comments describe (`| 03e9 | student | ADMIN | dis/lock |`) and from the
rules it states: a row needs a 4-digit hex RID and a name; a name that cannot travel as DEV:USER is not selectable; "could not
read" is never "no users" (principle 5).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
CC = shutil.which("cc") or shutil.which("gcc")
PKG = shutil.which("pkg-config")
native = requires_native(("cc", CC), ("pkg-config", PKG), why="winpw.c is compiled on its own with a stub for tool_output_set (cairo headers only)")

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ui.h"
#include "tools.h"

static char said[TOOL_OUT_MAX + 512]; static int said_n;
void tool_output_set(App *a, const char *text) { (void)a; snprintf(said, sizeof said, "%s", text); said_n++; }

/* stdin, one command per line:
 *   L<text>          add a line to the tool's output           S key=value   set a field
 *   PARSE            winpw_parse and list the users            ENDED         winpw_listed and the state after it
 *   PRE              winpw_preselect                           PICK          tool_pick_parts
 *   RESET            winpw_reset                               ISW <args>    tool_is_winuser on those args
 *   DIRTY            fill the user list with 0xAA first */
static void state(App *a) {
    printf("listing=%d step=%d view=%d err=[%s] rc=%d sel=%d users=%d usersel=%d psel=%d said=%d\n", a->winpw_listing, a->winpw_step, (int)a->tools_view,
           a->tool_error, a->tool_rc, a->tool_sel, a->nwinpw_users, a->winpw_user_sel, a->tool_part_sel, said_n);
}
int main(void) {
    App *a = calloc(1, sizeof *a);
    char line[1024];
    int off = 0;
    a->tool_sel = -1; a->tool_part_sel = -1; a->winpw_user_sel = 7; a->nwinpw_users = 99;
    while (fgets(line, sizeof line, stdin)) {
        char *nl = strchr(line, '\n'); if (nl) *nl = 0;
        if (line[0] == 'L') {
            int len = (int)strlen(line + 1);
            memcpy(a->tool_out + off, line + 1, len + 1);
            a->tool_line_off[a->tool_nlines++] = off; off += len + 1;
        } else if (!strncmp(line, "S ", 2)) {
            char *k = line + 2, *v = strchr(k, '='); *v++ = 0;
            int n = atoi(v);
            if (!strcmp(k, "ntools")) a->ntools = n;
            else if (!strcmp(k, "tool_sel")) a->tool_sel = n;
            else if (!strcmp(k, "winpw_blank")) a->winpw_blank = n;
            else if (!strcmp(k, "tool_rc")) a->tool_rc = n;
            else if (!strcmp(k, "winpw_step")) a->winpw_step = n;
            else if (!strcmp(k, "winpw_listing")) a->winpw_listing = n;
            else if (!strcmp(k, "tools_view")) a->tools_view = (ToolsView)n;
            else if (!strcmp(k, "tool_part_sel")) a->tool_part_sel = n;
            else if (!strcmp(k, "nwin_parts")) a->nwin_parts = n;
            else if (!strcmp(k, "win_parts_ok")) a->win_parts_ok = n;
            else if (!strcmp(k, "ntool_parts")) a->ntool_parts = n;
            else if (!strcmp(k, "tool_parts_ok")) a->tool_parts_ok = n;
            else if (!strcmp(k, "tool_error")) snprintf(a->tool_error, sizeof a->tool_error, "%s", v);
            else if (!strncmp(k, "args", 4)) snprintf(a->tools[atoi(k + 4)].args, sizeof a->tools[0].args, "%s", v);
        } else if (!strcmp(line, "DIRTY")) {
            memset(a->winpw_users, 0xAA, sizeof a->winpw_users);
        } else if (!strcmp(line, "PARSE")) {
            int n = winpw_parse(a);
            printf("n=%d sel=%d\n", n, a->winpw_user_sel);
            for (int i = 0; i < a->nwinpw_users; i++)
                printf("user %s|%s|%s|%d|%d\n", a->winpw_users[i].rid, a->winpw_users[i].name, a->winpw_users[i].state, a->winpw_users[i].admin, a->winpw_users[i].ok);
        } else if (!strcmp(line, "ENDED")) {
            winpw_listed(a); state(a);
            printf("said=[%s]\n", said);
        } else if (!strcmp(line, "PRE")) {
            winpw_preselect(a); state(a);
        } else if (!strcmp(line, "PICK")) {
            int n = -1, ok = -1; const ToolPart *p = tool_pick_parts(a, &n, &ok);
            printf("pick n=%d ok=%d %s\n", n, ok, p == a->win_parts ? "win" : p == a->tool_parts ? "tool" : "other");
        } else if (!strcmp(line, "RESET")) {
            winpw_reset(a); state(a);
        } else if (!strncmp(line, "ISW ", 4)) {
            snprintf(a->tools[0].args, sizeof a->tools[0].args, "%s", line + 4);
            printf("isw %d\n", tool_is_winuser(&a->tools[0]));
        }
    }
    free(a);
    return 0;
}
"""


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    work = tmp_path_factory.mktemp("winpw")
    (work / "t.c").write_text(DRIVER, encoding="utf-8", newline="\n")
    cflags = subprocess.run([PKG, "--cflags", "cairo", "pango"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.split()
    args = [CC, "-std=c11", "-D_GNU_SOURCE", "-Wall", "-I", str(SRC), *cflags, "-o", str(work / "t"), str(work / "t.c"), str(SRC / "winpw.c")]
    # the table is cut into a fixed line buffer and a fixed array of fields: an overrun is what the sanitizer is for, where the
    # compiler has one (a build without it still runs every behavioural check below)
    probe = subprocess.run([CC, "-fsanitize=address,undefined", "-x", "c", "-", "-o", str(work / "probe")], input="int main(void){return 0;}",
                           capture_output=True, text=True)
    if probe.returncode == 0 and subprocess.run([str(work / "probe")], capture_output=True, stdin=subprocess.DEVNULL).returncode == 0:
        args[1:1] = ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-g"]
    built = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr[-2000:]
    return work / "t"


def drive(exe, *commands):
    p = subprocess.run([str(exe)], input="\n".join(commands) + "\n", capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    return p.stdout.splitlines()


def users(exe, *lines):
    out = drive(exe, *("L" + x for x in lines), "PARSE")
    return out[0], [x[len("user "):] for x in out[1:]]


HEAD = "| RID -|---- Username ----|  Admin? |- Lock? --|"


@native
def test_a_table_row_becomes_a_user_with_the_state_the_tool_printed(exe):
    head, rows = users(exe, "chntpw version 1.00", HEAD,
                       "| 01f4 | Administrator          | ADMIN   | dis/lock |",
                       "| 03e9 | student                |         | *BLANK*  |",
                       "| 03ea | teacher                |         |          |",
                       "| 03eb | boss                   | ADMIN   | *BLANK*  |",
                       "| 03ec | plain                  | ADMIN   |          |",
                       "")
    assert head == "n=5 sel=-1"
    assert rows == ["01f4|Administrator|מנהל · חשבון מושבת או נעול|1|1",
                    "03e9|student|בלי סיסמה|0|1",
                    "03ea|teacher|יש סיסמה|0|1",
                    "03eb|boss|מנהל · בלי סיסמה|1|1",
                    "03ec|plain|מנהל · יש סיסמה|1|1"]


@native
def test_lines_that_are_not_user_rows_are_skipped_not_guessed_at(exe):
    head, rows = users(exe, HEAD, "Something else | 03e9 | student | | |", "|", "||||",
                       "| 3e9 | short | | |", "| 03e90 | long | | |", "| 03eg | nothex | | |", "| 03e9 | | | |",
                       "| 03e9 | threefields | ADMIN", "| ABCD | upper | | |", "| 00aF | mixed | | |")
    assert rows == ["ABCD|upper|יש סיסמה|0|1", "00aF|mixed|יש סיסמה|0|1"]
    assert head == "n=2 sel=-1"


@native
def test_a_row_may_lack_its_closing_bar_but_not_two_more_columns(exe):
    _, rows = users(exe, "| 03e9 | student | ADMIN | dis/lock", "| 03ea | x | ADMIN", "| 03eb | y")
    assert rows == ["03e9|student|מנהל · חשבון מושבת או נעול|1|1"]


@native
def test_only_a_name_that_can_travel_as_dev_user_is_selectable(exe):
    _, rows = users(exe, "| 0001 | a.b_c-d@e | | |", "| 0002 | Admin 2 | | |", "| 0003 | a:b | | |", "| 0004 | a/b | | |",
                    "| 0005 | שלום | | |", "| 0006 | ZZ09 | | |", "| 0007 | xé | | |")
    assert [r.split("|")[1] + ":" + r.split("|")[4] for r in rows] == ["a.b_c-d@e:1", "Admin 2:0", "a:b:0", "a/b:0", "שלום:0", "ZZ09:1", "xé:0"]


@native
def test_at_most_24_users_are_read_and_each_parse_starts_from_none(exe):
    rows = [f"L| {i:04x} | user{i} | | |" for i in range(30)]
    out = drive(exe, *rows, "PARSE", "PARSE")
    assert out[0] == "n=24 sel=-1"
    assert out[1] == "user 0000|user0|יש סיסמה|0|1" and out[24] == "user 0017|user23|יש סיסמה|0|1"
    assert out[25] == "n=24 sel=-1", "a second parse replaces the list, it does not append"
    assert drive(exe, "PARSE") == ["n=0 sel=-1"], "no output at all: nothing read"


@native
def test_a_long_name_is_cut_to_what_fits_and_the_cut_name_is_what_is_checked(exe):
    _, rows = users(exe, "| 0001 | " + "a" * 80 + " | | |")
    name = rows[0].split("|")[1]
    assert name == "a" * 63 and rows[0].endswith("|0|1")


@native
def test_listed_with_users_moves_to_step_two_and_the_confirm_screen(exe):
    out = drive(exe, "S ntools=3", "S winpw_blank=2", "S winpw_listing=1", "S tool_rc=0", "S tool_error=old", "S tool_sel=0",
                "L| 03e9 | student | | |", "ENDED")
    assert out[0] == "listing=0 step=1 view=2 err=[] rc=0 sel=2 users=1 usersel=-1 psel=-1 said=0"


@native
def test_listed_with_rc_zero_and_no_user_is_could_not_read_never_no_users(exe):
    out = drive(exe, "S ntools=3", "S winpw_blank=1", "S winpw_listing=1", "S tool_rc=0", "S winpw_step=1",
                "Lsome", "Ltext", "ENDED")
    assert out[0] == "listing=0 step=0 view=0 err=[] rc=2 sel=1 users=0 usersel=-1 psel=-1 said=1"
    assert chr(10).join(out[1:]) == "said=[some\ntext\nלא נקרא אף משתמש מהטבלה של הכלי, ולכן לא נעשה דבר. אפשר לנסות מחיצה אחרת.]"


@native
def test_listed_after_another_exit_code_keeps_what_the_tool_said(exe):
    out = drive(exe, "S ntools=3", "S winpw_blank=0", "S winpw_listing=1", "S tool_rc=5", "S winpw_step=1", "L| 03e9 | student | | |", "ENDED")
    assert out[0] == "listing=0 step=0 view=0 err=[] rc=5 sel=0 users=99 usersel=7 psel=-1 said=0"


@native
def test_listed_with_a_blank_tool_that_is_not_there_only_ends_the_listing(exe):
    for blank in (-1, 3, 9):
        out = drive(exe, "S ntools=3", f"S winpw_blank={blank}", "S winpw_listing=1", "S tool_rc=0", "S winpw_step=1", "S tool_sel=2", "ENDED")
        assert out[0] == "listing=0 step=1 view=0 err=[] rc=0 sel=2 users=99 usersel=7 psel=-1 said=0", blank
    last = drive(exe, "S ntools=3", "S winpw_blank=2", "S tool_rc=0", "S tool_sel=0", "L| 03e9 | s | | |", "ENDED")
    assert " sel=2 " in last[0], "the last tool index is a valid one"


@native
def test_exactly_one_windows_found_is_chosen_only_on_step_one_with_nothing_chosen(exe):
    base = ["S ntools=2", "S tool_sel=1", "S args1=winuser:x", "S nwin_parts=1", "S win_parts_ok=1", "S winpw_step=0"]
    assert drive(exe, *base, "PRE")[0].endswith("psel=0 said=0")
    for change in ("S winpw_step=1", "S win_parts_ok=0", "S nwin_parts=2", "S nwin_parts=0", "S tool_part_sel=0", "S tool_part_sel=3", "S tool_sel=-1",
                   "S tool_sel=2", "S args1=other:x"):
        out = drive(exe, *base, change, "PRE")[0]
        want = "psel=-1" if change not in ("S tool_part_sel=0", "S tool_part_sel=3") else "psel=" + change[-1]
        assert want + " " in out, change


@native
def test_the_partitions_offered_are_the_windows_ones_only_for_the_reset_tool(exe):
    reset = ["S ntools=2", "S tool_sel=0", "S args0=winuser:x", "S nwin_parts=3", "S win_parts_ok=1", "S ntool_parts=5", "S tool_parts_ok=0"]
    assert drive(exe, *reset, "PICK") == ["pick n=3 ok=1 win"]
    other = ["S ntools=2", "S tool_sel=0", "S args0=fsck:x", "S nwin_parts=3", "S win_parts_ok=1", "S ntool_parts=5", "S tool_parts_ok=0"]
    assert drive(exe, *other, "PICK") == ["pick n=5 ok=0 tool"]
    assert drive(exe, "S ntools=1", "S tool_sel=-1", "S ntool_parts=2", "S tool_parts_ok=1", "S nwin_parts=7", "PICK") == ["pick n=2 ok=1 tool"]
    assert drive(exe, "S ntools=1", "S tool_sel=1", "S ntool_parts=2", "S tool_parts_ok=1", "S nwin_parts=7", "PICK") == ["pick n=2 ok=1 tool"]


@native
def test_reset_goes_back_to_step_one_with_no_users(exe):
    out = drive(exe, "S winpw_step=1", "S winpw_listing=1", "RESET")
    assert out == ["listing=0 step=0 view=0 err=[] rc=0 sel=-1 users=0 usersel=-1 psel=-1 said=0"]


@native
def test_the_reset_tool_is_recognised_by_its_winuser_prefix_alone(exe):
    out = drive(exe, "ISW winuser:", "ISW winuser:abc", "ISW winuse:abc", "ISW xwinuser:abc", "ISW ", "ISW WINUSER:a")
    assert out == ["isw 1", "isw 1", "isw 0", "isw 0", "isw 0", "isw 0"]
    assert drive(exe, "ISW winuserX", "ISW winuser", "ISW winuse:") == ["isw 0", "isw 0", "isw 0"], "all eight characters, the colon included"

@native
def test_names_of_one_character_and_every_allowed_class_edge_are_kept_and_selectable(exe):
    _, rows = users(exe, "| 0001 | x | | |", "| 0002 | 09azAZ_.@- | | |", "| 0003 | `{[@ | | |", "| 0004 | a{ | | |", "| 0005 | a[ | | |", "| 0006 | a: | | |")
    assert [r.split("|")[1] + ":" + r.split("|")[4] for r in rows] == ["x:1", "09azAZ_.@-:1", "`{[@:0", "a{:0", "a[:0", "a::0"]


@native
def test_a_row_without_spaces_around_its_bars_is_read_the_same(exe):
    _, rows = users(exe, "|03e9|student|ADMIN|dis/lock|", "|03ea|a|||")
    assert rows == ["03e9|student|מנהל · חשבון מושבת או נעול|1|1", "03ea|a|יש סיסמה|0|1"]


@native
def test_only_the_fifth_column_is_the_lock_state_and_columns_after_it_are_ignored(exe):
    _, rows = users(exe, "| 03e9 | student | | yes | dis/lock | *BLANK* |")
    assert rows == ["03e9|student|יש סיסמה|0|1"]


@native
def test_a_line_is_cut_at_299_characters_before_it_is_read(exe):
    head = "| 03e9 | name | ADMIN |"
    kept = head + " " * (299 - len(head) - len("dis/lock")) + "dis/lock"
    assert len(kept) == 299
    _, rows = users(exe, kept)
    assert rows == ["03e9|name|מנהל · חשבון מושבת או נעול|1|1"], "the 299th character is still read"
    longer = head + " " * (300 - len(head) - len("dis/lock")) + "dis/lock"
    assert len(longer) == 300
    _, rows = users(exe, longer)
    assert rows == ["03e9|name|מנהל · יש סיסמה|1|1"], "the 300th is not: 'dis/loc' is not the word"
    _, rows = users(exe, head + " " * 600 + "| dis/lock |")
    assert rows == ["03e9|name|מנהל · יש סיסמה|1|1"] or rows == [], "a line far past the buffer is cut, not overrun"


@native
def test_a_name_of_63_characters_or_more_ends_where_the_buffer_does_and_nothing_old_shows_through(exe):
    out = drive(exe, "DIRTY", "L| 03e9 | " + "n" * 70 + " | ADMIN | |", "PARSE")
    name = out[1].split("|")[1]
    assert name == "n" * 63, name
    out = drive(exe, "DIRTY", "L| 03e9 | ok | | |", "PARSE")
    assert out[1] == "user 03e9|ok|יש סיסמה|0|1"


@native
def test_the_chosen_tool_must_be_one_of_the_listed_tools_and_the_first_one_counts(exe):
    stale = ["S ntools=2", "S args2=winuser:x", "S nwin_parts=1", "S win_parts_ok=1", "S ntool_parts=1", "S tool_parts_ok=1"]
    assert drive(exe, *stale, "S tool_sel=2", "PICK") == ["pick n=1 ok=1 tool"], "index 2 is past the list, whatever is stored there"
    assert drive(exe, *stale, "S tool_sel=2", "PRE")[0].endswith("psel=-1 said=0")
    first = ["S ntools=2", "S args0=winuser:x", "S nwin_parts=1", "S win_parts_ok=1", "S tool_sel=0", "S winpw_step=0"]
    assert drive(exe, *first, "PRE")[0].endswith("psel=0 said=0"), "the first tool of the list is a tool"
    assert drive(exe, *first, "S tool_sel=-1", "PRE")[0].endswith("psel=-1 said=0")
