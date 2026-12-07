"""#2579 -- `docs/architecture/interfaces.md` was 12,356 lines in one file; it is an index now, and every section sits in one part file.

What this holds, so the split cannot rot back into one file or lose a section:
* the table of contents names every part file, and every `interfaces-*.md` next to it is named there;
* each numbered section (1..51, except the removed ones) is a heading in exactly one part, the table row of that number points at THAT part, and
  inside a part the sections keep their numeric order;
* the unnumbered sections (#3655, #3659) are in the parts too, and no section is left in the index;
* no part is larger than the cap (the point of the split is a file one can read; the old one was 12,356 lines);
* every relative link to a document in the eight files resolves.

`tests/interfaces_doc.interfaces_text()` is how other tests read the contract as one text.
"""

from __future__ import annotations

import re
from pathlib import Path

from interfaces_doc import ARCHITECTURE, INDEX, interfaces_text, part_names

#: The largest part today is ~3,300 lines (the agent protocol, which holds the two biggest sections: 1,485 and 988 lines).
PART_LINE_CAP = 4000
INDEX_LINE_CAP = 200
LAST_SECTION = 51
#: numbers that left the contract (the setup wizard, #3414): no heading and no table row, and never reused.
REMOVED = {30}
EXPECTED = [n for n in range(1, LAST_SECTION + 1) if n not in REMOVED]
_NUMBERED = re.compile(r"^## (\d+)\. ")
_LINK = re.compile(r"\]\(([^)\s#]+\.md)(?:#[^)]*)?\)")        # a link to a document; `x["power"](action)` is code
_ROW = re.compile(r"^\| (\d+|—) \|.*\]\((interfaces-[a-z]+\.md)\) \|", re.M)


def _headings(text: str) -> list[str]:
    """The `## ` headings outside code fences."""
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            out.append(line)
    return out


def _text(name: str) -> str:
    return (ARCHITECTURE / name).read_text(encoding="utf-8")


def test_the_table_of_contents_names_every_part_and_only_the_parts_that_exist():
    named = part_names()
    on_disk = sorted(p.name for p in ARCHITECTURE.glob("interfaces-*.md"))
    assert sorted(named) == on_disk, (named, on_disk)


def test_every_numbered_section_is_in_exactly_one_part_and_the_table_points_at_it():
    where: dict[int, list[str]] = {}
    for name in part_names():
        for head in _headings(_text(name)):
            m = _NUMBERED.match(head)
            if m:
                where.setdefault(int(m.group(1)), []).append(name)
    assert sorted(where) == EXPECTED, sorted(set(EXPECTED) ^ set(where))
    assert {n: parts for n, parts in where.items() if len(parts) != 1} == {}
    rows = {int(n): part for n, part in _ROW.findall(_text(INDEX.name)) if n != "—"}
    assert rows == {n: parts[0] for n, parts in where.items()}


def test_inside_a_part_the_sections_keep_their_numeric_order():
    for name in part_names():
        numbers = [int(m.group(1)) for h in _headings(_text(name)) if (m := _NUMBERED.match(h))]
        assert numbers == sorted(numbers), (name, numbers)


def test_the_unnumbered_sections_moved_with_the_rest_and_the_index_holds_no_section():
    parts = "\n".join(_text(n) for n in part_names())
    for marker in ("#3655 (אפיק #3653)", "#3659 (אפיק #3653)"):
        assert marker in parts, marker
    leftover = [h for h in _headings(_text(INDEX.name)) if not h.startswith("## תוכן עניינים")]
    assert leftover == [], leftover


def test_no_part_is_the_old_giant_again():
    sizes = {n: len(_text(n).split("\n")) for n in [INDEX.name, *part_names()]}
    assert sizes[INDEX.name] <= INDEX_LINE_CAP, sizes
    assert {n: s for n, s in sizes.items() if n != INDEX.name and s > PART_LINE_CAP} == {}


def test_the_whole_contract_is_still_one_text_for_the_tests_that_read_it():
    text = interfaces_text()
    assert len(_headings(text)) >= len(EXPECTED) + 4        # the numbered sections and the four unnumbered ones
    assert "## 1. מניפסט אימג'" in text and "## 51. שער המעבר מצל לאכיפה" in text


def test_every_relative_link_to_a_document_in_the_eight_files_resolves():
    broken = []
    for name in [INDEX.name, *part_names()]:
        for target in _LINK.findall(_text(name)):
            if re.match(r"[a-z]+:", target):
                continue
            if not Path(ARCHITECTURE / target).resolve().exists():
                broken.append((name, target))
    assert broken == []
