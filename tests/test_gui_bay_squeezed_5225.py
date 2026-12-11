"""#5225 (Nadav's marks on #5223's "after" shot, 640x480): three things that left their place on the cloner screen.

1. the line above the title ("שיכפול במקביל · ... · עודכן לפני 5 שניות") broke with its last word at the LEFT edge of the
   block: a wrapped Hebrew line starts at the right;
2. the "נכשל" tag of a failed drawer crossed the top of the row's 3px frame;
3. the red LED's ring of that drawer painted over the frame, and its "מגירה" caption crossed the bottom of it.

Renders the `--png` sample (a cloner with a failed drawer) in the real binary, reads where each text was drawn
(`IMAGESRV_GUI_BOXLOG`) and reads the pixels of the PNG. 1280x800 is checked too: nothing there moved.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from test_cloner_gui import GUI, _build_gui, _png_rgb
from test_native_smart_table_1859 import GUI_BUILD
from test_agent import posix


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5225"))


def _render(binary, tmp, size):
    log = tmp / "box.log"
    log.write_text("")
    env = dict(os.environ, FONTCONFIG_FILE=str(GUI / "fonts.conf"), IMAGESRV_GUI_BOXLOG=posix(log))
    run = subprocess.run([str(binary), "--png", posix(tmp / "p"), "--size", size, "--mac", "3C:52:82:A1:00:1F",
                          "--ip", "10.10.10.31"], capture_output=True, text=True, timeout=300, env=env,
                         stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr
    boxes, cur = [], None
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("@@ "):
            cur = line[3:]
        elif cur == "cloner-light" and "\t" in line:
            box, text = line.split("\t", 1)
            x0, y0, x1, y1 = (int(v) for v in box.split())
            boxes.append((x0, y0, x1, y1, text))
    assert boxes, "the cloner card drew no text"
    return _png_rgb(tmp / "p-cloner-light.png"), boxes


def _px(img, x, y):
    w, _h, ch, data = img
    i = (y * w + x) * ch
    return data[i], data[i + 1], data[i + 2]


def _is_red(p):
    return p[0] > 190 and p[1] < 80 and p[2] < 60


def _frame(img, x):
    """(top_outer, top_inner, bottom_inner, bottom_outer): the failed row's red frame, read down column x. top_inner is the
    first row inside the frame, bottom_inner the last."""
    ys = [y for y in range(200, img[1] - 60) if _is_red(_px(img, x, y))]
    assert ys, "no red frame"
    runs, start = [], ys[0]
    for a, b in zip(ys, ys[1:] + [None]):
        if b != a + 1:
            runs.append((start, a))
            start = b
    assert len(runs) >= 2, runs
    return runs[0][0], runs[0][1] + 1, runs[-1][0] - 1, runs[-1][1]


def _ink(p):
    return p[0] < 150 and p[1] < 150 and p[2] < 150


SIZES = ("640x480", "1280x800")


@GUI_BUILD
@pytest.mark.parametrize("size", SIZES)
def test_the_line_above_the_title_starts_at_the_right_on_every_line(binary, tmp_path, size):
    img, boxes = _render(binary, tmp_path, size)
    x0, y0, x1, y1, _t = next(b for b in boxes if "שיכפול במקביל" in b[4])
    line_h = 16
    lines = max(1, round((y1 - y0) / line_h))
    last = [x for y in range(y1 - line_h + 3, y1 - 2) for x in range(x0 - 4, x1 + 4) if _ink(_px(img, x, y))]
    assert last, "no ink in the last line of the label"
    assert max(last) >= x1 - 12, f"the last of {lines} line(s) ends at x={max(last)}, the block's right edge is {x1}"


@GUI_BUILD
@pytest.mark.parametrize("size", SIZES)
def test_the_failed_tag_stays_inside_the_failed_row(binary, tmp_path, size):
    img, boxes = _render(binary, tmp_path, size)
    _o, top_in, bot_in, _ob = _frame(img, 150 if size == "640x480" else 400)
    x0, y0, x1, y1, _t = next(b for b in boxes if "נכשל" == b[4].strip("\u200e\u200f\u2066\u2067\u2068\u2069"))
    mid, col = (y0 + y1) // 2, x0 - 4   # a column through the tag's own padding, left of its text
    assert _is_red(_px(img, col, mid)), "not on the tag"
    top = mid
    while _is_red(_px(img, col, top - 1)):
        top -= 1
    assert top >= top_in + 1, f"the tag's red runs up to y={top} and joins the frame (its inside starts at {top_in})"


@GUI_BUILD
@pytest.mark.parametrize("size", SIZES)
def test_the_led_ring_does_not_paint_over_the_frame(binary, tmp_path, size):
    img, boxes = _render(binary, tmp_path, size)
    col = 150 if size == "640x480" else 400
    top_out, top_in, bot_in, bot_out = _frame(img, col)
    left = min(x for x in range(0, img[0]) if _is_red(_px(img, x, (top_in + bot_in) // 2)))
    for y in range(top_out, top_in):
        gaps = [x for x in range(left + 6, left + 60) if not _is_red(_px(img, x, y))]
        assert not gaps, f"the frame's row y={y} is painted over at x={gaps[:3]}"


@GUI_BUILD
@pytest.mark.parametrize("size", SIZES)
def test_the_drawer_caption_stays_inside_the_failed_row(binary, tmp_path, size):
    img, boxes = _render(binary, tmp_path, size)
    _o, top_in, bot_in, _ob = _frame(img, 150 if size == "640x480" else 400)
    caps = [b for b in boxes if "מגירה" == b[4].strip("\u200e\u200f") and top_in <= b[1] + 4 and b[3] <= bot_in + 30]
    cap = min(caps, key=lambda b: abs((b[1] + b[3]) / 2 - (top_in + bot_in) / 2))
    assert cap[3] <= bot_in, f"the caption ends at y={cap[3]}, the frame's inside ends at {bot_in}"


def _status_line(boxes):
    return next(b for b in boxes if "98" in b[4] and "Windows" in b[4])


@GUI_BUILD
@pytest.mark.parametrize("size", SIZES)
def test_the_status_line_of_a_drawer_wraps_to_the_right_edge(binary, tmp_path, size):
    """Disk 1's "כותב מחיצה 3 · Windows · 98 MB/s": when it takes two lines, both end at the right edge."""
    img, boxes = _render(binary, tmp_path, size)
    x0, y0, x1, y1, _t = _status_line(boxes)
    if y1 - y0 < 24:
        return   # one line here (1280x800): nothing wrapped
    def right_edge(y_from, y_to):
        xs = [x for y in range(y_from, y_to) for x in range(x0 - 4, x1 + 8) if _ink(_px(img, x, y)) or _is_blue_ink(_px(img, x, y))]
        assert xs, "no ink in the line"
        return max(xs)
    first, second = right_edge(y0 + 1, y0 + 14), right_edge(y1 - 14, y1 - 1)
    assert abs(first - second) <= 8, f"the lines end at x={first} and x={second}"


def _is_blue_ink(p):
    return p[2] > p[0] + 40 and p[2] > 100 and p[0] < 140


@GUI_BUILD
def test_the_status_line_does_not_leave_a_separator_hanging(binary, tmp_path):
    _img, boxes = _render(binary, tmp_path, "640x480")
    x0, y0, x1, y1, text = _status_line(boxes)
    assert y1 - y0 >= 24, "expected two lines at 640x480"
    assert "Windows ·" not in text.replace("\u00a0", " "), text
