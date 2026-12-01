"""#1751 (Nadav 30/11): the alert mails against a mail server that really speaks TLS.

``tests/test_email_alerts_1751.py`` talks to a plain-text fake, so the two
encrypted paths of ``email_alerts.send`` -- STARTTLS (Office 365, Gmail on 587)
and implicit TLS (465) -- were never walked to the end: its fake answers 454 to
STARTTLS. This file puts a real handshake under them, on 127.0.0.1, with no new
dependency (stdlib ``ssl`` and ``socketserver``; ``smtpd`` is gone in 3.12).

What is pinned here:
* STARTTLS comes **before** AUTH, and the password and the mail travel only
  inside the encrypted channel (the server refuses AUTH in the clear and
  records what it saw);
* implicit TLS delivers the same mail;
* a certificate the client does not trust stops the send **before** the
  password leaves: no AUTH, no mail, a failure said in Hebrew;
* the whole alert path (queue, stored 0600 password, he + en recipients,
  ``deliver_due``) delivers over STARTTLS with the right text per language.
"""

from __future__ import annotations

import base64
import socket
import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email import message_from_bytes
from email.header import decode_header, make_header

import pytest

from server.db import connect
from server.interserver import auth as interserver_auth
from server.system import email_alerts as ea
from server.system import email_config as ec

T0 = datetime(2026, 11, 30, 10, 0, 0, tzinfo=timezone.utc)
RCPTS = ["nadav@college.test", "it@college.test"]
USER, PASSWORD = "svc@college.test", "Pw-1751-tls"


class TLSMailServer:
    """A small SMTP server with a real TLS handshake. ``implicit`` = TLS from the
    first byte (465); otherwise it offers STARTTLS and offers AUTH only inside it.
    Every command, every AUTH and every message is recorded with whether the
    channel was encrypted at that moment."""

    def __init__(self, tmp_path, *, implicit: bool = False):
        self.implicit = implicit
        self.cert_pem, key_pem = interserver_auth.generate_self_signed(
            "smtp.college.test", ip_sans=["127.0.0.1"])
        cert_file, key_file = tmp_path / "smtp.crt", tmp_path / "smtp.key"
        cert_file.write_bytes(self.cert_pem)
        key_file.write_bytes(key_pem)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(str(cert_file), str(key_file))
        self.commands: list[tuple[str, bool]] = []
        self.auth: list[tuple[str, str, bool]] = []
        self.auth_refused_in_clear = 0
        self.handshake_failures = 0
        self.messages: list[dict] = []
        owner = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                sock, encrypted = self.request, False
                try:
                    if owner.implicit:
                        sock, encrypted = owner.tls.wrap_socket(sock, server_side=True), True
                    self.talk(sock, encrypted)
                except (ssl.SSLError, ConnectionError, TimeoutError):
                    owner.handshake_failures += 1          # a client that walked away mid-handshake

            def talk(self, sock, encrypted):
                reader = sock.makefile("rb")

                def say(*lines):
                    sock.sendall("".join(line + "\r\n" for line in lines).encode())

                say("220 smtp.college.test ESMTP")
                mail_from, rcpts = None, []
                while True:
                    raw = reader.readline()
                    if not raw:
                        return
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    verb = line.split(" ", 1)[0].upper()
                    owner.commands.append((verb, encrypted))
                    if verb in ("EHLO", "HELO"):
                        caps = ["250-smtp.college.test"]
                        if not encrypted:
                            caps.append("250-STARTTLS")
                        else:
                            caps.append("250-AUTH PLAIN")
                        say(*caps, "250 8BITMIME")
                    elif verb == "STARTTLS":
                        say("220 2.0.0 ready to start TLS")
                        reader.close()
                        sock, encrypted = owner.tls.wrap_socket(sock, server_side=True), True
                        reader = sock.makefile("rb")
                    elif verb == "AUTH":
                        if not encrypted:
                            owner.auth_refused_in_clear += 1
                            say("530 5.7.0 Must issue a STARTTLS command first")
                            continue
                        _, user, password = base64.b64decode(line.split()[-1]).decode().split("\0")
                        owner.auth.append((user, password, encrypted))
                        say("235 2.7.0 Authentication successful")
                    elif verb == "MAIL":
                        mail_from, rcpts = line.split(":", 1)[1].strip().strip("<>"), []
                        say("250 2.1.0 ok")
                    elif verb == "RCPT":
                        rcpts.append(line.split(":", 1)[1].strip().strip("<>"))
                        say("250 2.1.5 ok")
                    elif verb == "DATA":
                        say("354 end with <CRLF>.<CRLF>")
                        body = b""
                        while True:
                            chunk = reader.readline()
                            if chunk in (b".\r\n", b""):
                                break
                            body += chunk[1:] if chunk.startswith(b"..") else chunk   # dot-unstuffing
                        owner.messages.append({"from": mail_from, "rcpts": rcpts, "raw": body,
                                               "encrypted": encrypted})
                        say("250 2.0.0 queued")
                    elif verb == "QUIT":
                        say("221 2.0.0 bye")
                        return
                    else:
                        say("250 ok")

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)

    @property
    def verbs(self) -> list[str]:
        return [verb for verb, _ in self.commands]


