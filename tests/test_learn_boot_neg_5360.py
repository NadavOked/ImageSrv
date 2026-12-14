"""#5360 -- `server/learn/boot.py`: the time of every boot stage, per machine, and the verdict "this stage got slower".

`test_learn_boot_1848.py` covers the feature through `boottrace.record` with a fake clock (a transition measured, a regression journaled
with the step name, before/after an update). What is asserted here is the module on rows made here, by value and at the edges: which
transition is a measurement at all (the next step, in the chain, not `entry`, not backwards), the baseline (the median of the PREVIOUS
measurements, ten at most, at least three), the slow rule at its exact boundaries (twice the baseline AND three seconds more), the
before/after comparison (the two newest versions, fifty samples a side), and the health rows with their words.

Equivalent mutants, not tested: none left open.
"""

from __future__ import annotations

import logging

import pytest

from boot.trace import LOCAL_STEPS, STEP_INDEX, STEPS

from server import db
from server.learn import boot as learn_boot

MAC = "78:ac:c0:9b:11:c2"
OTHER = "aa:bb:cc:00:00:32"
KERNEL = "pre-initrd"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def put(conn, mac, step, seconds_oldest_first, version="v1"):
    for s in seconds_oldest_first:
        conn.execute("INSERT INTO boot_step_times (mac, step, seconds, version, at) VALUES (?,?,?,?,'t')", (mac, step, s, version))
    conn.commit()


def prev(step, at=100.0):
    return {"step": step, "idx": STEP_INDEX[step], "at_epoch": at}


def times(conn):
    return [dict(r) for r in conn.execute("SELECT mac, step, seconds, version FROM boot_step_times ORDER BY rowid")]


def journal(conn, event="boot_step_slow"):
    return [dict(r) for r in conn.execute("SELECT detail, machine FROM journal WHERE event = ?", (event,))]


def test_the_constants_the_issue_decided():
    assert (learn_boot.FACTOR, learn_boot.MIN_DELTA_S, learn_boot.WINDOW, learn_boot.MIN_SAMPLES) == (2, 3.0, 10, 3)
    assert learn_boot.SKIPPED == frozenset({"entry"})


# --- version ---------------------------------------------------------------------------------------------------------------------


def test_the_server_version_is_what_the_server_reports(monkeypatch):
    monkeypatch.setattr("server.core.version.server_version", lambda: "v7.1.2")
    assert learn_boot.version() == "v7.1.2"


def test_a_version_that_cannot_be_read_is_none_and_not_a_made_up_one_and_is_logged(monkeypatch, caplog):
    def broken():
        raise RuntimeError("no version")
    monkeypatch.setattr("server.core.version.server_version", broken)
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_boot"):
        assert learn_boot.version() is None
    assert "server version unreadable" in caplog.text


# --- measure: which transition is a measurement ---------------------------------------------------------------------------------------


def test_the_next_step_is_measured_from_the_previous_beacon_with_the_server_version(conn):
    got = learn_boot.measure(conn, MAC, "http-ok", prev("entry", 100.0), 100.25, "v3")
    assert got == pytest.approx(0.25)
    assert times(conn) == [{"mac": MAC, "step": "http-ok", "seconds": pytest.approx(0.25), "version": "v3"}]
    assert conn.execute("SELECT at FROM boot_step_times").fetchone()["at"]


def test_a_version_that_was_not_read_is_stored_as_null(conn):
    learn_boot.measure(conn, MAC, "http-ok", prev("entry"), 101.0)
    assert times(conn)[0]["version"] is None


def test_without_a_previous_beacon_nothing_is_measured(conn):
    assert learn_boot.measure(conn, MAC, "menu", None, 100.0) is None
    assert times(conn) == []


