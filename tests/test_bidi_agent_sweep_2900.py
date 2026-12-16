"""#2900 -- the agent's own list of number+unit sites in a Hebrew sentence (the shell's part of "no scan").

The console has its scan (tests/test_bidi_console_sweep_2900.py) and the GUI has its (tests/test_bidi_gui_sweep_2900.py); the agent's
strings (`agent/**/*.sh`) had none. A Hebrew sentence with "256GB" or "33 MB/s" inside, assembled as plain text and shown as it is
(the failure line, the bay's reason, the log the console prints), renders "GB 256" without a bidi isolate. Every non-comment line of the
agent's shell that has a Hebrew letter and a number+unit (`GB`, `MB/s`, `MiB`...) must carry an isolate -- U+2066 ... U+2069 written in
the string itself, as `agent/lib/gui/failscreen.sh` does, or built once with `printf '\342\201\246'` as `sr_pace_text` does -- or be listed in
BASELINE with the reason it is not a sentence read that way. BASELINE only shrinks: an entry that matches no line fails.

Negative control: the agent's shell back to main, this test kept -- the scan lists the sites this change isolates.

The scan above reads a literal number+unit on the line. A helper that PRINTS the amount (`lc_gb_short`, `_shrink_gb`: `printf "%d GB"`) and a Hebrew
line that interpolates it (`חסרים $(lc_gb_short ...)`) are two lines, and the first scan saw neither: on 16/12 the bay read "חסרים GB 12" and the capture's
error line read "(מחיצה 3 מ-GB 100.0 ל-GB 50.0)" -- #2900's own symptom, on `make png`. The helper scan below finds a one-line helper (a function, or a
`var=$(...)`) whose format ends in a unit and carries no isolate, and the Hebrew lines that use it. The helper's own printf is where the isolate belongs.
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"
HEBREW = re.compile(r"[א-ת]")
NUMBER_UNIT = re.compile(r"(?:\}|\)|\d|%[sd])\s?(?:GB|MB/s|MB|GiB|MiB|TB|KB|Mbps|Gbps|Mb/s|MiB/s|GB/s)\b")
LRI, PDI = "\u2066", "\u2069"
ISOLATED = re.compile(re.escape(LRI) + "|" + re.escape(chr(92) + "342" + chr(92) + "201" + chr(92) + "246") + "|" + re.escape("$_sp_i"))

#: (file, text that is on the line, why it is not isolated). An entry that matches no line fails.
BASELINE: list[tuple[str, str, str]] = []

UNIT = r"(?:GB|MB/s|MB|GiB|MiB|TB|KB|Mbps|Gbps)"
EMITS = re.compile(r"%[0-9.]*[dfsu] ?" + UNIT + r"\b")
DEFINES = re.compile(r"^\s*([A-Za-z_][A-Za-z_0-9]*)\(\)\s*\{|^\s*([A-Za-z_][A-Za-z_0-9]*)=\$\(")
#: (helper, file, why). The amount is isolated where it is DRAWN (lcbay.c lc_reason_text's prefix list, the console's ltrRuns) and not where it is made.
HELPER_BASELINE = [
    ("_lj_at", "lccopy.sh", "the failed drawer's reason: lc_reason_text isolates it after 'שגיאת כתיבה אחרי' / 'לאחר' / 'נכשלה אחרי', "
                            "and tests/drawer_error_he.test.cjs pins the line with its RLM"),
]


def agent_lines() -> list[tuple[str, int, str]]:
    out = []
    files = [p for p in sorted(AGENT.rglob("*")) if p.is_file() and (p.suffix == ".sh" or p.name in ("init", "imagesrv-agent"))]
    assert len(files) > 20, "the scan found no agent shell: it is not looking where the agent is"
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = line.strip()
            if text.startswith("#"):
                continue                                   # a comment line is not a sentence the operator reads
            code = line.split("   # ")[0]                  # the trailing comment is not either
            if HEBREW.search(code) and NUMBER_UNIT.search(code) and not ISOLATED.search(code):
                out.append((path.name, number, text))
    return out


def test_a_number_with_a_unit_in_a_hebrew_string_is_isolated_or_listed():
    open_ = [(f, n, t) for f, n, t in agent_lines() if not any(f == bf and part in t for bf, part, _ in BASELINE)]
    assert not open_, (
        "an agent string with a number+unit inside Hebrew and no bidi isolate (#2900: renders \"GB 12\"). Wrap the number and unit in "
        "U+2066..U+2069, or list it in BASELINE with the reason:\n" + "\n".join(f"  {f}:{n}: {t[:170]}" for f, n, t in open_))


def test_the_baseline_only_shrinks():
    lines = agent_lines()
    stale = [(f, p) for f, p, _ in BASELINE if not any(f == lf and p in t for lf, _, t in lines)]
    assert not stale, "BASELINE lists a site that is isolated now, or gone -- remove it:\n" + "\n".join(f"  {f}: {p}" for f, p in stale)


def test_the_scan_catches_a_broken_line():
    """The scan's own control (principle 5): a line it should list, and one it should not."""
    bad = f"echo \"יישארו רק 3.5 GB פנויים\""
    good = f"echo \"יישארו רק {LRI}3.5 GB{PDI} פנויים\""
    assert HEBREW.search(bad) and NUMBER_UNIT.search(bad) and not ISOLATED.search(bad)
    assert ISOLATED.search(good)


