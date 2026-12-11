"""#5175 (a child of #2215, wave 2): behavioural tests for `server/rounds/repair.py`, the repair-pass decision of the chunk engine.

The plan is a pure function of what each machine's disks have durable: every assertion feeds it ranges and reads the plan
back (what is multicast again, who listens, who fetches over HTTP, which disk failed and why, which one was slow).
"""

from __future__ import annotations

import pytest

from server.brain import repairrule
from server.rounds import chunkledger, repair

CHUNKS = 10


def _plan(durable, **kw):
    kw.setdefault("repairs_done", 0)
    return repair.plan(CHUNKS, durable, **kw)


# ---------------------------------------------------------------- the range helpers

def test_parse_ranges_returns_tuples_for_a_well_formed_report():
    assert repair.parse_ranges([[0, 3], [7, 9]], CHUNKS) == [(0, 3), (7, 9)]
    assert repair.parse_ranges([], CHUNKS) == []


@pytest.mark.parametrize("raw", ["0-3", None, [[0, 3], [4, 5]], [[0, 5], [3, 7]], [[7, 9], [0, 3]], [[0, 10]], [[-1, 2]],
                                 [[3, 2]], [[0]], [[0, 1, 2]], [["a", "b"]], [[True, 3]], [(0, 3)] * 6])
def test_parse_ranges_rejects_a_report_the_contract_refuses_whole_and_does_not_repair_it(raw):
    assert repair.parse_ranges(raw, CHUNKS) is None


def test_parse_ranges_uses_the_ledgers_own_checker():
    assert repair.union is chunkledger.union
    with pytest.raises(chunkledger.LedgerProblem):
        chunkledger.well_formed([[0, 3], [4, 5]], CHUNKS)


def test_missing_is_what_the_ledger_does_not_hold():
    assert repair.missing(CHUNKS, []) == [(0, 9)]
    assert repair.missing(CHUNKS, [(0, 9)]) == []
    assert repair.missing(CHUNKS, [(0, 3)]) == [(4, 9)]
    assert repair.missing(CHUNKS, [(2, 4), (7, 7)]) == [(0, 1), (5, 6), (8, 9)]


def test_missing_normalises_a_ledger_that_is_unsorted_overlapping_or_adjacent():
    assert repair.missing(CHUNKS, [(5, 6), (0, 3)]) == [(4, 4), (7, 9)]
    assert repair.missing(CHUNKS, [(0, 3), (4, 5)]) == [(6, 9)]
    assert repair.missing(CHUNKS, [(0, 5), (3, 7)]) == [(8, 9)]


def test_count_and_text_of_ranges():
    assert repair.count([]) == 0
    assert repair.count([(0, 3), (7, 7)]) == 5
    assert repair.as_text([]) == ""
    assert repair.as_text([(0, 3), (7, 7)]) == "0-3,7-7"


def test_slow_reason_is_the_brains_call_with_the_numbers_in_it():
    assert repair.slow_reason(5, None, 200.0, 100) is None                 # the agent did not say what it skipped
    assert repair.slow_reason(5, 5, 200.0, 100) is None                    # 200 * 5/10 = 100: not below the floor
    reason = repair.slow_reason(5, 6, 200.0, 100)
    assert "פיגר" in reason and "91MB/s" in reason and "(100MB/s)" in reason


# ---------------------------------------------------------------- plan: who gets what

def test_nothing_missing_is_done():
    got = _plan({"m1": {"S1": [(0, 9)]}, "m2": {"S1": [(0, 9)], "S2": [(0, 9)]}})
    assert (got.multicast, got.receive, got.fetch, got.failed, got.lost_in_net, got.slow) == ([], set(), {}, {}, {}, {})
    assert got.done is True
    assert repair.plan(CHUNKS, {}, repairs_done=0).done is True


def test_a_gap_on_one_machine_is_fetched_over_http_by_that_machine():
    got = _plan({"m1": {"S1": [(0, 3)]}, "m2": {"S1": [(0, 9)]}})
    assert got.fetch == {"m1": [(4, 9)]}
    assert got.multicast == [] and got.receive == set()
    assert got.done is False


def test_a_gap_on_two_machines_is_multicast_once_and_both_listen():
    got = _plan({"m1": {"S1": [(0, 3)]}, "m2": {"S1": [(0, 3)]}, "m3": {"S1": [(0, 9)]}})
    assert got.multicast == [(4, 9)]
    assert got.receive == {"m1", "m2"}
    assert got.fetch == {}
    assert got.done is False