def test_a_step_outside_the_chain_is_not_measured(conn):
    assert learn_boot.measure(conn, MAC, "bogus", prev("menu"), 101.0) is None
    local = LOCAL_STEPS[1]
    assert learn_boot.measure(conn, MAC, local, {"step": LOCAL_STEPS[0], "idx": STEP_INDEX[LOCAL_STEPS[0]], "at_epoch": 100.0}, 101.0) is None
    assert times(conn) == []


def test_a_previous_beacon_outside_the_chain_is_not_a_starting_point_even_with_a_matching_index(conn):
    fake = {"step": "bogus", "idx": STEP_INDEX["http-ok"] - 1, "at_epoch": 100.0}
    assert learn_boot.measure(conn, MAC, "http-ok", fake, 101.0) is None
    assert times(conn) == []


def test_the_move_to_entry_is_the_wait_for_a_person_and_is_never_a_measurement(conn):
    assert STEP_INDEX["entry"] == STEP_INDEX["menu"] + 1
    assert learn_boot.measure(conn, MAC, "entry", prev("menu"), 9999.0) is None
    assert times(conn) == []


@pytest.mark.parametrize("delta", [0, 1, -2])
def test_only_the_very_next_step_is_a_measurement_not_the_same_one_a_later_one_or_one_two_back(conn, delta):
    here = STEP_INDEX["pre-boot"]
    other = {"step": KERNEL, "idx": here - 1 + (delta + 1), "at_epoch": 100.0}      # delta 0: the step itself; 1: after it; -2: two before
    assert learn_boot.measure(conn, MAC, "pre-boot", other, 105.0) is None
    assert times(conn) == []


def test_a_previous_beacon_with_no_server_time_is_not_a_starting_point(conn):
    assert learn_boot.measure(conn, MAC, "http-ok", {"step": "entry", "idx": STEP_INDEX["entry"], "at_epoch": None}, 101.0) is None
    assert times(conn) == []


def test_a_clock_that_went_back_is_not_a_measurement_and_a_zero_is(conn):
    assert learn_boot.measure(conn, MAC, "http-ok", prev("entry", 100.0), 99.0) is None
    assert times(conn) == []
    assert learn_boot.measure(conn, MAC, "http-ok", prev("entry", 100.0), 100.0) == 0.0
    assert [t["seconds"] for t in times(conn)] == [0.0]


# --- regression: the last measurement against its baseline ---------------------------------------------------------------------------------


def test_with_no_measurement_there_is_no_regression_verdict(conn):
    assert learn_boot.regression(conn, MAC, KERNEL) == {"seconds": None, "baseline": None, "samples": 0, "slow": None}


def test_one_measurement_is_a_measurement_and_not_a_baseline(conn):
    put(conn, MAC, KERNEL, [7.0])
    assert learn_boot.regression(conn, MAC, KERNEL) == {"seconds": 7.0, "baseline": None, "samples": 0, "slow": None}


def test_the_last_measurement_is_the_newest_and_the_samples_are_the_ones_before_it(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 2.0, 9.0])
    got = learn_boot.regression(conn, MAC, KERNEL)
    assert got["seconds"] == 9.0 and got["samples"] == 3 and got["baseline"] == 2.0


def test_two_previous_measurements_are_too_few_and_three_are_enough(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 20.0])
    assert learn_boot.regression(conn, MAC, KERNEL)["slow"] is None
    put(conn, OTHER, KERNEL, [2.0, 2.0, 2.0, 20.0])
    got = learn_boot.regression(conn, OTHER, KERNEL)
    assert got["slow"] is True and got["baseline"] == 2.0


def test_the_baseline_is_the_ten_measurements_before_the_last_and_no_older(conn):
    put(conn, MAC, KERNEL, [900.0] + [2.0] * 10 + [10.0])                # the 900 is the twelfth: outside the window
    got = learn_boot.regression(conn, MAC, KERNEL)
    assert got["samples"] == 10 and got["baseline"] == 2.0


def test_the_baseline_is_the_median_not_the_mean(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 20.0, 5.0])
    got = learn_boot.regression(conn, MAC, KERNEL)
    assert got["baseline"] == 2.0 and got["slow"] is True                  # a mean of 8 would have said "not slow"


