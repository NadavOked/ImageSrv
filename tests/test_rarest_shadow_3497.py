"""#3497 slice 3c + 4: `rarest.plan` is asked the question B29 just answered, and `agree=` is written; behind a flag
that is off, the pairing carries the rarest-first window.

Pure parts first (what a donor is, what `agree` means, what the override changes), then the real progress route:
a rejoin in shadow writes a `RAREST_PLAN` row and the agent still hears nothing; in `enforce` with
`brain_rarest_enforce = true` the pairing carries 8 chunks instead of 30, and without the flag it carries all 30.
"""

from __future__ import annotations

import json

import pytest

from server.brain import havebook as hb
from server.brain import peer as peermod
from server.brain import rarest, rarest_shadow as rs
from test_have_3497 import body


def _book():
    book = hb.HaveBook()
    book.note("ses", "m2", body({"dev": "sda", "backlog_bytes": 0, "have": [{"part": 3, "ranges": [[0, 999]]}]}), now=10.0)
    return book


def test_a_drawer_that_said_nothing_is_not_a_donor_and_one_without_a_backlog_is_refused_by_plan():
    book = hb.HaveBook()
    assert rs.donors_of(book, "ses", 3, [("m2", "sda")], now=10.0) == []
    book.note("ses", "m2", body({"dev": "sda", "have": [{"part": 3, "ranges": [[0, 99]]}]}), now=10.0)
    (donor,) = rs.donors_of(book, "ses", 3, [("m2", "sda")], now=11.0)
    assert donor.backlog_bytes is None and donor.announce_age_s == 1.0
    v = rs.judge("m1", ((0, 29),), [donor], "PEER")
    assert (v.peer_chunks, v.server_chunks, v.agree) == (0, 8, False), "a backlog nobody said keeps the chunks on the server, by name"


def test_a_chunk_nobody_holds_does_not_eat_the_window():
    donors = rs.donors_of(_book(), "ses", 3, [("m2", "sda")], now=11.0)
    v = rs.judge("m1", ((0, 29), (5000, 9000)), donors, "PEER")
    assert (v.peer_chunks, v.server_chunks) == (rarest.WINDOW_CHUNKS, 0), "the 4,000 chunks no neighbour holds are not asked about"
    assert rs.judge("m1", ((5000, 9000),), donors, "PEER") == rs.Verdict((), 0, 0, 1, False)


def test_a_donor_that_said_everything_gets_the_rarest_first_window_and_agrees_with_a_peer_choice():
    donors = rs.donors_of(_book(), "ses", 3, [("m2", "sda")], now=11.0)
    v = rs.judge("m1", ((0, 29),), donors, "PEER")
    assert (v.peer_chunks, v.server_chunks, v.donors, v.agree) == (rarest.WINDOW_CHUNKS, 0, 1, True)
    assert rs.judge("m1", ((0, 29),), donors, "HTTP").agree is False
    assert "agree=yes" in rs.evidence(v) and "named=m2" in rs.evidence(v)


def _peer(**over):
    base = dict(mac="m2", ip="10.0.0.2", dev="sda", serial="B1", ranges=((0, 999),), budget_bps=peermod.CEILING_BPS)
    base.update(over)
    return peermod.Peer(**base)


def test_the_override_narrows_a_peer_choice_to_the_window_and_never_turns_http_into_a_peer():
    donors = rs.donors_of(_book(), "ses", 3, [("m2", "sda")], now=11.0)
    v = rs.judge("m1", ((0, 29),), donors, "PEER")
    peer = _peer(ranges=((0, 29),))
    choice = peermod.Choice("PEER", peer, 50_000_000, "x")
    got = rs.override(choice, [peer], v)
    assert got is not None and got.peer.ranges == ((0, 7),) and got.source == "PEER"
    assert rs.override(peermod.Choice("HTTP", None, 0, "x"), [peer], v) is None
    assert rs.override(choice, [_peer(banned=True, ranges=((0, 29),))], v) is None, "a banned neighbour is never re-paired"


