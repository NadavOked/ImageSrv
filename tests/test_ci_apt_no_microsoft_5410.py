"""#5410 -- no `apt-get update` on a GitHub-hosted runner before the Microsoft apt source is dropped.

On 12/12/2026 `packages.microsoft.com/ubuntu/24.04/prod` (a source the ubuntu-24.04 runner image ships) began to answer
403 -- "The repository ... is no longer signed" -- and every `apt-get update` exited 100 before a test ran: two whole
gate runs (~50 minutes each) lost. Nothing here installs from Microsoft, so `.github/apt/drop-microsoft.sh` removes the
source, by content and with proof, before each update.

Two guards:

* the SHAPE: every `apt-get update` in `.github/workflows/*.yml` has the script's call in the same step, after a
  checkout of the job (the script is a file of the repo). A job that runs in a `container:` is a clean distro image,
  with none of the runner's sources, and is exempt.
* the SCRIPT: it removes a file that names the host, whatever the file is called; keeps the others; and is red when
  something still names the host afterwards (principle 5: a removal that did nothing is not a success).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_agent import BASH, posix

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
SCRIPT = REPO / ".github" / "apt" / "drop-microsoft.sh"
CALL = "sh .github/apt/drop-microsoft.sh"
UPDATE = re.compile(r"\bapt(?:-get)? update\b")


def _updates(path: Path) -> list[tuple[int, bool, bool, bool]]:
    """(line, in a container job, the step calls the script, the job checked out before the step) per update."""
    lines = path.read_text(encoding="utf-8").splitlines()
    found, in_jobs, container, checked_out, step_at = [], False, False, False, 0
    for no, line in enumerate(lines):
        if line.startswith("jobs:"):
            in_jobs = True
        elif in_jobs and re.match(r"^  [A-Za-z0-9_-]+:\s*$", line):
            container, checked_out, step_at = False, False, no
        if re.match(r"^    container:", line):
            container = True
        if re.match(r"^      - ", line):
            step_at = no
        code = line.lstrip()
        if code.startswith("#"):
            continue
        if "actions/checkout" in line:
            checked_out = True
        if in_jobs and UPDATE.search(line):
            called = any(CALL in s and not s.lstrip().startswith("#") for s in lines[step_at:no])
            found.append((no + 1, container, called, checked_out))
    return found


def test_the_workflows_that_update_apt_were_found():
    """A scan that finds nothing is not a pass (principle 5): tests.yml updates apt on the runner today."""
    host = [(p.name, u) for p in sorted(WORKFLOWS.glob("*.yml")) for u in _updates(p) if not u[1]]
    assert any(name == "tests.yml" for name, _ in host), host
    assert len(host) >= 9, host


def test_every_apt_update_on_the_runner_drops_the_microsoft_source_first():
    bad = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for line, container, called, _ in _updates(path):
            if not container and not called:
                bad.append(f"{path.name}:{line}")
    assert not bad, f"`apt-get update` without `{CALL}` before it in the same step: {bad}"


def test_the_script_is_there_and_runs_after_the_checkout_that_brings_it():
    assert SCRIPT.is_file(), SCRIPT
    bad = [f"{p.name}:{line}" for p in sorted(WORKFLOWS.glob("*.yml"))
           for line, container, called, checked_out in _updates(p) if called and not checked_out]
    assert not bad, f"the script is called before the job's checkout, so it is not on the runner yet: {bad}"


MS_LIST = "deb [arch=amd64] https://packages.microsoft.com/ubuntu/24.04/prod noble main\n"
MS_SOURCES = "Types: deb\nURIs: https://packages.microsoft.com/repos/azure-cli/\nSuites: noble\nComponents: main\n"
UBUNTU = "Types: deb\nURIs: http://azure.archive.ubuntu.com/ubuntu/\nSuites: noble\nComponents: main\n"


def _run(tmp_path: Path, files: dict[str, str], main: str = "deb http://archive.ubuntu.com/ubuntu noble main\n"):
    d = tmp_path / "sources.list.d"
    d.mkdir()
    for name, text in files.items():
        (d / name).write_text(text, encoding="utf-8", newline="\n")
    (tmp_path / "sources.list").write_text(main, encoding="utf-8", newline="\n")
    proc = subprocess.run([BASH, posix(SCRIPT)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin", "APT_SOURCES_DIR": posix(d),
                                                          "APT_SOURCES_LIST": posix(tmp_path / "sources.list")})
    return proc, d


@requires_native(("bash", BASH))
def test_the_script_removes_a_source_by_what_it_names_not_by_what_it_is_called(tmp_path):
    proc, d = _run(tmp_path, {"some-odd-name.list": MS_LIST, "whatever.sources": MS_SOURCES, "ubuntu.sources": UBUNTU})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert sorted(p.name for p in d.iterdir()) == ["ubuntu.sources"], proc.stdout
    assert "no source names packages.microsoft.com" in proc.stdout


@requires_native(("bash", BASH))
def test_the_script_is_green_when_the_runner_has_no_microsoft_source(tmp_path):
    proc, d = _run(tmp_path, {"ubuntu.sources": UBUNTU})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert [p.name for p in d.iterdir()] == ["ubuntu.sources"]


@requires_native(("bash", BASH))
def test_the_script_is_red_when_the_host_is_still_named_after_the_removal(tmp_path):
    """The main sources.list is not a file the script deletes; one that names the host must not pass as clean."""
    proc, _ = _run(tmp_path, {"ubuntu.sources": UBUNTU}, main=MS_LIST)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "still names packages.microsoft.com" in proc.stderr


@requires_native(("bash", BASH))
@pytest.mark.parametrize("which", ["list", "sources"])
def test_both_source_formats_are_recognised(tmp_path, which):
    text, name = (MS_LIST, "microsoft-prod.list") if which == "list" else (MS_SOURCES, "azure-cli.sources")
    proc, d = _run(tmp_path, {name: text})
    assert proc.returncode == 0 and list(d.iterdir()) == [], proc.stdout + proc.stderr
