"""#3659 (K5, `enforce`): the unit half -- `Tracker.enforce` (the plan the brain puts in place of the engine's) and what `_repair`
writes about it. The real-server half is `test_brain_route_enforce_3659.py`.

The inputs are the ones the engine gives its plan-replacement slot (`ChunkEngine.carousel`): the partition's chunks, what is durable on
every drive, and the plan it computed (`repair.plan`). What is checked: in `enforce`, and only for `HTTP_TAIL`, the multicast of the
plan becomes an HTTP download for every cloner that lacks anything; every other case returns `None` (the plan of the engine stands).

**Negative control:** this file calls a method that does not exist at the base (`Tracker.enforce`), so with `route.py` back at the base
it fails on an `AttributeError` -- that is NOT a negative control. The behavioural one is the real-server test.
"""

from __future__ import annotations

import pytest

from server.brain import memory, route
from server.brain.budget import Sample
from server.rounds import repair

from test_brain_route_3064 import FakeBudget, FakeChunk, _ledger, _rows, conn  # noqa: F401 -- conn is a fixture

CHUNKS, PART = 10, 3
#: first cloner holds 0-4, second 0-3: 5-9 lack to both (the code of today multicasts them), 4 only to the second
DURABLE = {"a": {"A1": [(0, 4)]}, "b": {"B1": [(0, 3)]}}


def _tracker(conn, mode="enforce", chunk=None, budget=None):
    return route.Tracker(conn, chunk=chunk or FakeChunk(), budget=budget or FakeBudget(), mode=lambda: mode,
                         clock=lambda: 1000.0, started=0.0)


def _plan(durable=DURABLE, chunks=CHUNKS, repairs_done=0):
    """What the engine computes at the end of pass 1 (`repairs_done=0`): the first repair round, still multicast (#4684)."""
    return repair.plan(chunks, durable, repairs_done=repairs_done)


def test_enforce_http_tail_replaces_the_multicast_by_a_download_for_every_cloner_that_lacks(conn):
    plan = _plan()
    assert plan.multicast == [(5, 9)] and plan.receive == {"a", "b"}, plan                # the code of today
    got = _tracker(conn).enforce("W-1", PART, 1, CHUNKS, DURABLE, plan)
    assert got is not None and got.multicast == [] and got.receive == set(), got
    assert got.fetch == {"a": [(5, 9)], "b": [(4, 9)]}, got.fetch                         # D9: the whole lack, over HTTP
    assert not got.done, "an empty plan means the part is whole: the engine would stop"


@pytest.mark.parametrize("mode", ["shadow", "off"])
def test_the_other_modes_leave_the_plan_of_the_engine(conn, mode):
    """Guard, both states."""
    assert _tracker(conn, mode).enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan()) is None


def test_a_plan_with_no_multicast_is_left_alone(conn):
    """One cloner lacks alone: the plan is already HTTP -- nothing to replace (guard, both states)."""
    durable = {"a": {"A1": [(0, 4)]}, "b": {"B1": [(0, 9)]}}
    plan = _plan(durable)
    assert plan.multicast == [] and plan.fetch == {"a": [(5, 9)]}
    assert _tracker(conn).enforce("W-1", PART, 1, CHUNKS, durable, plan) is None


def test_after_the_first_repair_round_the_plan_is_already_http_and_is_left_alone(conn):
    """#4684: a chunk still lacking after one multicast repair round goes to HTTP by the engine itself -- nothing for K5 to replace."""
    plan = _plan(repairs_done=1)
    assert plan.multicast == [] and plan.fetch == {"a": [(5, 9)], "b": [(4, 9)]}
    assert _tracker(conn).enforce("W-1", PART, 2, CHUNKS, DURABLE, plan) is None


def test_a_verdict_other_than_the_tail_is_not_executed_even_in_enforce(conn):
    """Six cloners lack the same 6,000 chunks: K5 says MULTICAST (test_brain_route_3064) -- the pass stays."""
    durable = {m: {m.upper(): [(0, 0)]} for m in "abcdef"}
    plan = _plan(durable, 6000)
    assert plan.multicast == [(1, 5999)]
    assert _tracker(conn).enforce("W-1", PART, 1, 6000, durable, plan) is None


