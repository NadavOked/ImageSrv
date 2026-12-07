"""#3871: the troubleshooting guide tells the operator what to do with a secondary paired on the old console port.

A secondary paired before the 77xx map keeps its address on the old console port and the primary says it does not
answer. There is no migration (decided 01/12): the guide must say to unpair and pair again.

Breaks when: the section, its table-of-contents link, or the unpair-and-pair instruction is gone.
"""

from __future__ import annotations

from pathlib import Path

GUIDE = Path(__file__).resolve().parent.parent / "docs" / "guides" / "troubleshooting.md"


def test_the_section_is_there_linked_and_says_to_pair_again():
    text = GUIDE.read_text(encoding="utf-8")
    assert '<a id="faq-secondary-old-port"></a>' in text
    assert "(#faq-secondary-old-port)" in text                      # the table of contents links to it
    section = text.split('<a id="faq-secondary-old-port"></a>', 1)[1].split("---", 1)[0]
    assert "הפורט הישן של הקונסולה" in section and "לשדך אותו מחדש" in section
