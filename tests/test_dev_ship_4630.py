"""#4630 -- `tools/dev/ship.py`: PR שמוחק קובץ ייצור אפשר להגיש.

ה-neg מחזיר את הקובץ שנמחק, ולכן הוא קיים בבסיס ובענף אינו. `grep -c` על קובץ כזה ב-fix נותן rc=2, וזה היה
עוצר את ההגשה. עיקרון 5: rc=2 הוא "הבדיקה נשברה", ומחיקה היא מצב לגיטימי, ולכן שלושה מצבים בשמם:
קיים-ומכיל / קיים-ולא-מכיל / נמחק ב-diff. רק הקובץ ש-`ls-tree` על ענף ה-PR מראה שאינו שם פטור מה-grep ב-fix.
משתמשים בארגז של test_dev_ship_3109 (ריפו אמיתי, תור אמיתי ב-sandbox, ssh ו-gh מזויפים).
"""

from __future__ import annotations

import sys

import pytest

from test_dev_ship_3109 import Box, _git, _write, ship


class DeleteBox(Box):
    """בנוסף ל-fixbr של הארגז: delbr (מוחק את agent/foo.sh ומוסיף agent/new.py) ו-onlydel (מוחק בלבד)."""

    __test__ = False

    def __init__(self, root):
        super().__init__(root)
        _git(self.repo, "checkout", "-q", "main")
        _git(self.repo, "checkout", "-q", "-b", "onlydel")
        _git(self.repo, "rm", "-q", "agent/foo.sh")
        _write(self.repo / "tests" / "test_x.py", "def test_ok():\n    assert True\n\n\ndef test_gone():\n    assert True\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "delete foo.sh")
        _git(self.repo, "checkout", "-q", "-b", "delbr")
        _write(self.repo / "agent" / "new.py", "def gate(x):\n    MARK = 'NEW_MARK'\n    return x\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "delete foo.sh and add new.py")

    def env(self, **extra: str) -> dict:
        return super().env(PYTHONUTF8="1", **extra)

    def d(self, *args: str, branch: str = "delbr"):
        return self.ship("--branch", branch, *args)


@pytest.fixture
def db(tmp_path) -> DeleteBox:
    return DeleteBox(tmp_path)


def test_a_pr_that_deletes_a_production_file_is_submitted_and_the_neg_brings_it_back(db):
    r = db.d("--revert", "agent/foo.sh", "--mutate", "agent/new.py:NEW_MARK", "--symbol", "NEW_MARK", "tests/test_x.py")
    assert r.returncode == 0, r.stderr + r.stdout
    assert len(db.pending()) == 2
    fix, neg = db.work / "t1-fix", db.work / "t1-neg"
    assert not (fix / "agent" / "foo.sh").exists()                       # נמחק ב-PR
    assert (neg / "agent" / "foo.sh").read_text() == "#!/bin/sh\necho base\nBASE_LINE=1\n"   # ה-neg החזיר אותו
    (c,) = db.comments()
    assert "`NEW_MARK`: fix=1 neg=0" in c["body"]
    assert "נמחק ב-PR והוחזר ב-neg: `agent/foo.sh` (fix: חסר, neg: קיים)" in c["body"]


def test_a_pr_that_only_deletes_is_proven_by_the_file_not_by_a_symbol(db):
    r = db.d("--revert", "agent/foo.sh", "--symbol", "BASE_LINE", "tests/test_x.py", branch="onlydel")
    assert r.returncode == 0, r.stderr + r.stdout
    assert len(db.pending()) == 2
    assert (db.work / "t1-neg" / "agent" / "foo.sh").exists() and not (db.work / "t1-fix" / "agent" / "foo.sh").exists()
    (c,) = db.comments()
    assert "הסמלים לא נספרו" in c["body"] and "`BASE_LINE`" not in c["body"]   # לא מוצג כאילו נספר


def test_the_symbol_is_counted_only_in_files_that_exist_in_the_fix(db):
    # BASE_LINE קיים רק בקובץ שנמחק: ב-fix אין אותו, ו"נספר ב-neg בלבד" אינו הוכחה
    r = db.d("--revert", "agent/foo.sh", "--mutate", "agent/new.py:NEW_MARK", "--symbol", "BASE_LINE", "tests/test_x.py")
    assert r.returncode == 1 and "fix=0" in r.stderr
    assert db.pending() == [] and db.comments() == []


def test_a_deleted_file_left_out_of_the_neg_is_still_refused(db):
    r = db.d("--mutate", "agent/new.py:NEW_MARK", "--symbol", "NEW_MARK", "tests/test_x.py")
    assert r.returncode == 1 and "agent/foo.sh" in r.stderr and "מכוסים" in r.stderr
    db.untouched()


def test_an_ordinary_revert_is_still_counted_in_both_trees(db):
    r = db.ship("--revert", "agent/foo.sh", "--mutate", "agent/new.py:NEW_MARK", "--mutate", "agent/two.py:return 1=>return 2",
                "--symbol", "NEW_GUARD", "tests/test_x.py")
    assert r.returncode == 0, r.stderr + r.stdout
    (c,) = db.comments()
    assert "`NEW_GUARD`: fix=1 neg=0" in c["body"] and "נמחק ב-PR" not in c["body"]


def test_a_file_that_is_missing_without_being_deleted_in_the_diff_still_stops_the_grep(db):
    r = db.d("--revert", "agent/foo.sh", "--mutate", "agent/new.py:NEW_MARK", "--symbol", "NEW_MARK", "tests/test_x.py")
    assert r.returncode == 0, r.stderr
    remote = ship.Remote([sys.executable, str(db.root / "fakessh.py")], db.work.as_posix(), db.q.as_posix(),
                         db.ic.as_posix(), "t1")
    # agent/new.py קיים ב-fix; agent/gone.py לא קיים בשום עץ ו-PR לא מחק אותו: grep rc=2 חייב לעצור
    with pytest.raises(ship.ToolError, match="rc=2"):
        remote.grep_counts("NEW_MARK", ["agent/new.py", "agent/gone.py"])
