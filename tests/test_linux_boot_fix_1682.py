"""#1682 (נדב 14/11 אפשרות ב', מוקאפ 18 ב-01/12): "תקן אתחול לינוקס לכל סוגי הדיסקים" הוא שדה במניפסט של האימג'.
כבוי כברירת מחדל; רק ``true`` מפורש הוא "דלוק"; המפעיל מדליק ב-PUT, והערך נכתב ל-manifest.json (עיקרון 3)."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

IMAGE = "img_7f3a91"


def _on_disk(images_root) -> dict:
    return json.loads((images_root / IMAGE / "manifest.json").read_text(encoding="utf-8"))


def _listed(admin) -> dict:
    return {m["id"]: m for m in admin.get("/api/console/images").json()}[IMAGE]


def test_an_image_is_off_until_the_operator_turns_it_on(server, images_root):
    admin = server["admin"]
    assert _listed(admin)["fix_linux_boot"] is False and "fix_linux_boot" not in _on_disk(images_root)
    assert admin.put(f"/api/console/images/{IMAGE}", json={"fix_linux_boot": True}).status_code == 200
    assert _on_disk(images_root)["fix_linux_boot"] is True and _listed(admin)["fix_linux_boot"] is True
    assert admin.put(f"/api/console/images/{IMAGE}", json={"fix_linux_boot": False}).status_code == 200
    assert _listed(admin)["fix_linux_boot"] is False


@pytest.mark.parametrize("bad", ["true", 1, "1", None, "false", []])
def test_a_value_that_is_not_a_boolean_is_refused_and_nothing_is_written(server, images_root, bad):
    r = server["admin"].put(f"/api/console/images/{IMAGE}", json={"fix_linux_boot": bad})
    assert r.status_code == 400 and "fix_linux_boot" not in _on_disk(images_root)


def test_a_stored_non_true_value_is_not_read_as_on(server, images_root):
    path = images_root / IMAGE / "manifest.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["fix_linux_boot"] = "yes"
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert _listed(server["admin"])["fix_linux_boot"] is False


def test_only_an_admin_turns_it_on(server, images_root):
    assert server["deploy"].put(f"/api/console/images/{IMAGE}", json={"fix_linux_boot": True}).status_code == 403
    assert "fix_linux_boot" not in _on_disk(images_root)
