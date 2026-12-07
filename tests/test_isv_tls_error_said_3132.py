"""#3132 (A-ISV-49): a TLS error that ends an interserver connection is said in the log, not dropped in silence."""
import logging
import socket
import time

import pytest

pytest.importorskip("OpenSSL", reason="pyOpenSSL is needed for the inter-server mTLS (#740)")

from test_interserver_cap_3084 import per_addr_secondary  # noqa: F401


def test_a_peer_that_does_not_speak_tls_leaves_a_line_with_its_address(per_addr_secondary, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.interserver"):
        with socket.create_connection(("127.0.0.1", per_addr_secondary["port"]), timeout=5) as sock:
            sock.sendall(b"GET / HTTP/1.0\r\n\r\n")
            local = sock.getsockname()[1]
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if any("TLS connection" in r.getMessage() for r in caplog.records):
                    break
                time.sleep(0.05)
    said = [r.getMessage() for r in caplog.records if "TLS connection" in r.getMessage()]
    assert said and f"127.0.0.1:{local}" in said[0] and "Error" in said[0], said
