"""#4681 (second slice): CHUNKCAST_FEC=rs, Reed-Solomon packet repair in interleaved codewords.

Two layers. The codec alone (agent/chunkcast_rs.c in a small C program: every chunk size that matters, as many losses
per codeword as there are parity packets, and one more than that). And real send/recv processes over the loopback relay:
1% random loss of a whole 4MiB chunk, packets chosen by a fixed seed, which the XOR switch does not survive and
`rs` does; `off` is the legacy wire byte for byte, and `rs` adds only parity of its own kind (~5%) to it."""
import json
import random
import re
import struct
import subprocess

import pytest

import chunkcast_rig as C
from native import requires_native
from test_chunk_b3_3332 import b3_list

pytestmark = requires_native("gcc", "zstd", posix=True, why="Linux chunkcast loopback")

AGENT = C.REPO / "agent"
RSPAR, PARITY, DATA = 5, 4, 2


def shape(count):
    """The contract of chunkcast_rs.h, restated: codewords, and parity packets in each."""
    groups = max(1, -(-count // 240))
    return groups, -(-(-(-count // groups)) // 20)

HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
#include "chunkcast_rs.c"
/* argv: count, lost data packets per codeword, seed. Prints: total parity, lost, rebuilt, bytes equal. */
int main(int argc, char **argv)
{
    (void)argc;
    uint32_t count = (uint32_t)atoi(argv[1]), per = (uint32_t)atoi(argv[2]);
    srand((unsigned)atoi(argv[3]));
    uint32_t zlen = (count - 1) * RS_SYM + 1 + (uint32_t)rand() % RS_SYM;       /* the last packet is short */
    struct cc_rs_shape sh = cc_rs_shape(count);
    unsigned char *z = malloc((size_t)count * RS_SYM + RS_SYM), *d = malloc((size_t)count * RS_SYM + RS_SYM);
    unsigned char seen[RS_CMAX / 8 + 1] = { 0 }, (*par)[RS_SYM] = malloc((size_t)sh.groups * sh.parity * RS_SYM);
    struct cc_rs *rs = malloc(sizeof *rs);
    for (size_t i = 0; i < (size_t)count * RS_SYM; i++) z[i] = (unsigned char)rand();
    memset(d, 0xAA, (size_t)count * RS_SYM);
    for (uint32_t s = 0; s < cc_rs_total(count); s++) cc_rs_encode(par[s], z, zlen, count, s);
    cc_rs_reset(rs);
    unsigned char lost_data[RS_CMAX] = { 0 }, lost_par[RS_PMAX] = { 0 };
    uint32_t lost = 0;
    for (unsigned g = 0; g < sh.groups; g++) {
        uint32_t members = 0;
        for (uint32_t q = g; q < count; q += sh.groups) members++;
        for (uint32_t n = 0; n < per && n < members;) {                 /* `per` distinct data packets of this codeword */
            uint32_t q = g + ((uint32_t)rand() % members) * sh.groups;
            if (!lost_data[q]) { lost_data[q] = 1; n++; lost++; }
        }
        for (unsigned n = 0; n + per < sh.parity;) {                    /* and only `per` parity rows are left */
            unsigned j = (unsigned)rand() % sh.parity;
            if (!lost_par[j * sh.groups + g]) { lost_par[j * sh.groups + g] = 1; n++; }
        }
    }
    for (uint32_t q = 0; q < count; q++)
        if (!lost_data[q]) {
            size_t at = (size_t)q * RS_SYM, n = zlen - at < RS_SYM ? zlen - at : RS_SYM;
            memcpy(d + at, z + at, n);
            seen[q >> 3] |= (unsigned char)(1u << (q & 7));
        }
    unsigned rebuilt = 0;
    for (uint32_t s = 0; s < cc_rs_total(count); s++)                   /* in the order the sender sends them */
        if (!lost_par[s] && cc_rs_take(rs, count, s, par[s])) rebuilt += cc_rs_repair(rs, d, seen, count, zlen, s);
    printf("%u %u %u %d\n", cc_rs_total(count), lost, rebuilt, memcmp(z, d, zlen) == 0);
    return 0;
}
"""


@pytest.fixture(scope="module")
def codec(tmp_path_factory):
    out = tmp_path_factory.mktemp("rs-codec")
    src = out / "harness.c"
    src.write_text(HARNESS)
    done = subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-pthread", f"-I{AGENT}", "-o", str(out / "h"),
                           str(src)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert done.returncode == 0, done.stdout + done.stderr

    def run(count, per, seed):
        p = subprocess.run([str(out / "h"), str(count), str(per), str(seed)], capture_output=True, text=True,
                           timeout=60, stdin=subprocess.DEVNULL)
        assert p.returncode == 0, p.stderr
        total, lost, rebuilt, same = map(int, p.stdout.split())
        return total, lost, rebuilt, bool(same)

    return run


def test_the_cost_is_about_five_percent_and_the_shape_is_the_one_in_the_contract(codec):
    for count, parity in {1: 1, 3: 1, 20: 1, 21: 2, 91: 5, 240: 12, 241: 14, 2800: 144, 2959: 156}.items():
        assert codec(count, 0, 1)[0] == parity == shape(count)[0] * shape(count)[1], count
    assert 0.049 <= 144 / 2800 <= 0.052                      # the measured case of #4681: ~140 parity packets a chunk


@pytest.mark.parametrize("count", [1, 2, 3, 20, 21, 91, 240, 241, 481, 1000, 2800, 2959])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_as_many_losses_per_codeword_as_there_are_parity_packets_are_rebuilt_exactly(codec, count, seed):
    per = shape(count)[1]                                    # the most one codeword can lose
    _, lost, rebuilt, same = codec(count, per, seed)
    assert lost >= 1
    assert (rebuilt, same) == (lost, True), (count, per)


@pytest.mark.parametrize("count", [91, 2800])
def test_one_loss_more_than_the_parity_can_cover_is_not_rebuilt_and_does_not_pretend(codec, count):
    groups, parity = shape(count)
    _, lost, rebuilt, same = codec(count, parity + 1, 7)
    assert rebuilt == 0 and not same and lost == (parity + 1) * groups


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("rs-bin"))


@pytest.fixture(scope="module")
def img(cc, tmp_path_factory):
    return C.build(tmp_path_factory.mktemp("rs-img"), cc / "fanout", kind="raw", chunks=1)


def _packets(cc, img, tmp_path, monkeypatch, env):
    monkeypatch.delitem(C.ENV, "CHUNKCAST_FEC", raising=False)
    if env is not None:
        monkeypatch.setitem(C.ENV, "CHUNKCAST_FEC", env)
    wire = []

    def keep(receiver, kind, chunk, seq, packet):
        wire.append(packet)
        return []

    relay = C.Relay(1, keep)
    try:
        tx = C.send(cc, img, relay.addr, C.new_session(), tag=tmp_path / "sender")
        assert tx.wait() == 0, tx.log()
    finally:
        relay.close()
    return wire


def test_rs_adds_parity_of_its_own_kind_to_the_unchanged_data_and_off_adds_nothing(cc, img, tmp_path, monkeypatch):
    for sub in ("a", "b"):
        (tmp_path / sub).mkdir()
    off = _packets(cc, img, tmp_path / "a", monkeypatch, "off")
    rs = _packets(cc, img, tmp_path / "b", monkeypatch, "rs")
    data = [p for p in rs if p[4] == DATA]
    parity = [p for p in rs if p[4] == RSPAR]
    assert not [p for p in off if p[4] in (PARITY, RSPAR)]
    assert len(data) == len([p for p in off if p[4] == DATA]) == -(-len(img.frame(0)) // 1440)
    groups, per = shape(len(data))
    assert len(parity) == groups * per and 0.04 < len(parity) / len(data) < 0.06
    assert not [p for p in rs if p[4] == PARITY]                      # not the XOR kind
    seqs = sorted(struct.unpack_from(">I", p, 28)[0] for p in parity)
    assert seqs == list(range(len(parity)))
    assert all(len(p) == 16 + 16 + 1440 for p in parity)
    strip = lambda wire: [p[:8] + p[16:] for p in wire if p[4] != RSPAR]  # noqa: E731 (the session sits at 8..16)
    assert strip(rs) == strip(off)                                    # the legacy packets, untouched, in the same order


def _lost_by_seed(img, seed):
    """1% of everything a sender puts out for chunk 0 (data and parity both), picked by a fixed seed."""
    rng = random.Random(seed)
    count = -(-len(img.frame(0)) // 1440)
    total = shape(count)[0] * shape(count)[1]
    return ({s for s in range(count) if rng.random() < 0.01}, {s for s in range(total) if rng.random() < 0.01})


def _lossy(lost_data, lost_parity):
    def rule(receiver, kind, chunk, seq, packet):
        if kind == DATA and seq in lost_data:
            return []
        if kind == RSPAR and struct.unpack_from(">I", packet, 28)[0] in lost_parity:
            return []
        return [packet]
    return rule


@pytest.mark.parametrize("sender,receiver,repaired", [
    ("rs", "rs", True),
    ("on", "on", False),      # the XOR switch: a group with two losses stays lost, and that is most chunks at 1% (2.1%)
    ("off", "off", False),
    ("rs", "off", False),     # the receiver's own switch decides: parity it did not ask for is not used
    ("rs", "on", False),      # the XOR receiver does not take the other kind either
    ("off", "rs", False),     # nothing to repair with: the loss stands and nothing breaks
])
def test_one_percent_random_loss_of_a_whole_chunk_is_repaired_only_by_rs_on_both_sides(
        cc, img, tmp_path, monkeypatch, sender, receiver, repaired):
    lost_data, lost_parity = _lost_by_seed(img, 4681)
    assert 10 <= len(lost_data) <= 60                                # ~29 of 2,900: the loss is real, and the seed fixed it
    monkeypatch.delitem(C.ENV, "CHUNKCAST_FEC", raising=False)
    monkeypatch.setitem(C.ENV, "CHUNKCAST_FEC", sender)
    listed, digest = b3_list(cc, img, tmp_path)
    relay = C.Relay(1, _lossy(lost_data, lost_parity))
    disk, state, session = img.blank(tmp_path / "disk"), tmp_path / "state", C.new_session()
    env = {**{k: v for k, v in C.ENV.items() if k != "CHUNKCAST_FEC"}, "CHUNKCAST_FEC": receiver}
    try:
        rx = C.recv(cc, img, [disk], relay.listen(0), session, state, tag=tmp_path / "rx", env=env,
                    extra=("--b3-file", str(listed), "--b3-file-hash", digest))
        tx = C.send(cc, img, relay.addr, session, tag=tmp_path / "tx")
        assert tx.wait() == 0, tx.log()
        assert rx.wait() == 0, rx.log()
    finally:
        relay.close()
    have = {0} if repaired else set()
    assert C.state_of(state)[str(disk)]["durable"] == have
    assert disk.read_bytes() == img.expected(have)
    line, = [s for s in rx.out.read_text().splitlines() if s.startswith("loss_shape ")]
    assert json.loads(line.split(" ", 1)[1])["lost"] == len(lost_data)    # the loss was seen as it was, then repaired


def test_a_value_that_is_not_off_on_or_rs_is_refused_and_rs_passes_the_switch(cc):
    for verb in ("send", "recv"):
        bad = subprocess.run([str(cc / "chunkcast"), verb, "--session", C.new_session(), "--pass", "1"],
                             env={**C.ENV, "CHUNKCAST_FEC": "rss"}, capture_output=True, text=True, timeout=30,
                             stdin=subprocess.DEVNULL)
        assert bad.returncode == 2 and re.search(r"CHUNKCAST_FEC=rss is not off or on", bad.stdout + bad.stderr)
        ok = subprocess.run([str(cc / "chunkcast"), verb, "--session", C.new_session(), "--pass", "1"],
                            env={**C.ENV, "CHUNKCAST_FEC": "rs"}, capture_output=True, text=True, timeout=30,
                            stdin=subprocess.DEVNULL)
        assert "is not off or on" not in ok.stdout + ok.stderr