def test_the_last_measurement_is_not_part_of_its_own_baseline(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 30.0, 9.0])
    assert learn_boot.regression(conn, MAC, KERNEL)["baseline"] == 2.0      # with the 9 in it the median would be 5.5


def test_slow_is_twice_the_baseline_exactly_and_not_less(conn):
    put(conn, MAC, KERNEL, [4.0, 4.0, 4.0, 8.0])
    assert learn_boot.regression(conn, MAC, KERNEL)["slow"] is True
    put(conn, OTHER, KERNEL, [4.0, 4.0, 4.0, 7.9])
    assert learn_boot.regression(conn, OTHER, KERNEL)["slow"] is False


def test_slow_is_also_three_seconds_more_exactly_and_not_less(conn):
    put(conn, MAC, KERNEL, [3.0, 3.0, 3.0, 6.0])
    assert learn_boot.regression(conn, MAC, KERNEL)["slow"] is True
    put(conn, OTHER, KERNEL, [1.0, 1.0, 1.0, 3.5])                         # three times the baseline, two and a half seconds more
    assert learn_boot.regression(conn, OTHER, KERNEL)["slow"] is False


def test_both_conditions_are_needed_twice_the_baseline_alone_and_three_seconds_alone_are_not_slow(conn):
    put(conn, MAC, KERNEL, [10.0, 10.0, 10.0, 14.0])                       # +4 s, but only 1.4 times
    assert learn_boot.regression(conn, MAC, KERNEL)["slow"] is False
    put(conn, OTHER, KERNEL, [0.5, 0.5, 0.5, 1.5])                         # three times, but one second
    assert learn_boot.regression(conn, OTHER, KERNEL)["slow"] is False


def test_the_baseline_is_per_machine_and_per_step(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 2.0, 9.0])
    put(conn, OTHER, KERNEL, [50.0, 50.0, 50.0, 50.0])
    put(conn, MAC, "pre-boot", [60.0, 60.0, 60.0])
    got = learn_boot.regression(conn, MAC, KERNEL)
    assert got["baseline"] == 2.0 and got["samples"] == 3


# --- after_record -----------------------------------------------------------------------------------------------------------------------


def test_a_slow_transition_is_journaled_with_the_machine_the_step_the_times_and_the_number_of_boots(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 2.0, 12.7])
    learn_boot.after_record(conn, MAC, KERNEL, 12.7)
    assert journal(conn) == [{"detail": f"{MAC} {KERNEL} 12.7s baseline=2.0s (3 boots)", "machine": MAC}]


def test_a_transition_that_was_not_slow_leaves_no_line(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 2.0, 2.5])
    learn_boot.after_record(conn, MAC, KERNEL, 2.5)
    assert journal(conn) == []


def test_a_step_that_was_not_measured_is_not_judged_even_if_the_stored_rows_say_slow(conn):
    put(conn, MAC, KERNEL, [2.0, 2.0, 2.0, 12.7])
    learn_boot.after_record(conn, MAC, KERNEL, None)
    assert journal(conn) == []


def test_a_failure_while_judging_is_logged_with_the_machine_and_the_step_and_never_raised(conn, caplog):
    conn.execute("DROP TABLE boot_step_times")
    conn.commit()
    with caplog.at_level(logging.ERROR, logger="imagesrv.learn_boot"):
        assert learn_boot.after_record(conn, MAC, KERNEL, 5.0) is None
    assert "boot regression for" in caplog.text and MAC in caplog.text and KERNEL in caplog.text


# --- version_compare -----------------------------------------------------------------------------------------------------------------------


def test_the_comparison_is_the_two_newest_versions_and_the_oldest_is_left_out(conn):
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")
    put(conn, MAC, KERNEL, [3.0] * 3, "v2")
    put(conn, MAC, KERNEL, [9.0] * 3, "v3")
    got = learn_boot.version_compare(conn)
    assert (got["now"], got["before"]) == ("v3", "v2")
    (step,) = got["steps"]
    assert (step["before_s"], step["now_s"]) == (3.0, 9.0) and step["slow"] is True


