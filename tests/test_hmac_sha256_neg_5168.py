"""#5168 (child #5397) -- `agent/hmac_sha256.c` and `.h`: SHA-256 and HMAC-SHA256 of the initramfs monitor (RFB handshake, #1077).

The monitor trusts this code to prove it knows a password without libcrypto. A wrong digest does not crash: it fails every login with a
message that looks like a wrong password. So it is checked against Python's `hmac`/`hashlib` -- an independent implementation -- on keys and
messages cut at every edge of the algorithm (the 64-byte block, the 55/56/57-byte padding edge, the key that is hashed first when it is longer
than a block), and the static helpers are called directly through a driver that `#include`s the `.c` (the 64-bit length field cannot be reached
by a message: it needs more than 512 MiB before its high half is non-zero).

Mutation check (#5360 method, #5168 child #5397): 73 curated one-line mutants, each compiled and run alone against this file -- 65 of
`hmac_sha256.c` and 8 of `hmac_sha256.h`. All 65 of the `.c` are caught: 62 by a wrong value and 3 by a hang (a `sha256_update` that no longer
advances: the driver's own timeout, and in a CI run the test's). Of the `.h`: 7 are caught, by the build (a conflicting declaration, a missing
`<stdint.h>`, or `-Warray-parameter` under the `-Wall -Wextra -Werror` this file builds with). One is equivalent and stays alive, written
down here instead of tested around: renaming the macro that the include guard defines (`#define IMAGESRV_HMAC_SHA256_X`) -- a repeated
declaration is legal C, so including the header twice still compiles and links.
"""

from __future__ import annotations

import hashlib
import hmac
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from native import requires_native

pytestmark = requires_native(("gcc", shutil.which("gcc")), posix=True, why="the agent's C is built with gcc on Linux")

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include "hmac_sha256.c"
#define SCN(n, ...) do { if (scanf(__VA_ARGS__) != (n)) { fprintf(stderr, "driver: bad input\n"); exit(2); } } while (0)

static int unhex(const char *s, uint8_t *out) {
    size_t n = strlen(s) / 2;
    for (size_t i = 0; i < n; i++) { unsigned v; if (sscanf(s + 2 * i, "%2x", &v) != 1) { fprintf(stderr, "driver: bad hex\n"); exit(2); } out[i] = (uint8_t)v; }
    return (int)n;
}
static void put(const uint8_t *p, size_t n) { for (size_t i = 0; i < n; i++) printf("%02x", p[i]); printf("\n"); }

