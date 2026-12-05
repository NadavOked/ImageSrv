#!/usr/bin/env python3
"""Make the UKI signing key of ONE server (#2442): a key and a self-signed certificate, outside the repository.

One key per server. It is made once and never replaced silently: if the server already has a key the tool stops
(a new key means every machine that enrolled the old certificate has to enrol again). The private key is written
mode 0600, only where the operator keeps keys -- a directory inside this repository is refused -- and its bytes are
never printed. `tools/uki_build.py --key ... --cert ...` signs with it; the certificate is what the machines enrol.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import re
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

REPO = Path(__file__).resolve().parent.parent
SERVER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}")
KEY_NAME, CERT_NAME = "uki.key", "uki.crt"


class Refused(Exception):
    """Say why nothing was made."""


def make(directory: Path, server_id: str, *, days: int = 3650) -> dict:
    if not SERVER_ID.fullmatch(server_id):
        raise Refused(f"server id {server_id!r}: letters, digits, '.', '_' and '-' only")
    target = directory.resolve() / server_id
    try:
        target.relative_to(REPO)
    except ValueError:
        pass
    else:
        raise Refused(f"{target} is inside the repository: a signing key never goes there")
    key_path, cert_path = target / KEY_NAME, target / CERT_NAME
    if key_path.exists() or cert_path.exists():
        raise Refused(f"{server_id} already has a key in {target}: one key per server, never replaced silently")
    target.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"ImageSrv UKI {server_id}")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=days)).sign(key, hashes.SHA256()))
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        # read back (principle 5): the pair on disk is a pair, and the key is not readable by others
        loaded = serialization.load_pem_private_key(key_path.read_bytes(), None)
        back = x509.load_pem_x509_certificate(cert_path.read_bytes())
        if loaded.public_key().public_numbers() != back.public_key().public_numbers():
            raise Refused("the key and the certificate read back from disk are not a pair")
        if os.name == "posix" and key_path.stat().st_mode & 0o077:
            raise Refused(f"{key_path} is readable by others after it was written")
    except (Refused, OSError, ValueError):
        key_path.unlink(missing_ok=True)
        cert_path.unlink(missing_ok=True)
        raise
    return {"key": str(key_path), "cert": str(cert_path),
            "cert_sha256": hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dir", required=True, type=Path, help="where this operator keeps keys (outside the repository)")
    p.add_argument("--server-id", required=True)
    p.add_argument("--days", type=int, default=3650)
    a = p.parse_args(argv)
    try:
        made = make(a.dir, a.server_id, days=a.days)
    except (Refused, OSError) as exc:
        print(f"uki-keygen: refused: {exc}", file=sys.stderr)
        return 1
    print(f"uki-keygen: key {made['key']} cert {made['cert']} cert_sha256={made['cert_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
