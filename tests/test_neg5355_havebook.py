"""#5355 -- בקרה שלילית ל-`server/brain/havebook.py` (#3497/#3568): מה כל מגירה אומרת שיש לה, ומה היא חייבת לדיסק. טהור, בלי DB: ה-`have` נבדק
בחוזה שלו (חלקים, טווחים סגורים וממוינים, כמות), כל סירוב נאמר בשם ובמחרוזת המדויקת, מה שנאמר קודם נשמר כשהחדש פגום, הגיל נמדד מהשעון שנמסר,
וגבולות הזיכרון (MAX_ROWS) מוציאים את הוותיק ביותר. כל המספרים והמחרוזות הצפויים כתובים כאן ולא נקראים מהמודול.
"""

from __future__ import annotations

import logging

import pytest

from server.brain import havebook as H

SID, MAC, DEV = "round-1", "aa:bb:cc:dd:ee:01", "sda"


def report(*targets):
    return {"targets": list(targets)}


def have(*parts):
    return [{"part": p, "ranges": r} for p, r in parts]


def target(dev=DEV, **kw):
    return {"dev": dev, **kw}


def test_the_limits_are_the_documented_numbers():
    assert H.MAX_RANGES == 128
    assert H.MAX_ROWS == 4096
    assert H._CHUNK_LIMIT == 4294967296
    assert H.BACKLOG_LIMIT == 1099511627776


def test_an_integer_is_not_a_boolean():
    assert H._int(0) and H._int(-3) and H._int(10**12)
    assert not H._int(True) and not H._int(False) and not H._int(1.0) and not H._int("1") and not H._int(None)


# --- parse ---------------------------------------------------------------------------------------------------------------------------


def test_a_valid_have_becomes_a_dict_of_tuples_of_closed_ranges():
    got = H.parse(have((3, [[0, 8811], [8815, 9000]]), (0, [[5, 5]])))
    assert got == {3: ((0, 8811), (8815, 9000)), 0: ((5, 5),)}
    assert isinstance(got[3], tuple) and all(isinstance(r, tuple) for r in got[3])
    assert H.parse([]) == {}


@pytest.mark.parametrize("bad", [None, {}, "x", 5, ({"part": 0, "ranges": [[0, 1]]},)])
def test_a_have_that_is_not_a_list_is_refused_whole(bad):
    with pytest.raises(H.HaveProblem) as err:
        H.parse(bad)
    assert str(err.value) == "have is not a list"


@pytest.mark.parametrize("entry", ["x", None, 3, [], {"ranges": [[0, 1]]}, {"part": "1", "ranges": [[0, 1]]}, {"part": True, "ranges": [[0, 1]]},
                                   {"part": 1.0, "ranges": [[0, 1]]}, {"part": -1, "ranges": [[0, 1]]}])
def test_an_entry_without_a_proper_partition_number_is_refused(entry):
    with pytest.raises(H.HaveProblem) as err:
        H.parse([entry])
    assert str(err.value) == "a have entry has no partition number"


def test_partition_zero_is_a_partition_and_the_same_one_twice_is_refused_by_number():
    assert H.parse(have((0, [[1, 2]]))) == {0: ((1, 2),)}
    with pytest.raises(H.HaveProblem) as err:
        H.parse(have((7, [[0, 1]]), (7, [[5, 6]])))
    assert str(err.value) == "partition 7 appears twice"


@pytest.mark.parametrize("raw", [None, "x", {}, [], 5, (), ((0, 1),)])
def test_ranges_must_be_a_non_empty_list(raw):
    with pytest.raises(H.HaveProblem) as err:
        H.parse([{"part": 4, "ranges": raw}])
    assert str(err.value) == "partition 4: ranges is not a list of 1..128"


def test_a_partition_may_carry_exactly_the_maximum_number_of_ranges_and_not_one_more():
    ok = [[2 * i, 2 * i] for i in range(128)]
    assert len(H.parse(have((1, ok)))[1]) == 128
    with pytest.raises(H.HaveProblem) as err:
        H.parse(have((1, [[2 * i, 2 * i] for i in range(129)])))
    assert str(err.value) == "partition 1: ranges is not a list of 1..128"