int main(void) {
    static char a[1 << 16], b[1 << 16], op[16];
    while (scanf("%15s", op) == 1) {
        if (!strcmp(op, "H")) {                       /* H keyhex msghex  ('-' = empty) */
            static uint8_t key[1 << 15], msg[1 << 15];
            uint8_t out[40];
            SCN(2, "%65535s %65535s", a, b);
            int kl = strcmp(a, "-") ? unhex(a, key) : 0, ml = strcmp(b, "-") ? unhex(b, msg) : 0;
            memset(out, 0xEE, sizeof out);
            hmac_sha256(key, (size_t)kl, msg, (size_t)ml, out);
            for (int i = 32; i < 40; i++) if (out[i] != 0xEE) { printf("OVERRUN\n"); return 1; }
            put(out, 32);
        } else if (!strcmp(op, "S")) {                /* S msghex : the plain digest, fed in two pieces */
            static uint8_t msg[1 << 15];
            uint8_t out[32];
            SCN(1, "%65535s", a);
            int ml = strcmp(a, "-") ? unhex(a, msg) : 0;
            struct sha256 s;
            sha256_init(&s);
            sha256_update(&s, msg, (size_t)(ml / 3));
            sha256_update(&s, msg + ml / 3, (size_t)(ml - ml / 3));
            if (s.bits != (uint64_t)ml * 8) { printf("BITS %llu\n", (unsigned long long)s.bits); return 1; }
            sha256_final(&s, out);
            put(out, 32);
        } else if (!strcmp(op, "R")) {                /* R x n */
            unsigned x, n; SCN(2, "%x %u", &x, &n); printf("%08x\n", rotr(x, (int)n));
        } else if (!strcmp(op, "B")) {                /* B 4 bytes hex -> be32 */
            uint8_t p[4]; SCN(1, "%65535s", a); unhex(a, p); printf("%08x\n", be32(p));
        } else if (!strcmp(op, "P32")) {              /* P32 v -> store_be32 */
            unsigned v; uint8_t p[5] = {0xEE, 0xEE, 0xEE, 0xEE, 0xEE}; SCN(1, "%x", &v); store_be32(p, v); put(p, 5);
        } else if (!strcmp(op, "P64")) {              /* P64 v(hex 64-bit) -> store_be64 */
            unsigned long long v; uint8_t p[9]; memset(p, 0xEE, 9); SCN(1, "%llx", &v); store_be64(p, v); put(p, 9);
        } else if (!strcmp(op, "BLOCK")) {            /* BLOCK : the state after one block of 0..63 from the IV */
            uint8_t blk[64]; struct sha256 s; sha256_init(&s);
            for (int i = 0; i < 64; i++) blk[i] = (uint8_t)i;
            sha256_block(&s, blk);
            for (int i = 0; i < 8; i++) printf("%08x", s.h[i]);
            printf("\n");
        }
    }
    return 0;
}
"""


@pytest.fixture(scope="module")
def drv(tmp_path_factory):
    d = tmp_path_factory.mktemp("hmac")
    src = d / "drv.c"
    src.write_text(DRIVER, encoding="utf-8", newline="\n")
    exe = d / "drv"
    build = subprocess.run(["gcc", "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror", "-I", str(AGENT), "-o", str(exe), str(src)],
                           capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr

    def run(*lines: str) -> list[str]:
        got = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=120, check=False)
        assert got.returncode == 0, (got.stdout[-300:], got.stderr[-300:])
        return got.stdout.split("\n")[:-1]

    return run


def hx(b: bytes) -> str:
    return b.hex() or "-"


def pattern(n: int, seed: int) -> bytes:
    return bytes((i * 31 + seed * 7 + (i >> 3)) & 0xFF for i in range(n))


KEY_LENS = (0, 1, 20, 31, 32, 33, 63, 64, 65, 100, 131, 200)
MSG_LENS = (0, 1, 8, 54, 55, 56, 57, 63, 64, 65, 119, 120, 121, 127, 128, 129, 1000, 4097)


def test_hmac_matches_python_for_every_key_and_message_length_at_the_edges(drv):
    cases = [(pattern(k, 1 + k), pattern(m, 3 + m)) for k in KEY_LENS for m in MSG_LENS]
    got = drv(*[f"H {hx(k)} {hx(m)}" for k, m in cases])
    want = [hmac.new(k, m, hashlib.sha256).hexdigest() for k, m in cases]
    assert got == want


def test_the_rfc_4231_vectors(drv):
    vectors = [
        (bytes([0x0B] * 20), b"Hi There", "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"),
        (b"Jefe", b"what do ya want for nothing?", "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"),
        (bytes([0xAA] * 20), bytes([0xDD] * 50), "773ea91e36800e46854db8ebd09181a72959098b3ef8c122d9635514ced565fe"),
        (bytes([0xAA] * 131), b"Test Using Larger Than Block-Size Key - Hash Key First",
         "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54"),
    ]
    assert drv(*[f"H {hx(k)} {hx(m)}" for k, m, _ in vectors]) == [w for _, _, w in vectors]


def test_a_key_of_exactly_one_block_is_used_as_it_is_and_one_byte_more_is_hashed_first(drv):
    key64, key65 = pattern(64, 5), pattern(65, 5)
    got = drv(f"H {hx(key64)} {hx(b'm')}", f"H {hx(key65)} {hx(b'm')}", f"H {hx(hashlib.sha256(key65).digest())} {hx(b'm')}")
    assert got[0] == hmac.new(key64, b"m", hashlib.sha256).hexdigest()
    assert got[1] == got[2] == hmac.new(key65, b"m", hashlib.sha256).hexdigest()
    assert got[0] != hmac.new(hashlib.sha256(key64).digest(), b"m", hashlib.sha256).hexdigest()


def test_the_digest_writes_exactly_32_bytes(drv):
    assert drv(f"H {hx(b'k')} {hx(b'm')}")[0] != "OVERRUN"


def test_the_plain_digest_fed_in_pieces_counts_its_bits_and_matches_hashlib(drv):
    msgs = [pattern(n, n) for n in (0, 1, 3, 55, 56, 57, 63, 64, 65, 200)]
    got = drv(*[f"S {hx(m)}" for m in msgs])
    assert got == [hashlib.sha256(m).hexdigest() for m in msgs]


@pytest.mark.parametrize("x, n", [(0x80000001, 1), (0x12345678, 7), (0x12345678, 18), (0xDEADBEEF, 31), (0x00000001, 6), (0xF0F0F0F0, 25)])
def test_rotate_right(drv, x, n):
    want = ((x >> n) | (x << (32 - n))) & 0xFFFFFFFF
    assert drv(f"R {x:x} {n}") == [f"{want:08x}"]


def test_the_big_endian_helpers_put_each_byte_in_its_own_place(drv):
    assert drv("B 01020304", "B ff000080", "P32 a1b2c3d4", "P64 0102030405060708", "P64 ffffffff00000001") == [
        "01020304", "ff000080", "a1b2c3d4ee", "0102030405060708ee", "ffffffff00000001ee"]


def test_one_block_from_the_initial_state_is_the_known_compression(drv):
    # sha256 of the 64 bytes 0..63 = compress(IV, block) then compress(state, padding block): so the FIRST state is checked through a
    # known value of the unpadded block (computed once with a reference implementation, FIPS 180-4 section 6.2.2).
    assert drv("BLOCK") == [_compress_reference(bytes(range(64)))]


def _compress_reference(block: bytes) -> str:
    """FIPS 180-4 compression, one block, from the initial hash value -- independent of the C under test."""
    k = [int(x, 16) for x in (
        "428a2f98 71374491 b5c0fbcf e9b5dba5 3956c25b 59f111f1 923f82a4 ab1c5ed5 d807aa98 12835b01 243185be 550c7dc3 72be5d74 80deb1fe "
        "9bdc06a7 c19bf174 e49b69c1 efbe4786 0fc19dc6 240ca1cc 2de92c6f 4a7484aa 5cb0a9dc 76f988da 983e5152 a831c66d b00327c8 bf597fc7 "
        "c6e00bf3 d5a79147 06ca6351 14292967 27b70a85 2e1b2138 4d2c6dfc 53380d13 650a7354 766a0abb 81c2c92e 92722c85 a2bfe8a1 a81a664b "
        "c24b8b70 c76c51a3 d192e819 d6990624 f40e3585 106aa070 19a4c116 1e376c08 2748774c 34b0bcb5 391c0cb3 4ed8aa4a 5b9cca4f 682e6ff3 "
        "748f82ee 78a5636f 84c87814 8cc70208 90befffa a4506ceb bef9a3f7 c67178f2").split()]
    h = [0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A, 0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19]
    m = 0xFFFFFFFF

    def rr(x, n):
        return ((x >> n) | (x << (32 - n))) & m

    w = list(struct.unpack(">16I", block))
    for i in range(16, 64):
        s0 = rr(w[i - 15], 7) ^ rr(w[i - 15], 18) ^ (w[i - 15] >> 3)
        s1 = rr(w[i - 2], 17) ^ rr(w[i - 2], 19) ^ (w[i - 2] >> 10)
        w.append((w[i - 16] + s0 + w[i - 7] + s1) & m)
    a, b, c, d, e, f, g, hh = h
    for i in range(64):
        t1 = (hh + (rr(e, 6) ^ rr(e, 11) ^ rr(e, 25)) + ((e & f) ^ (~e & m & g)) + k[i] + w[i]) & m
        t2 = ((rr(a, 2) ^ rr(a, 13) ^ rr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) & m
        hh, g, f, e, d, c, b, a = g, f, e, (d + t1) & m, c, b, a, (t1 + t2) & m
    return "".join(f"{(x + y) & m:08x}" for x, y in zip(h, (a, b, c, d, e, f, g, hh)))
