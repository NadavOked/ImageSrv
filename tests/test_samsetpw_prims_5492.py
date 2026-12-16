"""#5492 (child 1): MD4, MD5 and RC4 of the SAM password writer, against published vectors.

The code is compiled the way the initramfs will build it (-O2 -D_FORTIFY_SOURCE=2 -Wall -Werror) into a shared
object and called through ctypes. A wrong round constant or a wrong shift changes every hash, so one vector
per primitive is enough to catch it, and a second input of a different length catches a broken padding.
"""
from __future__ import annotations

import ctypes
import hashlib
import subprocess
from pathlib import Path

import pytest

from native import requires_native

AGENT = Path(__file__).resolve().parent.parent / "agent"
CFLAGS = ["-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror"]

pytestmark = requires_native("gcc", posix=True, why="samsetpw is C")


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    so = tmp_path_factory.mktemp("so") / "prims.so"
    subprocess.run(["gcc", *CFLAGS, "-shared", "-fPIC", "-o", str(so), str(AGENT / "samsetpw_md.c"),
                    str(AGENT / "samsetpw_rc4.c")], check=True, stdin=subprocess.DEVNULL)
    return ctypes.CDLL(str(so))


def digest(fn, data: bytes) -> str:
    out = ctypes.create_string_buffer(16)
    fn(data, len(data), out)
    return out.raw.hex()


def test_md4_known_vectors(lib):                                 # RFC 1320, test suite
    assert digest(lib.sam_md4, b"") == "31d6cfe0d16ae931b73c59d7e0c089c0"
    assert digest(lib.sam_md4, b"abc") == "a448017aaf21d8525fc10ae87aa6729d"
    assert digest(lib.sam_md4, b"1234567890" * 8) == "e33b4ddc9c38f2199c3e7b164fcc0536"   # 80 bytes: two blocks
    assert digest(lib.sam_md4, b"message digest") == "d9130a8164549fe818874806e1c7014b"


def test_md5_known_vectors(lib):                                 # RFC 1321, test suite
    assert digest(lib.sam_md5, b"") == "d41d8cd98f00b204e9800998ecf8427e"
    assert digest(lib.sam_md5, b"abc") == "900150983cd24fb0d6963f7d28e17f72"
    assert digest(lib.sam_md5, b"1234567890" * 8) == "57edf4a22be3c955ac49da2e2107b67a"   # 80 bytes: two blocks


def test_md5_matches_hashlib_around_every_padding_boundary(lib):
    for n in range(0, 131):                          # 55, 56, 63, 64, 119, 120, 128: where the padding adds a block
        data = bytes((i * 7 + 3) & 255 for i in range(n))
        assert digest(lib.sam_md5, data) == hashlib.md5(data).hexdigest(), n


def test_rc4_known_vector_and_it_is_its_own_inverse(lib):        # Wikipedia / RFC 6229 style, key "Key"
    key, plain = b"Key", b"Plaintext"
    out = ctypes.create_string_buffer(len(plain))
    lib.sam_rc4(key, len(key), plain, out, len(plain))
    assert out.raw.hex() == "bbf316e8d940af0ad3"
    back = ctypes.create_string_buffer(len(plain))
    lib.sam_rc4(key, len(key), out.raw, back, len(plain))
    assert back.raw == plain
