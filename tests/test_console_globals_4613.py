"""#4613: three legal JavaScript forms the console-globals parser used to miss or to misread.

The duplicate check is only worth something if it reads the names the code declares. Each case below is a form the
console's files do not use today (they end every statement with `;` and keep declarator lists on one line), which is why
nobody noticed: a name missed is a duplicate that is not reported, a name invented is a duplicate that is not there.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("console_globals_under_test_4613", REPO / "tools" / "console_globals.py")
cg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cg)


def _names(src):
    return [(kind, name) for kind, name, _off in cg.top_level_decls(src)]


def test_a_declarator_list_split_over_lines_after_the_comma_declares_every_name():
    assert _names("const a = 1,\n    b = 2,\n    c = 3;\nconst after = 4;\n") == [
        ("const", "a"), ("const", "b"), ("const", "c"), ("const", "after")]


def test_a_declaration_after_a_statement_without_a_semicolon_is_declared_too():
    assert _names("var one = 1\nvar two = 2\n") == [("var", "one"), ("var", "two")]
    assert _names("const x = compute()\nfunction later() {}\nclass K {}\n") == [
        ("const", "x"), ("function", "later"), ("class", "K")]


def test_an_assignment_that_goes_on_the_next_line_does_not_make_a_declaration_of_what_it_holds():
    assert _names("x =\n  function inner() {};\nconst y = 1;\n") == [("const", "y")]


def test_a_destructuring_declares_the_bound_names_and_not_the_object_on_its_right():
    assert _names("let first = 1, {a, b: c} = obj, [p, q] = pair;\n") == [
        ("let", "first"), ("let", "a"), ("let", "c"), ("let", "p"), ("let", "q")]
    assert _names("const x = 1, {a, inner: {deep}} = source, rest = 2;\n") == [
        ("const", "x"), ("const", "a"), ("const", "deep"), ("const", "rest")]


def test_the_right_side_of_a_destructuring_is_not_reported_as_a_duplicate_of_a_real_declaration():
    files = {"a.js": "let first = 1, {a, b: c} = obj;\n", "b.js": "const obj = 1;\nfunction pair() {}\n"}
    assert cg.find_duplicates(files) == {}
    assert cg.find_duplicates({"a.js": "let f = 1, {a} = x;\n", "b.js": "var a = 1\nvar z = 2\n"}).keys() == {"a"}
