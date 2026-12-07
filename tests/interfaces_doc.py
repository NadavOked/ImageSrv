"""The interfaces contract (`docs/architecture/interfaces.md`), as the one text it used to be (#2579).

The document was split by domain: `interfaces.md` keeps the preamble and a table of contents, and every
section sits in one `interfaces-<domain>.md` next to it. Tests that look for a field, a rule or a
section number in the contract read it through here instead of opening `interfaces.md` directly, so
moving a section between the part files does not move it out from under them. The list of parts comes
from the table of contents, never from a hard-coded one.
"""
import re
from pathlib import Path

ARCHITECTURE = Path(__file__).resolve().parent.parent / "docs" / "architecture"
INDEX = ARCHITECTURE / "interfaces.md"
_PART = re.compile(r"\]\((interfaces-[a-z]+\.md)\)")


def part_names() -> list[str]:
    """The part files named by the table of contents, each once, in the order the table first names them."""
    names: list[str] = []
    for name in _PART.findall(INDEX.read_text(encoding="utf-8")):
        if name not in names:
            names.append(name)
    if not names:
        raise AssertionError("interfaces.md names no part file: the table of contents is gone")
    return names


def interfaces_text() -> str:
    """The index and every part, concatenated: the whole contract."""
    return "\n".join((ARCHITECTURE / n).read_text(encoding="utf-8") for n in [INDEX.name, *part_names()])
