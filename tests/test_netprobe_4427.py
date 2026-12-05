"""#4427 (הכרעת נדב 01/12): בדיקת הקיבולת של 10 שניות **רצה בפועל** -- הצד של השרת: ההצעה, השידור, התוצאה וההוכחה ב-`learn`.

הסוכן (המקלט) נבדק ב-`test_netcapprobe_agent_4427.py`. כאן:
- `judge`: מדידה רק מראיה חיובית (בייטים חיוביים, rc 0, זמן בין 80% מהמשך לתקרה). כל השאר `UNMEASURED` בשמו, ואינו הוכחה (עיקרון 5).
- `stream`: **משך קבוע עם תקרה** -- נעצר ב-`SECONDS`, ולעולם לא אחרי `MAX_SECONDS`, גם כשמבקשים יותר.
- `offer`: רק למשכפל בלי הוכחה, בלי סבב וגל פתוחים, **בדיקה אחת בכל פעם**, ולא שוב בתוך `RETRY_S`; קריאה שנכשלה אינה "נדרש".
- `record`: כרטיס חי בלבד; מדידה היא הוכחה לנתיב `cloner:<mac>` (`learn`), ו-`UNMEASURED` אינה; גל עם אבדן בקצב שווה או נמוך מבטל אותה.
- ה-HTTP: ה-hello נושא `net_probe` רק למשכפל רשום; השידור והתוצאה רק עם כרטיס חי (409 אחרת); **הקצב של הגל אינו משתנה** (צל).

**בקרה שלילית:** `server/brain/netcap.py` חוזר לבסיס (`PROBE_ACTION`/`_probes` חסרים) -- כל הטסטים נופלים, כי `netprobe.py` מייבא
מהם. ובנפרד, `_of_path` בלי `probes` (ההוכחה לא נכנסת ל-learn) מפיל את
`test_a_measured_probe_is_the_proof_of_the_cloner_path_in_learn`.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from conftest import hello_body
from server import db
from server.brain import memory, netcap, netprobe
from server.rounds import chunk_rate

MB = 10 ** 6
A, B = "aa:bb:cc:00:00:01", "aa:bb:cc:00:00:02"
LOSS = chunk_rate.LOSS_PERMILLE
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
FULL_BYTES = 1_250_000_000                     # 1 Gbit/s for 10 s = 1.25 GB


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


@pytest.fixture(autouse=True)
def _no_grant():
    netprobe.reset()
    yield
    netprobe.reset()


def _wave(conn, sid, *, macs=(A,), asked=300 * MB, loss=0.0):
    sample = {"asked_bps": asked, "sent_bps": asked, "loss_permille": loss, "teaches": True, "skip": None,
              "first_pass_s": 100.0, "paced_ms": {"wire": 0, "disk": 0}}
    decision = {"max_bitrate": f"{asked // MB}m", "basis": "chunk_hold", "link": {"interface": "eth0"},
                "roster": [{"mac": m, "serial": f"S{n}", "port": n} for n, m in enumerate(macs)]}
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream) VALUES (?,?,?,?)",
                 (sid, json.dumps(decision), NOW.isoformat(timespec="seconds"),
                  json.dumps({"chunk": sample, "ended": "send_done"})))
    conn.execute("INSERT INTO server_io (kind, ref, started_at, start_json, basis) VALUES ('wave', ?, ?, '{}', 'ok')",
                 (sid, NOW.isoformat()))
    conn.commit()


def _session(conn, state):
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by,"
                 " created_at, last_join_at) VALUES ('s1', 'grp_CLONERS', 'img', 'p', 1, 60, ?, 'admin', ?, 0)",
                 (state, NOW.isoformat()))
    conn.commit()


def _offer(conn, mac=A, mono=1000.0):
    return netprobe.offer(conn, mac, mono=mono)               # the real clock: `memory.record` stamps rows with it


def _probe_rows(conn, mac=A):
    return [r for r in memory.decisions(conn, kind="machine", key=mac, rule=netcap.RULE, limit=50)
            if r["action"] == netcap.PROBE_ACTION]


# --- judge: measurement only from positive evidence ------------------------------------------------------------------


def test_a_whole_measurement_is_bits_per_second():
    assert netprobe.judge(FULL_BYTES, 10.0, 0) == (10 ** 9, "ok")


@pytest.mark.parametrize("nbytes, elapsed, rc", [
    (FULL_BYTES, 10.0, 28),            # curl timed out or died: not a measurement even with bytes
    (FULL_BYTES, 10.0, None),          # no rc reported = no proof it was clean
    (0, 10.0, 0), (None, 10.0, 0), (True, 10.0, 0), ("1250000000", 10.0, 0),
    (FULL_BYTES, 0, 0), (FULL_BYTES, None, 0), (FULL_BYTES, 3.0, 0),            # a cut stream is a low number, not the path
    (FULL_BYTES, netprobe.MAX_SECONDS + netprobe.OVER_S + 1, 0),                # a stuck curl is not this stream
])
def test_anything_else_is_unmeasured_with_a_reason(nbytes, elapsed, rc):
    bps, why = netprobe.judge(nbytes, elapsed, rc)
    assert bps is None and why and why != "ok"


# --- stream: a fixed duration, with a ceiling -------------------------------------------------------------------------


class _Clock:
    def __init__(self, step):
        self.t, self.step = 0.0, step

    def __call__(self):
        self.t += self.step
        return self.t - self.step


def _drain(seconds, clock, still_quiet=None):
    async def run():
        n = 0
        async for block in netprobe.stream(seconds, mono=clock, still_quiet=still_quiet):
            assert block == netprobe.BLOCK
            n += 1
        return n
    return asyncio.run(run())


def test_the_stream_stops_at_the_duration():
    """השעון הוא טיק לכל קריאה: הקריאה הראשונה קובעת את הסוף, ולכן בלוק פחות מ-`SECONDS / step`."""
    assert _drain(netprobe.SECONDS, _Clock(0.5)) == int(netprobe.SECONDS / 0.5) - 1


def test_the_stream_never_outlasts_the_ceiling_even_when_asked_for_more():
    assert _drain(10 ** 6, _Clock(1.0)) == netprobe.MAX_SECONDS - 1


def test_the_stream_is_cut_when_a_wave_or_round_opens_in_the_middle():
    """נבדק כל `RECHECK_S`: אחרי שנפתח גל, לכל היותר בלוק אחד לכל שנייה נוסף -- ולא עד סוף ה-10 ש'."""
    calls = []

    async def quiet():
        calls.append(1)
        return len(calls) < 3                                  # quiet on the first two checks, a wave on the third

    blocks = _drain(netprobe.SECONDS, _Clock(0.25), quiet)
    assert len(calls) == 3 and blocks < int(netprobe.SECONDS / 0.25) / 2


