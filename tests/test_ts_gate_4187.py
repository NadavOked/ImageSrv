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


def test_no_baseline_key_names_a_symbol_its_file_no_longer_mentions():
    """A "Cannot find name 'X'" key whose file never mentions X can no longer be produced by tsc, so it is a dead key:
    it keeps an allowance (its count) that would let the same finding come back unseen. #4307 removed `stopBranchPolling`
    from console.js and the key stayed (#4187, 06/12 finding 3). Needs no tsc: the file and the name are both on disk."""
    dead = []
    for name, code, message in gate.load(BASELINE):
        found = re.match(r"Cannot find name '([^']+)'", message)
        if not found:
            continue
        source = (ROOT / name).read_text(encoding="utf-8")
        if not re.search(r"(?<![\w$])" + re.escape(found[1]) + r"(?![\w$])", source):
            dead.append(f"{name} {code} {found[1]}")
    assert dead == [], f"baseline keys for a name the file does not contain (shrink with `ts_gate.py update`): {dead}"


def test_find_tsc_falls_back_to_the_testrunners_pinned_install_after_env_and_path(monkeypatch, tmp_path):
    """#4903: tr1 has tsc 5.6.3 under /work/tools but not on the workers' PATH, so the two real-tsc tests skipped and
    IMAGESRV_REQUIRE_NATIVE made every run of this file rc=1. The install is found last; env and PATH still win, and a
    path that is not an executable file is not an answer (None, so the test skips by name, not a pass)."""
    pinned = tmp_path / "tsc"
    pinned.write_text("#!/bin/sh\n", encoding="utf-8")
    pinned.chmod(0o755)
    monkeypatch.delenv("IMAGESRV_TSC", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(gate, "TESTRUNNER_TSC", str(pinned), raising=False)
    assert gate.find_tsc(None) == str(pinned)
    assert gate.find_tsc("explicit-tsc") == "explicit-tsc"
    monkeypatch.setenv("IMAGESRV_TSC", "from-env")
    assert gate.find_tsc(None) == "from-env"
    monkeypatch.delenv("IMAGESRV_TSC")
    monkeypatch.setattr(gate, "TESTRUNNER_TSC", str(tmp_path / "nowhere" / "tsc"), raising=False)
    assert gate.find_tsc(None) is None


def test_the_console_on_main_has_no_finding_outside_the_baseline():
    tsc = gate.find_tsc(None)
    if not tsc:
        pytest.skip("tsc is not installed: the console's types were NOT CHECKED (#4187; set IMAGESRV_TSC or put tsc on PATH)")
    assert gate.main(["check"]) == 0


@pytest.mark.parametrize("workflow", ["tests.yml", "nightly.yml"])
def test_the_ci_installs_the_tsc_version_the_baseline_is_for_and_names_it_in_imagesrv_tsc(workflow):
    """On 01/12 the runner's own tsc was 7.0.2 and the baseline is for 5.6.3, so the public gate was red with
    CANNOT VERIFY. The workflow reads the version from the gate (one source) and points IMAGESRV_TSC at that install."""
    wf = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    step = wf.split("- name: tsc pin (#4187)", 1)[1].split("\n      - ", 1)[0] if "- name: tsc pin (#4187)" in wf else ""
    assert "npm ci" in step and "package-lock.json" in step     # from the lock (#4197), not `npm install typescript@$v`
    assert 'IMAGESRV_TSC=$RUNNER_TEMP/tsc/node_modules/.bin/tsc' in step and "GITHUB_ENV" in step
    m = re.search(r"^TSC_VERSION = \"(.*)\"$", GATE.read_text(encoding="utf-8"), re.M)
    assert m and m[1] == gate.TSC_VERSION                          # what the step's sed reads is the gate's version
    assert "TSC_VERSION" in step


# --- step 2: the types file --------------------------------------------------------------------------------------

def test_tsc_is_given_the_types_file_and_a_run_without_it_is_cannot_verify(monkeypatch, tmp_path, capsys):
    """`getElementById` and `querySelector` are typed `any` in `console-dom.d.ts` (131 of the first 247 findings were "Property X
    does not exist on type Element" off them). tsc must READ that file, and a run whose file is missing judges other types."""
    cmds = []

    class Done:
        returncode, stdout, stderr = 0, "Version 5.6.3", ""

    monkeypatch.setattr(gate.subprocess, "run", lambda cmd, **kw: cmds.append(cmd) or Done())
    gate.run_tsc("tsc", ["server/static/console.js"])
    assert gate.AMBIENT and all((ROOT / p).is_file() for p in gate.AMBIENT), gate.AMBIENT
    assert any(all(p in cmd for p in gate.AMBIENT) for cmd in cmds), cmds         # the checking run (not `--version`) reads it
    monkeypatch.setattr(gate, "AMBIENT", ["nowhere/console-dom.d.ts"])
    monkeypatch.setattr(gate, "find_tsc", lambda explicit: "tsc")
    assert gate.main(["check", "--baseline", str(tmp_path / "none.txt")]) == 2
    assert "types file" in capsys.readouterr().out


def test_the_types_file_is_what_removes_the_element_findings():
    """Real tsc: the same snippet is a TS2339 without the types file and clean with it (skipped, and said so, without tsc)."""
    import subprocess
    import tempfile
    tsc = gate.find_tsc(None)
    if not tsc:
        pytest.skip("tsc is not installed: the types file was NOT CHECKED (#4187; set IMAGESRV_TSC or put tsc on PATH)")
    with tempfile.TemporaryDirectory() as tmp:
        snippet = Path(tmp) / "snippet.js"
        snippet.write_text('// @ts-check\nconst box = document.getElementById("a");\nbox.value = "x";\nconst b = document.querySelector("#b");\nb.dataset.k = "1";\n',
                           encoding="utf-8")

        def run(*extra):
            return subprocess.run([tsc, *gate.FLAGS, str(snippet), *extra], capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, cwd=ROOT)
        bare = run()
        assert "TS2339" in bare.stdout + bare.stderr, bare.stdout        # without it: the findings the baseline was full of
        typed = run(*gate.AMBIENT)
        assert typed.returncode == 0, typed.stdout + typed.stderr          # with it: none


CONSOLE = ROOT / "server" / "static" / "console.js"


def test_console_js_is_checked_by_tsc_and_has_nothing_left_in_the_baseline():
    """#4187 step 1: console.js carries ``// @ts-check`` and not one of its findings is parked in the baseline."""
    first = CONSOLE.read_text(encoding="utf-8").split("\n", 1)[0].strip()
    assert first == "// @ts-check", first                      # the opt-in comes before any code, so tsc honours it
    keys = gate.load(BASELINE)
    left = sorted(k for k in keys if k[0] == "server/static/console.js")
    assert left == [], left


def test_every_ts_ignore_in_console_js_says_why():
    """A silenced finding without a reason is the swallowed error principle 5 forbids: ``@ts-ignore -- #4187: <why>``."""
    bad = [f"{n}: {ln.strip()}" for n, ln in enumerate(CONSOLE.read_text(encoding="utf-8").split("\n"), 1)
           if "@ts-ignore" in ln and not re.search(r"@ts-ignore -- #4187: \S", ln)]
    assert bad == [], bad
