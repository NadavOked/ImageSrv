"""#4137 -- `tools/dev/ship.py`: PR ששינה ציפייה של טסט קיים חייב סעיף "ציפיות ששונו" בגוף ה-PR.

סוכן שמתקן נוטה לשנות את הציפייה של טסט קיים כדי שיעבור, במקום להבין למה הוא נכשל. הכלי מסרב להגיש
בלי הסעיף, ובכל סירוב: לא נבנה עץ, לא הוגשה בקשה ולא נכתבה תגובה (כמו ב-test_dev_ship_3109.py).
הסביבה היא אותה `Box`; ה-gh המזויף מחזיר את גוף ה-PR מ-`FAKE_GH_BODY` (ולא נרשם כתגובה).
"""

from __future__ import annotations

import pytest
from test_dev_ship_3109 import Box, _git, _write, box, ship  # noqa: F401  (box: fixture)

SECTION = "## ציפיות ששונו\n- tests/test_x.py::test_ok: assert True הפך ל-assert 1 == 1. השינוי המבוקש: התנאי הוחלף, לא באג.\n"


def _expectation_branch(b: Box) -> None:
    """ענף שמשנה שורת assert בטסט שקיים בבסיס (test_ok), על גבי הענף הרגיל."""
    _git(b.repo, "checkout", "-q", "-b", "expbr", "fixbr")
    _write(b.repo / "tests" / "test_x.py", "def test_ok():\n    assert 1 == 1\n\n\ndef test_two():\n    assert 2 == 2\n")
    _git(b.repo, "commit", "-q", "-am", "change an assert")


def _env(b: Box, body: str, **extra: str) -> dict:
    return b.env(FAKE_GH_BODY=body, **extra)


def _refused(b: Box, r) -> None:
    assert r.returncode == 1, r.stderr + r.stdout
    assert "ציפיות ששונו" in r.stderr
    b.untouched()


def test_a_changed_assert_without_the_section_is_refused(box):
    _expectation_branch(box)
    r = box.good("--branch", "expbr", env=_env(box, "## תיאור\nתיקון.\n"))
    _refused(box, r)
    assert "tests/test_x.py" in r.stderr


def test_an_empty_pr_body_is_refused(box):
    _expectation_branch(box)
    _refused(box, box.good("--branch", "expbr", env=_env(box, "")))


def test_a_changed_assert_with_the_section_is_submitted(box):
    _expectation_branch(box)
    r = box.good("--branch", "expbr", env=_env(box, "## תיאור\nתיקון.\n\n" + SECTION + "\n## תור\nx\n"))
    assert r.returncode == 0, r.stderr
    assert len(box.pending()) == 2


def test_the_section_must_name_every_changed_test_file(box):
    _expectation_branch(box)
    r = box.good("--branch", "expbr", env=_env(box, "## ציפיות ששונו\nשיניתי כמה דברים כדי שיעבור.\n"))
    _refused(box, r)
    assert "לא מזכיר" in r.stderr and "tests/test_x.py" in r.stderr


def test_an_empty_section_is_refused(box):
    _expectation_branch(box)
    _refused(box, box.good("--branch", "expbr", env=_env(box, "## ציפיות ששונו\n\n## תור\ntests/test_x.py\n")))


def test_the_section_is_read_up_to_the_next_heading_only(box):
    """הקובץ מוזכר רק בסעיף אחר: זה לא הסבר."""
    _expectation_branch(box)
    _refused(box, box.good("--branch", "expbr", env=_env(box, "## ציפיות ששונו\nכלום\n\n## תור\ntests/test_x.py\n")))


def test_crlf_bodies_from_github_are_read(box):
    _expectation_branch(box)
    r = box.good("--branch", "expbr", env=_env(box, SECTION.replace("\n", "\r\n")))
    assert r.returncode == 0, r.stderr


def test_a_pr_that_only_adds_tests_needs_no_section_and_does_not_even_read_the_body(box):
    """fixbr רק מוסיף test_two. gh pr view מזויף לכשל: אם הכלי היה קורא, הוא היה נעצר."""
    r = box.good(env=box.env(FAKE_GH_VIEW_RC="9"))
    assert r.returncode == 0, r.stderr
    assert len(box.pending()) == 2


def test_an_unreadable_pr_body_is_exit_2_and_not_a_submission(box):
    _expectation_branch(box)
    r = box.good("--branch", "expbr", env=_env(box, SECTION, FAKE_GH_VIEW_RC="9"))
    assert r.returncode == 2 and "גוף ה-PR לא נקרא" in r.stderr, r.stderr
    box.untouched()


def test_without_a_pr_number_the_body_cannot_be_read_and_the_check_refuses():
    with pytest.raises(ship.Refused, match="--pr"):
        ship.read_pr_body(ship.argparse.Namespace(pr=None, gh_repo=None))


