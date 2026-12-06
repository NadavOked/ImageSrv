"""#3674 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3674`` מסכים 4 ו-6): סקטור פגום בשיכפול מקומי (L3) בערוץ האחיד -- צד השרת.

מה נבדק -- דרך השרת עצמו (hello וה-API), כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה:

1. hello עם ``prompt = BADSECTOR: ...`` פותח שאלה אחת: "להמשיך" ברירת המחדל (נדב 22/10), "לעצור" האפשרות ההרסנית היחידה,
   התקרה דקה (מה שהסוכן ממתין), טבלת "מה לא נקרא", ומנהל **וגם המכונה** רשאים לענות.
2. השאלה מגיעה למכונה ב-``asks`` של ה-hello, ותשובה מהקונסולה מגיעה אליה כ-"answered stop" -- הסוכן מבצע.
3. תשובה מהמכונה (``/api/v1/agent/ask-answer``) סוגרת את השאלה בקונסולה כנענתה.
4. בלי תשובה: ``EXPIRED``, ו-**ברירת המחדל** היא "להמשיך" -- לעולם לא "לעצור" (הרסנית). פקיעה אינה תשובה.
5. hello בלי ההודעה (נענתה, או שההעתקה נגמרה) סוגר את האירוע; הודעה בצורה לא מוכרת אינה שאלה; מתג המוח ``off`` = אין שאלה.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from conftest import hello_body
from test_server_room import CLONER1, room_server   # noqa: F401 -- room_server הוא fixture

pytest.importorskip("fastapi")

POINT = "LC-BADSECT"
PROMPT = "BADSECTOR: 3|4|60|NTFS -- bad sectors on the source: continue copying what reads, or stop"


def hello(client, mac=CLONER1, prompt: str | None = PROMPT) -> dict:
    body = hello_body(mac)
    body["joining"] = False
    if prompt is not None:
        body["waiting_for"], body["prompt"] = "operator", prompt
    response = client.post("/api/v1/agent/hello", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def channel(room_server) -> dict:
    response = room_server["admin"].get("/api/console/brain/asks")
    assert response.status_code == 200, response.text
    return response.json()


def open_asks(room_server) -> list[dict]:
    return [a for a in channel(room_server)["open"] if a["point"] == POINT]


def asked(room_server) -> dict:
    hello(room_server["anon"])
    got = open_asks(room_server)
    assert len(got) == 1, f"סקטור פגום, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def mine(answer: dict) -> list[dict]:
    return [a for a in (answer.get("asks") or []) if a["point"] == POINT]


def test_the_question_is_the_approved_one(room_server):
    got = asked(room_server)

    assert got["title_he"] == "מחיצה 4 במקור לא נקראת במלואה"
    assert [o["id"] for o in got["options"]] == ["continue", "stop"]
    assert got["safe_default"] == "continue" and got["safe_default_he"] == "להמשיך ולהעתיק את מה שנקרא"
    stop = got["options"][1]
    assert stop["destructive"] is True and stop["verb_he"] == "עצירת השיכפול" and stop["consequence_he"]
    assert got["ttl_s"] == 60 and got["no_clock"] is False and 0 < got["expires_in_s"] <= 60
    assert got["who"] == ["admin", "machine"] and got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "דיסק 3" in got["detail_he"] and "סקטורים פגומים" in got["detail_he"]


def test_the_table_says_what_was_not_read(room_server):
    rows = asked(room_server)["rows"]

    assert rows["title_he"] == "מה לא נקרא" and rows["cols"] == ["מחיצה", "מערכת קבצים", "מצב"]
    assert [c["text"] for c in rows["rows"][0]] == ["4", "NTFS", "הקריאה נתקעה"]


def test_the_question_reaches_the_machine_in_its_next_hello(room_server):
    asked(room_server)

    seen = mine(hello(room_server["anon"]))
    assert len(seen) == 1 and seen[0]["state"] == "open" and seen[0]["effective"] is None


def test_a_hello_that_repeats_the_message_does_not_open_a_second_question(room_server):
    asked(room_server)
    hello(room_server["anon"])
    hello(room_server["anon"])

    assert len(open_asks(room_server)) == 1


def test_the_console_answer_reaches_the_machine_as_answered_stop(room_server):
    got = asked(room_server)

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "stop"})
    assert done.status_code == 200, done.text

    seen = mine(hello(room_server["anon"]))[0]
    assert seen["state"] == "answered" and seen["effective"] == "stop" and seen["by_user"] is True


def test_the_answer_at_the_machine_screen_closes_the_question_in_the_console(room_server):
    got = asked(room_server)

    posted = room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": CLONER1, "ask_id": got["id"], "option": "continue"})
    assert posted.status_code == 200, posted.text

    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "continue" and closed["answered_role"] == "machine"
    assert open_asks(room_server) == []


def test_without_an_answer_the_question_expires_and_the_default_is_continue_never_stop(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    later = datetime.now(timezone.utc) + timedelta(seconds=got["ttl_s"] + 5)

    from server.brain import ask
    assert ask.expire_due(ctx.conn, later) == 1

    seen = ask.for_machine(ctx.conn, CLONER1, later)[0]
    assert seen["state"] == "expired" and seen["effective"] == "continue" and seen["by_user"] is False
    assert [r["verdict"] for r in ctx.conn.execute(
        "SELECT verdict FROM brain_decisions WHERE rule = ? ORDER BY id", (POINT,))] == ["ASKED", "EXPIRED"]


def test_a_hello_without_the_message_closes_the_event_and_a_next_partition_asks_again(room_server):
    got = asked(room_server)

    hello(room_server["anon"], prompt=None)
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "cancelled" and open_asks(room_server) == []

    hello(room_server["anon"], prompt=PROMPT.replace("|4|", "|5|"))
    again = open_asks(room_server)
    assert len(again) == 1 and again[0]["id"] != got["id"] and again[0]["title_he"] == "מחיצה 5 במקור לא נקראת במלואה"


@pytest.mark.parametrize("bad", [
    "BADSECTOR: 3|4|60", "BADSECTOR: x|4|60|NTFS", "BADSECTOR: 3|0|60|NTFS", "BADSECTOR: 3|4|60|", "BADSECTOR: 3|4|60|NTFS|extra",
    "לבחור: להמשיך או לעצור"])
def test_a_message_in_a_shape_we_do_not_know_is_not_a_question(room_server, bad):
    hello(room_server["anon"], prompt=bad)
    assert open_asks(room_server) == []


def test_the_wait_is_what_the_agent_waits(room_server):
    hello(room_server["anon"], prompt="BADSECTOR: 3|4|180|NTFS -- x")
    assert open_asks(room_server)[0]["ttl_s"] == 180


def test_with_the_brain_off_nothing_reaches_the_channel(room_server):
    ctx = room_server["ctx"]
    ctx.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    ctx.conn.commit()
    hello(room_server["anon"])

    assert open_asks(room_server) == []