@pytest.fixture()
def conn(tmp_path):
    (tmp_path / "data").mkdir()
    return connect(tmp_path / "data" / "imagesrv.db")


@pytest.fixture()
def make_server(tmp_path):
    made = []

    def make(**kw):
        made.append(TLSMailServer(tmp_path, **kw))
        return made[-1]

    yield make
    for srv in made:
        srv.close()


@pytest.fixture()
def trust(monkeypatch):
    """The client trusts exactly the test server's certificate -- the same
    verification (chain and host name) ``send`` always does, with a private anchor."""
    real = ssl.create_default_context

    def install(srv):
        monkeypatch.setattr(ea.ssl, "create_default_context",
                            lambda *a, **k: real(cadata=srv.cert_pem.decode()))
    return install


def account(srv, **over) -> dict:
    acc = {"id": "acc_test", "name": "בדיקה", "provider": "custom", "host": "127.0.0.1",
           "port": srv.port, "security": "starttls", "auth": "password", "username": USER,
           "from_addr": "imagesrv@college.test", "oauth_client_id": "", "oauth_tenant": "organizations"}
    acc.update(over)
    return acc


def subject_of(raw: bytes) -> str:
    return str(make_header(decode_header(message_from_bytes(raw)["Subject"])))


def text_of(raw: bytes) -> str:
    msg = message_from_bytes(raw)
    part = next(p for p in msg.walk() if p.get_content_type() == "text/plain")
    return part.get_payload(decode=True).decode("utf-8")


def message(conn, acc, kind="round_failed", items=("סבב 1 נכשל: כונן sdb", "סבב 2 נכשל")):
    return ea.build_message(conn, "he", acc["from_addr"], RCPTS, kind, list(items))


def test_starttls_comes_before_auth_and_everything_after_it_is_encrypted(conn, make_server, trust):
    srv = make_server()
    trust(srv)
    acc = account(srv)
    result = ea.send(acc, RCPTS, message(conn, acc), password=PASSWORD)
    assert (result.ok, result.code) == (True, 250)
    verbs = srv.verbs
    assert verbs[:4] == ["EHLO", "STARTTLS", "EHLO", "AUTH"]
    assert verbs.index("STARTTLS") < verbs.index("AUTH") < verbs.index("MAIL") < verbs.index("DATA")
    assert [enc for verb, enc in srv.commands if verb in ("AUTH", "MAIL", "RCPT", "DATA")] == [True] * 5
    assert srv.auth == [(USER, PASSWORD, True)] and srv.auth_refused_in_clear == 0
    got = srv.messages[0]
    assert got["encrypted"] is True and got["from"] == acc["from_addr"] and got["rcpts"] == RCPTS
    assert "סבב שיכפול נכשל" in subject_of(got["raw"])
    assert message_from_bytes(got["raw"])["To"] == ", ".join(RCPTS)
    body = text_of(got["raw"])
    assert "• סבב 1 נכשל: כונן sdb" in body and "• סבב 2 נכשל" in body


