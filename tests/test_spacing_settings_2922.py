"""#2922: the settings screen (every `.page.settings` rule) keeps padding/margin/gap on the 4px scale.

Second screen after the shared .btn/.card (test_spacing_scale_2922.py). Mockup m2922-spacing-settings:
the lengths are read the way a browser reads them (comments gone, one declaration at a time) and each
must be a multiple of 4px. A tie between two scale values goes up (2 -> 4, 6 -> 8, 10 -> 12, 22 -> 24),
the owner's rule of 20/11. The other screens are separate PRs.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "server" / "static"
FILES = ("console.css", "email_alerts.css")
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap)(-[a-z-]+)?$")
CHROME = {  # the page chrome the mockup moves on the settings screen only
    ".page.settings .crumbs": "gap:8px",
    ".page.settings .tabs": "margin-top:12px",
    ".page.settings .tab": "padding:8px 12px",
    ".page.settings label": "margin-bottom:8px",
}


def _rules():
    for name in FILES:
        text = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
        for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
            yield re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2)


def _settings_rules():
    return [(s, b) for s, b in _rules() if ".page.settings" in s]


def test_every_settings_spacing_length_is_a_multiple_of_4px():
    bad = []
    for sel, body in _settings_rules():
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if not SPACING.match(prop.strip()):
                continue
            for n in re.findall(r"(?<![\w.-])(-?\d+(?:\.\d+)?)px", val):
                if float(n) % 4:
                    bad.append(f"{sel} {{ {prop.strip()}: {val.strip()} }}")
    assert bad == [], "\n".join(bad)


def test_the_settings_page_chrome_follows_the_mockup():
    found = {s: b.replace(" ", "") for s, b in _settings_rules()}
    for sel, decl in CHROME.items():
        assert decl.replace(" ", "") in found.get(sel, ""), f"{sel} lacks {decl}"


def test_the_scan_sees_the_rules_it_claims_to_check():
    sels = [s for s, _ in _settings_rules()]
    assert len(sels) > 30 and ".page.settings .set-grp" in sels
