"""#5356 -- בקרה שלילית ל-`server/brain/services.py` (#3064/#3457, K13): שירותי השרת שהסבב צריך. הטסט הקיים (`test_brain_services_3457`) בונה שרת
שלם; כאן אותן החלטות נבדקות על `Service` שנבנים ביד, על `gate` מול חיבור SQLite אמיתי עם שעון שהטסט שולט בו, ועל הראוטר מול `TestClient`
(בלי ה-auth האמיתי: ה-dependency של המנהל מוחלף במשתמש קבוע), כדי שכל מחרוזת, קוד תשובה ושורת יומן ייכתבו כאן במפורש."""

from __future__ import annotations

import subprocess

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import db
from server.brain import memory
from server.brain import services as S

TFTP, HTTP, DHCP, NTP = "tftp", "http_boot", "dhcp", "ntp"


def svc(sid, state, *, needed=True, startable=False, label=None, why="הראיה"):
    return S.Service(sid, label or sid.upper(), state, why, needed, startable)


@pytest.fixture()
def conn(tmp_path):
    S.forget()
    c = db.connect(tmp_path / "svc.db")
    yield c
    S.forget()


# --- the constants and the shape ---------------------------------------------------------------------------------------------------------


def test_the_port_table_and_the_timings_are_the_documented_ones():
    assert S.PORTS == {"tftp": ("TFTP", "udp", 69), "dhcp": ("DHCP", "udp", 67), "http_boot": ("HTTP", "tcp", 7712),
                       "ntp": ("NTP", "udp", 123), "syslog": ("syslog", "udp", 514)}
    assert S.UNITS == {"dnsmasq": ("dnsmasq (DHCP)", "dnsmasq"), "imagesrv": ("imagesrv", "imagesrv-server")}
    assert (S.CACHE_S, S.DEDUPE_S, S.UNIT_TIMEOUT_S) == (10.0, 30.0, 5.0)


def test_a_service_row_is_frozen_and_not_startable_unless_said():
    row = svc("tftp", S.ACTIVE)
    with pytest.raises(AttributeError):
        row.state = S.INACTIVE
    assert S.Service("x", "X", S.ACTIVE, "w", True).startable is False


def test_systemctl_is_asked_with_the_unit_a_captured_text_output_a_timeout_and_no_stdin(monkeypatch):
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return subprocess.CompletedProcess(cmd, 3, "inactive\n", "")
    monkeypatch.setattr(S.subprocess, "run", fake)
    assert S.default_unit("dnsmasq") == (3, "inactive")
    assert seen["cmd"] == ["systemctl", "is-active", "dnsmasq"]
    assert seen["kw"] == {"capture_output": True, "text": True, "timeout": 5.0, "stdin": subprocess.DEVNULL}


@pytest.mark.parametrize("exc", [OSError("no systemctl"), subprocess.TimeoutExpired("systemctl", 5)])
def test_a_systemctl_that_cannot_run_is_none(monkeypatch, exc):
    def fake(cmd, **kw):
        raise exc
    monkeypatch.setattr(S.subprocess, "run", fake)
    assert S.default_unit("dnsmasq") is None


# --- the verdict and the health row -------------------------------------------------------------------------------------------------------


def test_a_blocked_verdict_names_each_service_that_is_down_and_then_each_that_is_blind():
    got = S.verdict([svc("a", S.INACTIVE, label="TFTP"), svc("b", S.INACTIVE, label="DHCP"), svc("c", S.UNCHECKED, label="HTTP"),
                     svc("d", S.UNCHECKED, label="NTP", needed=False), svc("e", S.INACTIVE, label="syslog", needed=False)])
    assert got == (S.BLOCKED, "TFTP כבוי, הסבב ייכשל; DHCP כבוי, הסבב ייכשל; HTTP לא נבדק")
    assert S.verdict([svc("a", S.INACTIVE, label="TFTP")]) == (S.BLOCKED, "TFTP כבוי, הסבב ייכשל")


def test_an_undecided_and_a_ready_verdict_say_why_and_who():
    assert S.verdict([svc("a", S.UNCHECKED, label="HTTP", why="ss לא זמין"), svc("b", S.ACTIVE, label="TFTP")]) == (
        S.UNDECIDED, "HTTP לא נבדק: ss לא זמין")
    assert S.verdict([svc("a", S.ACTIVE, label="TFTP"), svc("b", S.ACTIVE, label="HTTP"), svc("c", S.INACTIVE, label="NTP", needed=False)]) == (
        S.READY, "TFTP, HTTP פעילים")


