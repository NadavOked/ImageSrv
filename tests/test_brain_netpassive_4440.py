"""#4440 (אפיק #3653, N1): RTT ושידורים חוזרים נאספים **פסיבית** ומוזנים ל-K-PLANES בצל.

- `parse_ss` / `parse_retrans`: פענוח של `ss -ti` ושל `/proc/net/snmp`.
- `read`: שידורים חוזרים = ההפרש מהקריאה הקודמת (הראשונה = לא נמדד, מונה שירד = לא נמדד); RTT = חציון החיבורים הפתוחים (אין חיבור = לא נמדד).
  לעולם לא 0 במקום "לא נמדד", ולעולם לא זורק.
- `planes.note_send(read_net=...)`: הקריאה נעשית רק כשהשורה עומדת להירשם (פעם לגל), הכשל שלה אינו מעכב, והראיה של `PLANE_NET` נושאת את הערכים.
- `chunksend._command` מעביר את הקריאה, והפקודה לא משתנה.

**בקרה שלילית:** `netpassive.py` חדש, ולכן **מוטציה** ולא מחיקה: הטסטים של ההפרש נופלים כשההפרש הופך למונה המצטבר. החזרת `planes.py` ו-`chunksend.py`
לבסיס מפילה את טסטי החיווט (`note_send` בלי `read_net`, והראיה נשארת `unmeasured`).
"""

from __future__ import annotations

import dataclasses
import subprocess
import tomllib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server import db
from server.brain import netpassive as N, planes
from server.core import ports as product_ports
from test_chunksend_2533 import rig, wait_for  # noqa: F401

REPO = Path(__file__).resolve().parent.parent

SS_TWO = """State Recv-Q Send-Q Local Address:Port Peer Address:Port
ESTAB 0 0 10.55.0.1:7712 10.55.0.21:51000
\t cubic wscale:7,7 rto:204 rtt:0.412/0.206 ato:40 mss:1448 cwnd:10 bytes_sent:1000 retrans:0/3 rcv_space:14480
ESTAB 0 0 10.55.0.1:7712 10.55.0.22:51002
\t cubic wscale:7,7 rto:208 rtt:1.5/0.75 ato:40 mss:1448 cwnd:10 retrans:0/0
"""


def _snmp(retrans: int) -> str:
    return ("Ip: Forwarding DefaultTTL\nIp: 1 64\n"
            "Tcp: RtoAlgorithm RtoMin RtoMax MaxConn ActiveOpens OutSegs RetransSegs InErrs\n"
            f"Tcp: 1 200 120000 -1 5 9000 {retrans} 0\n")


@pytest.fixture()
def proc(tmp_path, monkeypatch):
    """A fake /proc whose Tcp counter the test moves, and no `ss` unless the test gives one."""
    (tmp_path / "net").mkdir()
    monkeypatch.setattr(N, "PROC", tmp_path)
    monkeypatch.setattr(N, "_ss", lambda port: None)
    N.forget()

    def set_retrans(value: int) -> None:
        (tmp_path / "net" / "snmp").write_text(_snmp(value), encoding="ascii")

    yield set_retrans
    N.forget()


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


# --- פענוח -----------------------------------------------------------------------------------------------------------


def test_the_rtt_of_every_connection_is_read_from_ss():
    assert N.parse_ss(SS_TWO) == [0.412, 1.5]


@pytest.mark.parametrize("text", ["", None, "State Recv-Q\nESTAB 0 0 a b\n\t cubic rto:200", "rtt:0/0", "rtt:abc/1"])
def test_ss_output_with_no_usable_rtt_gives_no_rtt(text):
    assert N.parse_ss(text) == []


def test_the_retransmit_counter_is_read_from_the_tcp_section_by_name():
    assert N.parse_retrans(_snmp(42)) == 42


@pytest.mark.parametrize("text", ["", None, "Tcp: A B\n", "Tcp: RtoAlgorithm RetransSegs\nTcp: 1\n", "Tcp: RetransSegs\nTcp: x\n",
                                  "Udp: InDatagrams\nUdp: 5\n"])
def test_a_snmp_file_that_does_not_say_is_not_zero(text):
    assert N.parse_retrans(text) is None


