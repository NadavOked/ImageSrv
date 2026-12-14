"""#5360 -- `server/learn/waits.py`: how long a round waited for a person, and on what.

`test_learn_waits_1889.py`, `test_brain_time_forecast_3469.py` and `test_waits_prompt_events_3470.py` cover the feature (a round counted
by what it waited for, the new and the old event names, the health row). What is asserted here is the module on rows made here, at the
edges: the window of a round (both ends inclusive, in time and not in text), which waves belong to it (cloner groups, multicast,
started), which journal lines count (the right events, of the right waves, in the right window, with a readable "N s"), what is `None`
("not measured" is not zero) and what is truncated, the seven-day week, the minutes in words, and the health row's three states.

Mutation check (#5360, 52 curated one-line mutants of `waits.py`, each run alone against this file): 47 are killed. Five are equivalent and
stay alive, and are written down here instead of being tested around:
* the first `_HELD`/`_FREED` (lines 35-36): the same two constants are defined again at lines 89-90 and the later definition wins at run
  time, so a change to the first is never seen (the duplicate is #5384; the mutants on the second definition are killed);
* `^` dropped from `_RELEASED`: both users call `.match`, which anchors at the start anyway;
* `_span`: `a is None or b is None` -> `and`: `fromisoformat(None)` raises `TypeError`, which the next lines turn into `None` as well;
* `started = list(waves)` in `round_waits`: a wave that never started has a `None`/empty `started_at`, and `_span` of that is `None`, which
  the next line filters out, so the list of "started" waves only ever differed by items that were dropped later;
* `len(rows)` -> `len(got)` in `week`: `got` has one item per row.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import pytest

from server import db
from server.learn import waits

T0 = datetime(2026, 11, 20, 8, 0, 0, tzinfo=timezone.utc)


def iso(seconds: float) -> str:
    return (T0 + timedelta(seconds=seconds)).isoformat()


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "imagesrv.db")
    c.execute("INSERT OR IGNORE INTO groups (id, label, role) VALUES ('grp_STATIONS', 'stations', 'classroom')")
    c.commit()
    return c


def wave(conn, sid, created, started, *, group="grp_CLONERS", kind="multicast"):
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                 " last_join_at, started_at, closed_at, kind) VALUES (?, ?, 'img', 'p', 1, 300, 'closed', 't', ?, 0, ?, NULL, ?)",
                 (sid, group, iso(created), None if started is None else iso(started), kind))
    conn.commit()


def jr(conn, at, event, detail):
    conn.execute("INSERT INTO journal (ts, event, detail) VALUES (?,?,?)", (iso(at), event, detail))
    conn.commit()


def rw(conn, lo=0, hi=1000):
    return waits.round_waits(conn, iso(lo), iso(hi))


# --- _span -------------------------------------------------------------------------------------------------------------------------


def test_a_span_is_the_seconds_between_two_stamps_and_zero_is_a_span():
    assert waits._span(iso(0), iso(90.5)) == 90.5
    assert waits._span(iso(5), iso(5)) == 0.0


@pytest.mark.parametrize("a, b", [(None, "2026-11-20T08:00:00+00:00"), ("2026-11-20T08:00:00+00:00", None), ("not a time", "also not"),
                                  (5, 6)])
def test_a_span_with_a_missing_or_unreadable_end_is_none(a, b):
    assert waits._span(a, b) is None


def test_a_span_that_runs_backwards_is_none_and_not_a_negative_number():
    assert waits._span(iso(10), iso(9)) is None


# --- round_waits: the waves of the round ------------------------------------------------------------------------------------------------


def test_the_open_wait_is_the_sum_of_the_started_waves_and_a_wave_that_never_left_is_not_counted(conn):
    wave(conn, "w1", 10, 70)
    wave(conn, "w2", 100, 130)
    wave(conn, "w3", 200, None)
    got = rw(conn)
    assert got["waves"] == 3 and got["open_wait_s"] == 90


def test_the_open_wait_is_cut_to_whole_seconds_after_the_sum_and_not_rounded(conn):
    wave(conn, "w1", 10, 11.5)
    wave(conn, "w2", 100, 101.4)
    assert rw(conn)["open_wait_s"] == 2                                    # 2.9 seconds


def test_no_started_wave_is_none_and_not_zero_and_a_wave_that_started_before_it_was_created_is_not_counted(conn):
    wave(conn, "w1", 10, None)
    assert rw(conn)["open_wait_s"] is None
    wave(conn, "w2", 50, 40)
    assert rw(conn)["open_wait_s"] is None and rw(conn)["waves"] == 2
    wave(conn, "w3", 60, 60)
    assert rw(conn)["open_wait_s"] == 0                                    # a wave that left at once waited zero seconds


def test_only_multicast_waves_of_the_cloner_groups_belong_to_the_round(conn):
    wave(conn, "ok", 10, 20)
    wave(conn, "uni", 10, 20, kind="unicast")
    wave(conn, "stations", 10, 20, group="grp_STATIONS")
    got = rw(conn)
    assert got["waves"] == 1 and got["open_wait_s"] == 10


def test_a_wave_belongs_to_the_round_from_its_first_second_to_its_last_inclusive(conn):
    wave(conn, "before", 99, 120)
    wave(conn, "at_start", 100, 130)
    wave(conn, "at_end", 200, 210)
    wave(conn, "after", 201, 220)
    got = rw(conn, 100, 200)
    assert got["waves"] == 2 and got["open_wait_s"] == 40


def test_the_window_is_compared_as_times_and_not_as_text(conn):
    wave(conn, "w", 10, 20)
    created = (T0 + timedelta(seconds=10)).astimezone(timezone(timedelta(hours=2))).isoformat()      # the same instant, written with +02:00
    assert waits.round_waits(conn, created, iso(1000))["waves"] == 1


def test_a_round_that_is_still_open_counts_the_waves_up_to_now(conn):
    now = datetime.now(timezone.utc)
    t = (now - timedelta(minutes=5)).isoformat()
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                 " last_join_at, started_at, kind) VALUES ('now', 'grp_CLONERS', 'i', 'p', 1, 1, 'open', 't', ?, 0, ?, 'multicast')",
                 (t, (now - timedelta(minutes=4)).isoformat()))
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                 " last_join_at, kind) VALUES ('future', 'grp_CLONERS', 'i', 'p', 1, 1, 'open', 't', ?, 0, 'multicast')",
                 ((now + timedelta(hours=1)).isoformat(),))
    conn.commit()
    got = waits.round_waits(conn, (now - timedelta(hours=1)).isoformat(), None)
    assert got["waves"] == 1 and got["open_wait_s"] == 60


# --- round_waits: the operator's questions ------------------------------------------------------------------------------------------------


def test_a_hold_and_its_release_are_counted_with_their_seconds(conn):
    wave(conn, "w1", 10, 20)
    jr(conn, 20, "send_held_prompt", "w1 78:ac:c0:9b:11:c2")
    jr(conn, 80, "send_prompt_released", "w1 960s")
    got = rw(conn)
    assert (got["smart_hold_s"], got["smart_holds"], got["smart_unreleased"]) == (960, 1, 0)


def test_the_old_event_names_count_too(conn):
    wave(conn, "w1", 10, 20)
    jr(conn, 20, "send_held_smart", "w1 a")
    jr(conn, 80, "send_hold_released", "w1 100s")
    got = rw(conn)
    assert (got["smart_hold_s"], got["smart_holds"], got["smart_unreleased"]) == (100, 1, 0)


def test_the_seconds_of_all_the_waves_add_up_and_a_wave_released_twice_is_one_hold_with_both_amounts(conn):
    for sid in ("w1", "w2"):
        wave(conn, sid, 10, 20)
    jr(conn, 30, "send_prompt_released", "w1 100s")
    jr(conn, 40, "send_prompt_released", "w2 50s")
    jr(conn, 50, "send_prompt_released", "w2 25s")
    got = rw(conn)
    assert got["smart_hold_s"] == 175 and got["smart_holds"] == 2


def test_a_hold_that_was_never_released_is_counted_without_seconds_and_the_seconds_stay_none(conn):
    wave(conn, "w1", 10, 20)
    wave(conn, "w2", 10, 20)
    jr(conn, 30, "send_held_prompt", "w1 a")
    jr(conn, 31, "send_held_prompt", "w2 b")
    jr(conn, 32, "send_held_prompt", "w2 c")                               # the same wave held twice: still one wave
    got = rw(conn)
    assert (got["smart_hold_s"], got["smart_holds"], got["smart_unreleased"]) == (None, 0, 2)


def test_a_release_cancels_only_its_own_waves_hold(conn):
    wave(conn, "w1", 10, 20)
    wave(conn, "w2", 10, 20)
    jr(conn, 30, "send_held_prompt", "w1 a")
    jr(conn, 31, "send_held_prompt", "w2 b")
    jr(conn, 60, "send_prompt_released", "w1 30s")
    got = rw(conn)
    assert (got["smart_hold_s"], got["smart_holds"], got["smart_unreleased"]) == (30, 1, 1)


def test_a_line_of_a_wave_outside_the_round_or_a_time_outside_its_window_or_another_event_does_not_count(conn):
    wave(conn, "w1", 10, 20)
    jr(conn, 30, "send_prompt_released", "ses_other 999s")                # a wave of another round
    jr(conn, -1, "send_prompt_released", "w1 777s")                       # before the round
    jr(conn, 1001, "send_prompt_released", "w1 888s")                     # after it
    jr(conn, 30, "send_started", "w1 555s")                               # some other event
    got = rw(conn)
    assert (got["smart_hold_s"], got["smart_holds"], got["smart_unreleased"]) == (None, 0, 0)


def test_a_line_at_the_first_and_the_last_second_of_the_round_counts(conn):
    wave(conn, "w1", 0, 5)
    jr(conn, 0, "send_prompt_released", "w1 10s")
    jr(conn, 1000, "send_prompt_released", "w1 20s")
    assert rw(conn)["smart_hold_s"] == 30


@pytest.mark.parametrize("detail", ["w1 abc", "w1 12", "w1", "w1 -5s", "w1 12.5s", "", "w1s 12s", "w1 s", "w1 12sec", "w1 12s7"])
def test_a_release_line_without_a_readable_number_of_seconds_is_not_a_release(conn, detail):
    wave(conn, "w1", 10, 20)
    jr(conn, 30, "send_prompt_released", detail)
    got = rw(conn)
    assert got["smart_hold_s"] is None and got["smart_holds"] == 0


def test_a_release_with_a_trailing_word_after_the_seconds_is_read(conn):
    wave(conn, "w1", 10, 20)
    jr(conn, 30, "send_prompt_released", "w1 42s (answered)")
    assert rw(conn)["smart_hold_s"] == 42


def test_a_round_whose_read_fails_has_every_field_none_and_the_failure_is_logged(conn, caplog):
    conn.execute("DROP TABLE sessions")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_waits"):
        got = rw(conn)
    assert got == {"waves": None, "open_wait_s": None, "smart_hold_s": None, "smart_holds": None, "smart_unreleased": None}
    assert "round waits failed" in caplog.text


# --- wave_hold ---------------------------------------------------------------------------------------------------------------------------


def test_a_wave_hold_is_the_seconds_between_its_hold_and_its_release_of_either_pair_of_events(conn):
    jr(conn, 1, "send_held_prompt", "w1 a")
    jr(conn, 2, "send_prompt_released", "w1 40s")
    assert waits.wave_hold(conn, "w1") == 40
    jr(conn, 3, "send_held_smart", "w2 a")
    jr(conn, 4, "send_hold_released", "w2 15s")
    assert waits.wave_hold(conn, "w2") == 15


def test_a_wave_hold_adds_up_every_release_and_is_none_when_a_hold_was_not_released(conn):
    jr(conn, 1, "send_held_prompt", "w1 a")
    jr(conn, 2, "send_prompt_released", "w1 40s")
    jr(conn, 3, "send_held_prompt", "w1 a")
    assert waits.wave_hold(conn, "w1") is None                             # two holds, one release: still waiting
    jr(conn, 4, "send_prompt_released", "w1 10s")
    assert waits.wave_hold(conn, "w1") == 50


def test_a_hold_under_the_old_event_name_that_was_never_released_is_counted_as_waiting_in_both_readers(conn):
    wave(conn, "w1", 10, 20)
    jr(conn, 30, "send_held_smart", "w1 a")
    assert rw(conn)["smart_unreleased"] == 1
    jr(conn, 31, "send_held_smart", "w2 a")
    jr(conn, 32, "send_held_smart", "w2 b")
    jr(conn, 33, "send_hold_released", "w2 10s")
    assert waits.wave_hold(conn, "w2") is None                            # two holds, one release


def test_a_release_with_no_hold_event_is_a_hold_because_the_chunk_engine_writes_no_hold_event(conn):
    jr(conn, 2, "send_prompt_released", "w1 40s")
    assert waits.wave_hold(conn, "w1") == 40


def test_no_event_at_all_is_not_measured_and_is_not_zero(conn):
    assert waits.wave_hold(conn, "w1") is None
    jr(conn, 1, "send_held_prompt", "w1 a")
    assert waits.wave_hold(conn, "w1") is None


def test_the_events_of_another_wave_or_another_kind_do_not_count_for_this_one(conn):
    jr(conn, 2, "send_prompt_released", "w2 40s")
    jr(conn, 3, "send_started", "w1 9s")
    jr(conn, 4, "send_prompt_released", "w1 garbage")
    jr(conn, 5, "send_prompt_released", "w1x 9s")
    assert waits.wave_hold(conn, "w1") is None


def test_a_failure_while_reading_the_hold_is_none_and_is_logged(conn, caplog):
    conn.execute("DROP TABLE journal")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_waits"):
        assert waits.wave_hold(conn, "w1") is None
    assert "wave hold failed" in caplog.text


# --- week --------------------------------------------------------------------------------------------------------------------------------


NOW = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)


def closed_round(conn, rid, closed_at, *, state="closed", created_at=None):
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at, closed_at)"
                 " VALUES (?, 'img', 4, ?, 't', ?, ?)",
                 (rid, state, (created_at or closed_at - timedelta(minutes=30)).isoformat(), closed_at.isoformat()))
    conn.commit()


def test_a_week_is_the_rounds_closed_in_the_last_seven_days_and_the_boundary_is_inclusive(conn):
    closed_round(conn, "in", NOW - timedelta(days=6, hours=23))
    closed_round(conn, "edge", NOW - timedelta(days=7))
    closed_round(conn, "out", NOW - timedelta(days=7, seconds=1))
    assert waits.WEEK_DAYS == 7 and waits.week(conn, NOW)["rounds"] == 2


def test_a_week_counts_closed_and_failed_rounds_and_not_open_ones(conn):
    closed_round(conn, "c", NOW - timedelta(hours=1), state="closed")
    closed_round(conn, "f", NOW - timedelta(hours=2), state="failed")
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at) VALUES"
                 " ('o', 'img', 4, 'active', 't', ?)", ((NOW - timedelta(hours=1)).isoformat(),))
    conn.commit()
    assert waits.week(conn, NOW)["rounds"] == 2


def test_a_week_with_nothing_measured_is_none_in_every_total(conn):
    closed_round(conn, "c", NOW - timedelta(hours=1))
    assert waits.week(conn, NOW) == {"rounds": 1, "smart_hold_s": None, "longest_s": None, "open_wait_s": None}


def test_the_totals_of_a_week_are_the_sum_the_longest_single_round_and_the_open_waits(conn):
    for rid, hours_ago, hold, opened in (("a", 3, 120, 30), ("b", 2, 300, None), ("c", 1, None, 50)):
        closed = NOW - timedelta(hours=hours_ago)
        closed_round(conn, rid, closed)
        sid = "w" + rid
        created = closed - timedelta(minutes=20)
        conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                     " last_join_at, started_at, kind) VALUES (?, 'grp_CLONERS', 'i', 'p', 1, 1, 'closed', 't', ?, 0, ?, 'multicast')",
                     (sid, created.isoformat(), None if opened is None else (created + timedelta(seconds=opened)).isoformat()))
        if hold is not None:
            conn.execute("INSERT INTO journal (ts, event, detail) VALUES (?, 'send_prompt_released', ?)",
                         ((created + timedelta(minutes=5)).isoformat(), f"{sid} {hold}s"))
    conn.commit()
    assert waits.week(conn, NOW) == {"rounds": 3, "smart_hold_s": 420, "longest_s": 300, "open_wait_s": 80}


# --- the words ---------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seconds, text", [(0, "פחות מדקה"), (59, "פחות מדקה"), (60, "1 דק'"), (89, "1 דק'"), (91, "2 דק'"),
                                           (960, "16 דק'")])
def test_minutes_are_less_than_a_minute_below_sixty_and_rounded_above(seconds, text):
    assert waits._min(seconds) == text


# --- health_checks ----------------------------------------------------------------------------------------------------------------------


def seed_week(conn, hold_s, *, opened_s=60, rounds=1):
    """`rounds` closed rounds an hour ago; the first one has a wave that waited `opened_s` and a hold of `hold_s` (None = no release)."""
    now = datetime.now(timezone.utc)
    for i in range(rounds):
        closed = now - timedelta(hours=1 + i)
        created = closed - timedelta(minutes=30)
        conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at, closed_at)"
                     " VALUES (?, 'img', 4, 'closed', 't', ?, ?)", (f"r{i}", created.isoformat(), closed.isoformat()))
        if i:
            continue
        conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                     " last_join_at, started_at, kind) VALUES ('w0', 'grp_CLONERS', 'i', 'p', 1, 1, 'closed', 't', ?, 0, ?, 'multicast')",
                     (created.isoformat(), (created + timedelta(seconds=opened_s)).isoformat()))
        if hold_s is not None:
            conn.execute("INSERT INTO journal (ts, event, detail) VALUES (?, 'send_prompt_released', ?)",
                         ((created + timedelta(minutes=2)).isoformat(), f"w0 {hold_s}s"))
    conn.commit()


def test_no_closed_round_this_week_is_no_row(conn):
    assert waits.health_checks(conn) == []


def test_a_week_without_one_release_event_is_unchecked_and_never_green(conn):
    seed_week(conn, None)
    (row,) = waits.health_checks(conn)
    assert row == {"id": "operator_waits", "label": "המתנה למפעיל (7 ימים)", "state": "off",
                   "detail": "1 סבבים: חיכו לתשובות SMART לא נמדד; גלים פתוחים עד היציאה 1 דק' -- אין אירוע שחרור ביומן"}


def test_a_short_wait_is_green_with_the_totals_in_words(conn):
    seed_week(conn, 120)
    (row,) = waits.health_checks(conn)
    assert row["state"] == "ok" and row["id"] == "operator_waits"
    assert row["detail"] == "1 סבבים: חיכו לתשובות SMART 2 דק' (בסבב אחד עד 2 דק'); גלים פתוחים עד היציאה 1 דק'"


def test_a_wait_of_five_minutes_exactly_is_orange_with_the_recommendation_and_a_minute_less_is_not(conn):
    seed_week(conn, waits.SMART_WARN_S - 1)
    (row,) = waits.health_checks(conn)
    assert row["state"] == "ok" and waits.RECOMMEND_HE not in row["detail"]
    conn.execute("DELETE FROM journal")
    conn.execute("INSERT INTO journal (ts, event, detail) VALUES (?, 'send_prompt_released', ?)",
                 ((datetime.now(timezone.utc) - timedelta(hours=1, minutes=28)).isoformat(), f"w0 {waits.SMART_WARN_S}s"))
    conn.commit()
    (row,) = waits.health_checks(conn)
    assert waits.SMART_WARN_S == 300 and row["state"] == "warn" and row["detail"].endswith(" — " + waits.RECOMMEND_HE)


def test_several_rounds_say_how_many_and_the_longest_of_them(conn):
    seed_week(conn, 400, rounds=3)
    (row,) = waits.health_checks(conn)
    assert row["detail"].startswith("3 סבבים: חיכו לתשובות SMART 7 דק' (בסבב אחד עד 7 דק')")


def test_an_open_wait_that_was_not_measured_says_so(conn):
    now = datetime.now(timezone.utc)
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, opened_by, created_at, closed_at)"
                 " VALUES ('r0', 'img', 4, 'closed', 't', ?, ?)", ((now - timedelta(hours=2)).isoformat(), (now - timedelta(hours=1)).isoformat()))
    conn.execute("INSERT INTO journal (ts, event, detail) VALUES (?, 'send_prompt_released', 'w0 30s')", ((now - timedelta(hours=1, minutes=30)).isoformat(),))
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                 " last_join_at, kind) VALUES ('w0', 'grp_CLONERS', 'i', 'p', 1, 1, 'closed', 't', ?, 0, 'multicast')", ((now - timedelta(hours=1, minutes=40)).isoformat(),))
    conn.commit()
    (row,) = waits.health_checks(conn)
    assert row["detail"].endswith("גלים פתוחים עד היציאה לא נמדד")


def test_a_failure_to_read_is_an_unchecked_row_and_not_an_empty_list_and_is_logged(conn, caplog):
    conn.execute("DROP TABLE room_rounds")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_waits"):
        assert waits.health_checks(conn) == [{"id": "operator_waits", "label": "המתנה למפעיל (7 ימים)", "state": "off",
                                              "detail": "לא נבדק — הקריאה נכשלה"}]
    assert "operator waits health failed" in caplog.text
