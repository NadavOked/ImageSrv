"""#4880 (Nadav 08/12: "בלם הקצב יפעל לפי אחוז החבילות שאבדו, לא לפי מספר החתיכות"): the brake of the wave rate reads packets.

`chunk_rate.next_rate` cut the next wave by 25% (`basis=chunk_down`) when `loss_permille` was over `LOSS_PERMILLE`, and that number counts
CHUNKS: a chunk missing one packet is lost whole. On metal 08/12 (r3296) 0.02% of the packets read as 396 permille of the chunks, and the
rate fell 492m, 369m, 276m with the network and the drives able to do more. Now the engine says the loss in packets as well (`lost_packets`
and `packets` of `rate_outcome`, from the receivers' `loss_shape`) and the brake reads `packet_loss_permille`.

An outcome with no packet count (a receiver of an older release, or a sample recorded before this) neither cuts nor climbs -- it holds, and it
says so (the journal line `packet_loss=?` and a warning) -- except when no chunk was lost at all: then no packet was.

**Negative control:** `server/rounds/chunk_rate.py` and `server/rounds/chunksend.py` back to the base: the wave with 0.02% of the packets lost
(396 permille of the chunks) is cut again (`chunk_down`, not `chunk_up`), and the engine says nothing of packets (`lost_packets` is not there).
"""

from __future__ import annotations

import json
import logging

import pytest

pytest.importorskip("fastapi")

from server import db
from server.rounds import chunk_rate, chunksend, drive_rates

from test_chunksend_2533 import SID, rig, wait_for   # noqa: F401 -- rig is a fixture

CHUNK = 4 * 1024 * 1024
MAC_A, MAC_B = "aa:bb:cc:00:00:31", "aa:bb:cc:00:00:32"
CHUNKS = 5000
PACKETS = CHUNKS * 2914                    # a 4MiB chunk of incompressible data is ~2,914 packets of 1,440 bytes


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _outcome(asked, *, lost_chunks, lost_packets="unsaid"):
    out = {"chunks": CHUNKS, "bytes": CHUNKS * CHUNK, "first_pass_s": CHUNKS * CHUNK * 8 / asked, "lost_chunks": lost_chunks,
           "away": 0, "cloners": 2, "repair_rounds": 1, "ended": "send_done", "stream_zbytes": CHUNKS * CHUNK}
    if lost_packets != "unsaid":
        out.update(packets=PACKETS, lost_packets=lost_packets)
    return out


def _wave(conn, sid, **kw) -> int:
    """One wave the way the server runs it (the rate is chosen with the learning in it, then the wave ends and says what it saw);
    returns the rate it went out at."""
    macs = (MAC_A, MAC_B)
    rate = drive_rates.decide(conn, sid, lambda: [{"serial": f"S{i}", "model": "EVO 870", "mac": m, "port": i + 1}
                                                  for i, m in enumerate(macs)], None,
                              adjust=lambda chosen, drives: chunk_rate.adjust(conn, chosen, drives))
    asked = drive_rates.parse_bitrate(rate)
    chunk_rate.record(conn, sid, _outcome(asked, **kw))
    return asked


def _basis(conn, sid) -> str:
    return drive_rates.decision(conn, sid)["basis"]


def _after(conn, **kw) -> tuple[int, int, str]:
    """(the rate of wave 1, the rate of wave 2, the basis of wave 2): wave 1 says `kw`, wave 2 is decided from it."""
    first = _wave(conn, "w1", **kw)
    second = _wave(conn, "w2", lost_chunks=0, lost_packets=0)
    return first, second, _basis(conn, "w2")


# --- the brake reads packets ---------------------------------------------------------------------------------------


