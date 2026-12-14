"""כיסוי בתוך התהליך לחלק של #5365 ב-`tools/iso/check-pool.py`: `--sort` ו-`--order`.

`test_iso_index_version_order_5365.py` מריץ אותם כתהליך-בן, והוא הראיה שהכלי עובד מול `dpkg-scanpackages` האמיתי. כיסוי אינו
רואה תהליך-בן (codecov/patch נתן 22% על הפאץ'), ולכן כאן אותן הכרעות בקריאה ישירה: `sort_stanzas`, `_fields_of`,
`order_problems`, ו-`main` על `--sort` ו-`--order` כולל כל דרך ל-"לא נבדק" (קוד 2) ול"בדוק ונמצא" (קוד 1).
"""

from __future__ import annotations

import gzip
import importlib.util
import io
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "tools" / "iso" / "check-pool.py"
_spec = importlib.util.spec_from_file_location("check_pool_order_under_test", SCRIPT)
cp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp)


def _stanza(name, version, **extra):
    return "\n".join([f"Package: {name}", f"Version: {version}", *(f"{k}: {v}" for k, v in extra.items())])


def _write(tmp_path, stanzas, name="Packages"):
    text = "\n\n".join(stanzas) + "\n\n"
    path = tmp_path / name
    if name.endswith(".gz"):
        path.write_bytes(gzip.compress(text.encode("utf-8")))
    else:
        path.write_text(text, encoding="utf-8")
    return str(path)


# --- _fields_of ---------------------------------------------------------------------------------------------------

def test_fields_of_reads_package_and_version_of_the_top_level_lines_only():
    assert cp._fields_of("Package: a\nVersion: 1.0\nDepends: b") == ("a", "1.0")
    # a continuation line that happens to start with the words is not a field (it starts with a space)
    assert cp._fields_of("Package: a\nDescription: x\n Package: not-this\nVersion: 2") == ("a", "2")
    # the first of each wins
    assert cp._fields_of("Package: a\nPackage: b\nVersion: 1\nVersion: 2") == ("a", "1")


@pytest.mark.parametrize("block", ["Package: a", "Version: 1.0", "Description: nothing", ""])
def test_fields_of_without_both_fields_is_none_none(block):
    assert cp._fields_of(block) == (None, None)


# --- sort_stanzas -------------------------------------------------------------------------------------------------

def test_sort_stanzas_puts_the_newest_version_of_each_name_last_and_keeps_the_blocks_whole():
    a10 = _stanza("openssl", "3.5.10-1~deb13u1", Filename="pool/a")
    a7 = _stanza("openssl", "3.5.7-1~deb13u2", Filename="pool/b")
    other = _stanza("sudo", "1.9.16p2-3+deb13u5", Filename="pool/s")
    out = cp.sort_stanzas("\n\n".join([a10, a7, other]) + "\n\n")
    assert out == "\n\n".join([a7, a10, other]) + "\n\n"        # string order had 3.5.10 first: dpkg order has it last


def test_sort_stanzas_keeps_the_position_of_the_first_stanza_of_each_name():
    x1, y2, x3, y1 = (_stanza("x", "1"), _stanza("y", "2"), _stanza("x", "3"), _stanza("y", "1"))
    out = cp.sort_stanzas("\n\n".join([x3, y2, x1, y1]))
    assert out.split("\n\n")[:4] == [x1, x3, y1, y2]


def test_sort_stanzas_leaves_a_stanza_without_package_and_version_where_it_was():
    odd = "Description: no name, no version"
    only_name = "Package: lonely"
    n2, n1 = _stanza("n", "2"), _stanza("n", "1")
    out = cp.sort_stanzas("\n\n".join([odd, n2, only_name, n1]))
    assert out.split("\n\n")[:4] == [odd, n1, n2, only_name]


def test_sort_stanzas_of_nothing_is_nothing():
    assert cp.sort_stanzas("") == ""
    assert cp.sort_stanzas("\n\n\n") == ""


def test_sort_stanzas_compares_by_dpkg_order_not_by_string():
    low, high = _stanza("p", "1.9"), _stanza("p", "1.10")
    assert cp.sort_stanzas("\n\n".join([high, low])).split("\n\n")[:2] == [low, high]


# --- order_problems -----------------------------------------------------------------------------------------------

def test_order_problems_names_the_package_whose_last_stanza_is_not_the_newest(tmp_path):
    path = _write(tmp_path, [_stanza("libssl3t64", "3.5.10"), _stanza("libssl3t64", "3.5.7"), _stanza("sudo", "1")])
    [line] = cp.order_problems([path])
    assert line == f"libssl3t64: the last stanza is 3.5.7, the newest is 3.5.10 ({path})"


