"""#5178: negative control for native-gui/src/disk_rule.c and native-gui/src/he_time.c.

Both files are pure C (no cairo), so each is compiled on its own with a three-line driver and asked for values:
which verdict a delivered record becomes (and that junk becomes "no verdict", never a guess), the colour words by index,
and the Hebrew singular and plural of seconds, minutes and hours at every boundary.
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

native = requires_native(("cc", CC), why="disk_rule.c and he_time.c are compiled on their own, without cairo")

RULE_DRIVER = r"""
#include <stdio.h>
#include <string.h>
#include "disk_rule.h"
/* one record per stdin line: color TAB source TAB target TAB reason TAB he; "\N" is a NULL pointer */
static char *field(char **p) {
    char *s = *p, *t = strchr(s, '\t');
    if (t) { *t = 0; *p = t + 1; } else *p += strlen(s);
    return strcmp(s, "\\N") ? s : NULL;
}
int main(int argc, char **argv) {
    char line[1024];
    if (argc > 1) {
        DiskRule n = disk_rule_none();
        printf("none %d %d %d %d [%s] [%s]\n", n.set, n.color, n.source, n.target, n.reason, n.he);
        for (int c = -2; c <= 6; c++) printf("color %d %s\n", c, disk_rule_color(c));
        return 0;
    }
    while (fgets(line, sizeof line, stdin)) {
        char *p = line, *nl = strchr(line, '\n'); if (nl) *nl = 0;
        char *c = field(&p), *s = field(&p), *t = field(&p), *r = field(&p), *h = field(&p);
        DiskRule d; memset(&d, 0x5a, sizeof d);          /* garbage first: a refusal must overwrite all of it */
        int rc = disk_rule_take(&d, c, s, t, r, h);
        printf("%d %d %d %d %d [%s] [%s]\n", rc, d.set, d.color, d.source, d.target, d.reason, d.he);
    }
    return 0;
}
"""

TIME_DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include "he_time.h"
int main(int c, char **v) {
    char b[64];
    for (int i = 2; i < c; i++) {
        long long n = atoll(v[i]);
        if (v[1][0] == 's') he_secs(n, b, sizeof b); else he_ago(n, b, sizeof b);
        puts(b);
    }
    return 0;
}
"""


