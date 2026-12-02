"""#3123 (mockup bundle B, item 5, approved 01/12): "השאר דלוקים…" on the room page.

The behaviour (the window, the switches, what is sent) is `deploy_room_page.test.cjs` under node. This is the contract the queue can run:
the card carries both buttons in the same red-text-with-border look, and the window is the red sheet that sends the chosen MACs to the
existing `POST /room/keep-on`, with no typed word.
"""
import re

from console_src import console_js


def _fn(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
    nxt = re.search(r"\n(?:async )?function \w+\(|\n/\*", src[start + 10:])
    return src[start:start + 10 + (nxt.start() if nxt else 4000)]


def test_room_card_has_keep_on_beside_power_off_both_red_text_with_border():
    card = _fn(console_js(), "roomGridCard")
    keep = 'class="btn sm danger" onclick="keepOnRoom()">השאר דלוקים…</button>'
    off = 'class="btn sm danger" onclick="poweroffRoom(\'${encodeId("grp_CLONERS")}\')">כבה את כל המשכפלים…</button>'
    assert keep in card and off in card, "both buttons turn computers off: both are red text with a border"
    assert card.index(keep) < card.index(off), "keep-on first, then power-off"
    assert "const acts = admin ?" in card, "admin only, like the power-off button"


def test_keep_on_window_is_the_red_sheet_that_sends_the_chosen_macs():
    fn = _fn(console_js(), "keepOnRoom")
    assert "danger: true" in fn and 'submitLabel: "כבה את השאר"' in fn and 'title: "אילו משכפלים להשאיר דלוקים?"' in fn
    assert 'type: "checkbox"' in fn, "a switch per cloner"
    assert 'post("/room/keep-on", { keep })' in fn
    assert "!keep.length" in fn, "an empty choice is not 'power everything off'"
    for forbidden in ("prompt(", "confirm(", "confirm_name", "הקלד"):
        assert forbidden not in fn, f"no typed word in the window: {forbidden}"
