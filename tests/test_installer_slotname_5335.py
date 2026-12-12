"""#5335 -- `slotname` of `disk_slot_fields` (diskslots.sh, the installer's library) is the name as written, with no space after it, and a
connection whose name is empty (or only blanks) gets no `slotname` field at all ("each only when known").

The awk that reads `slot_names` prints a line, tr turned that line's newline into a space, and the check that should drop an empty
name looked at "a space", never at "empty": `|slotname=Rear left drawer ` and `|slotname= `. The native GUI reads the field with
snprintf, so the space stayed in front of a person. Each test runs the library under every POSIX shell found here: `sh` (dash on
Debian) and `busybox ash`, the shell the installer really runs under.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent.parent / "installer" / "lib" / "diskslots.sh"
SHELLS = [s for s in (["sh"], ["busybox", "ash"]) if shutil.which(s[0])]
pytestmark = pytest.mark.skipif(not SHELLS, reason="needs a POSIX sh")

# trim() is the real one, cut out of agent/lib/core/common.sh (the installer has it next to this library at run time).
COMMON = LIB.parents[2] / "agent" / "lib" / "core" / "common.sh"
_trim = re.search(r"^trim\(\) \{\n.*?^\}\n", COMMON.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
assert _trim, "trim() is no longer defined in agent/lib/core/common.sh"
STUBS = _trim.group(0) + """
disk_port() { echo 1; }
disk_key() { echo "$KEY"; }
"""


def fields(shell: list[str], tmp_path: Path, names: str | None, *, key: str = "sata:1") -> str:
    """What `disk_slot_fields sda` prints, between brackets so a space at either end is visible."""
    (tmp_path / "drawer_slots").write_text(f"ok\n3|{key}\n", newline="\n")
    if names is not None:
        (tmp_path / "slot_names").write_bytes(names.encode())
    script = f'{STUBS}\n. {LIB}\nSLOTS_DIR={tmp_path}\nprintf "[%s]" "$(disk_slot_fields sda)"'
    got = subprocess.run([*shell, "-c", script], capture_output=True, text=True, encoding="utf-8", env={"PATH": "/usr/bin:/bin", "KEY": key},
                         stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert got.returncode == 0, got.stderr
    return got.stdout


@pytest.fixture(params=SHELLS, ids=lambda s: s[-1])
def shell(request):
    return request.param


def test_a_name_has_no_space_after_it(shell, tmp_path):
    assert fields(shell, tmp_path, "ok\n1|Rear left drawer\n") == "[|slot=3|slotname=Rear left drawer]"


def test_a_name_without_a_final_newline_is_the_same(shell, tmp_path):
    assert fields(shell, tmp_path, "ok\n1|Rear left drawer") == "[|slot=3|slotname=Rear left drawer]"


@pytest.mark.parametrize("line", ["1|", "1|   ", "1|\t", "1|\r", "1| |"])
def test_an_empty_name_leaves_the_field_out(shell, tmp_path, line):
    assert fields(shell, tmp_path, f"ok\n{line}\n") == "[|slot=3]"


def test_a_connection_that_is_not_in_the_names_file_has_no_name(shell, tmp_path):
    assert fields(shell, tmp_path, "ok\n2|Other\n") == "[|slot=3]"


def test_blanks_around_the_name_are_cut_and_the_ones_inside_stay(shell, tmp_path):
    assert fields(shell, tmp_path, "ok\n1|  Rear   left \n") == "[|slot=3|slotname=Rear   left]"


def test_a_carriage_return_and_a_pipe_inside_the_name_become_spaces(shell, tmp_path):
    assert fields(shell, tmp_path, "ok\n1|Rear\rleft|right\r\n") == "[|slot=3|slotname=Rear left right]"


def test_only_the_first_line_of_the_connection_counts(shell, tmp_path):
    assert fields(shell, tmp_path, "ok\n1|First\n1|Second\n") == "[|slot=3|slotname=First]"


def test_a_names_file_that_does_not_say_ok_gives_no_name_but_keeps_the_slot(shell, tmp_path):
    assert fields(shell, tmp_path, "no\n1|Rear left drawer\n") == "[|slot=3]"


@pytest.mark.parametrize("key", ["usb:1", "1"])
def test_a_connection_that_is_not_sata_has_no_name(shell, tmp_path, key):
    assert fields(shell, tmp_path, "ok\n1|Rear left drawer\n", key=key) == "[|slot=3]"
