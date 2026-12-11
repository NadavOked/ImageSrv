"""#2922: every padding, margin and gap in the console's stylesheets is on the 4px scale.

The last PR of the series (after the shared .btn/.card, settings, account, the eight console screens, the learning window,
the remote-control screen and the start-round window): the rest of `console.css` plus `email_alerts.css`, `nicsvc.css`,
`vmupdate.css` and `learning.css`. Mockup m2922 (bundle B item 1, approved 01/12); the owner's rule of 20/11: the nearest
multiple of 4, a tie goes up (2 -> 4, 6 -> 8, 10 -> 12, 14 -> 16, 22 -> 24), 3 and 5 to 4, 7 and 9 to 8.
Left as they are: 0, the 1px hairline, a negative offset (it pulls an element back by its own size), and any length inside
calc()/var()/env()/min()/max()/clamp() (it depends on another value). The lengths are read the way a browser reads them
(comments gone, one declaration at a time). The native GUI's alert box is bound to `.win .confirm-box`
(`test_native_gui_theme.py`), so its padding moves with it.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "server" / "static"
FILES = ["console.css", "email_alerts.css", "learning.css", "nicsvc.css", "remote.css", "vmupdate.css"]
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap|grid-gap)(-[a-z-]+)?$")
COMPUTED = re.compile(r"calc\(|var\(|env\(|min\(|max\(|clamp\(")
LENGTH = re.compile(r"(?<![\w.-])(-?\d*\.?\d+)px")
#: what a few rules that were off-scale carry now (selector -> declaration)
AFTER = {
    ".win .confirm-box": "padding:12px 12px",
    ".action-strip": "gap:8px",
    ".detail-box": "padding:8px",
    ".danger-confirm": "margin:12px 0",
    ".drawer-body": "padding:16px",
}


def _rules(name):
    text = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2)


def _spacing(name):
    """(selector, property, value) of every spacing declaration that is plain pixels."""
    for sel, body in _rules(name):
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            prop, val = prop.strip(), val.strip()
            if SPACING.match(prop) and not COMPUTED.search(val):
                yield sel, prop, val


def test_every_spacing_length_is_on_the_4px_scale():
    bad = []
    for name in FILES:
        for sel, prop, val in _spacing(name):
            for n in LENGTH.findall(val):
                if float(n) > 0 and float(n) != 1 and float(n) % 4:
                    bad.append(f"{name}: {sel} {{ {prop}: {val} }}")
    assert bad == [], f"{len(bad)} off-scale declarations:\n" + "\n".join(bad[:40])


def test_the_scan_sees_the_declarations_it_claims_to_check():
    counts = {name: sum(1 for _ in _spacing(name)) for name in FILES}
    assert counts["console.css"] >= 700 and counts["vmupdate.css"] >= 40 and counts["nicsvc.css"] >= 25, counts
    assert counts["email_alerts.css"] >= 25 and counts["remote.css"] >= 30 and counts["learning.css"] >= 8, counts


def test_rules_that_were_off_scale_carry_the_values_of_the_scale():
    found: dict[str, str] = {}
    for name in FILES:
        for sel, body in _rules(name):
            found[sel] = found.get(sel, "") + ";" + body.replace(" ", "")
    for sel, decl in AFTER.items():
        assert decl.replace(" ", "") in found.get(sel, ""), f"{sel} lacks {decl}"


def test_the_native_alert_box_follows_the_console_rule():
    theme = (STATIC.parents[1] / "native-gui" / "src" / "theme.c").read_text(encoding="utf-8")
    rule = next(b for s, b in _rules("console.css") if s == ".win .confirm-box")
    pad = re.search(r"padding:\s*(\d+)px\s+(\d+)px", rule)
    y = re.search(r"const double N_ALERT_PAD_Y = ([\d.]+);", theme)
    assert pad and y and float(y[1]) == float(pad[1]), (pad and pad.groups(), y and y[1])


#: a spacing declaration written inline (`style="margin-top:6px"`) or in the <style> of a page: the value ends at a quote, a tag or a `;`
INLINE = re.compile(r"(?<![\w-])((?:padding|margin|gap|row-gap|column-gap)(?:-[a-z-]+)?)\s*:\s*([^;\"'<>`{}]+)")


def test_inline_styles_in_the_scripts_and_pages_are_on_the_scale_too():
    bad, seen = [], 0
    for path in sorted(STATIC.glob("*.js")) + sorted(STATIC.glob("*.html")):
        for m in INLINE.finditer(path.read_text(encoding="utf-8")):
            if COMPUTED.search(m.group(2)):
                continue
            lengths = LENGTH.findall(m.group(2))
            seen += bool(lengths)
            bad += [f"{path.name}: {m.group(1)}:{m.group(2).strip()}" for n in lengths
                    if float(n) > 0 and float(n) != 1 and float(n) % 4][:1]
    assert seen >= 40, seen
    assert bad == [], "\n".join(bad)
