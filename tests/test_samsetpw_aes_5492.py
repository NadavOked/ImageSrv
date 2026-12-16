"""#5492 (child 3): AES-128-CBC of the SAM password writer (the SAM of Windows 10 and 11 wraps the NT hash with it).

FIPS-197 (one block, zero IV) and NIST SP 800-38A F.2.1 / F.2.2 (four blocks, both directions), in place, and the
refusal of a length that is not a whole number of blocks.
"""
from __future__ import annotations

import ctypes
import subprocess
from pathlib import Path

import pytest

from native import requires_native

AGENT = Path(__file__).resolve().parent.parent / "agent"
CFLAGS = ["-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror"]
KEY38A = "2b7e151628aed2a6abf7158809cf4f3c"
IV38A = "000102030405060708090a0b0c0d0e0f"
PLAIN38A = ("6bc1bee22e409f96e93d7e117393172a" "ae2d8a571e03ac9c9eb76fac45af8e51"
            "30c81c46a35ce411e5fbc1191a0a52ef" "f69f2445df4f9b17ad2b417be66c3710")
CIPHER38A = ("7649abac8119b246cee98e9b12e9197d" "5086cb9b507219ee95db113a917678b2"
             "73bed6b8e3c1743b7116e69e22229516" "3ff1caa1681fac09120eca307586e1a7")

pytestmark = requires_native("gcc", posix=True, why="samsetpw is C")


@pytest.fixture(scope="module")
def cbc(tmp_path_factory):
    so = tmp_path_factory.mktemp("so") / "aes.so"
    subprocess.run(["gcc", *CFLAGS, "-shared", "-fPIC", "-o", str(so), str(AGENT / "samsetpw_aes.c")],
                   check=True, stdin=subprocess.DEVNULL)
    fn = ctypes.CDLL(str(so)).sam_aes128_cbc
    fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]

    def run(key: str, iv: str, data: str, enc: int, inplace: bool = False) -> tuple[int, str]:
        buf = ctypes.create_string_buffer(bytes.fromhex(data), max(len(data) // 2, 1))
        out = buf if inplace else ctypes.create_string_buffer(len(buf))
        rc = fn(bytes.fromhex(key), bytes.fromhex(iv), buf, out, len(data) // 2, enc)
        return rc, out.raw[:len(data) // 2].hex()
    return run


def test_fips_197_single_block(cbc):
    key, plain, cipher = "000102030405060708090a0b0c0d0e0f", "00112233445566778899aabbccddeeff", "69c4e0d86a7b0430d8cdb78070b4c55a"
    assert cbc(key, "00" * 16, plain, 1) == (0, cipher)
    assert cbc(key, "00" * 16, cipher, 0) == (0, plain)


def test_sp800_38a_four_blocks_both_ways(cbc):
    assert cbc(KEY38A, IV38A, PLAIN38A, 1) == (0, CIPHER38A)
    assert cbc(KEY38A, IV38A, CIPHER38A, 0) == (0, PLAIN38A)


def test_the_output_may_overwrite_the_input(cbc):
    assert cbc(KEY38A, IV38A, PLAIN38A, 1, inplace=True) == (0, CIPHER38A)
    assert cbc(KEY38A, IV38A, CIPHER38A, 0, inplace=True) == (0, PLAIN38A)


@pytest.mark.parametrize("n", [0, 15, 17, 63])
def test_a_length_that_is_not_whole_blocks_is_refused(cbc, n):
    assert cbc(KEY38A, IV38A, "00" * n, 1)[0] == -1
