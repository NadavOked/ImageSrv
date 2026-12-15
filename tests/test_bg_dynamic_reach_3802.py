"""#3802 item 2, the half the call-graph scan cannot see: a function whose NAME is stored in a variable and run as `"$VAR"`.

tests/test_bg_capture_reach_3802.py decides "is this function called from inside a `$( )`" by looking for its name as a word. A function
that is only ever run as `"${STALL_SRC_FN:-_stall_src}"` has no such word at the call, so the scan did not follow it -- and if it (or
what it calls) held an unmarked `( ... ) &` (tests/test_bg_scan_3802.py BASELINE), `$( )` would wait for the job (#3548, #3524).

What this file does, on the real `agent/`:
* finds every variable that holds a function name (`VAR=fn`, `VAR="fn"`, `${VAR:-fn}`) AND is run as a command somewhere; DISPATCH is
  that table, exact -- a new stored-name call fails here until its values are written down;
* rewrites each such run (`"$VAR"` at a command position) into the plain names it can hold, and asks the reach scan again: no BASELINE
  function may be reached from a `$( )` through a stored name (the one that already was, `fail_show`, stays EXEMPT in test_bg_capture_reach_3802.py);
* the positive control: `chunk_stall_src`, called only through `STALL_SRC_FN` inside a capture (stall.sh), is reached with the rewrite and not
  without it -- so the rewrite is what adds the edge.

Not covered, said so: an `eval` that builds a name (the two in `agent/` read a positional / indirect variable, no function), a name passed in a
file, and an external program held in a variable (`"$BLKID"`, `"$PING"`: a path, not one of our functions). A name passed as a plain argument
(`attended "why" fn`, `capped_run fn`) is a word at the caller, which the scan already counts as a call from the caller's function.
"""

from __future__ import annotations

import re

import pytest

from test_bg_capture_reach_3802 import EXEMPT, FUNC_AT_LINE_START, agent_texts, baseline_functions, reached_from_captures

#: A command word starts after one of these. The same set the other scans use for "a call".
POSITION = r"(?:^|[;&|({]|\bthen\b|\bdo\b|\belse\b|\bif\b|\bwhile\b|\buntil\b|!)[ \t]*"

#: variable -> the function names it can hold, for the variables that are run as a command. Exact.
DISPATCH = {
    "CHUNK_FAIL": {"_chunk_fail_now", "fail_written_target"},       # chunkwatch.sh sets it; chunkrecv.sh: "${CHUNK_FAIL:-fail_written_target}"
    "STALL_SRC_FN": {"_stall_src", "chunk_stall_src"},              # chunkstall.sh sets it; stall.sh: $("${STALL_SRC_FN:-_stall_src}")
    "STALL_WHOLE_FN": {"_chunk_stall_whole"},                       # chunkstall.sh sets it; stall.sh: "$STALL_WHOLE_FN" "$_st_d"
    "STALL_DISK_FN": {"_chunk_stall_disk"},                         # chunkstall.sh sets it (#5206); stall.sh _stall_disk_seen: `"$STALL_DISK_FN" "$1" "$2" || rc=$?`, not in a capture
    "STALL_LOST_FN": {"_chunk_stall_lost"},                         # chunkstall.sh sets it (#5206); stall.sh: `if [ -n "${STALL_LOST_FN:-}" ] && "$STALL_LOST_FN" "$_sm"`, not in a capture
    "_restore_writer": {"restore_partition", "single_partition"},   # restore.sh run_restore: the pull's engine, set and run in one function
    "_sv_f": {"_wc_slow_why", "wv_slow_why"},                       # writecheck.sh write_speed_verdict (#3655): the brain's word when writeverdict.sh is loaded, else the comparison here
    "3": {"_rb_read"},                                               # readback.sh: "${3:-_rb_read}", the caller's function or the default
}


def function_names(texts: dict[str, str]) -> set[str]:
    return {m.group(1) for text in texts.values() for m in FUNC_AT_LINE_START.finditer(text)}


def invocation(var: str) -> re.Pattern[str]:
    """`"$VAR"`, `$VAR` or `"${VAR:-default}"` at a command position (group 1 is the word)."""
    return re.compile(POSITION + r"(\"?\$\{?" + re.escape(var) + r"(?::[-=][A-Za-z_][A-Za-z0-9_]*)?\}?\"?)(?=[ \t;&)]|$)", re.M)


def stored_names(texts: dict[str, str]) -> dict[str, set[str]]:
    """variable -> function names written into it (`VAR=fn`, `VAR="fn"`, `${VAR:-fn}`), every variable, run or not."""
    names = function_names(texts)
    if not names:
        return {}
    alt = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    assign = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)=[\"']?(" + alt + r")(?![A-Za-z0-9_\-])")
    default = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*|[0-9]):[-=](" + alt + r")\}")
    held: dict[str, set[str]] = {}
    for text in texts.values():
        for line in text.split("\n"):
            if line.lstrip().startswith("#"):
                continue
            for pattern in (assign, default):
                for m in pattern.finditer(line):
                    held.setdefault(m.group(1), set()).add(m.group(2))
    return held


