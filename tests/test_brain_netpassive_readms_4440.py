"""#4440 (חלק מהגדרת הגמור 1): מה שהקריאה הפסיבית עולה לגל נמדד ונרשם בראיה, לא נטען.

הגדרת הגמור דורשת "משך הגל אחרי מול לפני". את זה אפשר רק על ברזל (גל אמיתי). מה שאפשר היום: הקריאה היא הדבר היחיד ש-#4440 מוסיף לנתיב
השליחה, ולכן **זמן הקריאה עצמה הוא התקרה** למה שהיא מוסיפה לגל. הוא נרשם כ-`read_ms` בראיה של `PLANE_NET` (צל: ראיה, לא קלט), כך שבגל על
LabRoot אפשר לקרוא מה-DB שהוספנו X מילי-שניות, ולהשוות למשך הגל.

**לא נמדד = לא נרשם, לעולם לא 0** (עיקרון 5): קריאה שנכשלה אינה נושאת `read_ms`.

**בקרה שלילית:** החזרת `server/brain/netpassive.py` ו-`server/brain/planes.py` לבסיס (שני קובצי הייצור שהשינוי נגע בהם): הראיה אינה נושאת
`read_ms`, והטסטים נכשלים על הערך.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import netpassive as N, planes
from server.core import ports as product_ports

SS_ONE = """State Recv-Q Send-Q Local Address:Port Peer Address:Port
ESTAB 0 0 10.55.0.1:7712 10.55.0.21:51000
\t cubic wscale:7,7 rto:204 rtt:0.412/0.206 ato:40 mss:1448 cwnd:10
"""


def _slow_ss(seconds: float):
    def ss(port):
        time.sleep(seconds)
        return SS_ONE

    return ss


@pytest.fixture()
def proc(tmp_path, monkeypatch):
    (tmp_path / "net").mkdir()
    (tmp_path / "net" / "snmp").write_text(
        "Tcp: RtoAlgorithm RetransSegs\nTcp: 1 7\n", encoding="ascii")
    monkeypatch.setattr(N, "PROC", tmp_path)
    N.forget()
    yield tmp_path
    N.forget()


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def _evidence(conn, round_id: str) -> str:
    rows = [dict(r) for r in conn.execute("SELECT evidence_json FROM brain_decisions WHERE rule = ? AND round_id = ?"
                                          " AND action = 'PLANE_NET'", (planes.RULE, round_id))]
    assert len(rows) == 1
    return rows[0]["evidence_json"]


def _read_ms(evidence: str) -> float:
    import re
    match = re.search(r"read_ms=([0-9.]+)", evidence)
    assert match, evidence
    return float(match.group(1))


def test_the_reading_says_how_long_it_took(proc):
    got = N.read(product_ports.AGENT, proc=proc, ss=_slow_ss(0.05))
    took = getattr(got, "took_ms", None)                                       # old code: no such field
    assert took is not None and 30 <= took < 5000          # the wall clock of the reading, in ms


def test_the_net_of_the_plane_carries_the_cost_and_the_plane_writes_it_as_evidence(proc):
    got = N.net(proc=proc, ss=_slow_ss(0.05))
    found = planes.judge(planes.Observe(net=got, now=None))
    assert 30 <= _read_ms(" ".join(found.net.evidence)) < 5000


def test_the_row_of_a_real_note_send_carries_what_the_reading_cost(conn, proc, monkeypatch):
    monkeypatch.setattr(N, "_ss", _slow_ss(0.05))
    planes.note_send(conn, round_id="w-1", read_net=lambda: N.net(proc=proc))
    assert 30 <= _read_ms(_evidence(conn, "w-1")) < 5000


def test_a_reading_that_was_not_timed_writes_no_cost_not_a_zero(conn):
    planes.note_send(conn, round_id="w-2", read_net=lambda: planes.Net(None, 0.5, 3, 0))
    assert "read_ms" not in _evidence(conn, "w-2")


def test_a_reading_that_failed_writes_no_cost_not_a_zero(conn, proc, monkeypatch):
    def boom(port):
        raise RuntimeError("ss exploded")

    got = N.read(product_ports.AGENT, proc=proc, ss=boom)
    assert getattr(got, "took_ms", None) is None and got.rtt_ms is None and got.retransmits is None
    planes.note_send(conn, round_id="w-3", read_net=lambda: N.net(proc=proc, ss=boom))
    assert "read_ms" not in _evidence(conn, "w-3")


def test_the_cost_never_changes_the_verdict_it_is_evidence_only(proc):
    plain = planes.judge(planes.Observe(net=planes.Net(None, 0.5, 3, 0), now=None))
    timed = planes.judge(planes.Observe(net=N.net(proc=proc, ss=_slow_ss(0.05)), now=None))
    assert (plain.net.verdict, plain.net.ceiling_kbps) == (timed.net.verdict, timed.net.ceiling_kbps)
    assert plain.verdict == timed.verdict
