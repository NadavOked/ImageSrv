"""#3674 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3674`` מאושר): שאלת "סבב נקטע" בערוץ האחיד ("שאלות המוח").

מה נבדק -- דרך השרת עצמו (HTTP והדופק), לא דרך המודול החדש, כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה:

1. כשהגל שבו המשכפל כבה נגמר, השאלה נפתחת בערוץ: ברירת המחדל "לסגור בלי לכתוב", "לכתוב מחדש" אפשרות רגילה (לא הרסנית),
   טבלת פירוט של הדיסקים שלא הושלמו, ורק מנהל עונה (המשכפל לא נשאל). עד סוף הגל היא לא נפתחת.
2. תשובה בערוץ מיושמת על הסבב (כמו התשובה בכרטיס), ותשובה בכרטיס סוגרת את השאלה בערוץ כנענתה -- מי ענה ומתי.
3. בלי תשובה עד התקרה: הסבב נכשל בשמו, והשאלה בערוץ **פקעה** (``EXPIRED``) -- לא נרשמת כתשובה של משתמש.
4. התקרה נרשמת כהחלטה של המוח בצל (``D33`` / ``CEILING``), והזמן עצמו נשאר ההגדרה (35 דקות).
5. מתג המוח ``off``: השאלה לא נפתחת בערוץ, והכרטיס עובד לבד.
6. תשובה מאוחרת בערוץ (אחרי שהסבב נסגר בשעון שלו) נדחית ב-409 ואינה משנה דבר.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import pytest

from test_interrupt_question_2528 import (   # noqa: F401 -- room_server הוא fixture
    ASK_MAX_SECONDS, CLONER1, age_question, beat, interrupted, post_answer, question, round_row, room_server,
)

pytest.importorskip("fastapi")

POINT = "D33"


def channel(room_server) -> dict:
    response = room_server["admin"].get("/api/console/brain/asks")
    assert response.status_code == 200, response.text
    return response.json()


def open_asks(room_server) -> list[dict]:
    return [a for a in channel(room_server)["open"] if a["point"] == POINT]


def decisions(ctx, action: str | None = None) -> list[dict]:
    sql = "SELECT * FROM brain_decisions WHERE rule = ?" + (" AND action = ?" if action else "") + " ORDER BY id"
    return [dict(r) for r in ctx.conn.execute(sql, (POINT, action) if action else (POINT,))]


def asked(room_server) -> dict:
    """הסבב נקטע, הגל נגמר, והשאלה בערוץ."""
    interrupted(room_server)
    beat(room_server)
    beat(room_server)
    got = open_asks(room_server)
    assert len(got) == 1, f"השאלה לא הגיעה לערוץ: {channel(room_server)}"
    return got[0]


def test_the_question_waits_for_the_end_of_the_wave_before_it_is_in_the_channel(room_server):
    interrupted(room_server)                      # הגל עוד רץ: השעון לא התחיל
    assert open_asks(room_server) == []
    assert question(room_server["deploy"]) is not None, "הכרטיס של הסבב אומר את השאלה כל הזמן"


def test_the_question_in_the_channel_is_the_approved_one(room_server):
    got = asked(room_server)

    assert got["title_he"] == "המשכפל shich-1 כבה או אותחל באמצע הסבב"
    assert [o["id"] for o in got["options"]] == ["close", "rewrite"]
    assert got["safe_default"] == "close" and got["safe_default_he"] == "לסגור את הסבב בלי לכתוב"
    assert [o["label_he"] for o in got["options"]] == ["לסגור את הסבב בלי לכתוב", "לכתוב מחדש את הדיסקים שלא הושלמו"]
    assert not any(o["destructive"] for o in got["options"]), "'לכתוב מחדש' אינה אדומה: היא כחולה, כמו במוקאפ"
    assert got["who"] == ["admin"], "המשכפל לא נשאל: הוא רק מקבל הודעה"
    assert got["entity"] == {"kind": "machine", "key": CLONER1}
    assert 0 < got["expires_in_s"] <= 35 * 60 and got["ttl_s"] <= 35 * 60


def test_the_question_carries_the_table_of_the_disks_that_were_not_completed(room_server):
    rows = asked(room_server)["rows"]

    assert rows["title_he"] == "הדיסקים של shich-1" and rows["cols"] == ["מגירה", "דיסק", "מצב"]
    assert [line[0]["text"] for line in rows["rows"]] == ["1", "2"]
    assert [line[1]["text"] for line in rows["rows"]] == ["Drawer SSD", "Drawer SSD"]
    assert [line[1]["sub"].split(" · ")[0] for line in rows["rows"]] == ["S1", "S2"]
    assert {line[2]["text"] for line in rows["rows"]} == {"לא הושלם"} and rows["more_he"] == ""


def test_an_answer_in_the_channel_is_carried_out_on_the_round(room_server):
    ctx, deploy = room_server["ctx"], room_server["deploy"]
    got = asked(room_server)

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "rewrite"})
    assert done.status_code == 200, done.text
    assert done.json()["state"] == "answered" and done.json()["answered_by"] == "noc"

    view = room_server["admin"].get("/api/console/room").json()["round"]
    assert question(deploy) is None and view["wave_number"] == 2 and view["wave_state"] == "open", view
    assert [d["verdict"] for d in decisions(ctx, "ASK")] == ["ASKED", "ANSWERED"]
    assert open_asks(room_server) == []


def test_closing_in_the_channel_closes_the_round_and_writes_nothing(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)

    assert room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer",
                                     json={"option": "close"}).status_code == 200

    row = round_row(ctx)
    assert row["state"] == "closed" and row["wave_number"] == 1, row


def test_an_answer_on_the_round_card_closes_the_question_in_the_channel(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)

    assert post_answer(room_server["admin"], "rewrite").status_code == 200

    assert open_asks(room_server) == []
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "rewrite" and closed["answered_by"] == "noc"
    assert [d["verdict"] for d in decisions(ctx, "ASK")] == ["ASKED", "ANSWERED"]


def test_a_second_answer_in_the_channel_after_the_card_answered_is_refused(room_server):
    got = asked(room_server)
    assert post_answer(room_server["admin"], "close").status_code == 200

    late = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "rewrite"})
    assert late.status_code == 409, late.text
    assert round_row(room_server["ctx"])["state"] == "closed"


def test_an_unanswered_question_expires_in_the_channel_and_is_not_an_answer(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    age_question(ctx, ASK_MAX_SECONDS + 5)
    beat(room_server)

    assert round_row(ctx)["state"] == "failed"
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "expired" and closed["answer"] is None and closed["answered_by"] is None
    assert [d["verdict"] for d in decisions(ctx, "ASK")] == ["ASKED", "EXPIRED"]
    assert "ANSWERED" not in [d["verdict"] for d in decisions(ctx)]


def test_a_late_answer_in_the_channel_after_the_round_closed_by_its_clock_is_refused(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    age_question(ctx, ASK_MAX_SECONDS + 5)
    beat(room_server)

    late = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "rewrite"})
    assert late.status_code == 409, late.text
    assert round_row(ctx)["state"] == "failed"


def test_the_ceiling_is_a_shadow_decision_of_the_brain_and_the_setting_stays_the_policy(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)

    ceiling = decisions(ctx, "CEILING")
    assert len(ceiling) == 1
    assert ceiling[0]["mode"] == "shadow" and ceiling[0]["verdict"] == "WAIT" and ceiling[0]["round_id"]
    assert "35 דקות" in ceiling[0]["reason"] and "interrupt_ask_minutes" in ceiling[0]["reason"]
    assert got["id"] in __import__("json").loads(ceiling[0]["evidence_json"])


def test_the_question_is_not_opened_twice_by_the_next_beats(room_server):
    asked(room_server)
    beat(room_server)
    beat(room_server)

    assert len(open_asks(room_server)) == 1 and len(decisions(room_server["ctx"], "CEILING")) == 1


def test_with_the_brain_off_the_card_works_alone_and_nothing_reaches_the_channel(room_server):
    ctx = room_server["ctx"]
    ctx.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    ctx.conn.commit()
    interrupted(room_server)
    beat(room_server)

    assert open_asks(room_server) == [] and decisions(ctx) == []
    assert question(room_server["deploy"]) is not None
    assert post_answer(room_server["admin"], "close").status_code == 200
    assert round_row(ctx)["state"] == "closed"
