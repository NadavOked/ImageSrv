"""#3132 (A-SYS-14) -- `write_credential_0600` says the bytes it wrote and the seconds it took, and never the token.

Pure (no TLS). The live half, for A-NET-25, is `tests/test_interserver_measured_live_3132.py`.
"""

from __future__ import annotations

import logging
import re

from server.interserver import auth as interserver_auth


def test_a_credential_file_write_says_bytes_and_seconds_and_not_the_token(tmp_path, caplog):
    token = "s3cr3t-token-value"
    with caplog.at_level(logging.INFO, logger=interserver_auth.log.name):
        interserver_auth.write_credential_0600(tmp_path / "sn_x.token", token)
    (line,) = [r.getMessage() for r in caplog.records if r.name == interserver_auth.log.name]
    assert re.search(r"credential file written: %d bytes in \d+\.\d{3}s" % len(token), line), line
    assert token not in line
    assert "sn_x" not in line
