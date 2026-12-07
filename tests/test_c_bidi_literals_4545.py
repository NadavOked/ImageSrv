r"""#4545 (group 1): no C source of ours carries a literal bidi control character.

ubuntu-26.04's compiler warns on a literal LRI (U+2066) inside a string (`-Wbidi-chars=`, run 41762139345: "found
problematic Unicode character"), and `tests/test_dcui_graphical.py` builds the GUI and fails on any warning -- ten tests
erred at setup on that one line. The tree's own rule is the C escape (`\xE2\x81\xA6`, or the `LRI`/`PDI` macros), which is
also what the compiler cannot misread and a reviewer can see. Two checks, because they fail for different reasons:

* the source scan always runs, and names the file and line;
* the compiler's own verdict (`gcc -E -fpreprocessed -Wbidi-chars=any`: lexing only, so no GUI headers are needed) runs where
  gcc knows the flag, and is skipped BY NAME where it does not -- the scan above is then what stands.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
#: the directories whose C is compiled on a CI runner; vendored code is not ours to edit
ROOTS = ("native-gui", "agent", "boot", "server")
#: ALM, LRM, RLM, LRE RLE PDF LRO RLO, LRI RLI FSI PDI -- what `-Wbidi-chars=any` names (the default mode named only the LRI in run
#: 41762139345; `any` is the stricter one, and the tree's own `RLM` macro is already the escape).
BIDI = {chr(c) for c in (0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A))}


def c_sources() -> list[Path]:
    found = []
    for root in ROOTS:
        for pattern in ("*.c", "*.h"):
            found += [p for p in (REPO / root).rglob(pattern) if "vendor" not in p.parts and "blake3" not in p.parts]
    return sorted(found)


def test_the_scan_sees_the_gui_sources():
    """A scan that finds no files proves nothing (principle 5)."""
    names = {p.name for p in c_sources()}
    assert {"screens_cloner.c", "screens.c", "fanout.c"} <= names, sorted(names)[:10]


def test_no_c_source_has_a_literal_bidi_control():
    offending = []
    for path in c_sources():
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            marks = sorted({f"U+{ord(c):04X}" for c in line if c in BIDI})
            if marks:
                offending.append(f"{path.relative_to(REPO).as_posix()}:{number} {marks}")
    assert offending == [], r"write them as \xE2\x81\xA6 / \xE2\x81\xA9 (or LRI/PDI):" + "\n" + "\n".join(offending)


def test_the_compiler_finds_no_bidi_character_either():
    gcc = shutil.which("gcc")
    if gcc is None:
        pytest.skip("no gcc here: the source scan above is what stands")
    probe = subprocess.run([gcc, "-E", "-fpreprocessed", "-Wbidi-chars=any", "-x", "c", "-o", "/dev/null", "-"],
                           input=b"int x;\n", capture_output=True, timeout=60)
    if probe.returncode != 0:
        pytest.skip("this gcc does not know -Wbidi-chars (older than 12): the source scan above is what stands")
    warned = []
    for path in c_sources():
        run = subprocess.run([gcc, "-E", "-fpreprocessed", "-Wbidi-chars=any", "-o", "/dev/null", str(path)],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        assert run.returncode == 0, f"{path.name}: gcc did not run (rc={run.returncode}): {run.stderr[-300:]}"
        warned += [line for line in run.stderr.splitlines() if "bidi-chars" in line]
    assert warned == [], "\n".join(warned)