def test_deleting_an_existing_test_file_is_a_changed_expectation(box):
    _git(box.repo, "checkout", "-q", "-b", "delbr", "fixbr")
    _git(box.repo, "rm", "-q", "tests/test_x.py")
    _git(box.repo, "commit", "-q", "-m", "drop the test")
    r = box.ship("--branch", "delbr", "--revert", "agent/foo.sh", "--mutate", "agent/new.py:NEW_MARK",
                 "--mutate", "agent/two.py:return 1=>return 2", "--symbol", "NEW_GUARD", "tests/test_h.py", env=_env(box, ""))
    _refused(box, r)


# ---------------------------------------------------------------- המנתח עצמו

def _diff(path: str, removed: list[str], *, old: str | None = None, new: str | None = None) -> str:
    out = [f"diff --git a/{path} b/{path}", f"--- {old or 'a/' + path}", f"+++ {new or 'b/' + path}", "@@ -1 +1 @@"]
    return "\n".join(out + [f"-{r}" for r in removed] + ["+x = 1"]) + "\n"


def test_a_removed_assert_counts():
    assert ship.expectation_files(_diff("tests/test_a.py", ["    assert x == 1"])) == ["tests/test_a.py"]


def test_a_removed_expectation_value_in_a_parametrize_list_counts():
    assert ship.expectation_files(_diff("tests/test_a.py", ['    ("a", 3),'])) == ["tests/test_a.py"]


def test_a_removed_fixture_line_counts():
    assert ship.expectation_files(_diff("tests/conftest.py", ["@pytest.fixture", "def box():"])) == ["tests/conftest.py"]


@pytest.mark.parametrize("removed", [[""], ["   "], ["# a comment"], ["import os"], ["from x import y"]])
def test_a_removed_blank_comment_or_import_is_not_an_expectation(removed):
    assert ship.expectation_files(_diff("tests/test_a.py", removed)) == []


def test_a_comment_line_in_a_non_python_fixture_is_data():
    assert ship.expectation_files(_diff("tests/data/a.json", ["# 1"])) == ["tests/data/a.json"]


def test_added_lines_only_are_exempt():
    d = "diff --git a/tests/test_a.py b/tests/test_a.py\n--- a/tests/test_a.py\n+++ b/tests/test_a.py\n@@ -3,0 +4,2 @@\n+def test_new():\n+    assert True\n"
    assert ship.expectation_files(d) == []


def test_a_new_file_is_exempt_even_if_its_diff_has_a_dash_line():
    d = "diff --git a/tests/test_n.py b/tests/test_n.py\nnew file mode 100644\n--- /dev/null\n+++ b/tests/test_n.py\n@@ -0,0 +1 @@\n+x = 1\n"
    assert ship.expectation_files(d) == []
    assert ship.expectation_files(_diff("tests/test_n.py", ["assert 1"], old="/dev/null")) == []


def test_a_deleted_file_is_named_by_its_old_path():
    assert ship.expectation_files(_diff("tests/test_a.py", ["assert 1"], new="/dev/null")) == ["tests/test_a.py"]


def test_a_removed_line_that_starts_with_two_dashes_is_still_a_removed_line():
    """`-` + `-- x` נראה כמו כותרת `--- x`; בתוך hunk זו שורה שהוסרה."""
    assert ship.expectation_files(_diff("tests/data/a.sql", ["-- x"])) == ["tests/data/a.sql"]


def test_a_changed_binary_fixture_counts_and_a_new_one_does_not():
    changed = "diff --git a/tests/f.bin b/tests/f.bin\nindex 1..2 100644\nBinary files a/tests/f.bin and b/tests/f.bin differ\n"
    added = "diff --git a/tests/g.bin b/tests/g.bin\nnew file mode 100644\nBinary files /dev/null and b/tests/g.bin differ\n"
    assert ship.expectation_files(changed + added) == ["tests/f.bin"]


def test_each_file_is_listed_once_and_in_order():
    d = _diff("tests/test_b.py", ["assert 1", "assert 2"]) + _diff("tests/test_a.py", ["assert 3"])
    assert ship.expectation_files(d) == ["tests/test_b.py", "tests/test_a.py"]


@pytest.mark.parametrize("body", ["## ציפיות ששונו\ntest_a.py: x\n", "### ציפיות ששונו:\ntest_a.py: x\n", "# ציפיות ששונו\ntests/test_a.py: x"])
def test_the_heading_levels_the_section_is_found_under(body):
    ship.check_expectations(["tests/test_a.py"], body)


@pytest.mark.parametrize("body", ["ציפיות ששונו: test_a.py\n", "## ציפיות ששונו מאוד\ntest_a.py\n", "## expectations\ntest_a.py\n"])
def test_a_mention_that_is_not_a_heading_is_not_a_section(body):
    with pytest.raises(ship.Refused):
        ship.check_expectations(["tests/test_a.py"], body)
