"""#5528 -- every free text that `native-gui/src/state.c` copies into a buffer is cut on a whole letter, not only the failure screen's (#5525).

`cp` was a plain `snprintf`: a Hebrew text longer than its buffer was cut in the middle of a letter (two bytes), Pango printed
`Invalid UTF-8 string passed to pango_layout_set_text()` and the text log (`IMAGESRV_GUI_TEXTLOG`) got a byte that is not UTF-8.

One state file feeds a long text of its own letter to each field, the real GUI is built and run once (`--png`, all the cards), and every
case reads what that run said: its stderr has no `Invalid UTF-8`, the log is valid UTF-8, and the longest run of the field's letter is
the whole letters the field's room holds ((bytes of the buffer - 1) // 2). A field that the run never drew has no run at all and fails
by name, so a case is never green because its text was not there.

Not measured, because a `--png` run does not draw them: `folder`, `sub` and `room_label` (a picker, the capture screen and a confirmation
dialog, which need a click or a screen of their own), and the title of `message` (the same `cp` as its sub, which is measured). They go
through the same `cp`.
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

#: name -> (the letter, the size in bytes of its buffer in `ui.h`, how it is written to the state file; {} is the long text)
FIELDS = {
    "image name": ("ב", 96, "image=i1|{}|"),
    "machine name": ("ג", 64, "machine={}|AA:BB:CC:DD:EE:01|1|1|0|idle|-1|0||0"),
    "machine error": ("ד", 120, "machine=m2|AA:BB:CC:DD:EE:02|1|1|0|failed|-1|0|{}|0"),
    "class label": ("ה", 80, "class=g1|{}|3"),
    "task_name": ("ו", 96, "task_name={}"),
    "task_error": ("ז", 1024, "task_error={}"),
    "form_error": ("ח", 160, "form_error={}"),
    "class_error": ("ט", 160, "class_error={}"),
    "room_error": ("י", 256, "room_error={}"),
    "room_failed": ("כ", 300, "room_failed={}"),
    "title": ("ל", 128, "title={}"),
    "message sub": ("ס", 200, "message=x|{}"),
    "room_warn": ("פ", 320, "room_warn={}"),
    "room_missing text": ("צ", 320, "room_missing=AA:BB:CC:DD:EE:03|name|gone|0|{}|0"),
    "server_name": ("ק", 64, "server_name={}"),
}
HEAD = "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n"


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """The GUI's stderr and the raw bytes of everything it drew, from one `--png` run of a state file with all the long texts."""
    tmp = tmp_path_factory.mktemp("gui5528")
    binary = _build_gui(tmp)
    lines = [HEAD.rstrip("\n")]
    for letter, room, form in FIELDS.values():
        lines.append(form.format(letter * (room // 2 + 100)))
    sf = tmp / "state.txt"
    sf.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    ahead = time.time() + 3600
    os.utime(sf, (ahead, ahead))   # a fresh state stamp for the whole run (#2110)
    log = tmp / "text.log"
    log.write_text("")
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"), IMAGESRV_GUI_TEXTLOG=posix(log))
    done = subprocess.run([str(binary), "--png", posix(tmp / "p"), "--size", "1920x1080", "--mac", "3C:52:82:A1:00:1F",
                           "--ip", "10.10.10.31", "--state", posix(sf)],
                          capture_output=True, text=True, timeout=300, env=env, stdin=subprocess.DEVNULL, check=False)
    assert done.returncode == 0, done.stderr
    return done.stderr, log.read_bytes()


@GUI_BUILD
def test_nothing_it_drew_is_half_a_letter(run):
    stderr, raw = run
    assert "Invalid UTF-8" not in stderr, f"Pango was given half a letter {stderr.count('Invalid UTF-8')} times"
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError as e:
        pytest.fail(f"the text it drew is not UTF-8, byte {e.start} of {len(raw)}: {raw[max(0, e.start - 12):e.start + 4]!r}")


@GUI_BUILD
@pytest.mark.parametrize("name", list(FIELDS))
def test_a_free_text_longer_than_its_buffer_is_cut_on_a_whole_letter(run, name):
    letter, room, _form = FIELDS[name]
    logged = run[1].decode("utf-8", errors="replace")
    runs = list(re.finditer(f"{letter}+", logged))
    kept = max((len(m.group()) for m in runs), default=0)
    assert kept == (room - 1) // 2, f"{name}: a buffer of {room} bytes keeps {(room - 1) // 2} letters, the screens drew a run of {kept}"
    # the old cut kept the same whole letters and then half of the next one, which reads back as a replacement character
    assert not any(logged[m.end():m.end() + 1] == "�" for m in runs), f"{name}: a run of the letter ends in half a letter"
