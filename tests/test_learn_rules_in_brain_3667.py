"""#3667 (S40): the thresholds of the six learning checks are the brain's; `server/learn/` asks and executes.

Boot-step regression (LR15), loss jump (LR16), slow model (LR7), the library disk (LR20) and its cap, and the wiring advice
(LR9) decide through `server.brain.learnrules`. Changing a number there moves the learner (the tests patch the brain's
number, not the learner's), and each action that ran (a slow boot step, a wave the library disk held back) leaves a shadow
row saying why. Nothing the operator sees changes: the journal lines and the health rows are the ones the older tests
(`test_learning_2028`, `test_chunk_netloss_3164`, `test_server_cap_3464`) already check.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import learnrules, memory, veto
from server.learn import boot, models, netloss, server_cap, server_io, wiring

from test_chunk_netloss_3164 import _assess, _base, _wave

MAC = "78:ac:c0:9b:11:c2"


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "imagesrv.db")
    c.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '02', 'grp_CLONERS', 'x')", (MAC,))
    c.commit()
    yield c
    veto.forget()


def test_the_pure_comparisons_are_the_brains():
    assert learnrules.boot_slow(10.0, 5.0) and not learnrules.boot_slow(9.9, 5.0), "2x the baseline"
    assert not learnrules.boot_slow(1.2, 0.5), "2x but under 3 s more: the network's noise"
    assert learnrules.net_jumped(3.1, 1.0) and not learnrules.net_jumped(2.9, 1.0)
    assert not learnrules.net_jumped(0.9, 0.0), "a zero baseline and under the floor of one chunk per GB"
    at = learnrules.NET_JUMP_PERMILLE
    assert learnrules.first_pass_jumped(at + 1) and not learnrules.first_pass_jumped(at)
    assert not learnrules.first_pass_jumped(None), "not measured is not a jump"
    assert learnrules.model_slow(69, 100) and not learnrules.model_slow(70, 100)
    assert learnrules.disk_bound(0.2, 10.0) and not learnrules.disk_bound(0.19, 10.0) and not learnrules.disk_bound(0.9, 9.9)
    assert not learnrules.disk_bound(None, 50.0) and not learnrules.disk_bound(0.9, None), "one counter missing"
    assert learnrules.disk_saturated(0.9) and not learnrules.disk_saturated(0.89)
    assert not learnrules.disk_saturated(True) and not learnrules.disk_saturated(None) and not learnrules.disk_saturated("1")
    assert learnrules.wiring_enough(2, 5) and not learnrules.wiring_enough(1, 5) and not learnrules.wiring_enough(2, 4)


def test_the_learners_export_the_brains_numbers():
    assert (boot.FACTOR, boot.MIN_DELTA_S) == (learnrules.BOOT_FACTOR, learnrules.BOOT_MIN_DELTA_S)
    assert (netloss.JUMP, netloss.CHUNK_FLOOR_PER_GB, netloss.NET_JUMP_PERMILLE) == \
        (learnrules.NET_JUMP, learnrules.CHUNK_FLOOR_PER_GB, learnrules.NET_JUMP_PERMILLE)
    assert models.SLOW_RATIO == learnrules.MODEL_SLOW_RATIO
    assert (server_io.SERVER_DISK_UTIL, server_io.SERVER_DISK_AWAIT_MS) == (learnrules.SERVER_DISK_UTIL, learnrules.SERVER_DISK_AWAIT_MS)
    assert server_cap.SATURATED_UTIL == learnrules.SATURATED_UTIL
    assert (wiring.MIN_MACHINES, wiring.MIN_WAVES) == (learnrules.WIRING_MIN_MACHINES, learnrules.WIRING_MIN_WAVES)


# --- LR15: the boot step ---------------------------------------------------------------------------------------------

def _boot_rows(conn, *seconds):
    for s in seconds:
        conn.execute("INSERT INTO boot_step_times (mac, step, seconds, version, at) VALUES (?, 'kernel', ?, 'v', ?)",
                     (MAC, s, db.now_iso()))
    conn.commit()


def test_a_changed_brain_threshold_moves_the_boot_regression(conn, monkeypatch):
    _boot_rows(conn, 5.0, 5.0, 5.0, 12.0)                    # the last is the newest: 12 s against a baseline of 5 s
    assert boot.regression(conn, MAC, "kernel")["slow"] is True
    monkeypatch.setattr(learnrules, "BOOT_FACTOR", 3)
    assert boot.regression(conn, MAC, "kernel")["slow"] is False, "2.4x: slow at 2x, not at 3x"
    monkeypatch.setattr(learnrules, "BOOT_FACTOR", 2)
    monkeypatch.setattr(learnrules, "BOOT_MIN_DELTA_S", 8.0)
    assert boot.regression(conn, MAC, "kernel")["slow"] is False, "7 s over the baseline: slow at 3 s, not at 8 s"


def test_a_slow_boot_step_is_journalled_and_leaves_a_shadow_row(conn):
    _boot_rows(conn, 5.0, 5.0, 5.0, 12.0)
    boot.after_record(conn, MAC, "kernel", 12.0)
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'boot_step_slow'").fetchone()[0] == 1
    (row,) = memory.decisions(conn, rule=learnrules.RULE_BOOT, limit=8)
    assert (row["action"], row["verdict"], row["mode"]) == (learnrules.BOOT_SLOW, "SLOW", "shadow")
    assert row["entity_key"] == MAC and "step=kernel" in str(row["evidence"]) and "baseline=5.0" in str(row["evidence"]) and row["outcome"]


def test_a_boot_step_that_is_not_slow_leaves_no_row_and_off_records_nothing(conn):
    _boot_rows(conn, 5.0, 5.0, 5.0, 6.0)
    boot.after_record(conn, MAC, "kernel", 6.0)
    assert memory.decisions(conn, rule=learnrules.RULE_BOOT, limit=8) == []
    _boot_rows(conn, 20.0)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('brain_veto_mode', 'off')")
    conn.commit()
    veto.forget()
    boot.after_record(conn, MAC, "kernel", 20.0)
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'boot_step_slow'").fetchone()[0] == 1, "the server still acts"
    assert memory.decisions(conn, rule=learnrules.RULE_BOOT, limit=8) == []


# --- LR16: the loss jump ---------------------------------------------------------------------------------------------

def test_a_changed_brain_threshold_moves_the_loss_jump(conn, monkeypatch):
    _base(conn)
    sid = _wave(conn, 9.0)
    assert _assess(conn, sid)["state"] == "jump"
    monkeypatch.setattr(learnrules, "NET_JUMP", 100)
    assert _assess(conn, sid)["state"] == "ok", "9 per GB: 72x the baseline, a jump at 3x and not at 100x"


def test_a_changed_brain_floor_over_the_net_gap_moves_the_jump(conn, monkeypatch):
    sid = _wave(conn, 9.0, gap=True, first_pass=640)
    assert _assess(conn, sid)["state"] == "jump"
    monkeypatch.setattr(learnrules, "NET_JUMP_PERMILLE", 900)
    assert _assess(conn, sid)["state"] == "net_gap"


# --- LR7, the cap and LR20: the disks --------------------------------------------------------------------------------

def test_a_changed_brain_ratio_moves_the_slow_model(conn, monkeypatch):
    for i, mbps in enumerate((200, 200, 200, 200)):
        conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES (?, ?, 'M1', ?, ?, ?)",
                     (f"ses_{i}", f"S{i}", MAC, mbps, db.now_iso()))
    conn.commit()
    assert models.judge(conn, "M1", "SX", 130)["slow"] is True, "130 against 200: under 70%"
    monkeypatch.setattr(learnrules, "MODEL_SLOW_RATIO", 0.5)
    assert models.judge(conn, "M1", "SX", 130)["slow"] is False


def test_a_changed_brain_number_moves_the_saturated_disk(monkeypatch):
    assert server_cap.saturated({"util": 0.95}) is True
    monkeypatch.setattr(learnrules, "SATURATED_UTIL", 0.99)
    assert server_cap.saturated({"util": 0.95}) is False


def _snap(at, ios_ms, io_ms):
    return {"at": at, "device": "sda", "read_sectors": 20_000_000 if at else 0, "write_sectors": 0, "io_ms": io_ms,
            "read_ios": 1000 if at else 0, "write_ios": 0, "ios_ms": ios_ms, "psi_some_us": 0, "psi_full_us": 0}


def test_a_changed_brain_threshold_moves_the_library_disk_verdict(monkeypatch):
    start, end = _snap(0, 0, 0), _snap(10, 20_000, 5_000)       # busy 50% of 10 s, 20 ms a request
    assert server_io.measure(start, end, 10)["basis"] == "server_disk"
    monkeypatch.setattr(learnrules, "SERVER_DISK_UTIL", 0.6)
    assert server_io.measure(start, end, 10)["basis"] == "ok"
    monkeypatch.setattr(learnrules, "SERVER_DISK_UTIL", 0.2)
    monkeypatch.setattr(learnrules, "SERVER_DISK_AWAIT_MS", 50.0)
    assert server_io.measure(start, end, 10)["basis"] == "ok"


def _wave_with_disk(conn, monkeypatch, ref):
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json) VALUES ('wave', ?, ?, ?)",
                 (ref, db.now_iso(), json.dumps(_snap(0, 0, 0))))
    conn.commit()
    monkeypatch.setattr(server_io, "snapshot", lambda root, proc=None: _snap(10, 20_000, 5_000))
    return server_io.end(conn, "wave", ref, "/lib", seconds=10)


def test_a_wave_the_library_disk_held_back_is_journalled_and_leaves_a_shadow_row(conn, monkeypatch):
    got = _wave_with_disk(conn, monkeypatch, "ses_w1")
    assert got["basis"] == "server_disk"
    assert conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'server_disk_slow'").fetchone()[0] == 1
    (row,) = memory.decisions(conn, rule=learnrules.RULE_DISK, limit=8)
    assert (row["action"], row["verdict"], row["mode"], row["entity_kind"], row["entity_key"]) == \
        (learnrules.DISK_BOUND, "BOUND", "shadow", "round", "ses_w1")
    assert "util=0.5" in str(row["evidence"]) and "await_ms=20.0" in str(row["evidence"]) and row["outcome"]


def test_a_wave_the_library_disk_did_not_hold_back_leaves_no_row(conn, monkeypatch):
    monkeypatch.setattr(learnrules, "SERVER_DISK_UTIL", 0.6)
    assert _wave_with_disk(conn, monkeypatch, "ses_w2")["basis"] == "ok"
    assert memory.decisions(conn, rule=learnrules.RULE_DISK, limit=8) == []
