"""#5555, #5556, #5557: the three documents the external review of the public repo asked for, read from the disk.

`docs/README.md` opens with a "who are you" table, `docs/guides/compatibility.md` quotes what the repo documents as tested (every row with
its source), and `docs/roadmap.md` states the three milestones without a date. Each link they carry must point at a file the repo has. That the two new pages
are in the public manifest is `test_the_shipped_manifest_classifies_every_path_in_this_repository` (the manifest itself is private, so a public test cannot read it).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS_README = ROOT / "docs" / "README.md"
COMPAT = ROOT / "docs" / "guides" / "compatibility.md"
ROADMAP = ROOT / "docs" / "roadmap.md"
LEVELS = {"ברזל", "וירטואלי", "בקוד", "לא נתמך", "לא מתועד", "ידוע כבעיה", "לא נבדק", "ברזל, וירטואלי", "ברזל, חלקי",
          "לא מתועד כנבדק"}


def _links(path: Path):
    for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text(encoding="utf-8")):
        if not re.match(r"[a-z]+:", target):
            yield target.partition("#")[0]


def test_every_relative_link_points_at_a_file():
    for doc in (DOCS_README, COMPAT, ROADMAP):
        missing = [t for t in _links(doc) if t and not (doc.parent / t).exists()]
        assert missing == [], f"{doc.name}: {missing}"


def test_docs_readme_opens_with_the_six_readers():
    text = DOCS_README.read_text(encoding="utf-8")
    head = text.split("## ארכיטקטורה", 1)[0]
    assert "## מי אתה? לאן ללכת?" in head
    for who in ("מתקין שרת", "מנהל IT", "מפעיל עם תקלה", "מפתח", "Trident", "Poseidon"):
        assert re.search(r"^\| \*\*[^|]*" + who, head, re.M), f"no row for {who} above the first document table"
    assert "guides/compatibility.md" in text and "roadmap.md" in text


def test_the_compatibility_rows_all_have_a_level_and_a_source_unless_nothing_is_written():
    rows = []
    for line in COMPAT.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 4 and cells[1] in LEVELS:
            rows.append(cells)
    assert len(rows) >= 30, "the matrix lost rows"
    for name, level, text, source in rows:
        assert text or level.startswith("לא מתועד"), f"{name}: no text"
        assert source or level.startswith("לא מתועד"), f"{name} ({level}) quotes nothing: a row without a source is not in the matrix"


def test_nothing_is_marked_tested_on_hardware_without_a_date_or_a_source_file():
    text = COMPAT.read_text(encoding="utf-8")
    assert "אין מקור שאומר שנבדקו" in text, "Dell and other models must say that nothing is written"
    for line in text.splitlines():
        if line.startswith("|") and "| ברזל |" in line:
            assert re.search(r"\d{2}/\d{2}|\]\(", line), f"a bare 'ברזל' row: {line[:80]}"


def test_roadmap_has_the_three_milestones_and_no_future_date():
    text = ROADMAP.read_text(encoding="utf-8")
    for milestone in ("v1.0", "אחרי v1, לפני v2", "v2.0: כיתות"):
        assert milestone in text, milestone
    assert "אין כאן תאריכים" in text
    assert "15/12/2026" in text
    assert not re.search(r"\b(Q[1-4]\s?20\d\d|20(2[7-9]|[3-9]\d))\b", text), "a date in the future"
