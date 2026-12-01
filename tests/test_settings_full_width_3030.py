"""#3030: the settings page spreads over the whole area like the other pages.

Nadav 12/11 decided to drop the 880px column on `.page.settings .set-col`
(uniformity with the other pages). The CSS did that in 31f44ca3c, but nothing
locked it: a later `max-width` on the column would bring the half-empty page back.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "server" / "static" / "console.css"
RULE = re.compile(r"([^{}]*)\{([^{}]*)\}")


def settings_col_rules(css: str) -> list[str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [body for sel, body in RULE.findall(css)
            if any(re.search(r"\.set-col$", part.strip()) for part in sel.split(","))]


def test_the_settings_column_has_no_width_cap():
    rules = settings_col_rules(CSS.read_text(encoding="utf-8"))
    assert rules, "the .set-col rule is gone: this test no longer reads the settings column"
    capped = [b for b in rules if re.search(r"(^|;)\s*max-(inline-)?size\s*:|(^|;)\s*max-width\s*:", b)]
    assert not capped, f"settings column is capped again: {capped}"
    assert any(re.search(r"width\s*:\s*100%", b) for b in rules), "the settings column no longer fills its area"


def test_the_helper_sees_a_cap_when_there_is_one():
    # guard against a helper that matches nothing and so lets every css through
    assert settings_col_rules(".a{x:y}.page.settings .set-col{width:100%;max-width:880px}") == ["width:100%;max-width:880px"]
    assert settings_col_rules(".page.settings .set-col{width:100%}") == ["width:100%"]
    assert settings_col_rules(".page.other .set-col2{max-width:1px}") == []


def test_the_settings_rows_stop_at_1100px_above_1600():
    """#3030 (Nadav 01/12): the cards fill the area, the rows inside them do not stretch past ~1100px."""
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    m = re.search(r"@media\s*\(min-width:\s*(\d+)px\)\s*\{\s*\.page\.settings dl\.mkv\s*\{([^{}]*)\}\s*\}", css)
    assert m, "no min-width media rule caps .page.settings dl.mkv"
    assert int(m.group(1)) >= 1600, "the cap must start above 1600px, not on the 1280/1366 laptops"
    cap = re.search(r"max-width\s*:\s*(\d+)px", m.group(2))
    assert cap and 1000 <= int(cap.group(1)) <= 1200, "the row cap is about 1100px"
    # the cap never leaks to a plain (unconditional) rule: at 1280 the rows still fill the card
    plain = re.sub(r"@media[^{]*\{[^{}]*\{[^{}]*\}\s*\}", "", css)
    assert not re.search(r"\.page\.settings dl\.mkv\s*\{[^{}]*max-width", plain), "unconditional row cap"


def test_the_row_cap_helper_is_not_blind():
    css = "@media(min-width:1201px){.page.settings dl.mkv{max-width:1100px}}"
    m = re.search(r"@media\s*\(min-width:\s*(\d+)px\)\s*\{\s*\.page\.settings dl\.mkv\s*\{([^{}]*)\}\s*\}", css)
    assert m and int(m.group(1)) < 1600
