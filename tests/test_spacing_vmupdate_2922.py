"""#2922: the VM-update screen (vmupdate.css: toolbar, stage, status cards, presence bar, sheets) keeps padding/margin/gap on the 4px scale.

Same rule and same scan as `test_spacing_remote_2922.py` (mockup m2922, approved 01/12): lengths are read the way a browser reads them
(comments gone, one declaration at a time), each positive length must be a multiple of 4px. A tie between two scale values goes up
(6 -> 8, 10 -> 12, 14 -> 16, 18 -> 20, 22 -> 24), 3 5 7 9 go to the nearest, 2 goes to 4. A NEGATIVE length (`.vmu-us .sd` tucks up by 2px)
is a position correction and stays.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "server" / "static" / "vmupdate.css"
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap)(-[a-z-]+)?$")
#: what each off-scale rule became (the selector and the declaration the screen carries now)
AFTER = {
    ".vmu-tool": "padding:8px12px",
    ".vmu-tool .grp": "gap:8px",
    ".vmu-chip": "padding:0 12px",
    ".vmu-sep": "margin-inline:4px",
    ".vmu-foot": "padding:8px16px",
    ".vmu-ctl": "gap:12px",
    ".prs": "padding:8px16px",
    ".prs-pop h3": "margin:8px12px4px",
    ".vmu-uc .uh": "padding:24px24px16px",
    ".vmu-uc .utxt p": "margin:4px00",
    ".vmu-uc .ufoot": "margin-top:16px",
    ".vmu-us": "padding:4px24px8px",
    ".vmu-bar": "margin-top:8px",
    ".n-dl dt, .n-dl dd": "padding:8px0",
    ".vmu-vopt": "padding:8px12px",
    ".vmu-dcard": "padding:12px12px",
}


def _rules():
    text = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"@media[^{]*\{", "", text)                        # the media blocks' own braces; their rules are scanned flat
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2)


def _body(selector: str) -> str:
    return ";".join(b.replace(" ", "") for s, b in _rules() if s == selector)


def test_every_vmupdate_spacing_length_is_a_multiple_of_4px():
    bad = []
    for sel, body in _rules():
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if not SPACING.match(prop.strip()):
                continue
            for n in re.findall(r"(?<![\w.-])(\d+(?:\.\d+)?)px", val):    # a minus sign before it = a position correction
                if float(n) % 4:
                    bad.append(f"{sel} {{ {prop.strip()}: {val.strip()} }}")
    assert bad == [], "\n".join(bad)


def test_the_vmupdate_rules_carry_the_values_of_the_scale():
    for sel, decl in AFTER.items():
        assert decl.replace(" ", "") in _body(sel).replace(" ", ""), f"{sel} lacks {decl}"


def test_the_overlay_inset_follows_the_stage_padding():
    """`.vmu-lay` covers the stage inside its padding: when the padding moved from 14px to 16px the inset has to move with it."""
    pad = int(re.search(r"(?:^|;)padding:(\d+)px", _body(".vmu-stage")).group(1))
    inset = int(re.search(r"(?:^|;)inset:(\d+)px", _body(".vmu-lay")).group(1))
    assert inset == pad == 16


def test_the_scan_sees_the_rules_it_claims_to_check():
    sels = [s for s, _ in _rules()]
    assert len(sels) >= 80 and all(sel in sels for sel in AFTER)
