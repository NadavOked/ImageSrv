"""#4710 (follow-up to #3802, #3548, #3524): the background jobs that are a simple command (`cmd ... &`), not a `( ... ) &`.

tests/test_bg_scan_3802.py looks only at `( ... ) &`. The same mechanism holds for any job started inside a function that a `$( )` calls: a
redirected call (`fn >&2`) parks the capture's pipe on fd 10+, the job inherits it, and `$( )` reads to EOF. `bg_detach_fds` cannot be the first
command of a simple command, so those sites had neither the helper nor a test.

What this file does, on the real `agent/`:
* SIMPLE_BASELINE: every line that ends a simple background command (or a `{ ...; } &` group), exact, per file and function. A new one fails;
  one that went away (or became a marked `( bg_detach_fds; ... ) &`) must leave the list, so it only shrinks. It is a list of "nobody has
  shown it is captured", not of "safe".
* the call-graph scan of test_bg_capture_reach_3802 asks which of those functions a `$( )` reaches. Each one it reaches is written down in
  EXEMPT with the measurement behind the reason (below), or it fails here.

Measured on busybox ash 1.37 (the agent's shell), 03/12:
* a job that `exec`s an external program does NOT keep the parked fd: ash marks it close-on-exec. So a stuck external (smartctl in state D) never
  held a capture; only SHELL code that stays alive does -- a function job's own children that outlive its kill.
* `capped_run` ran its command as a function job (`_probe_fresh`, `lc_inv_disk`): a shell child left behind by the kill held `$( )` until it ended.
  Fixed here: the job starts with `bg_detach_fds` (waits.sh), and `capped_run` is no longer a simple site.
* `_lc_pcl_measure` kills the job and `wait`s for it in the same function: nothing outlives the call, so there is nothing for `$( )` to hold.
* `drawer_answers`: the group's pid is what `wait_pid` kills at the ceiling; its child is an exec'd `dd`, which does not hold the fd.
* `fail_show`: reached from a capture only through `die_local`, which ends in `reboot -f` (the same reason as in test_bg_capture_reach_3802).

Not covered, said so: whether the real callers of `capped_run` sit under a `fn >&2` inside a capture (not shown; the mechanism is), calls through a
stored name (test_bg_dynamic_reach_3802 does that for `( ... ) &`), and a line that continues a multi-line command ending in `&`.
"""

from __future__ import annotations

import re

import pytest

from native import requires_native
from test_agent import AGENT as AGENT_DIR, posix
from test_beeps_2067 import BUSYBOX, run_ash
from test_bg_capture_reach_3802 import agent_texts, reached_from_captures
from test_bg_scan_3802 import AGENT, agent_sources, enclosing_function
from test_gap_subshell_fd_3524 import AFTER, WAIT_GO, prelude

