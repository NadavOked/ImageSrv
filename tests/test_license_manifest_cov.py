"""כיסוי tools/license_manifest.py (#3077) בתוך התהליך.

`test_license_manifest_3077.py` מריץ אותו כתהליך-בן עם stdin אמיתי; כיסוי אינו רואה תהליך-בן. כאן אותן הכרעות
בקריאה ישירה: `sys.stdin` מוחלף בקלט ואין שום mock על הלוגיקה. מה שנבדק הוא שחבילה לא-חופשית שלא הוצהרה, וחבילה
בלי section, עוצרות את הבנייה, ושקובץ שלא נקרא הוא יציאה 2 ולא רשימה ריקה.
"""

from __future__ import annotations

import importlib.util
import io
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "license_manifest.py"
_spec = importlib.util.spec_from_file_location("license_manifest_under_test", SCRIPT)
lm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lm)

NONFREE = "non-free-firmware/kernel"


def _copyright(tmp_path, text, name="copyright"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return str(path)


def _run(monkeypatch, tmp_path, rows, declared="firmware-ok\n", out_name="packages.tsv"):
    decl = tmp_path / "declared.txt"
    decl.write_text(declared, encoding="utf-8")
    out = tmp_path / out_name
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join("\t".join(r) + "\n" for r in rows)))
    return lm.main(["--declared", str(decl), "--out", str(out)]), out


def test_declared_skips_comments_and_blank_lines(tmp_path):
    path = tmp_path / "d"
    path.write_text("# header\n\nfirmware-a  # why\nfirmware-b\n", encoding="utf-8")
    assert lm.declared(str(path)) == {"firmware-a", "firmware-b"}


def test_license_ids_split_on_and_or_comma_and_keep_first_seen_order_without_repeats(tmp_path):
    path = _copyright(tmp_path, "Files: *\nLicense: GPL-2+ and MIT, BSD-3\n\nLicense: MIT\nLicense:   Zlib or ISC  \n")
    assert lm.license_ids(path) == ["GPL-2+", "MIT", "BSD-3", "Zlib", "ISC"]
    assert lm.license_ids(_copyright(tmp_path, "no license fields here\n", name="c2")) == []


def test_license_cell_says_unknown_lists_few_and_points_at_the_file_for_many():
    assert lm.license_cell("p", []) == "unknown"
    assert lm.license_cell("p", ["a", "b"]) == "a, b"
    assert lm.license_cell("fw", [str(i) for i in range(9)]) == "9 license ids, see usr/share/doc/licenses/fw.copyright"
    assert lm.license_cell("fw", [str(i) for i in range(8)]).count(",") == 7


def test_a_free_package_and_a_declared_non_free_one_are_written_sorted_with_the_header(monkeypatch, tmp_path):
    c = _copyright(tmp_path, "License: GPL-2+\n")
    rc, out = _run(monkeypatch, tmp_path, [("zeta", "1", "main/utils", c), ("firmware-ok", "2", NONFREE, c)])
    assert rc == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("# package\tversion\tsection")
    assert lines[1:] == ["firmware-ok\t2\tnon-free-firmware/kernel\tGPL-2+", "zeta\t1\tmain/utils\tGPL-2+"]


def test_an_undeclared_non_free_package_and_a_package_without_a_section_stop_the_build(monkeypatch, tmp_path, capsys):
    c = _copyright(tmp_path, "License: X\n")
    rc, out = _run(monkeypatch, tmp_path, [("firmware-evil", "1", NONFREE, c), ("mystery", "3", "", c), ("busybox", "1", "main/utils", c)])
    assert rc == 1 and not out.exists()
    err = capsys.readouterr().err
    assert "firmware-evil 1 (non-free-firmware/kernel) is in the image but not in" in err
    assert "mystery 3: no section -- cannot tell if it is free" in err


def test_bad_input_is_exit_two_and_names_what_was_wrong(monkeypatch, tmp_path, capsys):
    c = _copyright(tmp_path, "License: X\n")
    rc, out = _run(monkeypatch, tmp_path, [("only", "three", "fields")])
    assert rc == 2 and "line 1 is not name<TAB>version<TAB>section<TAB>copyright" in capsys.readouterr().err
    rc, _ = _run(monkeypatch, tmp_path, [("", "1", "main/x", c)])                      # an empty name
    assert rc == 2
    rc, _ = _run(monkeypatch, tmp_path, [("p", "1", "main/x", str(tmp_path / "missing"))])
    assert rc == 2 and "cannot read" in capsys.readouterr().err
    rc, _ = _run(monkeypatch, tmp_path, [])
    assert rc == 2 and "no packages at all" in capsys.readouterr().err


def test_blank_stdin_lines_are_skipped_and_an_unreadable_declared_file_is_exit_two(monkeypatch, tmp_path, capsys):
    c = _copyright(tmp_path, "License: X\n")
    decl = tmp_path / "d"
    decl.write_text("", encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", io.StringIO(f"\n   \np\t1\tmain/x\t{c}\n"))
    assert lm.main(["--declared", str(decl), "--out", str(tmp_path / "o.tsv")]) == 0
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert lm.main(["--declared", str(tmp_path / "nope"), "--out", str(tmp_path / "o2.tsv")]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch, tmp_path):
    import runpy
    monkeypatch.setattr(sys, "argv", ["license_manifest.py", "--declared", str(tmp_path / "nope"), "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2
