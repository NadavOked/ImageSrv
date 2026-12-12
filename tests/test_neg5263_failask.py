"""#5263 -- בקרה שלילית ל-`server/brain/failask.py` (A38, מסך הכשל כשאלה): לקובץ לא היה טסט כלל. `sync` ו-`carry_out` נקראים ישירות
מול חיבור SQLite אמיתי; בקשות הכוח נתפסות בתחליף, כי מה שנבדק כאן הוא ההחלטה איזו בקשה, ולא ערוץ הכוח עצמו.
"""

from __future__ import annotations

import logging

import pytest

from server import db
from server.brain import ask, failask, veto
from server.rounds import room_console

MAC = "aa:bb:cc:dd:ee:01"
NAME = "HP-7"


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "failask.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    veto.forget()


def _asks(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM brain_asks ORDER BY id")]


# --- failing ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("prompt,expected", [("FAILED: the round failed", True), ("   FAILED:x", True), ("FAILED:", True),
                                              ("FAILED", False), ("failed: x", False), ("x FAILED: y", False), ("", False),
                                              (None, False), (5, False), (["FAILED:"], False)])
def test_only_a_prompt_that_starts_with_the_failure_prefix_is_a_failure_screen(prompt, expected):
    assert failask.failing(prompt) is expected


def test_the_constants_and_the_four_options_are_what_the_catalog_says():
    assert (failask.POINT, failask.PREFIX, failask.EPISODE) == ("A38", "FAILED:", "failask.episode.")
    assert [o.id for o in failask.OPTIONS] == ["keep", "reboot", "windows", "poweroff"]
    assert failask.POWER == {"reboot": room_console.REBOOT, "windows": room_console.WINDOWS, "poweroff": room_console.POWEROFF}


# --- sync: one question for each failure -----------------------------------------------------------------------------


def test_a_failure_screen_opens_one_question_with_the_screens_message_and_remembers_it(conn):
    failask.sync(conn, MAC, NAME, "FAILED:   the disk was skipped  ")
    [row] = _asks(conn)
    assert row["point"] == "A38" and row["title_he"] == "השיכפול נכשל והמחשב ממתין לאדם"
    assert row["safe_default"] == "keep" and row["state"] == "open"
    assert (row["entity_kind"], row["entity_key"]) == ("machine", MAC)
    assert row["expires_at"] == ask.NO_CLOCK, "waiting for a person has no clock"
    assert f"{NAME} נשאר דלוק על מסך הכשל" in row["detail_he"] and row["detail_he"].endswith("ההודעה במסך: the disk was skipped")
    assert db.get_setting(conn, failask.EPISODE + MAC) == str(row["id"])
    assert row["who_json"] == '["admin"]' or "admin" in row["who_json"]


def test_a_failure_screen_without_a_message_says_none(conn):
    failask.sync(conn, MAC, NAME, "FAILED:")
    [row] = _asks(conn)
    assert "ההודעה במסך" not in row["detail_he"]


def test_the_message_is_cut_at_one_hundred_and_sixty_characters(conn):
    failask.sync(conn, MAC, NAME, "FAILED: " + "x" * 300)
    [row] = _asks(conn)
    assert row["detail_he"].endswith("ההודעה במסך: " + "x" * 160)


def test_the_same_failure_is_asked_once_even_after_it_was_answered(conn):
    failask.sync(conn, MAC, NAME, "FAILED: a")
    [row] = _asks(conn)
    ask.answer(conn, row["id"], "reboot", by="admin1", role=ask.ADMIN)
    failask.sync(conn, MAC, NAME, "FAILED: a")
    failask.sync(conn, MAC, NAME, "FAILED: a different message, same episode")
    assert len(_asks(conn)) == 1


