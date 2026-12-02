"""#3078 -- every package the ISO asks for by name is in THIRD_PARTY_NOTICES.md.

On 13/11 (#3074) 21 of the 113 packages in `tools/iso/packages.txt` had no row in the
notices; they were added over months and nobody updated the document. Only the
firmware has such a test (tests/test_iso_build.py, WIRED_NIC_FIRMWARE).

A package is covered when its name appears in the document, or -- where the document
uses the product's common name for a group of library packages -- when the declared
anchor for it is a table row. The check catches a **missing** package, not a wrong
license: a name in the document is "mentioned", not "license verified" (#3074).

Negative control: remove a row of the document -- `uncovered()` names the package.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ROOT / "tools" / "iso" / "packages.txt"
NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"

#: package -> the product name its row carries. Every entry must be a real table row,
#: and an alias that no package needs any more is a failure (test_no_alias_is_stale).
ALIASES = {
    "fontconfig-config": "Fontconfig",
    "libfontconfig1": "Fontconfig",
    "libcairo2": "Cairo",
    "libdrm2": "libdrm",
    "libfreetype6": "FreeType",
    "libfribidi0": "FriBidi",
    "libglib2.0-0t64": "GLib",
    "libharfbuzz0b": "HarfBuzz",
    "libpango-1.0-0": "Pango",
    "libpangocairo-1.0-0": "Pango",
    "libpangoft2-1.0-0": "Pango",
    "libpixman-1-0": "Pixman",
    "openssl": "OpenSSL",
}


def requested(path: Path = PACKAGES) -> list[str]:
    names = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.append(line)
    return names


def _named(text: str, name: str) -> bool:
    return re.search(r"(?<![A-Za-z0-9.+-])" + re.escape(name) + r"(?![A-Za-z0-9+-])", text) is not None


def _row(text: str, anchor: str) -> bool:
    return re.search(r"^\|\s*\**" + re.escape(anchor) + r"\**\s*\|", text, re.M) is not None


def uncovered(text: str, packages: list[str]) -> list[str]:
    return sorted({p for p in packages
                   if not _named(text, p) and not (p in ALIASES and _row(text, ALIASES[p]))})


def test_the_package_list_is_read():
    assert len(requested()) >= 100, "tools/iso/packages.txt read as nearly empty -- the check below would be vacuous"


def test_every_requested_package_is_in_the_notices():
    missing = uncovered(NOTICES.read_text(encoding="utf-8"), requested())
    assert not missing, (
        f"packages in tools/iso/packages.txt with no mention in THIRD_PARTY_NOTICES.md: {missing}. "
        "Add a row (license read from the package's copyright file, #3074), or an ALIASES entry "
        "if the document names the product by its common name.")


def test_no_alias_is_stale():
    packages = set(requested())
    assert set(ALIASES) <= packages, f"ALIASES for packages no longer requested: {sorted(set(ALIASES) - packages)}"
    text = NOTICES.read_text(encoding="utf-8")
    assert [p for p in ALIASES if not _row(text, ALIASES[p])] == [], "an ALIASES anchor is not a table row"


def test_a_row_removed_from_the_document_is_caught():
    text = NOTICES.read_text(encoding="utf-8")
    without = "\n".join(line for line in text.splitlines() if not re.match(r"^\|\s*\**chrony\**\s*\|", line))
    assert without != text, "the chrony row was not found to remove -- the test checks nothing"
    assert uncovered(without, requested()) == ["chrony"]
