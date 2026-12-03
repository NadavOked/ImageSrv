"""#3567: the inner part of the ETA (`server/brain/etasmooth.py`): the EMA, the history key, the blend and the range."""
import pytest

from server.brain import etasmooth as e


def test_the_ema_follows_a_steady_rate_and_ignores_a_missing_sample():
    ema = e.RateEma()
    assert ema.update(None) is None, "no sample yet: not 0"
    assert ema.update(100) == 100
    assert ema.update(110) == pytest.approx(103)
    assert ema.update(None) == pytest.approx(103) and ema.update(0) == pytest.approx(103) and ema.update(True) == pytest.approx(103)


def test_a_sharp_change_restarts_the_estimate_and_is_counted():
    ema = e.RateEma()
    ema.update(100)
    assert ema.update(250) == 250 and ema.resets == 1, "over 2x: a different regime, not noise to average"
    assert ema.update(100) == 100 and ema.resets == 2
    assert ema.update(105) == pytest.approx(101.5) and ema.resets == 2


def test_the_history_key_needs_both_and_normalises_the_model():
    assert e.history_key("img_1", "  HP  EliteDesk 800 ") == ("img_1", "hp elitedesk 800")
    assert e.history_key("img_1", None) is None and e.history_key("", "x") is None and e.history_key(None, "x") is None


def test_the_blend_moves_from_history_to_the_live_rate_and_never_invents():
    assert e.blend(100, 200, 0) == 100 and e.blend(100, 200, 0.25) == pytest.approx(150) and e.blend(100, 200, 0.5) == 200
    assert e.blend(100, 200, 0.9) == 200, "past LIVE_FULL_AT the live rate alone"
    assert e.blend(None, 200, 0) == 200 and e.blend(100, None, 0.9) == 100
    assert e.blend(None, None, 0.5) is None and e.blend(0, -1, 0.5) is None


def test_the_range_needs_a_spread_and_orders_fast_before_slow():
    assert e.seconds_range(1000, [100, 100]) is None, "two points are not a spread"
    assert e.seconds_range(None, [1, 2, 3]) is None
    fast, slow = e.seconds_range(1000, [50, 100, 100, 100, 200])
    assert fast == pytest.approx(5) and slow == pytest.approx(20) and fast < slow


# --- the shadow wiring: the room's drawer list notes the smoothed ETA beside the shown one ---------------------------

def _shadow_rows(conn):
    import json
    return [json.loads(r["evidence_json"])[0] for r in conn.execute(
        "SELECT evidence_json FROM brain_decisions WHERE point = '#3567' ORDER BY id")]


def _room_with_writing_drawer(tmp_path, rate):
    import json
    from server import db
    from server.rounds import room
    conn = db.connect(tmp_path / "e.db")
    mac = "aa:bb:cc:00:00:31"
    db.net_seen(conn, mac, "10.0.0.7", disks_json=json.dumps([{"dev": "sda", "serial": "S1", "port": 1}]))
    target = {"dev": "sda", "state": "writing", "serial": "S1", "recent_bps": rate, "rate_at": db.now_iso(),
              "bytes_written": 1_000_000_000, "bytes_total": 11_000_000_000, "first_moved_at": "2026-12-01T00:00:00+00:00"}
    member = {"session_id": "ses_eta", "targets_json": json.dumps([target])}
    return conn, lambda: room.drawer_list(conn, mac, set(), member, started_at="2026-12-01T00:00:00+00:00")


def test_the_drawer_list_notes_the_ema_eta_in_shadow_and_the_shown_eta_is_untouched(tmp_path):
    e._book.clear()
    conn, draw = _room_with_writing_drawer(tmp_path, 100_000_000)
    first = draw()[0]
    (row,) = _shadow_rows(conn)
    assert row["ema_bps"] == 100_000_000 and row["ema_eta_s"] == 100 and row["window_bps"] == 100_000_000
    assert row["shown_eta_s"] == first["eta_s"], "what the operator sees is what it was"
    mode = conn.execute("SELECT mode FROM brain_decisions WHERE point = '#3567'").fetchone()["mode"]
    assert mode == "shadow"
    draw()
    assert len(_shadow_rows(conn)) == 1, "one row per drawer per NOTE_EVERY_S, not one per poll"


def test_a_drawer_without_a_rate_notes_nothing(tmp_path):
    e._book.clear()
    conn, draw = _room_with_writing_drawer(tmp_path, None)
    assert draw()[0]["eta_s"] is None and _shadow_rows(conn) == []
