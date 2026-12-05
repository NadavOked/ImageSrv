"""#4654 (the cloner's half): a failed-clone mark with cause `unclassified` is never shown as the bare "לא סווג".

Metal 02/12, cloner 1 drawer 2: yellow "נכשל בשיכפול הקודם · סיבה: לא סווג" and nothing to do about it. #4667 fixed the
console's words (`failureCauseText`); the cloner's own screen -- the idle screen's reason line (native-gui
`screens_standby.c`), `smart_reason_text` (`screens_rounds.c`: the SMART question and the failure rows) and the agent's
`smart_why_he` (the drawer's note) -- still said it bare. All three now carry the same next step. Known causes keep their words.

The C functions are cut out of the sources and compiled alone (no cairo/pango), as `test_native_gui_cause_he_1503.py` does;
the sh is run for real.

**Negative control:** see the PR body (the four production files back to the base).
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from agentlib import flat_lib
from native import requires_native
from test_smart import BASH

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
CC = shutil.which("cc") or shutil.which("gcc")
NEXT_STEP = "מתנקה בכתיבה מוצלחת"
CHECK = "לבדוק SMART"

native = requires_native(("cc", CC), why="הפונקציות מקומפלות לבד, בלי cairo")
needs_bash = pytest.mark.skipif(BASH is None, reason="bash נדרש לסוכן ה-POSIX")


def _cut(text: str, signature: str) -> str:
    start = text.index(signature)
    brace = text.index("{", start)
    depth, i = 1, brace + 1
    while depth:
        depth += (text[i] == "{") - (text[i] == "}")
        i += 1
    return text[start:i]


@pytest.fixture(scope="module")
def reasons(tmp_path_factory):
    """`reasons(smart, cause)` -> the idle screen's line; `reasons(None, word)` -> smart_reason_text(word)."""
    rounds = (SRC / "screens_rounds.c").read_text(encoding="utf-8")
    standby = (SRC / "screens_standby.c").read_text(encoding="utf-8")
    work = tmp_path_factory.mktemp("unclassified")
    (work / "t.c").write_text(
        "#include <stdio.h>\n#include <string.h>\n"
        "typedef struct { char smart[32]; char cause[32]; } IdleDisk;\n"
        + _cut(rounds, "const char *smart_reason_text(const char *reason)") + "\n"
        + _cut(standby, "static const char *reason_he(const IdleDisk *d)") + "\n"
        'int main(int c, char **v) { if (c == 2) { puts(smart_reason_text(v[1])); return 0; }\n'
        '  IdleDisk d; memset(&d, 0, sizeof d); snprintf(d.smart, sizeof d.smart, "%s", v[1]);\n'
        '  snprintf(d.cause, sizeof d.cause, "%s", v[2]); const char *s = reason_he(&d); puts(s ? s : "(null)"); return 0; }\n',
        encoding="utf-8", newline="\n")
    built = subprocess.run([CC, "-Wall", "-Wextra", "-o", str(work / "t"), str(work / "t.c")],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
    assert built.returncode == 0, built.stderr

    def run(*argv: str) -> str:
        out = subprocess.run([str(work / "t"), *argv], capture_output=True, text=True, encoding="utf-8",
                             stdin=subprocess.DEVNULL, timeout=30)
        assert out.returncode == 0, out.stderr
        return out.stdout.strip()
    return run


@native
def test_the_smart_question_and_the_failure_rows_say_the_next_step(reasons):
    said = reasons("unclassified")
    assert "לא סווג" in said and CHECK in said and NEXT_STEP in said, said


@native
def test_the_idle_screen_says_the_next_step_for_an_unclassified_failure(reasons):
    said = reasons("failed_last", "unclassified")
    assert "לא סווג" in said and CHECK in said and NEXT_STEP in said, said


@native
def test_the_idle_screen_keeps_the_words_of_a_known_cause(reasons):
    assert reasons("failed_last", "cable") == "סיבה: כבל/חריץ"
    assert reasons("failed_last", "disk") == "סיבה: הדיסק"
    assert reasons("failed_last", "readonly") == "סיבה: הדיסק במצב קריאה בלבד"


def _sh(script: str) -> str:
    out = subprocess.run([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + script], capture_output=True, text=True,
                         encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout


@needs_bash
def test_the_agents_note_on_a_drawer_says_the_next_step():
    words = flat_lib() / "smartwords.sh"
    said = _sh(f". {words.as_posix()}; smart_why_he failed_last unclassified")
    assert said.startswith("נכשל בשיכפול הקודם — סיבה: לא סווג"), said
    assert CHECK in said and NEXT_STEP in said, said


@needs_bash
def test_the_agents_note_keeps_the_words_of_a_known_cause():
    words = flat_lib() / "smartwords.sh"
    assert _sh(f". {words.as_posix()}; smart_why_he failed_last disk") == "נכשל בשיכפול הקודם — סיבה: הדיסק"
    assert _sh(f". {words.as_posix()}; smart_why_he failed_last cable") == "נכשל בשיכפול הקודם — סיבה: כבל/חריץ"
