"""#5345 -- negative control for `deploy/release-signers`.

The file is the trust anchor of the update button: `tools/server-upgrade.sh` refuses every tag that is not
signed by a key in it, and reads it from the INSTALLED tree, so what it says today is what every server
believes.  `test_release_signing_1277.py` proves the verifier with keys the tests make; nothing proved that
the key in the real file is the release key and only that.  A changed character in the base64, a second
line, a principal that may sign for more than git, or a key that is not an Ed25519 key all left every test
green.

The fingerprint below is the one the release tag line prints (`signed: imagectl-release SHA256:...`, see
docs/lab/release-signing.md).  Rotating the release key is a deliberate act that changes this file, the docs
and this constant together; this test is what makes it impossible to do by accident.
"""

from __future__ import annotations

import base64
import importlib.util
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SIGNERS = ROOT / "deploy" / "release-signers"
VERIFIER = ROOT / "tools" / "verify-release-tag.py"
RELEASE_KEY_FINGERPRINT = "SHA256:0Xax3CpV/GPAGvOqP+InkJ9rs3bfG+JMT7FsbMEDiEo"


def _verifier():
    spec = importlib.util.spec_from_file_location("verify_release_tag_5345", VERIFIER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _lines() -> list[list[str]]:
    text = SIGNERS.read_text(encoding="utf-8")
    return [line.split() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def test_the_real_file_holds_exactly_one_signer_and_it_is_the_release_key():
    verifier = _verifier()
    signers = verifier.load_signers(str(SIGNERS))
    assert [principal for principal, _ in signers] == ["imagectl-release"]
    assert verifier.fingerprint(signers[0][1]) == RELEASE_KEY_FINGERPRINT


def test_there_is_one_data_line_and_it_has_the_five_fields_in_order():
    rows = _lines()
    assert len(rows) == 1, rows
    principal, option, key_type, key, comment = rows[0]
    assert (principal, option, key_type, comment) == ("imagectl-release", 'namespaces="git"', "ssh-ed25519", "imagectl-release")
    assert key.startswith("AAAAC3NzaC1lZDI1NTE5AAAA")


def test_the_key_is_an_ed25519_public_key_whole_and_says_so_inside():
    blob = base64.b64decode(_lines()[0][3], validate=True)
    name = b"ssh-ed25519"
    assert blob == struct.pack(">I", len(name)) + name + struct.pack(">I", 32) + blob[-32:]
    assert len(blob) == 4 + len(name) + 4 + 32
    assert blob[-32:] != bytes(32), "an all-zero key is not a key"


def test_the_key_may_sign_git_objects_and_nothing_else():
    assert _lines()[0][1] == 'namespaces="git"'


def test_the_file_carries_no_private_key_and_no_other_pem_material():
    text = SIGNERS.read_text(encoding="utf-8")
    for needle in ("PRIVATE", "BEGIN ", "END ", "openssh-key-v1"):
        assert needle not in text, needle


def test_the_file_is_utf8_without_a_bom_with_unix_line_ends_and_one_final_newline():
    raw = SIGNERS.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw and b"\t" not in raw
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    assert all(line == line.rstrip() for line in raw.decode("utf-8").splitlines()), "a trailing space"


def test_every_line_is_a_comment_or_the_one_key_line():
    for line in SIGNERS.read_text(encoding="utf-8").splitlines():
        assert line == "" or line.startswith(("#", "imagectl-release ")), line