def test_a_partial_overlap_splits_into_the_shared_part_and_what_each_lacks_alone():
    """m1 lacks 2-5 and m2 lacks 4-8: 4-5 is multicast; the rest of each waits for the next round (one action per machine).
    m3 lacks 0-1 alone and nobody else is listening, so it fetches."""
    got = _plan({"m1": {"S1": [(0, 1), (6, 9)]}, "m2": {"S1": [(0, 3), (9, 9)]}, "m3": {"S1": [(2, 9)]}})
    assert got.multicast == [(4, 5)]
    assert got.receive == {"m1", "m2"}
    assert got.fetch == {"m3": [(0, 1)]}


def test_a_gap_that_starts_one_chunk_before_the_other_machines_is_split_at_that_point():
    got = _plan({"m1": {"S1": [(0, 3), (6, 9)]}, "m2": {"S1": [(0, 2), (6, 9)]}})      # m1 lacks 4-5, m2 lacks 3-5
    assert got.multicast == [(4, 5)]
    assert got.receive == {"m1", "m2"}
    assert got.fetch == {}


def test_a_machines_gap_is_the_union_of_what_its_disks_lack():
    got = _plan({"m1": {"S1": [(0, 9)], "S2": [(2, 9)], "S3": [(0, 5), (8, 9)]}})
    assert got.fetch == {"m1": [(0, 1), (6, 7)]}


def test_after_the_multicast_round_everything_is_fetched_over_http():
    durable = {"m1": {"S1": [(0, 3)]}, "m2": {"S1": [(0, 3)]}}
    first = _plan(durable)
    assert first.multicast == [(4, 9)] and first.fetch == {}
    later = _plan(durable, repairs_done=repairrule.MULTICAST_ROUNDS)
    assert later.multicast == [] and later.receive == set()
    assert later.fetch == {"m1": [(4, 9)], "m2": [(4, 9)]}


def test_threshold_one_is_a_direct_send_and_multicasts_a_single_machines_gap():
    got = _plan({"m1": {"S1": [(0, 3)]}, "m2": {"S1": [(0, 9)]}}, threshold=1)
    assert got.multicast == [(4, 9)] and got.receive == {"m1"} and got.fetch == {}
    again = _plan({"m1": {"S1": [(0, 3)]}}, threshold=1, repairs_done=repairrule.MULTICAST_ROUNDS)
    assert again.multicast == [(4, 9)]                                  # a direct send has nothing to download from


def test_a_higher_threshold_sends_a_gap_by_multicast_only_when_that_many_machines_lack_it():
    durable = {"m1": {"S1": [(0, 3)]}, "m2": {"S1": [(0, 3)]}, "m3": {"S1": [(0, 3)]}}
    two = _plan({k: v for k, v in list(durable.items())[:2]}, threshold=3)
    assert two.multicast == [] and two.fetch == {"m1": [(4, 9)], "m2": [(4, 9)]}
    three = _plan(durable, threshold=3)
    assert three.multicast == [(4, 9)] and three.receive == {"m1", "m2", "m3"}


# ---------------------------------------------------------------- plan: the ceilings and the evidence

def test_a_disk_still_missing_after_the_last_round_fails_by_name_and_is_not_asked_again():
    durable = {"m1": {"S1": [(0, 3)], "S2": [(0, 9)]}, "m2": {"S1": [(0, 9)]}}
    last = _plan(durable, repairs_done=repairrule.MAX_ROUNDS - 1)
    assert last.failed == {} and last.fetch == {"m1": [(4, 9)]}
    over = _plan(durable, repairs_done=repairrule.MAX_ROUNDS)
    assert over.failed == {("m1", "S1"): repairrule.exhausted_text(6)}
    assert over.fetch == {} and over.multicast == []
    assert over.done is True                                            # nothing left to do: the disk is failed, not skipped


def test_a_disk_that_the_hdd_policy_refuses_fails_with_its_reason_and_is_not_filled():
    class Floor:
        def for_disk(self, mac, serial):
            return ("HDD לא יתאים", None) if (mac, serial) == ("m1", "S1") else (None, None)

    got = _plan({"m1": {"S1": [(0, 3)], "S2": [(0, 5)]}}, floor_mbps=Floor())
    assert got.failed == {("m1", "S1"): "HDD לא יתאים"}
    assert got.fetch == {"m1": [(6, 9)]}                                # only S2's gap


