"""#5522 -- the first step of the failure screen is drawn on a 1.3 line (`pango_layout_set_line_spacing`), and the card has to keep the
room of the lines it is drawn with.

`native-gui/src/screens_failure.c` set the spacing after it had measured the step, so the height it kept for the step (`st[i].h`:
what the buttons and the next step are placed by, and the card's own height) was the height without the spacing. Measured 12/12
(WSL Debian, Pango, 1920x1080): a line of the first step is 24 px high and 39 px apart from the next one. With two lines the text still
stops 8 px above the button; with three lines the last line goes down to row 346 and the button starts on row 338, 9 rows of the text
are under the button (the button is drawn after the text and hides what it covers).

What is read here is the picture (`--png`), not a number from the code: where the last row of ink of the steps is, where the button
starts, and where the card ends. A three-line step is a text of 26 words of 4 letters (233 bytes -- a state line is cut at 239 bytes and a
cut in the middle of a letter is not a text this test is about).
"""

from __future__ import annotations

import shutil

import pytest
from native import requires_native
from test_cloner_gui import _build_gui, _pkgconfig, _png_rgb, _token
from test_native_smart_table_1859 import render

GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui is built on the lab only",
)

WHITE = (255, 255, 255)
THREE_LINES = " ".join(["שמחה"] * 26)
ONE_LINE = "שלב"


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5522"))


def _card(binary, tmp_path, steps: list[str], button: bool) -> dict:
    """The "מה אפשר לעשות" card (the left one; the column x=500 lies inside it) at 1920x1080: where it starts and ends, where the
    first button starts, and the runs of rows that have ink in the card above the button (or above the card's end when there is none)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    block = "fail=bad|0|כותרת|s|cloner\n" + ("fail_btn=b0|שלום\n" if button else "") + "".join(f"fail_step={t}\n" for t in steps)
    render(binary, tmp_path, "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n" + block, "1920x1080")
    w, h, ch, px = _png_rgb(tmp_path / "p-failure-light.png")

    def at(x, y):
        return tuple(px[(y * w + x) * ch:(y * w + x) * ch + 3])
    whites = [y for y in range(150, h - 50) if at(500, y) == WHITE]
    top, bottom = whites[0], whites[-1]
    action = _token("--clr-action")
    blue = [y for y in range(top, bottom) for x in range(380, 930) if all(abs(a - b) <= 2 for a, b in zip(at(x, y), action, strict=True))]
    btn_top = min(blue) if blue else None
    inked = [y for y in range(top + 2, (btn_top if btn_top is not None else bottom - 1) - 1) if any(at(x, y) != WHITE for x in range(512, 900))]
    runs: list[list[int]] = []
    for y in inked:
        if runs and y == runs[-1][1] + 1:
            runs[-1][1] = y
        else:
            runs.append([y, y])
    return {"top": top, "bottom": bottom, "btn_top": btn_top, "runs": runs}


@GUI_BUILD
def test_the_last_line_of_a_three_line_first_step_stops_above_the_button(binary, tmp_path):
    """The text is drawn with no button (so nothing hides it), the button is drawn with the same text: the first row of the button has
    to be below the last row of ink of the text. Before the fix the text went 9 rows into the button's rows."""
    text = _card(binary, tmp_path / "text", [THREE_LINES], button=False)
    assert len(text["runs"]) == 4, f"the heading and the three lines of the step: {text['runs']}"
    with_button = _card(binary, tmp_path / "button", [THREE_LINES], button=True)
    last_ink = text["runs"][-1][1]
    assert with_button["btn_top"] - last_ink >= 10, (
        f"the text's last row is {last_ink}, the button starts on row {with_button['btn_top']}: the text is under the button")


@GUI_BUILD
def test_a_second_step_does_not_touch_the_last_line_of_a_wrapped_first_step(binary, tmp_path):
    """Before the fix the second step was placed 15 px per extra line too high: its first row of ink had no empty row between it and the
    first step's last line, and the two were one run of rows."""
    runs = _card(binary, tmp_path, [THREE_LINES, ONE_LINE], button=False)["runs"]
    assert len(runs) == 5, f"the heading, the three lines of the first step and the second step, each apart from the next: {runs}"
    assert runs[4][0] - runs[3][1] >= 6, f"the space between the first step and the second: {runs}"


@GUI_BUILD
def test_the_card_ends_the_same_distance_below_the_text_for_one_line_and_for_three(binary, tmp_path):
    """The card keeps the height of the lines it draws: what is left between the last row of the text and the end of the card
    does not depend on the number of lines. (A card that kept the height without the spacing was shorter by 15 px for each extra line.)"""
    gaps = []
    for name, step in (("one", ONE_LINE), ("three", THREE_LINES)):
        card = _card(binary, tmp_path / name, [step], button=False)
        gaps.append(card["bottom"] - card["runs"][-1][1])
    assert abs(gaps[0] - gaps[1]) <= 1, f"rows between the text and the end of the card, for one line and for three: {gaps}"
