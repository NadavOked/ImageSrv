"""#3674 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3674`` מסך 3): מסך הכשל (A38) כשאלה בלי שעון בערוץ האחיד.

מה נבדק -- דרך השרת עצמו (hello וה-API של הקונסולה), כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה:

1. hello של מחשב שממתין על מסך כשל (``prompt = FAILED: ...``) פותח שאלה אחת בערוץ: בלי שעון (``no_clock``), ברירת המחדל "להשאיר דלוק",
   ו"ניסיון חוזר" ו"אתחול" הם אפשרות אחת ("לאתחל"). hello חוזר אינו פותח שנייה.
2. בלי שעון אין פקיעה: גם אחרי ימים השאלה פתוחה, ואין "פקעה" בהיסטוריה שלה.
3. מענה מהקונסולה מיושם דרך ערוץ הכוח הקיים: "לאתחל" / "לאתחל ל-Windows" / "לכבות" נמסרים ב-hello הבא כ-``power_action``.
   "להשאיר" אינו עושה דבר.
4. מענה לא נשאל שוב על אותו מסך; מכונה שעזבה את המסך סוגרת את השאלה (``CANCELLED``), ומסך כשל חדש פותח שאלה חדשה.
5. מתג המוח ``off``: אין שאלה. מכונה לא רשומה אינה נשאלת.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from conftest import hello_body
from test_server_room import CLONER1, room_server   # noqa: F401 -- room_server הוא fixture

pytest.importorskip("fastapi")

POINT = "A38"
PROMPT = "FAILED: all drawers skipped"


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


def answer(room_server, ask_id: int, option: str):
    return room_server["admin"].post(f"/api/console/brain/asks/{ask_id}/answer", json={"option": option})


def asked(room_server) -> dict:
    hello(room_server["anon"])
    got = open_asks(room_server)
    assert len(got) == 1, f"מסך כשל, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def test_a_machine_waiting_on_the_failure_screen_opens_one_question_with_no_clock(room_server):
    got = asked(room_server)

    assert got["title_he"] == "השיכפול נכשל והמחשב ממתין לאדם"
    assert got["no_clock"] is True and got["ttl_s"] is None and got["expires_in_s"] is None
    assert got["safe_default"] == "keep" and got["safe_default_he"] == "להשאיר דלוק על מסך הכשל"
    assert got["who"] == ["admin"], "המסך הנייטיבי של הכשל לא משתנה: המכונה אינה נשאלת שוב"
    assert got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "all drawers skipped" in got["detail_he"]


def test_retry_and_reboot_are_one_option(room_server):
    got = asked(room_server)

    assert [o["id"] for o in got["options"]] == ["keep", "reboot", "windows", "poweroff"]
    assert [o["label_he"] for o in got["options"]] == [
        "להשאיר דלוק על מסך הכשל", "לאתחל את המחשב", "לאתחל ל-Windows", "לכבות את המחשב"]
    assert not any(o["destructive"] for o in got["options"])


def test_the_next_hello_of_the_same_failure_does_not_open_another(room_server):
    asked(room_server)
    hello(room_server["anon"])
    hello(room_server["anon"])

    assert len(open_asks(room_server)) == 1


def test_a_question_with_no_clock_never_expires(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    future = datetime.now(timezone.utc) + timedelta(days=30)

    from server.brain import ask
    assert ask.expire_due(ctx.conn, future) == 0
    still = [a for a in channel(room_server)["open"] if a["id"] == got["id"]]
    assert len(still) == 1 and still[0]["state"] == "open"
    assert not [d for d in ctx.conn.execute("SELECT verdict FROM brain_decisions WHERE rule = ?", (POINT,))
                if d["verdict"] == "EXPIRED"]


@pytest.mark.parametrize("option,action", [("reboot", "reboot"), ("windows", "windows"), ("poweroff", "poweroff")])
def test_the_answer_from_the_console_reaches_the_machine_in_its_next_hello(room_server, option, action):
    got = asked(room_server)

    done = answer(room_server, got["id"], option)
    assert done.status_code == 200, done.text
    assert done.json()["state"] == "answered" and done.json()["answered_by"] == "noc"

    assert hello(room_server["anon"]).get("power_action") == action
    assert hello(room_server["anon"]).get("power_action") is None, "הבקשה נמסרת פעם אחת"


def test_keep_asks_nothing_of_the_machine_and_it_is_not_asked_again_on_the_same_screen(room_server):
    got = asked(room_server)

    assert answer(room_server, got["id"], "keep").status_code == 200

    again = hello(room_server["anon"])
    assert again.get("power_action") is None
    assert open_asks(room_server) == [], "נשאל שוב על אותו מסך כשל"


def test_leaving_the_failure_screen_closes_the_question_and_a_new_failure_asks_again(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)

    hello(room_server["anon"], prompt=None)               # עזבה את מסך הכשל

    assert open_asks(room_server) == []
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "cancelled" and closed["answer"] is None
    assert [r["verdict"] for r in ctx.conn.execute(
        "SELECT verdict FROM brain_decisions WHERE rule = ? ORDER BY id", (POINT,))] == ["ASKED", "CANCELLED"]

    hello(room_server["anon"])                             # מסך כשל חדש
    assert len(open_asks(room_server)) == 1 and open_asks(room_server)[0]["id"] != got["id"]


def test_another_prompt_is_not_a_failure_screen(room_server):
    hello(room_server["anon"], prompt="לבחור: להמשיך או לעצור")
    assert open_asks(room_server) == []


def test_with_the_brain_off_nothing_reaches_the_channel(room_server):
    ctx = room_server["ctx"]
    ctx.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    ctx.conn.commit()
    hello(room_server["anon"])

    assert open_asks(room_server) == []


def test_a_machine_that_is_not_registered_is_not_asked(room_server):
    hello(room_server["anon"], mac="aa:bb:cc:dd:ee:99")
    assert open_asks(room_server) == []


def test_a_late_answer_after_the_machine_left_is_refused(room_server):
    got = asked(room_server)
    hello(room_server["anon"], prompt=None)

    late = answer(room_server, got["id"], "poweroff")
    assert late.status_code == 409, late.text
    assert hello(room_server["anon"], prompt=None).get("power_action") is None