@pytest.mark.parametrize("rows,suffix", [
    ([svc("dhcp", S.INACTIVE, label="DHCP")], True),
    ([svc("tftp", S.INACTIVE, label="TFTP", startable=True)], False),
    ([svc("tftp", S.INACTIVE, label="TFTP", startable=True), svc("dhcp", S.INACTIVE, label="DHCP")], True),
    ([svc("dhcp", S.ACTIVE, label="DHCP")], False),
    ([svc("tftp", S.ACTIVE, label="TFTP"), svc("ntp", S.INACTIVE, label="NTP", needed=False)], False),
    ([svc("dhcp", S.UNCHECKED, label="DHCP")], False)])
def test_the_no_button_note_is_added_only_for_a_needed_service_that_is_down_and_has_no_button(rows, suffix):
    note = " — שירות שאין לו כפתור (DHCP, dnsmasq) מודלק רק במסלול הקיים שלו"
    assert S.health_check(rows)["detail"].endswith(note) is suffix


def test_the_health_row_states_and_the_disabled_button_while_the_round_is_busy():
    ok = S.health_check([svc("tftp", S.ACTIVE, label="TFTP")])
    assert (ok["id"], ok["state"], ok["detail"]) == ("brain_services", "ok", "TFTP פעילים") and "actions" not in ok
    rows = [svc("tftp", S.INACTIVE, label="TFTP", startable=True), svc("http_boot", S.INACTIVE, label="HTTP", startable=True)]
    free = S.health_check(rows)
    assert free["state"] == "warn" and "disabled" not in free["actions"][0]
    assert [(a["id"], a["label_he"], a["url"]) for a in free["actions"]] == [
        ("tftp", "להדליק TFTP", "/api/console/brain/services/tftp/start"), ("http_boot", "להדליק HTTP", "/api/console/brain/services/http_boot/start")]
    busy = S.health_check(rows, "יש סבב פעיל")["actions"]
    assert busy[0]["disabled"] is True and busy[0]["reason_he"] == "יש סבב פעיל", "tftp restarts dnsmasq"
    assert "disabled" not in busy[1], "http does not"


# --- the gate before a round or a wave ---------------------------------------------------------------------------------------------------


def _rows(conn):
    return [d for d in memory.decisions(conn, rule="K13", limit=50) if d["action"] == "SERVICES_FOR_ROUND"]


def test_a_read_is_reused_for_ten_seconds_and_read_again_at_ten(conn):
    lists = iter([[svc("tftp", S.INACTIVE, label="TFTP")], [svc("tftp", S.ACTIVE, label="TFTP")], [svc("tftp", S.INACTIVE, label="TFTP")]])
    reads = []
    S.attach(conn, lambda: reads.append(1) or next(lists))
    got = [S.gate(conn, point="open_round", mono=lambda t=t: t) for t in (100.0, 105.0, 109.9, 110.0)]
    assert got == [S.BLOCKED, S.BLOCKED, S.BLOCKED, S.READY]
    assert len(reads) == 2


def test_the_same_decision_is_recorded_again_after_exactly_thirty_seconds_and_not_before(conn):
    S.attach(conn, lambda: [svc("tftp", S.INACTIVE, label="TFTP")])
    for t in (100.0, 105.0, 129.9, 130.0):
        assert S.gate(conn, point="open_round", mono=lambda t=t: t) == S.BLOCKED
    assert len(_rows(conn)) == 2


def test_a_different_point_or_a_different_reason_is_a_new_decision(conn):
    S.attach(conn, lambda: [svc("tftp", S.INACTIVE, label="TFTP")])
    S.gate(conn, point="open_round", mono=lambda: 100.0)
    S.gate(conn, point="attach_wave", mono=lambda: 101.0)
    assert sorted(r["point"] for r in _rows(conn)) == ["attach_wave", "open_round"]


def test_the_recorded_row_carries_every_service_and_the_shadow_words(conn):
    S.attach(conn, lambda: [svc("tftp", S.INACTIVE, label="TFTP", why="לא מאזין"), svc("ntp", S.ACTIVE, label="NTP", needed=False, why="מאזין")])
    S.gate(conn, point="open_round", round_id="room_9", mono=lambda: 1.0)
    [row] = _rows(conn)
    assert row["evidence"] == ["tftp=inactive: לא מאזין", "ntp=active (לא נדרש): מאזין"]
    assert (row["verdict"], row["mode"], row["round_id"], row["reason"]) == ("BLOCKED", "shadow", "room_9", "TFTP כבוי, הסבב ייכשל")
    assert row["outcome"] == "צל: ההחלטה נרשמה בלבד, שום שירות לא הודלק או כובה"


