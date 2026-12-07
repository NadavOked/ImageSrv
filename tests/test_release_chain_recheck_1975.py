"""#1975 -- the release chain names the dependency re-check ("before the release, on the tag"), and the command it names is real.

The last open condition of #1975 is "run `tools/security-recheck.py` on the release tag and put the result in the release
notes". SECURITY.md says it, but the chain a release manager follows (`sharsheret-shichrur`, step 5a) did not, so nothing
asked for it. This pins the step AND checks it against the tool: every flag the step names must be a flag the tool accepts,
and the step must say that exit 2 is "not checked" (the tool's own contract, principle 5), not green.

Negative control: both copies of the skill back to main -- there is no step 5a.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILLS = (REPO / ".claude" / "skills", REPO / ".agents" / "skills")
TOOL = REPO / "tools" / "security-recheck.py"


def _step(root: Path) -> str:
    skill = (root / "sharsheret-shichrur" / "SKILL.md").read_text(encoding="utf-8")
    rows = [ln for ln in skill.splitlines() if ln.startswith("| 5א |")]
    assert len(rows) == 1, f"{root}: the release chain has no single step 5a for the dependency re-check ({len(rows)} rows)"
    return rows[0]


def _tool_flags() -> set[str]:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    got = subprocess.run([sys.executable, "-I", str(TOOL), "--help"], capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, timeout=60, env=env)
    assert got.returncode == 0, got.stderr
    return set(re.findall(r"--[a-z][a-z-]*", got.stdout))


def test_the_chain_asks_for_the_recheck_on_the_tag_and_both_skill_copies_say_it():
    for root in SKILLS:
        step = _step(root)
        assert "tools/security-recheck.py" in step and "--tag" in step and "--baseline" in step, step
        assert "יציאה 2" in step and "לא נבדק" in step, "exit 2 is 'not checked' -- not green (principle 5)"
        assert "#1975" in step


def test_every_flag_the_step_names_is_a_flag_the_tool_accepts():
    flags = _tool_flags()
    for root in SKILLS:
        named = set(re.findall(r"--[a-z][a-z-]*", _step(root)))
        assert {"--tag", "--baseline", "--dependabot-only", "--repo"} <= named, named
        assert named <= flags, f"{root}: the step names flags the tool does not have: {sorted(named - flags)}"
