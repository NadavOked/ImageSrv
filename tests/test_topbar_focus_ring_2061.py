"""#2061 C5 (mockup 16, approved 01/12): the focus ring on the dark top bar is white, not indigo.

The bar is dark in both themes, and the indigo ring on it measured 2.73:1 (below the 3:1 WCAG 2.2
asks of a focus indicator). The ring takes the header's own text colour, which is white on the header.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "server" / "static"
CSS = (STATIC / "console.css").read_text(encoding="utf-8")
TOKENS = (STATIC / "design-tokens.css").read_text(encoding="utf-8")


def _lum(hexc: str) -> float:
    r, g, b = (int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def test_the_topbar_buttons_take_the_header_text_colour_as_their_ring():
    m = re.search(r"\.topbar button:focus-visible[^{]*\{([^}]*)\}", CSS)
    assert m, "no topbar focus-ring rule"
    assert "outline-color:var(--clr-header-text)" in m.group(1)
    assert '.topbar .icon-btn:focus-visible' in m.group(0) + CSS


def test_that_colour_against_the_header_is_at_least_3_to_1():
    head = re.search(r"--clr-header:\s*(#[0-9A-Fa-f]{6})", TOKENS).group(1)
    text = re.search(r"--clr-header-text:\s*(#[0-9A-Fa-f]{6})", TOKENS).group(1)
    hi, lo = sorted((_lum(head), _lum(text)), reverse=True)
    assert (hi + 0.05) / (lo + 0.05) >= 3
