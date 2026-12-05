"""#3665 (S20, חבילת 01/12 פריט 6) -- אזהרת "קישור נמוך" של המוח לפני פתיחת סבב.

`/room` נושא ``link`` לכל משכפל (`linkverdict.chip`: כתום / תקין / לא נקרא / הכלל נפל), ו-`GET /room/link-warn` נותן את הטקסט וה-ETA
החזוי מול ה-ETA בקישור מלא. הכול דרך ה-API, כדי שהבקרה השלילית תיפול על התנהגות.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from conftest import hello_body  # noqa: E402
from server.brain import linkverdict  # noqa: E402
from server.rounds import nic_live  # noqa: E402
from test_server_room import room, room_server  # noqa: E402,F401

MAC = "aa:bb:cc:00:04:01"


def add(rs, mbps=None, top=1000, name="1") -> None:
    admin = rs["admin"]
    assert admin.post("/api/console/machines", json={"mac": MAC, "name": name, "group_id": "grp_CLONERS"}).status_code == 200
    body = hello_body(MAC)
    body["disks"] = [{"dev": "sda", "size_bytes": 256060514304, "model": "Drawer SSD", "serial": "L1", "removable": False,
                      "scheme": "gpt", "has_data": False, "port": 1}]
    if mbps is not None:
        body["nic_link"] = {"iface": "eth0", "speed_mbps": mbps, "max_mbps": top, "carrier_changes": 2, "carrier_first": 2}
    assert rs["anon"].post("/api/v1/agent/hello", json=body).status_code == 200


def link_of(rs):
    machines = rs["deploy"].get("/api/console/room").json()["machines"]
    return next(m for m in machines if m["mac"] == MAC)["link"]


@pytest.fixture(autouse=True)
def _clean():
    nic_live.forget()
    yield
    nic_live.forget()


def test_a_100mbps_card_is_low_and_a_gigabit_card_is_ok(room_server):
    add(room_server, 100)
    assert link_of(room_server)["state"] == "low" and link_of(room_server)["mbps"] == 100
    nic_live.forget()
    add_again = hello_body(MAC)
    add_again["nic_link"] = {"iface": "eth0", "speed_mbps": 1000, "max_mbps": 1000, "carrier_changes": 2, "carrier_first": 2}
    assert room_server["anon"].post("/api/v1/agent/hello", json=add_again).status_code == 200
    assert link_of(room_server) == {"state": "ok", "mbps": 1000, "max_mbps": 1000}


def test_a_link_below_the_cards_own_capability_is_low(room_server):
    add(room_server, 1000, top=2500)
    assert link_of(room_server)["state"] == "low"


def test_a_link_that_was_not_read_is_unread_never_ok(room_server):
    add(room_server, None)
    assert link_of(room_server) == {"state": "unread", "mbps": None, "max_mbps": None}


def test_a_rule_that_fell_leaves_only_the_measurement(room_server, monkeypatch):
    add(room_server, 100)
    monkeypatch.setattr(linkverdict, "judge_banner", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert link_of(room_server) == {"state": "undecided", "mbps": 100, "max_mbps": 1000}


def test_link_warn_names_the_low_link_with_the_forecast_against_a_full_link(room_server, monkeypatch):
    from server.rounds import room as room_mod
    monkeypatch.setattr(room_mod, "_manifest_bytes", lambda ctx, image_id: 8_000_000_000)
    add(room_server, 100)
    got = room_server["deploy"].get("/api/console/room/link-warn?image_id=img_7f3a91").json()
    assert got["image_bytes"] == 8_000_000_000
    assert [m["mac"] for m in got["machines"]] == [MAC]
    one = got["machines"][0]
    assert one["mbps"] == 100 and "100Mb/s" in one["text_he"]
    assert one["eta_s"] == 1100 and one["normal_eta_s"] == 110     # 8e9 / (72,700 B/s per Mb/s x 100) ; x 1000 for a full link


def test_link_warn_without_an_image_has_no_eta_not_zero(room_server):
    add(room_server, 100)
    one = room_server["deploy"].get("/api/console/room/link-warn").json()["machines"][0]
    assert one["eta_s"] is None and one["normal_eta_s"] is None


def test_link_warn_is_empty_for_a_full_link(room_server):
    add(room_server, 1000)
    assert room_server["deploy"].get("/api/console/room/link-warn?image_id=img_7f3a91").json()["machines"] == []
