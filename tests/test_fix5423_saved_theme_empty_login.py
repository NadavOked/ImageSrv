"""#5423 -- `gui_saved_theme` / `gui_saved_view` (agent/lib/gui/buildmenu.sh): an EMPTY `console_login.json` is the default, not an empty line.

The contract in the code: "absent or anything else = auto" (theme) and "= basic" (view). `jq -r` on an empty file prints nothing and exits 0, so the
old `|| echo auto` never ran and the functions printed an empty line; `guibridge.sh` writes that line into the state file as an empty field. Here the
real functions run in bash with the real `jq` on every shape the file can have.

Negative control: on the code before the fix the empty file and the whitespace-only file print an empty line (every other row passes on both).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"

#: (what the file holds, or None = no file) -> (theme, view)
CASES = [
    pytest.param('{"theme":"dark","view":"advanced"}', "dark", "advanced", id="saved-dark-advanced"),
    pytest.param('{"theme":"light","view":"basic"}', "light", "basic", id="saved-light-basic"),
    pytest.param('{"theme":"auto","view":"basic"}', "auto", "basic", id="auto-is-auto"),
    pytest.param('{"theme":"sepia","view":"expert"}', "auto", "basic", id="foreign-values"),
    pytest.param("{}", "auto", "basic", id="no-keys"),
    pytest.param("", "auto", "basic", id="empty-file"),
    pytest.param("\n", "auto", "basic", id="whitespace-only-file"),
    pytest.param("not json", "auto", "basic", id="not-json"),
    pytest.param(None, "auto", "basic", id="no-file"),
]


def _ask(tmp_path: Path, content: str | None, fn: str) -> tuple[str, int]:
    run = tmp_path / "run"
    run.mkdir(parents=True)
    if content is not None:
        (run / "console_login.json").write_text(content, encoding="utf-8", newline="\n")
    script = (f"RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/gui/buildmenu.sh; {fn}")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    return proc.stdout, proc.returncode


@pytest.mark.parametrize(("content", "theme", "view"), CASES)
def test_the_saved_theme_and_view_are_one_non_empty_line_for_every_shape_of_the_file(tmp_path, content, theme, view):
    assert _ask(tmp_path / "a", content, "gui_saved_theme") == (theme + "\n", 0)
    assert _ask(tmp_path / "b", content, "gui_saved_view") == (view + "\n", 0)