def test_implicit_tls_delivers_the_same_mail(conn, make_server, trust):
    srv = make_server(implicit=True)
    trust(srv)
    acc = account(srv, security="tls")
    result = ea.send(acc, RCPTS, message(conn, acc), password=PASSWORD)
    assert (result.ok, result.code) == (True, 250)
    assert "STARTTLS" not in srv.verbs and all(enc for _, enc in srv.commands)
    assert srv.auth == [(USER, PASSWORD, True)]
    got = srv.messages[0]
    assert got["encrypted"] is True and got["rcpts"] == RCPTS
    assert "• סבב 2 נכשל" in text_of(got["raw"])


@pytest.mark.parametrize("security", ["starttls", "tls"])
def test_a_certificate_the_client_does_not_trust_stops_the_send_before_the_password(
        conn, make_server, security):
    srv = make_server(implicit=security == "tls")          # no `trust`: a self-signed certificate
    acc = account(srv, security=security)
    result = ea.send(acc, RCPTS, message(conn, acc), password=PASSWORD)
    assert result.ok is False and result.code is None
    assert "לא אומתה" in result.message and PASSWORD not in result.message
    assert srv.auth == [] and srv.auth_refused_in_clear == 0
    assert "AUTH" not in srv.verbs and "MAIL" not in srv.verbs and srv.messages == []


def test_the_whole_alert_path_delivers_over_starttls_with_the_stored_password(
        conn, tmp_path, make_server, trust):
    srv = make_server()
    trust(srv)
    acc = account(srv)
    rule = {"id": "rule_all", "name": "הכול", "enabled": True, "account_id": acc["id"],
            "categories": list(ec.CATEGORIES), "min_severity": "info",
            "recipients": [{"address": "nadav@college.test", "lang": "he"},
                           {"address": "vendor@partner.test", "lang": "en"}]}
    ec.save(conn, {"accounts": [acc], "rules": [rule]})
    data_dir = tmp_path / "data"
    ec.write_secret(data_dir, acc["id"], "password", PASSWORD)

    ea.enqueue(conn, "round_failed", lambda lang: "סבב 1: כונן sdb" if lang == "he" else "round 1: drive sdb", now=T0)
    ea.enqueue(conn, "round_failed", lambda lang: "סבב 2" if lang == "he" else "round 2",
               now=T0 + timedelta(seconds=10))
    ea.deliver_due(conn, data_dir, now=T0 + timedelta(seconds=ea.GATHER_SECONDS))

    assert [r["state"] for r in conn.execute("SELECT state FROM email_queue ORDER BY id")] == ["sent", "sent"]
    assert srv.auth == [(USER, PASSWORD, True)] * 2
    by_rcpt = {m["rcpts"][0]: m for m in srv.messages}
    assert set(by_rcpt) == {"nadav@college.test", "vendor@partner.test"}
    assert all(m["encrypted"] for m in srv.messages)
    he, en = by_rcpt["nadav@college.test"]["raw"], by_rcpt["vendor@partner.test"]["raw"]
    assert subject_of(he).startswith("[ImageSrv]") and "סבב שיכפול נכשל (2)" in subject_of(he)
    assert "• סבב 1: כונן sdb" in text_of(he) and "• סבב 2" in text_of(he)
    assert "Cloning round failed (2)" in subject_of(en)   # two events, one mail
    assert "• round 1: drive sdb" in text_of(en) and "• round 2" in text_of(en)
    sent = [r["detail"] for r in conn.execute("SELECT detail FROM journal WHERE event = 'email_alert_sent'")]
    assert len(sent) == 2 and all("קוד 250" in d for d in sent) and not any(PASSWORD in d for d in sent)


def test_the_test_server_is_really_listening_with_tls(make_server):
    """Guard against a vacuous green: the plain-text socket sees a STARTTLS offer
    and nothing else, so the tests above cannot have passed over a plain channel."""
    srv = make_server()
    with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as sock:
        reader = sock.makefile("rb")
        assert reader.readline().startswith(b"220 ")
        sock.sendall(b"EHLO probe\r\n")
        lines = []
        while True:
            line = reader.readline().decode()
            lines.append(line)
            if line[3:4] == " ":
                break
        sock.sendall(b"AUTH PLAIN AGEAYg==\r\n")
        refusal = reader.readline().decode()
    assert any("STARTTLS" in line for line in lines) and not any("AUTH" in line for line in lines)
    assert refusal.startswith("530 ")
