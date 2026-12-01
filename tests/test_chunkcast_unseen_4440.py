"""#4440 (Nadav, 01/12): the receiver counts the missing packets and reports them -- the engine must know how many were lost.

`loss_shape.lost` covers the chunks a pass saw a packet of; a chunk none of whose packets arrived was "unknown" (interfaces.md). Now the
receiver says `unseen_chunks` and `unseen_packets` (the data packets of every chunk a live target still lacks and the pass never counted,
by the index's own `zlen`), so lost + unseen_packets is the whole.

**Negative control:** ``agent/chunkcast.c`` back to the base (no `cc_loss_unseen`): both new keys are missing from the JSON, and the
test of the whole count fails on `KeyError` -- a behaviour, not an import. The guard (a clean pass says 0 and 0) fails there too, and
passes with the fix: a clean pass must not invent loss.
"""
from __future__ import annotations

import json

import pytest

import chunkcast_rig as C
from native import requires_native

pytestmark = requires_native("gcc", "zstd", posix=True, why="Linux chunkcast loopback")


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("unseen-bin"))


@pytest.fixture(scope="module")
def img(cc, tmp_path_factory):
    return C.build(tmp_path_factory.mktemp("unseen-img"), cc / "fanout", kind="raw")


def _shape(cc, img, tmp_path, rule):
    relay = C.Relay(1, rule)
    disk, state, session = img.blank(tmp_path / "disk"), tmp_path / "state", C.new_session()
    try:
        rx = C.recv(cc, img, [disk], relay.listen(0), session, state, tag=tmp_path / "rx")
        tx = C.send(cc, img, relay.addr, session, tag=tmp_path / "tx")
        assert tx.wait() == 0, tx.log()
        assert rx.wait() == 0, rx.log()
    finally:
        relay.close()
    line, = [s for s in rx.out.read_text().splitlines() if s.startswith("loss_shape ")]
    return json.loads(line.split(" ", 1)[1])


def _per(img, k):
    return (img.zlens[k] + 1439) // 1440            # the data packets of chunk k


@pytest.mark.parametrize("gone,partial", [({0, 3}, None), ({1, 3}, (0, 7))], ids=["the-big-chunk-gone", "one-packet-of-it-lost"])
def test_chunks_that_never_arrived_are_counted_in_packets(cc, img, tmp_path, gone, partial):
    """(neg) Whole chunks lost on the wire (chunk 0 is 2914 packets, the others one each); with `partial`, one packet of chunk 0 too:
    `lost` says that one, `unseen_*` the chunks nothing of which arrived, and lost + unseen_packets is every packet that did not."""
    def rule(receiver, kind, chunk, seq, packet):
        if kind == C.DATA and (chunk in gone or (chunk, seq) == partial):
            return []
        return [packet]

    shape = _shape(cc, img, tmp_path, rule)
    assert shape["unseen_chunks"] == 2, shape
    assert shape["unseen_packets"] == sum(_per(img, k) for k in gone), shape
    assert shape["lost"] == (1 if partial else 0), shape
    assert shape["lost"] + shape["unseen_packets"] == sum(_per(img, k) for k in gone) + (1 if partial else 0)


def test_a_clean_pass_invents_no_loss(cc, img, tmp_path):
    """Guard: nothing dropped -- nothing unseen. A report that says 0 here is a measurement, not a missing field."""
    shape = _shape(cc, img, tmp_path, lambda receiver, kind, chunk, seq, packet: [packet])
    assert (shape["unseen_chunks"], shape["unseen_packets"], shape["lost"]) == (0, 0, 0), shape
