"""#3555: the shadow gate -- was a slow drive the limit, or did it wait for the sender (`server/brain/limitgate.py`)."""
import json

from server import db
from server.brain import limitgate


def test_the_verdict_follows_the_first_pass_util_and_never_invents_one():
    assert limitgate.judge(100) == limitgate.DRIVE_LIMITED and limitgate.judge(90) == limitgate.DRIVE_LIMITED
    assert limitgate.judge(40) == limitgate.SENDER_LIMITED and limitgate.judge(0) == limitgate.SENDER_LIMITED
    for unread in (None, True, "80", -1, 101):
        assert limitgate.judge(unread) == limitgate.UNMEASURED, unread


def _conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
              " opened_by, created_at, last_join_at, started_at) VALUES ('ses_1', 'grp_CLONERS', 'img', 'p', 1, 300,"
              " 'running', 't', ?, 0, ?)", (db.now_iso(), db.now_iso()))
    return c


def _senses(conn, util):
    conn.execute("INSERT INTO wave_senses (session_id, mac, at, senses_json) VALUES (?,?,?,?)",
                 ("ses_1", "aa:bb:cc:dd:ee:ff", "2026-12-01T00:00:00Z",
                  json.dumps({"disks": {"sda": {"util_first_max": util}, "sdb": None}})))


def test_a_slow_sample_is_recorded_in_shadow_with_the_util_it_was_judged_by(tmp_path):
    conn = _conn(tmp_path)
    _senses(conn, 35)
    limitgate.note(conn, "ses_1", "K8", [("SN1", "aa:bb:cc:dd:ee:ff", "sda", 30_000_000, 100_000_000)])
    row = conn.execute("SELECT mode, rule, point, action, verdict, reason, evidence_json FROM brain_decisions").fetchone()
    assert (row["mode"], row["point"], row["verdict"], row["reason"]) == ("shadow", "#3555", "UNLEARNED", "sender_limited")
    ev = json.loads(row["evidence_json"])[0]
    assert ev["util_first_max"] == 35 and ev["serial"] == "SN1" and ev["busy_threshold"] == limitgate.UTIL_FIRST_BUSY


def test_a_drive_with_no_first_pass_util_is_unmeasured_not_idle(tmp_path):
    conn = _conn(tmp_path)
    _senses(conn, None)
    limitgate.note(conn, "ses_1", "K8", [("SN1", "aa:bb:cc:dd:ee:ff", "sda", 1, 2), ("SN2", "aa:bb:cc:dd:ee:ff", "sdb", 1, 2),
                                         ("SN3", "00:00:00:00:00:01", "sda", 1, 2)])
    reasons = [r["reason"] for r in conn.execute("SELECT reason FROM brain_decisions ORDER BY id")]
    assert reasons == ["unmeasured"] * 3


def test_closing_a_chunk_wave_notes_the_slow_drive_in_shadow_and_learns_the_same(tmp_path):
    """`record_wave` hands each slow sample to the gate: the 70% drive of ses_43eebdbc, judged by its first-pass util."""
    from server.rounds import chunk_rate, drive_rates
    conn = db.connect(tmp_path / "w.db")
    mac, aps, written, fp = "78:ac:c0:9b:11:c2", "SN-APS", 18_545_476_822, 1252.42
    drives = [{"serial": aps, "model": "APS", "mac": mac, "port": 1}]
    drive_rates.decide(conn, "ses_w", lambda: drives, "150m",
                       adjust=lambda chosen, wave: chunk_rate.adjust(conn, chosen, wave))
    chunk_rate.record(conn, "ses_w", {"chunks": 18441, "bytes": 18441 * 4 * 1024 * 1024, "first_pass_s": fp,
                                      "lost_chunks": 0, "away": 0, "cloners": 1, "repair_rounds": 1, "ended": "send_done",
                                      "stream_zbytes": written, "drives": {mac: {aps: int(written * 0.7)}}})
    conn.execute("INSERT INTO wave_senses (session_id, mac, at, senses_json) VALUES (?,?,?,?)",
                 ("ses_w", mac, "2026-12-01T00:00:00Z", json.dumps({"disks": {"sda": {"util_first_max": 97}}})))
    target = {"dev": "sda", "state": "done", "serial": aps, "bytes_written": written,
              "first_moved_at": "2026-11-14T19:54:09+00:00", "moved_at": "2026-11-14T20:27:27+00:00"}
    assert drive_rates.record_wave(conn, "ses_w", [{"mac": mac, "targets_json": json.dumps([target])}]) == 1
    (learned,) = conn.execute("SELECT rate_bps FROM drive_rates").fetchall()
    assert learned["rate_bps"] == int(written * 0.7 / fp)                 # the learning is what it was before the gate
    (row,) = conn.execute("SELECT mode, verdict, reason FROM brain_decisions WHERE point = '#3555'").fetchall()
    assert (row["mode"], row["verdict"], row["reason"]) == ("shadow", "LEARNED", "drive_limited")