def test_the_guard_stops_it_losses_at_the_receivers_mean_no_new_http(conn):
    """B15: the receivers dropped packets (RcvbufErrors) -- K5 says NO_NEW_HTTP, so HTTP does not replace the pass."""
    budget = FakeBudget()
    budget.sample = Sample(broadcast_bps=0, served_bps=0.0, rx_dropped=3, tx_dropped=0, io_full=0.0, abandoned=0)
    assert _tracker(conn, budget=budget).enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan()) is None


def test_a_direct_distribution_has_no_file_to_download_from(conn):
    chunk = FakeChunk()
    chunk.no_file = lambda sid: True
    assert _tracker(conn, chunk=chunk).enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan()) is None


def test_a_drive_the_plan_failed_is_not_given_a_download(conn):
    plan = _plan()
    plan.failed[("b", "B1")] = "לא הצליח"
    got = _tracker(conn).enforce("W-1", PART, 1, CHUNKS, DURABLE, plan)
    assert got is not None and got.fetch == {"a": [(5, 9)]}, got


def test_it_does_not_ask_the_engine_anything_it_runs_inside_the_engines_own_lock(conn):
    """The slot is called by `ChunkEngine._send` with `self._lock` held; `status()` and `rate_outcome()` take that lock too (not
    re-entrant). The first real-server run of this change hung on it. The engine here fails the test if it is asked."""
    class Locked(FakeChunk):
        def status(self):
            raise AssertionError("status() asked from inside the engine's lock")

        def rate_outcome(self, session_id):
            raise AssertionError("rate_outcome() asked from inside the engine's lock")
    got = _tracker(conn, chunk=Locked()).enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan())
    assert got is not None and got.fetch, "a refusal here is the swallowed AssertionError"


def test_a_failure_in_the_decision_leaves_the_plan_of_the_engine_and_does_not_raise(conn):
    class Broken(FakeChunk):
        def no_file(self, sid):
            raise RuntimeError("boom")
    assert _tracker(conn, chunk=Broken()).enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan()) is None


def test_the_carousel_slot_asks_the_carousel_first_and_the_brain_only_when_it_did_not_replace_the_plan(conn):
    """The engine has one slot for a plan the brain swaps (`ChunkEngine.carousel` = `Carousel.consider`); `then` is K5's."""
    from server.brain.carousel import Carousel
    t, plan, carousel_plan = _tracker(conn), _plan(), repair.Plan(multicast=[(0, 9)])
    args = ("W-1", PART, 1, CHUNKS, DURABLE, plan, None, None)

    class Wins(Carousel):                        # the carousel's own switch is on and it decided CAROUSEL
        def _consider(self, *a):
            return carousel_plan
    assert Wins(conn, then=t.enforce).consider(*args) is carousel_plan
    swapped = Carousel(conn, mode=lambda: "shadow", switch=lambda: None, then=t.enforce).consider(*args)
    assert swapped is not None and swapped.multicast == [] and swapped.fetch              # the carousel kept the plan: K5
    assert Carousel(conn, mode=lambda: "shadow", switch=lambda: None).consider(*args) is None   # no `then`: the plan of the engine


# --- what is written ---------------------------------------------------------------------------------------------------


def _round(conn, engine_said: str, *, enforce_first=True):
    """The brain swaps the plan of pass 1 -> round 2; the engine then says `chunk_repair` for round 2."""
    _ledger(conn, "a", "A1", [[0, 4]])
    _ledger(conn, "b", "B1", [[0, 3]])
    clock = [1000.0]
    t = route.Tracker(conn, chunk=FakeChunk(), budget=FakeBudget(), mode=lambda: "enforce", clock=lambda: clock[0], started=0.0)
    if enforce_first:
        assert t.enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan()) is not None
    t.on_event("chunk_repair", f"W-1 p3 round=2 {engine_said}", "W-1")
    return t, clock


