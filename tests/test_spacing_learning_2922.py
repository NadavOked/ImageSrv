"""#2922: the learning window (every `.learn-*` rule in learning.css) keeps padding/margin/gap on the 4px scale.

Next screen after the shared .btn/.card, the settings screen, the account screen and the eight console screens. Mockup m2922
(bundle B item 1, approved 01/12): the lengths are read the way a browser reads them (comments gone, one declaration at a
time) and each must be a multiple of 4px. A tie between two scale values goes up (6 -> 8, 10 -> 12, 14 -> 16), 7 and 5 go to
the nearest (8, 4), 2 goes to 4: the owner's rule of 20/11. The connection-map recommendation row (`.smap-reco`, the same file)
is another window and moves in its own PR.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "server" / "static" / "learning.css"
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap)(-[a-z-]+)?$")
#: what each off-scale rule became (the rule's selector and the declaration the window carries now)
AFTER = {
    ".learn-steps .st": "padding:8px 12px",
    ".learn-levels": "gap:12px",
    ".learn-levels>div": "padding:12px 12px",
    ".learn-levels small": "margin-top:4px",
    ".learn-levels .by": "margin-bottom:4px;padding:0 4px",
    ".learn-delta th": "padding:8px 8px",
    ".learn-delta td": "padding:8px 8px",
    ".learn-offer": "padding:12px 16px",
}


def _rules():
    text = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2)


def _learn_rules():
    return [(s, b) for s, b in _rules() if ".learn-" in s]


def test_every_learning_spacing_length_is_a_multiple_of_4px():
    bad = []
    for sel, body in _learn_rules():
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if not SPACING.match(prop.strip()):
                continue
            for n in re.findall(r"(?<![\w.-])(-?\d+(?:\.\d+)?)px", val):
                if float(n) % 4:
                    bad.append(f"{sel} {{ {prop.strip()}: {val.strip()} }}")
    assert bad == [], "\n".join(bad)


def test_the_learning_rules_carry_the_values_of_the_scale():
    found: dict[str, str] = {}
    for sel, body in _learn_rules():          # the same selector may sit in a media query too: keep every body
        found[sel] = found.get(sel, "") + ";" + body.replace(" ", "")
    for sel, decl in AFTER.items():
        for one in decl.split(";"):
            assert one.replace(" ", "") in found.get(sel, ""), f"{sel} lacks {one}"


def test_the_scan_sees_the_rules_it_claims_to_check():
    sels = [s for s, _ in _learn_rules()]
    assert len(sels) >= 15 and all(sel in sels for sel in AFTER)
