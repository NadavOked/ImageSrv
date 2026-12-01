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
