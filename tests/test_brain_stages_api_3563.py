"""#3563 (הצגת השלב): `GET /api/console/brain/stages` -- באיזה שלב עומד כל כלל, לקריאה בלבד.

הקונסולה לא ראתה את השלבים של `stage.py`: הם נשמרים בהגדרה שאינה ניתנת לכתיבה מהקונסולה, ובלי קריאה אי אפשר לדעת איזה כלל עבר אל מעבר
ל-SHADOW. כאן הקריאה בלבד: כל כלל שיש לו החלטה, וכל כלל שיש לו שלב, ושלב שלא נקבע הוא SHADOW. **אין כאן מעבר**: אף בקשה אינה מזיזה
כלל, וקריאה אינה מחזירה כלל לצל (בניגוד ל-`stage.check`).

**בקרה שלילית:** החזרת `server/brain/stage.py` ו-`server/app.py` לבסיס (שני קובצי הייצור): אין נתיב `/stages` (404) והטסטים נכשלים על קוד התשובה.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import memory, stage


def _decide(conn, rule):
    memory.record(conn, mode="shadow", rule=rule, action="A", verdict="V", reason="r", round_id=f"{rule}-w")


def _rules(body):
    return {r["rule"]: r for r in body["rules"]}


def test_a_rule_with_decisions_and_no_stage_is_shadow_and_a_staged_rule_shows_its_stage(server):
    conn = server["ctx"].conn
    _decide(conn, "T-PLAIN")
    _decide(conn, "T-STAGED")
    assert stage.advance(conn, "T-STAGED", "REPLAY", by="nadav", gate_state="READY")[0]
    got = server["admin"].get("/api/console/brain/stages")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["order"] == ["SHADOW", "REPLAY", "CANARY", "CANARY_WIDE", "ENFORCE"]
    rules = _rules(body)
    assert (rules["T-PLAIN"]["stage"], rules["T-PLAIN"]["percent"], rules["T-PLAIN"]["since"], rules["T-PLAIN"]["by"]) == (
        "SHADOW", 0, None, None)
    assert (rules["T-STAGED"]["stage"], rules["T-STAGED"]["by"]) == ("REPLAY", "nadav") and rules["T-STAGED"]["since"]


def test_a_rule_that_has_a_stage_but_no_decision_is_listed(server):
    conn = server["ctx"].conn
    assert stage.advance(conn, "T-NODEC", "REPLAY", by="nadav", gate_state="READY")[0]
    assert _rules(server["admin"].get("/api/console/brain/stages").json())["T-NODEC"]["stage"] == "REPLAY"


def test_reading_the_stages_moves_nothing(server):
    """Unlike `stage.check`, a read never rolls a rule back: the setting is byte-for-byte what it was."""
    conn = server["ctx"].conn
    from server.db import get_setting
    _decide(conn, "T-STILL")
    assert stage.advance(conn, "T-STILL", "REPLAY", by="nadav", gate_state="READY")[0]
    before = get_setting(conn, stage.SETTING)
    for _ in range(2):
        server["admin"].get("/api/console/brain/stages")
    assert get_setting(conn, stage.SETTING) == before and stage.stage(conn, "T-STILL") == "REPLAY"


def test_an_unreadable_setting_shows_every_rule_in_shadow(server):
    from server.db import set_setting
    conn = server["ctx"].conn
    _decide(conn, "T-BAD")
    set_setting(conn, stage.SETTING, "{not json")
    assert _rules(server["admin"].get("/api/console/brain/stages").json())["T-BAD"]["stage"] == "SHADOW"


def test_only_an_admin_reads_it_and_no_verb_moves_a_rule(server):
    assert server["deploy"].get("/api/console/brain/stages").status_code == 403
    assert server["anon"].get("/api/console/brain/stages").status_code == 401
    for verb in ("POST", "PUT", "PATCH", "DELETE"):
        assert server["admin"].request(verb, "/api/console/brain/stages", json={"rule": "X", "stage": "ENFORCE"}).status_code == 405
