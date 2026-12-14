"""#5318 -- negative control for `server/core/cleanup.py`, `hostname_rule.py` and `logtext.py`: direct behavioural
tests for what the existing tests (which reach them through the archive, the staging and the clone wizard) do not pin.

* cleanup: a path that is not there is "gone" with 0 bytes and 0 files; the numbers are read before the delete; a file or a
  symlink counts as one file of its own size (the link, not its target); a tree that cannot be walked is "unknown",
  never 0; a delete that left something is `False` plus one warning that names what, where and why (at most three
  errors; "no error was reported" when there are none); a path that vanished meanwhile is not an error; the warning is one
  line.
* hostname_rule: the length cap is 15 exactly; a name cannot start or end with a hyphen; spaces and Hebrew are refused;
  the refusal says "empty" for nothing and names the name otherwise; an all-digit computer name is refused with its own
  sentence, a digit-plus-letter one is not.
* logtext: CR and LF both become a space, and nothing else changes.

Equivalent, and not tested: `hostname_rule.computer_name_refusal`: `name.isdigit()` -> `name.isnumeric()` -- a name that
got past the ASCII-only pattern has no character on which the two differ.
"""

from __future__ import annotations

import logging
import os
import re
import types

import pytest

from server.core import cleanup, hostname_rule
from server.core.logtext import one_line


def touch_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("touch cleanup:")]


def warnings(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING and r.name == "imagesrv.cleanup"]


def test_size_before_is_an_alias_of_the_private_reader():
    assert cleanup.size_before is cleanup._size_before


def test_the_numbers_of_a_missing_path_a_file_a_link_and_a_tree(tmp_path):
    assert cleanup.size_before(tmp_path / "nope") == (0, 0)
    one = tmp_path / "one"
    one.write_bytes(b"x" * 7)
    assert cleanup.size_before(one) == (7, 1)
    tree = tmp_path / "tree"
    (tree / "sub").mkdir(parents=True)
    (tree / "a").write_bytes(b"x" * 10)
    (tree / "sub" / "b").write_bytes(b"x" * 25)
    assert cleanup.size_before(tree) == (35, 2)
    if os.name == "posix":
        link = tmp_path / "link"
        link.symlink_to(one)
        size, files = cleanup.size_before(link)
        assert (size, files) == (os.lstat(link).st_size, 1) and size != 7


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_a_link_to_a_directory_and_a_dangling_link_are_one_file_each_never_walked(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    (real / "big").write_bytes(b"x" * 1000)
    to_dir = tmp_path / "to_dir"
    to_dir.symlink_to(real)
    dangling = tmp_path / "dangling"
    dangling.symlink_to(tmp_path / "missing")
    assert cleanup.size_before(to_dir) == (os.lstat(to_dir).st_size, 1)
    assert cleanup.size_before(dangling) == (os.lstat(dangling).st_size, 1)


def test_a_tree_that_cannot_be_walked_is_unknown_and_never_zero(tmp_path, monkeypatch):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "a").write_bytes(b"x")

    def broken(top, onerror=None):
        onerror(PermissionError("no"))
        return iter(())

    monkeypatch.setattr(cleanup.os, "walk", broken)
    assert cleanup.size_before(tree) == ("unknown", "unknown")


def test_a_file_that_cannot_be_read_makes_the_whole_answer_unknown(tmp_path, monkeypatch):
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "a").write_bytes(b"x")
    real = os.lstat

    def lstat(path, *a, **k):
        if os.fspath(path).endswith("/a"):
            raise OSError("gone")
        return real(path, *a, **k)

    monkeypatch.setattr(cleanup.os, "lstat", lstat)
    assert cleanup.size_before(tree) == ("unknown", "unknown")


def test_a_removed_tree_says_gone_and_writes_one_touch_line_with_what_it_measured(tmp_path, caplog):
    tree = tmp_path / "staging"
    tree.mkdir()
    (tree / "a").write_bytes(b"x" * 4)
    with caplog.at_level(logging.INFO):
        assert cleanup.remove_tree(tree, "import staging") is True
    assert not tree.exists() and warnings(caplog) == []
    (line,) = touch_lines(caplog)
    assert "bytes=4 files=1 removed=true what=import staging" in line and re.search(r"ms=\d+ ", line)


def test_a_path_that_is_already_gone_is_gone_with_zero_bytes(tmp_path, caplog):
    with caplog.at_level(logging.INFO):
        assert cleanup.remove_tree(tmp_path / "nope", "x") is True
    (line,) = touch_lines(caplog)
    assert "bytes=0 files=0 removed=true" in line


def _stay(monkeypatch, errors=()):
    """An `rmtree` that deletes nothing and reports `errors` through `onexc`, as a tree that cannot be removed."""
    def rmtree(path, onexc=None):
        for exc in errors:
            onexc(os.remove, f"{path}/x", exc)

    monkeypatch.setattr(cleanup, "shutil", types.SimpleNamespace(rmtree=rmtree))


def test_what_stays_behind_is_false_with_one_warning_naming_what_where_and_why(tmp_path, caplog, monkeypatch):
    tree = tmp_path / "stuck"
    tree.mkdir()
    _stay(monkeypatch, [PermissionError("denied 1"), OSError("busy 2")])
    with caplog.at_level(logging.INFO):
        assert cleanup.remove_tree(tree, "vm disk") is False
    (warning,) = warnings(caplog)
    assert warning.startswith("vm disk left behind at ") and str(tree) in warning
    assert f"{tree}/x: denied 1; " in warning and f"{tree}/x: busy 2" in warning
    assert "removed=false" in touch_lines(caplog)[0]