def test_the_scan_catches_a_printf_whose_number_comes_from_a_format():  # #4926
    """The number of a `printf` is `%s`/`%d`, not a digit: `printf 'פנויים %s MB' "$n"` is the same sentence and renders "MB 12"."""
    bad = "printf 'איטי — %s MB/s, מתחת לסף %s MB/s' \"$a\" \"$b\""
    glued = "printf 'פנימי · %sGB' \"$g\""
    good = f"printf 'פנויים {LRI}%s MB{PDI}' \"$n\""
    for line in (bad, glued):
        assert HEBREW.search(line) and NUMBER_UNIT.search(line) and not ISOLATED.search(line), line
    assert ISOLATED.search(good)


@functools.lru_cache(maxsize=None)
def agent_files() -> tuple[Path, ...]:
    return tuple(p for p in sorted(AGENT.rglob("*")) if p.is_file() and (p.suffix == ".sh" or p.name in ("init", "imagesrv-agent")))


@functools.lru_cache(maxsize=None)
def file_lines(path: Path) -> tuple[str, ...]:
    return tuple(path.read_text(encoding="utf-8").splitlines())


def amount_helpers() -> dict[str, list[tuple[str, int]]]:
    """name -> where: a one-line function or `var=$(...)` whose format prints number+unit and has no isolate."""
    made: dict[str, list[tuple[str, int]]] = {}
    for path in agent_files():
        for number, line in enumerate(file_lines(path), 1):
            code = line.split("   # ")[0]
            if line.strip().startswith("#") or HEBREW.search(code) or not EMITS.search(code) or ISOLATED.search(code):
                continue
            named = DEFINES.match(code)
            if named:
                made.setdefault(named.group(1) or named.group(2), []).append((path.name, number))
    return made


def helper_uses() -> list[tuple[str, str, int, str]]:
    uses = []
    made = amount_helpers()
    for name in made:
        call = re.compile(r"\$\(\s*" + name + r"\b|\$\{?" + name + r"\b")
        for path in agent_files():
            for number, line in enumerate(file_lines(path), 1):
                code = line.split("   # ")[0]
                if not line.strip().startswith("#") and HEBREW.search(code) and call.search(code) and not ISOLATED.search(code):
                    uses.append((name, path.name, number, line.strip()))
    return uses


def test_an_amount_made_by_a_helper_is_isolated_where_it_is_made():
    open_ = [u for u in helper_uses() if not any(u[0] == h and u[1] == f for h, f, _ in HELPER_BASELINE)]
    assert not open_, (
        "a helper prints number+unit with no isolate and a Hebrew line uses it (#2900: renders \"GB 12\"). Put U+2066..U+2069 in the helper's "
        "printf, or list it in HELPER_BASELINE with the painter that isolates it:\n"
        + "\n".join(f"  {n} -> {f}:{ln}: {t[:150]}" for n, f, ln, t in open_))


def test_the_helper_baseline_only_shrinks():
    used = {(n, f) for n, f, _, _ in helper_uses()}
    stale = [(h, f) for h, f, _ in HELPER_BASELINE if (h, f) not in used]
    assert not stale, "HELPER_BASELINE lists a helper that is isolated now, or no longer used in Hebrew:\n" + "\n".join(f"  {h} ({f})" for h, f in stale)


def _sh(script: str) -> str:
    done = subprocess.run(["sh", "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.mark.skipif(os.name == "nt", reason="runs the agent's POSIX sh and awk")
def test_the_missing_space_amount_comes_out_isolated():
    """`lc_gb_short`'s output goes into "לא נכנס: חסרים <amount> — לא נכתב": 12.5 GB short -> 13 GB, isolated."""
    text = (AGENT / "lib/localclone/localclone.sh").read_text(encoding="utf-8")
    helper = re.search(r"^lc_gb_short\(\) \{.*\}(?=\s*(?:#|$))", text, re.M)
    assert helper, "lc_gb_short is no longer one line: this test reads it as one"
    assert _sh(f"{helper.group(0)}\nlc_gb_short 12500000000 0") == f"{LRI}13 GB{PDI}"


@pytest.mark.skipif(os.name == "nt", reason="runs the agent's POSIX sh and awk")
@pytest.mark.parametrize("sink", ["discard", "upload"])
def test_the_shrink_question_isolates_each_amount_it_names(tmp_path, sink):
    """The question goes into the capture's error line ("הכיווץ לא אושר ... (<question>) — הקליטה בוטלה") and the console: "מחיצה 3 מ-100.0 GB ל-50.0 GB"."""
    plan = tmp_path / "plan"
    plan.write_text("3|g|u|1|2|100000000000|50000000000\n", newline="\n")
    out = _sh(f"export CAPTURE_SINK={sink}; . {(AGENT / 'lib/shrink/shrinkplan.sh').as_posix()}; shrink_question {plan.as_posix()}")
    assert f"מחיצה 3 מ-{LRI}100.0 GB{PDI} ל-{LRI}50.0 GB{PDI}" in out, out
