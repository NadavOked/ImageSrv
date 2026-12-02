"""#3871: CLAUDE.md names no port from before the 77xx map.

CLAUDE.md is what an assistant copies its commands from. Its dev-server line
still named the old agent port after the agent port moved to 7712 (#3871), so a
copied command pointed the server at a port nothing listens on.

Breaks when: CLAUDE.md names one of the retired ports as a port, or stops showing
the dev-server line. The retired numbers are built by arithmetic, not typed, so
test_ports_3871::test_no_old_port_outside_history does not flag this file.
"""

from __future__ import annotations

import re
from pathlib import Path

CLAUDE_MD = Path(__file__).resolve().parent.parent / "CLAUDE.md"
# Same construction as OLD_PORTS in test_ports_3871.py: no literal old port in the tree.
RETIRED = tuple([8000 + n for n in (80, 81, 82, 83, 443)] + [5000 + 900, 48000 + 200, 9000 + 2, 9000 + 3])


def _text() -> str:
    return CLAUDE_MD.read_text(encoding="utf-8")


def test_the_dev_server_line_is_there_and_names_the_agent_port():
    """A scan that finds no dev-server line passes the next test for the wrong reason."""
    lines = [ln for ln in _text().splitlines() if "server.main" in ln and "--server-url" in ln]
    assert lines, "CLAUDE.md has no dev-server command line to check"
    assert all(":7712" in ln for ln in lines), lines


def test_claude_md_names_no_retired_port():
    pattern = re.compile(r"(?::|\bport\s)(%s)\b" % "|".join(str(p) for p in RETIRED))
    found = [ln.strip() for ln in _text().splitlines() if pattern.search(ln)]
    assert not found, "retired ports in CLAUDE.md (#3871):\n" + "\n".join(found)
