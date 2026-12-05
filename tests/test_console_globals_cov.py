"""כיסוי tools/console_globals.py (#2579): מפענח ה-JavaScript של הקונסולה, על מקורות שנכתבו כאן במפורש.

`test_console_globals_2579.py` בודק שקובצי הקונסולה האמיתיים אינם מצהירים פעמיים על שם. מה שהוא אינו מגיע אליו הוא
הצורות ש-JavaScript מרשה ושהקבצים של היום אינם משתמשים בהן: פירוק עם `{}` ו-`[]`, הצהרה שנמשכת לשורה הבאה, הצהרה בלי
נקודה-פסיק, ופונקציה שנכתבת בצד ימין של השמה. פרשנות שגויה כאן היא "אין כפילות" שקרי.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "console_globals.py"
_spec = importlib.util.spec_from_file_location("console_globals_cov_under_test", SCRIPT)
cg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cg)


def _names(src):
    return [(kind, name) for kind, name, _off in cg.top_level_decls(src)]


def test_destructuring_after_a_comma_declares_the_bound_names_and_not_the_keys():
    got = _names("let first = 1, {a, b: c} = obj, [p, q] = pair;\n")
    assert {("let", n) for n in ("first", "a", "c", "p", "q")} <= set(got)
    assert ("let", "b") not in got                                           # `b:` is the key, `c` is the bound name


def test_a_declaration_continues_onto_the_next_line_after_an_operator():
    assert _names("const a =\n   1,\n   b = 2;\nconst after = 3;\n") == [("const", "a"), ("const", "b"), ("const", "after")]   # #4613: `b = 2` after `1,` is declared too (Nadav approved 03/12)


def test_a_declaration_ends_at_a_line_break_that_is_not_a_continuation_even_with_trailing_blanks():
    src = "const t = 1   \n  ;\nconst u = 2;\n"
    assert _names(src) == [("const", "t"), ("const", "u")]


def test_a_function_on_the_right_of_an_assignment_is_not_a_top_level_declaration():
    assert _names("handler = function inner() { return 1; };\nfunction outer() {}\n") == [("function", "outer")]


def test_names_inside_a_function_body_or_a_string_or_a_comment_are_not_top_level():
    src = ("function f() { work(); const hidden = 1; }\n"
           "const s = 'const fake = 1;';\n"
           "// const commented = 1;\n"
           "/* let blockCommented = 2; */\n"
           "class K { method() { var alsoHidden; } }\n")
    assert _names(src) == [("function", "f"), ("const", "s"), ("class", "K")]


def test_find_duplicates_names_every_place_a_top_level_name_is_declared_again():
    files = {"a.js": "const shared = 1;\nfunction only() {}\n", "b.js": "\n\nfunction shared() {}\n"}
    dups = cg.find_duplicates(files)
    assert list(dups) == ["shared"]
    assert [(f, line, kind) for f, line, kind in dups["shared"]] == [("a.js", 1, "const"), ("b.js", 3, "function")]


def test_regions_are_cut_at_the_comment_headers_and_region_zero_is_what_precedes_them():
    src = "const early = 1;\n/* ---------- ראשון ---------- */\nfunction a() {}\n/* ---------- ---------- */\nfunction b() {}\n"
    titles = [t for t, _ in cg.regions(src)]
    assert titles == ["(לפני הכותרת הראשונה)", "ראשון", "(ללא שם)"]


def test_check_mode_on_the_real_console_prints_nothing_and_exits_zero_and_the_file_runs_as_a_script(monkeypatch, capsys):
    import runpy
    if not (REPO / "server" / "static" / "console.js").is_file():
        pytest.skip("no console sources in this tree")
    monkeypatch.setattr(sys, "argv", ["console_globals.py", "--check"])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 0 and capsys.readouterr().out == ""