# --- the operator's button ---------------------------------------------------------------------------------------------------------------


class Ctx:
    def __init__(self, conn):
        self.conn = conn


class Plant:
    """השירותים כפי שהקורא רואה אותם, והפעולה שמשנה אותם."""

    def __init__(self, state=S.INACTIVE):
        self.state = state
        self.calls = []
        self.error = None
        self.flip = True

    def reader(self):
        return [svc("tftp", self.state, label="TFTP", startable=self.state == S.INACTIVE, why="ראיה"),
                svc("http_boot", self.state, label="HTTP", startable=self.state == S.INACTIVE, why="ראיה"),
                svc("dhcp", S.INACTIVE, label="DHCP")]

    def action(self, user):
        self.calls.append(user)
        if isinstance(self.error, Exception):
            raise self.error
        if self.flip:
            self.state = S.ACTIVE
        return self.error


def api(conn, monkeypatch, plant, *, apply="both", busy=None):
    from server.console import auth
    monkeypatch.setattr(auth, "dependencies", lambda c: (None, lambda: ("noc", "admin")))
    table = {"tftp": plant.action, "http_boot": plant.action} if apply == "both" else {}
    app = FastAPI()
    app.include_router(S.create_router(Ctx(conn), plant.reader, table, busy))
    return TestClient(app)


def journal(conn):
    return [tuple(r) for r in conn.execute("SELECT event, detail, user FROM journal ORDER BY id")]


def test_a_service_that_is_not_in_the_list_is_404_and_one_without_a_button_is_409(conn, monkeypatch):
    client = api(conn, monkeypatch, Plant())
    got = client.post("/api/console/brain/services/nope/start")
    assert (got.status_code, got.json()["detail"]) == (404, "אין שירות כזה ברשימה")
    got = client.post("/api/console/brain/services/dhcp/start")
    assert (got.status_code, got.json()["detail"]) == (
        409, "לשירות הזה אין כפתור: DHCP ו-dnsmasq מודלקים רק במסלול הקיים שלהם, עם האישורים שלו")


@pytest.mark.parametrize("state,detail", [(S.ACTIVE, "TFTP: כבר פעיל"), (S.UNCHECKED, "TFTP: המצב לא נבדק (ראיה), ולכן לא מדליקים")])
def test_only_a_service_measured_down_is_started(conn, monkeypatch, state, detail):
    plant = Plant(state)
    got = api(conn, monkeypatch, plant).post("/api/console/brain/services/tftp/start")
    assert (got.status_code, got.json()["detail"]) == (409, detail)
    assert plant.calls == [] and journal(conn) == []


def test_a_live_round_stops_the_start_of_tftp_but_not_of_http(conn, monkeypatch):
    plant = Plant()
    client = api(conn, monkeypatch, plant, busy=lambda: "יש סבב פעיל")
    got = client.post("/api/console/brain/services/tftp/start")
    assert got.status_code == 409 and got.json()["detail"] == (
        "TFTP: לא מדליקים עכשיו, ההדלקה מפעילה מחדש את imagesrv-tftp ואת dnsmasq (ו-DHCP של הוילן איתו) — יש סבב פעיל")
    assert plant.calls == []
    assert client.post("/api/console/brain/services/http_boot/start").status_code == 200 and plant.calls == ["noc"]


def test_a_quiet_busy_check_lets_the_start_through(conn, monkeypatch):
    plant = Plant()
    assert api(conn, monkeypatch, plant, busy=lambda: None).post("/api/console/brain/services/tftp/start").status_code == 200


def test_a_service_with_no_apply_in_this_process_is_409_with_its_name(conn, monkeypatch):
    got = api(conn, monkeypatch, Plant(), apply="none").post("/api/console/brain/services/http_boot/start")
    assert (got.status_code, got.json()["detail"]) == (409, "HTTP: אין חיבור להפעלה בתהליך הזה")
    assert journal(conn) == []


