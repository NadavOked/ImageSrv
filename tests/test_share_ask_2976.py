"""#2976 — שאלת חלוקת המקום של המשכפל מופיעה גם אצל מחשב הבנייה שיזם את ההפצה, ובקונסולה.

עד כאן השאלה (#1898) נשאלה רק על המסך של המשכפל; מחשב הבנייה הציג "ממתין לתחילת הזרם", ובקונסולה לא היה דבר.
המשכפל פותח אותה עכשיו בערוץ האחיד של המוח (`POST /api/v1/agent/ask-open`, `server/brain/share_ask.py`):

- מחשב הבנייה שיזם את הסבב מקבל אותה ב-hello (`asks`, `about_other`), עם כפתורי התשובה, ועונה עליה; מחשב בנייה אחר -- לא.
- הקונסולה מציגה אותה בפעמון (`/api/console/brain/asks`) ועונה עליה.
- תשובה מאחד מהם סוגרת אותה בכולם, ומה שנבחר מגיע למשכפל כ-`effective`; מי שמאחר מקבל 409.
- בלי תשובה -- ברירת המחדל הבטוחה: דלג, לא נכתב, ו-`by_user` שקר (פקיעה אינה אישור).

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import pytest

from conftest import hello_body
from test_direct_live_receivers import CLONER3, _running_three
from test_direct_server import BUILD, _register_build
from test_server_room import CLONER1, CLONER2, room_server  # noqa: F401

pytest.importorskip("fastapi")

from server.brain import ask  # noqa: E402

ROWS = ["2|1|107000000000|107000000000", "2|3|60000000000|160000000000"]


def _open(room_server, mac=CLONER1, rows=ROWS):
    return room_server["anon"].post("/api/v1/agent/ask-open", json={"mac": mac, "kind": "share", "rows": rows})


def _asks_of(room_server, mac):
    body = {**hello_body(mac), "joining": False}
    response = room_server["anon"].post("/api/v1/agent/hello", json=body)
    assert response.status_code == 200, response.text
    return response.json()["asks"]


def _answer(room_server, mac, ask_id, option):
    return room_server["anon"].post("/api/v1/agent/ask-answer", json={"mac": mac, "ask_id": ask_id, "option": option})


def _asked(room_server):
    # a plain call, not a fixture: a failure of the open must be a FAILED test, not an ERROR at setup (qcollect: ERROR = not a control)
    _running_three(room_server)
    response = _open(room_server)
    assert response.status_code == 200, response.text
    return room_server, response.json()["ask_id"]


def test_the_build_machine_that_started_the_round_is_asked_with_the_buttons(room_server):
    room_server, ask_id = _asked(room_server)
    [seen] = _asks_of(room_server, BUILD)
    assert seen["id"] == ask_id and seen["state"] == "open" and seen["about_other"] is True
    assert "ממתין לאישור חלוקת המקום" in seen["title_he"]
    assert [o["id"] for o in seen["options"]] == ["split", "skip"]
    assert [o["label_he"] for o in seen["options"]] == ["אשר וכתוב", "דלג"]
    assert "מחיצה 3" in seen["detail_he"]


def test_the_cloner_itself_still_gets_its_own_question_flagged_as_its_own(room_server):
    room_server, ask_id = _asked(room_server)
    [own] = _asks_of(room_server, CLONER1)
    assert own["id"] == ask_id and own["about_other"] is False


def test_another_cloner_and_another_build_machine_are_not_asked(room_server):
    room_server, _ = _asked(room_server)
    assert _asks_of(room_server, CLONER2) == []
    _register_build(room_server, "aa:bb:cc:00:00:11")
    assert _asks_of(room_server, "aa:bb:cc:00:00:11") == []


def test_an_answer_from_the_build_machine_reaches_the_cloner_as_what_to_do(room_server):
    room_server, ask_id = _asked(room_server)
    response = _answer(room_server, BUILD, ask_id, "split")
    assert response.status_code == 200, response.text
    [on_cloner] = _asks_of(room_server, CLONER1)
    assert (on_cloner["state"], on_cloner["effective"], on_cloner["by_user"]) == ("answered", "split", True)
    assert on_cloner["answered_by"] == BUILD
    [on_build] = _asks_of(room_server, BUILD)
    assert on_build["state"] == "answered"


def test_an_answer_from_the_console_closes_it_and_a_late_one_is_refused(room_server):
    room_server, ask_id = _asked(room_server)
    listed = room_server["admin"].get("/api/console/brain/asks").json()
    assert [a["id"] for a in listed["open"]] == [ask_id]
    done = room_server["admin"].post(f"/api/console/brain/asks/{ask_id}/answer", json={"option": "skip"})
    assert done.status_code == 200, done.text
    assert _answer(room_server, BUILD, ask_id, "split").status_code == 409
    [on_cloner] = _asks_of(room_server, CLONER1)
    assert (on_cloner["state"], on_cloner["effective"]) == ("answered", "skip")


def test_a_machine_that_did_not_start_the_round_cannot_answer_for_the_cloner(room_server):
    room_server, ask_id = _asked(room_server)
    assert _answer(room_server, CLONER2, ask_id, "split").status_code == 403
    _register_build(room_server, "aa:bb:cc:00:00:11")
    assert _answer(room_server, "aa:bb:cc:00:00:11", ask_id, "split").status_code == 403
    assert ask.resolution(room_server["ctx"].conn, ask_id).state == "open"


def test_no_answer_is_the_safe_default_and_never_an_approval(room_server):
    room_server, ask_id = _asked(room_server)
    conn = room_server["ctx"].conn
    conn.execute("UPDATE brain_asks SET expires_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (ask_id,))
    conn.commit()
    [on_cloner] = _asks_of(room_server, CLONER1)
    assert (on_cloner["state"], on_cloner["effective"], on_cloner["by_user"]) == ("expired", "skip", False)


def test_malformed_rows_open_nothing(room_server):
    _running_three(room_server)
    for rows in (None, [], "2|1|1|1", ["2|1|1"], ["a|1|1|1"], ["2|1|1|-1"], ROWS * 9):
        assert _open(room_server, rows=rows).status_code == 503
    assert _asks_of(room_server, BUILD) == []
    assert _open(room_server, CLONER3).status_code == 200


def test_the_same_question_is_not_opened_twice(room_server):
    room_server, ask_id = _asked(room_server)
    assert _open(room_server).json()["ask_id"] == ask_id


def test_two_conflicting_answers_at_once_leave_one_winner_and_the_cloner_gets_that_one(room_server):
    """The console and the build machine answer at the same moment, opposite ways: the server takes exactly one, the
    other is refused (409), and the cloner is told the winner's answer -- never both, never a mix."""
    import threading

    room_server, ask_id = _asked(room_server)
    results = {}
    gate = threading.Barrier(2)

    def go(who, post):
        gate.wait()
        results[who] = post().status_code

    console = threading.Thread(target=go, args=("console", lambda: room_server["admin"].post(
        f"/api/console/brain/asks/{ask_id}/answer", json={"option": "skip"})))
    build = threading.Thread(target=go, args=("build", lambda: _answer(room_server, BUILD, ask_id, "split")))
    console.start(); build.start(); console.join(); build.join()
    assert sorted(results.values()) == [200, 409], results
    winner = "skip" if results["console"] == 200 else "split"
    [on_cloner] = _asks_of(room_server, CLONER1)
    assert (on_cloner["state"], on_cloner["effective"]) == ("answered", winner)
    [on_build] = _asks_of(room_server, BUILD)
    assert on_build["answer"] == winner
