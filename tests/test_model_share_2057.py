"""#2057 (Nadav 01/12): voluntary sharing of computer models and disk speeds -- off by default, a model and a rate only,
and the server never sends anything: it builds a text and a link, and the administrator sends it himself (23/10)."""
from __future__ import annotations

import json
import re
import socket
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from server import db
from server.system import model_share as ms

MAC = "aa:bb:cc:dd:ee:01"
SERIAL = "WD-WCC4N1234567"
HOST = "LAB1-07"
IP = "10.55.0.77"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "x.db")
    c.execute("INSERT INTO net_devices (mac, ip, description) VALUES (?,?,?)", (MAC, IP, HOST))
    inv = json.dumps({"dmi": {"product_name": "OptiPlex 7090", "sys_vendor": "Dell Inc."}})
    c.execute("INSERT INTO machine_inventory (mac, seen_at, inventory_json) VALUES (?,?,?)", (MAC, db.now_iso(), inv))
    for i, (model, mbps) in enumerate([("WDC WDS240G2G0A", 400), ("WDC WDS240G2G0A", 420), ("WDC WDS240G2G0A", 380),
                                       ("ST500DM002", 90)]):
        c.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES (?,?,?,?,?,?)",
                  (f"s{i}", SERIAL if i == 0 else f"S{i}", model, MAC, mbps, db.now_iso()))
    c.commit()
    return c


def _text(rep):
    return json.dumps(rep, ensure_ascii=False)


# --- off by default -----------------------------------------------------------------


def test_off_unless_the_exact_word_true(conn):
    assert ms.enabled(conn) is False
    for raw in ("True", "1", "yes", "", "false"):
        db.set_setting(conn, ms.SETTING, raw)
        assert ms.enabled(conn) is False, raw
    db.set_setting(conn, ms.SETTING, "true")
    assert ms.enabled(conn) is True


# --- what is in the report ----------------------------------------------------------


def test_the_report_is_models_and_rates_only(conn):
    rep = ms.report(conn)
    assert rep["schema"] == 1
    assert rep["disks"] == [{"model": "ST500DM002", "median_mbps": 90, "samples": 1},
                            {"model": "WDC WDS240G2G0A", "median_mbps": 400, "samples": 3}]
    assert rep["computers"] == ["OptiPlex 7090"]
    assert rep["omitted"] == {"disks": 0, "computers": 0}
    assert set(rep) == {"schema", "disks", "computers", "omitted"}
    for d in rep["disks"]:
        assert set(d) == {"model", "median_mbps", "samples"}


def test_no_mac_no_name_no_ip_no_serial_anywhere_in_the_text_or_the_link(conn):
    rep = ms.report(conn)
    everything = _text(rep) + ms.export_text(rep) + ms.github_link(rep)["url"]
    for secret in (MAC, MAC.replace(":", ""), SERIAL, HOST, IP):
        assert secret.lower() not in everything.lower(), secret


@pytest.mark.parametrize("model, ok", [
    ("OptiPlex 7090", True), ("WDC WDS240G2G0A", True), ("Dell Inc. (board 0X1)", True),
    ("host 10.55.0.77 box", False), ("AA:BB:CC:DD:EE:01", False), ("aa-bb-cc-dd-ee-01", False), ("aabbccddeeff", False),
    ("LAB1-07 desktop", False), ("lab1-07", False), ("", False), ("   ", False), ("x" * 81, False), ("a\x00b", False),
    (None, False), (5, False), (["x"], False)])
def test_a_model_that_looks_like_an_identity_is_not_sent(model, ok):
    got = ms.clean(model, ["lab1-07"])
    assert (got is not None) is ok


def test_a_model_with_a_known_name_is_left_out_and_counted(conn):
    conn.execute("UPDATE machine_inventory SET inventory_json = ?",
                 (json.dumps({"dmi": {"product_name": f"{HOST} custom"}}),))
    conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES ('z','Z9',?,?,50,?)",
                 (f"box {IP}", MAC, db.now_iso()))
    conn.commit()
    rep = ms.report(conn)
    assert rep["computers"] == [] and rep["omitted"] == {"disks": 1, "computers": 1}
    assert HOST not in _text(rep) and IP not in _text(rep)


