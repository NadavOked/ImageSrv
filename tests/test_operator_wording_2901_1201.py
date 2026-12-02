"""#2901 (mockup 01/12, item 16): the wording table -- an operator never reads an internal id, a protocol name or a build path.

Each row of Nadav's approved table is checked on the text the operator really gets, with the old words absent:
services ("mTLS"), health ("loc_local"), storage ("lsblk"/"blkid"), overview ("tools/server-tools-build.sh", "b3list").
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server.rounds import indexprep                                  # noqa: E402
from server.storage import history                                   # noqa: E402

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
RAW = ("tools/server-tools-build.sh", "b3list", "loc_local", "mTLS", "lsblk", "blkid")


def _js(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_the_interserver_service_says_an_encrypted_line_not_mtls():
    js = _js("console-services.js")
    assert "קו מוצפן בין הראשי לשרת משנה: אימג'ים והגדרות" in js
    desc = re.search(r'id: "interserver".*?desc: "([^"]*)"', js).group(1)
    assert "mTLS" not in desc


def test_the_free_space_health_row_names_the_local_storage_not_its_id(tmp_path):
    from datetime import datetime, timedelta, timezone               # noqa: PLC0415
    from server import db                                            # noqa: PLC0415
    conn = db.connect(tmp_path / "imagesrv.db")
    now = datetime.now(timezone.utc)
    for days, free in ((10, 300), (0, 100)):
        conn.execute("INSERT INTO storage_usage (location_id, at, total_bytes, free_bytes, source) VALUES (?,?,?,?, 'daily')",
                     ("loc_local", (now - timedelta(days=days)).isoformat(timespec="seconds"), 1000 * 10 ** 9, free * 10 ** 9))
    conn.commit()
    [row] = history.health_checks(conn)
    assert row["label"] == "מקום פנוי באחסון המקומי, לאורך זמן", row
    assert "loc_local" not in row["label"] and "loc_local" not in row["detail"]


def test_the_storage_cards_say_read_from_the_disk_without_tool_names():
    js = _js("storage.js")
    assert js.count("<small>נקרא מהדיסק · לא שונה דבר</small>") == 2
    assert "<small>נקרא ישירות מהכונן, לא שונה דבר</small>" in js
    for small in re.findall(r"<small>([^<]*)</small>", js):
        assert "lsblk" not in small and "blkid" not in small, small


def test_the_overview_tells_the_missing_component_without_a_path_or_a_tool_name():
    for text in (indexprep.NO_B3_TOOL, (Path(__file__).resolve().parent.parent / "server" / "library" / "indexwait.py")
                 .read_text(encoding="utf-8").split("def health_checks", 1)[1].split("broken =", 1)[0]):
        assert "tools/server-tools-build.sh" not in text and "b3list" not in text
    assert indexprep.NO_B3_TOOL.startswith("בשרת חסר רכיב שמכין את רשימות האימג'ים לשידור")
    assert 'להריץ את כלי הבנייה בשרת (הפירוט ב"פרטים טכניים")' in indexprep.NO_B3_TOOL


def test_the_check_is_not_blind():
    # a path in a text must be seen by the same scan; otherwise the assertions above prove nothing
    assert any(w in "יש לבנות אותו מחדש (tools/server-tools-build.sh)" for w in RAW)
