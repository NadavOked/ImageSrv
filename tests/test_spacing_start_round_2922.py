"""#2922: the start-round window (every `.rn2` rule in console.css) keeps padding/margin/gap on the 4px scale.

Next screen after the shared .btn/.card, settings, account, the eight console screens, the learning window and the remote-control screen.
Mockup m2922 (bundle B item 1, approved 01/12); before/after: `docs/screenshots/2922-start-round-{before,after}.png`. The owner's rule of
20/11: a tie goes up (6 -> 8, 10 -> 12, 14 -> 16, 22 -> 24), 5 and 7 to the nearest, 3 to 4. `0` and the 1px hairline of a tag chip stay.
The lengths are read the way a browser reads them (comments gone, one declaration at a time). Other windows of console.css move in their own PRs.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "server" / "static" / "console.css"
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap)(-[a-z-]+)?$")
#: what each off-scale rule became (the rule's selector and the declaration the window carries now)
AFTER = {
    ".rn2 .rn-cols": "gap:20px",
    ".rn2 .pn": "padding:16px 16px",
    ".rn2 .tb .th": "padding:12px 16px",
    ".rn2 .dk": "gap:12px",
    ".rn2 .lgd": "gap:8px 24px",
    ".rn2 .n-seg button": "padding:8px 24px",
    ".rn2 .prop .waves": "gap:8px",
}


def _rules():
    text = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2)


def _rn2_rules():
    return [(s, b) for s, b in _rules() if ".rn2" in s]


def test_every_start_round_spacing_length_is_a_multiple_of_4px():
    bad = []
    for sel, body in _rn2_rules():
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if not SPACING.match(prop.strip()) or "calc(" in val or "var(" in val:
                continue
            for n in re.findall(r"(?<![\w.-])(-?\d+(?:\.\d+)?)px", val):
                if float(n) % 4 and float(n) != 1:
                    bad.append(f"{sel} {{ {prop.strip()}: {val.strip()} }}")
    assert bad == [], "\n".join(bad)


def test_the_start_round_rules_carry_the_values_of_the_scale():
    found: dict[str, str] = {}
    for sel, body in _rn2_rules():
        found[sel] = found.get(sel, "") + ";" + body.replace(" ", "")
    for sel, decl in AFTER.items():
        for one in decl.split(";"):
            assert one.replace(" ", "") in found.get(sel, ""), f"{sel} lacks {one}"


def test_the_scan_sees_the_rules_it_claims_to_check():
    sels = [s for s, _ in _rn2_rules()]
    assert len(sels) >= 40 and all(sel in sels for sel in AFTER)
