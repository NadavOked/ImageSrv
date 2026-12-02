"""כיסוי tools/git/ci_shard.py (#2952, #4117): הרצת הפלאגין ב-pytest אמיתי, והמיזוג של ראיות ה-shards.

`test_ci_shard_2952.py` ו-`test_ci_shard_balance_4117.py` מכסים את החלוקה והאיזון. כאן מה שנשאר: אופן השימוש השגוי
(`--ci-shard` פסול, קובץ משקלות שאינו נקרא) כפי ש-pytest אמיתי מדווח עליו, ושלושת הדרכים של המיזוג להגיד "לא ניתן
לאמת" כשהראיה של shard שבורה.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "git" / "ci_shard.py"
_spec = importlib.util.spec_from_file_location("ci_shard_cov_under_test", SCRIPT)
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)


def _run_pytest(tmp_path, *args):
    """A real nested pytest over a three-test tree, with this module as its plugin."""
    (tmp_path / "t").mkdir(exist_ok=True)
    (tmp_path / "t" / "test_x.py").write_text("def test_a():\n    pass\n\n\ndef test_b():\n    pass\n\n\ndef test_c():\n    pass\n",
                                              encoding="utf-8")
    return pytest.main(["-p", "no:cacheprovider", "--import-mode=importlib", "--collect-only", "-q", str(tmp_path / "t"), *args], plugins=[cs])


@pytest.mark.parametrize("spec", ["3", "a/b", "1/2/3", "0/3", "4/3", "-1/3"])
def test_parse_spec_refuses_anything_that_is_not_k_slash_n_with_k_in_range(spec):
    with pytest.raises(ValueError, match="--ci-shard wants"):
        cs.parse_spec(spec)


def test_parse_spec_accepts_a_shard_inside_its_total():
    assert cs.parse_spec("2/4") == (2, 4)
    assert cs.parse_spec("1/1") == (1, 1)


def test_the_option_is_registered_and_without_it_every_test_is_collected(tmp_path, capsys):
    assert _run_pytest(tmp_path) == 0
    assert capsys.readouterr().out.count("test_x.py::") == 3


def test_a_bad_spec_is_a_usage_error_from_pytest_itself(tmp_path, capsys):
    assert _run_pytest(tmp_path, "--ci-shard", "9/3") == pytest.ExitCode.USAGE_ERROR
    assert "--ci-shard wants 1 <= K <= N" in capsys.readouterr().err


def test_a_shard_keeps_only_its_own_tests_and_all_the_shards_together_keep_every_test_once(tmp_path, capsys):
    seen = []
    for k in (1, 2, 3):
        assert _run_pytest(tmp_path, "--ci-shard", f"{k}/3") in (0, pytest.ExitCode.NO_TESTS_COLLECTED)
        seen += [line.rsplit("::", 1)[1] for line in capsys.readouterr().out.splitlines() if "test_x.py::" in line]
    assert sorted(seen) == ["test_a", "test_b", "test_c"]


def test_weights_that_cannot_be_read_stop_the_run_in_name_and_do_not_fall_back_to_the_hash(tmp_path, monkeypatch, capsys):
    def broken():
        raise ValueError("ci_shard_weights.json: cannot read the shard weights")
    monkeypatch.setattr(cs, "_weights", broken)
    assert _run_pytest(tmp_path, "--ci-shard", "1/3") == pytest.ExitCode.USAGE_ERROR
    assert "cannot read the shard weights" in capsys.readouterr().err


def test_the_weights_file_itself_is_read_strictly(tmp_path):
    good = tmp_path / "w.json"
    good.write_text(json.dumps({"files": {"tests/a.py": 3, "tests/b.py": 1}, "serial_s": 10, "workers": 2}), encoding="utf-8")
    cs._weights.cache_clear()
    assert cs._weights(good) == ({"tests/a.py": 3.0, "tests/b.py": 1.0}, 10.0, 2)
    for text in ("{broken", json.dumps({"files": {}, "serial_s": 1}), json.dumps({"files": [], "serial_s": 1, "workers": 1})):
        bad = tmp_path / "bad.json"
        bad.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="cannot read the shard weights"):
            cs._weights(bad)
    with pytest.raises(ValueError, match="cannot read the shard weights"):
        cs._weights(tmp_path / "missing.json")


# ---- merge ----------------------------------------------------------------------------------------------------------------

def _evidence(root, name, k, *, rc="0 0", finished="abc", whole=True, lose=()):
    d = root / f"{name}-{k}"
    d.mkdir(parents=True)
    for phase in cs.PHASES:
        (d / f"run-{phase}.xml").write_text('<testsuites><testsuite></testsuite></testsuites>', encoding="utf-8")
        (d / f"problems-{phase}.json").write_text("[]", encoding="utf-8")
    (d / "rc").write_text(rc, encoding="utf-8")
    if finished is not None:
        (d / cs.FINISHED).write_text(finished, encoding="utf-8")
    if whole:
        (d / cs.WHOLE).write_text("", encoding="utf-8")
    for gone in lose:
        (d / gone).unlink()
    return d


def _allowed(tmp_path):
    path = tmp_path / "allowed.json"
    path.write_text(json.dumps({"entries": []}), encoding="utf-8")
    return path


def test_merge_with_a_shard_that_never_uploaded_is_cannot_verify(tmp_path, capsys):
    _evidence(tmp_path, "run", 1)
    assert cs.merge(tmp_path, "run", 2, "abc", _allowed(tmp_path)) == cs.CANNOT
    assert "shard 2/2: no evidence (run-2)" in capsys.readouterr().out


def test_merge_with_incomplete_evidence_or_a_broken_rc_file_is_cannot_verify(tmp_path, capsys):
    _evidence(tmp_path, "a", 1, lose=("run-serial.xml", "rc"))
    assert cs.merge(tmp_path, "a", 1, "abc", _allowed(tmp_path)) == cs.CANNOT
    assert "evidence incomplete, missing run-serial.xml, rc" in capsys.readouterr().out
    _evidence(tmp_path, "b", 1, rc="not numbers")
    assert cs.merge(tmp_path, "b", 1, "abc", _allowed(tmp_path)) == cs.CANNOT
    assert "rc file does not hold one exit code per phase" in capsys.readouterr().out
    _evidence(tmp_path, "c", 1, rc="0")                                   # one code for two phases
    assert cs.merge(tmp_path, "c", 1, "abc", _allowed(tmp_path)) == cs.CANNOT


def test_merge_without_the_whole_tree_listing_in_the_last_shard_is_cannot_verify(tmp_path, capsys):
    _evidence(tmp_path, "run", 1, whole=False)
    assert cs.merge(tmp_path, "run", 1, "abc", _allowed(tmp_path)) == cs.CANNOT
    assert f"no {cs.WHOLE}" in capsys.readouterr().out


def test_merge_a_shard_that_did_not_finish_or_ran_another_commit_is_red(tmp_path, capsys):
    _evidence(tmp_path, "run", 1, finished=None)
    assert cs.merge(tmp_path, "run", 1, "abc", _allowed(tmp_path)) != cs.GREEN
    assert "did not finish green" in capsys.readouterr().out
    _evidence(tmp_path, "other", 1, finished="zzz")
    assert cs.merge(tmp_path, "other", 1, "abc", _allowed(tmp_path)) != cs.GREEN
    assert "evidence is for 'zzz', not abc" in capsys.readouterr().out


def test_main_rejects_zero_shards_and_the_file_runs_as_a_script(tmp_path, monkeypatch):
    with pytest.raises(SystemExit) as ex:
        cs.main(["merge", "--dir", str(tmp_path), "--name", "r", "--shards", "0", "--sha", "a", "--allowed", str(tmp_path / "x")])
    assert ex.value.code == 2
    import runpy
    monkeypatch.setattr(sys, "argv", ["ci_shard.py", "merge", "--dir", str(tmp_path), "--name", "r", "--shards", "1", "--sha", "a",
                                      "--allowed", str(_allowed(tmp_path))])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == cs.CANNOT                                    # nothing was uploaded under that name