#: file (relative to agent/) -> function -> number of simple background lines. Exact; it only shrinks.
SIMPLE_BASELINE = {
    "imagesrv-agent": {"do_restore_drawers": 1, "do_restore": 1},
    "lib/capture/directchunk.sh": {"direct_chunk_pass": 1},
    "lib/capture/directsend.sh": {"direct_send_task": 1},
    "lib/capture/directserve.sh": {"direct_chunk_targeted": 1, "direct_serve_start": 1},
    "lib/core/hold.sh": {"hold_unheard": 1},
    "lib/core/idle.sh": {"end_failed_round": 1},
    "lib/core/installer_boot.sh": {"installer_dhcp_all": 1},
    "lib/core/monitor.sh": {"_monitor_spawn": 1},
    "lib/core/task.sh": {"do_task": 1},
    "lib/core/watchdog.sh": {"watchdog_start": 1},
    "lib/gui/failscreen.sh": {"fail_show": 1},
    "lib/gui/guibridge.sh": {"gui_main": 1},
    "lib/gui/guiearly.sh": {"gui_early_boot": 1},
    "lib/gui/guiparent.sh": {"gui_keep": 1, "gui_parent": 1},
    "lib/hw/diskuevent.sh": {"disk_uevent_start": 1},
    "lib/hw/diskused.sh": {"disk_used_records": 1},
    "lib/hw/netwatch.sh": {"netwatch_idle_start": 1},
    "lib/localclone/lccopy.sh": {"_lc_target_pipeline": 1, "lc_stream": 2},
    "lib/localclone/lcraw.sh": {"lc_rescue_retry": 1},
    "lib/localclone/lcsize.sh": {"_lc_pcl_measure": 1},
    "lib/restore/chunkfeed.sh": {"chunk_feed_start": 1},
    "lib/restore/chunkfetch.sh": {"_chunk_fetch": 1},
    "lib/restore/chunkrecv.sh": {"chunk_partition_drawers": 1},
    "lib/restore/chunksingle.sh": {"single_partition": 1},
    "lib/restore/chunkwatch.sh": {"_chunk_fail_now": 1, "chunk_watch_start": 1},
    "lib/restore/drawerback.sh": {"drawer_answers": 1},
    "lib/restore/drawerfill.sh": {"_fl_live": 1},
    "lib/restore/drawerplug.sh": {"drawer_plug_listen": 1},
    "lib/restore/neighborfill.sh": {"_nf_serve": 1, "neighborfill_run": 1},
    "lib/restore/peerfill.sh": {"_peer_serve_one": 1},
    "lib/restore/readback.sh": {"_rb_start": 1},
    "lib/restore/restore.sh": {"restore_partition": 1},
    "lib/restore/single_restore.sh": {"single_restore_run": 1},
}

#: A SIMPLE_BASELINE function the scan reaches from a capture -- with the reason nothing waits on its job.
EXEMPT = {
    "fail_show": "reached from a capture only through die_local -> fail_fatal -> fail_screen; die_local ends in `reboot -f`, so nothing "
                 "waits on the capture afterwards",
    "_lc_pcl_measure": "it kills the job and `wait`s for it before it returns: nothing outlives the call "
                       "(test_lc_pcl_measure_leaves_nothing_behind_inside_a_capture)",
    "drawer_answers": "`wait_pid` kills the group's pid at the ceiling and the group's child is an exec'd external `dd`, which does not inherit "
                      "the parked fd (test_a_stuck_dd_in_drawer_answers_does_not_hold_the_capture)",
}

END_AMP = re.compile(r"(?<![&|>])&\s*(?:#.*)?$")
CASE_HEAD = re.compile(r"^\s*\(?[^\s()]+(?:\|[^\s()]+)*\)\s*")
TRAILING_REDIRECTS = re.compile(r"(?:\s+\d*[<>]{1,2}&?\s*\S+)*\s*$")


def _plain(line: str) -> str:
    """The line without quoted text and without `$( )` bodies, so what is left is the shape of the command."""
    line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
    line = re.sub(r"'[^']*'", "''", line)
    while True:
        shorter = re.sub(r"\$\([^()]*\)", "", line)
        if shorter == line:
            return line
        line = shorter


def simple_background_lines(text: str) -> list[int]:
    """Line numbers (1-based) of every line that ends a background job that is NOT a `( ... ) &`: a simple command, a pipeline or a `{ ...; } &`.

    A line-based scan: it ends in a single `&` (not `&&`, `>&`, `|&`), is not a comment, and what stands before the `&` does not close a
    subshell (those are tests/test_bg_scan_3802.py's). A `case` pattern in front of the command is skipped."""
    found = []
    for number, raw in enumerate(text.split("\n"), 1):
        line = _plain(raw)
        if line.lstrip().startswith("#") or not END_AMP.search(line):
            continue
        head = CASE_HEAD.match(line)
        if head:
            line = line[head.end():]
        body = TRAILING_REDIRECTS.sub("", END_AMP.sub("", line))
        if line.lstrip().startswith("(") or body.rstrip().endswith(")") or body.count(")") > body.count("("):
            continue
        found.append(number)
    return found


