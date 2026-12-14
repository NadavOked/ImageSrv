"""#5168 (child #5398) -- `agent/chunkcast_rs.c`, `chunkcast_rs.h` and `chunkcast_fec.h`: the packet-repair codes of chunkcast (#4681).

`test_chunkcast_rs_4681.py` runs the codec as a whole (random losses, as many per codeword as there are parity packets, one more) and then
real send/receive processes. What is asserted here is each piece on inputs made here, through one C driver that `#include`s the `.c`:

* the shape of a chunk (codewords, parity per codeword) at every edge of the two ceilings, and `cc_rs_ok` -- which parity packet the receiver
  accepts at all (the wire value is untrusted input);
* the encoder against an independent Python implementation of the same Reed-Solomon code (GF(256), polynomial 0x11d, Cauchy rows), byte for
  byte, for chunks of one and of several codewords and for a short last packet (zero-padded);
* the receiver's bookkeeping: `cc_rs_take` (a parity packet counts once), `cc_rs_unfix`, `cc_rs_reset`;
* `cc_rs_repair` on chosen loss patterns -- which holes it rebuilds, that it rebuilds nothing when the parity in hand cannot cover them all,
  that it uses the parity rows that arrived and not the first rows, that it never writes past the end of the frame, and that a rebuilt packet
  is not rebuilt twice;
* the XOR codec of `chunkcast_fec.h`, for every missing packet of groups that end in a short packet.

Mutation check (#5360 method, #5168 child #5398): 91 curated one-line mutants -- 65 of `chunkcast_rs.c`, 12 of `chunkcast_rs.h`, 14 of
`chunkcast_fec.h` -- each compiled and run alone against this file; 83 are caught and 8, all in `chunkcast_rs.c`, are equivalent and stay
written down here, not tested around (each also survived `test_chunkcast_rs_4681.py`):

* `rs_sym`: `at + RS_SYM <= zlen` made one byte stricter. The last packet, when it is exactly full, then goes through the zero-padded copy
  instead of being read in place; the bytes are the same.
* `cc_rs_ok`: dropping `count &&`. For a chunk of no packets the shape has no parity, so `seq < cc_rs_total(0)` is false by itself.
* `cc_rs_repair`: dropping the `!rs->np[g]` guard (a codeword with no parity in hand and a hole stops at `e == np[g]` one line later, and
  with no hole at `!e`); dropping the `!e` guard (every later loop runs zero times and the function returns `e`, which is 0); letting the
  row search take `e + 1` rows (only the first `e` are used); `p == e + 1` in the pivot search and the omitted row swap (a Cauchy
  piece is never singular and its leading minors are never zero, so the pivot is always at `c`: the swap and the singular exit are
  unreachable, as the comment on the loop says); and `a != c && m[a][c]` without the second operand (a zero factor adds nothing).
* `cc_rs_reset` clearing the whole struct instead of up to `bytes`: not even a mutant of the list, because the parity payloads are dead
  once their `have` bit is clear, so nothing can tell.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

pytestmark = requires_native(("gcc", shutil.which("gcc")), posix=True, why="the agent's C is built with gcc on Linux")

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"
SYM = 1440
KMAX, RATE, CMAX = 240, 20, 3840

DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include "chunkcast_rs.c"
#define SCN(n, ...) do { if (scanf(__VA_ARGS__) != (n)) { fprintf(stderr, "driver: bad input\n"); exit(2); } } while (0)

static unsigned char pat(size_t i, unsigned seed) { return (unsigned char)(i * 131u + (i >> 8) * 17u + seed); }
static void put(const unsigned char *p, size_t n) { for (size_t i = 0; i < n; i++) printf("%02x", p[i]); printf("\n"); }
static int in_csv(const char *csv, unsigned v) {
    char *e; const char *p = csv;
    if (!strcmp(csv, "-")) return 0;
    while (*p) { unsigned long x = strtoul(p, &e, 10); if (x == v) return 1; p = *e ? e + 1 : e; }
    return 0;
}

static struct cc_rs rs;

int main(void) {
    char op[16];
    while (scanf("%15s", op) == 1) {
        if (!strcmp(op, "CONST")) { printf("%u %u %u %u %u %u %u %u %u\n", FEC_K, CC_PAYLOAD, RS_KMAX, RS_RATE, RS_SYM, RS_CMAX, RS_GMAX, RS_RMAX, RS_PMAX); }
        else if (!strcmp(op, "SHAPE")) { unsigned c; SCN(1, "%u", &c); struct cc_rs_shape sh = cc_rs_shape(c); printf("%u %u %u\n", sh.groups, sh.parity, cc_rs_total(c)); }
        else if (!strcmp(op, "OK")) { unsigned c, s; size_t p; SCN(3, "%u %u %zu", &c, &s, &p); printf("%d\n", cc_rs_ok(c, s, p)); }
        else if (!strcmp(op, "ENC")) {                     /* ENC count zlen seed s */
            unsigned c, zl, seed, s; SCN(4, "%u %u %u %u", &c, &zl, &seed, &s);
            unsigned char *z = malloc(zl), out[RS_SYM];
            for (size_t i = 0; i < zl; i++) z[i] = pat(i, seed);
            memset(out, 0xEE, sizeof out);
            cc_rs_encode(out, z, zl, c, s);
            put(out, RS_SYM); free(z);
        }
        else if (!strcmp(op, "DIRTY")) { memset(&rs, 0xFF, sizeof rs); cc_rs_reset(&rs); printf("%u %u %u %u\n", rs.np[0], rs.np[RS_GMAX - 1], rs.have[0] | rs.have[RS_PMAX / 8], rs.fixed[0] | rs.fixed[RS_CMAX / 8]); }
        else if (!strcmp(op, "RESET")) { cc_rs_reset(&rs); }
        else if (!strcmp(op, "TAKE")) {                    /* TAKE count seq byte */
            unsigned c, s, b; unsigned char payload[RS_SYM]; SCN(3, "%u %u %u", &c, &s, &b);
            memset(payload, (int)b, sizeof payload); payload[RS_SYM - 1] = (unsigned char)(b + 1);
            int r = cc_rs_take(&rs, c, s, payload);
            printf("%d %u %u %u %u %u\n", r, rs.np[0], rs.np[1], rs.np[2], rs.bytes[s][0], rs.bytes[s][RS_SYM - 1]);
        }
        else if (!strcmp(op, "SETFIX")) { unsigned q; SCN(1, "%u", &q); rs.fixed[q >> 3] |= (unsigned char)(1u << (q & 7)); }
        else if (!strcmp(op, "FIXED")) { unsigned q; SCN(1, "%u", &q); printf("%d\n", rs_bit(rs.fixed, q)); }
        else if (!strcmp(op, "UNFIX")) { unsigned q; SCN(1, "%u", &q); int r = cc_rs_unfix(&rs, q); printf("%d %d\n", r, rs_bit(rs.fixed, q)); }
        else if (!strcmp(op, "SCEN")) {                    /* SCEN count zlen seed lostdata lostpar order(0 = sent order, 1 = reversed) */
            unsigned c, zl, seed, rev; char ld[16384], lp[16384];
            SCN(6, "%u %u %u %16383s %16383s %u", &c, &zl, &seed, ld, lp, &rev);
            struct cc_rs_shape sh = cc_rs_shape(c);
            unsigned char *z = malloc((size_t)c * RS_SYM + RS_SYM), *d = malloc((size_t)c * RS_SYM + RS_SYM);
            unsigned char seen[RS_CMAX / 8 + 1] = { 0 };
            unsigned char (*par)[RS_SYM] = malloc((size_t)sh.groups * sh.parity * RS_SYM);
            for (size_t i = 0; i < (size_t)c * RS_SYM + RS_SYM; i++) z[i] = i < zl ? pat(i, seed) : 0;
            memset(d, 0xAA, (size_t)c * RS_SYM + RS_SYM);
            for (unsigned s = 0; s < cc_rs_total(c); s++) cc_rs_encode(par[s], z, zl, c, s);
            memset(&rs, 0, sizeof rs);
            for (unsigned q = 0; q < c; q++)
                if (!in_csv(ld, q)) {
                    size_t at = (size_t)q * RS_SYM, n = zl - at < RS_SYM ? zl - at : RS_SYM;
                    memcpy(d + at, z + at, n);
                    seen[q >> 3] |= (unsigned char)(1u << (q & 7));
                }
            unsigned total = cc_rs_total(c);
            for (unsigned k = 0; k < total; k++) {
                unsigned s = rev ? total - 1 - k : k;
                if (in_csv(lp, s)) continue;
                if (cc_rs_take(&rs, c, s, par[s])) printf("%u ", cc_rs_repair(&rs, d, seen, c, zl, s)); else printf("T ");
            }
            printf("; same=%d; fixed=", memcmp(z, d, zl) == 0);
            for (unsigned q = 0; q < c; q++) if (rs_bit(rs.fixed, q)) printf(" %u", q);
            int tail = 1; for (size_t i = zl; i < (size_t)c * RS_SYM + RS_SYM; i++) if (d[i] != 0xAA) tail = 0;
            printf("; tail=%d; again=", tail);
            for (unsigned s = 0; s < total; s++) if (!in_csv(lp, s)) printf(" %u", cc_rs_repair(&rs, d, seen, c, zl, s));
            printf("\n");
            free(z); free(d); free(par);
        }
        else if (!strcmp(op, "FEC")) {                     /* FEC bytes seed missing  (missing = -1: only the encoder) */
            unsigned bytes, seed; int missing; SCN(3, "%u %u %d", &bytes, &seed, &missing);
            unsigned char *g = malloc(bytes), *orig = malloc(bytes), parity[CC_PAYLOAD];
            for (size_t i = 0; i < bytes; i++) orig[i] = g[i] = pat(i, seed);
            memset(parity, 0xEE, sizeof parity);
            fec_encode(parity, g, bytes);
            put(parity, CC_PAYLOAD);
            if (missing >= 0) {
                size_t at = (size_t)missing * CC_PAYLOAD, n = bytes - at < CC_PAYLOAD ? bytes - at : CC_PAYLOAD;
                memset(g + at, 0xAA, n);                    /* the stale slot bytes */
                fec_decode(g, bytes, (unsigned)missing, parity);
                printf("%d\n", memcmp(g, orig, bytes) == 0);
            }
            free(g); free(orig);
        }
    }
    return 0;
}
"""


