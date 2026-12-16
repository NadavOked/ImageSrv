"""#5525 -- the text fields of the failure screen that are longer than their buffer are cut on a whole letter.

`native-gui/src/state.c` copied the `fail_*` text fields with `cp` (a plain `snprintf`), so a text longer than its buffer was cut
wherever the buffer ended -- in Hebrew, which is two bytes a letter, in the middle of a letter. `cp_utf8` (#2024) exists for that and the
failure screen did not use it. Measured 12/12 (WSL Debian, Pango, 1920x1080): a `fail_step` of 287 bytes made Pango print
`Invalid UTF-8 string passed to pango_layout_set_text()` twice and left a 0xff byte in the text log (`IMAGESRV_GUI_TEXTLOG`).

Each case feeds one field a text of 300 Hebrew letters (600 bytes, more than any of the buffers). Every buffer of those fields is of an
even size and a text of only two-byte letters is cut at an odd byte, so on the old code every case is cut inside a letter. The oracle is
what the GUI says: its stderr has no `Invalid UTF-8` and the text it logged is valid UTF-8 whose longest run of the letter is a whole
number of letters (the field's room, 2 bytes a letter, less the NUL).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time

import pytest
from native import requires_native
from test_cloner_gui import GUI, _build_gui, _pkgconfig, posix

GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui is built on the lab only",
)

LONG = "א" * 300
HEAD = "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n"

#: field -> (the state lines with the long text in it, the size of its buffer in `ui.h`)
CASES = {
    "fail_title": (f"fail=bad|1|{LONG}|s|cloner\n", 128),
    "fail_sub": (f"fail=bad|1|כותרת|{LONG}|cloner\n", 160),
    "fail_why": (f"fail=bad|1|כותרת||cloner\nfail_why={LONG}\n", 400),
    "fail_safe": (f"fail=bad|1|כותרת||cloner\nfail_safe={LONG}\n", 240),
    "fail_ctx label": (f"fail=bad|1|כותרת||cloner\nfail_ctx={LONG}|v\n", 48),
    "fail_ctx value": (f"fail=bad|1|כותרת||cloner\nfail_ctx=שם|{LONG}\n", 96),
    "fail_row label": (f"fail=bad|1|כותרת||cloner\nfail_row={LONG}|x|bad|נכשל\n", 96),
    "fail_row sub": (f"fail=bad|1|כותרת||cloner\nfail_row=דיסק|{LONG}|bad|נכשל\n", 240),
    "fail_row pill": (f"fail=bad|1|כותרת||cloner\nfail_row=דיסק|x|bad|{LONG}\n", 32),
    "fail_step": (f"fail=bad|1|כותרת||cloner\nfail_step={LONG}\n", 240),
    "fail_btn label": (f"fail=bad|1|כותרת||cloner\nfail_btn=a|{LONG}\n", 64),
}


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5525"))


def _run(binary, tmp_path, text: str) -> tuple[str, bytes]:
    """The GUI's stderr and the raw bytes of the text it drew, from one `--png` run at 1920x1080 of a state file."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    sf = tmp_path / "state.txt"
    sf.write_text(text, encoding="utf-8", newline="\n")
    ahead = time.time() + 3600
    os.utime(sf, (ahead, ahead))   # a fresh state stamp for the whole run (#2110)
    log = tmp_path / "text.log"
    log.write_text("")
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"), IMAGESRV_GUI_TEXTLOG=posix(log))
    run = subprocess.run([str(binary), "--png", posix(tmp_path / "p"), "--size", "1920x1080", "--mac", "3C:52:82:A1:00:1F",
                          "--ip", "10.10.10.31", "--state", posix(sf)],
                         capture_output=True, text=True, timeout=300, env=env, stdin=subprocess.DEVNULL, check=False)
    assert run.returncode == 0, run.stderr
    return run.stderr, log.read_bytes()


@GUI_BUILD
@pytest.mark.parametrize("field", list(CASES))
def test_a_text_longer_than_its_buffer_is_cut_on_a_whole_letter(binary, tmp_path, field):
    block, room = CASES[field]
    stderr, raw = _run(binary, tmp_path, HEAD + block)
    assert "Invalid UTF-8" not in stderr, f"{field}: Pango was given half a letter:\n{stderr[-400:]}"
    try:
        logged = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        pytest.fail(f"{field}: the text it drew is not UTF-8, byte {e.start} of {len(raw)}: {raw[max(0, e.start - 12):e.start + 4]!r}")
    kept = max((len(m) for m in re.findall("א+", logged)), default=0)
    assert kept == (room - 1) // 2, f"{field}: a buffer of {room} bytes keeps {(room - 1) // 2} letters, the screen drew a run of {kept}"