def test_the_newest_version_is_the_one_with_the_latest_row_and_not_the_one_named_last(conn):
    put(conn, MAC, KERNEL, [2.0] * 3, "v9")
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")                               # v1 was measured after v9: v1 is the current one
    got = learn_boot.version_compare(conn)
    assert (got["now"], got["before"]) == ("v1", "v9")


def test_rows_with_no_version_are_not_a_version(conn):
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")
    put(conn, MAC, KERNEL, [2.0] * 3, "v2")
    put(conn, MAC, KERNEL, [2.0] * 3, None)
    got = learn_boot.version_compare(conn)
    assert (got["now"], got["before"]) == ("v2", "v1")


def test_one_version_or_none_is_no_comparison(conn):
    assert learn_boot.version_compare(conn) is None
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")
    assert learn_boot.version_compare(conn) is None


def test_a_step_needs_three_measurements_on_both_sides_exactly(conn):
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")
    put(conn, MAC, KERNEL, [2.0] * 3, "v2")                               # three and three: compared
    put(conn, MAC, "pre-boot", [2.0] * 2, "v1")
    put(conn, MAC, "pre-boot", [2.0] * 3, "v2")                           # two on one side: left out
    put(conn, MAC, "agent-net", [2.0] * 3, "v1")                          # nothing on the other side: left out
    assert [s["step"] for s in learn_boot.version_compare(conn)["steps"]] == [KERNEL]


def test_a_side_is_the_median_of_its_fifty_newest_measurements(conn):
    put(conn, MAC, KERNEL, [10.0] * 30 + [2.0] * 25, "v1")                # the newest 50: 25 x 2 and 25 x 10 -> 6.0
    put(conn, MAC, KERNEL, [20.0] * 3, "v2")
    (step,) = learn_boot.version_compare(conn)["steps"]
    assert step["before_s"] == 6.0 and step["now_s"] == 20.0


def test_slow_between_versions_is_twice_exactly_and_three_seconds_exactly(conn):
    put(conn, MAC, KERNEL, [4.0] * 3, "v1")
    put(conn, MAC, KERNEL, [8.0] * 3, "v2")
    put(conn, MAC, "pre-boot", [10.0] * 3, "v1")
    put(conn, MAC, "pre-boot", [14.0] * 3, "v2")                          # +4 s but 1.4 times
    put(conn, MAC, "agent-net", [1.0] * 3, "v1")
    put(conn, MAC, "agent-net", [3.5] * 3, "v2")                          # 3.5 times but 2.5 s
    put(conn, MAC, "agent-start", [3.0] * 3, "v1")
    put(conn, MAC, "agent-start", [6.0] * 3, "v2")                        # exactly twice and exactly 3 s
    slow = {s["step"]: s["slow"] for s in learn_boot.version_compare(conn)["steps"]}
    assert slow == {KERNEL: True, "pre-boot": False, "agent-net": False, "agent-start": True}


# --- health_checks ------------------------------------------------------------------------------------------------------------------


def test_no_measurements_no_rows(conn):
    assert learn_boot.health_checks(conn) == []


def test_measurements_with_nothing_slow_are_one_green_row_with_its_sentence(conn):
    put(conn, MAC, KERNEL, [2.0] * 4)
    assert learn_boot.health_checks(conn) == [{
        "id": "boot_slow", "label": "זמן אתחול", "state": "ok", "detail": "אף שלב אתחול לא התארך פי 2 מהבסיס של המכונה"}]


