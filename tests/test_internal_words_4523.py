"""#4523: internal words that stayed on the operator's screens after the #2901 wording table.

Each text is read from the code that really produces it, with the old word absent:
the free-space line of the capture check ("loc_local"), the missing-component row of the health page
("chunkcast"), the add-disk list that could not be read ("lsblk") and the iSCSI disk card ("blkid").
The raw reason is not lost: it goes to the server log, where the operator's message points.
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server.brain import ingest                                       # noqa: E402
from server.library import indexwait                                  # noqa: E402
from server.storage import disks as storage_disks                     # noqa: E402
from server.storage import locations as sl                            # noqa: E402

REPO = Path(__file__).resolve().parent.parent
RAW = ("loc_local", "chunkcast", "lsblk", "blkid")


def test_the_capture_space_line_names_the_local_storage_not_its_id():
    got = ingest.space(used=10 * 10 ** 9, free=None, keep=0, missing=[])
    assert got.status == "unchecked"
    assert "מקום פנוי באחסון המקומי" in got.reason, got.reason
    assert "loc_local" not in got.reason


def test_the_preflight_of_the_capture_says_the_same_without_the_id():
    # capture._preflight_body keeps the same sentence; its text must agree with the brain's
    text = (REPO / "server" / "library" / "capture.py").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if "unchecked.append(" in ln]
    assert any("מקום פנוי באחסון המקומי" in ln for ln in lines), lines
    assert not [ln for ln in lines if "loc_local" in ln], lines


def test_the_missing_b3_component_row_does_not_name_chunkcast(monkeypatch):
    rows = [{"image_id": "img_a", "name": "win11", "bytes": 10, "parts": [1]}]
    monkeypatch.setattr(indexwait, "awaiting", lambda library: rows)
    monkeypatch.setattr(indexwait.readbackhash, "b3_tool", lambda: None)
    monkeypatch.setattr(indexwait.readbackhash, "failed", lambda: {})
    monkeypatch.setattr(indexwait, "_open_rounds", lambda conn: set())
    [row] = indexwait.health_checks(SimpleNamespace(library=object(), conn=None))
    assert row["state"] == "bad"
    assert "chunkcast" not in row["detail"], row["detail"]
    assert "ואין בשרת רכיב שמכין אותה" in row["detail"]


@pytest.mark.parametrize("status, http", [(sl.UNCHECKED, 503), (sl.FAILED, 409)])
def test_an_unreadable_disk_list_tells_the_operator_without_the_tool_name(status, http, caplog):
    hooks = {"blank_disks": lambda: sl.HookResult(status, "lsblk לא נמצא במערכת")}
    with caplog.at_level(logging.WARNING), pytest.raises(storage_disks.AddDiskError) as err:
        storage_disks.blank_disks(hooks)
    assert err.value.status == http
    assert "lsblk" not in err.value.message and "הפרטים ביומן השרת" in err.value.message, err.value.message
    assert "lsblk לא נמצא במערכת" in caplog.text, "the exact reason must reach the server log"


def test_the_iscsi_disk_card_says_what_it_does_without_tool_names():
    js = (REPO / "server" / "static" / "storage.js").read_text(encoding="utf-8")
    assert "קורא את הדיסק…</span>" in js
    assert "— לא נמצאה בו מערכת קבצים" in js
    for what in re.findall(r'class="st[^"]*">([^<]*)</span>', js):
        assert not any(w in what for w in ("blkid", "lsblk")), what
    assert "(blkid, lsblk)" not in js and "blkid לא זיהה" not in js


def test_the_scan_is_not_blind():
    assert any(w in "blkid לא זיהה חתימה" for w in RAW)
