"""#4877 (המשך #4440): `PLANE_NET` נשאר `NOT_MEASURED` בכל 24 שורות הברזל של 06/12, כי שלושת השדות לא נקראו ביחד:
`loss_permille` הוא `None` בתכנון של `netpassive.net`, `note_send` רץ לפני שהמעבר הראשון יצא (אין אבדן ואין הורדה), ו-`rtt_ms`
נקרא מחיבורי HTTP פתוחים -- ובתחילת גל אין.

התיקון: שורת `PLANE_NET` שנייה לגל, ברגע שהורדת ההשלמה (HTTP) פתוחה -- בדיווח ה-`fetching` הראשון: המעברים הראשונים כבר מדדו את האבדן
שלהם (`ChunkEngine._outcome`), ו-`ss -ti` יש ממה לקרוא. אותה קריאה פסיבית של `netpassive.net`, בלי זמן לגל ובלי לגעת בקצב.

- `planes.note_wave_net`: האבדן של אותו גל (לעולם לא מעוגל ל-0 כשאבדו חתיכות; `None` = לא נמדד, לא 0), הערכים שנקראו, `off` אינו קורא ואינו רושם,
  וקריאה שנכשלה אינה מפילה.
- `ChunkEngine.report`: פעם לגל, רק על `fetching` שנענה `wait`; שום דיווח אחר אינו קורא; כשל בשורה אינו משנה את התשובה.

**בקרה שלילית:** `planes.py`, `chunksend.py` ו-`catalog.toml` חוזרים לבסיס -> אין שורה שנייה: `assert 1 == 2` בטסטי המנוע.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.brain import netpassive as N, planes
from server.core import ports as product_ports
from server.rounds import chunksend
from test_brain_netpassive_4440 import SS_TWO, _net_row, _snmp, conn, proc  # noqa: F401
from test_chunksend_2533 import ALL, rig, wait_for  # noqa: F401


def _wave_to_a_download(rig, conn, proc, monkeypatch, *, skipped=True, ss=SS_TWO):
    """Three machines; `a` and `b` whole, `c` lacks chunks 5..9 (5 of 10 lost): it fetches them over HTTP. Returns the engine
    before `c` has reported a download. The passive reading has a baseline, and `ss` sees open connections."""
    proc(100)
    N.read(product_ports.AGENT)
    proc(104)
    monkeypatch.setattr(N, "_ss", lambda port: ss)
    engine = rig.make()
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, mbps=120)
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    zero = (lambda s: {s: 0}) if skipped else (lambda s: None)
    rig.tell("a", 1, "ended", {"A1": ALL}, skipped=zero("A1"))
    rig.tell("b", 1, "ended", {"B1": ALL}, skipped=zero("B1"))
    assert rig.ask("c", 1, {"C1": [[0, 4]]}, skipped=zero("C1")) == {"ok": True, "action": "fetch", "pass": 2, "ranges": [[5, 9]]}
    return engine


def _rows(conn):
    return [dict(r) for r in conn.execute("SELECT verdict, evidence_json FROM brain_decisions WHERE rule = ? AND action = 'PLANE_NET'"
                                          " ORDER BY id", (planes.RULE,))]


# --- the wiring: one more row, at the first download ---------------------------------------------------------------------


def test_the_first_download_report_adds_the_wave_s_own_loss_and_the_rtt_it_reads_to_plane_net(rig, conn, proc, monkeypatch):
    _wave_to_a_download(rig, conn, proc, monkeypatch)
    assert len(_rows(conn)) == 1                                       # before any download: `note_send`'s row, loss not there
    proc(110)
    assert rig.tell("c", 2, "fetching", {"C1": [[0, 6]]}) == {"ok": True, "action": "wait"}
    first, second = _rows(conn)
    assert first["verdict"] == "NOT_MEASURED" and "loss_permille=unmeasured" in first["evidence_json"]
    assert second["verdict"] == "CAPPED", second                       # all three were read: the plane is out of NOT_MEASURED
    ev = second["evidence_json"]
    assert "loss_permille=500" in ev and "rtt_ms=0.956" in ev and "retransmits=6" in ev and "lost_chunks=5" in ev and "chunks=10" in ev, ev


def test_it_is_once_per_wave_and_only_a_download_report_reads(rig, conn, proc, monkeypatch):
    _wave_to_a_download(rig, conn, proc, monkeypatch)
    for _ in range(3):
        rig.tell("c", 2, "fetching", {"C1": [[0, 6]]})
    rig.tell("a", 1, "ended", {"A1": ALL})
    rig.tell("c", 2, "fetching", {"C1": [[0, 7]]})
    assert len(_rows(conn)) == 2                                       # note_send's and the download's, not one a report


def test_a_wave_with_no_download_gets_no_second_row(rig, conn, proc, monkeypatch):
    """Nothing is open to read an RTT from, and nothing is made up: the wave that needs no completion has its first row only."""
    proc(100)
    N.read(product_ports.AGENT)
    monkeypatch.setattr(N, "_ss", lambda port: SS_TWO)
    engine = rig.make()
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    for mac in ("a", "b"):
        rig.tell(mac, 1, "ended", {mac.upper() + "1": ALL}, skipped={mac.upper() + "1": 0})
    assert rig.ask("c", 1, {"C1": ALL}, skipped={"C1": 0})["action"] == "done"
    assert wait_for(lambda: engine.status()["state"] == "done")
    assert len(_rows(conn)) == 1


def test_a_loss_the_agents_did_not_report_stays_unmeasured_and_is_not_zero(rig, conn, proc, monkeypatch):
    """Principle 5: no `skipped` in the first-pass reports = the loss was not measured; the row says so, and the plane is NOT_MEASURED."""
    _wave_to_a_download(rig, conn, proc, monkeypatch, skipped=False)
    proc(110)
    rig.tell("c", 2, "fetching", {"C1": [[0, 6]]})
    row = _rows(conn)[1]
    assert row["verdict"] == "NOT_MEASURED" and "loss_permille=unmeasured" in row["evidence_json"], row
    assert "loss_permille=0" not in row["evidence_json"] and "rtt_ms=0.956" in row["evidence_json"], row


def test_no_open_connection_keeps_the_rtt_unmeasured_but_the_loss_is_still_recorded(rig, conn, proc, monkeypatch):
    _wave_to_a_download(rig, conn, proc, monkeypatch, ss="State Recv-Q Send-Q Local Address:Port Peer Address:Port\n")
    proc(110)
    rig.tell("c", 2, "fetching", {"C1": [[0, 6]]})
    row = _rows(conn)[1]
    assert row["verdict"] == "NOT_MEASURED" and "loss_permille=500" in row["evidence_json"] and "rtt_ms=unmeasured" in row["evidence_json"], row


def test_a_row_that_fails_does_not_change_the_answer_to_the_agent(rig, conn, proc, monkeypatch):
    _wave_to_a_download(rig, conn, proc, monkeypatch)

    def boom(*args, **kwargs):
        raise RuntimeError("the brain exploded")

    monkeypatch.setattr(chunksend.brain_planes, "note_wave_net", boom)
    assert rig.tell("c", 2, "fetching", {"C1": [[0, 6]]}) == {"ok": True, "action": "wait"}
    assert len(_rows(conn)) == 1


def test_the_command_and_the_rate_are_still_the_old_ones(rig, conn, proc, monkeypatch):
    """Shadow: the second row writes a row and nothing else -- the pass that was sent and the repair pass are as they were."""
    engine = _wave_to_a_download(rig, conn, proc, monkeypatch)
    cmd = rig.runner.commands[0]
    rig.tell("c", 2, "fetching", {"C1": [[0, 6]]})
    assert cmd[cmd.index("--kbps") + 1] == "700000" and len(rig.runner.commands) == 1
    assert engine.status()["state"] in ("repairing", "sending")


# --- planes.note_wave_net by itself ------------------------------------------------------------------------------------------


def _read(rtt=0.5, retx=0):
    return lambda: planes.Net(None, rtt, retx, 0, None, 1.25)


def test_a_loss_above_zero_is_never_rounded_down_to_zero(conn):
    plane = planes.note_wave_net(conn, round_id="w-1", lost_chunks=1, chunks=100_000, read_net=_read())
    assert plane is not None and "loss_permille=1" in plane.evidence and plane.verdict == "CAPPED", plane


def test_no_loss_and_no_retransmits_in_a_measured_wave_is_clear(conn):
    plane = planes.note_wave_net(conn, round_id="w-2", lost_chunks=0, chunks=10, read_net=_read(0.5, 0))
    assert plane is not None and plane.verdict == "CLEAR" and "loss_permille=0" in plane.evidence, plane
    assert "read_ms=1.25" in _net_row(conn, "w-2")[0]["evidence_json"]


@pytest.mark.parametrize("lost, chunks", [(None, 10), (3, None), (3, 0), (-1, 10), (True, 10), (3.5, 10)])
def test_a_loss_that_is_not_a_count_is_unmeasured(conn, lost, chunks):
    plane = planes.note_wave_net(conn, round_id="w-3", lost_chunks=lost, chunks=chunks, read_net=_read())
    assert plane is not None and plane.verdict == "NOT_MEASURED" and "loss_permille=unmeasured" in plane.evidence, plane


def test_off_reads_nothing_and_writes_nothing(conn):
    from server import db
    calls = []
    db.set_setting(conn, "brain_veto_mode", "off")
    assert planes.note_wave_net(conn, round_id="w-4", lost_chunks=1, chunks=10, read_net=lambda: calls.append(1)) is None
    assert calls == [] and _net_row(conn, "w-4") == []


def test_a_reading_that_fails_still_gives_the_row_without_the_reading_and_does_not_raise(conn):
    def boom():
        raise RuntimeError("ss exploded")

    plane = planes.note_wave_net(conn, round_id="w-5", lost_chunks=2, chunks=10, read_net=boom)
    row = _net_row(conn, "w-5")[0]
    assert plane is not None and row["verdict"] == "NOT_MEASURED" and "loss_permille=200" in row["evidence_json"], row
    assert "rtt_ms=unmeasured" in row["evidence_json"]


def test_no_connection_and_no_round_is_nothing():
    assert planes.note_wave_net(None, round_id="w", lost_chunks=1, chunks=10) is None
