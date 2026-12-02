"""כיסוי tools/iso/check-pool.py (#2520) בתוך התהליך: האם מאגר ה-ISO המאוחד עקבי בגרסאות.

`test_iso_pool_consistency_2520.py` מריץ אותו כתהליך-בן על אינדקסים מדומים, ושם הראיה שהוא תופס את המקרה
האמיתי של apt-utils מול apt. כיסוי אינו רואה תהליך-בן, ולכן כאן אותן הכרעות בקריאה ישירה, ועוד כל צורה של
יחס (Provides עם גרסה, חלופות, ארכיטקטורה, סוגריים מרובעים) וכל דרך ל-"לא נבדק".
"""

from __future__ import annotations

import gzip
import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "iso" / "check-pool.py"
_spec = importlib.util.spec_from_file_location("check_pool_under_test", SCRIPT)
cp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp)


def _index(tmp_path, stanzas, name="Packages"):
    text = "\n\n".join("\n".join(f"{k}: {v}" for k, v in s.items()) for s in stanzas) + "\n"
    path = tmp_path / name
    if name.endswith(".gz"):
        path.write_bytes(gzip.compress(text.encode("utf-8")))
    else:
        path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("older, newer", [
    ("1.0~rc1", "1.0"), ("1.0", "1.0+b1"), ("1.0a", "1.0b"), ("1.9", "1.10"), ("0:9", "1:0"), ("1.0-1", "1.0-2"),
    ("1.0", "1.0-1"), ("2.0~~", "2.0~"),
])
def test_version_order_follows_debian_policy(older, newer):
    assert cp.vcmp(older, newer) < 0 < cp.vcmp(newer, older)
    assert cp.vcmp(older, older) == 0


@pytest.mark.parametrize("have, op, want, expected", [
    ("1.0", "=", "1.0", True), ("1.0", "=", "1.1", False),
    ("1.1", ">=", "1.0", True), ("0.9", ">=", "1.0", False),
    ("1.0", "<=", "1.0", True), ("1.1", "<=", "1.0", False),
    ("1.1", ">>", "1.0", True), ("1.0", ">>", "1.0", False),
    ("0.9", "<<", "1.0", True), ("1.0", "<<", "1.0", False),
    ("1.0", ">", "1.0", True), ("1.0", "<", "1.0", True),            # the deprecated one-character forms mean >= and <=
])
def test_satisfies_each_operator(have, op, want, expected):
    assert cp.satisfies(have, op, want) is expected


def test_parse_rel_handles_alternatives_arch_qualifiers_and_build_conditions():
    got = cp.parse_rel("libc6 (>= 2.36), a:any (= 1.0) [amd64] | b <!nocheck>, c")
    assert got == [[("libc6", ">=", "2.36")], [("a", "=", "1.0"), ("b", None, None)], [("c", None, None)]]
    with pytest.raises(ValueError, match="unparsable relation"):
        cp.parse_rel("two words")


def test_read_stanzas_joins_continuation_lines_reads_gz_and_skips_blocks_without_a_version(tmp_path):
    plain = tmp_path / "Packages"
    plain.write_text("Package: a\nVersion: 1\nDepends: x,\n y,\n\tz\n\nPackage: broken\n\nnot-a-field\n\n", encoding="utf-8")
    [st] = list(cp.read_stanzas(str(plain)))
    assert st["Depends"] == "x, y, z"
    gz = _index(tmp_path, [{"Package": "g", "Version": "2"}], name="Packages.gz")
    assert [s["Package"] for s in cp.read_stanzas(gz)] == ["g"]


def test_newest_takes_the_highest_version_of_a_package_across_every_index(tmp_path):
    one = _index(tmp_path, [{"Package": "apt", "Version": "3.0.3"}, {"Package": "x", "Version": "1"}], name="A")
    two = _index(tmp_path, [{"Package": "apt", "Version": "3.0.4"}], name="B")
    best = cp.newest([one, two])
    assert best["apt"]["Version"] == "3.0.4" and best["x"]["Version"] == "1"


