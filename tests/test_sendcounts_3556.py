"""#3556 (first slice): the sender's `sendstats` counters are kept after the wave, in `rate_outcome` and in the wave's sample.

`chunkcast send` prints one `sendstats` line at the end of a run: `read_ms`, `readq_*`, what it forgave (`lag_forgiven_*`,
`forgiven_ms_*`), the errno counts (`enobufs`, `eagain`, `eintr`, `refused`) and `over_ms` (the time over the send window).
#3553 keeps `read_ms`, `readq_empty_ms` and the reader; the rest vanished when the wave ended, so FB_LOW/FB_HIGH/QCAP could not
be calibrated from what a wave did. Now `sendcounts` carries them (`chunklog.SENDCOUNTS`), summed over the first passes of every
partition, and `wave_rates.stream.chunk.sendcounts` keeps them.

What is tested: the line is read whole (a half line, a missing log and a sender with no line are "not measured", not zero); a
sender from before #3535 has `None` in the fields it did not print; two runs sum, and a `None` in either is `None` in the sum; one
partition not read makes the wave not measured (principle 5); the engine reports them over the first pass; `sample_of` keeps a
well-formed `sendcounts` and drops a malformed one. NOT in this slice (still open in #3556): the backlog histogram and the count of
`cc_feedback_tick` by reason, which need `agent/chunkcast.c`.

**Negative control:** see the body of the PR.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.rounds import chunk_rate, chunklog, chunksend

from test_chunk_nic_gate_2533 import _sending                      # noqa: F401 -- fixture dependency of the rig
from test_chunksend_2533 import rig, wait_for                      # noqa: F401 -- rig is a fixture
from test_library_wait_3553 import SID, _StatsRunner, _first_pass  # noqa: F401
from test_server_room import room_server                          # noqa: F401 -- shared fixture

LINE = ("sendstats read_ms=100 lag_forgiven_wire=3 lag_forgiven_disk=4 forgiven_ms_wire=50 forgiven_ms_disk=60 enobufs=7"
        " eagain=8 eintr=9 refused=1 over_ms=11 readq_empty_ms=12 readq_full_ms=13"
        " fb_hold=21 fb_decrease=22 fb_retract=23 fb_increase=24 fb_missing=25 fb_nofeedback=26 fb_widen=27 fb_damped=28"
        " fb_bl0=31 fb_bl1=32 fb_bl2=33 fb_bl3=34")
OLD = ("sendstats read_ms=7 lag_forgiven_wire=1 lag_forgiven_disk=2 forgiven_ms_wire=3 forgiven_ms_disk=4 enobufs=5 eagain=6"
       " eintr=7 refused=8")
WHOLE = {"over_ms": 11, "readq_full_ms": 13, "lag_forgiven_wire": 3, "lag_forgiven_disk": 4, "forgiven_ms_wire": 50,
         "forgiven_ms_disk": 60, "enobufs": 7, "eagain": 8, "eintr": 9, "refused": 1,
         "fb_hold": 21, "fb_decrease": 22, "fb_retract": 23, "fb_increase": 24, "fb_missing": 25, "fb_nofeedback": 26,
         "fb_widen": 27, "fb_damped": 28, "fb_bl0": 31, "fb_bl1": 32, "fb_bl2": 33, "fb_bl3": 34}


def test_the_whole_line_is_read_and_a_sender_without_a_line_is_not_measured(tmp_path):
    log = tmp_path / "send.log"
    log.write_text("sent 1 2\npaced 1 2\n" + LINE + "\ndone 1 2 3\n", encoding="utf-8")
    assert chunklog.sendcounts_of(log) == WHOLE
    log.write_text("sent 1 10\npaced 1 2\nchunkcast: send: stopped\n", encoding="utf-8")
    assert chunklog.sendcounts_of(log) is None                               # a sender killed before it printed the line
    assert chunklog.sendcounts_of(tmp_path / "missing.log") is None          # no log
    log.write_text("sent 1 2\n" + LINE[:-6], encoding="utf-8")               # the last line half written, no newline
    assert chunklog.sendcounts_of(log) is None


def test_a_sender_from_before_3535_has_none_in_the_fields_it_did_not_print():
    got = chunklog.parse_sendcounts(OLD + "\n")
    assert got["over_ms"] is None and got["readq_full_ms"] is None
    assert got["enobufs"] == 5 and got["refused"] == 8 and got["lag_forgiven_wire"] == 1


def test_two_runs_sum_and_none_in_either_is_none_in_the_sum():
    a, b = chunklog.parse_sendcounts(LINE + "\n"), chunklog.parse_sendcounts(LINE + "\n")
    assert chunklog.add_sendcounts(a, b) == {k: 2 * v for k, v in WHOLE.items()}
    assert chunklog.add_sendcounts(a, None) is None and chunklog.add_sendcounts(None, b) is None
    old = chunklog.parse_sendcounts(OLD + "\n")
    mixed = chunklog.add_sendcounts(a, old)
    assert mixed["over_ms"] is None and mixed["enobufs"] == 7 + 5


def test_a_partition_that_was_not_read_makes_the_whole_wave_not_measured():
    ok = chunklog.parse_sendcounts(LINE + "\n")
    assert chunksend._sum_sendcounts([ok, ok]) == {k: 2 * v for k, v in WHOLE.items()}
    assert chunksend._sum_sendcounts([ok, None]) is None
    assert chunksend._sum_sendcounts([None]) is None and chunksend._sum_sendcounts([]) is None


def test_the_engine_reports_the_counters_over_the_first_pass(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(chunklog, "LOG_DIR", tmp_path)
    rig.runner = _StatsRunner("sent 1 2\npaced 1 2\n" + LINE + "\ndone 1 2 3\n")
    engine = rig.make()
    _first_pass(rig)
    assert wait_for(lambda: engine.status()["state"] == "done")
    assert engine.rate_outcome(SID)["sendcounts"] == WHOLE


def test_a_sender_that_printed_no_line_gives_none_in_the_outcome(rig, tmp_path, monkeypatch):
    monkeypatch.setattr(chunklog, "LOG_DIR", tmp_path)
    rig.runner = _StatsRunner("sent 10 20\npaced 1 2\ndone 10 20 5\n")
    engine = rig.make()
    _first_pass(rig)
    assert wait_for(lambda: engine.status()["state"] == "done")
    assert engine.rate_outcome(SID)["sendcounts"] is None


def test_sample_of_keeps_well_formed_counters_and_drops_a_malformed_one():
    base = {"chunks": 10, "lost_chunks": 0, "first_pass_s": 100, "bytes": 10, "stream_zbytes": 5, "ended": "send_done"}
    assert chunk_rate.sample_of(1000, {**base, "sendcounts": WHOLE})["sendcounts"] == WHOLE
    partial = {**WHOLE, "over_ms": None}
    assert chunk_rate.sample_of(1000, {**base, "sendcounts": partial})["sendcounts"] == partial
    for bad in (None, {}, "5", {**WHOLE, "over_ms": -1}, {**WHOLE, "over_ms": True}, {**WHOLE, "extra": 1},
                {k: v for k, v in WHOLE.items() if k != "refused"}):
        assert chunk_rate.sample_of(1000, {**base, "sendcounts": bad})["sendcounts"] is None
    assert chunk_rate.sample_of(1000, base)["sendcounts"] is None


def test_the_feedback_ticks_by_reason_are_read_and_a_line_without_them_says_none():
    got = chunklog.parse_sendcounts(LINE + "\n")
    assert [got[k] for k in ("fb_hold", "fb_decrease", "fb_retract", "fb_increase", "fb_missing", "fb_nofeedback", "fb_widen")]         == [21, 22, 23, 24, 25, 26, 27]
    assert got["fb_damped"] == 28
    old = chunklog.parse_sendcounts(OLD + "\n")
    assert old["fb_hold"] is None and old["fb_widen"] is None, "not printed is not 0"
    cut = LINE.rsplit(" fb_hold", 1)[0]
    got_cut = chunklog.parse_sendcounts(cut + "\n")
    assert got_cut["over_ms"] == 11 and got_cut["fb_hold"] is None, "a sender before this slice prints the line without them"


def test_the_backlog_histogram_is_read_and_a_line_without_it_says_none():
    got = chunklog.parse_sendcounts(LINE + "\n")
    assert [got[k] for k in ("fb_bl0", "fb_bl1", "fb_bl2", "fb_bl3")] == [31, 32, 33, 34]
    cut = LINE.rsplit(" fb_bl0", 1)[0]
    got_cut = chunklog.parse_sendcounts(cut + "\n")
    assert got_cut["fb_damped"] == 28 and got_cut["fb_bl0"] is None, "a sender before the histogram: not printed is not 0"
    half = chunklog.parse_sendcounts(LINE.rsplit(" fb_bl3", 1)[0] + "\n")
    assert half is None or half["fb_bl0"] is None, "a half histogram is not a histogram"