@pytest.mark.parametrize("pair", [[1], [1, 2, 3], (1, 2), "ab", None, 5, {"a": 1}, [1.0, 2], ["1", 2], [True, 2], [1, False], [None, 2]])
def test_a_range_must_be_a_list_of_two_integers(pair):
    with pytest.raises(H.HaveProblem) as err:
        H.parse(have((2, [pair])))
    assert str(err.value) == "partition 2: a range is not [first, last]"


@pytest.mark.parametrize("lo,hi", [(-1, 5), (5, 4), (0, 4294967296), (4294967296, 4294967297), (-5, -1)])
def test_a_range_outside_zero_to_the_chunk_limit_or_backwards_is_refused_with_its_numbers(lo, hi):
    with pytest.raises(H.HaveProblem) as err:
        H.parse(have((2, [[lo, hi]])))
    assert str(err.value) == f"partition 2: the range [{lo}, {hi}] is outside 0..4294967295"


def test_the_edges_of_a_range_are_inclusive_at_both_ends():
    assert H.parse(have((0, [[0, 0]]))) == {0: ((0, 0),)}
    assert H.parse(have((0, [[4294967295, 4294967295]]))) == {0: ((4294967295, 4294967295),)}
    assert H.parse(have((0, [[0, 4294967295]]))) == {0: ((0, 4294967295),)}


def test_ranges_must_be_sorted_and_may_not_touch_or_overlap():
    assert H.parse(have((5, [[0, 4], [5, 9]]))) == {5: ((0, 4), (5, 9))}, "adjacent but not overlapping is fine"
    for second in ([4, 9], [3, 9], [0, 9]):
        with pytest.raises(H.HaveProblem) as err:
            H.parse(have((5, [[0, 4], second])))
        assert str(err.value) == f"partition 5: the range [{second[0]}, {second[1]}] is not after the one before it"
    with pytest.raises(H.HaveProblem):
        H.parse(have((5, [[10, 12], [0, 3]])))


def test_the_order_check_is_against_the_last_range_only_and_per_partition():
    assert H.parse(have((0, [[10, 12]]), (1, [[0, 3]]))) == {0: ((10, 12),), 1: ((0, 3),)}
    with pytest.raises(H.HaveProblem):
        H.parse(have((0, [[0, 3], [10, 12], [11, 20]])))


# --- note ----------------------------------------------------------------------------------------------------------------------------


def test_a_report_is_kept_per_round_machine_drawer_and_partition_with_the_time_it_came():
    book = H.HaveBook()
    assert book.note(SID, MAC, report(target(have=have((0, [[0, 9]]), (1, [[5, 6]])))), now=100.0) == []
    assert book.get(SID, MAC, DEV, 0, now=103.5) == (((0, 9),), 3.5)
    assert book.get(SID, MAC, DEV, 1, now=100.0) == (((5, 6),), 0.0)
    assert book.get(SID, MAC, DEV, 2, now=100.0) is None
    assert book.get(SID, MAC, "sdb", 0, now=100.0) is None
    assert book.get(SID, "aa:bb:cc:dd:ee:02", DEV, 0, now=100.0) is None
    assert book.get("round-2", MAC, DEV, 0, now=100.0) is None


def test_the_have_is_cumulative_so_a_new_report_replaces_the_partition_and_leaves_the_others():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have((0, [[0, 9]]), (1, [[0, 1]])))), now=1.0)
    book.note(SID, MAC, report(target(have=have((0, [[0, 19]])))), now=5.0)
    assert book.get(SID, MAC, DEV, 0, now=5.0) == (((0, 19),), 0.0)
    assert book.get(SID, MAC, DEV, 1, now=5.0) == (((0, 1),), 4.0)


def test_two_targets_of_one_report_are_both_kept():
    book = H.HaveBook()
    book.note(SID, MAC, report(target("sda", have=have((0, [[0, 1]]))), target("sdb", have=have((0, [[7, 8]])))), now=2.0)
    assert book.get(SID, MAC, "sda", 0, now=2.0)[0] == ((0, 1),)
    assert book.get(SID, MAC, "sdb", 0, now=2.0)[0] == ((7, 8),)


