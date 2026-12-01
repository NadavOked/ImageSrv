"""#699 / #1912: a pointer move repaints the cursor, not the whole screen.

#699 (Nadav: "the cursor feels laggy"): the GUI ran the full Pango ``app_draw`` on every frame, so every mouse move
redrew the entire screen. The fix is a scene cache: the scene is redrawn only when ``scene_dirty`` is set (state, screen,
typing, a click, a hover highlight that changed), and a move on its own sets ``need_present`` -- a blit of the cached scene
and the software cursor on top.

The event loop is ``main()`` of ``native-gui/src/main.c``: it cannot be run without a display, and the part of it that
matters here is five lines. So the guard reads those lines (the same way the repo's other "this exact line is the contract"
tests do) and holds the three halves of the contract:

* a ``UIEV_MOVE`` does **not** mark the scene dirty -- every other event does;
* the move asks for a present (the cursor must follow the mouse);
* the only way a move reaches ``scene_dirty`` is a *changed* hover (``h != last_hover``).

The GUI is drawn by ``app_draw`` only under ``if (scene_dirty)``, and the cached scene is blitted under ``if (need_present)``.
Negative control: see the PR body (``ship.py --mutate-base native-gui/src/main.c``).
"""

from __future__ import annotations

import re
from pathlib import Path

MAIN_C = Path(__file__).resolve().parent.parent / "native-gui" / "src" / "main.c"


def _loop() -> str:
    src = MAIN_C.read_text(encoding="utf-8")
    start = src.index("while (!done && input_next(in, &e))")
    return src[start:start + 2500]


def _block(text: str, opener: str) -> str:
    """The text between the ``{`` that follows ``opener`` and its matching ``}``."""
    i = text.index(opener)
    j = text.index("{", i)
    depth = 0
    for k in range(j, len(text)):
        depth += (text[k] == "{") - (text[k] == "}")
        if depth == 0:
            return text[j + 1:k]
    raise AssertionError(f"unbalanced braces after {opener!r}")


def test_a_move_on_its_own_does_not_mark_the_scene_dirty():
    body = _block(_loop(), "while (!done && input_next(in, &e))")
    assert re.search(r"if \(e\.type == UIEV_MOVE[^;{}]*\) moved = 1;\s*else scene_dirty = 1;", body), \
        "an event is either a (non-drag) move -> `moved`, or it dirties the scene: a move must not do both"


def test_a_move_asks_for_a_present_so_the_cursor_follows_the_mouse():
    moved = _block(_loop(), "if (moved)")
    assert re.search(r"need_present = 1;", moved), "no present after a move: the cursor would freeze"


def test_a_move_dirties_the_scene_only_through_a_changed_hover():
    moved = _block(_loop(), "if (moved)")
    # every `scene_dirty = 1` inside the move block sits under the "hover changed" test
    for line in moved.splitlines():
        if "scene_dirty = 1" in line:
            assert "h != last_hover" in line, f"a move reaches scene_dirty without a changed hover: {line.strip()!r}"
    assert "scene_dirty = 1" in moved, "the hover highlight no longer repaints the scene"


def test_the_full_draw_runs_only_for_a_dirty_scene_and_the_blit_only_for_a_present():
    src = MAIN_C.read_text(encoding="utf-8")
    start = src.index("while (!stop_now && !done)")
    loop = src[start:start + 1200]
    assert re.search(r"if \(scene_dirty\) \{[^}]*app_draw\(&a, cr, W, H\);", loop, re.S), "app_draw is no longer under scene_dirty"
    assert re.search(r"if \(need_present\) \{[^}]*app_draw_pointer\(&a, cr\);[^}]*backend_present", loop, re.S), \
        "the cursor overlay and the present are no longer under need_present"
    assert "app_draw(&a, cr, W, H)" not in re.search(r"if \(need_present\) \{.*?\n        \}", loop, re.S).group(0), \
        "the present path redraws the whole scene"
