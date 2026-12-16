"""#3977 (slice 3, 16/12): the two guards of the wave rate (K8) that were only rows -- repair rounds per GB and the receive buffer
the kernel cut -- hold the climb of the NEXT wave, with `brain_rate_inputs=enforce`.

Nadav 21/11: three rounds in shadow (done: 144 `WAVE_RCVBUF` rows and 137 `WAVE_TIMEOUTS` measurements, #3977 16/12), then one
without shadow, checked with Jev. This slice is what makes that one round possible. It changes nothing on a server as it is
installed (the default is ``shadow``: the same verdicts as rows, and the rate is the AIMD's).

What is pinned here:

1. A wave that paid for its rate in repair rounds (over `REPAIR_ROUNDS_PER_GB_MAX` a GB) is followed by a wave at the SAME rate,
   not one step up -- with the basis ``chunk_hold`` and a K8 row `WAVE_TIMEOUTS` ``HOLD`` that says both rates.
2. A cloner whose receive buffer the kernel cut in the last wave holds the climb of the wave it is in. A cut cloner that is not in
   the next wave holds nothing: the climb is into *that* cloner's buffer.
3. **Only a climb is held** (the guard never lowers a rate the AIMD did not raise) and **not measured is no hold**.
4. ``shadow`` (the default): the rate is the AIMD's, and the rows say what the wave would have gone out at.

**Negative control:** `server/rounds/chunk_rate.py` and `server/brain/rateguards.py` back at the base: the next wave climbs to
"800m" where the guard holds it at "700m" (tests 1, 2), and the shadow rows are not there (test 4).
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import rateguards, rateinputs, veto
from server.rounds import chunk_rate, drive_rates

from test_brain_rateguards_3977 import members, rows
from test_chunk_rate_3163 import MAC_A, MAC_B, MAC_C, _drives, basis_of, outcome


def wave(conn, sid, macs=(MAC_A, MAC_B), **kw) -> str:
    """One whole wave the way the server runs it, WITH the wave's id (the rows of the decision need it): the rate is chosen, then
    the wave ends and says what it saw. Returns the rate the wave went out at. (`test_chunk_rate_3163.wave` passes no id.)"""
    rate = drive_rates.decide(conn, sid, lambda: _drives(macs), None,
                              adjust=lambda chosen, drives: chunk_rate.adjust(conn, chosen, drives, sid))
    kw.setdefault("cloners", len(macs))
    chunk_rate.record(conn, sid, outcome(drive_rates.parse_bitrate(rate), **kw))
    return rate


@pytest.fixture()
def fresh(tmp_path):
    """A server as it is installed: nobody set the switch of the inputs (shadow)."""
    veto.forget()
    return db.connect(tmp_path / "imagesrv.db")


@pytest.fixture()
def conn(fresh):
    """The switch on ``enforce`` (`brain_rate_inputs`)."""
    db.set_setting(fresh, rateinputs.SETTING, rateinputs.ENFORCE)
    return fresh


def decided(conn, action, sid) -> list[dict]:
    """The row of the DECISION of wave `sid` (it carries both rates), not the one the wave writes about itself when it ends."""
    return [d for d in rows(conn, action, sid) if "aimd_bps" in (d["evidence"][0] if d["evidence"] else {})]


CUT = {MAC_A: {"rcvbuf_asked": 16 << 20, "rcvbuf_bytes": 1 << 20}, MAC_B: {"rcvbuf_bytes": 32 << 20}}
WHOLE = {MAC_A: {"rcvbuf_bytes": 32 << 20}, MAC_B: {"rcvbuf_bytes": 32 << 20}}      # getsockopt reads back twice the 16MB ask: the kernel doubles (#5588)


def test_a_wave_that_paid_for_its_rate_in_repair_rounds_is_followed_by_a_wave_at_the_same_rate(conn):
    assert wave(conn, "w1") == "600m"
    assert wave(conn, "w2", rounds=6) == "700m"             # 6 rounds on ~20GB: over the limit, and w2 itself climbed
    assert wave(conn, "w3") == "700m" and basis_of(conn, "w3") == "chunk_hold"      # the AIMD would say 800m
    (row,) = decided(conn, rateguards.TIMEOUTS_ACTION, "w3")
    assert row["verdict"] == rateguards.HOLD and row["mode"] == "enforce" and row["outcome"] == "applied"
    assert (row["evidence"][0]["aimd_bps"], row["evidence"][0]["would_bps"]) == (800 * 10 ** 6, 700 * 10 ** 6)
    assert drive_rates.decision(conn, "w3")["previous"]["guards"][0]["action"] == rateguards.TIMEOUTS_ACTION
    # the hold is for one wave: a calm wave after it climbs again
    assert wave(conn, "w4") == "800m"


def test_a_wave_within_the_limit_climbs_as_before(conn):
    assert wave(conn, "w1") == "600m"
    assert wave(conn, "w2", rounds=1) == "700m"
    assert wave(conn, "w3") == "800m" and basis_of(conn, "w3") == "chunk_up"
    assert decided(conn, rateguards.TIMEOUTS_ACTION, "w3") == []


def test_a_cloner_whose_buffer_the_kernel_cut_holds_the_climb_of_the_wave_it_is_in(conn):
    members(conn, "w1", WHOLE)
    assert wave(conn, "w1") == "600m"
    members(conn, "w2", CUT)
    assert wave(conn, "w2") == "700m"
    assert wave(conn, "w3") == "700m" and basis_of(conn, "w3") == "chunk_hold"
    (row,) = decided(conn, rateguards.RCVBUF_ACTION, "w3")
    assert row["verdict"] == rateguards.GUARD and row["mode"] == "enforce" and row["evidence"][0]["short"] == [MAC_A]


def test_a_cut_cloner_that_is_not_in_the_next_wave_holds_nothing(conn):
    members(conn, "w1", WHOLE)
    assert wave(conn, "w1") == "600m"
    members(conn, "w2", CUT)
    assert wave(conn, "w2") == "700m"
    assert wave(conn, "w3", macs=(MAC_B, MAC_C)) == "800m" and basis_of(conn, "w3") == "chunk_up"
    assert decided(conn, rateguards.RCVBUF_ACTION, "w3") == []


def test_buffers_that_were_not_reported_are_not_a_hold(conn):
    members(conn, "w1", {MAC_A: None, MAC_B: None})
    assert wave(conn, "w1") == "600m"
    members(conn, "w2", {MAC_A: None, MAC_B: None})
    assert wave(conn, "w2") == "700m"
    assert wave(conn, "w3") == "800m"
    assert decided(conn, rateguards.RCVBUF_ACTION, "w3") == []


def test_what_was_not_measured_is_no_hold(conn):
    """`holds` reads the wave that ended: no repair rounds, no stream size and no members is "not measured", never a hold."""
    last = {"session_id": "nobody", "asked_bps": 700 * 10 ** 6, "repair_rounds": None, "stream_zbytes": None}
    assert rateguards.holds(conn, last, {MAC_A}) == []
    assert rateguards.holds(conn, None, {MAC_A}) == []
    assert rateguards.holds(conn, {**last, "session_id": None}, {MAC_A}) == []


def test_in_shadow_the_rate_is_the_aimds_and_the_rows_say_what_the_wave_would_have_done(fresh):
    assert wave(fresh, "w1") == "600m"
    assert wave(fresh, "w2", rounds=6) == "700m"
    assert wave(fresh, "w3") == "800m" and basis_of(fresh, "w3") == "chunk_up"
    (row,) = decided(fresh, rateguards.TIMEOUTS_ACTION, "w3")
    assert row["verdict"] == rateguards.HOLD and row["mode"] == "shadow" and row["outcome"] == "shadow"
    assert (row["evidence"][0]["aimd_bps"], row["evidence"][0]["would_bps"]) == (800 * 10 ** 6, 700 * 10 ** 6)
    assert "previous" in drive_rates.decision(fresh, "w3") and "guards" in drive_rates.decision(fresh, "w3")["previous"]


def test_with_the_inputs_off_nothing_is_read(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "off.db")
    db.set_setting(c, rateinputs.SETTING, rateinputs.OFF)
    assert wave(c, "w1") == "600m"
    assert wave(c, "w2", rounds=6) == "700m"
    assert wave(c, "w3") == "800m" and basis_of(c, "w3") == "chunk_up"
    assert decided(c, rateguards.TIMEOUTS_ACTION, "w3") == []
