"""כיסוי tools/verify.py: "אימות מלא בפקודה אחת" -- הקבוצות, הדילוגים והפסק.

הכלי מריץ pytest כתהליך-בן, ולכן הוא נבדק כאן על עץ זמני קטן: `REPO` מוחלף בתיקייה עם `tests/` משלה, וה-pytest
שהוא מריץ הוא pytest אמיתי על קבצי טסט של שורה אחת (עובר, נופל, מדולג, דילוג מוצהר). לא pytest מלא של הריפו.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "verify.py"
_spec = importlib.util.spec_from_file_location("verify_under_test", SCRIPT)
v = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v)

PASS = "def test_ok():\n    assert True\n"
FAIL = "def test_bad():\n    assert False\n"
SKIP = "import pytest\n\n\n@pytest.mark.skip(reason='x')\ndef test_skipped():\n    pass\n"
# the tag tests/native.py prints at the end of a run that had declared skips
DECLARED_HOOK = "def pytest_terminal_summary(terminalreporter):\n    terminalreporter.write_line('[declared-skips=1]')\n"


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A repo of its own: tests/ with whatever the case writes, tools/e2e_simulation.py as a one-line script."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tools").mkdir()
    monkeypatch.setattr(v, "REPO", tmp_path)
    monkeypatch.setattr(sys, "argv", ["verify.py", "--no-sim"])
    monkeypatch.delenv(v.NATIVE_FLAG, raising=False)

    def write(name, text, group=None):
        (tmp_path / "tests" / name).write_text(text, encoding="utf-8")
        return f"tests/{name}"

    def sim(code):
        (tmp_path / "tools" / "e2e_simulation.py").write_text(f"import sys\nsys.exit({code})\n", encoding="utf-8")

    write.sim = sim
    write.root = tmp_path
    return write


def test_uncovered_test_files_names_a_test_that_is_in_no_group(tree, monkeypatch):
    listed = tree("test_a.py", PASS)
    tree("test_forgotten.py", PASS)
    monkeypatch.setattr(v, "GROUPS", {"g": [listed]})
    assert v.uncovered_test_files() == ["tests/test_forgotten.py"]


def test_run_pytest_counts_each_outcome(tree):
    mixed = ("import pytest\n\n\ndef test_ok():\n    pass\n\n\ndef test_bad():\n    assert False\n\n\n"
             "@pytest.mark.skip(reason='x')\ndef test_skipped():\n    pass\n")
    got = v.run_pytest([tree("test_a.py", mixed)])
    assert got["passed"] == 1 and got["failed"] == 1 and got["skipped"] == 1 and got["error"] == 0


def test_run_pytest_reads_the_declared_skips_tag(tree):
    # the tag is printed by a terminal-summary hook (tests/native.py in the repo); here a conftest next to the test
    (tree.root / "tests" / "conftest.py").write_text(DECLARED_HOOK, encoding="utf-8")
    got = v.run_pytest([tree("test_a.py", SKIP)])
    assert got["skipped"] == 1 and got["declared"] == 1


def test_run_pytest_a_run_that_could_not_collect_is_an_error_not_a_pass(tree, capsys):
    got = v.run_pytest([tree("test_a.py", "import module_that_does_not_exist\n")])
    assert got["error"] >= 1 and got["passed"] == 0
    assert capsys.readouterr().err                        # the tail of the output is printed for a human


def test_main_green_when_every_group_passes(tree, monkeypatch, capsys):
    monkeypatch.setattr(v, "GROUPS", {"קבוצה": [tree("test_a.py", PASS)]})
    assert v.main() == 0
    out = capsys.readouterr().out
    assert "PASS" in out and "קבוצה" in out and "ירוק, אפס דילוגים לא-מוצהרים." in out


def test_main_a_failing_group_is_a_failure_and_says_how_many(tree, monkeypatch, capsys):
    monkeypatch.setattr(v, "GROUPS", {"ok": [tree("test_a.py", PASS)], "bad": [tree("test_b.py", FAIL)]})
    assert v.main() == 1
    out = capsys.readouterr().out
    assert "FAIL" in out and "1 נפלו" in out and "נפל: 1." in out


def test_main_a_test_file_in_no_group_stops_before_running_anything(tree, monkeypatch, capsys):
    tree("test_forgotten.py", PASS)
    monkeypatch.setattr(v, "GROUPS", {"g": []})
    assert v.main() == 1
    out = capsys.readouterr().out
    assert "tests/test_forgotten.py" in out and "אין כאן אימות מלא" in out


def test_main_an_undeclared_skip_is_green_on_a_workstation_and_red_where_native_is_required(tree, monkeypatch, capsys):
    monkeypatch.setattr(v, "GROUPS", {"g": [tree("test_a.py", SKIP)]})
    assert v.main() == 0
    assert "ירוק, אבל 1 דילוגים" in capsys.readouterr().out
    monkeypatch.setenv(v.NATIVE_FLAG, "1")
    assert v.main() == 1
    assert "נפל 1 דילוגים" in capsys.readouterr().out
    monkeypatch.setenv(v.NATIVE_FLAG, "0")                       # an explicit "0" is off
    assert v.main() == 0


def test_main_a_declared_skip_is_counted_apart_and_does_not_fail(tree, monkeypatch, capsys):
    (tree.root / "tests" / "conftest.py").write_text(DECLARED_HOOK, encoding="utf-8")
    monkeypatch.setattr(v, "GROUPS", {"g": [tree("test_a.py", SKIP)]})
    monkeypatch.setenv(v.NATIVE_FLAG, "1")
    assert v.main() == 0
    out = capsys.readouterr().out
    assert "1 מוצהרים" in out and "ירוק, אפס דילוגים לא-מוצהרים. 1 דילוגים מוצהרים" in out


def test_main_runs_the_simulation_last_and_its_failure_is_a_failure(tree, monkeypatch, capsys):
    monkeypatch.setattr(v, "GROUPS", {"g": [tree("test_a.py", PASS)]})
    monkeypatch.setattr(sys, "argv", ["verify.py"])
    tree.sim(0)
    assert v.main() == 0
    assert "סימולציה קצה-לקצה" in capsys.readouterr().out
    tree.sim(1)
    assert v.main() == 1
    captured = capsys.readouterr()
    assert "FAIL  סימולציה קצה-לקצה" in captured.out
