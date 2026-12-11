"""#2903 (mockup 01/12, item 7): two cosmetic layout fixes on the machines page.

* at 1024 the machine name ("BUILD-PC") and its "לא נלמד" chip broke into lines: the name, the chip and the
  status pills do not wrap now (the table keeps its columns, the row stays one line per item);
* on a phone the tab row is cut at the edge with no hint that more tabs follow: a fade at the overflow edge.
"""
import re
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "server" / "static" / "console.css"


def rules(css: str):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.findall(r"([^{}@]+)\{([^{}]*)\}", css)


def body_for(css: str, selector_part: str):
    return [b for sel, b in rules(css) if any(selector_part == s.strip() for s in sel.split(","))]


def test_the_machine_name_the_learning_chip_and_the_pills_do_not_wrap():
    css = CSS.read_text(encoding="utf-8")
    for part in (".page .dg.kebab-col td a.name", ".page .dg.kebab-col td .n-chip", ".page .dg.kebab-col td .pill"):
        found = body_for(css, part)
        assert any("white-space:nowrap" in b.replace(" ", "") for b in found), f"{part} may wrap again"


def test_the_phone_tab_row_fades_at_its_overflow_edge():
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    media = re.findall(r"@media\s*\(max-width:\s*740px\)\s*\{(.*?\}\s*)\}", css, flags=re.S)
    hit = [m for m in media if ".page .tabs" in m and "mask-image:linear-gradient" in m.replace(" ", "")]
    assert hit, "the phone tab row has no fade at its edge"


def test_the_group_column_does_not_wrap_and_drops_out_before_the_table_scrolls():
    """#2903 (11/12): "מחשב בניית אימג'ים" broke into 3-4 lines and "מצב" was cut at 1024."""
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(encoding="utf-8"), flags=re.S)
    assert any("white-space:nowrap" in b.replace(" ", "") for b in body_for(css, ".page .dg.kebab-col td.c-opt-lg"))
    hit = re.findall(r"@container\s*\(max-width:\s*840px\)\s*\{([^{}]*\{[^{}]*\})\s*\}", css)
    assert any(".c-opt-lg" in m and "display:none" in m.replace(" ", "") for m in hit), "the group column no longer drops out at a medium card"


def test_the_scan_is_not_blind():
    assert body_for(".page .dg.kebab-col td a.name{white-space:nowrap}", ".page .dg.kebab-col td a.name") == ["white-space:nowrap"]
    assert body_for(".other{white-space:nowrap}", ".page .dg.kebab-col td a.name") == []