def simple_sites() -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for path in agent_sources():
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
        for number in simple_background_lines("\n".join(lines)):
            slot = out.setdefault(path.relative_to(AGENT).as_posix(), {})
            fn = enclosing_function(lines, number)
            slot[fn] = slot.get(fn, 0) + 1
    return out


def test_every_simple_background_command_is_listed():
    seen = simple_sites()
    new = {f: {fn: c - SIMPLE_BASELINE.get(f, {}).get(fn, 0) for fn, c in fns.items() if c > SIMPLE_BASELINE.get(f, {}).get(fn, 0)}
           for f, fns in seen.items()}
    new = {f: fns for f, fns in new.items() if fns}
    assert not new, (
        "a simple background command (`cmd ... &`) that is not in SIMPLE_BASELINE (#4710): started inside a function that a `$( )` calls, it "
        "holds the capture open (#3548, #3524). Wrap it as `( bg_detach_fds; cmd ... ) &`, or -- with proof it is never reached from a "
        "capture, or that nothing waits on it -- list it:\n"
        + "\n".join(f"  agent/{f}: {fn} (+{c})" for f, fns in sorted(new.items()) for fn, c in fns.items()))


def test_the_simple_baseline_only_shrinks():
    seen = simple_sites()
    stale = {f: {fn: c - seen.get(f, {}).get(fn, 0) for fn, c in fns.items() if c > seen.get(f, {}).get(fn, 0)}
             for f, fns in SIMPLE_BASELINE.items()}
    stale = {f: fns for f, fns in stale.items() if fns}
    assert not stale, (
        "SIMPLE_BASELINE lists sites that are gone or marked now: remove them, so the list stays the list of what is still unproven:\n"
        + "\n".join(f"  agent/{f}: {fn} (-{c})" for f, fns in sorted(stale.items()) for fn, c in fns.items()))


def test_a_simple_site_reached_from_a_capture_is_exempt_with_a_reason():
    reached = reached_from_captures(agent_texts())
    listed = {fn for fns in SIMPLE_BASELINE.values() for fn in fns}
    open_ = {fn: reached[fn] for fn in listed if fn in reached and fn not in EXEMPT}
    assert not open_, (
        "a simple background command sits in a function that is called from inside a `$( )` (#4710). Detach it, or add it to EXEMPT with the "
        "measurement that says nothing waits on it:\n" + "\n".join(f"  {fn}: {why}" for fn, why in sorted(open_.items())))
    stale = sorted(fn for fn in EXEMPT if fn not in listed or fn not in reached)
    assert not stale, f"EXEMPT lists functions that are marked, gone or no longer reached from a capture: {stale}"


def test_capped_run_is_no_longer_a_simple_site_and_the_agent_loads_bgfds_first():
    """The fix's premise: the job is a marked `( bg_detach_fds; ... ) &`, and the agent has bgfds.sh when waits.sh runs."""
    assert "capped_run" not in {fn for fns in simple_sites().values() for fn in fns}
    main = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    assert main.index('. "$LIB_DIR/bgfds.sh"') < main.index('. "$LIB_DIR/waits.sh"'), "waits.sh would load before bgfds.sh"