def test_the_per_disk_floor_is_the_one_that_decides_slow():
    class Floor:
        def for_disk(self, mac, serial):
            return (None, 100)

    got = _plan({"m1": {"S1": [(0, 4)]}}, floor_mbps=Floor(), asked_mbps=200.0, skipped={"m1": {"S1": 6}})
    assert list(got.slow) == [("m1", "S1")] and "(100MB/s)" in got.slow[("m1", "S1")]
    assert got.failed == {} and got.fetch == {"m1": [(5, 9)]}


def test_a_slow_disk_is_noted_but_not_failed_and_is_still_filled():
    got = _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 6}}, asked_mbps=200.0, floor_mbps=100)
    assert list(got.slow) == [("m1", "S1")]
    assert got.failed == {}
    assert got.fetch == {"m1": [(5, 9)]}


def test_slowness_is_judged_only_in_the_first_pass_and_only_for_a_disk_that_reported():
    kw = dict(skipped={"m1": {"S1": 6}}, asked_mbps=200.0, floor_mbps=100)
    assert _plan({"m1": {"S1": [(0, 4)]}}, repairs_done=1, **kw).slow == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S9": 6}}, asked_mbps=200.0, floor_mbps=100).slow == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped=None, asked_mbps=200.0, floor_mbps=100).slow == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 6}}, asked_mbps=None, floor_mbps=100).slow == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 6}}, asked_mbps=200.0, floor_mbps=None).slow == {}


def test_what_the_disk_does_not_explain_is_counted_as_lost_in_the_network():
    got = _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 2}})
    assert got.lost_in_net == {"m1": 3}                                 # 5 missing, 2 skipped by the disk
    assert got.fetch == {"m1": [(5, 9)]}


def test_a_gap_the_disk_explains_entirely_is_not_lost_in_the_network():
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 5}}).lost_in_net == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 9}}).lost_in_net == {}


def test_lost_in_the_network_is_claimed_only_with_a_report_from_that_disk_in_the_first_pass():
    assert _plan({"m1": {"S1": [(0, 4)]}}).lost_in_net == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S2": 1}}).lost_in_net == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 1}}, repairs_done=1).lost_in_net == {}
    assert _plan({"m1": {"S1": [(0, 4)]}}, skipped={"m1": {"S1": 0}}).lost_in_net == {"m1": 5}      # reported zero: all of it


def test_lost_in_the_network_keeps_the_worst_disk_of_the_machine():
    got = _plan({"m1": {"S1": [(0, 4)], "S2": [(0, 1)]}}, skipped={"m1": {"S1": 4, "S2": 3}})
    assert got.lost_in_net == {"m1": 5}                                 # S1: 5-4=1, S2: 8-3=5


def test_a_disk_with_a_gap_that_failed_is_not_counted_in_the_machines_lacks():
    got = _plan({"m1": {"S1": [(0, 3)]}, "m2": {"S1": [(0, 3)]}}, repairs_done=repairrule.MAX_ROUNDS)
    assert set(got.failed) == {("m1", "S1"), ("m2", "S1")}
    assert got.done is True


def test_done_is_only_about_what_is_left_to_send_or_fetch():
    from server.rounds.repair import Plan
    assert Plan().done is True
    assert Plan(multicast=[(0, 1)]).done is False
    assert Plan(fetch={"m": [(0, 1)]}).done is False
    assert Plan(failed={("m", "S"): "x"}, slow={("m", "S"): "y"}, receive={"m"}, lost_in_net={"m": 1}).done is True


def test_two_machines_whose_gaps_meet_at_one_chunk_both_listen_to_that_chunk():
    """m1 lacks 2-5 and m2 lacks 5-7: only chunk 5 is shared. Each machine's gap touches the multicast at a single chunk, and
    each still has to listen to it (not fetch it) -- in both orders."""
    first = _plan({"m1": {"S1": [(0, 1), (6, 9)]}, "m2": {"S1": [(0, 4), (8, 9)]}})
    assert first.multicast == [(5, 5)]
    assert first.receive == {"m1", "m2"} and first.fetch == {}
    second = _plan({"m1": {"S1": [(0, 4), (8, 9)]}, "m2": {"S1": [(0, 1), (6, 9)]}})
    assert second.multicast == [(5, 5)]
    assert second.receive == {"m1", "m2"} and second.fetch == {}