@pytest.mark.parametrize("raw,on", [("true", True), ("false", False), (None, False), ("1", False), ("TRUE", False)])
def test_the_flag_is_off_unless_it_says_true(raw, on):
    assert rs.enforced(raw) is on


# -- the real progress route ------------------------------------------------------------------------------------------

from test_brain_peer_b29 import (CLONER1, CLONER2, _busy_server, _report, _rejoin, _setup,  # noqa: E402
                                 _enforce, room_server)  # noqa: F401 -- a fixture


def _rows(rs):
    # every B29 row, RAREST_PLAN included (test_brain_peer_b29._rows leaves it out on purpose: that file tests B29's own choice)
    return rs["ctx"].conn.execute("SELECT * FROM brain_decisions WHERE rule = 'B29' ORDER BY id").fetchall()


def _peer_says(rs_, wave):
    return _report(rs_, wave, CLONER2, [{"dev": "sda", "serial": "B1", "port": 1, "state": "writing",
                                        "bytes_written": 10, "bytes_total": 100, "backlog_bytes": 0,
                                        "have": [{"part": 3, "ranges": [[0, 999]]}]}])


def test_in_shadow_a_rejoin_writes_the_rarest_row_with_agree_and_the_agent_hears_nothing(room_server):
    wave = _setup(room_server)
    _busy_server(room_server)
    _peer_says(room_server, wave)
    got = _rejoin(room_server, wave)
    assert not {"peer_fill", "peer_serve"} & set(got)
    rows = [r for r in _rows(room_server) if r["action"] == "RAREST_PLAN"]
    assert len(rows) == 1, [dict(r) for r in _rows(room_server)]
    evidence = json.loads(rows[0]["evidence_json"])
    assert (rows[0]["mode"], rows[0]["verdict"]) == ("shadow", "PEER")
    assert "agree=yes" in evidence and f"peer_chunks={rarest.WINDOW_CHUNKS}" in evidence
    _rejoin(room_server, wave)
    assert len([r for r in _rows(room_server) if r["action"] == "RAREST_PLAN"]) == 1, "one row per change"


def test_a_neighbour_that_never_sent_its_backlog_is_answered_server_and_disagrees(room_server):
    wave = _setup(room_server)
    _busy_server(room_server)
    _report(room_server, wave, CLONER2, [{"dev": "sda", "serial": "B1", "port": 1, "state": "writing", "bytes_written": 10,
                                         "bytes_total": 100, "have": [{"part": 3, "ranges": [[0, 999]]}]}])
    _rejoin(room_server, wave)
    (row,) = [r for r in _rows(room_server) if r["action"] == "RAREST_PLAN"]
    evidence = json.loads(row["evidence_json"])
    assert row["verdict"] == "SERVER" and "agree=no" in evidence and "peer_chunks=0" in evidence


def _pairing(rs_, wave):
    _peer_says(rs_, wave)
    _rejoin(rs_, wave)
    serve = _peer_says(rs_, wave)
    assert len(serve["peer_serve"]) == 1
    return _rejoin(rs_, wave)["peer_fill"]["A1"]


def test_in_enforce_with_the_flag_the_pairing_carries_the_window_and_without_it_everything(room_server):
    from server.db import set_setting                                       # noqa: PLC0415

    wave = _setup(room_server)
    _busy_server(room_server)
    _enforce(room_server)
    assert _pairing(room_server, wave)["ranges"] == [[0, 29]], "the flag is off: B29 pairs as before"
    room_server["ctx"].peer._assign.clear()
    set_setting(room_server["ctx"].conn, rarest_shadow_setting(), "true")
    assert _pairing(room_server, wave)["ranges"] == [[0, 7]], "the flag is on: the rarest-first window"


def rarest_shadow_setting() -> str:
    return rs.SETTING
