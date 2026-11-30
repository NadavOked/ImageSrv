"""#4259: הערת B72 בקטלוג אינה מתארת את `crc_warn_threshold` כהגדרה ששורדת (הוסר ב-#2861).

הערה מטעה בקטלוג שולחת קורא לחפש הגדרה שאינה קיימת. הטסט קורא את הקטלוג ובודק שהערת B72 מזכירה את
ההסרה (#2861) ואינה טוענת שההגדרה שורדת, ושההגדרה אכן אינה בשום מקום ב-hello וב-settings
(הראיה לכך נבדקת ב-`test_crc_threshold_1366.py`).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "server" / "brain" / "catalog.toml"


def _b72_note() -> str:
    items = tomllib.loads(CATALOG.read_text(encoding="utf-8"))["item"]
    found = [i for i in items if i["id"] == "B72"]
    assert len(found) == 1
    return found[0]["note"]


def test_b72_note_does_not_say_the_setting_survives():
    assert "ששורדת" not in _b72_note()


def test_b72_note_says_the_threshold_was_removed_in_2861():
    note = _b72_note()
    assert "crc_warn_threshold" in note and "#2861" in note and "הוסר" in note