def test_a_malformed_have_is_refused_whole_by_name_and_the_earlier_one_stays(caplog):
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have((0, [[0, 9]])))), now=1.0)
    with caplog.at_level(logging.WARNING, logger="imagesrv.brain.havebook"):
        problems = book.note(SID, MAC, report(target(have=have((0, [[0, 19]]), (1, [[3, 1]])))), now=9.0)
    assert problems == ["sda: partition 1: the range [3, 1] is outside 0..4294967295"]
    assert book.get(SID, MAC, DEV, 0, now=9.0) == (((0, 9),), 8.0), "not even the good partition of the bad report was taken"
    assert book.get(SID, MAC, DEV, 1, now=9.0) is None
    assert [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING] == [
        "have refused (aa:bb:cc:dd:ee:01): sda: partition 1: the range [3, 1] is outside 0..4294967295"]


def test_a_bad_target_does_not_stop_the_next_one_in_the_same_report():
    book = H.HaveBook()
    problems = book.note(SID, MAC, report(target("sda", have="nope"), target("sdb", have=have((0, [[1, 2]])))), now=1.0)
    assert problems == ["sda: have is not a list"]
    assert book.get(SID, MAC, "sdb", 0, now=1.0) is not None


def test_a_have_with_no_dev_is_refused_and_a_target_without_have_says_nothing():
    book = H.HaveBook()
    for dev in (None, "", 5):
        assert book.note(SID, MAC, report({"dev": dev, "have": have((0, [[0, 1]]))}), now=1.0) == [f"{dev}: a target with a have has no dev"]
    assert book.note(SID, MAC, report({"have": have((0, [[0, 1]]))}), now=1.0) == ["None: a target with a have has no dev"]
    assert book.note(SID, MAC, report({"dev": "sda"}), now=1.0) == []
    assert book.get(SID, MAC, "sda", 0, now=1.0) is None, "no have = no information, not an empty drawer"
    assert book._rows == {}


def test_a_report_that_cannot_be_attributed_is_ignored_without_a_word():
    book = H.HaveBook()
    ok = report(target(have=have((0, [[0, 1]])), backlog_bytes=5))
    for sid, mac in ((None, MAC), ("", MAC), (5, MAC), (SID, None), (SID, ""), (SID, 7), (None, None)):
        assert book.note(sid, mac, ok, now=1.0) == []
    assert book._rows == {} and book._backlog == {}


def test_targets_that_are_not_a_list_or_not_dicts_are_skipped():
    book = H.HaveBook()
    for body in ({}, {"targets": None}, {"targets": "x"}, {"targets": {"dev": "sda"}}, {"targets": [None, 3, "x", []]}):
        assert book.note(SID, MAC, body, now=1.0) == []
    assert book._rows == {} and book._backlog == {}
    assert book.note(SID, MAC, {"targets": [3, target(have=have((0, [[1, 2]])))]}, now=1.0) == []
    assert book.get(SID, MAC, DEV, 0, now=1.0) is not None


def test_note_never_raises_and_logs_what_it_could_not_keep(caplog):
    book = H.HaveBook()
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain.havebook"):
        assert book.note(SID, MAC, None, now=1.0) == []
    assert any(r.getMessage() == f"have of {MAC} was not kept" for r in caplog.records)


def test_without_a_given_time_the_monotonic_clock_is_used(monkeypatch):
    monkeypatch.setattr(H.time, "monotonic", lambda: 500.0)
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have((0, [[0, 1]])), backlog_bytes=3)))
    assert book.get(SID, MAC, DEV, 0, now=510.0) == (((0, 1),), 10.0)
    assert book.get(SID, MAC, DEV, 0) == (((0, 1),), 0.0)
    assert book.backlog_aged(SID, MAC, DEV) == (3, 0.0)
    monkeypatch.setattr(H.time, "monotonic", lambda: 507.5)
    assert book.backlog_aged(SID, MAC, DEV) == (3, 7.5)


# --- age -----------------------------------------------------------------------------------------------------------------------------


def test_an_old_row_is_nothing_said_and_exactly_the_maximum_age_is_still_fresh():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have((0, [[0, 1]])))), now=100.0)
    assert book.get(SID, MAC, DEV, 0, now=110.0, max_age_s=10.0) == (((0, 1),), 10.0)
    assert book.get(SID, MAC, DEV, 0, now=110.1, max_age_s=10.0) is None
    assert book.get(SID, MAC, DEV, 0, now=1000.0) == (((0, 1),), 900.0), "no limit given: any age"
    assert book.get(SID, MAC, DEV, 0, now=100.0, max_age_s=0.0) == (((0, 1),), 0.0)
    assert book.get(SID, MAC, DEV, 0, now=100.5, max_age_s=0.0) is None


