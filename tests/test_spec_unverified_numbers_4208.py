"""#4208 -- two performance numbers in the spec that no record backs (principle 5b).

* "about 13 min for 6 disks on 3 machines (12/09)": no such run. The record (the server DB, 12/09) has one machine that wrote
  40.7GB in 771 s, and three machines with a smaller image (5.4GB per disk) at about 2 minutes.
* "933 s ... 0% loss" is the stream time of the 10/09 run with 6 drawers, and the restore failed in that run (#648). The
  verification table must not give it a check mark for the restore.

The numbers are read from the spec text with the bidi marks (U+200F) removed.
"""

from __future__ import annotations

from pathlib import Path

SPEC = Path(__file__).resolve().parent.parent / "docs" / "architecture" / "imagesrv-spec.md"


def _text() -> str:
    return SPEC.read_text(encoding="utf-8").replace("\u200f", "")


def _line_with(text: str, needle: str) -> str:
    rows = [row for row in text.splitlines() if needle in row]
    assert len(rows) == 1, f"expected one line with {needle!r}, found {len(rows)}"
    return rows[0]


def test_the_13_minutes_are_one_machine_not_six_disks_on_three():
    text = _text().replace("\n", " ")
    assert "13 דק' ל-6 דיסקים ב-3 מכונות" not in text
    assert "771" in text and "למחשב אחד" in text, "the measured run (one machine, 771 s) is not in the spec"


def test_the_933_seconds_are_called_the_stream_time_and_the_failed_restore_is_named():
    text = _text().replace("\n", " ")
    assert "933 שניות" in text and "זמן הזרם בלבד" in text and "#648" in text


def test_the_verification_table_does_not_check_a_restore_that_failed():
    row = _line_with(_text(), "| קליטה + זרם + שחזור |")
    assert "✗ השחזור באותה ריצה נכשל" in row, row
    assert "✓ office365 6 דיסקים 0% איבוד" not in row, row
