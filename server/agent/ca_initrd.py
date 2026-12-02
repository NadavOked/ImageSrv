"""The agent CA as a second, tiny initrd (#2966).

A server that bakes its own CA into the initramfs has to build that initramfs
itself (+8 minutes, #1788). The alternative: the generic prebuilt initrd as it is,
plus this file -- a gzip'd newc cpio of exactly two files,
``/etc/imagesrv/agent-ca.pem`` and ``/etc/imagesrv/agent-name`` -- which GRUB loads
beside it (``initrd A B``) and the kernel unpacks over the first. Nothing is built.

The name is not an argument: it is ``tls.server_name(ca)``, so the two files can
never disagree. The bytes are a pure function of the CA (mtime 0, fixed inodes),
which is how a stale ``ca.img`` is told from a current one: rebuild and compare.
"""

from __future__ import annotations

import argparse
import gzip
import os
from pathlib import Path

from server.agent import tls

CA_INITRD_NAME = "ca.img"
_DIR, _FILE = 0o040755, 0o100644
_PEM_BEGIN = b"-----BEGIN CERTIFICATE-----"


def _entry(ino: int, mode: int, path: str, data: bytes = b"") -> bytes:
    name = path.encode("ascii") + b"\0"
    fields = (ino, mode, 0, 0, 2 if mode == _DIR else 1, 0, len(data), 0, 0, 0, 0, len(name), 0)
    head = b"070701" + b"".join(b"%08X" % f for f in fields)
    pad = lambda blob: b"\0" * (-len(blob) % 4)  # noqa: E731 -- newc: 4-byte aligned
    return head + name + pad(head + name) + data + pad(data)


def build(ca_pem: bytes) -> bytes:
    """The ``ca.img`` bytes for this CA. Refuses anything but exactly one certificate."""
    if ca_pem.count(_PEM_BEGIN) != 1:
        raise tls.AgentTLSError("ca.img: the CA file is not exactly one PEM certificate")
    name = tls.server_name(ca_pem)   # raises on an unparsable certificate
    cpio = b"".join((
        _entry(1, _DIR, "etc"),
        _entry(2, _DIR, "etc/imagesrv"),
        _entry(3, _FILE, "etc/imagesrv/agent-ca.pem", ca_pem),
        _entry(4, _FILE, "etc/imagesrv/agent-name", name.encode("ascii") + b"\n"),
        _entry(0, 0, "TRAILER!!!"),
    ))
    return gzip.compress(cpio, mtime=0)


def write(boot_dir, ca_pem: bytes) -> Path:
    """Atomic: GRUB never sees half a file (the same temp-then-replace as tls.py)."""
    target = Path(boot_dir) / CA_INITRD_NAME
    tmp = target.with_name(f".{target.name}.tmp")
    tmp.write_bytes(build(ca_pem))
    os.replace(tmp, target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="write ca.img for this server's agent CA")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--boot-dir", required=True)
    args = parser.parse_args()
    ca_pem, _key = tls.ensure_ca(args.data_dir)
    print(write(args.boot_dir, ca_pem))
    print(tls.server_name(ca_pem))


if __name__ == "__main__":
    main()