@pytest.mark.parametrize("text,want", [
    ("f() {\n    sleep 1 &\n}\n", [2]),
    ("f() {\n    cmd > /dev/null 2>&1 < /dev/null &\n}\n", [2]),
    ("f() {\n    cmd arg &   # a note\n}\n", [2]),
    ("f() {\n    { a; b; } &\n}\n", [2]),                                     # a brace group is a job too
    ("f() {\n    a | b > \"$x\" &\n}\n", [2]),                                  # a pipeline
    ("f() {\n    x=$(g) &\n}\n", [2]),                                         # the `)` is a capture, not a subshell
    ("f() {\n    case $a in\n        x|y) cmd &\n    esac\n}\n", [3]),          # a case pattern is not a subshell
    ("f() {\n    ( work ) &\n}\n", []),                                         # test_bg_scan_3802's
    ("f() {\n    ( work ) > /dev/null 2>&1 < /dev/null &\n}\n", []),
    ("f() {\n    ( bg_detach_fds; \"$@\" ) > \"$o\" 2>> \"$e\" < /dev/null &\n}\n", []),
    ("f() {\n    [ -d x ] || ( work \"$d\" ) &\n}\n", []),                      # a subshell after `||`
    ("f() {\n    (\n        work\n    ) &\n}\n", []),                           # a multi-line subshell closes on its own line
    ("f() {\n    a && b\n}\n", []),                                             # && is not &
    ("f() {\n    a 2>&1\n}\n", []),                                              # `>&` is a redirect
    ("f() {\n    echo \"a &\"\n}\n", []),                                       # inside quotes
    ("f() {\n    # cmd &\n}\n", []),                                             # a comment
])
def test_the_scanner(text, want):
    assert simple_background_lines(text) == want


# --- the behaviour: what a capture waits for -----------------------------------------------------------------------------------

native = requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")


def _libs(*names: str) -> str:
    return "".join(f". {posix(AGENT_DIR)}/lib/{name}.sh; " for name in names)


@native
def test_capped_run_does_not_hold_a_capture_open_when_its_job_leaves_shell_children_behind(tmp_path):
    """`capped_run` runs a function (`_probe_fresh`, `lc_inv_disk`) as its job. At the ceiling it kills the job's pid and does not wait
    (#1367); a shell child of that function lives on. Inside a capture with a redirected call (`fn >&2` parks the capture's pipe on fd 10+)
    that child held `$( )` until it ended."""
    out = run_ash(
        prelude(tmp_path) + _libs("core/common", "core/bgfds", "core/waits") + r'''
stuck() { ( : > "$RUN_DIR/job.started"; ''' + WAIT_GO + r''': > "$RUN_DIR/job.finished" ) & wait; }
f() { capped_run 1 "$RUN_DIR/out" stuck >&2; echo "list timed_out=$CAPPED_TIMED_OUT"; }
out=$(f); echo "capture=$out"
''' + AFTER % {"started": "job.started", "finished": "job.finished"}, timeout=60)
    assert "capture=list timed_out=1" in out, out
    assert "started=yes" in out, "the job never started -- the room is not the call\n" + out
    assert "finished_when_capture_returned=no" in out, (
        "`$( )` came back only after capped_run's job left behind by the kill ended: it held the capture open\n" + out)


@native
def test_capped_run_still_returns_the_exit_code_and_still_kills_a_command_that_overruns(tmp_path):
    """The guards, true before and after: a command that ends gives its own code and its output; one that overruns is killed by pid
    (the pid is the program: ash execs the last command of the job's subshell) and reported as timed out."""
    out = run_ash(
        prelude(tmp_path) + _libs("core/common", "core/bgfds", "core/waits") + r'''
capped_run 5 "$RUN_DIR/o1" sh -c 'echo hi; exit 3'; echo "rc=$? timed_out=$CAPPED_TIMED_OUT out=$(cat "$RUN_DIR/o1")"
capped_run 1 "$RUN_DIR/o2" sh -c 'echo $$ > "$RUN_DIR/pid"; exec sleep 30'; echo "rc2=$? timed_out2=$CAPPED_TIMED_OUT"
_t=0; while kill -0 "$(cat "$RUN_DIR/pid")" 2>/dev/null && [ "$_t" -lt 30 ]; do sleep 0.1; _t=$((_t+1)); done
kill -0 "$(cat "$RUN_DIR/pid")" 2>/dev/null && echo overrun=alive || echo overrun=dead
''', timeout=60)
    assert "rc=3 timed_out=0 out=hi" in out, out
    assert "timed_out2=1" in out and "rc2=" in out, out
    assert "overrun=dead" in out, "the command that overran was not killed by capped_run's pid\n" + out


