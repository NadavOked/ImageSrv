"""#4187: tsc on the console's JavaScript, red only on a finding that is not in the baseline.

``.github/typecheck/ts_gate.py`` and ``ts-baseline.txt``, the way mypy_gate.py does it for server/ (14/11).
The gate's parser and comparison run on tsc output written here, with tsc itself replaced -- tsc is not a
requirement of the suite. The one test that needs the real tsc says so when it is not installed, and what it
did not check (principle 5), instead of passing.
"""

from __future__ import annotations

import importlib.util
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / ".github" / "typecheck" / "ts_gate.py"
BASELINE = ROOT / ".github" / "typecheck" / "ts-baseline.txt"

_spec = importlib.util.spec_from_file_location("ts_gate", GATE)
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

OUT = """server/static/console.js(170,22): error TS2339: Property 'focus' does not exist on type 'Element'.
server/static/console.js(188,88): error TS2339: Property 'focus' does not exist on type 'Element'.
server/static/branches.js(133,56): error TS2339: Property 'error' does not exist on type '{ a: any; }'.
  Property 'error' does not exist on type '{ b: any; }'.
server/static/console.js(2015,14): error TS2552: Cannot find name 'stopBranchPolling'. Did you mean 'stopBranchLivePolling'?
"""
FOCUS = ("server/static/console.js", "TS2339", "Property 'focus' does not exist on type 'Element'.")


def test_a_finding_is_the_file_the_code_and_the_first_line_of_the_message_without_the_line_number():
    keys, where, _ = gate.parse(OUT)
    assert keys[FOCUS] == 2                                       # the same finding twice is a count of two
    assert where[FOCUS] == ["server/static/console.js:170", "server/static/console.js:188"]
    assert ("server/static/branches.js", "TS2339", "Property 'error' does not exist on type '{ a: any; }'.") in keys
    assert sum(keys.values()) == 4                                 # the indented continuation line is not a finding


def _check(monkeypatch, tmp_path, *, out: str, base: Counter, rc: int = 2, version: str = "Version 5.6.3", tsc="tsc"):
    baseline = tmp_path / "baseline.txt"
    gate.save(baseline, base)
    monkeypatch.setattr(gate, "find_tsc", lambda explicit: tsc)
    monkeypatch.setattr(gate, "static_files", lambda: ["server/static/console.js"])
    monkeypatch.setattr(gate, "run_tsc", lambda tsc_path, files: (rc, out, version))
    return gate.main(["check", "--baseline", str(baseline)])


def test_a_finding_that_is_in_the_baseline_passes_and_a_new_one_fails(monkeypatch, tmp_path, capsys):
    keys, _, _ = gate.parse(OUT)
    assert _check(monkeypatch, tmp_path, out=OUT, base=keys) == 0
    assert _check(monkeypatch, tmp_path, out=OUT, base=Counter({k: n for k, n in keys.items() if k != FOCUS})) == 1
    assert "NEW (2)" in capsys.readouterr().out
    one_less = Counter(keys)
    one_less[FOCUS] -= 1                                           # a second copy of a known finding is new
    assert _check(monkeypatch, tmp_path, out=OUT, base=one_less) == 1


def test_a_fixed_finding_is_reported_and_does_not_fail(monkeypatch, tmp_path, capsys):
    keys, _, _ = gate.parse(OUT)
    fewer = "\n".join(line for line in OUT.splitlines() if "stopBranchPolling" not in line) + "\n"
    assert _check(monkeypatch, tmp_path, out=fewer, base=keys) == 0
    assert "baseline keys went down" in capsys.readouterr().out


@pytest.mark.parametrize("case", ["no tsc", "wrong version", "tsc failed to run", "clean exit with findings"])
def test_a_run_that_could_not_check_is_2_not_a_pass(monkeypatch, tmp_path, capsys, case):
    keys, _, _ = gate.parse(OUT)
    kwargs = {"no tsc": {"tsc": None, "out": OUT},
              "wrong version": {"version": "Version 5.9.0", "out": OUT},
              "tsc failed to run": {"rc": 1, "out": "error TS5023: Unknown compiler option\n"},
              "clean exit with findings": {"rc": 0, "out": OUT}}[case]
    assert _check(monkeypatch, tmp_path, base=keys, **kwargs) == 2
    assert "CANNOT VERIFY" in capsys.readouterr().out


def test_exit_2_with_no_parsed_finding_is_2_not_zero_findings(monkeypatch, tmp_path):
    assert _check(monkeypatch, tmp_path, out="something went wrong\n", base=Counter(), rc=2) == 2


def test_vendored_code_is_counted_but_not_judged(monkeypatch, tmp_path):
    vendor = "server/static/vendor/novnc/core/rfb.js(1,1): error TS2339: Property 'x' does not exist on type 'Y'.\n"
    keys, _, count = gate.parse(OUT + vendor)
    assert count == 1 and sum(keys.values()) == 4
    assert _check(monkeypatch, tmp_path, out=OUT + vendor, base=keys) == 0
    assert _check(monkeypatch, tmp_path, out=vendor, base=Counter(), rc=2) == 0     # a run that found only vendor findings did run


def test_a_clean_run_is_a_pass(monkeypatch, tmp_path):
    assert _check(monkeypatch, tmp_path, out="", base=Counter(), rc=0) == 0


def test_the_committed_baseline_is_in_the_gates_own_format_without_line_numbers():
    base = gate.load(BASELINE)
    assert base and sum(base.values()) > 0
    assert all(re.fullmatch(r"server/static/[\w.-]+\.js", f) and re.fullmatch(r"TS\d+", c) for f, c, _ in base)
    assert gate.TSC_VERSION in BASELINE.read_text(encoding="utf-8").splitlines()[0]


def test_the_console_on_main_has_no_finding_outside_the_baseline():
    tsc = gate.find_tsc(None)
    if not tsc:
        pytest.skip("tsc is not installed: the console's types were NOT CHECKED (#4187; set IMAGESRV_TSC or put tsc on PATH)")
    assert gate.main(["check"]) == 0