def dispatch_table(texts: dict[str, str]) -> dict[str, set[str]]:
    """The part of stored_names whose variable is run as a command somewhere."""
    return {var: fns for var, fns in stored_names(texts).items() if any(invocation(var).search(t) for t in texts.values())}


def with_dispatch_edges(texts: dict[str, str], table: dict[str, set[str]]) -> dict[str, str]:
    """The same texts, each run of a stored name replaced by the plain names it can hold -- so `reached_from_captures` sees a call (same
    place, same `$( )` span, same enclosing function)."""
    out = {}
    for key, text in texts.items():
        for var, fns in table.items():
            text = invocation(var).sub(lambda m, fns=fns: m.group(0)[:m.start(1) - m.start(0)] + " ; ".join(sorted(fns)), text)
        out[key] = text
    return out


def test_the_stored_name_calls_are_the_known_list():
    seen = dispatch_table(agent_texts())
    assert seen == DISPATCH, (
        "a function name is stored in a variable and run as a command (#3802: the reach scan follows names, not variables). Write what it "
        "can hold in DISPATCH, and let test_no_baseline_function_is_reached_through_a_stored_name say whether a `( ... ) &` is behind it.\n"
        f"new: { {v: sorted(f) for v, f in seen.items() if DISPATCH.get(v) != f} }\n"
        f"gone: { {v: sorted(f) for v, f in DISPATCH.items() if seen.get(v) != f} }")


def test_no_baseline_function_is_reached_through_a_stored_name():
    texts = agent_texts()
    reached = reached_from_captures(with_dispatch_edges(texts, dispatch_table(texts)))
    open_ = {fn: reached[fn] for fn in baseline_functions() if fn in reached and fn not in EXEMPT}
    assert not open_, (
        "an unmarked `( ... ) &` sits in a function that a `$( )` reaches through a variable that holds its name (#3548, #3524). "
        "Start the job with `bg_detach_fds`, or -- with a reason that says why nothing waits -- add it to EXEMPT:\n"
        + "\n".join(f"  {fn}: {why}" for fn, why in sorted(open_.items())))


def test_the_rewrite_is_what_adds_the_edge():
    """The positive control on the real tree: stall.sh runs `chunk_stall_src` inside a capture only through STALL_SRC_FN."""
    texts = agent_texts()
    assert "chunk_stall_src" not in reached_from_captures(texts), "the plain scan already sees it: the control proves nothing"
    reached = reached_from_captures(with_dispatch_edges(texts, dispatch_table(texts)))
    assert "chunk_stall_src" in reached and "stall.sh" in reached["chunk_stall_src"], reached.get("chunk_stall_src")
    assert "_chunk_stall_whole" not in reached, "STALL_WHOLE_FN is run in an `if`, not inside a capture"


@pytest.mark.parametrize("text,table,want", [
    ("W=f\ng() {\n    x=$(\"$W\" a)\n}\nf() {\n    :\n}\n", {"W": {"f"}}, {"f"}),                 # stored, run inside a capture
    ("W=f\ng() {\n    x=$($W a)\n}\nf() {\n    :\n}\n", {"W": {"f"}}, {"f"}),                     # unquoted
    ("g() {\n    x=$(\"${W:-f}\" a)\n}\nf() {\n    :\n}\n", {"W": {"f"}}, {"f"}),               # a default is a value too
    ("W=f\ng() {\n    \"$W\" a\n}\nf() {\n    :\n}\n", {"W": {"f"}}, set()),                      # run outside a capture
    ("W=f\ng() {\n    x=$(echo \"$W\")\n}\nf() {\n    :\n}\n", {"W": {"f"}}, set()),              # an argument is not a run
    ("W=f\ng() {\n    x=$(h)\n}\nh() {\n    \"$W\"\n}\nf() {\n    :\n}\n", {"W": {"f"}}, {"h", "f"}),  # through another function
])
def test_the_rewrite(text, table, want):
    assert set(reached_from_captures(with_dispatch_edges({"t.sh": text}, table))) == want


@pytest.mark.parametrize("text,want", [
    ("W=f\n\"$W\" a\nf() {\n    :\n}\n", {"W": {"f"}}),
    ("g() {\n    \"${W:-f}\" a\n}\nf() {\n    :\n}\n", {"W": {"f"}}),
    ("g() {\n    \"${3:-f}\" a\n}\nf() {\n    :\n}\n", {"3": {"f"}}),
    ("W=f\necho \"$W\"\nf() {\n    :\n}\n", {}),                                                    # stored, never run
    ("W=\"not a function\"\n\"$W\" a\nf() {\n    :\n}\n", {}),                                     # holds no function of ours
    ("# W=f\n\"$W\" a\nf() {\n    :\n}\n", {}),                                                     # a comment is not a store
])
def test_the_dispatch_table(text, want):
    assert dispatch_table({"t.sh": text}) == want
