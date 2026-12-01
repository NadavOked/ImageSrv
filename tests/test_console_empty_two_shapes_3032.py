"""#3032 (owner 12/11, mockup 17 approved 01/12): the console's empty state has two shapes only.

With an action: icon, [title], sentence, button (`.empty.act`). Without: one quiet gray row (`.empty`).
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "server" / "static"


def _ui_empty() -> str:
    text = (STATIC / "console.js").read_text(encoding="utf-8")
    start = text.index("  empty(text, action")
    return text[start:text.index("\n", start)]


def test_with_an_action_the_empty_state_has_icon_sentence_and_button():
    src = _ui_empty()
    assert 'class="empty act"' in src and 'class="eic"' in src and '<div class="ea">${action}</div>' in src


def test_without_an_action_it_is_one_plain_row_with_no_icon():
    quiet = _ui_empty().split(": `", 1)[1]
    assert '<div class="empty">' in quiet and "eic" not in quiet and "<button" not in quiet


def test_no_file_draws_the_icon_shape_by_hand():
    hand = [f.name for f in STATIC.glob("*.js")
            if re.search(r'<div class="empty">\s*<span class="eic">', f.read_text(encoding="utf-8"))]
    assert hand == []


def test_the_icon_exists_and_the_css_draws_both_shapes():
    js = (STATIC / "console.js").read_text(encoding="utf-8")
    css = (STATIC / "console.css").read_text(encoding="utf-8")
    assert '"t-empty":' in js
    assert ".empty.act:not(.disk)" in css and ".empty:not(.disk),.page .empty:not(.disk){border:0" in css
