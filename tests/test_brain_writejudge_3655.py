"""#3655 סעיף 4 (A5): "דיסק איטי" נקבע במוח (`server/brain/writejudge.py`), הסוכן שואל ומבצע.

- **אותה השוואה, אותם מספרים:** `judge` נותן בדיוק את הנוסח ואת הפסק של `_wc_slow_why` בסוכן (טסט ההתאמה בצד הסוכן,
  `test_agent_write_verdict_3655.py`, מריץ את שניהם על אותה טבלה).
- **צל = אין פסק:** `brain_veto_mode=shadow` (ברירת המחדל) רושם שורה לכל שאלה והתשובה `null`, כלומר הסוכן פוסק בעצמו. `enforce` מחזיר את הפסק.
  `off` אינו מחשב ואינו רושם. בקשה פגומה, או כלל שנפל = `null`, לעולם לא 500 ולא "תקין".
- הנתיב: מכונה רשומה בלבד, שער הזהות, תקרת הגוף כמו שאר נתיבי הסוכן (`test_agent_trust_1104.py`).

**בקרה שלילית:** בבסיס אין `writejudge.py` ואין הנתיב; הטסטים נופלים על ה-assert של `judge` ושל התשובה.
"""

from __future__ import annotations

import json

import pytest

from conftest import hello_body  # noqa: F401 -- אותו fixture של `server`

pytest.importorskip("fastapi")

from server import db                       # noqa: E402
from server.agent import registry           # noqa: E402

try:                                        # בקרה שלילית: בלי המודול ההתנהגות נבדקת, לא ה-import
    from server.brain import writejudge
except ImportError:                         # pragma: no cover
    writejudge = None

MAC = "aa:bb:cc:00:00:01"


def D(dev, mbps, kind="מוצק", floor=50, note=""):
    return {"dev": dev, "mbps": mbps, "kind": kind, "floor": floor, "note": note}


def peers(*pairs):
    return [{"dev": d, "mbps": m, "kind": k} for d, m, k in pairs]


@pytest.fixture()
def lab(server):
    registry.add_machine(server["ctx"].conn, MAC, "cloner-1", "grp_CLONERS", "test")
    return server


def ask(lab, disk, peer=(), hdd="", mac=MAC):
    got = lab["anon"].post("/api/v1/agent/write-verdict", json={"mac": mac, "hdd": hdd, "disk": disk, "peers": peers(*peer)})
    assert got.status_code == 200, got.text
    return got.json()


def rows(lab):
    return [dict(r) for r in lab["ctx"].conn.execute("SELECT * FROM brain_decisions WHERE action = 'WRITE_VERDICT' ORDER BY id")]


def D2(*a, **k):
    return writejudge.one(D(*a, **k))


def test_under_the_floor_is_slow_by_the_agents_own_words():
    assert writejudge is not None
    assert writejudge.judge(D2("sda", 31), [], "") == ("SLOW", "איטי — 31 MB/s, מתחת לסף 50 MB/s")
    assert writejudge.judge(D2("sda", 50), [], "") == ("OK", "")


def test_half_the_median_of_the_others_of_its_kind_is_slow_and_one_other_is_no_median():
    me = D2("sda", 120)
    two = [writejudge.one(D("sdb", 400)), writejudge.one(D("sdc", 380))]
    assert writejudge.judge(me, two, "") == ("SLOW", "איטי — 120 MB/s, פחות מחצי מ-390 MB/s של שאר המגירות מאותו סוג (מוצק)")
    assert writejudge.judge(me, two[:1], "")[0] == "OK"                      # a median of one is one disk's mood
    mech = [writejudge.one(D("sdb", 400, "מכני")), writejudge.one(D("sdc", 380, "מכני"))]
    assert writejudge.judge(me, mech, "")[0] == "OK"                          # SSD against SSD, not against HDDs
    unk = writejudge.one(D("sda", 120, "?"))
    assert writejudge.judge(unk, two, "")[0] == "OK"                          # a kind that was not read meets the floor only


def test_the_hdd_switch_off_is_slow_for_a_mechanical_disk_and_on_uses_its_own_floor_and_note():
    mech = D2("sdb", 80, "מכני")
    assert writejudge.judge(mech, [], "off") == (
        "SLOW", "איטי — דיסק מכני (HDD), נמדד 80 MB/s: נתמך כמקור בלבד (תמיכה ב-HDD כבויה)")
    assert writejudge.judge(D2("sdb", 15, "מכני", 20, " (הערכת פתיחה ל-HDD, לא נמדדה)"), [], "on") == (
        "SLOW", "איטי — 15 MB/s, מתחת לסף 20 MB/s (הערכת פתיחה ל-HDD, לא נמדדה)")
    assert writejudge.judge(D2("sda", 80), [], "off")[0] == "OK"             # the switch is about mechanical disks