# --- הקריאה ----------------------------------------------------------------------------------------------------------


def test_the_first_reading_has_no_difference_and_the_next_one_does(proc):
    proc(100)
    first = N.read(product_ports.AGENT)
    assert first.retransmits is None                    # nothing to subtract from: not measured, and not 0
    proc(107)
    assert N.read(product_ports.AGENT).retransmits == 7
    assert N.read(product_ports.AGENT).retransmits == 0                # a measured quiet window is 0


def test_a_counter_that_went_down_is_not_a_negative_difference_and_the_baseline_moves(proc):
    proc(500)
    N.read(product_ports.AGENT)
    proc(10)                                            # the counters were reset
    assert N.read(product_ports.AGENT).retransmits is None
    proc(15)
    assert N.read(product_ports.AGENT).retransmits == 5


def test_a_missing_proc_file_is_not_measured_and_does_not_move_the_baseline(proc):
    proc(100)
    N.read(product_ports.AGENT)
    (N.PROC / "net" / "snmp").unlink()
    assert N.read(product_ports.AGENT).retransmits is None
    proc(104)
    assert N.read(product_ports.AGENT).retransmits == 4                # the baseline survived the failed read


def test_the_rtt_is_the_median_of_the_open_connections_and_no_connection_is_not_zero(proc, monkeypatch):
    proc(1)
    monkeypatch.setattr(N, "_ss", lambda port: SS_TWO)
    got = N.read(product_ports.AGENT)
    assert got.rtt_ms == pytest.approx((0.412 + 1.5) / 2) and got.connections == 2
    monkeypatch.setattr(N, "_ss", lambda port: "")
    quiet = N.read(product_ports.AGENT)
    assert quiet.rtt_ms is None and quiet.connections == 0
    monkeypatch.setattr(N, "_ss", lambda port: None)
    assert N.read(product_ports.AGENT).rtt_ms is None


def test_ss_is_asked_for_the_servers_http_port_only(monkeypatch):
    seen = []

    def run(cmd, **kw):
        seen.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0, stdout=SS_TWO, stderr="")

    monkeypatch.setattr(N.subprocess, "run", run)
    assert N._ss(product_ports.AGENT) == SS_TWO
    cmd, kw = seen[0]
    assert cmd[0] == "ss" and f"( sport = :{product_ports.AGENT} )" in cmd and "-n" in cmd
    assert kw["timeout"] == N.SS_TIMEOUT_S and kw["stdin"] == subprocess.DEVNULL     # a bounded read, and no inherited stdin


@pytest.mark.parametrize("fail", [FileNotFoundError("ss"), subprocess.TimeoutExpired("ss", 1)])
def test_a_missing_or_hung_ss_is_not_measured_and_does_not_raise(monkeypatch, fail):
    def run(*_a, **_k):
        raise fail

    monkeypatch.setattr(N.subprocess, "run", run)
    assert N._ss(product_ports.AGENT) is None


def test_ss_that_fails_is_not_measured(monkeypatch):
    monkeypatch.setattr(N.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout="partial", stderr="x"))
    assert N._ss(product_ports.AGENT) is None


def test_the_reading_never_raises(proc, monkeypatch):
    def boom(port):
        raise RuntimeError("boom")

    monkeypatch.setattr(N, "_ss", boom)
    got = N.read(product_ports.AGENT)
    assert got.rtt_ms is None and got.retransmits is None and got.connections == 0


def test_the_net_of_the_plane_is_fresh_and_does_not_invent_the_loss(proc, monkeypatch):
    proc(100)
    N.read(product_ports.AGENT)
    proc(103)
    monkeypatch.setattr(N, "_ss", lambda port: SS_TWO)
    got = N.net()
    assert got.rtt_ms == pytest.approx((0.412 + 1.5) / 2) and got.retransmits == 3
    assert got.age_ms == 0 and got.loss_permille is None            # the loss is not collected on this path: not 0