@pytest.fixture(scope="module")
def drv(tmp_path_factory):
    d = tmp_path_factory.mktemp("rs")
    (d / "drv.c").write_text(DRIVER, encoding="utf-8", newline="\n")
    build = subprocess.run(["gcc", "-O2", "-D_FORTIFY_SOURCE=2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-pthread", f"-I{AGENT}", "-o", str(d / "drv"),
                            str(d / "drv.c")], capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr

    def run(*lines: str) -> list[str]:
        got = subprocess.run([str(d / "drv")], input="\n".join(lines) + "\n", capture_output=True, text=True, timeout=120, check=False)
        assert got.returncode == 0, (got.stdout[-300:], got.stderr[-300:])
        return got.stdout.split("\n")[:-1]

    return run


# --- the reference: the same code, written independently ----------------------------------------------------------------------------------


def _tables():
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i] = exp[i + 255] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    return exp, log


EXP, LOG = _tables()


def gmul(a, b):
    return 0 if not a or not b else EXP[LOG[a] + LOG[b]]


def ginv(a):
    return EXP[255 - LOG[a]]


def shape(count):
    groups = max(1, -(-count // KMAX))
    return groups, -(-(-(-count // groups)) // RATE)


def pat(i, seed):
    return (i * 131 + (i >> 8) * 17 + seed) & 0xFF


def frame(zlen, seed):
    return bytes(pat(i, seed) for i in range(zlen))


def parity_ref(z, count, s):
    groups, r = shape(count)
    g, j = s % groups, s // groups
    out = bytearray(SYM)
    for i, seq in enumerate(range(g, count, groups)):
        sym = z[seq * SYM:(seq + 1) * SYM].ljust(SYM, b"\0")
        c = ginv(j ^ (r + i))
        for b in range(SYM):
            out[b] ^= gmul(c, sym[b])
    return bytes(out)


def test_the_constants_of_the_contract(drv):
    """The wire shape: 32 packets per XOR group, 1440-byte payloads, codewords of at most 240 data packets, 5% parity, chunks of at most 3840."""
    assert drv("CONST") == ["32 1440 240 20 1440 3840 16 12 192"]


# --- shape and acceptance -------------------------------------------------------------------------------------------------------------------


COUNTS = (1, 2, 19, 20, 21, 39, 40, 41, 239, 240, 241, 480, 481, 720, 721, 1000, 2800, 2959, 3839, 3840)


def test_the_shape_of_a_chunk_is_a_function_of_its_packet_count_alone(drv):
    got = drv(*[f"SHAPE {c}" for c in COUNTS])
    assert got == [f"{shape(c)[0]} {shape(c)[1]} {shape(c)[0] * shape(c)[1]}" for c in COUNTS]


def test_a_chunk_of_no_packets_has_one_codeword_and_no_parity(drv):
    assert drv("SHAPE 0") == ["1 0 0"]


@pytest.mark.parametrize("count, seq, payload, want", [
    (100, 0, SYM, 1), (100, 4, SYM, 1), (100, 5, SYM, 0),                       # 100 packets: 1 codeword, 5 parity (seq 0..4)
    (100, 4, SYM - 1, 0), (100, 4, SYM + 1, 0), (100, 4, 0, 0),
    (0, 0, SYM, 0), (1, 0, SYM, 1), (1, 1, SYM, 0),
    (3840, 0, SYM, 1), (3840, 3839, SYM, 0), (3840, 191, SYM, 1), (3841, 0, SYM, 0), (4000, 0, SYM, 0),
    (3840, 16 * 12 - 1, SYM, 1), (3840, 16 * 12, SYM, 0),
])
def test_a_parity_packet_is_accepted_only_whole_and_inside_the_shape_of_a_chunk_that_exists(drv, count, seq, payload, want):
    assert drv(f"OK {count} {seq} {payload}") == [str(want)]


def test_an_absurd_sequence_number_is_not_a_parity_packet(drv):
    assert drv(f"OK 100 {2 ** 32 - 1} {SYM}", f"OK 100 {2 ** 31} {SYM}") == ["0", "0"]


# --- the encoder ---------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("count, zlen", [(1, 1), (1, SYM), (3, 2 * SYM + 5), (20, 20 * SYM), (21, 20 * SYM + 700), (91, 91 * SYM - 1)])
def test_every_parity_packet_of_a_one_codeword_chunk_equals_the_reference(drv, count, zlen):
    total = shape(count)[0] * shape(count)[1]
    got = drv(*[f"ENC {count} {zlen} 9 {s}" for s in range(total)])
    z = frame(zlen, 9)
    assert got == [parity_ref(z, count, s).hex() for s in range(total)]


def test_a_chunk_of_several_codewords_interleaves_them_and_every_parity_packet_equals_the_reference(drv):
    count, zlen = 481, 481 * SYM - 123                                           # 3 codewords of 161/160/160 packets, 9 parity each
    assert shape(count) == (3, 9)
    picks = [0, 1, 2, 3, 4, 5, 13, 14, 15, 24, 25, 26]
    got = drv(*[f"ENC {count} {zlen} 4 {s}" for s in picks])
    z = frame(zlen, 4)
    assert got == [parity_ref(z, count, s).hex() for s in picks]


def test_a_short_last_packet_is_zero_padded_in_the_arithmetic(drv):
    assert drv(f"ENC 3 {2 * SYM + 1} 1 0") == [parity_ref(frame(2 * SYM + 1, 1), 3, 0).hex()]


def test_the_encoder_writes_the_whole_payload_even_when_nothing_contributes(drv):
    (out,) = drv("ENC 1 1 0 0")
    assert len(out) == 2 * SYM and out == parity_ref(frame(1, 0), 1, 0).hex()


# --- the receiver's bookkeeping --------------------------------------------------------------------------------------------------------------


def test_a_parity_packet_is_taken_once_and_counted_in_its_own_codeword_and_a_second_copy_changes_nothing(drv):
    count = 481                                                                  # 3 codewords: parity seq s belongs to codeword s % 3
    got = drv("RESET", f"TAKE {count} 0 7", f"TAKE {count} 1 8", f"TAKE {count} 4 9", f"TAKE {count} 0 99", f"TAKE {count} 5 5")
    assert got == ["1 1 0 0 7 8", "1 1 1 0 8 9", "1 1 2 0 9 10", "0 1 2 0 7 8", "1 1 2 1 5 6"]


def test_a_taken_packet_keeps_all_of_its_payload_and_its_neighbours_stay_empty(drv):
    got = drv("DIRTY", f"TAKE 100 3 66")
    assert got[0] == "0 0 0 0" and got[1].split()[0] == "1" and got[1].split()[-2:] == ["66", "67"]


def test_reset_forgets_the_parity_in_hand_and_the_rebuilt_ones(drv):
    assert drv("DIRTY") == ["0 0 0 0"]
    got = drv("RESET", "TAKE 100 2 1", "SETFIX 7", "RESET", "TAKE 100 2 1", "FIXED 7")
    assert got == ["1 1 0 0 1 2", "1 1 0 0 1 2", "0"]


def test_unfix_says_whether_the_packet_had_been_rebuilt_and_forgets_it(drv):
    assert drv("RESET", "UNFIX 9", "SETFIX 9", "SETFIX 10", "UNFIX 9", "UNFIX 9", "FIXED 10", "SETFIX 3839", "UNFIX 3839") == [
        "0 0", "1 0", "0 0", "1", "1 0"]


# --- repair --------------------------------------------------------------------------------------------------------------------------------


def scen(drv, count, zlen, lost_data, lost_par=(), rev=0, seed=3):
    ld = ",".join(map(str, lost_data)) or "-"
    lp = ",".join(map(str, lost_par)) or "-"
    (line,) = drv(f"SCEN {count} {zlen} {seed} {ld} {lp} {rev}")
    taken, same, fixed, tail, again = line.split("; ")
    assert same.startswith("same=") and fixed.startswith("fixed=") and tail.startswith("tail=") and again.startswith("again=")
    assert tail == "tail=1", line                                              # nothing past the end of the frame was ever written
    return taken.split(), same[5:], fixed[6:].split(), again[6:].split()


def test_one_lost_packet_is_rebuilt_exactly_when_the_first_parity_packet_arrives(drv):
    taken, same, fixed, again = scen(drv, 20, 20 * SYM, [7])
    assert taken[0] == "1" and same == "1" and fixed == ["7"]
    assert set(again) <= {"0"}


def test_every_packet_of_a_codeword_can_be_the_lost_one_including_the_short_last_packet(drv):
    count, zlen = 21, 20 * SYM + 55                                            # 1 codeword, 2 parity; the last packet carries 55 bytes
    for lost in range(count):
        taken, same, fixed, _ = scen(drv, count, zlen, [lost])
        assert same == "1" and fixed == [str(lost)] and taken[0] == "1", lost


def test_with_one_parity_packet_every_position_of_a_codeword_can_be_the_lost_one(drv):
    """The first row of the first codeword of 20 packets has the coefficient 1 at position 0 (1 / (0 ^ (1 + 0))): the elimination meets a
    pivot of exactly 1 there, which is the value a pivot search must not skip."""
    for lost in range(20):
        taken, same, fixed, _ = scen(drv, 20, 20 * SYM, [lost])
        assert taken == ["1"] and same == "1" and fixed == [str(lost)], lost


def test_two_losses_wait_for_the_second_parity_packet_and_are_then_rebuilt_together(drv):
    taken, same, fixed, _ = scen(drv, 21, 21 * SYM, [3, 18])
    assert taken == ["0", "2"] and same == "1" and fixed == ["3", "18"]


def test_more_holes_than_parity_in_hand_rebuilds_nothing_at_all_and_not_a_part_of_them(drv):
    taken, same, fixed, _ = scen(drv, 21, 21 * SYM, [3, 18, 19], [])
    assert taken == ["0", "0"] and same == "0" and fixed == []


def test_a_codeword_with_no_hole_and_a_codeword_with_no_parity_in_hand_report_zero(drv):
    taken, same, fixed, _ = scen(drv, 20, 20 * SYM, [])
    assert taken == ["0"] and same == "1" and fixed == []
    taken, same, fixed, _ = scen(drv, 20, 20 * SYM, [5], [0])
    assert taken == [] and same == "0" and fixed == []


def test_the_parity_rows_that_arrived_are_used_and_not_the_first_rows(drv):
    taken, same, fixed, _ = scen(drv, 21, 21 * SYM, [4], [0])                    # parity packet 0 is lost; packet 1 is the only one in hand
    assert taken == ["1"] and same == "1" and fixed == ["4"]
    taken, same, fixed, _ = scen(drv, 41, 41 * SYM, [4, 30], [0, 1], rev=0)       # rows 0 and 1 lost, row 2 only: one parity for two holes
    assert taken == ["0"] and same == "0"
    taken, same, fixed, _ = scen(drv, 41, 41 * SYM, [4, 30], [0], rev=1)          # rows 2 and 1 arrive (reversed order): enough for two holes
    assert same == "1" and fixed == ["4", "30"] and taken[-1] == "2"


def test_the_codewords_of_an_interleaved_chunk_are_repaired_each_by_its_own_parity(drv):
    count, zlen = 481, 481 * SYM - 9
    lost = [0, 1, 2, 3, 4, 5, 100, 101, 102, 300, 301, 302]                      # consecutive packets: a burst spreads over the 3 codewords
    taken, same, fixed, again = scen(drv, count, zlen, lost, [])
    assert same == "1" and sorted(map(int, fixed)) == lost
    assert sum(map(int, taken)) == len(lost)
    assert set(again) == {"0"}                                                   # rebuilt packets are not rebuilt twice


def test_the_last_packet_is_rebuilt_only_up_to_the_end_of_the_frame(drv):
    count, zlen = 25, 24 * SYM + 77
    taken, same, fixed, _ = scen(drv, count, zlen, [24, 2], [])
    assert same == "1" and fixed == ["2", "24"]
    (line,) = drv(f"SCEN {count} {zlen} 3 24 - 0")
    assert "; tail=1; " in line                                                    # nothing past the frame was written (the 0xAA tail is intact)


def test_the_largest_codeword_rebuilds_as_many_holes_as_it_has_parity_rows(drv):
    count = 240
    assert shape(count) == (1, 12)
    taken, same, fixed, _ = scen(drv, count, count * SYM - 3, list(range(5, 240, 20)))                # 12 holes, 12 parity packets
    assert same == "1" and len(fixed) == 12 and taken[-1] == "12"


def test_a_lost_parity_packet_in_a_wave_that_lost_nothing_else_is_just_taken(drv):
    taken, same, fixed, _ = scen(drv, 20, 20 * SYM, [], [])
    assert taken == ["0"] and fixed == []


# --- the XOR codec -------------------------------------------------------------------------------------------------------------------------


def xor_parity(group):
    out = bytearray(SYM)
    for off in range(0, len(group), SYM):
        for i, b in enumerate(group[off:off + SYM]):
            out[i] ^= b
    return bytes(out)


@pytest.mark.parametrize("nbytes", [1, SYM - 1, SYM, SYM + 1, 2 * SYM, 5 * SYM - 100, 32 * SYM, 32 * SYM - 1])
def test_the_xor_parity_is_the_xor_of_the_packets_with_the_last_one_zero_padded(drv, nbytes):
    (par,) = drv(f"FEC {nbytes} 5 -1")
    assert par == xor_parity(frame(nbytes, 5)).hex()


@pytest.mark.parametrize("nbytes", [1, SYM, SYM + 1, 2 * SYM, 3 * SYM - 100, 7 * SYM + 1, 32 * SYM - 1, 32 * SYM])
def test_any_one_missing_packet_is_rebuilt_exactly_whatever_the_stale_bytes_in_its_slot(drv, nbytes):
    packets = -(-nbytes // SYM)
    lines = drv(*[f"FEC {nbytes} 3 {m}" for m in range(packets)])
    assert lines[1::2] == ["1"] * packets
