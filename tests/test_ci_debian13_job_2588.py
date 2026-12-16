"""#2588 -- the public CI also runs the server tests on Debian 13 with the apt packages production runs.

`tests.yml` ran on ubuntu-24.04 with pip. Production (`deploy/setup-boot-server.sh`) installs
`python3-fastapi`, `python3-uvicorn` ... from Debian 13's apt. The job `debian13` closes that gap: a
`debian:13` container (pinned to a digest, like every action), the `python3-*` names read from
`tools/iso/packages.txt` (one source with the installer, not a copy), and a check that something ran
and not everything was skipped (#52: pytest exits 0 when a whole suite skipped).

The job could not be proven outside the public CI, so it started with `continue-on-error: true` (a first
measurement); after 60 green public runs (15/12) that line is gone and the job is a required check. These
tests guard the shape of the job; they say nothing about its result.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEXT = (REPO / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")


def _job(name: str) -> str:
    """The text of one job under `jobs:` (two-space key) up to the next job."""
    m = re.search(rf"^  {re.escape(name)}:[ \t]*\n((?:(?:    |\n|  #)[^\n]*\n?)*)", TEXT, re.MULTILINE)
    assert m, f"tests.yml has no job {name!r}"
    return m.group(1)


def test_the_job_runs_in_a_debian_13_container_pinned_to_a_digest():
    job = _job("debian13")
    assert re.search(r"^    container: debian:13@sha256:[0-9a-f]{64}[ \t]*$", job, re.MULTILINE), job


def test_the_job_installs_the_python_packages_from_the_installers_own_list():
    job = _job("debian13")
    assert "tools/iso/packages.txt" in job and "python3-" in job
    # one source: the names are not copied into the workflow
    assert not re.search(r"python3-(fastapi|uvicorn|websockets|cryptography|qrcode|openssl)\b", job), job
    packages = (REPO / "tools" / "iso" / "packages.txt").read_text(encoding="utf-8")
    assert len(re.findall(r"^python3-fastapi\b", packages, re.MULTILINE)) == 1


def test_the_job_is_a_gate_and_a_red_run_turns_the_public_run_red():
    """15/12: 60 of 60 public runs were green, so `continue-on-error` is gone; a job that may fail
    without failing the run cannot be a required check (`required-checks.sh`)."""
    job = _job("debian13")
    assert "continue-on-error" not in job, job
    assert re.search(r"^    timeout-minutes: \d+[ \t]*$", job, re.MULTILINE), job


def test_the_job_keeps_the_workflows_rules_for_checkout_and_apt():
    job = _job("debian13")
    assert re.search(r"uses: actions/checkout@[0-9a-f]{40}", job), job          # a full SHA, like every action
    assert "persist-credentials: false" in job
    for run in re.findall(r"apt-get install[^\n]*(?:\\\n[^\n]*)*", job):
        assert "--no-install-recommends" in run, run                              # #1987
    assert job.index("apt-get update") < job.index("apt-get install")           # #1210


def test_the_job_does_not_count_a_fully_skipped_run_as_green():
    job = _job("debian13")
    assert "--junitxml" in job and "skipped < total" in job, job


def test_the_ubuntu_matrix_and_its_merge_job_are_still_there():
    """#2588: the new gate does not replace the 3.12 + 3.13 matrix before it is green."""
    assert re.search(r'python-version: \["3\.12", "3\.13"\]', TEXT)
    assert re.search(r"^  pytest:[ \t]*$", TEXT, re.MULTILINE) and re.search(r"^  shard:[ \t]*$", TEXT, re.MULTILINE)
