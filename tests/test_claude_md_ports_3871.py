"""#3871: CLAUDE.md names no port from before the 77xx map.

CLAUDE.md is what an assistant copies its commands from. Its dev-server line
still said 127.0.0.1:8080 after the agent port moved to 7712 (#3871), so a
copied command pointed the server at a port nothing listens on.

Breaks when: CLAUDE.md names one of the retired ports (8080, 8081, 8082, 8083,
8443, 9002, 9003, 48200, 5900) as a port, or stops showing the dev-server line.
"""

from __future__ import annotations

import re
from pathlib import Path

CLAUDE_MD = Path(__file__).resolve().parent.parent / "CLAUDE.md"
RETIRED = (8080, 8081, 8082, 8083, 8443, 9002, 9003, 48200, 5900)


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
