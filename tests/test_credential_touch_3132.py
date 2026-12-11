"""#3132 (Closes) -- row A-SYS-14 of the table: the temp-file write of a credential (key exchange) says its bytes and time.

``touch credential write: ms=<n> bytes=<n>``. The token itself is never in the line, and a write that fails is noted
``failed=<exception>`` and still raises (nothing is swallowed).
"""

from __future__ import annotations

import logging
import re

import pytest

from server.interserver import auth as interserver_auth

TOUCH = "imagesrv.touch"


def lines(caplog, name):
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def test_a_credential_write_says_its_bytes_and_never_the_token(tmp_path, seen):
    token = "s3cr3t-token-" + "ab" * 16
    interserver_auth.write_credential_0600(tmp_path / "node.token", token)
    assert (tmp_path / "node.token").read_text() == token
    (line,) = lines(seen, "credential write")
    assert re.fullmatch(r"touch credential write: ms=\d+ bytes=%d" % len(token), line), line
    assert token not in seen.text


def test_a_credential_write_that_fails_is_said_and_still_raises(tmp_path, seen):
    with pytest.raises(OSError):
        interserver_auth.write_credential_0600(tmp_path / "no-such-dir" / "node.token", "tok")
    (line,) = lines(seen, "credential write")
    assert re.search(r"ms=\d+ failed=(FileNotFoundError|NotADirectoryError|OSError)\b", line), line