def test_a_quiet_server_streams_the_whole_duration_and_checks_about_once_a_second():
    calls = []

    async def quiet():
        calls.append(1)
        return True

    blocks = _drain(netprobe.SECONDS, _Clock(0.25), quiet)
    assert blocks == int(netprobe.SECONDS / 0.25) - 1 and 8 <= len(calls) <= 10


def test_a_check_that_could_not_read_cuts_the_stream_too(conn, monkeypatch):
    def broken(_conn):
        raise RuntimeError("db gone")
    monkeypatch.setattr(netprobe, "_busy", broken)
    assert netprobe.quiet(conn) is False                       # not read is not quiet (principle 5)
    assert netprobe.quiet(conn) is False
    monkeypatch.undo()
    assert netprobe.quiet(conn) is True


# --- one ticket = one stream --------------------------------------------------------------------------------------


def test_a_ticket_opens_one_stream_only(conn):
    token = _offer(conn)["token"]
    assert netprobe.begin_stream(B, token, 1001.0) is False    # another machine's
    assert netprobe.begin_stream(A, "0" * 16, 1001.0) is False
    assert netprobe.begin_stream(A, token, 1001.0) is True
    assert netprobe.begin_stream(A, token, 1001.0) is False    # the second GET with the same ticket
    assert _offer(conn, A)["token"] == token                   # a repeated hello does not hand out a fresh ticket to stream again
    assert netprobe.begin_stream(A, token, 1001.0) is False


def test_an_expired_ticket_does_not_stream(conn):
    token = _offer(conn)["token"]
    assert netprobe.begin_stream(A, token, 1000.0 + netprobe.GRANT_TTL_S + 1) is False


def test_a_stream_is_shorter_than_its_ticket_so_two_streams_never_overlap():
    assert netprobe.MAX_SECONDS < netprobe.GRANT_TTL_S


# --- offer ------------------------------------------------------------------------------------------------------------


def test_a_cloner_without_proof_is_offered_the_probe(conn):
    got = _offer(conn)
    assert got["seconds"] == netcap.PROBE_SECONDS and len(got["token"]) == 16


def test_a_proven_cloner_is_not_offered(conn):
    _wave(conn, "w1", macs=(A,))
    assert _offer(conn) is None and _offer(conn, B) is not None


def test_one_probe_at_a_time_in_the_whole_server(conn):
    first = _offer(conn, A)
    assert _offer(conn, B) is None                                  # B waits: two cloners would split the card
    assert _offer(conn, A)["token"] == first["token"]               # a repeated hello of A is the same probe, not a second one
    assert _offer(conn, B, mono=1000.0 + netprobe.GRANT_TTL_S + 1) is not None   # a probe nobody answered releases the turn


@pytest.mark.parametrize("state", ["open", "running"])
def test_an_open_or_running_wave_means_no_probe(conn, state):
    _session(conn, state)
    assert _offer(conn) is None


