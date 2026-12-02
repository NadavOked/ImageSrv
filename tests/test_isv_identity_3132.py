"""#3132: an interserver identity whose certificate or key file is gone says so, instead of handing the TLS context a bare `None`."""
import logging

from server.interserver import storage_nodes


def test_a_missing_certificate_or_key_file_is_said_and_stays_none(tmp_path, caplog):
    cert = tmp_path / "server.crt"
    cert.write_bytes(b"CERT")
    row = {"server_cert_ref": str(cert), "server_key_ref": str(tmp_path / "gone.key")}
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver"):
        out = storage_nodes._identity_with_pem(row)
    assert out["cert_pem"] == b"CERT" and out["key_pem"] is None
    said = [r.getMessage() for r in caplog.records]
    assert len(said) == 1 and "key_pem" in said[0] and "gone.key" in said[0], said


def test_both_files_present_say_nothing(tmp_path, caplog):
    for name in ("a.crt", "a.key"):
        (tmp_path / name).write_bytes(name.encode())
    row = {"server_cert_ref": str(tmp_path / "a.crt"), "server_key_ref": str(tmp_path / "a.key")}
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver"):
        out = storage_nodes._identity_with_pem(row)
    assert (out["cert_pem"], out["key_pem"]) == (b"a.crt", b"a.key") and not caplog.records