def test_check_finds_the_pin_that_the_newest_version_breaks_and_nothing_else(tmp_path):
    idx = _index(tmp_path, [
        {"Package": "apt", "Version": "3.0.3"}, {"Package": "apt", "Version": "3.0.4"},
        {"Package": "apt-utils", "Version": "3.0.3", "Depends": "apt (= 3.0.3), libfoo"},
        {"Package": "ok", "Version": "1", "Pre-Depends": "apt (>= 3.0)"},
        {"Package": "far", "Version": "1", "Depends": "elsewhere (= 9)"},        # a target the index does not have: not judged
    ])
    problems, packages, checked = cp.check([idx])
    assert problems == ["apt-utils 3.0.3: Depends: apt (= 3.0.3) -- the index has apt 3.0.4"]
    assert packages == 4 and checked == 2


def test_check_accepts_an_alternative_a_virtual_package_and_a_versioned_provides(tmp_path):
    idx = _index(tmp_path, [
        {"Package": "new", "Version": "2"}, {"Package": "old", "Version": "1"},
        {"Package": "virt", "Version": "1", "Provides": "mta, libvirt-api (= 5)"},
        {"Package": "a", "Version": "1", "Depends": "old (>= 5) | new (>= 2)"},          # the second alternative holds
        {"Package": "b", "Version": "1", "Depends": "old (>= 1) | mta"},                   # unversioned: a provider is enough
        {"Package": "c", "Version": "1", "Depends": "libvirt-api (>= 5) | new (>= 9)"},    # only a versioned Provides holds
        {"Package": "d", "Version": "1", "Depends": "libvirt-api (>= 6) | new (>= 9)"},    # nothing holds: a skew
    ])
    problems, _n, checked = cp.check([idx])
    assert [p.split(":")[0] for p in problems] == ["d 1"]
    assert "libvirt-api (>= 6) | new (>= 9)" in problems[0] and checked == 4


def test_main_exit_codes(tmp_path, capsys):
    skew = _index(tmp_path, [{"Package": "apt", "Version": "3.0.4"},
                             {"Package": "apt-utils", "Version": "3.0.3", "Depends": "apt (= 3.0.3)"}])
    assert cp.main(["check-pool.py", skew]) == 1
    captured = capsys.readouterr()
    assert "check-pool: skew: apt-utils 3.0.3" in captured.out and "1 versioned relations cannot be met" in captured.err
    fine = _index(tmp_path, [{"Package": "a", "Version": "1"}, {"Package": "b", "Version": "1", "Depends": "a (= 1)"}],
                  name="Packages.gz")
    assert cp.main(["check-pool.py", fine]) == 0
    assert capsys.readouterr().out == "check-pool: consistent: 2 packages, 1 versioned relations\n"


def test_main_not_checked_is_exit_two_in_every_form(tmp_path, capsys):
    assert cp.main(["check-pool.py"]) == 2
    assert "usage:" in capsys.readouterr().err
    assert cp.main(["check-pool.py", str(tmp_path / "missing")]) == 2
    assert "not checked" in capsys.readouterr().err
    empty = tmp_path / "Packages"
    empty.write_text("", encoding="utf-8")
    assert cp.main(["check-pool.py", str(empty)]) == 2
    assert "no packages in" in capsys.readouterr().err
    bad_gz = tmp_path / "bad.gz"
    bad_gz.write_bytes(b"not gzip")
    assert cp.main(["check-pool.py", str(bad_gz)]) == 2
    broken = _index(tmp_path, [{"Package": "a", "Version": "1", "Depends": "two words"}], name="Broken")
    assert cp.main(["check-pool.py", broken]) == 2
    assert "unparsable relation" in capsys.readouterr().err
    notutf = tmp_path / "latin"
    notutf.write_bytes(b"Package: a\nVersion: 1\nDescription: caf\xe9\n")
    assert cp.main(["check-pool.py", str(notutf)]) == 2


def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["check-pool.py"])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2