def test_a_fifth_of_a_permille_of_the_packets_lost_is_not_a_cut_even_when_a_third_of_the_chunks_lost_one(conn):
    """r3296, 08/12: 396 permille of the chunks, 0.02% of the packets -> the rate climbs one step; it was cut by 25%."""
    first, second, basis = _after(conn, lost_chunks=1980, lost_packets=PACKETS // 5000)
    assert (second, basis) == (first + chunk_rate.STEP_MBPS * 10 ** 6, "chunk_up")


def test_packet_loss_over_the_threshold_still_cuts_the_rate_by_the_cut_percent(conn):
    first, second, basis = _after(conn, lost_chunks=1000, lost_packets=PACKETS * 5 // 1000)         # 5 permille of the packets
    assert (second, basis) == (int(first * chunk_rate.CUT_PERCENT / 100), "chunk_down")


@pytest.mark.parametrize("permille,basis", [(0.9, "chunk_up"), (1.1, "chunk_down")], ids=["just-under", "just-over"])
def test_the_threshold_is_the_share_of_packets_not_the_share_of_chunks(conn, permille, basis):
    """`LOSS_PERMILLE` of the PACKETS decides, with the same, huge, chunk loss on both sides of it."""
    assert _after(conn, lost_chunks=1980, lost_packets=int(PACKETS * permille / 1000))[2] == basis


def test_what_the_wave_says_is_kept_with_the_packets_and_the_decision_shows_what_it_stood_on(conn):
    _wave(conn, "w1", lost_chunks=1980, lost_packets=PACKETS // 5000)
    got = json.loads(conn.execute("SELECT stream FROM wave_rates WHERE session_id = 'w1'").fetchone()["stream"])["chunk"]
    assert got["packets"] == PACKETS and got["lost_packets"] == PACKETS // 5000
    assert got["packet_loss_permille"] == pytest.approx(0.2, rel=1e-3) and got["loss_permille"] == pytest.approx(396.0)
    _wave(conn, "w2", lost_chunks=0, lost_packets=0)
    assert drive_rates.decision(conn, "w2")["previous"]["packet_loss_permille"] == pytest.approx(0.2, rel=1e-3)
    (line,) = [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'chunk_rate_recorded' AND round_id = 'w1'")]
    assert "loss=396.00permille" in line and "packet_loss=0.200permille" in line


# --- an outcome with no packet count: not a cut, not a climb, and said -----------------------------------------------


def test_chunks_lost_and_no_packet_count_holds_the_rate_and_says_so(conn, caplog):
    """An older receiver: 396 permille of the chunks and nobody said how many packets. NOT a cut (that was the bug), and not a
    climb either (the loss is not measured) -- and not silent."""
    with caplog.at_level(logging.WARNING, logger="imagesrv.chunk_rate"):
        first, second, basis = _after(conn, lost_chunks=1980)
    assert (second, basis) == (first, "chunk_hold")
    assert any("packet loss was not measured" in r.getMessage() and "w1" in r.getMessage() for r in caplog.records)
    (line,) = [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'chunk_rate_recorded' AND round_id = 'w1'")]
    assert "loss=396.00permille" in line and "packet_loss=?" in line


def test_no_chunk_lost_and_no_packet_count_is_still_a_clean_wave(conn):
    """Not one chunk missing a packet means no packet was lost: the waves of receivers that say no packet count keep climbing."""
    first, second, basis = _after(conn, lost_chunks=0)
    assert (second, basis) == (first + chunk_rate.STEP_MBPS * 10 ** 6, "chunk_up")


def test_a_sample_recorded_before_packets_were_counted_is_read_the_same_way(conn):
    assert chunk_rate.packet_loss_permille({"loss_permille": 396.0}) is None
    assert chunk_rate.packet_loss_permille({"loss_permille": 0.0}) == 0.0
    assert chunk_rate.packet_loss_permille({"loss_permille": None}) is None
    assert chunk_rate.packet_loss_permille({"loss_permille": 396.0, "packets": 0, "lost_packets": 0}) is None   # nothing expected: not measured
    assert chunk_rate.packet_loss_permille({"loss_permille": 396.0, "packets": 10, "lost_packets": 11}) is None  # more lost than expected


# --- the engine says the loss in packets -----------------------------------------------------------------------------


def _shape(packets, lost, unseen=0):
    return {"k": 32, "chunks": 10, "packets": packets, "lost": lost, "longest": min(lost, 1), "groups": min(lost, 1),
            "unseen_chunks": 1 if unseen else 0, "unseen_packets": unseen, "masks": []}


def _end(rig, mac, shape, *, last=False, skipped=0, ranges=None):
    """The `ended` report of a machine's first pass, with its `loss_shape` (as the agent forwards the receiver's); the last machine
    asks until the engine answers (the others are told to wait for it)."""
    body = {"part": 3, "pass": 1, "state": "ended", "targets": [
        {"serial": mac.upper() + "1", "write_mbps": 120, "skipped": skipped,
         "durable": [{"part": 3, "ranges": ranges if ranges is not None else [[0, 9]]}]}]}
    if shape is not None:
        body["loss_shape"] = shape
    if not last:
        rig.engine.report(SID, mac, body)
        return
    got = []
    assert wait_for(lambda: (got.append(rig.engine.report(SID, mac, body)) or got[-1].get("action") != "wait")), got[-1]


def _first_pass(rig, shapes):
    engine = rig.make()
    for mac in rig.members:
        assert rig.tell(mac, 1, "listening", {mac.upper() + "1": []})["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    for mac, shape in zip(rig.members, shapes):
        _end(rig, mac, shape, last=mac == rig.members[-1])
    assert wait_for(lambda: engine.status()["state"] == "done"), engine.status()
    return engine.rate_outcome(SID)


def test_the_engine_counts_the_packets_of_the_worst_machine_with_the_chunks_nothing_of_which_arrived(rig):
    """a lost 2; b lost 0 of what it saw and 10 more in a chunk nothing of arrived; c lost 5 and 40 more: the worst is c, 45 of its 100."""
    got = _first_pass(rig, [_shape(100, 2), _shape(90, 0, unseen=10), _shape(60, 5, unseen=40)])
    assert (got.get("lost_packets"), got.get("packets")) == (45, 100)
    sample = chunk_rate.sample_of(500_000_000, {**got, "first_pass_s": 60, "stream_zbytes": 10 ** 9})
    assert sample["packet_loss_permille"] == pytest.approx(450.0)


def test_one_receiver_that_said_nothing_makes_the_packet_loss_unmeasured_not_zero(rig):
    got = _first_pass(rig, [_shape(100, 2), None, _shape(100, 0)])
    assert got.get("lost_packets") is None and got.get("packets") is None and "lost_packets" in got


def test_a_receiver_of_a_release_before_the_unseen_count_makes_it_unmeasured_not_zero(rig):
    """#4440 added `unseen_packets`: a report without it does not say how many packets of the chunks that never came were lost."""
    old = {k: v for k, v in _shape(100, 2).items() if k not in ("unseen_chunks", "unseen_packets")}
    got = _first_pass(rig, [_shape(100, 2), old, _shape(100, 0)])
    assert got.get("lost_packets") is None and "lost_packets" in got


@pytest.mark.parametrize("bad", [{"packets": 10, "lost": 11, "unseen_packets": 0}, {"packets": 0, "lost": 0, "unseen_packets": 0},
                                 {"packets": True, "lost": 0, "unseen_packets": 0}, {"packets": 10, "lost": -1, "unseen_packets": 0},
                                 {"packets": 10, "lost": "0", "unseen_packets": 0}])
def test_a_report_that_does_not_add_up_is_not_believed(bad):
    assert chunksend._packets_lost([_shape(100, 0), bad]) is None


def test_the_worst_machine_is_the_one_that_lost_the_most_packets_not_the_highest_share():
    assert chunksend._packets_lost([_shape(10, 5), _shape(1000, 100)]) == (100, 1000)
    assert chunksend._packets_lost([]) is None