def test_a_closed_wave_does_not(conn):
    _session(conn, "closed")
    assert _offer(conn) is not None


def test_a_read_that_failed_is_not_a_probe_that_is_needed(conn, monkeypatch):
    def broken(_conn):
        raise RuntimeError("db gone")
    monkeypatch.setattr(netprobe, "_busy", broken)
    assert _offer(conn) is None


def test_a_probed_cloner_is_not_offered_again_within_the_gap_even_if_it_failed(conn):
    token = _offer(conn)["token"]
    assert netprobe.record(conn, A, token, 0, 0.1, 28, mono=1001.0)["verdict"] == netcap.PROBE_UNMEASURED
    assert _offer(conn) is None
    later = datetime.now(timezone.utc) + timedelta(seconds=netprobe.RETRY_S + 5)
    assert netprobe.offer(conn, A, now=later, mono=2000.0) is not None


# --- record -> learn --------------------------------------------------------------------------------------------------


def test_a_result_without_a_live_ticket_writes_nothing(conn):
    assert netprobe.record(conn, A, "deadbeefdeadbeef", FULL_BYTES, 10.0, 0) is None      # never offered
    token = _offer(conn)["token"]
    assert netprobe.record(conn, B, token, FULL_BYTES, 10.0, 0) is None                    # A's ticket is not B's
    assert netprobe.record(conn, A, "0" * 16, FULL_BYTES, 10.0, 0) is None                 # wrong token
    assert netprobe.record(conn, A, token, FULL_BYTES, 10.0, 0, mono=1000.0 + netprobe.GRANT_TTL_S + 1) is None   # expired
    assert _probe_rows(conn) == [] and _probe_rows(conn, B) == []


def test_a_measured_probe_is_the_proof_of_the_cloner_path_in_learn(conn):
    assert netcap.learn(conn, None, [A], LOSS)[f"cloner:{A}"]["bps"] is None
    token = _offer(conn)["token"]
    got = netprobe.record(conn, A, token, FULL_BYTES, 10.0, 0, mono=1001.0)
    assert got == {"verdict": netcap.PROBE_MEASURED, "bps": 10 ** 9}
    (row,) = _probe_rows(conn)
    assert row["verdict"] == netcap.PROBE_MEASURED and row["mode"] == "shadow" and "bps=1000000000" in row["evidence"]
    caps = netcap.learn(conn, None, [A], LOSS)
    assert caps[f"cloner:{A}"]["bps"] == 10 ** 9 and caps[f"cloner:{A}"]["session_id"] == f"probe:{row['id']}"
    assert netcap.probe_paths(caps) == []                          # it has a proof now: no second probe
    assert netprobe.holds(A, token, 1001.0) is False               # the ticket is spent


def test_an_unmeasured_probe_is_no_proof_of_anything(conn):
    token = _offer(conn)["token"]
    assert netprobe.record(conn, A, token, 50_000_000, 2.0, 0, mono=1001.0)["verdict"] == netcap.PROBE_UNMEASURED   # cut short
    (row,) = _probe_rows(conn)
    assert row["verdict"] == netcap.PROBE_UNMEASURED and "bps=unmeasured" in row["evidence"]
    caps = netcap.learn(conn, None, [A], LOSS)
    assert caps[f"cloner:{A}"]["bps"] is None and netcap.probe_paths(caps) == [f"cloner:{A}"]


def test_a_clean_wave_is_the_proof_and_the_probe_does_not_replace_it(conn):
    token = _offer(conn)["token"]
    netprobe.record(conn, A, token, FULL_BYTES, 10.0, 0, mono=1001.0)
    _wave(conn, "w1", macs=(A,), asked=300 * MB)
    got = netcap.learn(conn, None, [A], LOSS)[f"cloner:{A}"]
    assert got["bps"] == 300 * MB and got["session_id"] == "w1" and got["waves"] == 1


def test_a_lossy_wave_at_or_below_the_probe_cancels_it_and_a_lower_probe_survives(conn):
    _wave(conn, "w1", macs=(A,), asked=500 * MB, loss=40.0)
    token = _offer(conn)["token"]
    netprobe.record(conn, A, token, 625_000_000, 10.0, 0, mono=1001.0)                   # 500 Mbit/s = the lossy rate: cancelled
    assert netcap.learn(conn, None, [A], LOSS)[f"cloner:{A}"]["bps"] is None
    later = datetime.now(timezone.utc) + timedelta(seconds=netprobe.RETRY_S + 5)
    token = netprobe.offer(conn, A, now=later, mono=3000.0)["token"]
    netprobe.record(conn, A, token, 250_000_000, 10.0, 0, mono=3001.0)      # 200 Mbit/s, below the lossy rate: stands
    got = netcap.learn(conn, None, [A], LOSS)[f"cloner:{A}"]
    assert got["bps"] == 200 * MB and got["lossy_bps"] == 500 * MB