# --- backlog -------------------------------------------------------------------------------------------------------------------------


def test_the_backlog_is_kept_with_its_age_and_zero_is_a_number_that_was_said():
    book = H.HaveBook()
    assert book.note(SID, MAC, report(target(backlog_bytes=0)), now=10.0) == []
    assert book.backlog_aged(SID, MAC, DEV, now=14.0) == (0, 4.0)
    assert book.backlog(SID, MAC, DEV, now=14.0) == 0
    assert book.backlog(SID, MAC, "sdb", now=14.0) is None, "a drawer that did not say is not an idle drawer"
    assert book.backlog_aged(SID, MAC, "sdb", now=14.0) is None
    assert book.backlog("round-2", MAC, DEV, now=14.0) is None
    assert book.backlog(SID, "other", DEV, now=14.0) is None


def test_a_newer_backlog_replaces_the_older_one():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(backlog_bytes=100)), now=1.0)
    book.note(SID, MAC, report(target(backlog_bytes=40)), now=6.0)
    assert book.backlog_aged(SID, MAC, DEV, now=6.0) == (40, 0.0)


def test_a_report_with_a_have_but_no_backlog_leaves_the_backlog_alone_and_the_other_way_round():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(backlog_bytes=9)), now=1.0)
    book.note(SID, MAC, report(target(have=have((0, [[0, 1]])))), now=2.0)
    assert book.backlog(SID, MAC, DEV, now=2.0) == 9
    book.note(SID, MAC, report(target(backlog_bytes=5)), now=3.0)
    assert book.get(SID, MAC, DEV, 0, now=3.0) == (((0, 1),), 1.0)


def test_one_target_may_carry_a_have_and_a_backlog_and_a_bad_backlog_does_not_block_the_have():
    book = H.HaveBook()
    problems = book.note(SID, MAC, report(target(backlog_bytes="x", have=have((0, [[0, 1]])))), now=1.0)
    assert problems == ["sda: backlog_bytes is not an integer in 0..1099511627776"]
    assert book.get(SID, MAC, DEV, 0, now=1.0) is not None
    assert book.backlog(SID, MAC, DEV, now=1.0) is None


@pytest.mark.parametrize("value", [-1, 1099511627777, 1.5, 3.0, "7", None, True, False, [1], 10**30])
def test_a_backlog_that_is_not_an_integer_in_range_is_refused_by_name_and_the_earlier_number_is_kept(value):
    book = H.HaveBook()
    book.note(SID, MAC, report(target(backlog_bytes=11)), now=1.0)
    assert book.note(SID, MAC, report(target(backlog_bytes=value)), now=2.0) == ["sda: backlog_bytes is not an integer in 0..1099511627776"]
    assert book.backlog_aged(SID, MAC, DEV, now=2.0) == (11, 1.0)


def test_the_backlog_limit_itself_is_accepted():
    book = H.HaveBook()
    assert book.note(SID, MAC, report(target(backlog_bytes=1099511627776)), now=1.0) == []
    assert book.backlog(SID, MAC, DEV, now=1.0) == 1099511627776


@pytest.mark.parametrize("dev", [None, "", 5])
def test_a_backlog_without_a_dev_is_refused_and_not_kept(dev):
    book = H.HaveBook()
    assert book.note(SID, MAC, report({"dev": dev, "backlog_bytes": 5}), now=1.0) == ["a target with a backlog_bytes has no dev"]
    assert book._backlog == {}
    assert book.note(SID, MAC, report({"backlog_bytes": 5}), now=1.0) == ["a target with a backlog_bytes has no dev"]


def test_the_backlog_age_limit_works_like_the_have_one_and_backlog_reads_the_same_row():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(backlog_bytes=8)), now=100.0)
    assert book.backlog_aged(SID, MAC, DEV, now=130.0, max_age_s=30.0) == (8, 30.0)
    assert book.backlog_aged(SID, MAC, DEV, now=130.1, max_age_s=30.0) is None
    assert book.backlog(SID, MAC, DEV, now=130.0, max_age_s=30.0) == 8
    assert book.backlog(SID, MAC, DEV, now=130.1, max_age_s=30.0) is None
    assert book.backlog(SID, MAC, DEV, now=999.0) == 8


