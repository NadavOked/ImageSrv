"""#2401: no workflow runs on `ubuntu-latest`.

On 04/11 GitHub moved `ubuntu-latest` from 24.04 to 26.04 and a green commit went red
(new `cc`, new `dd`). Nadav decided on 01/12: CI stays on ubuntu-24.04, and 26.04 is its own
Issue. A new workflow that copies an old snippet with `ubuntu-latest` would move silently with
the next image change, so every `runs-on:` is read here as text (no YAML parser in the
requirements) and must name a fixed Ubuntu release.
"""

import re
from pathlib import Path

import pytest

WORKFLOWS = sorted((Path(__file__).resolve().parent.parent / ".github" / "workflows").glob("*.yml"))
RUNS_ON = re.compile(r"^\s*runs-on:\s*(\S+)", re.MULTILINE)
FLOATING = re.compile(r"-latest$")


def test_there_are_workflows_to_check():
    """An empty list is not 'all pinned', it is a test that did not run."""
    assert len(WORKFLOWS) >= 5, f"found only {len(WORKFLOWS)} workflows"
    assert sum(len(RUNS_ON.findall(p.read_text(encoding="utf-8"))) for p in WORKFLOWS) >= 5


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_runs_on_floats_with_the_runner_image(path):
    floating = [m for m in RUNS_ON.findall(path.read_text(encoding="utf-8")) if FLOATING.search(m)]
    assert floating == [], (f"{path.name}: runs-on {floating} floats with GitHub's image "
                            "(#2401: ubuntu-latest became 26.04 and broke the tests). Use ubuntu-24.04.")
