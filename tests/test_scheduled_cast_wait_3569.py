"""#3569 (Nadav 01/12): a room wave starts by a minimum of cloners **or by time**. With the rule enforced (``brain_veto_mode=enforce`` and
``brain_scheduled_cast=true``) an open wave that still waits for cloners that have not connected goes out with the ones that are ready once
``WAIT_BUDGET_S`` has passed; the console is told how long is left (``round.wait``). With the switch off nothing changes: the wave waits for
everyone, and the screen is not given a countdown it could not keep."""
from datetime import datetime, timedelta, timezone

import test_server_room
from server.brain import scheduled_cast
from server.db import set_setting
from test_scheduled_cast_3569 import backdate, decision, open_wave
from test_server_room import CLONER1, CLONER2, cloner_hello

room_server = test_server_room.room_server     # the fixture, re-exported
BUDGET = 300     # WAIT_BUDGET_S, written out: a test that reads the constant from the module fails on an AttributeError without it, not on behaviour


def _state(conn, wave):
    return conn.execute("SELECT state FROM sessions WHERE id=?", (wave,)).fetchone()[0]


def _two_cloners(room_server, switch):
    conn = room_server["ctx"].conn
    set_setting(conn, "brain_veto_mode", "enforce")
    set_setting(conn, "brain_scheduled_cast", switch)
    wave = open_wave(room_server, {CLONER1: ["S1"], CLONER2: ["S2"]}, 2)
    return conn, wave


def test_enforced_wave_starts_by_time_with_the_cloner_that_is_ready(room_server):
    conn, wave = _two_cloners(room_server, "true")
    assert cloner_hello(room_server["anon"], CLONER1, ["S1"])["session"]["state"] == "open"
    backdate(conn, wave, BUDGET - 60)
    assert cloner_hello(room_server["anon"], CLONER1, ["S1"])["session"]["state"] == "open", "inside the budget the wave still waits for the second cloner"
    backdate(conn, wave, BUDGET + 1)
    assert cloner_hello(room_server["anon"], CLONER1, ["S1"])["session"]["state"] == "running"
    assert decision(conn, wave)["verdict"] == "DEADLINE"


def test_switch_off_the_wave_keeps_waiting_for_everyone(room_server):
    conn, wave = _two_cloners(room_server, "false")
    cloner_hello(room_server["anon"], CLONER1, ["S1"])
    backdate(conn, wave, BUDGET + 600)
    assert cloner_hello(room_server["anon"], CLONER1, ["S1"])["session"]["state"] == "open"
    assert _state(conn, wave) == "open"


def test_the_room_view_carries_the_countdown_only_when_it_is_kept(room_server):
    conn, wave = _two_cloners(room_server, "true")
    cloner_hello(room_server["anon"], CLONER1, ["S1"])
    on = room_server["deploy"].get("/api/console/room").json()["round"].get("wait")
    assert on is not None, "the room view has no `wait` for an open wave"
    assert on["enforced"] is True and on["budget_s"] == BUDGET
    assert BUDGET - 20 <= on["remaining_s"] <= BUDGET
    assert datetime.fromisoformat(on["ends_at"]) > datetime.now(timezone.utc)
    set_setting(conn, "brain_scheduled_cast", "false")
    off = room_server["deploy"].get("/api/console/room").json()["round"]["wait"]
    assert off["enforced"] is False and off["ends_at"] is None and off["remaining_s"] is None, "shadow: no promised start"


def test_wait_view_budget_over_is_zero_not_negative_and_unreadable_start_is_no_deadline():
    class Conn:        # `enabled` reads the settings through get_setting; the view is built from the wave row only
        pass
    assert hasattr(scheduled_cast, "budget_over") and scheduled_cast.WAIT_BUDGET_S == BUDGET
    wave = {"id": "w1", "created_at": "not a time"}
    assert scheduled_cast.budget_over(Conn(), wave, datetime.now(timezone.utc)) is False
    start = datetime.now(timezone.utc) - timedelta(seconds=BUDGET + 50)
    assert scheduled_cast._budget_end({"created_at": start.isoformat()}) < datetime.now(timezone.utc)
    assert scheduled_cast._budget_end({"created_at": "2026-12-01T10:00:00"}) is None, "a naive time is not read as UTC"
