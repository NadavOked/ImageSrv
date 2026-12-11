"""#5175 (a child of #2215, wave 2): behavioural tests for `server/rounds/durableseq.py` -- the running number the server
answers to a delta `durable` report. Every assertion reads a returned value; the existing end-to-end test
(`test_chunk_delta_2533.py`) covers the same module through the app."""

from __future__ import annotations

import pytest

from server.rounds.durableseq import DurableSeq


@pytest.mark.parametrize("claimed", ["0", None, True, False, 0.0, 1.5, [0], {"x": 0}])
def test_a_report_whose_number_is_not_an_int_is_not_numbered(claimed):
    seq = DurableSeq()
    assert seq.admit("ses_1", "m", "pass", {"durable_seq": claimed}) is None


def test_a_report_with_no_number_or_with_a_session_that_is_not_text_is_not_numbered():
    seq = DurableSeq()
    assert seq.admit("ses_1", "m", "pass", {}) is None
    for session in (None, 5, b"ses_1"):
        assert seq.admit(session, "m", "pass", {"durable_seq": 0}) is None


def test_a_new_stream_starts_at_zero_so_zero_continues_it_and_anything_else_is_a_gap():
    seq = DurableSeq()
    assert seq.admit("ses_1", "m", "pass", {"durable_seq": 0}) is True
    for claimed in (1, 2, -1, 99):
        assert seq.admit("ses_1", "m", "pass", {"durable_seq": claimed}) is False


def test_an_answer_to_a_report_that_was_not_numbered_carries_nothing():
    seq = DurableSeq()
    assert seq.answer("ses_1", "m", "pass", None) == {}
    assert seq.answer(None, "m", "pass", True) == {}
    assert seq.answer(7, "m", "pass", False) == {}
    assert seq.admit("ses_1", "m", "pass", {"durable_seq": 0}) is True       # and none of that moved the number


def test_a_delta_that_continues_is_answered_with_the_next_number_each_time():
    seq = DurableSeq()
    assert seq.answer("ses_1", "m", "pass", True) == {"durable_seq": 1}
    assert seq.answer("ses_1", "m", "pass", True) == {"durable_seq": 2}
    assert seq.admit("ses_1", "m", "pass", {"durable_seq": 2}) is True
    assert seq.admit("ses_1", "m", "pass", {"durable_seq": 1}) is False


def test_a_gap_is_answered_with_the_number_the_server_holds_and_asks_for_everything_without_moving_it():
    seq = DurableSeq()
    assert seq.answer("ses_1", "m", "pass", False) == {"durable_seq": 0, "durable_full": True}
    seq.answer("ses_1", "m", "pass", True)
    seq.answer("ses_1", "m", "pass", True)
    assert seq.answer("ses_1", "m", "pass", False) == {"durable_seq": 2, "durable_full": True}
    assert seq.answer("ses_1", "m", "pass", False) == {"durable_seq": 2, "durable_full": True}
    assert seq.admit("ses_1", "m", "pass", {"durable_seq": 2}) is True


def test_each_session_machine_and_channel_has_its_own_number():
    seq = DurableSeq()
    seq.answer("ses_1", "m1", "pass", True)
    assert seq.admit("ses_1", "m1", "pass", {"durable_seq": 1}) is True
    assert seq.admit("ses_1", "m1", "progress", {"durable_seq": 0}) is True
    assert seq.admit("ses_1", "m2", "pass", {"durable_seq": 0}) is True
    assert seq.admit("ses_2", "m1", "pass", {"durable_seq": 0}) is True
    assert seq.answer("ses_1", "m2", "pass", False) == {"durable_seq": 0, "durable_full": True}


def test_a_restarted_server_knows_nothing_and_asks_for_everything():
    seq = DurableSeq()
    seq.answer("ses_1", "m", "pass", True)
    fresh = DurableSeq()
    assert fresh.admit("ses_1", "m", "pass", {"durable_seq": 1}) is False
    assert fresh.answer("ses_1", "m", "pass", False) == {"durable_seq": 0, "durable_full": True}