# --- memory bounds ----------------------------------------------------------------------------------------------------------------------


def test_the_oldest_rows_go_past_the_bound_and_exactly_the_bound_is_kept():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have(*[(p, [[0, 0]]) for p in range(4096)]))), now=1.0)
    assert len(book._rows) == 4096 and book.get(SID, MAC, DEV, 0, now=1.0) is not None
    book.note(SID, MAC, report(target(have=have((4096, [[0, 0]])))), now=2.0)
    assert len(book._rows) == 4096
    assert book.get(SID, MAC, DEV, 0, now=2.0) is None, "the oldest went"
    assert book.get(SID, MAC, DEV, 1, now=2.0) is not None
    assert book.get(SID, MAC, DEV, 4096, now=2.0) is not None


def test_a_row_that_is_noted_again_is_the_newest_and_so_survives_the_trim():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have(*[(p, [[0, 0]]) for p in range(4096)]))), now=1.0)
    book.note(SID, MAC, report(target(have=have((0, [[1, 1]])))), now=2.0)
    book.note(SID, MAC, report(target(have=have((4096, [[0, 0]])))), now=3.0)
    assert book.get(SID, MAC, DEV, 0, now=3.0) == (((1, 1),), 1.0)
    assert book.get(SID, MAC, DEV, 1, now=3.0) is None


def test_a_big_report_is_trimmed_in_one_go():
    book = H.HaveBook()
    book.note(SID, MAC, report(target(have=have(*[(p, [[0, 0]]) for p in range(4100)]))), now=1.0)
    assert len(book._rows) == 4096
    assert [p for p in (0, 3, 4, 4099) if book.get(SID, MAC, DEV, p, now=1.0) is not None] == [4, 4099]


def test_the_backlog_rows_are_bounded_the_same_way():
    book = H.HaveBook()
    book.note(SID, MAC, report(*[target(f"d{i}", backlog_bytes=i) for i in range(4096)]), now=1.0)
    assert len(book._backlog) == 4096 and book.backlog(SID, MAC, "d0", now=1.0) == 0
    book.note(SID, MAC, report(target("d0", backlog_bytes=77)), now=2.0)
    book.note(SID, MAC, report(target("new", backlog_bytes=1)), now=3.0)
    assert len(book._backlog) == 4096
    assert book.backlog(SID, MAC, "d0", now=3.0) == 77, "noted again = newest"
    assert book.backlog(SID, MAC, "d1", now=3.0) is None, "the oldest went"
    assert book.backlog(SID, MAC, "new", now=3.0) == 1
    book.note(SID, MAC, report(*[target(f"x{i}", backlog_bytes=i) for i in range(10)]), now=4.0)
    assert len(book._backlog) == 4096 and book.backlog(SID, MAC, "x9", now=4.0) == 9


# --- drop_round ----------------------------------------------------------------------------------------------------------------------------


def test_a_finished_round_is_forgotten_with_its_backlog_and_the_others_stay():
    book = H.HaveBook()
    book.note("r1", MAC, report(target("sda", have=have((0, [[0, 1]]), (1, [[0, 1]])), backlog_bytes=3), target("sdb", have=have((0, [[2, 3]])))), now=1.0)
    book.note("r2", MAC, report(target("sda", have=have((0, [[9, 9]])), backlog_bytes=4)), now=1.0)
    assert book.drop_round("r1") == 3, "it returns how many have rows went, not the backlog rows"
    assert book.get("r1", MAC, "sda", 0, now=1.0) is None and book.get("r1", MAC, "sdb", 0, now=1.0) is None
    assert book.backlog("r1", MAC, "sda", now=1.0) is None
    assert book.get("r2", MAC, "sda", 0, now=1.0) is not None and book.backlog("r2", MAC, "sda", now=1.0) == 4
    assert book.drop_round("r1") == 0
    assert book.drop_round("nope") == 0


def test_dropping_a_round_with_only_a_backlog_clears_it_and_counts_zero():
    book = H.HaveBook()
    book.note("r1", MAC, report(target(backlog_bytes=3)), now=1.0)
    assert book.drop_round("r1") == 0
    assert book.backlog("r1", MAC, DEV, now=1.0) is None
