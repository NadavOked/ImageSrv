"""#2922: the remote-control screen (remote.css, the phone view of `?ui=remote`) keeps padding/margin/gap on the 4px scale.

Next screen after the shared .btn/.card, the settings, account, learning and the eight console screens. Mockup m2922 (bundle B
item 1, approved 01/12): the lengths are read the way a browser reads them (comments gone, one declaration at a time) and each
positive length must be a multiple of 4px. A tie between two scale values goes up (6 -> 8, 10 -> 12, 14 -> 16, 18 -> 20), 5 and 7
go to the nearest, 2 goes to 4: the owner's rule of 20/11. A NEGATIVE length is not spacing but a correction of a position
(`.ring` pulls itself back by half of its own 44px, `.why` tucks under its heading) and stays as it is.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "server" / "static" / "remote.css"
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap)(-[a-z-]+)?$")
#: what each off-scale rule became (the selector and the declaration the screen carries now)
AFTER = {
    ".hdr": "padding:0 8px 0 4px",
    ".foot": "padding:12px 16px 12px",
    ".tab": "gap:4px",
    ".row-i": "padding:12px 16px",
    ".field label": "margin:0 0 8px",
    ".where": "gap:4px 12px",
    ".round": "padding:16px",
    ".qask": "padding:16px",
    ".hero": "margin:0 4px 16px",
    ".bay": "padding:12px 12px",
    ".bay .st": "gap:8px",
    ".pick": "padding:12px 16px",
    ".sheet ul": "padding-inline-start:20px",
    ".toast": "padding:12px 16px",
    ".btn.sm": "padding:0 20px",
}


def _rules():
    text = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2)


def _body(selector: str) -> str:
    return ";".join(b.replace(" ", "") for s, b in _rules() if s == selector)


def test_every_remote_spacing_length_is_a_multiple_of_4px():
    bad = []
    for sel, body in _rules():
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if not SPACING.match(prop.strip()):
                continue
            for n in re.findall(r"(?<![\w.-])(\d+(?:\.\d+)?)px", val):    # a minus sign before it = a position correction
                if float(n) % 4 and not re.search(rf"-{re.escape(n)}px", val):
                    bad.append(f"{sel} {{ {prop.strip()}: {val.strip()} }}")
    assert bad == [], "\n".join(bad)


def test_the_remote_rules_carry_the_values_of_the_scale():
    for sel, decl in AFTER.items():
        assert decl.replace(" ", "") in _body(sel), f"{sel} lacks {decl}"


def test_the_bay_indent_still_lines_up_with_the_text_of_a_pick_row():
    """`.bays` is indented to the text of `.pick`: its inline padding + the 24px radio/check + the row's gap."""
    pick = _body(".pick")
    pad = re.search(r"(?:^|;)padding:(\d+)px(\d+)px", pick)           # _body() has no spaces: "12px16px"
    gap = int(re.search(r"(?:^|;)gap:(\d+)px", pick).group(1))
    radio = int(re.search(r"width:(\d+)px", _body(".radio,.check")).group(1))
    indent = int(re.search(r"padding-inline-start:(\d+)px", _body(".bays")).group(1))
    assert indent == int(pad.group(2)) + radio + gap, (indent, pad.groups(), radio, gap)


def test_the_scan_sees_the_rules_it_claims_to_check():
    sels = [s for s, _ in _rules()]
    assert len(sels) >= 60 and all(sel in sels for sel in AFTER)