def _build(tmp_path_factory, name, driver, source):
    work = tmp_path_factory.mktemp(name)
    (work / "t.c").write_text(driver, encoding="utf-8", newline="\n")
    exe = work / "t"
    built = subprocess.run([CC, "-Wall", "-Wextra", "-I", str(SRC), "-o", str(exe), str(work / "t.c"), str(SRC / source)],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    return exe


@pytest.fixture(scope="module")
def rule(tmp_path_factory):
    return _build(tmp_path_factory, "rule", RULE_DRIVER, "disk_rule.c")


@pytest.fixture(scope="module")
def hetime(tmp_path_factory):
    return _build(tmp_path_factory, "hetime", TIME_DRIVER, "he_time.c")


def _take(exe, *records):
    stdin = "".join("\t".join(r) + "\n" for r in records)
    out = subprocess.run([str(exe)], input=stdin, capture_output=True, text=True, encoding="utf-8").stdout
    return out.splitlines()


NONE = "0 0 0 1 1 [] []"


@native
def test_each_colour_word_becomes_its_own_index_with_its_two_permissions(rule):
    recs = [(w, "1", "0", "r", "h") for w in ("grey", "green", "orange", "yellow", "red")]
    assert _take(rule, *recs) == [f"1 1 {i} 1 0 [r] [h]" for i in range(5)]
    assert _take(rule, ("red", "0", "1", "", ""), ("green", "1", "1", "", ""), ("yellow", "0", "0", "", "")) == [
        "1 1 4 0 1 [] []", "1 1 1 1 1 [] []", "1 1 3 0 0 [] []"]


@native
def test_a_verdict_that_is_not_complete_is_no_verdict_and_nothing_of_the_old_value_is_kept(rule):
    bad = [("blue", "1", "1", "r", "h"), ("Red", "1", "1", "r", "h"), ("re", "1", "1", "r", "h"), ("", "1", "1", "r", "h"),
           ("red", "2", "1", "r", "h"), ("red", "", "1", "r", "h"), ("red", "01", "1", "r", "h"), ("red", "-1", "1", "r", "h"),
           ("red", "1", "2", "r", "h"), ("red", "1", "", "r", "h"), ("red", "1", "x", "r", "h"), ("red", "1", "10", "r", "h"),
           ("\\N", "1", "1", "r", "h"), ("red", "\\N", "1", "r", "h"), ("red", "1", "\\N", "r", "h")]
    out = _take(rule, *bad)
    assert [o for o in out] == ["0 0 0 1 1 [] []"] * len(bad)


@native
def test_a_missing_reason_or_sentence_is_empty_not_a_crash_and_long_ones_are_cut_to_their_buffers(rule):
    assert _take(rule, ("orange", "1", "1", "\\N", "\\N")) == ["1 1 2 1 1 [] []"]
    assert _take(rule, ("orange", "1", "1", "r", "\\N")) == ["1 1 2 1 1 [r] []"]
    assert _take(rule, ("orange", "1", "1", "\\N", "h")) == ["1 1 2 1 1 [] [h]"]
    assert _take(rule, ("red", "1", "0", "x" * 40, "y" * 300)) == [f"1 1 4 1 0 [{'x' * 23}] [{'y' * 199}]"]
    assert _take(rule, ("red", "1", "0", "x" * 23, "y" * 199)) == [f"1 1 4 1 0 [{'x' * 23}] [{'y' * 199}]"]
    assert _take(rule, ("red", "1", "0", "שלום", "אין כונן")) == ["1 1 4 1 0 [שלום] [אין כונן]"]


@native
def test_no_verdict_is_grey_allowed_both_ways_and_the_colour_words_are_by_index(rule):
    out = subprocess.run([str(rule), "x"], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL).stdout.splitlines()
    assert out[0] == "none 0 0 1 1 [] []"
    assert out[1:] == ["color -2 grey", "color -1 grey", "color 0 grey", "color 1 green", "color 2 orange", "color 3 yellow",
                       "color 4 red", "color 5 grey", "color 6 grey"]


@native
def test_hebrew_seconds_one_is_the_singular_word_everything_else_is_a_count(hetime):
    out = subprocess.run([str(hetime), "s", "0", "1", "2", "10", "59", "60", "61", "-1"], capture_output=True, text=True,
                         encoding="utf-8", stdin=subprocess.DEVNULL).stdout.splitlines()
    assert out == ["0 שניות", "שנייה", "2 שניות", "10 שניות", "59 שניות", "60 שניות", "61 שניות", "-1 שניות"]


@native
def test_how_long_ago_has_a_singular_for_one_second_minute_and_hour_and_changes_unit_at_the_exact_boundary(hetime):
    ages = [-5, 0, 1, 2, 59, 60, 119, 120, 121, 179, 180, 3599, 3600, 3601, 7199, 7200, 7201, 10798, 10799, 10800, 86400, 90000]
    out = subprocess.run([str(hetime), "a", *map(str, ages)], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL).stdout.splitlines()
    assert dict(zip(ages, out)) == {
        -5: "לפני 0 שניות", 0: "לפני 0 שניות", 1: "לפני שנייה", 2: "לפני 2 שניות", 59: "לפני 59 שניות",
        60: "לפני דקה", 119: "לפני דקה", 120: "לפני 2 דקות", 121: "לפני 2 דקות", 179: "לפני 2 דקות", 180: "לפני 3 דקות",
        3599: "לפני 59 דקות", 3600: "לפני שעה", 3601: "לפני שעה", 7199: "לפני שעה", 7200: "לפני 2 שעות", 7201: "לפני 2 שעות",
        10798: "לפני 2 שעות", 10799: "לפני 2 שעות", 10800: "לפני 3 שעות", 86400: "לפני 24 שעות", 90000: "לפני 25 שעות"}