# --- HTTP -------------------------------------------------------------------------------------------------------------


@pytest.fixture()
def lab(server):
    from server.agent import registry
    registry.add_machine(server["ctx"].conn, A, "cloner-1", "grp_CLONERS", "test")
    registry.add_machine(server["ctx"].conn, B, "cloner-2", "grp_CLONERS", "test")
    return server


def _hello(lab, mac=A):
    response = lab["anon"].post("/api/v1/agent/hello", json=hello_body(mac))
    assert response.status_code == 200, response.text
    return response.json()


def test_the_hello_of_a_cloner_without_proof_carries_the_offer_and_nobody_else_does(lab):
    got = _hello(lab)
    assert got["net_probe"]["seconds"] == netcap.PROBE_SECONDS
    assert "net_probe" not in _hello(lab, B)                          # one probe at a time
    assert _hello(lab)["net_probe"]["token"] == got["net_probe"]["token"]


def test_the_stream_and_the_result_need_a_live_ticket(lab):
    client = lab["anon"]
    assert client.get("/api/v1/agent/netprobe", params={"mac": A, "token": "x"}).status_code == 409   # never offered
    assert client.post("/api/v1/agent/netprobe",
                       json={"mac": A, "token": "x", "bytes": 1, "elapsed_ms": 1, "rc": 0}).status_code == 409
    token = _hello(lab)["net_probe"]["token"]
    assert client.get("/api/v1/agent/netprobe", params={"mac": B, "token": token}).status_code == 409   # another machine
    assert client.get("/api/v1/agent/netprobe", params={"mac": "zz", "token": token}).status_code == 400
    assert client.get("/api/v1/agent/netprobe", params={"mac": "aa:bb:cc:00:00:99", "token": token}).status_code == 403


def test_a_full_probe_over_http_ends_as_a_proof_and_moves_no_wave(lab, monkeypatch):
    real = netprobe.stream
    monkeypatch.setattr(netprobe, "stream", lambda still_quiet=None: real(0.3, still_quiet=still_quiet))        # the test does not wait 10 s; judge()'s input below is the 10 s
    client = lab["anon"]
    token = _hello(lab)["net_probe"]["token"]
    got = client.get("/api/v1/agent/netprobe", params={"mac": A, "token": token})
    assert got.status_code == 200 and len(got.content) >= len(netprobe.BLOCK)
    assert got.headers["content-type"].startswith("application/octet-stream")
    body = {"mac": A, "token": token, "bytes": FULL_BYTES, "elapsed_ms": 10000, "rc": 0}
    posted = client.post("/api/v1/agent/netprobe", json=body)
    assert posted.status_code == 200 and posted.json() == {"ok": True, "verdict": "MEASURED", "bps": 10 ** 9}
    assert client.post("/api/v1/agent/netprobe", json=body).status_code == 409           # the ticket is spent
    assert "net_probe" not in _hello(lab)                              # proven now
    assert netcap.probe_paths(netcap.learn(lab["ctx"].conn, None, [A], LOSS)) == []
    assert lab["ctx"].conn.execute("SELECT COUNT(*) FROM wave_rates").fetchone()[0] == 0   # a probe is not a wave


def test_a_second_get_with_the_same_ticket_is_refused_and_so_is_another_machine(lab, monkeypatch):
    real = netprobe.stream
    monkeypatch.setattr(netprobe, "stream", lambda still_quiet=None: real(0.2, still_quiet=still_quiet))
    client = lab["anon"]
    token = _hello(lab)["net_probe"]["token"]
    assert client.get("/api/v1/agent/netprobe", params={"mac": A, "token": token}).status_code == 200
    again = client.get("/api/v1/agent/netprobe", params={"mac": A, "token": token})
    assert again.status_code == 409 and again.json()["code"] == "already_streamed"
    assert client.get("/api/v1/agent/netprobe", params={"mac": B, "token": token}).status_code == 409   # B never had a ticket


def test_a_wave_that_opened_after_the_offer_gets_no_stream(lab):
    token = _hello(lab)["net_probe"]["token"]
    _session(lab["ctx"].conn, "open")
    got = lab["anon"].get("/api/v1/agent/netprobe", params={"mac": A, "token": token})
    assert got.status_code == 409 and got.json()["code"] == "busy"


def test_a_garbled_result_is_unmeasured_not_an_error(lab):
    token = _hello(lab)["net_probe"]["token"]
    posted = lab["anon"].post("/api/v1/agent/netprobe",
                              json={"mac": A, "token": token, "bytes": "many", "elapsed_ms": None})
    assert posted.status_code == 200 and posted.json()["verdict"] == "UNMEASURED" and posted.json()["bps"] is None
