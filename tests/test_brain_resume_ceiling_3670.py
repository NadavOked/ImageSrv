"""#3670 (K11, A32): the brain compares each partition's PREDICTED read-back with the ceiling it gave the agent.

The gap (Zeus 18/11, PR #3694): `decide` weighed the read-back against the write, but never against the ceiling
(`bytes / (10 MB/s) + 60 s`). A disk reading just under 10 MB/s got "resume", the agent cut the read-back at the ceiling,
and the partition was written from the start -- the decision was not the one carried out. Now a partition whose predicted
read-back is over its ceiling leaves the calculation: no read-back, no credit from the ledger (it is written whole), and
the reason and the evidence (`over_ceiling=3`) say which. If every partition is over, the verdict is RESTART, by name.

The numbers: a 3000-chunk partition (12.58 GB) at 9 MB/s predicts 1399 s against a ceiling of 1318 s; at 10 MB/s, 1259 s.
The write pace is ~3.8 MB/s (2702 chunks in 3000 s), so the old rule said RESUME (1733 s against 3333 s of rewriting).

**Negative control:** `server/brain/resume.py` back to the base -- the 9 MB/s case answers "resume" again.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import memory, resume

from test_brain_resume_2528 import MAC, conn   # noqa: F401 -- conn is a fixture
from test_chunk_ledger_2533 import SIZE, rec

CHUNK = 4 << 20
BIG = {"partitions": [{"index": 3, "index_xxh64": "a" * 16, "readback_chunks": 3000},
                      {"index": 1, "index_xxh64": "b" * 16, "readback_chunks": 2}]}
ONLY_BIG = {"partitions": [BIG["partitions"][0]]}
TOTAL_BYTES = 3002 * CHUNK


def _interrupted(conn, manifest, durable):
    conn.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'room', 'cloner')")
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state,"
                 " opened_by, created_at, last_join_at, started_at) VALUES ('ses_1', 'g', 'img_aaaaaa', 'ROOM', 1, 1,"
                 " 'running', 'x', 'now', 0, '2026-11-14T10:00:00+00:00')")
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)",
                 (MAC, f'[{{"dev": "sda", "serial": "S1", "size_bytes": {SIZE}}}]'))
    conn.commit()
    rec(conn, durable, manifest=manifest)
    conn.execute("UPDATE chunk_ledger SET updated_at = '2026-11-14T10:50:00+00:00'")    # 3000 s after the wave began
    conn.commit()
    resume.snapshot(conn, {"id": "room_1", "image_id": "img_aaaaaa"}, [MAC])


def _ask(conn, manifest, read_mbps):
    return resume.answer(conn, session_id="ses_2", image_id="img_aaaaaa", manifest=manifest,
                         targets=[{"dev": "sda", "serial": "S1", "size_bytes": SIZE,
                                   "read_mbps": read_mbps, "read_bytes": None if read_mbps is None else TOTAL_BYTES}])[0]


def _both(conn):
    _interrupted(conn, BIG, [{"part": 3, "ranges": [[0, 2699]]}, {"part": 1, "ranges": [[0, 1]]}])


def _evidence(conn):
    return memory.decisions(conn, rule="K11")[0]["evidence"]


def test_a_partition_whose_predicted_readback_is_over_its_ceiling_is_not_resumed(conn):
    _both(conn)
    got = _ask(conn, BIG, 9)
    assert got["verdict"] == "restart", got
    assert "מחיצות 3 עוברת את התקרה" in got["reason"] and "הן נכתבות מההתחלה" in got["reason"], got["reason"]
    assert "over_ceiling=3" in _evidence(conn)


def test_at_the_ceiling_speed_the_same_disk_resumes_and_says_nothing_about_a_ceiling(conn):
    _both(conn)
    got = _ask(conn, BIG, 10)
    assert got["verdict"] == "resume", got
    assert "התקרה" not in got["reason"] and not any(e.startswith("over_ceiling") for e in _evidence(conn))


def test_when_every_partition_is_over_the_ceiling_the_verdict_is_restart_by_name(conn):
    _interrupted(conn, ONLY_BIG, [{"part": 3, "ranges": [[0, 2699]]}])
    got = _ask(conn, ONLY_BIG, 9)
    assert got["verdict"] == "restart" and got["reason"].startswith("להתחיל מחדש") and "מחיצות 3" in got["reason"], got
    assert "over_ceiling=3" in _evidence(conn)


def test_a_read_that_was_not_measured_is_still_not_measured_not_over_the_ceiling(conn):
    _both(conn)
    got = _ask(conn, BIG, None)
    assert got["verdict"] == "restart" and "זמן הקריאה החוזרת לא נמדד" in got["reason"], got
    assert "התקרה" not in got["reason"]


@pytest.mark.parametrize("mbps, size, over", [
    (9, 3000 * CHUNK, True), (10, 3000 * CHUNK, False), (1, 100 * CHUNK, True), (9, 2 * CHUNK, False),
    (None, 3000 * CHUNK, False), (0, 3000 * CHUNK, False), (True, 3000 * CHUNK, False),
])
def test_over_ceiling_is_the_agents_own_formula_and_never_guesses_a_missing_rate(mbps, size, over):
    assert (resume.over_ceiling({3: size}, mbps) == [3]) is over
