"""#2445 (שלב 3): `GET /api/console/ports/console-port` ו-`POST .../check` -- הבדיקה לפני החלפת פורט הקונסולה, קריאה בלבד.

הכללים עצמם נבדקים ב-`test_console_port_2445.py`; כאן נבדק מה שה-endpoint מוסיף: הפורט הנוכחי **כפי שנמדד** (`/ports`), הסבב
הפעיל מה-DB האמיתי של השרת, הרשאה (admin בלבד), ושום מאזין אינו נפתח או נסגר.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_port_toggles import FakeListeners, _build  # noqa: E402

GET, CHECK = "/api/console/ports/console-port", "/api/console/ports/console-port/check"


@pytest.fixture()
def with_probe(tmp_path, images_root, clock, monkeypatch):
    """שרת עם בדיקת "פורט תפוס" מוחלפת (monkeypatch של `probe_in_use`): בלי bind אמיתי על המכונה שמריצה את הטסט."""
    seen = {"busy": set(), "unread": set()}
    monkeypatch.setattr("server.net.console_port.probe_in_use",
                        lambda p: None if p in seen["unread"] else p in seen["busy"])
    t = _build(tmp_path, images_root, clock, FakeListeners())
    t["probe"] = seen
    return t


def test_the_state_says_the_measured_console_port_the_window_and_that_there_is_no_round(with_probe):
    resp = with_probe["admin"].get(GET)
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"port": 443, "window_s": 60, "round_active": False, "pending": None}


def test_a_free_port_is_ok_and_a_taken_or_unread_one_is_refused_in_words(with_probe):
    t = with_probe
    ok = t["admin"].post(CHECK, json={"port": 8444}).json()
    assert ok == {"ok": True, "reason": ""}
    t["probe"]["busy"].add(8445)
    busy = t["admin"].post(CHECK, json={"port": 8445}).json()
    assert busy["ok"] is False and "8445" in busy["reason"] and "תפוס" in busy["reason"], busy
    t["probe"]["unread"].add(8446)
    unread = t["admin"].post(CHECK, json={"port": 8446}).json()
    assert unread["ok"] is False and "לא הצלחנו לבדוק" in unread["reason"], unread


@pytest.mark.parametrize("port,word", [(443, "הנוכחי"), (7715, "שמור"), (69, "TFTP"), ("8444", "מספר שלם"), (0, "בין 1"), (None, "מספר שלם")])
def test_the_rules_of_the_pure_module_reach_the_operator(with_probe, port, word):
    got = with_probe["admin"].post(CHECK, json={"port": port}).json()
    assert got["ok"] is False and word in got["reason"], got


def test_an_active_room_round_refuses_the_change_with_the_reason(with_probe):
    t = with_probe
    t["conn"].execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at)"
        " VALUES ('rr1', 'img', 4, 'active', 'noc', '2026-12-10T00:00:00+00:00')")
    t["conn"].commit()
    assert t["admin"].get(GET).json()["round_active"] is True
    got = t["admin"].post(CHECK, json={"port": 8444}).json()
    assert got["ok"] is False and "סבב פעיל" in got["reason"], got


def test_the_check_opens_and_closes_nothing(with_probe):
    with_probe["admin"].post(CHECK, json={"port": 8444})
    assert with_probe["listeners"].calls == []


def test_a_deploy_user_gets_403_on_both_and_no_login_is_refused(with_probe):
    t = with_probe
    assert t["deploy"].get(GET).status_code == 403
    assert t["deploy"].post(CHECK, json={"port": 8444}).status_code == 403
    from fastapi.testclient import TestClient
    anon = TestClient(t["app"], base_url="http://testserver:80")
    assert anon.get(GET).status_code in (401, 403)


@pytest.mark.parametrize("rows", [[], [{"id": "http_console", "port": None}], [{"id": "http_console", "port": "?"}]])
def test_an_unread_current_port_is_503_not_a_guess(with_probe, rows):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from server.net import console_port_api
    app = FastAPI()
    app.include_router(console_port_api.create_console_port_router(with_probe["app"].state.ctx, lambda: rows), prefix="/api/console")
    client = TestClient(app, base_url="http://testserver:80", cookies=with_probe["admin"].cookies)
    for resp in (client.get(GET), client.post(CHECK, json={"port": 8444})):
        assert resp.status_code == 503 and "לא נקרא" in resp.json()["detail"], resp.text
