"""#5492 (child 2): DES against FIPS 46-3 / NBS vectors, and `sam_patch_v` against a hand-built V record: in-place or
append, LM cleared, history untouched, every bad span refused."""
from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

import pytest

from native import requires_native

AGENT = Path(__file__).resolve().parent.parent / "agent"
CFLAGS = ["-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror"]
V_DATA, LM_OFF, LM_LEN, NT_OFF, NT_LEN = 0xCC, 0x9C, 0xA0, 0xA8, 0xAC

pytestmark = requires_native("gcc", posix=True, why="samsetpw is C")


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    so = tmp_path_factory.mktemp("so") / "desv.so"
    subprocess.run(["gcc", *CFLAGS, "-shared", "-fPIC", "-o", str(so), str(AGENT / "samsetpw_des.c"),
                    str(AGENT / "samsetpw_v.c")], check=True, stdin=subprocess.DEVNULL)
    c = ctypes.CDLL(str(so))
    c.sam_patch_v.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
                              ctypes.POINTER(ctypes.POINTER(ctypes.c_uint8)), ctypes.POINTER(ctypes.c_size_t)]
    return c


def des(lib, key: str, data: str, enc: int) -> str:
    out = ctypes.create_string_buffer(8)
    lib.sam_des_ecb(bytes.fromhex(key), bytes.fromhex(data), out, enc)
    return out.raw.hex()


@pytest.mark.parametrize("key,plain,cipher", [
    ("133457799bbcdff1", "0123456789abcdef", "85e813540f0ab405"),      # FIPS 46-3 worked example
    ("0101010101010101", "8000000000000000", "95f8a5e5dd31d900"),      # NBS variable-plaintext
    ("7ca110454a1a6e57", "01a1d6d039776742", "690f5b0d9a26939b"),      # NBS permutation operation
    ("0131d9619dc1376e", "5cd54ca83def57da", "7a389d10354bd271"),
])
def test_des_known_vectors_both_ways(lib, key, plain, cipher):
    assert des(lib, key, plain, 1) == cipher
    assert des(lib, key, cipher, 0) == plain


def v_record(lm: bytes, nt: bytes, history: bytes) -> bytes:
    """LM hash, NT hash, then `history`; header offsets are relative to 0xCC."""
    v = bytearray(V_DATA)
    for off, ln, at in ((0, len(lm), LM_OFF), (len(lm), len(nt), NT_OFF)):
        v[at:at + 4] = off.to_bytes(4, "little")
        v[at + 4:at + 8] = ln.to_bytes(4, "little")
    return bytes(v) + lm + nt + history


def patch(lib, v: bytes, blob: bytes):
    out, n = ctypes.POINTER(ctypes.c_uint8)(), ctypes.c_size_t()
    rc = lib.sam_patch_v(v, len(v), blob, len(blob), ctypes.byref(out), ctypes.byref(n))
    if rc != 0:
        return rc, None
    got = bytes(out[:n.value])
    ctypes.CDLL(None).free(ctypes.cast(out, ctypes.c_void_p))
    return rc, got


def u32(v: bytes, at: int) -> int:
    return int.from_bytes(v[at:at + 4], "little")


def test_same_length_blob_is_written_in_place_and_the_lm_hash_is_cleared(lib):
    lm, old, hist = b"L" * 20, b"O" * 20, b"HISTORY!"
    rc, got = patch(lib, v_record(lm, old, hist), b"N" * 20)
    assert rc == 0 and len(got) == V_DATA + 48
    assert got[V_DATA + 20:V_DATA + 40] == b"N" * 20 and u32(got, NT_OFF) == 20 and u32(got, NT_LEN) == 20
    assert got[V_DATA:V_DATA + 20] == bytes(20) and u32(got, LM_LEN) == 0     # LM wiped, length 0
    assert got.endswith(hist)


def test_a_longer_blob_is_appended_and_the_old_one_wiped(lib):
    lm, old, hist = b"L" * 20, b"O" * 20, b"HISTORY!"
    v = v_record(lm, old, hist)
    rc, got = patch(lib, v, b"N" * 56)
    assert rc == 0 and len(got) == len(v) + 56
    off = u32(got, NT_OFF)
    assert off == len(v) - V_DATA and u32(got, NT_LEN) == 56 and got[V_DATA + off:] == b"N" * 56
    assert got[V_DATA + 20:V_DATA + 40] == bytes(20)                          # the old NT hash is gone
    assert got[V_DATA + 40:len(v)] == hist                                     # the history did not move


def test_bad_input_is_refused(lib):
    v, big = v_record(b"L" * 20, b"O" * 20, b"H" * 8), (1000).to_bytes(4, "little")
    for bad_v, blob in ((v[:V_DATA - 1], b"N" * 20), (v, b""), (v, b"N" * 257),
                        (v[:NT_LEN] + big + v[NT_LEN + 4:], b"N" * 20), (v[:LM_LEN] + big + v[LM_LEN + 4:], b"N" * 20)):
        assert patch(lib, bad_v, blob)[0] == -1
