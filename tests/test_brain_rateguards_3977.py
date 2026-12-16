"""#3977 (slice 2): timeouts per GB and the rcvbuf guard, in shadow.

At the end of a chunk wave (`chunk_rate.record`) the brain writes two rows of K8: ``WAVE_TIMEOUTS`` (repair rounds over the GB
of the stream) and ``WAVE_RCVBUF`` (did every cloner get the receive buffer it asked for). Both are shadow: **the rate of the
next wave is exactly what it is without them** (`test_the_rate_of_the_next_wave_does_not_move`).

A field that was not measured is ``UNDECIDED``, never ``OK`` (principle 5): the tests named `..._not_measured_...`.

**Negative control:** `server/rounds/chunk_rate.py` and `server/brain/catalog.toml` back at the base, and
`rateguards.timeouts_verdict` / `rateguards.rcvbuf_verdict` mutated to never decide: the behavioural tests fail on the row
that is not there and on the verdict that does not come out.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from server import db
from server.brain import memory, rateguards, veto
from server.rounds import chunk_rate, drive_rates

from test_chunk_rate_3163 import MAC_A, MAC_B, outcome, wave

REPO = Path(__file__).resolve().parent.parent
GB = 1 << 30


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    return db.connect(tmp_path / "imagesrv.db")


def rows(conn, action, sid=None) -> list[dict]:
    got = [d for d in memory.decisions(conn, rule="K8", limit=200) if d["action"] == action]
    return [d for d in got if sid is None or d["round_id"] == sid]


def members(conn, sid, drops: dict) -> None:
    """The cloners of a wave, each with what its agent said of its UDP socket (`udp_drops_json`; None = said nothing)."""
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
                 " created_at, last_join_at, started_at) VALUES (?, 'grp_CLONERS', 'img', 'p', 1, 300, 'closed', 't', ?, 0, ?)",
                 (sid, db.now_iso(), db.now_iso()))
    for mac, got in drops.items():
        conn.execute("INSERT INTO session_members (session_id, mac, state, updated_at, udp_drops_json) VALUES (?,?,?,?,?)",
                     (sid, mac, "writing", db.now_iso(), None if got is None else json.dumps(got)))
    conn.commit()


# --- 1. timeouts per GB -----------------------------------------------------------------------------------------

def test_many_repair_rounds_for_the_size_of_the_stream_hold():
    got = rateguards.timeouts_verdict(10, 20 * GB)
    assert got["verdict"] == rateguards.HOLD and got["per_gb"] == 0.5 and got["why"] == "repair_rounds_per_gb"


def test_few_repair_rounds_are_within_the_limit():
    assert rateguards.timeouts_verdict(1, 20 * GB)["verdict"] == rateguards.OK


def test_the_limit_itself_is_not_over_it():
    assert rateguards.timeouts_verdict(5, 20 * GB)["verdict"] == rateguards.OK        # 0.25 per GB, not over


@pytest.mark.parametrize("rounds,wire", [(None, 20 * GB), (3, None), (3, 0), (True, 20 * GB), (-1, 20 * GB), ("3", 20 * GB)])
def test_not_measured_timeouts_are_undecided_not_ok(rounds, wire):
    got = rateguards.timeouts_verdict(rounds, wire)
    assert got["verdict"] == rateguards.UNDECIDED and got["why"] == "not_measured"


def test_a_stream_too_small_for_a_ratio_is_undecided_even_with_rounds():
    got = rateguards.timeouts_verdict(2, 1 * GB)
    assert got["verdict"] == rateguards.UNDECIDED and got["why"] == "stream_too_small"


# --- 2. the rcvbuf guard ----------------------------------------------------------------------------------------

def test_a_cloner_given_less_than_it_asked_is_a_guard_and_is_named():
    got = rateguards.rcvbuf_verdict({MAC_A: (16 << 20, 32 << 20), MAC_B: (16 << 20, 4 << 20)})        # `given` is getsockopt's: twice the grant (#5588)
    assert got["verdict"] == rateguards.GUARD and got["short"] == [MAC_B]


def test_every_cloner_given_what_it_asked_is_ok():
    assert rateguards.rcvbuf_verdict({MAC_A: (16 << 20, 32 << 20), MAC_B: (16 << 20, 64 << 20)})["verdict"] == rateguards.OK


def test_a_cloner_that_did_not_report_is_undecided_not_ok():
    got = rateguards.rcvbuf_verdict({MAC_A: (16 << 20, 32 << 20), MAC_B: (16 << 20, None)})
    assert got["verdict"] == rateguards.UNDECIDED and got["why"] == "cloner_did_not_report"


def test_a_short_cloner_stands_even_when_another_did_not_report():
    got = rateguards.rcvbuf_verdict({MAC_A: (16 << 20, 1 << 20), MAC_B: (16 << 20, None)})
    assert got["verdict"] == rateguards.GUARD


@pytest.mark.parametrize("grants", [None, {}])
def test_no_cloners_is_undecided(grants):
    assert rateguards.rcvbuf_verdict(grants)["verdict"] == rateguards.UNDECIDED


def test_the_grants_are_read_with_the_code_default_when_the_report_does_not_say_what_was_asked(conn):
    members(conn, "w1", {MAC_A: {"rcvbuf_bytes": 4 << 20}, MAC_B: {"rcvbuf_asked": 8 << 20, "rcvbuf_bytes": 8 << 20}, "aa:bb:cc:00:00:99": None})
    got = rateguards.grants_of(conn, "w1")
    assert got == {MAC_A: (16 << 20, 4 << 20), MAC_B: (8 << 20, 8 << 20), "aa:bb:cc:00:00:99": (16 << 20, None)}


def test_a_wave_without_members_is_not_read_as_nobody_was_cut(conn):
    assert rateguards.grants_of(conn, "nobody") is None


# --- 3. the rows of a wave, and the rate that does not move ------------------------------------------------------

def test_a_wave_that_ended_writes_both_rows_in_shadow(conn):
    members(conn, "w1", {MAC_A: {"rcvbuf_asked": 16 << 20, "rcvbuf_bytes": 2 << 20}, MAC_B: {"rcvbuf_bytes": 32 << 20}})
    chunk_rate.record(conn, "w1", outcome(300 * 10 ** 6, rounds=10))
    (t,), (r,) = rows(conn, rateguards.TIMEOUTS_ACTION, "w1"), rows(conn, rateguards.RCVBUF_ACTION, "w1")
    assert (t["mode"], t["verdict"]) == ("shadow", rateguards.HOLD) and "10 סבבי השלמה" in t["reason"]
    assert (r["mode"], r["verdict"]) == ("shadow", rateguards.GUARD) and MAC_A in r["reason"]


def test_a_wave_that_measured_nothing_writes_undecided_rows(conn):
    chunk_rate.record(conn, "w2", {"ended": "send_done"})
    assert [d["verdict"] for d in rows(conn, rateguards.TIMEOUTS_ACTION, "w2")] == [rateguards.UNDECIDED]
    assert [d["verdict"] for d in rows(conn, rateguards.RCVBUF_ACTION, "w2")] == [rateguards.UNDECIDED]


def test_with_the_brain_off_nothing_is_read_or_written(conn):
    db.set_setting(conn, veto.SETTING, veto.OFF)
    veto.forget()
    chunk_rate.record(conn, "w3", outcome(300 * 10 ** 6, rounds=10))
    assert rows(conn, rateguards.TIMEOUTS_ACTION) == [] and rows(conn, rateguards.RCVBUF_ACTION) == []


def test_the_rate_of_the_next_wave_does_not_move(tmp_path):
    """Two servers see the same three waves; in one of them every wave also had 50 repair rounds and a cut buffer."""
    rates = []
    for name, rounds in (("calm", 0), ("noisy", 50)):
        c = db.connect(tmp_path / f"{name}.db")
        veto.forget()
        sids = [f"{name}{i}" for i in range(4)]
        for sid in sids[:3]:
            members(c, sid, {MAC_A: {"rcvbuf_asked": 16 << 20, "rcvbuf_bytes": (1 << 20) if rounds else (32 << 20)},
                             MAC_B: {"rcvbuf_bytes": 32 << 20}})
            wave(c, sid, rounds=rounds)
        rates.append(drive_rates.decide(c, sids[3], lambda: [{"serial": "S0", "model": "EVO 870", "mac": MAC_A, "port": 1}], None,
                                        adjust=lambda chosen, drives: chunk_rate.adjust(c, chosen, drives)))
        if rounds:
            assert rows(c, rateguards.TIMEOUTS_ACTION)[0]["verdict"] == rateguards.HOLD
    assert rates[0] == rates[1]


def test_a_failure_of_the_rows_does_not_stop_the_wave(conn, monkeypatch):
    monkeypatch.setattr(rateguards, "timeouts_verdict", lambda *a, **k: 1 / 0)
    wave(conn, "w4")
    assert chunk_rate.last_sample(conn) is not None             # the wave was recorded and taught anyway


# --- 4. the catalog ---------------------------------------------------------------------------------------------

CATALOG = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}


@pytest.mark.parametrize("item_id,name", [("T-REPAIR-PER-GB", "REPAIR_ROUNDS_PER_GB_MAX"), ("T-REPAIR-MIN-GB", "MIN_STREAM_GB"),
                                          ("T-RCVBUF-GRANT", "GRANT_MIN_RATIO")])
def test_every_threshold_is_in_the_catalog_as_an_estimate_with_the_value_the_code_has(item_id, name):
    item = CATALOG.get(item_id)
    assert item is not None, f"{item_id} ({name}) אינו בקטלוג"
    assert (item["file"], item["symbol"], item["source"]) == ("server/brain/rateguards.py", name, "estimate")
    assert float(item["value"]) == getattr(rateguards, name)
