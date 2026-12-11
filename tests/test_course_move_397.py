"""#397: העברת קורס (תיקייה) בין כיתות — פעולה בקונסולה, בשם וביומן.

הקורס הוא תיקיית האימג' והמקום הוא (כיתה, סיומת). ההעברה כותבת את הכיתה החדשה
למניפסט; כיתה קטנה מהקורס מסורבת בשני המספרים (נדב 05/09); כיתה גדולה ממנו
מגדילה אותו ודורשת אישור מפורש, כי הגדילה חד-כיוונית.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from conftest import setup_classroom
from test_bind_place_397 import IMAGE, bind_to_place, suffix_of
from test_capture_mac_binding import ADMIN

FOLDER = "קורס א"


def put_in_folder(images_root: Path, folder: str = FOLDER) -> None:
    path = images_root / IMAGE / "manifest.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["folder"] = folder
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")


def add_class(server, group: str, macs_and_places: list[tuple[str, str]]) -> None:
    assert server["admin"].post("/api/console/groups", json={
        "id": group, "label": f"כיתה {group}", "role": "classroom"}).status_code == 200
    text = "".join(f"{mac} {place}\n" for mac, place in macs_and_places)
    assert server["admin"].post("/api/console/machines/import", json={
        "group_id": group, "text": text}).json()["saved"] == len(macs_and_places)


def pull(server, mac: str) -> int:
    return server["anon"].post("/api/v1/agent/pulls", json={
        "mac": mac, "image_id": IMAGE, **ADMIN}).status_code


def move(server, group: str, *, confirm: bool = False, client: str = "admin"):
    body = {"group_id": group, **({"confirm_growth": True} if confirm else {})}
    return server[client].post(f"/api/console/folders/{FOLDER}/class", json=body)


def setup_course(server, images_root) -> dict:
    """קורס אחד בתיקייה, קשור למקום של mac1 בכיתה LAB1 (לכיתה יש שני מקומות)."""
    ids = setup_classroom(server)
    place = suffix_of(server, ids["mac1"])
    bind_to_place(images_root, place, "aa:bb:cc:dd:ee:01")
    put_in_folder(images_root)
    return {**ids, "place": place}


def test_a_course_moved_to_another_class_restores_there_and_not_in_the_old_one(server, images_root):
    ids = setup_course(server, images_root)
    other = "b4:2e:99:07:1b:01"
    add_class(server, "grp_LAB2", [(other, ids["place"])])
    assert pull(server, other) == 403          # לפני ההעברה: הכיתה החדשה אינה בעלת הקורס

    response = move(server, "grp_LAB2")

    assert response.status_code == 200, response.text
    assert pull(server, other) == 200
    assert pull(server, ids["mac1"]) == 403    # הקורס עזב את LAB1
    raw = json.loads((images_root / IMAGE / "manifest.json").read_text(encoding="utf-8"))
    assert raw["machine_group"] == "grp_LAB2" and raw["machine_mac"] == "aa:bb:cc:dd:ee:01"


def test_the_move_is_named_in_the_journal(server, images_root):
    ids = setup_course(server, images_root)
    add_class(server, "grp_LAB2", [("b4:2e:99:07:1b:01", ids["place"])])
    assert move(server, "grp_LAB2", client="deploy").status_code == 403
    assert move(server, "grp_LAB2").status_code == 200
    rows = server["ctx"].conn.execute(
        "SELECT user, detail FROM journal WHERE event = 'course_move'").fetchall()
    assert len(rows) == 1, [tuple(r) for r in rows]
    assert FOLDER in rows[0]["detail"] and "grp_LAB2" in rows[0]["detail"]


def test_a_larger_class_grows_the_course_only_after_an_explicit_confirm(server, images_root):
    ids = setup_course(server, images_root)
    add_class(server, "grp_LAB2", [("b4:2e:99:07:1b:01", ids["place"]), ("b4:2e:99:07:1b:02", "09")])

    refused = move(server, "grp_LAB2")

    assert refused.status_code == 409, refused.text
    assert "יגדל ל-2 מקומות" in refused.json()["detail"], refused.json()
    assert pull(server, ids["mac1"]) == 200    # לא זז: האימג' עדיין של LAB1
    assert move(server, "grp_LAB2", confirm=True).json()["grown"] == ["09"]
    assert pull(server, "b4:2e:99:07:1b:01") == 200


def test_a_course_that_grew_is_refused_by_a_smaller_class_naming_both_numbers(server, images_root):
    ids = setup_course(server, images_root)
    add_class(server, "grp_LAB2", [("b4:2e:99:07:1b:01", ids["place"]), ("b4:2e:99:07:1b:02", "09")])
    add_class(server, "grp_LAB3", [("b4:2e:99:07:1c:01", ids["place"])])
    assert move(server, "grp_LAB2", confirm=True).status_code == 200

    response = move(server, "grp_LAB3")

    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert "2 מקומות" in detail and "1 מכונות" in detail and "09" in detail, detail
    assert pull(server, "b4:2e:99:07:1b:01") == 200        # נשאר ב-LAB2
    assert pull(server, "b4:2e:99:07:1c:01") == 403


def test_a_missing_folder_or_a_non_class_target_is_refused(server, images_root):
    ids = setup_course(server, images_root)
    assert move(server, "grp_nope").status_code == 400
    assert server["admin"].post("/api/console/folders/אין/class",
                                json={"group_id": ids["group"]}).status_code == 404