def _fake_partclone(tmp_path):
    """An external `partclone.fake`: tells it measured, then stays until killed. Its pid is the program's (exec)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    script = bindir / "partclone.fake"
    script.write_text(
        '#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" = -L ] && log=$2; shift; done\necho $$ > "$RUN_DIR/pcl.pid"\n'
        'printf "Space in use:   1.00 MB = 256 Blocks\\nBlock size:      4096 Byte\\n" > "$log"\nexec sleep 60\n',
        encoding="utf-8", newline="\n")
    script.chmod(0o755)
    return bindir


@native
def test_lc_pcl_measure_leaves_nothing_behind_inside_a_capture(tmp_path):
    """EXEMPT's evidence for `_lc_pcl_measure`: called inside a capture with a redirected call (`> file` parks the capture's pipe), it returns the measured bytes and the
    partclone it started is gone when it returns -- there is no job left for the capture to wait on."""
    bindir = _fake_partclone(tmp_path)
    out = run_ash(
        prelude(tmp_path) + f'export PATH={posix(bindir)!r}:"$PATH"; LC_SIZE_MAX_S=20; '
        + _libs("core/common", "core/bgfds", "core/waits", "localclone/lcsize") + r'''
partclone_for_fs() { echo partclone.fake; }
f() { _lc_pcl_measure /dev/null ext4 "$RUN_DIR/p1" > "$RUN_DIR/m.out"; echo "list rc=$?"; }
x=$(f); echo "capture=$x measured=$(cat "$RUN_DIR/m.out")"
kill -0 "$(cat "$RUN_DIR/pcl.pid")" 2>/dev/null && echo partclone=alive || echo partclone=dead
''', timeout=60)
    assert "capture=list rc=0 measured=1048576" in out, out
    assert "partclone=dead" in out, "the partclone it started outlived _lc_pcl_measure\n" + out


@native
def test_a_stuck_dd_in_drawer_answers_does_not_hold_the_capture(tmp_path):
    """EXEMPT's evidence for `drawer_answers`: `dd` that does not come back (an external program standing in for a disk in state D). `wait_pid`
    gives up at the ceiling and kills the group's pid; inside `$( )` after `fn >&2` the capture returns then, not when `dd` ends."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    dd = bindir / "dd"
    dd.write_text('#!/bin/sh\n: > "$RUN_DIR/dd.started"\n' + WAIT_GO + ': > "$RUN_DIR/dd.finished"\n',
                  encoding="utf-8", newline="\n")
    dd.chmod(0o755)
    # The stand-in is reached through a function, not PATH: busybox-static (tr1, the initramfs) has FEATURE_SH_STANDALONE and runs
    # its own `dd` applet before anything on PATH -- the applet failed on the missing disk at once and the stand-in never started.
    out = run_ash(
        prelude(tmp_path) + f'DEVROOT={posix(tmp_path)!r}; CHUNK_DIR="$RUN_DIR"; WAIT_HELPER_S=1; '
        + _libs("core/common", "core/bgfds", "core/waits", "restore/drawerback")
        + f'dd() {{ {posix(dd)!r} "$@"; }}; ' + r'''
f() { drawer_answers sda >&2; echo "list rc=$?"; }
out=$(f); echo "capture=$out"
''' + AFTER % {"started": "dd.started", "finished": "dd.finished"}, timeout=60)
    assert "capture=list rc=1" in out, out
    assert "started=yes" in out, "dd never started -- the room is not the call\n" + out
    assert "finished_when_capture_returned=no" in out, "`$( )` came back only after dd ended: it held the capture open\n" + out