def test_order_problems_is_empty_for_an_index_with_the_newest_last(tmp_path):
    path = _write(tmp_path, [_stanza("a", "1"), _stanza("a", "2"), _stanza("b", "1")])
    assert cp.order_problems([path]) == []


def test_order_problems_reads_every_file_and_gz(tmp_path):
    good = _write(tmp_path, [_stanza("a", "1"), _stanza("a", "2")], "good")
    bad = _write(tmp_path, [_stanza("b", "2"), _stanza("b", "1")], "bad.gz")
    [line] = cp.order_problems([good, bad])
    assert line.startswith("b: the last stanza is 1, the newest is 2") and line.endswith(f"({bad})")


# --- main --sort --------------------------------------------------------------------------------------------------

class _Std:
    """A stand-in for sys.stdin / sys.stdout that has the `.buffer` the tool reads and writes."""
    def __init__(self, data: bytes = b""):
        self.buffer = io.BytesIO(data)


def test_main_sort_filters_stdin_to_stdout_in_dpkg_order(monkeypatch):
    text = _stanza("p", "1.10") + "\n\n" + _stanza("p", "1.9") + "\n\n"
    out = _Std()
    monkeypatch.setattr(sys, "stdin", _Std(text.encode("utf-8")))
    monkeypatch.setattr(sys, "stdout", out)
    assert cp.main(["check-pool.py", "--sort"]) == 0
    assert out.buffer.getvalue() == (_stanza("p", "1.9") + "\n\n" + _stanza("p", "1.10") + "\n\n").encode("utf-8")


def test_main_sort_of_bytes_that_are_not_utf8_is_not_sorted_code_2(monkeypatch, capsys):
    out = _Std()
    monkeypatch.setattr(sys, "stdin", _Std(b"Package: a\nVersion: \xff\xfe\n"))
    monkeypatch.setattr(sys, "stdout", out)
    assert cp.main(["check-pool.py", "--sort"]) == 2
    assert out.buffer.getvalue() == b""                                  # nothing half-written to the pipe
    assert "check-pool: not sorted:" in capsys.readouterr().err


# --- main --order and the plain check ----------------------------------------------------------------------------

def test_main_order_with_an_unsorted_index_and_no_skew_is_code_1_and_says_make_pool(tmp_path, capsys):
    path = _write(tmp_path, [_stanza("libssl3t64", "3.5.10"), _stanza("libssl3t64", "3.5.7")])
    assert cp.main(["check-pool.py", "--order", path]) == 1
    captured = capsys.readouterr()
    assert "check-pool: order: libssl3t64: the last stanza is 3.5.7, the newest is 3.5.10" in captured.out
    assert "make-pool.sh, which sorts each name's versions (#5365)" in captured.err


def test_main_order_with_a_sorted_index_is_consistent(tmp_path, capsys):
    path = _write(tmp_path, [_stanza("a", "1"), _stanza("a", "2")])
    assert cp.main(["check-pool.py", "--order", path]) == 0
    assert "check-pool: consistent: 1 packages, 0 versioned relations" in capsys.readouterr().out


def test_main_without_order_does_not_look_at_the_order(tmp_path, capsys):
    path = _write(tmp_path, [_stanza("a", "2"), _stanza("a", "1")])
    assert cp.main(["check-pool.py", path]) == 0
    assert "order:" not in capsys.readouterr().out


def test_main_order_with_a_skew_reports_the_skew_first_and_exits_1(tmp_path, capsys):
    path = _write(tmp_path, [_stanza("app", "1", Depends="lib (>= 2.0)"), _stanza("lib", "1.0"), _stanza("lib", "0.9")])
    assert cp.main(["check-pool.py", "--order", path]) == 1
    captured = capsys.readouterr()
    assert "check-pool: skew:" in captured.out and "versioned relations cannot be met" in captured.err


def test_main_with_no_files_prints_usage_code_2(capsys):
    assert cp.main(["check-pool.py"]) == 2
    assert "usage: check-pool.py" in capsys.readouterr().err
    assert cp.main(["check-pool.py", "--order"]) == 2


def test_main_order_of_a_file_that_is_not_there_is_not_checked_code_2(tmp_path, capsys):
    assert cp.main(["check-pool.py", "--order", str(tmp_path / "missing")]) == 2
    assert "check-pool: not checked:" in capsys.readouterr().err


def test_main_order_of_an_index_with_no_packages_is_not_checked_code_2(tmp_path, capsys):
    empty = tmp_path / "Packages"
    empty.write_text("\n", encoding="utf-8")
    assert cp.main(["check-pool.py", "--order", str(empty)]) == 2
    assert "no packages in" in capsys.readouterr().err
