"""#4658: the counters a chunk-engine drawer reports, and the rate and ETA the server makes of them, are the data
stream's (what the screen shows), not the compressed bytes that stood still for minutes while the disk wrote.

Nadav 03/12 ("one main bar and one time for the whole disk"), decided again 10/12: the cloner reports the STREAM bytes,
null when it has none (never 0), and `docs/architecture/interfaces.md` says so. `bytes_written` stays (one field added,
none removed): the compressed bytes of what is durable.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from native import requires_native
from test_chunk_stream_progress_3070 import _run

jq = requires_native("jq", "bash", why="the agent report is built with jq and sh")


def _target(tmp, *, feed=True, total=None, stream=None):
    t = tmp / "run" / "targets" / "sda"
    t.mkdir(parents=True, exist_ok=True)
    if feed:
        (t / "feed.bytes").write_text("123\n", newline="\n")
    if total is not None:
        (t / "stream_total").write_text(f"{total}\n", newline="\n")
    if stream is not None:
        (t / "stream.3").write_text(f"{stream}\n", newline="\n")


@jq
def test_the_agent_reports_the_stream_pair_of_a_chunk_drawer(tmp_path):
    _target(tmp_path, total=1000, stream=107)
    out = _run(tmp_path, 'stream_json sda').stdout
    assert json.loads("{" + out.lstrip(",") + "}") == {"stream_bytes_written": 107, "stream_bytes_total": 1000}


@jq
def test_a_chunk_drawer_that_does_not_measure_reports_null_never_zero(tmp_path):
    _target(tmp_path)                                        # fed by the chunk engine, but no total
    out = _run(tmp_path, 'stream_json sda').stdout
    assert json.loads("{" + out.lstrip(",") + "}") == {"stream_bytes_written": None, "stream_bytes_total": None}


@jq
def test_a_drawer_the_chunk_engine_does_not_feed_reports_nothing(tmp_path):
    _target(tmp_path, feed=False, total=1000, stream=107)
    assert _run(tmp_path, 'stream_json sda').stdout.strip() == ""


# --- the server ---------------------------------------------------------------------------------

pytest.importorskip("fastapi")

from server.agent import reports  # noqa: E402
from server.rounds import room as room_mod  # noqa: E402

GB = 1_000_000_000
T0 = "2026-09-19T10:00:00+00:00"


def _ago(seconds: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="seconds")


def test_the_counters_are_the_streams_when_the_key_is_there_and_none_when_it_is_null():
    both = {"bytes_written": 3, "bytes_total": 90, "stream_bytes_written": 40, "stream_bytes_total": 100}
    assert reports.rate_counters(both) == (40, 100)
    assert reports.rate_counters({"bytes_written": 3, "bytes_total": 90}) == (3, 90)        # another engine: as before
    for bad in (None, True, -1, "40"):
        assert reports.rate_counters({**both, "stream_bytes_written": bad}) is None
    assert reports.rate_counters({**both, "stream_bytes_total": None}) is None


def test_a_standing_compressed_counter_does_not_stop_the_rate_while_the_stream_moves():
    """D25 (20:51-20:53): the compressed counter stood for minutes, the rate went and the ETA with it. The stream moves."""
    before = {"dev": "sda", "bytes_written": 16_379_537_197, "stream_bytes_written": 20 * GB, "rate_unit": "stream",
              "rate_at": _ago(12), "rate_bytes": 20 * GB}
    now = {"dev": "sda", "state": "writing", "bytes_written": 16_379_537_197, "bytes_total": 17_846_519_259,
           "stream_bytes_written": 21 * GB, "stream_bytes_total": 77 * GB}
    stamped = reports._stamp_window(before, now)
    assert 70_000_000 < stamped["recent_bps"] < 100_000_000, stamped      # 1 GB in ~12 s
    pace = room_mod._pace({**stamped, "moved_at": _ago(1), "first_moved_at": _ago(300)}, T0)
    assert pace["rate_bps"] == stamped["recent_bps"]
    assert pace["eta_s"] is not None and pace["eta_s"] > 0                # the ETA is of the 56 GB left of the stream


def test_a_stream_counter_that_is_null_is_no_rate_and_no_eta():
    stamped = reports._stamp_window(None, {"dev": "sda", "state": "writing", "bytes_written": 5 * GB,
                                           "bytes_total": 15 * GB, "stream_bytes_written": None,
                                           "stream_bytes_total": None})
    assert "recent_bps" not in stamped and "rate_at" not in stamped
    assert room_mod._pace({**stamped, "moved_at": _ago(1), "recent_bps": 50_000_000, "rate_at": _ago(2)}, T0) == {
        "rate_bps": None, "eta_s": None}


def test_a_window_never_mixes_the_two_counters():
    """An older report counted the compressed bytes; the first stream report must not be measured against them."""
    before = {"dev": "sda", "bytes_written": 30 * GB, "rate_at": _ago(20), "rate_bytes": 30 * GB}
    stamped = reports._stamp_window(before, {"dev": "sda", "bytes_written": 31 * GB, "stream_bytes_written": 2 * GB,
                                             "stream_bytes_total": 77 * GB})
    assert "recent_bps" not in stamped and stamped["rate_bytes"] == 2 * GB and stamped["rate_unit"] == "stream"


def test_a_report_without_the_stream_keys_is_measured_exactly_as_before():
    before = {"dev": "sda", "bytes_written": 1 * GB, "rate_at": _ago(20), "rate_bytes": 1 * GB}
    stamped = reports._stamp_window(before, {"dev": "sda", "bytes_written": 2 * GB, "bytes_total": 10 * GB})
    assert 40_000_000 < stamped["recent_bps"] < 60_000_000 and "rate_unit" not in stamped
