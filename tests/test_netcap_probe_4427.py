"""#4427 (הכרעת נדב 01/12): בדיקת קיבולת רשת של 10 שניות לפני גל, רק לנתיב שאין עליו הוכחה. הפרוסה הזו: ההחלטה, בצל.

הבדיקה עצמה (שולח, מקלט בסוכן, תוצאה שנכנסת כהוכחה) עוד לא רצה. מה שנבדק כאן: `netcap.probe_paths` בוחר רק נתיב בלי הוכחה
(כרטיס או משכפל, לא דיסק הספרייה), `netcap.shadow` רושם את זה בראיה של `K8`/`WAVE_NETCAP` בלי לשנות את הקצב, ו"לא נקרא" אינו
"לא נדרש" (עיקרון 5). המשך 10 ש' הוא ספ בקטלוג עם מקור ותאריך.

**בקרה שלילית:** `server/brain/netcap.py` חוזר לבסיס -- `probe_paths`/`PROBE_SECONDS` חסרים וכל הטסטים נופלים.
"""

from __future__ import annotations

import json
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from server import db
from server.brain import memory, netcap
from server.rounds import chunk_rate, drive_rates

MB = 10 ** 6
A, B = "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02"
LOSS = chunk_rate.LOSS_PERMILLE
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _clean_wave(conn, sid, *, macs=(A,), asked=300 * MB):
    sample = {"asked_bps": asked, "sent_bps": asked, "loss_permille": 0.0, "teaches": True, "skip": None,
              "first_pass_s": 100.0, "paced_ms": {"wire": 0, "disk": 0}}
    decision = {"max_bitrate": f"{asked // MB}m", "basis": "chunk_hold", "link": {"interface": "eth0"},
                "roster": [{"mac": m, "serial": f"S{n}", "port": n} for n, m in enumerate(macs)]}
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream) VALUES (?,?,?,?)",
                 (sid, json.dumps(decision), NOW.isoformat(timespec="seconds"),
                  json.dumps({"chunk": sample, "ended": "send_done"})))
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, basis) VALUES ('wave', ?, ?, '{}', 'ok')",
                 (sid, NOW.isoformat()))
    conn.commit()


def _row(conn, sid):
    (row,) = [r for r in memory.decisions(conn, rule="K8", limit=50)
              if r["action"] == netcap.ACTION and r["round_id"] == sid]
    return row


def _probe_evidence(row) -> str:
    (line,) = [e for e in row["evidence"] if isinstance(e, str) and e.startswith("probe=")]
    return line


def test_ten_seconds_is_the_decided_duration():
    assert netcap.PROBE_SECONDS == 10


def test_a_path_without_proof_is_probed_and_a_proven_one_is_not(conn):
    _clean_wave(conn, "w1", macs=(A,))                                  # A and the card are proven; B never was in a wave
    caps = netcap.learn(conn, "eth0", [A, B], LOSS)
    assert netcap.probe_paths(caps) == [f"cloner:{B}"]


def test_nothing_proven_probes_the_card_and_every_cloner_sorted(conn):
    caps = netcap.learn(conn, "eth0", [B, A], LOSS)
    assert netcap.probe_paths(caps) == ["card:eth0", f"cloner:{A}", f"cloner:{B}"]


def test_everything_proven_needs_no_probe(conn):
    _clean_wave(conn, "w1", macs=(A, B))
    assert netcap.probe_paths(netcap.learn(conn, "eth0", [A, B], LOSS)) == []


def test_the_server_disk_ceiling_is_not_a_network_path():
    caps = {"server:sdb": {"path": "server:sdb", "bps": None}, "card:eth0": {"path": "card:eth0", "bps": 9 * MB}}
    assert netcap.probe_paths(caps) == []


def _now_wave(conn, sid="ses_now"):
    drives = [{"serial": "S0", "model": "SAMSUNG MZ7LN256", "mac": A, "port": 1}]
    bits = drive_rates.parse_bitrate(drive_rates.decide(conn, sid, lambda: drives, None))
    decision = drive_rates.decision(conn, sid)
    decision["link"] = {"interface": "eth0"}
    conn.execute("UPDATE wave_rates SET decision = ? WHERE session_id = ?", (json.dumps(decision), sid))
    conn.commit()
    return bits


def test_the_wave_start_records_that_a_probe_would_be_needed_and_the_rate_does_not_change(conn):
    bits = _now_wave(conn)
    got = chunk_rate.start(conn, "ses_now", bits, {}, now=NOW.timestamp())
    assert got == bits, "shadow: the rate of the wave is the rate it would be without the probe"
    row = _row(conn, "ses_now")
    assert row["mode"] == "shadow"
    assert _probe_evidence(row) == f"probe=NEEDED secs=10 paths=card:eth0,cloner:{A}"
    assert "10" in row["reason"] and "בדיקת קיבולת" in row["reason"]


def test_a_wave_whose_paths_are_all_proven_records_not_needed(conn):
    bits = _now_wave(conn)
    _clean_wave(conn, "w1", macs=(A,), asked=bits + 100 * MB)
    chunk_rate.start(conn, "ses_now", bits, {}, now=NOW.timestamp())
    row = _row(conn, "ses_now")
    assert _probe_evidence(row) == "probe=NOT_NEEDED secs=10"
    assert "בדיקת קיבולת" not in row["reason"]


def test_no_paths_at_all_is_unmeasured_not_not_needed(conn):
    """כרטיס לא נקרא ואין משכפלים: אין מה לומר על הרשת, וזה אינו "לא נדרש" (עיקרון 5)."""
    netcap.shadow(conn, "ses_x", {}, 300 * MB, LOSS)
    assert _probe_evidence(_row(conn, "ses_x")) == "probe=unmeasured secs=10"


def test_the_catalog_has_the_threshold_with_source_and_date():
    root = Path(__file__).resolve().parents[1]
    with (root / "server" / "brain" / "catalog.toml").open("rb") as f:
        items = {i["id"]: i for i in tomllib.load(f)["item"]}
    item = items["T-NETCAP-PROBE-S"]
    assert item["symbol"] == "PROBE_SECONDS" and item["source"] == "measured" and item["date"] == "2026-12-01"
    assert "T-NETCAP-PROBE-S" in items["K8"]["uses"]
