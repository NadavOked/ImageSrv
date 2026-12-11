"""#5119 (owner 10/10): no typed word to confirm anywhere -- also not in the public docs.

The console and the GUI show a confirm window (consequences + a red button) and send the name
the server compares (`confirm`/`confirm_name`) by themselves. Section 22 of the spec and a few
architecture / install-guide lines still said a person types the machine, card, image or IQN name.
A line may say "no typing" (`בלי`/`אין` before it); it may not say a person types.

Only docs that exist in the public repo are read here (docs/architecture/*.md, docs/guides/server-install.md): this file
ships in the public repo, where private docs do not exist.

Negative control: the docs back at the base of the PR -- this test fails on them.
"""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
# Every architecture doc that exists here (a glob, so a private one missing in the public repo is no failure).
PUBLIC = tuple(sorted(str(p.relative_to(DOCS)).replace("\\", "/") for p in (DOCS / "architecture").glob("*.md"))) + (
    "guides/server-install.md",
)
# "typing a name" as the confirmation. `(?<!בלי )(?<!אין )` keeps "בלי הקלדת שם" legal.
TYPED = re.compile(
    r"(?<!בלי )(?<!אין )הקלדת (?:שם|השם|ה-IQN)|בהקלדת שם|מאחורי הקלדת|דורש(?:ת)? הקלדת|באישור הקלדת|מה מקלידים"
)


def _hits(rel: str) -> list[str]:
    text = (DOCS / rel).read_text(encoding="utf-8").replace("\u200f", "")
    return [f"{rel}:{n}: {line.strip()[:90]}" for n, line in enumerate(text.splitlines(), 1) if TYPED.search(line)]


def test_section_22_of_the_spec_confirms_with_a_window_not_a_typed_name():
    spec = (DOCS / "architecture/imagesrv-spec.md").read_text(encoding="utf-8")
    section = spec.split("## 22. ", 1)[1].split("\n## 23. ", 1)[0]
    assert "בהקלדת שם" not in section
    assert "כפתור אדום" in section


def test_no_public_doc_says_a_person_types_a_name_to_confirm():
    hits = [hit for rel in PUBLIC for hit in _hits(rel)]
    assert not hits, hits
