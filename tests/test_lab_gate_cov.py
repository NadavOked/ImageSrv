"""כיסוי tools/git/lab_gate.py (#2121, #2164): שער הירוק של המעבדה -- "ירוק" רק לפי ראיה חיובית.

ה-junit כאן הוא XML אמיתי מהצורה ש-pytest כותב, ו-`collect` מריץ pytest אמיתי על עץ טסטים של שלושה קבצים
בתיקייה זמנית. מה שנבדק הוא ההכרעה: שטסט שלא רץ, שרץ פעמיים, שנדלג ושלא הוצהר, או ש-pytest יצא בקוד מוזר --
כולם אדומים או "לא ניתן לאמת", ואף אחד מהם אינו ירוק.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "git" / "lab_gate.py"
_spec = importlib.util.spec_from_file_location("lab_gate_under_test", SCRIPT)
lg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lg)

OK = "tests/test_a.py::test_ok"
BAD = "tests/test_a.py::test_bad"
SKIP = "tests/test_a.py::test_skip"


def _junit(tmp_path, cases, name="j.xml"):
    """cases: (classname, name, kind|None, message, type)."""
    parts = []
    for classname, test, kind, message, typ in cases:
        inner = f'<{kind} message="{message}"' + (f' type="{typ}"' if typ else "") + "/>" if kind else ""
        parts.append(f'<testcase classname="{classname}" name="{test}">{inner}</testcase>')
    path = tmp_path / name
    path.write_text(f'<?xml version="1.0"?><testsuites><testsuite>{"".join(parts)}</testsuite></testsuites>', encoding="utf-8")
    return path


def _passed(test):
    return ("tests.test_a", test, None, "", "")


def _files(tmp_path, ids, junits, problems=None, allowed=None):
    collected = tmp_path / "collected.txt"
    collected.write_text("".join(f"{i}\n" for i in ids) + "\n", encoding="utf-8")
    probs = []
    for n, _j in enumerate(junits):
        p = tmp_path / f"problems{n}.json"
        p.write_text(json.dumps((problems or {}).get(n, [])), encoding="utf-8")
        probs.append(p)
    allow = tmp_path / "allowed.json"
    allow.write_text(json.dumps({"entries": allowed or []}), encoding="utf-8")
    return collected, probs, allow


def _verdict(tmp_path, ids, cases_by_phase, rcs=None, problems=None, allowed=None, canary=None):
    junits = [_junit(tmp_path, c, name=f"j{n}.xml") for n, c in enumerate(cases_by_phase)]
    collected, probs, allow = _files(tmp_path, ids, junits, problems, allowed)
    return lg.verdict(collected, junits, probs, allow, rcs if rcs is not None else [0] * len(junits), canary)


# ---- junit_key / load_allowed / outcomes ---------------------------------------------------------------------------------

def test_junit_key_is_pytests_own_mapping_and_never_splits_an_ipv6_id():
    assert lg.junit_key("tests/test_a.py::test_ok") == ("tests.test_a", "test_ok")
    assert lg.junit_key("tests/test_a.py::TestC::test_m[::1]") == ("tests.test_a.TestC", "test_m[::1]")


def test_load_allowed_requires_every_field_of_a_declared_entry(tmp_path):
    good = tmp_path / "g.json"
    good.write_text(json.dumps({"entries": [{"kind": "skip", "nodeid": OK, "message": "m", "why": "w"}]}), encoding="utf-8")
    assert lg.load_allowed(good)[0]["nodeid"] == OK
    for entry in ({"kind": "pass", "nodeid": OK, "message": "m", "why": "w"},
                  {"kind": "skip", "nodeid": "", "message": "m", "why": "w"},
                  {"kind": "skip", "nodeid": OK, "message": "", "why": "w"},
                  {"kind": "skip", "nodeid": OK, "message": "m"}):
        bad = tmp_path / "b.json"
        bad.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
        with pytest.raises(ValueError, match="needs kind/nodeid/message/why"):
            lg.load_allowed(bad)


def test_outcomes_maps_each_case_to_its_failures_errors_and_skips_but_an_xfail_ran(tmp_path):
    junit = _junit(tmp_path, [
        _passed("test_ok"), ("tests.test_a", "test_bad", "failure", "assert 1 == 2", ""),
        ("tests.test_a", "test_err", "error", "fixture boom", ""), ("tests.test_a", "test_skip", "skipped", "no tool", "pytest.skip"),
        ("tests.test_a", "test_xfail", "skipped", "expected", "pytest.xfail")])
    got = lg.outcomes(junit)
    assert got[("tests.test_a", "test_ok")] == []
    assert got[("tests.test_a", "test_bad")] == [("failure", "assert 1 == 2")]
    assert got[("tests.test_a", "test_err")] == [("error", "fixture boom")]
    assert got[("tests.test_a", "test_skip")] == [("skip", "no tool")]
    assert got[("tests.test_a", "test_xfail")] == []


# ---- verdict ----------------------------------------------------------------------------------------------------------------

def test_green_only_when_every_collected_id_ran_and_nothing_failed(tmp_path, capsys):
    assert _verdict(tmp_path, [OK], [[_passed("test_ok")]]) == lg.GREEN
    assert "gate: GREEN -- every collected id ran" in capsys.readouterr().out


def test_a_failure_is_red_and_named_with_its_message(tmp_path, capsys):
    assert _verdict(tmp_path, [OK, BAD], [[_passed("test_ok"), ("tests.test_a", "test_bad", "failure", "assert 1 == 2", "")]],
                    rcs=[1]) == lg.RED
    out = capsys.readouterr().out
    assert "gate: RED" in out and f"FAILURE {BAD}  <-  assert 1 == 2" in out and "1 FAILED/ERROR/SKIPPED outside the declared set" in out


def test_a_declared_failure_and_a_declared_prefix_skip_do_not_count_and_are_listed(tmp_path, capsys):
    declared = [{"kind": "failure", "nodeid": BAD, "message": "known", "why": "#1"}]
    cases = [[_passed("test_ok"), ("tests.test_a", "test_bad", "failure", "this is the known one", ""),
              ("tests.test_a", "test_skip", "skipped", f"{lg.DECLARED_PREFIX}: powershell", "pytest.skip")]]
    assert _verdict(tmp_path, [OK, BAD, SKIP], cases, rcs=[1], allowed=declared) == lg.GREEN
    out = capsys.readouterr().out
    assert "1 declared (tools/git/lab-gate-allowed.json), not counted" in out and f"failure {BAD}" in out


def test_an_undeclared_skip_is_red(tmp_path):
    assert _verdict(tmp_path, [SKIP], [[("tests.test_a", "test_skip", "skipped", "no gcc", "pytest.skip")]]) == lg.RED


def test_a_collected_id_that_did_not_run_and_a_case_that_was_never_collected_are_red(tmp_path, capsys):
    assert _verdict(tmp_path, [OK, BAD], [[_passed("test_ok"), _passed("test_stray")]]) == lg.RED
    out = capsys.readouterr().out
    assert "1 collected ids did not run:" in out and BAD in out
    assert "1 junit cases were never collected:" in out and "tests.test_a::test_stray" in out


def test_a_case_in_two_phases_and_an_odd_pytest_exit_code_are_red(tmp_path, capsys):
    assert _verdict(tmp_path, [OK], [[_passed("test_ok")], [_passed("test_ok")]], rcs=[0, 0]) == lg.RED
    assert "1 junit cases ran in more than one phase" in capsys.readouterr().out
    assert _verdict(tmp_path, [OK], [[_passed("test_ok")]], rcs=[2]) == lg.RED
    assert "pytest exited 2" in capsys.readouterr().out
    out = _verdict(tmp_path, [OK, BAD], [[_passed("test_ok")], [_passed("test_bad")]], rcs=[0, 5])      # 5 = "no tests in this phase"
    assert out == lg.GREEN and "(1 + 1 by phase)" in capsys.readouterr().out


def test_the_sessions_own_checks_make_it_red_even_when_every_test_passed(tmp_path, capsys):
    assert _verdict(tmp_path, [OK], [[_passed("test_ok")]], problems={0: ["orphan sender left running"]}) == lg.RED
    assert "orphan sender left running" in capsys.readouterr().out


def test_canary_mode_is_green_only_when_the_canary_was_seen_failing(tmp_path, capsys):
    cid = lg.CANARY
    classname, name = lg.junit_key(cid)
    failing = [(classname, name, "failure", "canary on purpose", "")]
    assert _verdict(tmp_path, [cid], [failing], rcs=[1], canary=cid) == lg.GREEN
    assert "canary CONFIRMED" in capsys.readouterr().out
    assert _verdict(tmp_path, [cid], [[(classname, name, None, "", "")]], canary=cid) == lg.RED
    assert "canary NOT SEEN FAILING" in capsys.readouterr().out


def test_a_run_that_could_not_be_verified_is_exit_two_never_green(tmp_path, capsys):
    junit = _junit(tmp_path, [_passed("test_ok")])
    collected, probs, allow = _files(tmp_path, [OK], [junit])
    assert lg.verdict(tmp_path / "missing.txt", [junit], probs, allow, [0], None) == lg.CANNOT
    assert "CANNOT VERIFY" in capsys.readouterr().out
    assert lg.verdict(collected, [tmp_path / "missing.xml"], probs, allow, [0], None) == lg.CANNOT
    broken = tmp_path / "broken.xml"
    broken.write_text("<not-xml", encoding="utf-8")
    assert lg.verdict(collected, [broken], probs, allow, [0], None) == lg.CANNOT
    assert lg.verdict(collected, [junit], probs, allow, [0, 0], None) == lg.CANNOT           # one rc per phase
    assert "one --junit, --problems and --pytest-rc per phase" in capsys.readouterr().out
    dup = tmp_path / "dup.txt"
    dup.write_text(f"{OK}\n{OK}\n", encoding="utf-8")
    assert lg.verdict(dup, [junit], probs, allow, [0], None) == lg.CANNOT
    assert "two ids map to one junit name" in capsys.readouterr().out


# ---- collect / main -----------------------------------------------------------------------------------------------------------

def _tree(tmp_path, tests):
    (tmp_path / "tests").mkdir()
    for name, text in tests.items():
        (tmp_path / "tests" / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_collect_writes_the_node_ids_pytest_itself_collected(tmp_path, monkeypatch, capsys):
    root = _tree(tmp_path, {"test_a.py": "def test_one():\n    pass\n\n\ndef test_two():\n    pass\n"})
    monkeypatch.chdir(root)
    out = root / "ids.txt"
    assert lg.main(["collect", "--out", str(out), "--", "-p", "no:cacheprovider"]) == lg.GREEN
    assert out.read_text(encoding="utf-8").splitlines() == ["tests/test_a.py::test_one", "tests/test_a.py::test_two"]
    assert "gate: collected 2 ids" in capsys.readouterr().out
    sys.modules.pop("test_a", None)


def test_collect_that_finds_nothing_or_cannot_collect_is_exit_two_and_writes_no_file(tmp_path, monkeypatch, capsys):
    root = _tree(tmp_path, {"test_a.py": "x = 1\n"})
    monkeypatch.chdir(root)
    out = root / "ids.txt"
    assert lg.main(["collect", "--out", str(out), "--", "-p", "no:cacheprovider"]) == lg.CANNOT
    assert "nothing to compare the run with" in capsys.readouterr().err and not out.exists()


def test_main_verdict_reads_its_arguments_and_returns_the_verdict(tmp_path, capsys):
    junit = _junit(tmp_path, [_passed("test_ok")])
    collected, probs, allow = _files(tmp_path, [OK], [junit])
    argv = ["verdict", "--collected", str(collected), "--allowed", str(allow), "--junit", str(junit),
            "--problems", str(probs[0]), "--pytest-rc", "0"]
    assert lg.main(argv) == lg.GREEN
    assert lg.main(argv + ["--canary"]) == lg.RED                       # the canary is not in this run: not seen failing
    assert f"canary NOT SEEN FAILING: {lg.CANARY}" in capsys.readouterr().out


def test_running_the_file_as_a_script_exits_with_the_mains_code(tmp_path, monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["lab_gate.py", "verdict", "--collected", str(tmp_path / "no"), "--allowed", str(tmp_path / "no"),
                                      "--junit", str(tmp_path / "no"), "--problems", str(tmp_path / "no"), "--pytest-rc", "0"])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == lg.CANNOT
