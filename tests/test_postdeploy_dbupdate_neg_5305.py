"""#5305 -- negative control for `agent/lib/postdeploy/dbupdate.sh`: the mutants that survived `test_dbupdate_86.py`.

Every refusal of `db_update_apply` ends with `return 1`; the old table checked 13 of them. A mutant that turns the
`return 1` of one of the others into `return 0` says "applied" to its caller with nothing written, so each is a test here:

* the manifest sha is not 64 lower-case hex digits -> `test_a_sha_that_is_not_64_hex_digits_is_refused`
* the image has no list of CAs -> `test_an_empty_ca_list_is_refused`
* db / KEK cannot be decoded -> `test_a_db_that_cannot_be_decoded_is_refused`, `test_a_kek_that_cannot_be_decoded_is_refused`
* the KEK certificate cannot be written for openssl -> `test_a_kek_certificate_that_cannot_be_prepared_is_refused`
* the update is not downloaded -> `test_an_update_that_is_not_downloaded_is_refused`
* the payload is not an EFI_VARIABLE_AUTHENTICATION_2 (revision/type, the PKCS#7 guid, no ESL after the signature,
  a signature too long to wrap) -> `test_a_payload_that_is_not_a_signed_variable_is_refused_as_such`
* the certificates of the update cannot be decoded -> `test_an_update_whose_certificates_cannot_be_decoded_is_refused`
* the write file cannot be made -> `test_a_write_file_that_cannot_be_made_is_refused`

The parse mutants (`return 1` -> `return 0` in `_du_parse`, `-lt` -> `-le` in the length checks) are told apart from the
signature check that comes after by the REASON, not by rc: the mutant is refused too, later, for another reason.

Equivalent, and not tested:
* `_dz=$(wc -c < "$_dp") || return 1` -> `return 0` (line 43): `payload.bin` was written by the download two lines
  before; `wc -c` of a file that is there does not fail.
* `_dl=$(_bc_u32 "$_dp" 16) || return 1` -> `return 0` (line 44): `_bc_u32` fails only below 20 bytes, and then
  the `od -j 20` of the next line reads nothing, which is not `0002f10e`: refused there, with the same reason.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
from pathlib import Path

import pytest
import test_dbupdate_86 as base
from test_dbupdate_86 import (
    ATTRS,
    GLOBAL,
    NEW_CA,
    PKCS7,
    TS,
    apply,
    assert_untouched,
    esl,
    posix,
    stage,
)

pki = base.pki   # the module-scoped fixture of the file this one extends
PARSE = "אינו משתנה מאומת חתום"


def refused(s: dict, r: dict, why: str, *, chattr_tried: bool = False) -> None:
    assert "rc=1" in r["out"], r["out"] + r["proc"].stderr + r["log"]
    assert r["report"]["state"] == "refused", r["report"]
    assert why in r["report"]["reason"], r["report"]
    assert_untouched(s, r, chattr_tried)


def restage(s: dict, blob: bytes) -> None:
    """The server serves ``blob``, and the manifest names its sha."""
    (s["fw"] / "payload").write_bytes(blob)
    manifest = {"boot_ca": [NEW_CA], "db_update": {"file": "db-update.bin", "sha256": hashlib.sha256(blob).hexdigest()}}
    s["manifest"].write_text(json.dumps(manifest), encoding="utf-8")


def rewrite(s: dict, name: str, data: bytes) -> None:
    (s["efivars"] / name).write_bytes(data)
    s["before"][name] = data


def wrapper(s: dict, name: str, match: str, real: str) -> None:
    """A command that fails when its arguments match, and is the real one otherwise."""
    path = s["tools"] / name
    path.write_text(f'#!/bin/sh\ncase "$*" in {match}) echo "{name}: refused" >&2; exit 1 ;; esac\n'
                    f'exec {posix(Path(shutil.which(real)))} "$@"\n', encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.mark.parametrize("sha", ["ab" * 10, "A" * 64], ids=["too-short", "upper-case"])
def test_a_sha_that_is_not_64_hex_digits_is_refused(tmp_path, pki, sha):
    s = stage(tmp_path, pki, manifest_sha=sha)
    refused(s, apply(s), "ה-sha256 של עדכון ה-db במניפסט")


def test_an_empty_ca_list_is_refused(tmp_path, pki):
    s = stage(tmp_path, pki)
    (s["run"] / "bootca-required.txt").write_text("", encoding="utf-8")
    refused(s, apply(s), "אין רשימת CA")


def test_a_db_that_cannot_be_decoded_is_refused(tmp_path, pki):
    s = stage(tmp_path, pki)
    rewrite(s, "db-d719b2cb-3d3a-4596-a3bc-dad00e67656f", ATTRS + b"junk")
    refused(s, apply(s), "לא ניתן לפענח את UEFI db")


def test_a_kek_that_cannot_be_decoded_is_refused(tmp_path, pki):
    s = stage(tmp_path, pki)
    rewrite(s, f"KEK-{GLOBAL}", ATTRS + b"junk")
    refused(s, apply(s), "לא ניתן לקרוא או לפענח את KEK")


def test_a_kek_certificate_that_cannot_be_prepared_is_refused(tmp_path, pki):
    s = stage(tmp_path, pki)
    wrapper(s, "openssl", "*-out*kek.pem*", "openssl")
    refused(s, apply(s), "לא ניתן לקרוא את תעודת ה-KEK")


def test_an_update_that_is_not_downloaded_is_refused(tmp_path, pki):
    s = stage(tmp_path, pki)
    (s["fw"] / "payload").unlink()
    refused(s, apply(s), "לא הורד מהשרת")


def test_an_update_whose_certificates_cannot_be_decoded_is_refused(tmp_path, pki):
    junk = {**pki, "der": {**pki["der"], "junk": b"not a certificate at all"}}
    s = stage(tmp_path, junk, adds="junk")
    refused(s, apply(s), "לא ניתן לפענח את התעודות שבעדכון")


def test_a_write_file_that_cannot_be_made_is_refused(tmp_path, pki):
    s = stage(tmp_path, pki)
    wrapper(s, "cat", "*payload.bin", "cat")
    refused(s, apply(s), "לא ניתן להכין את הכתיבה")


def _flip(blob: bytes, at: int) -> bytes:
    data = bytearray(blob)
    data[at] ^= 1
    return bytes(data)


def _long_signature(pki: dict, size: int) -> bytes:
    """A payload whose 'PKCS#7' is ``size`` bytes: a bare SignedData header (its length field saturates) and zeros."""
    p7 = b"\x30\x82" + struct.pack(">H", min(size - 4, 0xFFFF)) + b"\0" * (size - 4)
    return TS + struct.pack("<IHH", 24 + size, 0x0200, 0x0EF1) + PKCS7 + p7 + esl(pki["der"]["new"])


@pytest.mark.parametrize("case", ["revision", "type", "pkcs7-guid", "no-esl-after-the-signature",
                                  "signature-65521", "signature-70000"])
def test_a_payload_that_is_not_a_signed_variable_is_refused_as_such(tmp_path, pki, case):
    s = stage(tmp_path, pki)
    blob = s["blob"]
    dw_length = struct.unpack("<I", blob[16:20])[0]
    bad = {
        "revision": lambda: _flip(blob, 20),
        "type": lambda: _flip(blob, 22),
        "pkcs7-guid": lambda: _flip(blob, 24),
        "no-esl-after-the-signature": lambda: blob[:16 + dw_length],
        "signature-65521": lambda: _long_signature(pki, 65521),   # 65521 + 15 = 65536: the first length that does not fit
        "signature-70000": lambda: _long_signature(pki, 70000),
    }[case]()
    restage(s, bad)
    refused(s, apply(s), PARSE)


def test_the_longest_signature_that_fits_is_parsed_and_fails_the_signature_check(tmp_path, pki):
    s = stage(tmp_path, pki)
    restage(s, _long_signature(pki, 65520))   # 65520 + 15 = 65535
    refused(s, apply(s), "החתימה")
