"""#3132 (A-ISV-31): a file that ends before the length the response promised closes the connection and says so."""
import logging

from server.interserver import api


class _Conn:
    def __init__(self):
        self.out = b""

    def sendall(self, data):
        self.out += data


def _serve(monkeypatch, tmp_path, file_size, promised):
    path = tmp_path / "part.img"
    path.write_bytes(b"x" * file_size)
    plan = api.FilePlan(path=path, status=200, start=0, end=promised - 1, total=promised)
    monkeypatch.setattr(api, "image_file_plan", lambda *a, **k: plan)
    server = api.InterserverTLSServer.__new__(api.InterserverTLSServer)
    server.ctx = None
    conn = _Conn()
    keep = server._send_file(conn, None, "/api/interserver/v1/images/i/files/part.img", {})
    return keep, conn


def test_a_file_that_shrank_after_the_plan_closes_the_connection_and_says_so(monkeypatch, tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver"):
        keep, conn = _serve(monkeypatch, tmp_path, file_size=10, promised=25)
    assert keep is False
    said = [r.getMessage() for r in caplog.records]
    assert len(said) == 1 and "10 of the 25" in said[0] and "part.img" in said[0], said


def test_a_whole_file_keeps_the_connection_and_says_nothing(monkeypatch, tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver"):
        keep, conn = _serve(monkeypatch, tmp_path, file_size=25, promised=25)
    assert keep is True and not caplog.records
    assert conn.out.endswith(b"x" * 25)