def test_a_start_that_is_proved_is_journalled_once_under_the_asking_user(conn, monkeypatch):
    plant = Plant()
    got = api(conn, monkeypatch, plant).post("/api/console/brain/services/tftp/start")
    assert got.status_code == 200 and got.json() == {"ok": True, "verified": True, "detail": "", "service": "active"}
    assert plant.calls == ["noc"]
    assert journal(conn) == [("port_toggle", "tftp on", "noc")]


def test_a_start_whose_action_failed_says_the_error_and_that_nothing_was_proved(conn, monkeypatch):
    plant = Plant()
    plant.error, plant.flip = "boom", False
    got = api(conn, monkeypatch, plant).post("/api/console/brain/services/tftp/start")
    assert got.json() == {"ok": False, "verified": False, "detail": "boom", "service": "inactive"}
    assert journal(conn) == [("port_toggle", "tftp on", "noc"), ("port_unverified", "tftp want=on applied=False listening=False boom", "noc")]


def test_a_start_that_applied_but_is_not_listening_is_not_ok(conn, monkeypatch):
    plant = Plant()
    plant.flip = False
    got = api(conn, monkeypatch, plant).post("/api/console/brain/services/tftp/start")
    assert got.json() == {"ok": False, "verified": False, "detail": "", "service": "inactive"}
    assert journal(conn)[-1] == ("port_unverified", "tftp want=on applied=True listening=False", "noc")


def test_a_start_that_reported_an_error_but_is_listening_is_not_ok_either(conn, monkeypatch):
    plant = Plant()
    plant.error = "late warning"
    got = api(conn, monkeypatch, plant).post("/api/console/brain/services/tftp/start")
    assert got.json() == {"ok": False, "verified": True, "detail": "late warning", "service": "active"}
    assert journal(conn)[-1] == ("port_unverified", "tftp want=on applied=False listening=True late warning", "noc")


def test_an_action_that_raises_is_the_fixed_failure_text_and_never_a_500(conn, monkeypatch):
    plant = Plant()
    plant.error, plant.flip = RuntimeError("secret detail"), False
    got = api(conn, monkeypatch, plant).post("/api/console/brain/services/tftp/start")
    assert got.status_code == 200
    assert got.json()["detail"] == "ההפעלה נכשלה — הפרטים ביומן השרת" == S.TOGGLE_FAILED
    assert "secret detail" not in got.text
    assert journal(conn)[-1] == ("port_unverified", "tftp want=on applied=False listening=False ההפעלה נכשלה — הפרטים ביומן השרת", "noc")


def test_the_listener_apply_returns_the_error_text_or_none_and_none_without_a_manager():
    from server.net import ports

    class Listeners:
        def __init__(self, exc=None):
            self.exc, self.asked = exc, []

        def request(self, port_id, want):
            self.asked.append((port_id, want))
            if self.exc:
                raise self.exc

    assert S.listener_apply(None, "http_boot") is None
    ok = Listeners()
    assert S.listener_apply(ok, "http_boot")("noc") is None and ok.asked == [("http_boot", True)]
    bad = Listeners(ports.ListenerError("port taken"))
    assert S.listener_apply(bad, "http_boot")("noc") == "port taken"


def test_the_busy_reason_names_what_is_live_and_a_failed_check_is_busy(monkeypatch):
    from server.rounds import room_state

    class Store:
        def __init__(self, waves=(), pulls=(), spent=()):
            self.waves, self.pulls, self.done = list(waves), list(pulls), set(spent)

        def active_broadcasts(self):
            return self.waves

        def _spent(self, row):
            return row in self.done

        def active_pulls(self):
            return self.pulls

    class Cx:
        conn = object()

        def __init__(self, store):
            self.store = store
    monkeypatch.setattr(room_state, "active_round", lambda conn: None)
    assert S.busy_reason(Cx(Store())) is None
    assert S.busy_reason(Cx(Store(waves=["w1"], spent=["w1"]))) is None, "a finished wave kept for its summary is not live"
    assert S.busy_reason(Cx(Store(waves=["w1", "w2"], spent=["w1"]))) == "יש גל פעיל"
    assert S.busy_reason(Cx(Store(pulls=["p"]))) == "יש משיכה פעילה"
    monkeypatch.setattr(room_state, "active_round", lambda conn: {"id": "r"})
    assert S.busy_reason(Cx(Store())) == "יש סבב פעיל"

    def boom(conn):
        raise RuntimeError("db gone")
    monkeypatch.setattr(room_state, "active_round", boom)
    assert S.busy_reason(Cx(Store())) == "לא ניתן לבדוק אם יש סבב פעיל"
