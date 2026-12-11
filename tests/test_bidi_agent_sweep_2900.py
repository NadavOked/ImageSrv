"""#2900 -- the agent's own list of number+unit sites in a Hebrew sentence (the shell's part of "no scan").

The console has its scan (tests/test_bidi_console_sweep_2900.py) and the GUI has its (tests/test_bidi_gui_sweep_2900.py); the agent's
strings (`agent/**/*.sh`) had none. A Hebrew sentence with "256GB" or "33 MB/s" inside, assembled as plain text and shown as it is
(the failure line, the bay's reason, the log the console prints), renders "GB 256" without a bidi isolate. Every non-comment line of the
agent's shell that has a Hebrew letter and a number+unit (`GB`, `MB/s`, `MiB`...) must carry an isolate -- U+2066 ... U+2069 written in
the string itself, as `agent/lib/gui/failscreen.sh` does, or built once with `printf '\342\201\246'` as `sr_pace_text` does -- or be listed in
BASELINE with the reason it is not a sentence read that way. BASELINE only shrinks: an entry that matches no line fails.

Negative control: the agent's shell back to main, this test kept -- the scan lists the sites this change isolates.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"
HEBREW = re.compile(r"[א-ת]")
NUMBER_UNIT = re.compile(r"(?:\}|\)|\d|%[sd])\s?(?:GB|MB/s|MB|GiB|MiB|TB|KB|Mbps|Gbps|Mb/s|MiB/s|GB/s)\b")
LRI, PDI = "\u2066", "\u2069"
ISOLATED = re.compile(re.escape(LRI) + "|" + re.escape(chr(92) + "342" + chr(92) + "201" + chr(92) + "246") + "|" + re.escape("$_sp_i"))

#: (file, text that is on the line, why it is not isolated). An entry that matches no line fails.
BASELINE: list[tuple[str, str, str]] = []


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