def test_the_executed_round_is_an_enforce_row_with_the_downloads_it_started_and_what_happened_at_the_end(conn):
    t, clock = _round(conn, "multicast=0 to 0 fetch={'a': 5, 'b': 6}")
    row = _rows(conn, route.ROUTE)[0]
    assert row["mode"] == "enforce" and row["verdict"] == route.TAIL, row
    assert "executed=HTTP" in row["evidence"] and "engine_plan=matches" in row["evidence"] and "today=MULTICAST" in row["evidence"]
    assert "נאכף" in row["reason"] and row["outcome"] is None                              # the outcome is the round's end
    leases = _rows(conn, route.LEASE)
    assert sorted((r["entity_key"], r["evidence"][2]) for r in leases) == [("a", "chunks=5"), ("b", "chunks=6")]   # R9 measures them
    assert _rows(conn, route.WHY) == [], "nobody listens to a pass: no 'receive, not fetch'"
    clock[0] = 1012.0
    t.on_event("send_done", "ok", "W-1")
    closed = _rows(conn, route.ROUTE)[0]
    assert closed["outcome"].startswith("בוצע:") and "11 חתיכות ל-2 מחשבים" in closed["outcome"], closed["outcome"]
    assert closed["actual"] == 12.0 and closed["predicted"] > 0, closed


def test_a_wave_that_failed_after_the_swap_still_says_what_was_done(conn):
    t, _clock = _round(conn, "multicast=0 to 0 fetch={'a': 5, 'b': 6}")
    t.on_event("send_failed", "boom", "W-1")
    assert _rows(conn, route.ROUTE)[0]["outcome"].startswith("בוצע:"), _rows(conn, route.ROUTE)[0]["outcome"]
    assert "לא נמדד" in _rows(conn, route.ROUTE)[0]["outcome"]


def test_enforce_when_the_engine_still_sent_the_pass_says_it_was_not_executed(conn):
    """The slot was not reached (an engine without it): the decision is `enforce`, and the outcome says what happened."""
    t, clock = _round(conn, "multicast=5 to 2 fetch={}", enforce_first=False)
    row = _rows(conn, route.ROUTE)[0]
    assert row["mode"] == "enforce" and "executed=no" in row["evidence"], row
    clock[0] = 1012.0
    t.on_event("send_done", "ok", "W-1")
    assert _rows(conn, route.ROUTE)[0]["outcome"].startswith("לא בוצע: המנוע שידר שוב 5 חתיכות"), _rows(conn, route.ROUTE)[0]["outcome"]


def test_enforce_with_a_plan_that_was_already_http_says_nothing_to_change(conn):
    _ledger(conn, "a", "A1", [[0, 4]])
    _ledger(conn, "b", "B1", [[0, 9]])
    t = _tracker(conn)
    t.on_event("chunk_repair", "W-1 p3 round=2 multicast=0 to 0 fetch={'a': 5}", "W-1")
    t.on_event("send_done", "ok", "W-1")
    row = _rows(conn, route.ROUTE)[0]
    assert row["mode"] == "enforce" and row["outcome"].startswith("לא נדרש שינוי"), row


def test_in_shadow_the_row_is_a_shadow_row_and_the_outcome_is_the_old_one(conn):
    """Guard, both states: nothing changed in shadow -- not the mode, not the words."""
    _ledger(conn, "a", "A1", [[0, 4]])
    _ledger(conn, "b", "B1", [[0, 3]])
    t = _tracker(conn, "shadow")
    t.on_event("chunk_repair", "W-1 p3 round=2 multicast=5 to 2 fetch={}", "W-1")
    t.on_event("send_done", "ok", "W-1")
    row = _rows(conn, route.ROUTE)[0]
    assert row["mode"] == "shadow" and "שום דבר לא זז" in row["reason"], row
    assert row["outcome"].startswith("הסבב לקח בפועל") and not any(str(e).startswith("executed=") for e in row["evidence"])


def test_the_swap_is_forgotten_with_the_wave(conn):
    t = _tracker(conn)
    assert t.enforce("W-1", PART, 1, CHUNKS, DURABLE, _plan()) is not None
    t.on_event("send_failed", "boom", "W-1")
    assert t._executed == {}
