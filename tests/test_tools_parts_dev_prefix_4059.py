"""#4059: the toolbox's partition picker showed no partition on a real machine.

`tools_gui_parts` (agent/lib/tools/tooldest.sh) writes `$GUI_DIR/tool-parts` as `/dev/sda1|/dev/sda|<size>|<fstype>|<label>`
(interfaces.md). `parts_parse` (native-gui/src/screens_tools.c) rejected every device name that held a `/`, so every line
the agent really writes was dropped, and a tool with a `part:` picker drew "no partitions". The GUI's own sample and
tests wrote the file WITHOUT `/dev/`, which is why nothing caught it. Probably the cause of #3994 too (build-1, 22/11:
"אין מחיצות במחשב הזה" with two GPT disks).

This file is the agent's side and the GUI's side together, without a compiler (as test_native_gui_tools.py):
1. the line `tools_gui_parts` writes, from a fake sysfs, has the `/dev/` prefix on both fields;
2. `parts_parse` takes only that prefix off, and still refuses a name with a slash left in it or a blank.
The same hunk is in #4058 (the photorec wizard, stacked on #4053); the two merge without a conflict.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS_C = (ROOT / "native-gui" / "src" / "screens_tools.c").read_text(encoding="utf-8")
DEST = ROOT / "agent" / "lib" / "tools" / "tooldest.sh"
SH = shutil.which("sh")


def function_body(text: str, name: str) -> str:
    m = re.search(r"\nstatic void " + re.escape(name) + r"\([^)]*\)\s*\{", text)
    assert m, f"{name} was not found"
    depth, i = 1, m.end()
    while depth and i < len(text):
        depth += (text[i] == "{") - (text[i] == "}")
        i += 1
    return text[m.end():i]


@pytest.mark.skipif(not SH, reason="POSIX sh is required")
def test_the_line_the_agent_writes_carries_the_dev_prefix_on_both_fields(tmp_path):
    part = tmp_path / "sys" / "block" / "sda" / "sda1"
    part.mkdir(parents=True)
    (part / "partition").write_text("1\n", newline="\n")
    (part / "size").write_text("2048\n", newline="\n")
    bindir = tmp_path / "bin"; bindir.mkdir()
    blkid = bindir / "blkid"
    blkid.write_text('#!/bin/sh\ncase "$2" in TYPE) echo ntfs ;; LABEL) echo Windows ;; esac\n', newline="\n")
    blkid.chmod(0o755)
    (tmp_path / "gui").mkdir(); (tmp_path / "run").mkdir()
    env = dict(os.environ, SYSROOT=tmp_path.as_posix(), GUI_DIR=(tmp_path / "gui").as_posix(),
               RUN_DIR=(tmp_path / "run").as_posix(), PATH=bindir.as_posix() + os.pathsep + os.environ.get("PATH", ""))
    done = subprocess.run([SH, "-c", f'. "{DEST.as_posix()}"; tools_gui_parts'], env=env, text=True, encoding="utf-8",
                          errors="replace", capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stderr
    line = (tmp_path / "gui" / "tool-parts").read_text(encoding="utf-8").strip()
    assert line.split("|")[:2] == ["/dev/sda1", "/dev/sda"], line


def test_parts_parse_takes_only_the_dev_prefix_off_and_still_refuses_what_is_not_a_bare_name():
    body = function_body(TOOLS_C, "parts_parse")
    assert 'strncmp(f[0], "/dev/", 5)' in body and 'strncmp(f[1], "/dev/", 5)' in body      # both fields
    assert 'strpbrk(pd, "/ ")' in body                         # what is left is checked, not the raw field
    assert 'strpbrk(f[0]' not in body                          # the check that dropped every real line
    assert "cp(t->dev, sizeof t->dev, pd); cp(t->disk, sizeof t->disk, dk);" in body   # the stored names are the bare ones