def test_a_malformed_disk_is_no_disk_and_a_peer_never_judges_itself():
    for bad in ({"dev": "sda", "mbps": 0, "kind": "מוצק", "floor": 50}, {"dev": "sda", "mbps": True, "kind": "מוצק", "floor": 50},
                {"dev": "../x", "mbps": 5, "kind": "מוצק", "floor": 50}, {"dev": "sda", "mbps": 5, "kind": "SSD", "floor": 50},
                {"dev": "sda", "mbps": 5, "kind": "מוצק", "floor": -1}, "sda", None):
        assert writejudge.one(bad) is None, bad
    me = D2("sda", 100)
    got = writejudge.peers_of([{"dev": "sda", "mbps": 1, "kind": "מוצק"}, {"dev": "sdb", "mbps": 9, "kind": "מוצק"},
                               {"dev": "sdb", "mbps": 9, "kind": "מוצק"}, {"dev": "bad name", "mbps": 9, "kind": "מוצק"}], me)
    assert [p.dev for p in got] == ["sdb"]


def test_shadow_writes_the_row_and_says_nothing(lab):
    assert ask(lab, D("sda", 31))["verdict"] is None
    [row] = rows(lab)
    assert (row["rule"], row["point"], row["mode"], row["verdict"]) == ("K-FLOOR", "A5", "shadow", "SLOW")
    assert row["reason"] == "איטי — 31 MB/s, מתחת לסף 50 MB/s" and (row["entity_kind"], row["entity_key"]) == ("machine", MAC)
    assert "floor=50" in row["evidence_json"] and "mbps=31" in row["evidence_json"]


def test_enforce_returns_the_word_and_a_disk_with_a_serial_is_the_entity(lab):
    db.set_setting(lab["ctx"].conn, "brain_veto_mode", "enforce")
    slow = ask(lab, {**D("sda", 120), "serial": "S-1"}, [("sdb", 400, "מוצק"), ("sdc", 380, "מוצק")])
    assert slow["verdict"] == {"verdict": "SLOW", "reason": "איטי — 120 MB/s, פחות מחצי מ-390 MB/s של שאר המגירות מאותו סוג (מוצק)"}
    assert ask(lab, D("sdb", 400), [("sda", 120, "מוצק")])["verdict"] == {"verdict": "OK", "reason": ""}
    first, second = rows(lab)
    assert (first["mode"], first["entity_kind"], first["entity_key"]) == ("enforce", "disk", "S-1")
    assert second["verdict"] == "OK" and "peers_same_kind=1" in second["evidence_json"]


def test_off_decides_nothing_and_records_nothing(lab):
    db.set_setting(lab["ctx"].conn, "brain_veto_mode", "off")
    assert ask(lab, D("sda", 31))["verdict"] is None and rows(lab) == []


def test_a_bad_request_is_no_word_not_a_server_error(lab):
    db.set_setting(lab["ctx"].conn, "brain_veto_mode", "enforce")
    assert ask(lab, {"dev": "sda", "mbps": "fast"})["verdict"] is None
    got = lab["anon"].post("/api/v1/agent/write-verdict", json={"mac": MAC, "disk": D("sda", 31), "peers": "no", "hdd": 7})
    assert got.status_code == 200 and got.json()["verdict"]["verdict"] == "SLOW"      # a peers field that is no list = no peers
    assert rows(lab) and all(r["verdict"] == "SLOW" for r in rows(lab))


def test_a_rule_that_falls_is_no_word_and_not_ok(lab, monkeypatch):
    db.set_setting(lab["ctx"].conn, "brain_veto_mode", "enforce")

    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(writejudge, "judge", boom)
    assert ask(lab, D("sda", 31))["verdict"] is None


def test_an_unregistered_machine_and_a_bad_mac_are_refused(lab):
    got = lab["anon"].post("/api/v1/agent/write-verdict", json={"mac": "aa:bb:cc:00:00:09", "disk": D("sda", 31)})
    assert got.status_code == 403 and got.json()["code"] == "unknown_mac" and rows(lab) == []
    assert lab["anon"].post("/api/v1/agent/write-verdict", json={"mac": "nope", "disk": D("sda", 31)}).status_code == 400


def test_the_rule_is_one_the_console_and_the_catalog_know():
    from server.brain import say
    assert writejudge.ACTION in say.ACTION_HE and {writejudge.OK, writejudge.SLOW} <= set(say.VERDICT_HE)
    assert writejudge.RULE in say.EXECUTED
