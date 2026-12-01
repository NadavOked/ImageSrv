"""#2922: the "החשבון שלי" screen (every `.page.acct` rule) keeps padding/margin/gap on the 4px scale.

Third step after the shared .btn/.card and the settings screen (test_spacing_settings_2922.py). The page root carries `acct`, and the
chrome the screen shares with the others (breadcrumb gap, status gap, the segmented control's padding) is moved under it only, so no other
screen changes in this PR. Ties between two scale values go up (2 -> 4, 6 -> 8), the owner's rule of 20/11. The `.pill` in the header
(1px 9px) is the shared pill component and moves with the screens that share it.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "server" / "static"
SPACING = re.compile(r"^(padding|margin|gap|row-gap|column-gap)(-[a-z-]+)?$")
CHROME = {".page.acct .crumbs": "gap:8px", ".page.acct .st": "gap:8px", ".page.acct .seg": "padding:4px"}


def _acct_rules():
    text = re.sub(r"/\*.*?\*/", "", (STATIC / "console.css").read_text(encoding="utf-8"), flags=re.S)
    return [(re.sub(r"\s+", " ", m.group(1)).strip(), m.group(2))
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text) if ".page.acct" in m.group(1)]


def test_the_account_page_root_carries_the_scope():
    js = (STATIC / "console.js").read_text(encoding="utf-8")
    assert '<div class="page acct">${header}<div class="body">${accountCardsHtml(true)}</div></div>' in js


def test_every_account_spacing_length_is_a_multiple_of_4px():
    bad = []
    for sel, body in _acct_rules():
        for decl in body.split(";"):
            prop, _, val = decl.partition(":")
            if SPACING.match(prop.strip()):
                bad += [f"{sel} {{ {prop.strip()}: {val.strip()} }}"
                        for n in re.findall(r"(?<![\w.-])(-?\d+(?:\.\d+)?)px", val) if float(n) % 4]
    assert bad == [], "\n".join(bad)


def test_the_account_chrome_rules_are_there():
    found = {s: b.replace(" ", "") for s, b in _acct_rules()}
    for sel, decl in CHROME.items():
        assert decl in found.get(sel, ""), f"{sel} lacks {decl}"