# --- the server never sends ---------------------------------------------------------


def test_the_module_cannot_open_a_connection():
    src = Path(ms.__file__).read_text(encoding="utf-8")
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("#"))
    imports = set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", code, re.M))
    assert not imports & {"socket", "ssl", "http", "http.client", "urllib.request", "requests", "httpx", "smtplib",
                          "subprocess", "aiohttp"}, imports


def test_building_everything_works_with_every_socket_forbidden(conn, monkeypatch):
    def no(*a, **k):
        raise AssertionError("a connection was attempted")
    monkeypatch.setattr(socket, "socket", no)
    monkeypatch.setattr(socket, "create_connection", no)
    monkeypatch.setattr(socket, "getaddrinfo", no)
    rep = ms.report(conn)
    ms.export_text(rep)
    assert ms.github_link(rep)["url"].startswith("https://github.com/")


# --- the link -----------------------------------------------------------------------


def test_the_link_opens_a_new_discussion_in_the_public_repo_with_the_report_filled_in(conn):
    rep = ms.report(conn)
    link = ms.github_link(rep)
    parts = urlsplit(link["url"])
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "github.com", "/NadavOked/ImageSrv/discussions/new")
    q = parse_qs(parts.query)
    assert q["category"] == ["hardware-reports"]
    body = q["body"][0]
    assert body.startswith("```json\n") and body.endswith("```\n")
    assert json.loads(body[len("```json\n"):-len("```\n")]) == rep
    assert link["with_text"] is True and len(link["url"]) <= ms.MAX_URL


def test_a_report_too_long_for_an_address_gives_a_link_without_the_text(conn):
    for i in range(400):
        conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES (?,?,?,?,?,?)",
                     (f"L{i}", f"L{i}", f"Disk model number {i:04d}", MAC, 100, db.now_iso()))
    conn.commit()
    rep = ms.report(conn)
    link = ms.github_link(rep)
    assert link["with_text"] is False and len(link["url"]) <= ms.MAX_URL
    assert "body" not in parse_qs(urlsplit(link["url"]).query)
    assert len(rep["disks"]) > 400, "the whole report is still there for the file"


# --- the API ------------------------------------------------------------------------


def test_api_is_off_by_default_shows_what_would_be_sent_and_refuses_the_file(server):
    admin = server["admin"]
    got = admin.get("/api/console/model-sharing").json()
    assert got["enabled"] is False and got["github"] is None and got["public"] is True
    assert got["report"]["schema"] == 1
    off = admin.get("/api/console/model-sharing/export")
    assert off.status_code == 200 and json.loads(off.text) == got["report"], "the file is available while sharing is off, and is what the screen shows"
    assert admin.get("/api/console/settings").json()[ms.SETTING] == "false"


def test_api_on_gives_the_link_and_the_file_and_journals_the_export(server):
    admin = server["admin"]
    assert admin.post("/api/console/settings", json={ms.SETTING: True}).status_code == 200
    got = admin.get("/api/console/model-sharing").json()
    assert got["enabled"] is True and got["github"]["url"].startswith("https://github.com/NadavOked/ImageSrv/discussions/new")
    resp = admin.get("/api/console/model-sharing/export")
    assert resp.status_code == 200 and "attachment" in resp.headers["content-disposition"]
    assert json.loads(resp.text)["schema"] == 1
    rows = server["ctx"].conn.execute("SELECT detail FROM journal WHERE event = 'model_share_export'").fetchall()
    assert len(rows) == 1
    assert "בייט" in rows[0][0], rows[0][0]   # the console shows the detail as is: no English "bytes" in a Hebrew journal


def test_api_deploy_may_not_see_or_change_anything(server):
    deploy = server["deploy"]
    assert deploy.get("/api/console/model-sharing").status_code == 403
    assert deploy.get("/api/console/model-sharing/export").status_code == 403
    assert deploy.post("/api/console/settings", json={ms.SETTING: "true"}).status_code == 403
