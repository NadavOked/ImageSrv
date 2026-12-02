"""#2135 -- a code comment in CodeQL's suppression syntax suppresses nothing, and reads as if it does.

GitHub's CodeQL ignores `codeql[<rule>]` comments (only the retired LGPL-era syntax honoured them; see the head of
`.github/codeql/codeql-config.yml` and #1610). A false positive is closed in the code-scanning board or by the
config's `paths-ignore`; the reason stays in the code as an ordinary comment, `false positive (CodeQL <rule>): ...`.
This fails by name on any source file that brings the dead syntax back, so the board is not the only place that
says "handled" while nothing was."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("agent", "server", "boot", "deploy", "tools", "tests")
SUFFIXES = {".py", ".c", ".h", ".sh", ".js", ".cjs", ".mjs"}
#: the comment forms of Python/sh (`#`), JS/C (`//`) and C (`/*`) directly in front of `codeql[`
SUPPRESSION = re.compile(r"(?:#|//|/\*)\s*codeql\[")


def suppression_comments(directories, suffixes=SUFFIXES) -> list[str]:
    found = []                                   # this file's own fixtures below are the one exception
    for directory in directories:
        for path in sorted(Path(directory).rglob("*")):
            if path.suffix not in suffixes or not path.is_file() or "node_modules" in path.parts                     or path.resolve() == Path(__file__).resolve():
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if SUPPRESSION.search(line):
                    found.append(f"{path.name}:{number}")
    return found


def test_no_source_file_carries_a_codeql_suppression_comment():
    found = suppression_comments([ROOT / d for d in SOURCE_DIRS if (ROOT / d).is_dir()])
    assert not found, (
        "these comments look like a CodeQL suppression and suppress nothing (#2135); keep the reason as "
        f"`false positive (CodeQL <rule>): ...`: {found}")


def test_the_scan_names_each_comment_form(tmp_path):
    (tmp_path / "a.py").write_text("x = 1  # codeql[py/log-injection] false positive\n", encoding="utf-8")
    (tmp_path / "b.c").write_text("/* codeql[cpp/path-injection] x */\n", encoding="utf-8")
    (tmp_path / "c.cjs").write_text("  // codeql[js/x] y\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text("# false positive (CodeQL py/log-injection): reason\nx = 'codeql'\n", encoding="utf-8")
    found = suppression_comments([tmp_path])
    assert sorted(item.split(":")[0] for item in found) == ["a.py", "b.c", "c.cjs"], found
