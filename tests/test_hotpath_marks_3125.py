"""#3125: the two hot-path reads in diskinfo.sh are excluded from the touch map on purpose; the reason sits next to the code."""
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "agent/lib/hw/diskinfo.sh").read_text(encoding="utf-8")


def _body(name: str) -> str:
    start = SRC.index(name + "() {")
    return SRC[start:SRC.index("\n}\n", start)]


def test_disk_scheme_says_why_it_is_not_measured_and_still_reports_unknown():
    body = _body("disk_scheme")
    assert "HOT-PATH-3125 (B-DSK-51)" in body
    assert 'echo "unknown"' in body


def test_disk_serial_says_why_hdparm_is_quiet():
    body = _body("disk_serial")
    assert "HOT-PATH-3125 (B-DSK-52)" in body
