"""#5551, #5552, #5559: what the external review of the public repo found in README.md, checked against the file.

The README is the first page of the public repo. Three things must hold on it, and a link that points nowhere is the cheapest way to
lose a reader, so the test reads every relative link and anchor of the README from the disk (no network).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _slug(heading: str) -> str:
    """GitHub's anchor of a heading: lower case, punctuation dropped, spaces to hyphens (Hebrew letters are word characters)."""
    kept = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return kept.replace(" ", "-")


def _section(title: str) -> str:
    """The text of the `## title` section, up to the next `## `."""
    m = re.search(r"^## " + re.escape(title) + r"\n(.*?)(?=^## |\Z)", README, re.S | re.M)
    assert m, f"README.md has no '## {title}' section"
    return m.group(1)


def test_every_relative_link_and_anchor_resolves():
    anchors = {_slug(h) for h in re.findall(r"^#{1,6} (.+)$", README, re.M)}
    bad = []
    for target in re.findall(r"\]\(([^)\s]+)\)", README):
        if re.match(r"[a-z]+://|mailto:", target):
            continue
        path, _, frag = target.partition("#")
        if path and not (ROOT / path).exists():
            bad.append(target)
        elif not path and frag not in anchors:
            bad.append(target)
    assert bad == [], f"README.md links that point nowhere: {bad}"


def test_start_path_has_four_steps_in_order_with_links():
    steps = re.findall(r"^(\d)\. \*\*(.+?)\.\*\*(.*)$", _section("מסלול התחלה"), re.M)
    assert [(n, name) for n, name, _ in steps] == [
        ("1", "הורדה"), ("2", "התקנת שרת"), ("3", "הכנת רשת"), ("4", "קליטה ופריסה")]
    assert all("](" in rest for _, _, rest in steps), "a step of the start path has no link"
    assert README.index("## מסלול התחלה") < README.index("architecture-v1.svg"), "the start path is below the diagrams"


def test_start_path_does_not_promise_an_iso_on_the_latest_release():
    """v0.106.1 shipped without an ISO or a USB image (#5559): the link must not be `releases/latest` with "ISO and USB" next to it."""
    step = re.search(r"^1\. \*\*הורדה\.\*\*(.*)$", _section("מסלול התחלה"), re.M).group(1)
    assert "/releases/latest" not in step and "/releases)" in step
    assert "בלי ISO" in step


def test_round_time_is_not_the_stream_time():
    assert "זמן השלמת הסבב תלוי" in README and "אחרי השידור" in README
    assert "זמן השידור אינו גדל" not in README, "the old sentence that promises a time that does not grow"


def test_contribution_policy_is_linked_and_listed():
    sec = _section("דיווח על באגים ותרומה")
    assert "ImageSrv/contribute)" in sec and "](SECURITY.md)" in sec and "issues/new/choose" in sec
    assert "(#דיווח-על-באגים-ותרומה)" in README


def test_community_mechanism_is_presented_as_optional_and_collecting():
    sec = _section("שיתוף מרצון של דגמי דיסקים")
    for word in ("אופציונלי", "כבוי כברירת מחדל", "אוסף נתונים", "learn_from_community", "community/hardware-models.json"):
        assert word in sec, word
