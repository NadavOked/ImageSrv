"""#3567: the history of a drawer's write rate by image and disk model (`server/brain/etahistory.py`), and its place in the
shadow row of the ETA.

Nothing is stored for it: the rates are the `drive_rates` rows (#447) of finished waves, the image is in `sessions`.
What these tests hold: the key is image AND model (normalised: case and spaces); another image or another model is never
lent; the running wave and a rate of 0 are not history; the newest `limit` only; no history is `[]`/`None`, never 0;
`forecast` mixes history with the live rate by `etasmooth.blend` and gives a range only from three past rates; and the
room's shadow row carries all of it while what the operator sees stays as it was.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import etahistory as h, etasmooth


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "h.db")
    c.execute("PRAGMA foreign_keys = OFF")
    return c


def wave(conn, sid, image, rows):
    """A finished wave: its session (with the image) and one `drive_rates` row per (serial, model, rate)."""
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
                 " created_at, last_join_at) VALUES (?, 'g', ?, 'p', 1, 1, 'closed', 'u', '2026-11-01T00:00:00+00:00', 0)",
                 (sid, image))
    for serial, model, rate in rows:
        conn.execute("INSERT INTO drive_rates (serial, model, session_id, rate_bps, cap_bps, bytes, seconds, at)"
                     " VALUES (?, ?, ?, ?, 0, 1, 1, '2026-11-01T00:00:00+00:00')", (serial, model, sid, rate))
    conn.commit()


def test_the_history_is_the_image_and_the_model_and_nothing_else(conn):
    wave(conn, "w1", "img_a", [("S1", "WDC  WD10", 100), ("S2", "Other", 900)])
    wave(conn, "w2", "img_b", [("S1", "WDC WD10", 500)])                       # another image
    wave(conn, "w3", "img_a", [("S3", "wdc wd10", 120)])                       # the same model, spelled differently
    assert h.rates(conn, "img_a", "WDC WD10") == [120, 100], "newest first, both spellings, only this image"
    assert h.rates(conn, "img_a", "Other") == [900]
    assert h.rates(conn, "img_b", "Other") == []


def test_what_cannot_be_keyed_has_no_history_and_is_not_zero(conn):
    wave(conn, "w1", "img_a", [("S1", "M", 100)])
    assert h.rates(conn, "img_a", None) == [] and h.rates(conn, None, "M") == [] and h.rates(conn, "", "M") == []


def test_the_running_wave_and_a_zero_rate_are_not_history(conn):
    wave(conn, "w1", "img_a", [("S1", "M", 100)])
    wave(conn, "w2", "img_a", [("S1", "M", 777)])
    wave(conn, "w3", "img_a", [("S1", "M", 0)])
    assert h.rates(conn, "img_a", "M", not_session="w2") == [100]


def test_only_the_newest_waves_up_to_the_limit(conn):
    for k in range(5):
        wave(conn, f"w{k}", "img_a", [("S1", "M", 100 + k)])
    assert h.rates(conn, "img_a", "M", limit=3) == [104, 103, 102]
    assert len(h.rates(conn, "img_a", "M")) == 5 and h.HISTORY_WAVES >= 5


def test_forecast_without_history_gives_the_live_rate_and_no_range():
    f = h.forecast([], 200.0, 1000, 0.1)
    assert f["history_n"] == 0 and f["history_bps"] is None and f["range_s"] is None
    assert f["blend_bps"] == 200 and f["blend_eta_s"] == 5, "the live rate alone, never an invented history"


def test_forecast_mixes_history_with_the_live_rate_as_the_wave_grows():
    young = h.forecast([100, 100, 100], 200.0, 1000, 0.0)
    old = h.forecast([100, 100, 100], 200.0, 1000, 0.5)
    assert young["blend_bps"] == 100 and old["blend_bps"] == 200 and young["history_bps"] == 100
    assert young["blend_eta_s"] == 10 and old["blend_eta_s"] == 5


def test_the_range_needs_three_past_rates_and_orders_fast_before_slow():
    assert h.forecast([100, 100], 100.0, 1000, 0.1)["range_s"] is None
    fast, slow = h.forecast([50, 100, 100, 100, 200], 100.0, 1000, 0.1)["range_s"]
    assert fast == 5 and slow == 20


def test_nothing_to_finish_gives_no_eta(conn):
    f = h.forecast([100, 100, 100], 200.0, None, 0.5)
    assert f["blend_eta_s"] is None and f["range_s"] is None and f["blend_bps"] == 200


# --- the shadow row of the room carries the history ---------------------------------------------------------------------


def test_the_shadow_row_carries_the_history_of_this_image_and_model(conn):
    etasmooth._book.clear()
    wave(conn, "ses_eta", "img_a", [])                                         # the running wave: its own row is not history
    for k, rate in enumerate((50_000_000, 100_000_000, 100_000_000, 100_000_000, 200_000_000)):
        wave(conn, f"old{k}", "img_a", [("S1", "WDC WD10", rate)])
    wave(conn, "other", "img_b", [("S1", "WDC WD10", 1)])
    target = {"recent_bps": 100_000_000, "bytes_written": 1_000_000_000, "bytes_total": 11_000_000_000}
    etasmooth.watch(conn, "ses_eta", "aa:bb:cc:00:00:31", "sda", target, 90, now=1000.0, model="WDC  WD10")
    (row,) = [json.loads(r["evidence_json"])[0] for r in conn.execute(
        "SELECT evidence_json FROM brain_decisions WHERE point = '#3567'")]
    assert row["history_n"] == 5 and row["history_bps"] == 100_000_000 and row["model"] == "WDC  WD10"
    assert row["ema_bps"] == 100_000_000 and row["range_s"] == [50, 200], "10 GB left at 200 / 100 / 50 MB/s"
    assert row["blend_bps"] == 100_000_000 and row["blend_eta_s"] == 100 and row["shown_eta_s"] == 90


def test_a_drawer_with_no_known_model_notes_the_ema_and_an_empty_history(conn):
    etasmooth._book.clear()
    target = {"recent_bps": 100_000_000, "bytes_written": 1_000_000_000, "bytes_total": 11_000_000_000}
    etasmooth.watch(conn, "ses_x", "aa:bb:cc:00:00:32", "sda", target, None, now=1000.0, model=None)
    (row,) = [json.loads(r["evidence_json"])[0] for r in conn.execute(
        "SELECT evidence_json FROM brain_decisions WHERE point = '#3567'")]
    assert row["history_n"] == 0 and row["history_bps"] is None and row["range_s"] is None and row["ema_eta_s"] == 100
