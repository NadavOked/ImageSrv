"""#5553: the numbers in `docs/architecture/poseidon.md` ("אילו החלטות הוא מקבל היום") come from `server/brain/catalog.toml`.

The external review of the public repo found them still at v0.101.0 (55 items: 50, 4, 1) when the catalog said 61 (56, 4, 1). Nobody
compared the two, so the test does: it counts the catalog and reads the numbers back out of the sentence.
"""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = (ROOT / "docs" / "architecture" / "poseidon.md").read_text(encoding="utf-8")


def catalog_counts() -> tuple[int, int, int, int]:
    """(items with a mode, shadow = the old code decides, decides = the brain decides, enforce)."""
    items = tomllib.loads((ROOT / "server" / "brain" / "catalog.toml").read_text(encoding="utf-8"))["item"]
    moded = [i for i in items if i.get("mode")]
    enforce = [i for i in moded if i["mode"] == "enforce"]
    rest = [i for i in moded if i["mode"] != "enforce"]
    decides = [i for i in rest if i.get("brain_state") == "decides"]
    shadow = [i for i in rest if i.get("brain_state") == "shadow"]
    assert len(shadow) + len(decides) + len(enforce) == len(moded), "an item with a mode and no brain_state: the doc has no row for it"
    return len(moded), len(shadow), len(decides), len(enforce)


def doc_counts() -> tuple[int, int, int, int]:
    m = re.search(r"בקטלוג (\d+) פריטי החלטה עם מצב: \*\*(\d+) רושמים בצל[^*]*\*\*,\s*\*\*(\d+) מחליטים\*\*[^*]*\*\*(אחד|\d+) אוכף\*\*", DOC)
    assert m, "poseidon.md no longer carries the sentence with the counts of the catalog"
    enforce = 1 if m.group(4) == "אחד" else int(m.group(4))
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), enforce


def test_the_doc_counts_are_the_catalogs():
    assert doc_counts() == catalog_counts()


def test_the_counts_are_not_the_v0_101_0_ones():
    assert doc_counts() != (55, 50, 4, 1)
    assert "v0.101.0" not in DOC.split("## אילו החלטות הוא מקבל היום", 1)[1].split("## צל מול אכיפה", 1)[0]