def test_leaving_the_failure_screen_withdraws_the_open_question_and_ends_the_episode(conn):
    failask.sync(conn, MAC, NAME, "FAILED: a")
    [row] = _asks(conn)
    failask.sync(conn, MAC, NAME, "booting")
    [row] = _asks(conn)
    assert row["state"] == "cancelled"
    assert db.get_setting(conn, failask.EPISODE + MAC) is None
    failask.sync(conn, MAC, NAME, "FAILED: b")
    assert [r["state"] for r in _asks(conn)] == ["cancelled", "open"], "a new failure is a new question"


def test_a_machine_that_was_never_on_a_failure_screen_leaves_no_trace(conn):
    failask.sync(conn, MAC, NAME, None)
    failask.sync(conn, MAC, NAME, "waiting")
    assert _asks(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM settings WHERE key LIKE 'failask.%'").fetchone()[0] == 0


def test_one_machines_episode_does_not_touch_anothers(conn):
    other = "aa:bb:cc:dd:ee:02"
    failask.sync(conn, MAC, NAME, "FAILED: a")
    failask.sync(conn, other, "HP-8", "FAILED: b")
    failask.sync(conn, MAC, NAME, "booting")
    assert {r["entity_key"]: r["state"] for r in _asks(conn)} == {MAC: "cancelled", other: "open"}
    assert db.get_setting(conn, failask.EPISODE + other) is not None


@pytest.mark.parametrize("raw", ["", "abc", "12x", "-3", "1.5"])
def test_an_episode_that_is_not_a_number_is_no_episode(conn, raw):
    db.set_setting(conn, failask.EPISODE + MAC, raw)
    failask.sync(conn, MAC, NAME, "FAILED: a")
    assert len(_asks(conn)) == 1, "a garbled record is not 'we already asked'"


@pytest.mark.parametrize("mode,opens", [("off", False), ("shadow", True), ("enforce", True)])
def test_the_mode_switch_decides_whether_a_question_is_opened(conn, mode, opens):
    db.set_setting(conn, veto.SETTING, mode)
    failask.sync(conn, MAC, NAME, "FAILED: a")
    assert bool(_asks(conn)) is opens
    assert (db.get_setting(conn, failask.EPISODE + MAC) is not None) is opens


def test_a_failure_in_the_handling_is_logged_and_never_reaches_the_hello(conn, caplog):
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        failask.sync(None, MAC, NAME, "FAILED: a")
    assert any("was not handled" in r.getMessage() for r in caplog.records)


# --- carry_out ---------------------------------------------------------------------------------------------------------


@pytest.fixture()
def power(monkeypatch):
    calls = []
    monkeypatch.setattr(room_console, "request_power", lambda conn, macs, action, by: calls.append(("power", macs, action, by)))
    monkeypatch.setattr(room_console, "request_windows", lambda conn, mac, by: calls.append(("windows", mac, by)))
    return calls


def _done(answer, state=ask.ANSWERED, entity=None, by="admin1"):
    return {"answer": answer, "state": state, "entity": {"kind": "machine", "key": MAC} if entity is None else entity,
            "answered_by": by}


def test_a_reboot_and_a_poweroff_are_power_requests_for_that_machine_by_that_person(conn, power):
    assert failask.carry_out(conn, _done("reboot")) == room_console.REBOOT
    assert failask.carry_out(conn, _done("poweroff", by="u2")) == room_console.POWEROFF
    assert power == [("power", [MAC], room_console.REBOOT, "admin1"), ("power", [MAC], room_console.POWEROFF, "u2")]


def test_windows_is_its_own_request_and_not_a_power_request(conn, power):
    assert failask.carry_out(conn, _done("windows", by="u3")) == room_console.WINDOWS
    assert power == [("windows", MAC, "u3")]


def test_keeping_a_question_that_was_not_answered_or_has_no_machine_does_nothing(conn, power):
    assert failask.carry_out(conn, _done("keep")) is None
    assert failask.carry_out(conn, _done("nonsense")) is None
    assert failask.carry_out(conn, _done("reboot", state=ask.EXPIRED)) is None
    assert failask.carry_out(conn, _done("reboot", state=ask.CANCELLED)) is None
    assert failask.carry_out(conn, _done("reboot", entity={})) is None
    assert power == []
