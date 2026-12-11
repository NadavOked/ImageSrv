"""#4878: network loss does not teach a drive a lower rate (`rate = offered x (1 - loss)`).

LabRoot, 08/12/2026, Samsung MZ7LN256 (writes 220MB/s), netem on the UDP only, wave ses_9f7a5c39 at 492m: 0.02% UDP
loss made 39.6% of the chunks miss the first pass (`chunk_rate_recorded ... loss=396.21permille`), so the drive made
durable only 4,538,355,948 compressed bytes in 125.95 s -- 36.03MB/s against the 59.68MB/s the stream offered -- and
`drive_rates.record_wave` wrote that as the drive's rate (`drive_rates` row 348: rate_bps=36034060, cap_bps=59679332).
The guard `http_majority` is for more than half. Two such samples (`MIN_HELD_SAMPLES`) and `_limit_of` calls the drive
slow, though it never saw the chunks that were lost.

Since #4878 a sample under `KEEP_UP` x offered is not learned (`drives_unlearned`, reason `net_loss`, the journal and
`brain_decisions`, like `server_disk` of #3269) when ALL of this holds: the wave's loss was measured and above zero
(`chunk.loss_permille`: chunks that did not arrive and that the drive's own `skipped` does not explain), the receiver
did not skip chunks for this drive (`chunk.behind`), and the drive kept up with what arrived (`KEEP_UP` x offered x
(1 - loss)). Anything else teaches as before: not measured is not network (principle 5), and a drive that was slow on
top of the loss is still learned slow.

Not here: the next wave's own rate. 492m -> 369m -> 276m in the same runs is `chunk_down` (x0.75 on a loss above
`LOSS_PERMILLE`, `chunk_rate.next_rate`, `wave_rate ... basis=chunk_down` in the journal), not the drive memory.

**Negative control:** `server/rounds/drive_rates.py` back to the base (and `journal_he.py`, whose label this PR changes):
the 08/12 sample is learned (1 row, `drives_unlearned` is missing), and the three waves leave `_limit_of` calling the
drive slow. Nothing here sleeps.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.console import journal_he
from server.rounds import chunk_rate, drive_rates

MAC = "78:ac:c0:9b:11:c2"
SERIAL, MODEL = "naa.5002538d42a58a2c", "SAMSUNG MZ7LN256"
SECONDS = 125.95                          # `first_pass_s` of ses_9f7a5c39
OFFERED = 59_679_332                      # `cap_bps` of the drive_rates row: bytes/s the stream offered
ZBYTES = int(OFFERED * SECONDS)
TOOK = 4_538_355_948                      # `bytes` of that row: what the drive took from the first passes
CHUNKS = 10_000
LOST_396 = 3962                           # loss_permille 396.2 (the wave's 396.21)


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _wave(conn, sid: str) -> None:
    drive_rates.decide(conn, sid, lambda: [{"serial": SERIAL, "model": MODEL, "mac": MAC, "port": 1}], "492m")


def _send_done(conn, sid: str, took: int, *, lost, **extra) -> None:
    """What the engine says at `send_done` (`ChunkEngine.rate_outcome`), kept by `chunk_rate.record`."""
    outcome = {"chunks": CHUNKS, "bytes": CHUNKS * 4 * 1024 * 1024, "first_pass_s": SECONDS, "lost_chunks": lost,
               "away": 0, "cloners": 1, "repair_rounds": 1, "ended": "send_done", "stream_zbytes": ZBYTES,
               "drives": {MAC: {SERIAL: took}}, **extra}
    chunk_rate.record(conn, sid, outcome)


def _close(conn, sid: str, written: int) -> int:
    target = {"dev": "sda", "state": "done", "serial": SERIAL, "bytes_written": written}
    return drive_rates.record_wave(conn, sid, [{"mac": MAC, "targets_json": json.dumps([target])}])


def _learned(conn) -> list:
    return conn.execute("SELECT * FROM drive_rates").fetchall()


def _stream(conn, sid: str) -> dict:
    return json.loads(conn.execute("SELECT stream FROM wave_rates WHERE session_id = ?", (sid,)).fetchone()["stream"])


def _wave_of(conn, sid, took, *, lost, written=None, **extra) -> int:
    _wave(conn, sid)
    _send_done(conn, sid, took, lost=lost, **extra)
    return _close(conn, sid, written or ZBYTES)


def test_the_sample_of_08_12_is_net_loss_not_the_drive_and_says_so(conn):
    """The Issue's wave: 36MB/s of 59.68MB/s offered, 396 permille of the chunks lost on the way, drive not behind."""
    assert _wave_of(conn, "ses_w1", TOOK, lost=LOST_396, behind={}) == 0
    assert not _learned(conn)
    assert _stream(conn, "ses_w1")["chunk"]["loss_permille"] == pytest.approx(396.2)
    assert _stream(conn, "ses_w1")["drives_unlearned"] == {"reason": "net_loss", "serials": [SERIAL]}
    (line,) = [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'drive_rates_unlearned'")]
    assert SERIAL in line and "net_loss" in line
    (row,) = conn.execute("SELECT * FROM brain_decisions WHERE action = 'DRIVE_MEMORY'").fetchall()
    assert row["verdict"] == "UNLEARNED" and row["reason"] == "net_loss"


def test_three_lossy_waves_do_not_make_the_drive_slow(conn):
    """Before #4878 two such samples (`MIN_HELD_SAMPLES`) made `_limit_of` return a ceiling for a 220MB/s drive."""
    for n in range(3):
        _wave_of(conn, f"ses_w{n}", TOOK, lost=LOST_396, behind={})
    assert not _learned(conn)
    assert drive_rates._limit_of(conn, SERIAL, MODEL) == (None, None, False)


def test_a_wave_whose_loss_was_not_measured_teaches_as_before(conn):
    """`lost_chunks` None = an agent that told nothing: not measured is not network."""
    assert _wave_of(conn, "ses_w1", TOOK, lost=None, behind={}) == 1
    (row,) = _learned(conn)
    assert row["rate_bps"] < drive_rates.KEEP_UP * row["cap_bps"]


def test_a_wave_with_no_loss_teaches_as_before(conn):
    assert _wave_of(conn, "ses_w1", TOOK, lost=0, behind={}) == 1


def test_a_drive_that_was_slow_beyond_the_loss_is_still_learned_slow(conn):
    """396 permille lost, and the drive made durable far less than what arrived (30% of the stream, 60% arrived)."""
    took = int(ZBYTES * 0.3)
    assert _wave_of(conn, "ses_w1", took, lost=LOST_396, written=took, behind={}) == 1
    (row,) = _learned(conn)
    assert row["rate_bps"] < drive_rates.KEEP_UP * OFFERED * (1 - 0.3962)


def test_a_drive_the_receiver_skipped_chunks_for_is_learned_even_in_a_lossy_wave(conn):
    """`chunk.behind`: the receiver gave up chunks because this drive was behind -- the evidence the drive is the limit."""
    assert _wave_of(conn, "ses_w1", TOOK, lost=LOST_396, behind={SERIAL: {"bytes": TOOK, "seconds": SECONDS}}) == 1
    assert "drives_unlearned" not in _stream(conn, "ses_w1")


def test_a_wave_that_did_not_say_who_was_behind_teaches_as_before(conn):
    """No `behind` in the outcome = not measured: the drive is not cleared on a guess."""
    assert _wave_of(conn, "ses_w1", TOOK, lost=LOST_396) == 1


def test_a_sample_that_kept_up_still_counts_in_a_lossy_wave(conn):
    """Like `server_disk`: a sample at or above `KEEP_UP` x offered proves at least the ceiling."""
    took = int(ZBYTES * 0.9)
    assert _wave_of(conn, "ses_w1", took, lost=LOST_396, written=took, behind={}) == 1
    (row,) = _learned(conn)
    assert row["rate_bps"] >= drive_rates.KEEP_UP * row["cap_bps"]


def test_the_journal_label_of_unlearned_does_not_blame_the_server_alone():
    """The same event now carries `net_loss` too; its Hebrew label said only "השרת עיכב את הגל"."""
    assert "רשת" in journal_he.EVENTS_HE["drive_rates_unlearned"]
