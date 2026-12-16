"""#5452 (child of #5173) -- sitehooks.sh: `run_site_hooks`, the start hooks of a site/lab overlay (#1266).

Every `$SITE_HOOKS_DIR/*.sh` file runs once, in a subshell, in name order; each is named in the log before it runs; a hook that fails is named with its exit code and the next one still
runs; an absent directory is nothing; what a hook sets or where it exits never reaches the caller. Real function in bash on temp hooks; `log` records.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"


class Overlay:
    def __init__(self, tmp_path: Path):
        self.t = tmp_path
        self.dir = tmp_path / "hooks.d"
        self.dir.mkdir(parents=True)

    def hook(self, name: str, body: str) -> Path:
        p = self.dir / name
        p.write_text(body + "\n", encoding="utf-8", newline="\n")
        return p

    def run(self, post: str = "", pre: str = "", directory: str | None = None) -> tuple[int, str, list[str], str]:
        d = posix(self.dir) if directory is None else directory
        script = (f"SITE_HOOKS_DIR={d!r}; RUN_DIR={posix(self.t)!r}; IFACE=eth9; IP=10.1.2.3; {pre} log() {{ printf '%s\\n' \"$*\" >> {posix(self.t)}/log; }}; "
                  f". {posix(AGENT)}/lib/core/sitehooks.sh; run_site_hooks; echo \"rc=$?\"; {post}")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        f = self.t / "log"
        lines = f.read_text(encoding="utf-8").splitlines() if f.exists() else []
        out = proc.stdout
        before, _, rest = out.partition("rc=")
        rc_line, _, after = rest.partition("\n")
        return int(rc_line), before, lines, after


def test_the_hooks_run_in_name_order_each_named_in_the_log_before_it_runs(tmp_path):
    o = Overlay(tmp_path)
    for n in ("20-b.sh", "10-a.sh", "30-c.sh"):
        o.hook(n, f"echo ran-{n} >> {posix(tmp_path)}/order")
    rc, _, log, _ = o.run()
    assert rc == 0
    assert (tmp_path / "order").read_text(encoding="utf-8").split() == ["ran-10-a.sh", "ran-20-b.sh", "ran-30-c.sh"]
    assert log == [f"site hook: {posix(o.dir)}/{n}" for n in ("10-a.sh", "20-b.sh", "30-c.sh")]


def test_a_hook_sees_the_network_variables_and_the_log_function(tmp_path):
    o = Overlay(tmp_path)
    o.hook("a.sh", 'echo "$IFACE $IP $RUN_DIR" > "$RUN_DIR/seen"; log from-hook')
    rc, _, log, _ = o.run()
    assert (tmp_path / "seen").read_text(encoding="utf-8").strip() == f"eth9 10.1.2.3 {posix(tmp_path)}"
    assert log[-1] == "from-hook"


def test_a_failing_hook_is_named_with_its_exit_code_and_the_next_one_still_runs(tmp_path):
    o = Overlay(tmp_path)
    bad = o.hook("10-bad.sh", "exit 7")
    o.hook("20-good.sh", f"echo ok > {posix(tmp_path)}/second")
    rc, _, log, _ = o.run()
    assert rc == 0, "an overlay is an add-on: its failure does not fail the caller"
    assert (tmp_path / "second").exists()
    assert log == [f"site hook: {posix(bad)}", f"WARNING: site hook {posix(bad)} exited 7", f"site hook: {posix(o.dir)}/20-good.sh"]


@pytest.mark.parametrize("code", [1, 2, 127, 255])
def test_every_nonzero_exit_code_is_reported_as_it_is(tmp_path, code):
    o = Overlay(tmp_path)
    h = o.hook("a.sh", f"exit {code}")
    assert o.run()[2][-1] == f"WARNING: site hook {posix(h)} exited {code}"


def test_a_hook_that_exits_zero_or_just_ends_has_no_warning(tmp_path):
    o = Overlay(tmp_path)
    o.hook("a.sh", "exit 0")
    o.hook("b.sh", "true")
    o.hook("c.sh", "false; true")
    log = o.run()[2]
    assert [ln for ln in log if ln.startswith("WARNING")] == []


def test_a_hook_that_does_not_parse_is_a_failed_hook(tmp_path):
    o = Overlay(tmp_path)
    h = o.hook("a.sh", "if then fi (")
    rc, _, log, _ = o.run()
    assert rc == 0 and log[-1].startswith(f"WARNING: site hook {posix(h)} exited ") and not log[-1].endswith(" exited 0")


def test_what_a_hook_sets_or_where_it_exits_never_reaches_the_caller(tmp_path):
    o = Overlay(tmp_path)
    o.hook("a.sh", "LEAKED=yes; IP=changed; cd /; exit 3")
    rc, _, _, after = o.run(post='echo "LEAKED=${LEAKED-unset} IP=$IP"; pwd')
    assert rc == 0
    lines = after.splitlines()
    assert lines[0] == "LEAKED=unset IP=10.1.2.3"


def test_the_hook_files_are_sourced_not_executed(tmp_path):
    o = Overlay(tmp_path)
    p = o.hook("a.sh", f"echo \"$0\" > {posix(tmp_path)}/zero")      # no exec bit, no shebang
    o.run()
    assert (tmp_path / "zero").exists()


def test_only_files_ending_in_sh_run(tmp_path):
    o = Overlay(tmp_path)
    o.hook("a.txt", f"echo txt > {posix(tmp_path)}/ran")
    o.hook("b.sh.bak", f"echo bak > {posix(tmp_path)}/ran")
    o.hook("sh", f"echo sh > {posix(tmp_path)}/ran")
    rc, _, log, _ = o.run()
    assert rc == 0 and log == [] and not (tmp_path / "ran").exists()


def test_a_directory_named_like_a_hook_is_skipped(tmp_path):
    o = Overlay(tmp_path)
    (o.dir / "dir.sh").mkdir()
    o.hook("b.sh", "true")
    assert o.run()[2] == [f"site hook: {posix(o.dir)}/b.sh"]


@pytest.mark.parametrize("make", ["absent", "empty"])
def test_no_overlay_is_nothing_at_all(tmp_path, make):
    o = Overlay(tmp_path)
    rc, out, log, _ = o.run(directory=posix(tmp_path / "nowhere") if make == "absent" else None)
    assert (rc, out, log) == (0, "", [])


def test_the_directory_defaults_to_the_overlay_path_and_can_be_set(tmp_path):
    o = Overlay(tmp_path)
    script = f". {posix(AGENT)}/lib/core/sitehooks.sh; echo \"$SITE_HOOKS_DIR\"; SITE_HOOKS_DIR=/x; . {posix(AGENT)}/lib/core/sitehooks.sh; echo \"$SITE_HOOKS_DIR\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.splitlines() == ["/etc/imagesrv/hooks.d", "/x"]


def test_the_loop_variables_are_not_left_behind(tmp_path):
    o = Overlay(tmp_path)
    o.hook("a.sh", "exit 4")
    _, _, _, after = o.run(post='echo "hook=${_hook-unset} rc=${_rc-unset}"')
    assert after.strip() == "hook=unset rc=unset"


def test_the_loop_variables_of_a_caller_with_the_same_names_are_cleared_too(tmp_path):
    # the function owns these two names: it unsets them
    o = Overlay(tmp_path)
    o.hook("a.sh", "true")
    _, _, _, after = o.run(pre="_hook=mine; _rc=mine;", post='echo "${_hook-unset} ${_rc-unset}"')
    assert after.strip() == "unset unset"


def test_a_path_with_a_space_is_run_and_named_whole(tmp_path):
    o = Overlay(tmp_path)
    o.dir = tmp_path / "hooks d"
    o.dir.mkdir()
    h = o.hook("a b.sh", f"echo ok > {posix(tmp_path)}/spaced")
    rc, _, log, _ = o.run()
    assert (tmp_path / "spaced").exists() and log == [f"site hook: {posix(h)}"]
