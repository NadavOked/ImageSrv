"""#4715 (#2974): the build machine's own capture screen says WHICH partition it is on, and says when it is still reading the map.

`test_native_mockup.py` greps the C source and `test_capture_estimate_2974.py` stops at the state file; nothing ran the
real screen. This builds the GUI, renders the `progress` card from a state file (`--png`, no display) and reads back the
text the screen laid out (`IMAGESRV_GUI_TEXTLOG`) -- the string that reaches the pixels, not the code that builds it.

Two things break it: the parser (`state.c`: `cap_seq`/`cap_parts`/`cap_map`) and the caption (`screens_capture.c`).
"""

from __future__ import annotations

import pytest

from test_cloner_gui import _build_gui
from test_native_smart_table_1859 import GUI_BUILD, render

#: `--screen progress`: a running capture and nothing else on the screen
RUNNING = "machine_name=BUILD-01\nserver_name=imagesrv-ta\nserver_addr=10.44.0.1\nhello_age=4\nhello_rc=200\nmessage=x|y\ntask=running\n"


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui4715"))


def _progress(binary, tmp_path, extra: str) -> list[str]:
    cards = render(binary, tmp_path, RUNNING + extra)
    assert "progress-light" in cards, sorted(cards)
    return cards["progress-light"]


@GUI_BUILD
def test_the_estimated_percent_says_which_partition_of_how_many(binary, tmp_path):
    lines = _progress(binary, tmp_path, "pct=1\npct_est=1\ncap_seq=2\ncap_parts=4\nbytes=1000000000\n")
    assert "1%" in lines
    assert "משוער · מחיצה 2 מתוך 4" in lines
    assert "הושלם" not in lines, "an estimate is not said as a fact"


@GUI_BUILD
def test_an_estimate_without_a_partition_number_says_only_that_it_is_one(binary, tmp_path):
    lines = _progress(binary, tmp_path, "pct=1\npct_est=1\nbytes=1000000000\n")
    assert "משוער" in lines
    assert not [l for l in lines if "מחיצה" in l and "מתוך" in l], lines
    # a partition number past the count is nothing the screen can say: no "מחיצה 5 מתוך 4"
    lines = _progress(binary, tmp_path, "pct=1\npct_est=1\ncap_seq=5\ncap_parts=4\nbytes=1000000000\n")
    assert not [l for l in lines if "מתוך" in l and "מחיצה" in l], lines


@GUI_BUILD
def test_while_the_partition_map_is_read_the_screen_says_so_and_no_percent(binary, tmp_path):
    lines = _progress(binary, tmp_path, "pct=-1\ncap_map=1\n")
    assert "קורא את מפת המחיצה…" in lines
    assert "האחוז והזמן יופיעו אחרי קריאת מפת המחיצה." in lines
    assert not [l for l in lines if l.endswith("%")], lines
