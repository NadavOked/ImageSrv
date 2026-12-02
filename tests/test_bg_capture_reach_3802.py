"""#3802 item 2/3: which of the unmarked `( ... ) &` sites can be reached from inside a `$( )`.

tests/test_bg_scan_3802.py keeps a list (BASELINE) of background subshells that do not start with `bg_detach_fds`. The list is
"nobody has shown it is captured", which is not "it is safe". This file turns the open half into a check, by the one thing a
static read can show: a function that holds such a site, and every function above it, is **called from inside a `$( )`**
somewhere in `agent/` (a literal `$( ... )` span, or a function that is itself reached that way).

* A BASELINE function the scan reaches from a capture must be marked (`bg_detach_fds` first) -- it is not on the list. Today the
  one such site is `_rs_read_mbps` (resume.sh: `_ru_r=$(_rs_read_mbps ...)`), and it is marked in this change.
* A BASELINE function the scan does not reach stays on the list, now with the evidence behind it: a new `$(fn)` call of one of them
  fails here, and the author decides (mark it, or say why not) instead of finding out from a hang on a machine.
* One reached site is exempt with its reason (EXEMPT): `fail_show`, whose only path from a capture ends in `die_local`, which reboots.

What the scan cannot see: calls through a variable (`$_fn`), `eval`, and `attended <text> <fn>` style callbacks. The ones that
matter here (`attended`/`gui_ask_choice`) name the function as a plain word, which the scan does match by name. A name inside a
string (`"write_check"` as a JSON key) is not a call.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from agentlib import agent_sources as agent_source_text
from native import requires_native
from test_agent import AGENT as AGENT_DIR, posix
from test_beeps_2067 import BUSYBOX, run_ash
from test_bg_scan_3802 import BASELINE, agent_sources, background_subshells
from test_gap_subshell_fd_3524 import AFTER, WAIT_GO, prelude

#: A BASELINE function the scan reaches from a capture and that stays unmarked -- with the reason.
EXEMPT = {
    "fail_show": "reached from a capture only through die_local (common.sh) -> fail_fatal -> fail_screen; die_local ends in `reboot -f`, "
                 "so nothing waits on the capture afterwards",
}

FUNC_AT_LINE_START = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\)\s*\{", re.M)
#: a word is a call when it follows whitespace, or one of `( { ; | & ! backtick` -- not a quote, a dot or a dash (a JSON key, a path)
BEFORE_CALL = r"(?<![^\s({;|&!`])"
AFTER_CALL = r"(?![A-Za-z0-9_\-])"


def capture_spans(text: str) -> list[tuple[int, int]]:
    """Offsets (start, end) of the body of every `$( ... )`, also the ones inside double quotes. `$(( ))` is arithmetic, not a capture."""
    spans: list[tuple[int, int]] = []
    stack: list[tuple[str, int]] = []
    n, i = len(text), 0
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
        elif c == "'":
            j = text.find("'", i + 1)
            i = n if j < 0 else j + 1
        elif c == '"':
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\":
                    i += 2
                elif text.startswith("$(", i) and not text.startswith("$((", i):
                    start, depth = i + 2, 1
                    i += 2
                    while i < n and depth:
                        depth += {"(": 1, ")": -1}.get(text[i], 0)
                        i += 1
                    spans.append((start, i - 1))
                else:
                    i += 1
            i += 1
        elif c == "#" and (i == 0 or text[i - 1] in " \t\n;|&("):
            j = text.find("\n", i)
            i = n if j < 0 else j
        elif text.startswith("$((", i):
            stack.append(("$((", i))
            i += 3
        elif text.startswith("$(", i):
            stack.append(("$(", i + 2))
            i += 2
        else:
            if c == "(":
                stack.append(("(", i))
            elif c == ")" and stack:
                kind, start = stack.pop()
                if kind == "$(":
                    spans.append((start, i))
            i += 1
    return spans


def reached_from_captures(texts: dict[str, str]) -> dict[str, str]:
    """function name -> one chain of evidence that it is called (directly or through other functions) from inside a `$( )`."""
    defs: dict[str, list[tuple[int, str]]] = {}
    names: set[str] = set()
    for key, text in texts.items():
        found = [(m.start(), m.group(1)) for m in FUNC_AT_LINE_START.finditer(text)]
        defs[key] = found
        names.update(name for _, name in found)
    if not names:
        return {}
    spans = {key: capture_spans(text) for key, text in texts.items()}
    word = re.compile(BEFORE_CALL + "(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + ")" + AFTER_CALL)
    calls: dict[str, list[tuple[str, int, bool, str | None]]] = {}
    for key, text in texts.items():
        for m in word.finditer(text):
            line_start = text.rfind("\n", 0, m.start()) + 1
            line_end = text.find("\n", m.start())
            line = text[line_start:len(text) if line_end < 0 else line_end]
            if re.match(rf"\s*{re.escape(m.group(1))}\(\)\s*\{{", line) or line.lstrip().startswith("#"):
                continue
            if re.search(r"\s#", line[:m.start() - line_start]):
                continue
            inside = any(s <= m.start() < e for s, e in spans[key])
            enclosing = None
            for start, name in defs[key]:
                if start <= m.start():
                    enclosing = name
                else:
                    break
            calls.setdefault(m.group(1), []).append((key, text.count("\n", 0, m.start()) + 1, inside, enclosing))
    reached: dict[str, str] = {}
    for fn, sites in calls.items():
        for key, line, inside, enclosing in sites:
            if inside and fn not in reached:
                reached[fn] = f"{key}:{line} `$( )` in {enclosing or 'top level'}"
    changed = True
    while changed:
        changed = False
        for fn, sites in calls.items():
            if fn in reached:
                continue
            for key, line, _inside, enclosing in sites:
                if enclosing and enclosing != fn and enclosing in reached:
                    reached[fn] = f"{key}:{line} called from {enclosing} <- {reached[enclosing]}"
                    changed = True
                    break
    return reached


def agent_texts() -> dict[str, str]:
    out = {path.as_posix(): path.read_text(encoding="utf-8", errors="replace") for path in agent_sources()}
    assert len(out) > 100, f"found {len(out)} agent shell files: the scan is looking in the wrong place"
    return out


def baseline_functions() -> dict[str, str]:
    """BASELINE function -> its file (relative to agent/)."""
    return {fn: rel for rel, fns in BASELINE.items() for fn in fns}


def test_a_baseline_site_reached_from_a_capture_is_exempt_with_a_reason():
    reached = reached_from_captures(agent_texts())
    open_ = {fn: reached[fn] for fn in baseline_functions() if fn in reached and fn not in EXEMPT}
    assert not open_, (
        "an unmarked `( ... ) &` sits in a function that is called from inside a `$( )` (#3548, #3524: `$( )` waits for the job). "
        "Start the job with `bg_detach_fds`, or -- with a reason that says why nothing waits -- add it to EXEMPT:\n"
        + "\n".join(f"  {fn} ({baseline_functions()[fn]}): {why}" for fn, why in sorted(open_.items())))


def test_an_exemption_is_still_a_reached_baseline_function():
    reached = reached_from_captures(agent_texts())
    stale = sorted(fn for fn in EXEMPT if fn not in baseline_functions() or fn not in reached)
    assert not stale, f"EXEMPT lists functions that are marked, gone or no longer reached from a capture: {stale}"


def test_the_marked_function_is_the_one_the_scan_finds():
    """The positive control of the scan on the real tree: `_rs_read_mbps` is reached from a capture, and starts its job marked."""
    reached = reached_from_captures(agent_texts())
    assert "_rs_read_mbps" in reached, "the scan lost the one site it exists to find (resume.sh: `$(_rs_read_mbps ...)`)"
    text = (Path(AGENT_DIR) / "lib/restore/resume.sh").read_text(encoding="utf-8")
    start = text.index("_rs_read_mbps() {")
    body = text[start:text.index("\n}\n", start)]
    assert [marked for _line, marked in background_subshells(body)] == [True], body


@pytest.mark.parametrize("text,want", [
    ("g() {\n    x=$(f arg)\n}\nf() {\n    :\n}\n", {"f"}),                                     # called inside a capture
    ("g() {\n    f arg\n}\nf() {\n    :\n}\n", set()),                                           # called outside one
    ("g() {\n    x=$(h)\n}\nh() {\n    f\n}\nf() {\n    :\n}\n", {"h", "f"}),                    # through another function
    ("g() {\n    x=$(( 1 + 2 ))\n    f\n}\nf() {\n    :\n}\n", set()),                           # arithmetic is not a capture
    ("g() {\n    x=\"$(f)\"\n}\nf() {\n    :\n}\n", {"f"}),                                      # a capture inside double quotes
    ("g() {\n    printf '{\"f\":1}' \"f\"\n    x=$(echo \"f\")\n}\nf() {\n    :\n}\n", set()),     # the name in a string is not a call
    ("g() {\n    x=$(echo hi)  # f here\n    f\n}\nf() {\n    :\n}\n", set()),                     # a comment is not a call
    ("g() {\n    x=$(attended \"why\" f)\n}\nf() {\n    :\n}\n", {"f"}),                           # a function passed by name to a caller
])
def test_the_scan(text, want):
    assert set(reached_from_captures({"t.sh": text})) == want


# --- the one site this change marks: a capture must come back while the probe's pipeline is still running ----------

JOB = ': > "$RUN_DIR/job.started"; ' + WAIT_GO + ': > "$RUN_DIR/job.finished"'


@requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")
def test_the_resume_probe_does_not_hold_the_capture(tmp_path):
    """`resume_round` reads `$(_rs_read_mbps D)`. When the probe overruns RESUME_PROBE_S the function kills the job's subshell; the
    pipeline it started (dd | fanout) lives on. Inside a capture with a redirected call (`fn >&2` parks the capture's pipe on
    fd 10+) the pipeline children hold it: `$( )` came back only when the stuck `fanout` ended."""
    out = run_ash(
        prelude(tmp_path) + f'. {posix(AGENT_DIR)}/lib/core/common.sh; ' + agent_source_text("bgfds", "resume")
        + f"DEVROOT={posix(tmp_path)!r}/dev; RESUME_PROBE_MIB=4; RESUME_PROBE_S=1; dd() {{ :; }}; "
        + f"fanout() {{ {JOB}; }}; " + r'''
f() { _rs_read_mbps sda >&2; echo list; }
out=$(f); echo "capture=$out"
''' + AFTER % {"started": "job.started", "finished": "job.finished"}, timeout=60)
    assert "capture=list" in out, out
    assert "started=yes" in out, "the probe pipeline never started -- the room is not the call\n" + out
    assert "finished_when_capture_returned=no" in out, (
        "`$( )` came back only after the probe's pipeline ended: it held the capture open\n" + out)
