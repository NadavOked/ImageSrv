"""#397 (הכרעת נדב 06/09): אימג' כיתה קשור למקום בקורס, לא ל-MAC.

המקום הוא `machines.suffix` (`05`, `INS`), והקורס הוא תיקיית האימג'. הטסטים
כאן מריצים את המסלולים האמיתיים: מכונה שנשרפה והוחלפה (MAC חדש, אותו מקום)
משחזרת את האימג', ומכונה במקום אחר מסורבת בגלוי.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from conftest import setup_classroom
from test_capture import do_capture, make_task, manifest_for
from test_capture_mac_binding import ADMIN, captured_manifest

IMAGE = "img_7f3a91"


def suffix_of(server, mac: str) -> str:
    return server["ctx"].conn.execute(
        "SELECT suffix FROM machines WHERE mac = ?", (mac,)).fetchone()["suffix"]


def group_of(server, mac: str) -> str:
    return server["ctx"].conn.execute(
        "SELECT group_id FROM machines WHERE mac = ?", (mac,)).fetchone()["group_id"]


def bind_to_place(images_root: Path, place: str, origin_mac: str,
                  group: str = "grp_LAB1") -> None:
    """קושר אימג' בספרייה למקום, עם MAC מוצא של מכונה שכבר אינה בכיתה."""
    path = images_root / IMAGE / "manifest.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["machine_mac"] = origin_mac
    raw["machine_suffix"] = place
    raw["machine_group"] = group
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")


def test_a_classroom_capture_records_the_place_next_to_the_origin(server, images_root):
    ids = setup_classroom(server)
    manifest = captured_manifest(server, images_root, ids["mac1"])
    assert manifest.get("machine_suffix") == suffix_of(server, ids["mac1"]), sorted(manifest)
    assert manifest.get("machine_group") == group_of(server, ids["mac1"]), sorted(manifest)
    assert manifest.get("machine_mac") == ids["mac1"]


def test_the_machine_cannot_declare_its_own_place(server, images_root):
    ids = setup_classroom(server)
    created = make_task(server, ids["mac1"]).json()
    sent = manifest_for()
    sent["machine_suffix"] = "99"
    sent["machine_group"] = "grp_EVIL"
    assert do_capture(server, created["id"], manifest=sent).status_code == 202
    written = json.loads((images_root / created["image_id"] / "manifest.json")
                         .read_text(encoding="utf-8"))
    assert written["machine_suffix"] == suffix_of(server, ids["mac1"])
    assert written["machine_group"] == group_of(server, ids["mac1"])


def test_a_replacement_machine_in_the_same_place_restores_the_image(server, images_root):
    """הכיוון שנדב ביקש: המכונה שנקלטה כבר אינה כאן (נשרפה או עברה כיתה),
    והמכונה שיושבת עכשיו במקום משחזרת. עם קשירה ל-MAC זה היה סירוב."""
    ids = setup_classroom(server)
    bind_to_place(images_root, suffix_of(server, ids["mac2"]), "aa:bb:cc:dd:ee:01")

    response = server["anon"].post("/api/v1/agent/pulls", json={
        "mac": ids["mac2"], "image_id": IMAGE, **ADMIN})

    assert response.status_code == 200, response.text


def test_a_machine_in_another_place_is_refused_and_the_message_names_the_place(
        server, images_root):
    ids = setup_classroom(server)
    place = suffix_of(server, ids["mac2"])
    bind_to_place(images_root, place, ids["mac2"])

    response = server["anon"].post("/api/v1/agent/pulls", json={
        "mac": ids["mac1"], "image_id": IMAGE, **ADMIN})

    assert response.status_code == 403, response.text
    body = response.json()
    assert body["code"] == "image_bound_to_another_machine"
    assert place in body["error"] and ids["mac1"] in body["error"], body


def test_a_round_that_includes_another_place_is_refused(server, images_root):
    ids = setup_classroom(server)
    bind_to_place(images_root, suffix_of(server, ids["mac2"]), "aa:bb:cc:dd:ee:01")

    response = server["deploy"].post("/api/console/sessions", json={
        "group_id": ids["group"], "image_id": IMAGE,
        "macs": [ids["mac1"], ids["mac2"]]})

    assert response.status_code == 400, response.text
    assert ids["mac1"] in response.json()["detail"]


def test_the_same_place_in_another_class_is_refused(server, images_root):
    """סריקת אבטחה (HIGH): מקום `05` קיים בכל כיתה. מכונה במקום 05 של כיתה
    אחרת אינה יושבת במקום של האימג', והשחזור אליה מסורב בגלוי."""
    ids = setup_classroom(server)
    place = suffix_of(server, ids["mac1"])
    other_mac = "b4:2e:99:07:1b:01"
    assert server["admin"].post("/api/console/groups", json={
        "id": "grp_LAB2", "label": "כיתה LAB2", "role": "classroom"}).status_code == 200
    assert server["admin"].post("/api/console/machines/import", json={
        "group_id": "grp_LAB2", "text": f"{other_mac} {place}\n"}).json()["saved"] == 1
    bind_to_place(images_root, place, "aa:bb:cc:dd:ee:01")   # האימג' של LAB1, מקום `place`

    response = server["anon"].post("/api/v1/agent/pulls", json={
        "mac": other_mac, "image_id": IMAGE, **ADMIN})

    assert response.status_code == 403, response.text
    assert "grp_LAB1" in response.json()["error"], response.json()


def test_a_place_without_a_class_falls_back_to_the_mac(server, images_root):
    """סיומת בלי כיתה אינה קשירה למקום: האכיפה לפי ה-MAC, כמו לפני #397."""
    ids = setup_classroom(server)
    path = images_root / IMAGE / "manifest.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["machine_mac"] = ids["mac1"]
    raw["machine_suffix"] = suffix_of(server, ids["mac2"])
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

    refused = server["anon"].post("/api/v1/agent/pulls", json={
        "mac": ids["mac2"], "image_id": IMAGE, **ADMIN})
    owner = server["anon"].post("/api/v1/agent/pulls", json={
        "mac": ids["mac1"], "image_id": IMAGE, **ADMIN})

    assert refused.status_code == 403, refused.text
    assert owner.status_code == 200, owner.text