def test_a_slow_machine_is_an_orange_row_named_by_its_suffix_and_has_no_green_row_beside_it(conn):
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02', 'grp_CLONERS', 'x')", (MAC,))
    put(conn, MAC, KERNEL, [2.0] * 3 + [12.0])
    assert learn_boot.health_checks(conn) == [{
        "id": f"boot_slow:{MAC}", "label": "02", "state": "warn",
        "detail": "האתחול התארך — 'הקרנל נטען' ארך 12.0ש' מול בסיס 2.0ש' (3 אתחולים)"}]


def test_a_slow_machine_nobody_registered_is_named_by_its_mac(conn):
    put(conn, OTHER, KERNEL, [2.0] * 3 + [12.0])
    (row,) = learn_boot.health_checks(conn)
    assert row["label"] == OTHER and row["id"] == f"boot_slow:{OTHER}"


def test_several_slow_steps_of_one_machine_are_one_row_and_an_unnamed_step_is_shown_by_its_own_name(conn):
    put(conn, MAC, KERNEL, [2.0] * 3 + [12.0])
    put(conn, MAC, "no-such-step", [2.0] * 3 + [12.0])
    (row,) = learn_boot.health_checks(conn)
    assert row["detail"].startswith("האתחול התארך — ") and " · " in row["detail"]
    assert "'הקרנל נטען' ארך 12.0ש'" in row["detail"] and "'no-such-step' ארך 12.0ש'" in row["detail"]


def test_two_versions_with_no_step_measured_enough_in_both_is_not_checked_and_says_so(conn):
    put(conn, MAC, KERNEL, [2.0], "v1")
    put(conn, MAC, KERNEL, [2.0], "v2")
    (row,) = [r for r in learn_boot.health_checks(conn) if r["id"] == "boot_version"]
    assert row == {"id": "boot_version", "label": "זמן אתחול לפני/אחרי v2", "state": "off",
                   "detail": "לא נבדק — אין שלב עם 3 מדידות בשתי הגרסאות"}


def test_a_step_that_got_slower_with_the_update_is_an_orange_row_with_both_times_and_the_old_version(conn):
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")
    put(conn, MAC, KERNEL, [12.0] * 3, "v2")
    (row,) = [r for r in learn_boot.health_checks(conn) if r["id"] == "boot_version"]
    assert row["state"] == "warn" and row["detail"] == "'הקרנל נטען' 2.0ש' → 12.0ש' (מול v1)"


def test_an_update_that_slowed_nothing_is_green_and_counts_the_steps_it_compared(conn):
    for step in (KERNEL, "pre-boot"):
        put(conn, MAC, step, [2.0] * 3, "v1")
        put(conn, MAC, step, [2.1] * 3, "v2")
    (row,) = [r for r in learn_boot.health_checks(conn) if r["id"] == "boot_version"]
    assert row["state"] == "ok" and row["detail"] == "2 שלבים — אף אחד לא התארך מול v1"


def test_a_version_with_an_empty_name_is_shown_as_a_question_mark(conn):
    put(conn, MAC, KERNEL, [2.0] * 3, "v1")
    put(conn, MAC, KERNEL, [2.0] * 3, "")
    (row,) = [r for r in learn_boot.health_checks(conn) if r["id"] == "boot_version"]
    assert row["label"] == "זמן אתחול לפני/אחרי ?"


def test_a_failure_to_read_is_one_unchecked_row_and_not_an_empty_list(conn):
    conn.execute("DROP TABLE boot_step_times")
    conn.commit()
    assert learn_boot.health_checks(conn) == [{"id": "boot_slow", "label": "זמן אתחול", "state": "off",
                                               "detail": "לא נבדק — הקריאה נכשלה"}]


def test_every_step_the_operator_can_see_has_a_hebrew_label():
    assert set(learn_boot.STEP_LABELS) == set(STEPS) | set(LOCAL_STEPS)
    assert learn_boot.STEP_LABELS["agent-net"] == "הרשת עלתה ב-initramfs"
    assert learn_boot.STEP_LABELS["local-no-disk"] == "GRUB אינו רואה דיסק כלל"
    assert learn_boot.STEP_LABELS[KERNEL] == "הקרנל נטען"
