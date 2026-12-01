"""#3127 (A-SYS-07) -- the journal says how long the DCUI's graphic screen lived and how it ended.

`gui._gone` returned the reason to the text screen only; the service's stderr (the journal) had
nothing, so "the screen stopped" had no duration. The text the screen shows is unchanged; one
`imagesrv-dcui:` line is added.

Breaks when: `_gone` stops printing the line, or the line loses the seconds or the exit code.
"""

from __future__ import annotations

import sys

from server.dcui import gui


def _dead_session(tmp_path, code):
    script = tmp_path / "gui.py"
    script.write_text(f"import sys\nsys.exit({code})\n", encoding="utf-8")
    session = gui.Session([sys.executable, str(script)])
    session.proc.wait(timeout=10)
    return session


def test_a_graphic_screen_that_ended_says_its_seconds_and_exit_code_in_the_journal(tmp_path, capsys):
    session = _dead_session(tmp_path, 3)
    reason = gui._gone(session)
    assert reason == "graphic screen stopped (exit 3)"      # what the text screen shows is unchanged
    lines = [ln for ln in capsys.readouterr().err.splitlines() if ln.startswith("imagesrv-dcui: ")]
    assert len(lines) == 1
    assert lines[0].startswith("imagesrv-dcui: graphic screen stopped after ")
    assert lines[0].split("after ")[1].split("s ")[0].isdigit()                 # a number of seconds
    assert lines[0].endswith("s (exit 3)")


def test_the_reason_the_gui_wrote_is_still_the_reason(tmp_path, capsys):
    script = tmp_path / "gui.py"
    script.write_text("import sys\nprint('FAIL no fb0', flush=True)\nsys.exit(1)\n", encoding="utf-8")
    session = gui.Session([sys.executable, str(script)])
    session.proc.wait(timeout=10)
    assert gui._gone(session) == "no fb0"
    assert "graphic screen stopped" not in capsys.readouterr().err      # a named FAIL is the text screen's, not a second story
