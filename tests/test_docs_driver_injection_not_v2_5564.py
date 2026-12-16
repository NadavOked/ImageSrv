"""#5564: the install guide must not promise storage-driver injection to v2.

v2 is classrooms only (owner, 02/12); Windows drivers (#720, #1331) are milestone v1.0. The guide said
"planned for v2". The sentence now says "not supported today" and names v1.

Only `docs/guides/server-install.md` is read: it ships in the public repo.

Negative control: the guide back at the base of the PR -- both tests fail on it.
"""

from __future__ import annotations

import re
from pathlib import Path

GUIDE = Path(__file__).resolve().parent.parent / "docs" / "guides" / "server-install.md"


def _paragraph() -> str:
    """The paragraph that talks about injecting a storage driver (the bidi marks of the guide dropped)."""
    text = GUIDE.read_text(encoding="utf-8").replace("\u200f", "")
    found = [p for p in re.split(r"\n\s*\n", text) if "הזרקת דרייבר אחסון" in p]
    assert len(found) == 1, f"expected exactly one paragraph about storage-driver injection, got {len(found)}"
    return " ".join(found[0].split())


def test_the_driver_injection_line_does_not_plan_it_for_v2():
    assert not re.search(r"v2", _paragraph().replace("v2 הוא כיתות בלבד", "")), _paragraph()


def test_the_driver_injection_line_says_not_supported_today_and_names_v1():
    para = _paragraph()
    assert "אינה נתמכת היום" in para
    assert "מתוכננת ל־v1" in para
