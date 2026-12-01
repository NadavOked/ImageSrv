"""#2922: the content of the eight screens (overview, images, machines, log, drivers,
disks, services, network) keeps every padding/margin/gap on the 4px scale.

Spacing rules in console.css are read the way a browser reads them (comments gone,
one declaration at a time) and every length in them must be a multiple of 4px.
A tie between two scale values rounds up (6 -> 8, 10 -> 12, 14 -> 16), one pixel
becomes 0 and two become 4 -- the owner's rule of 20/11, approved again on 01/12.
SCREENS lists the rules that the eight screens use (measured on the real console with
demo data: every rule that styles an element inside the page and declares an off-scale
length). The header and the navigation tree are not in the list.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "server" / "static" / "console.css"
JS = Path(__file__).resolve().parents[1] / "server" / "static" / "console.js"

SCREENS = {
    '.kpi',
    '.n-chip',
    '.ok',
    '.page .attn-i .dot',
    '.page .attn-i .tech code',
    '.page .attn>summary .cnt',
    '.page .body',
    '.page .crumbs',
    '.page .dg .boot',
    '.page .dg .dskico',
    '.page .dg td',
    '.page .dg td .st:not(:empty)',
    '.page .dg th',
    '.page .dg-bar .fcrumb',
    '.page .dg.kebab-col th:last-child,.page .dg.kebab-col td:last-child',
    '.page .dk-chk',
    '.page .empty .btn',
    '.page .ftree .f',
    '.page .ftree .kids',
    '.page .kpi',
    '.page .kpi .v',
    '.page .kpi-store .bar-row',
    '.page .note',
    '.page .obj',
    '.page .obj-actions',
    '.page .obj-sub',
    '.page .obj.compact',
    '.page .pill',
    '.page .pill,.task-table .pill',
    '.page .round .rh',
    '.page .split>.side',
    '.page .st',
    '.page .tab',
    '.page .tabs',
    '.page .tile',
    '.page .tile .led',
    '.page .tiles',
    '.svc-legend',
    '.svc-page .dg td .pill+.sub',
    '.tab',
    '.tabs',
    'input[type=text],input[type=password],input[type=number],select,textarea',
    'label',
    'td',
    'th',
}
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap|grid-gap)(-[a-z-]+)?$")


def _norm(sel):
    sel = re.sub(r"[\"']", "", sel)
    sel = re.sub(r"\s*([>+~,])\s*", r"\1", sel)
    return re.sub(r"\s+", " ", sel).strip()


def _rules():
    text = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        yield _norm(m.group(1)), m.group(2)


def _off_scale():
    seen, bad = set(), []
    for sel, body in _rules():
        if sel not in SCREENS:
            continue
        seen.add(sel)
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if not SPACING.match(prop.strip()):
                continue
            for n in re.findall(r"(?<![\w.-])(-?\d+(?:\.\d+)?)px", val):
                if float(n) % 4:
                    bad.append(f"{sel} {{ {prop.strip()}: {val.strip()} }}")
    return seen, bad


def test_every_rule_of_the_eight_screens_is_found():
    seen, _ = _off_scale()
    assert seen == SCREENS, sorted(SCREENS - seen)


def test_no_spacing_of_the_eight_screens_is_off_the_4px_scale():
    _, bad = _off_scale()
    assert bad == [], chr(10).join(bad)


def test_the_images_hint_line_is_on_the_scale_too():
    # the one inline style the measurement found inside the eight screens
    line = next(x for x in JS.read_text(encoding="utf-8").splitlines() if "גרירת אימג" in x and "margin-top" in x)
    assert "margin-top:16px" in line