def test_with_a_loss_from_elsewhere_the_plane_stops_being_not_measured(proc, monkeypatch):
    """The reading is what K-PLANES lacked (N1): given a loss, the plane has all three and decides."""
    proc(100)
    N.read(product_ports.AGENT)
    proc(100)
    monkeypatch.setattr(N, "_ss", lambda port: SS_TWO)
    net = dataclasses.replace(N.net(), loss_permille=0)
    plane = planes.judge(planes.Observe(net=net)).net
    assert plane.verdict == planes.CLEAR and "rtt_ms=0.956" in plane.evidence and "retransmits=0" in plane.evidence
    unread = planes.judge(planes.Observe(net=planes.Net(0, None, None, 0))).net
    assert unread.verdict == planes.NOT_MEASURED


# --- החיווט ל-K-PLANES -----------------------------------------------------------------------------------------------


def _net_row(conn, round_id):
    return [dict(r) for r in conn.execute("SELECT action, verdict, evidence_json FROM brain_decisions WHERE rule = ? AND round_id = ?"
                                          " AND action = 'PLANE_NET'", (planes.RULE, round_id))]


def test_note_send_records_what_was_read_and_says_which_of_the_three_is_missing(conn):
    got = planes.note_send(conn, round_id="w-1", read_net=lambda: planes.Net(None, 0.5, 7, 0))
    assert got is not None
    row = _net_row(conn, "w-1")[0]
    assert row["verdict"] == "NOT_MEASURED"                            # the loss is still not there
    assert "rtt_ms=0.5" in row["evidence_json"] and "retransmits=7" in row["evidence_json"]
    assert "loss_permille=unmeasured" in row["evidence_json"]


def test_note_send_without_a_reading_is_what_it_was(conn):
    planes.note_send(conn, round_id="w-2")
    row = _net_row(conn, "w-2")[0]
    assert row["verdict"] == "NOT_MEASURED" and "rtt_ms" not in row["evidence_json"]     # no report at all: no values, not zeros


def test_the_reading_is_taken_once_per_wave_and_only_when_a_row_is_about_to_be_written(conn):
    calls = []

    def read():
        calls.append(1)
        return planes.Net(None, 0.5, 1, 0)

    planes.note_send(conn, round_id="w-3", read_net=read)
    planes.note_send(conn, round_id="w-3", read_net=read)             # the next pass of the same wave
    assert len(calls) == 1
    db.set_setting(conn, "brain_veto_mode", "off")
    planes.note_send(conn, round_id="w-4", read_net=read)
    assert len(calls) == 1                                             # `off`: nothing is read for a row that is not written


def test_a_reading_that_fails_does_not_stop_the_row_or_the_send(conn):
    def boom():
        raise RuntimeError("ss exploded")

    assert planes.note_send(conn, round_id="w-5", read_net=boom) is not None
    row = _net_row(conn, "w-5")[0]
    assert row["verdict"] == "NOT_MEASURED" and "rtt_ms" not in row["evidence_json"]


def test_the_send_command_is_the_old_one_and_the_row_carries_the_passive_reading(rig, conn, proc, monkeypatch):
    proc(100)
    N.read(product_ports.AGENT)                                                         # the baseline a previous wave would have left
    proc(104)
    monkeypatch.setattr(N, "_ss", lambda port: SS_TWO)
    engine = rig.make()
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []}, mbps=120)
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    cmd = rig.runner.commands[0]
    assert cmd[cmd.index("--kbps") + 1] == "700000"                      # shadow: the rate is not the brain's
    rows = [dict(r) for r in conn.execute("SELECT evidence_json FROM brain_decisions WHERE rule = ? AND action = 'PLANE_NET'",
                                          (planes.RULE,))]
    assert len(rows) == 1 and "rtt_ms=0.956" in rows[0]["evidence_json"] and "retransmits=4" in rows[0]["evidence_json"]


# --- הקטלוג ----------------------------------------------------------------------------------------------------------


def test_the_sensor_and_its_timeout_are_in_the_catalog():
    items = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}
    assert items["T-NETPASSIVE"]["source"] == "estimate" and items["T-NETPASSIVE"]["value"] == str(N.SS_TIMEOUT_S)
    assert items["S-NETPASSIVE"]["file"] == "server/brain/netpassive.py" and "K-PLANES" in items["S-NETPASSIVE"]["rules"]
