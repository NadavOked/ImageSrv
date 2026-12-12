"""#5432 -- a test that builds a user namespace of its own must be able to, on the CI runner.

ubuntu-24.04 carries `kernel.apparmor_restrict_unprivileged_userns=1`: AppArmor refuses `unshare -U` to a process
without privileges. The tests that open a namespace of their own (the socket half of `test_netwatch_neg_5168.py`,
`test_uevent_neg_5168.py`, `test_lldpsniff_neg_5168.py`) cannot run there. Under `IMAGESRV_REQUIRE_NATIVE=1` a
capability they declare missing is a failure by name, not a skip -- so they would be red, and the mutations they
kill unguarded, until the runner allows it.

`tools/ci/allow_userns.sh` is the step in the workflows that run the suite under that flag. What this file holds:

* the script, with `sudo`, `sysctl` and `unshare` replaced by stubs: it sets the knob only when it is not 0, it
  READS IT BACK (a `sysctl -w` that exits 0 and changes nothing is not the evidence), it says so when the kernel
  has no such knob, and its last word is `unshare -Urnm true`, which fails the step when the tests could not run;
* each workflow job that sets `IMAGESRV_REQUIRE_NATIVE` and runs pytest calls the script BEFORE the first pytest;
* a canary that fails by name, with the knob in the message, when this runner cannot make a namespace.

Negative control (the PR body): the read-back removed, the final `unshare` removed, the `[ "$before" != "0" ]`
guard removed, and the call removed from each workflow -- each makes one of these tests fail.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "ci" / "allow_userns.sh"
WORKFLOWS = REPO / ".github" / "workflows"
CALL = "sh tools/ci/allow_userns.sh"

#: the workflows that run the suite with IMAGESRV_REQUIRE_NATIVE=1 (the others say a missing tool is a skip)
SUITE_WORKFLOWS = ("tests.yml", "nightly.yml", "c-hardening.yml")

SUDO = '#!/bin/sh\necho "sudo $*" >> "$FAKE_LOG"\nexec "$@"\n'
SYSCTL = """#!/bin/sh
echo "sysctl $*" >> "$FAKE_LOG"
[ "${FAKE_SYSCTL_RC:-0}" = 0 ] || exit "$FAKE_SYSCTL_RC"
[ "${FAKE_SYSCTL_APPLIES:-1}" = 1 ] && printf '0\\n' > "$IMAGESRV_USERNS_KNOB"
exit 0
"""
UNSHARE = '#!/bin/sh\necho "unshare $*" >> "$FAKE_LOG"\nexit "${FAKE_UNSHARE_RC:-0}"\n'

needs_sh = requires_native(("sh", shutil.which("sh")), posix=True, why="the CI step is a POSIX sh script")


def _run(tmp_path: Path, knob: str | None, **env: str) -> tuple[subprocess.CompletedProcess, list[str], str | None]:
    """The script with stubs in front of PATH. Returns (result, the calls the stubs saw, the knob afterwards)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, body in (("sudo", SUDO), ("sysctl", SYSCTL), ("unshare", UNSHARE)):
        (bindir / name).write_text(body, encoding="utf-8", newline="\n")
        (bindir / name).chmod(0o755)
    knob_file = tmp_path / "knob"
    if knob is not None:
        knob_file.write_text(knob + "\n", encoding="utf-8")
    log = tmp_path / "calls.log"
    log.write_text("", encoding="utf-8")
    full = {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin", "IMAGESRV_USERNS_KNOB": str(knob_file), "FAKE_LOG": str(log), **env}
    done = subprocess.run(["sh", str(SCRIPT)], capture_output=True, text=True, timeout=60, env=full, stdin=subprocess.DEVNULL)
    after = knob_file.read_text(encoding="utf-8").strip() if knob_file.exists() else None
    return done, log.read_text(encoding="utf-8").splitlines(), after


@needs_sh
def test_a_restricted_runner_gets_the_knob_set_and_read_back_and_the_unshare_run(tmp_path):
    done, calls, after = _run(tmp_path, "1")
    assert done.returncode == 0, done.stderr
    assert calls == ["sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0", "sysctl -w kernel.apparmor_restrict_unprivileged_userns=0",
                     "unshare -Urnm true"]
    assert after == "0"
    assert "is 1" in done.stdout and "set to 0 (read back)" in done.stdout


@needs_sh
def test_a_runner_that_already_allows_it_is_left_alone(tmp_path):
    done, calls, after = _run(tmp_path, "0")
    assert done.returncode == 0, done.stderr
    assert calls == ["unshare -Urnm true"] and after == "0"                      # no sudo when there is nothing to change


@needs_sh
def test_a_sysctl_that_exits_0_and_changes_nothing_is_a_failure(tmp_path):
    done, calls, after = _run(tmp_path, "1", FAKE_SYSCTL_APPLIES="0")
    assert done.returncode != 0
    assert "still '1'" in done.stderr
    assert "unshare -Urnm true" not in calls                                     # it stopped at the evidence that was missing
    assert after == "1"


@needs_sh
def test_a_failing_sysctl_stops_the_step(tmp_path):
    done, calls, _ = _run(tmp_path, "1", FAKE_SYSCTL_RC="1")
    assert done.returncode != 0
    assert "unshare -Urnm true" not in calls


@needs_sh
def test_a_kernel_without_the_knob_says_so_and_still_has_to_unshare(tmp_path):
    done, calls, after = _run(tmp_path, None)
    assert done.returncode == 0, done.stderr
    assert "does not exist" in done.stdout and after is None
    assert calls == ["unshare -Urnm true"]                                       # nothing to set, so no sudo and no sysctl


@needs_sh
@pytest.mark.parametrize("knob", ["1", "0", None])
def test_an_unshare_that_fails_fails_the_step_whatever_the_knob_says(tmp_path, knob):
    done, calls, _ = _run(tmp_path, knob, FAKE_UNSHARE_RC="1")
    assert done.returncode != 0
    assert "unshare -Urnm true" in calls and "cannot run here" in done.stderr


def _jobs(text: str) -> list[str]:
    """The text of each job (a two-space-indented key under `jobs:`)."""
    return [job for job in re.split(r"(?m)^(?=  [A-Za-z0-9_-]+:[ \t]*$)", text)]


def _suite_jobs(name: str) -> list[str]:
    return [job for job in _jobs((WORKFLOWS / name).read_text(encoding="utf-8"))
            if 'IMAGESRV_REQUIRE_NATIVE: "1"' in job and "python -m pytest" in job]


@pytest.mark.parametrize("name", SUITE_WORKFLOWS)
def test_each_suite_job_allows_user_namespaces_before_the_first_pytest(name):
    jobs = _suite_jobs(name)
    assert jobs, f"{name}: no job with IMAGESRV_REQUIRE_NATIVE and pytest -- the derivation broke, or the job moved"
    for job in jobs:
        lines = [line for line in job.splitlines() if not line.lstrip().startswith("#")]
        calls = [i for i, line in enumerate(lines) if CALL in line]
        runs = [i for i, line in enumerate(lines) if "python -m pytest" in line]
        assert calls, f"{name}: a job runs pytest under IMAGESRV_REQUIRE_NATIVE and never runs `{CALL}`"
        assert calls[0] < runs[0], f"{name}: `{CALL}` comes after the first pytest"


def test_every_workflow_that_sets_the_flag_and_runs_pytest_is_in_the_list():
    found = sorted(p.name for p in WORKFLOWS.glob("*.yml") if _suite_jobs(p.name))
    assert found == sorted(SUITE_WORKFLOWS), f"a workflow now runs pytest under IMAGESRV_REQUIRE_NATIVE and is not named here: {found}"


def _can_unshare() -> bool:
    if os.name == "nt" or not shutil.which("unshare"):
        return False
    return subprocess.run(["unshare", "-Urnm", "true"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL).returncode == 0


#: not a skip where it matters: with IMAGESRV_REQUIRE_NATIVE=1 (every suite workflow) a False here is a failure by this name
canary = requires_native(("unshare -Urnm true (user namespaces for an unprivileged process; on Ubuntu 24.04 "
                          "kernel.apparmor_restrict_unprivileged_userns must be 0 -- tools/ci/allow_userns.sh)", _can_unshare()),
                         posix=True)


@canary
def test_this_runner_lets_an_unprivileged_test_make_a_user_namespace():
    """The reason the step exists: the namespace tests of #5399 and #5400 need exactly this command."""
    assert _can_unshare()