def test_at_most_three_errors_are_written_and_a_missing_file_is_not_an_error(tmp_path, caplog, monkeypatch):
    tree = tmp_path / "stuck"
    tree.mkdir()
    _stay(monkeypatch, [FileNotFoundError("vanished"), OSError("e1"), OSError("e2"), OSError("e3"), OSError("e4")])
    with caplog.at_level(logging.INFO):
        assert cleanup.remove_tree(tree, "x") is False
    (warning,) = warnings(caplog)
    assert "vanished" not in warning and "e1" in warning and "e3" in warning and "e4" not in warning


def test_a_delete_that_left_something_without_saying_why_says_so(tmp_path, caplog, monkeypatch):
    tree = tmp_path / "stuck"
    tree.mkdir()
    _stay(monkeypatch, [])
    with caplog.at_level(logging.INFO):
        assert cleanup.remove_tree(tree, "x") is False
    assert warnings(caplog)[0].endswith("no error was reported")


@pytest.mark.skipif(os.name == "nt", reason="a line break in a file name")
def test_a_warning_is_one_line_even_when_the_name_the_path_and_the_error_have_line_breaks(tmp_path, caplog, monkeypatch):
    tree = tmp_path / "stuck\npath"
    tree.mkdir()
    _stay(monkeypatch, [OSError("line one\nline two")])
    with caplog.at_level(logging.INFO):
        cleanup.remove_tree(tree, "what\r\nis this")
    (warning,) = warnings(caplog)
    assert "\n" not in warning and "\r" not in warning
    assert warning.startswith("what  is this left behind at ") and "stuck path" in warning and "line one line two" in warning


def test_the_size_is_read_before_the_delete_not_after(tmp_path, caplog):
    tree = tmp_path / "t"
    tree.mkdir()
    (tree / "a").write_bytes(b"x" * 9)
    with caplog.at_level(logging.INFO):
        cleanup.remove_tree(tree, "x")
    assert "bytes=9 files=1" in touch_lines(caplog)[0]


# --- hostname_rule -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["a", "A1", "cloner-1", "a-b-c", "x" * 15, "1a", "a1", "7-b"])
def test_a_valid_name(name):
    assert hostname_rule.is_valid(name) and hostname_rule.refusal(name) is None


@pytest.mark.parametrize("name", ["", "x" * 16, "-a", "a-", "-", "a b", " a", "a ", "שלום", "a_b", "a.b", "a\n", None, 5, b"abc"])
def test_an_invalid_name(name):
    assert not hostname_rule.is_valid(name) and hostname_rule.refusal(name) is not None


def test_the_refusal_says_empty_for_nothing_and_names_the_name_otherwise():
    rule = hostname_rule.RULE
    assert hostname_rule.refusal("") == f"השם ריק — {rule}"
    assert hostname_rule.refusal(None, "שם השרת") == f"שם השרת ריק — {rule}"
    assert hostname_rule.refusal(5) == f"השם ריק — {rule}" and hostname_rule.refusal(b"abc") == f"השם ריק — {rule}"
    assert hostname_rule.refusal("a b") == f"השם 'a b' אינו חוקי — {rule}"
    assert hostname_rule.refusal("-x", "שם המחשב") == f"שם המחשב '-x' אינו חוקי — {rule}"
    assert str(hostname_rule.HOSTNAME_MAX) in rule and hostname_rule.HOSTNAME_MAX == 15


def test_an_all_digit_computer_name_is_refused_with_its_own_sentence():
    rule = hostname_rule.RULE
    assert hostname_rule.computer_name_refusal("12345") == f"שם המחשב '12345' כולו ספרות — Windows אינו מקבל שם כזה. {rule}"
    assert hostname_rule.computer_name_refusal("12345", "השם") == f"השם '12345' כולו ספרות — Windows אינו מקבל שם כזה. {rule}"


@pytest.mark.parametrize("name", ["1a", "a1", "7-8", "pc-01"])
def test_a_computer_name_with_a_letter_or_a_hyphen_is_fine(name):
    assert hostname_rule.computer_name_refusal(name) is None


def test_a_computer_name_that_breaks_the_general_rule_gets_the_general_refusal():
    assert hostname_rule.computer_name_refusal("") == f"שם המחשב ריק — {hostname_rule.RULE}"
    assert hostname_rule.computer_name_refusal("a b", "השם") == f"השם 'a b' אינו חוקי — {hostname_rule.RULE}"
    assert hostname_rule.computer_name_refusal("1" * 16) == hostname_rule.refusal("1" * 16, "שם המחשב")


def test_the_hint_under_the_field_names_the_allowed_characters():
    assert hostname_rule.CHARS_HE == "רק אותיות באנגלית, ספרות ומקף"


# --- logtext -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value, expected", [("a\nb", "a b"), ("a\rb", "a b"), ("a\r\nb", "a  b"), ("plain", "plain"),
                                             ("\n", " "), (12, "12"), (None, "None"), ("tab\there", "tab\there")])
def test_one_line(value, expected):
    assert one_line(value) == expected
