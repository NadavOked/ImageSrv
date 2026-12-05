"""#3673 (אפיק #3653, הכרעת נדב 20/11, מוקאפ ``m3673`` מסך 2): מידע RAID ישן על דיסק יעד (A11) בערוץ האחיד -- צד השרת.

מה נבדק -- דרך השרת עצמו (hello וה-API), כדי שבבקרה השלילית הטסטים יגיעו להתנהגות ויכשלו עליה:

1. hello עם ``prompt = RAIDMETA: ...`` פותח שאלה אחת: "לדלג על הדיסק" ברירת המחדל, "למחוק" האפשרות ההרסנית היחידה (הפועל "מחיקת
   המידע"), התקרה מה שהסוכן ממתין (30 דקות), ומנהל **וגם המכונה** רשאים לענות.
2. הטבלה "מה נמצא": מגירה, דגם וגודל הדיסק מהמלאי של המכונה, וסוג המידע בעברית/לטינית מבודדת.
3. השאלה מגיעה למכונה ב-``asks``, ותשובה מהקונסולה מגיעה אליה כ-"answered wipe"; תשובה מהמכונה סוגרת אותה בקונסולה.
4. בלי תשובה: ``EXPIRED``, ו-**ברירת המחדל** היא "לדלג" -- לעולם לא "למחוק". פקיעה אינה תשובה.
5. מגירה אחרת על אותה מכונה = שאלה חדשה (הישנה נמשכת); hello בלי ההודעה סוגר את האירוע; צורה לא מוכרת אינה שאלה; מתג המוח ``off`` = אין שאלה.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from conftest import hello_body
from test_server_room import CLONER1, room_server   # noqa: F401 -- room_server הוא fixture

pytest.importorskip("fastapi")

POINT = "RAID-META"
PROMPT = "RAIDMETA: 2|isw_raid_member|1800 -- Disk 2: מידע RAID ישן על הדיסק (isw_raid_member) — ממתין לאישור"
DISKS = [{"dev": "sdb", "port": 2, "model": "WDC WD5000AAKX", "size_bytes": 500107862016, "serial": "S2", "removable": False,
          "scheme": "gpt", "has_data": True},
         {"dev": "sdc", "port": 3, "model": "ST1000DM010", "size_bytes": 1000204886016, "serial": "S3", "removable": False,
          "scheme": "gpt", "has_data": True}]


def hello(client, mac=CLONER1, prompt: str | None = PROMPT) -> dict:
    body = hello_body(mac)
    body["joining"] = False
    body["disks"] = DISKS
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
    assert len(got) == 1, f"מידע RAID ישן, ואין שאלה בערוץ: {channel(room_server)}"
    return got[0]


def mine(answer: dict) -> list[dict]:
    return [a for a in (answer.get("asks") or []) if a["point"] == POINT]


def test_the_question_is_the_approved_one(room_server):
    got = asked(room_server)

    assert got["title_he"] == "נמצא על הדיסק מידע של מערך RAID ישן"
    assert [o["id"] for o in got["options"]] == ["skip", "wipe"]
    assert got["safe_default"] == "skip" and got["safe_default_he"] == "לדלג על הדיסק"
    wipe = got["options"][1]
    assert wipe["destructive"] is True and wipe["verb_he"] == "מחיקת המידע" and wipe["label_he"] == "למחוק את המידע הישן ולכתוב את הדיסק"
    assert wipe["consequence_he"] == "המידע הישן יימחק ולא יהיה אפשר לשחזר אותו"
    assert got["ttl_s"] == 1800 and got["no_clock"] is False and 0 < got["expires_in_s"] <= 1800
    assert got["who"] == ["admin", "machine"] and got["entity"] == {"kind": "machine", "key": CLONER1}
    assert "מגירה 2" in got["detail_he"] and "מערך RAID של Intel" in got["detail_he"] and "ייכתב כדיסק רגיל" in got["detail_he"]


def test_the_table_says_what_was_found_on_which_drawer(room_server):
    rows = asked(room_server)["rows"]

    assert rows["title_he"] == "מה נמצא" and rows["cols"] == ["מגירה", "דיסק", "סוג המידע"]
    drawer, disk, kind = rows["rows"][0]
    assert drawer["text"] == "2" and disk["text"] == "WDC WD5000AAKX" and disk["sub"] == "500 GB" and kind["text"] == "Intel RAID (IMSM)"


def test_a_drawer_the_machine_did_not_report_is_still_a_question_with_the_disk_by_number(room_server):
    hello(room_server["anon"], prompt=PROMPT.replace("RAIDMETA: 2|", "RAIDMETA: 7|"))

    disk = open_asks(room_server)[0]["rows"]["rows"][0][1]
    assert disk["text"] == "דיסק 7" and disk["sub"] == ""


def test_a_type_we_do_not_name_is_shown_as_it_is_not_hidden(room_server):
    hello(room_server["anon"], prompt=PROMPT.replace("isw_raid_member", "promise_fasttrack_raid_member"))

    got = open_asks(room_server)[0]
    assert got["rows"]["rows"][0][2]["text"] == "promise_fasttrack_raid_member" and "מערך RAID." in got["detail_he"]


def test_the_question_reaches_the_machine_in_its_next_hello(room_server):
    asked(room_server)

    seen = mine(hello(room_server["anon"]))
    assert len(seen) == 1 and seen[0]["state"] == "open" and seen[0]["effective"] is None


def test_a_hello_that_repeats_the_message_does_not_open_a_second_question(room_server):
    asked(room_server)
    hello(room_server["anon"])
    hello(room_server["anon"])

    assert len(open_asks(room_server)) == 1


def test_the_console_answer_reaches_the_machine_as_answered_wipe(room_server):
    got = asked(room_server)

    done = room_server["admin"].post(f"/api/console/brain/asks/{got['id']}/answer", json={"option": "wipe"})
    assert done.status_code == 200, done.text

    seen = mine(hello(room_server["anon"]))[0]
    assert seen["state"] == "answered" and seen["effective"] == "wipe" and seen["by_user"] is True


def test_the_answer_at_the_machine_screen_closes_the_question_in_the_console(room_server):
    got = asked(room_server)

    posted = room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": CLONER1, "ask_id": got["id"], "option": "skip"})
    assert posted.status_code == 200, posted.text

    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "answered" and closed["answer"] == "skip" and closed["answered_role"] == "machine"
    assert open_asks(room_server) == []


def test_without_an_answer_the_question_expires_and_the_default_is_skip_never_wipe(room_server):
    ctx = room_server["ctx"]
    got = asked(room_server)
    later = datetime.now(timezone.utc) + timedelta(seconds=got["ttl_s"] + 5)

    from server.brain import ask
    assert ask.expire_due(ctx.conn, later) == 1

    seen = ask.for_machine(ctx.conn, CLONER1, later)[0]
    assert seen["state"] == "expired" and seen["effective"] == "skip" and seen["by_user"] is False
    assert [r["verdict"] for r in ctx.conn.execute(
        "SELECT verdict FROM brain_decisions WHERE rule = ? ORDER BY id", (POINT,))] == ["ASKED", "EXPIRED"]


def test_another_drawer_is_a_new_question_and_the_old_one_is_withdrawn(room_server):
    first = asked(room_server)

    hello(room_server["anon"], prompt=PROMPT.replace("RAIDMETA: 2|", "RAIDMETA: 3|"))
    now = open_asks(room_server)
    assert len(now) == 1 and now[0]["id"] != first["id"] and now[0]["rows"]["rows"][0][0]["text"] == "3"
    old = next(a for a in channel(room_server)["recent"] if a["id"] == first["id"])
    assert old["state"] == "cancelled"


def test_a_hello_without_the_message_closes_the_event(room_server):
    got = asked(room_server)

    hello(room_server["anon"], prompt=None)
    closed = next(a for a in channel(room_server)["recent"] if a["id"] == got["id"])
    assert closed["state"] == "cancelled" and open_asks(room_server) == []

    hello(room_server["anon"])
    assert len(open_asks(room_server)) == 1 and open_asks(room_server)[0]["id"] != got["id"]


@pytest.mark.parametrize("bad", [
    "RAIDMETA: 2|isw_raid_member", "RAIDMETA: x|isw_raid_member|1800", "RAIDMETA: 0|isw_raid_member|1800", "RAIDMETA: 2|ISW|1800",
    "RAIDMETA: 2||1800", "RAIDMETA: 2|isw_raid_member|1800|extra", "מידע RAID ישן — ממתין לאישור"])
def test_a_message_in_a_shape_we_do_not_know_is_not_a_question(room_server, bad):
    hello(room_server["anon"], prompt=bad)
    assert open_asks(room_server) == []


def test_the_wait_is_what_the_agent_waits(room_server):
    hello(room_server["anon"], prompt="RAIDMETA: 2|isw_raid_member|600 -- x")
    assert open_asks(room_server)[0]["ttl_s"] == 600


def test_with_the_brain_off_nothing_reaches_the_channel(room_server):
    ctx = room_server["ctx"]
    ctx.conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    ctx.conn.commit()
    hello(room_server["anon"])

    assert open_asks(room_server) == []
