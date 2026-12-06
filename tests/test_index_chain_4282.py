"""#4282, slice 1 (shadow mode): the index chain of a direct send, computed by the receiver itself.

`server/rounds/indexchain.py` is a pure function that nothing in the stream calls yet. These tests fix the rule
(`docs/design/direct-streaming-index-4280.md`, conditions 1-3 and 8) before a chunk depends on it:

- the chain is computed from the bytes received, never taken from the sender (no argument carries a `chain_k`);
- `chain_0` is committed to the live image, the partition and the index header;
- an injected, replaced, dropped, repeated or reordered segment is caught by name or by a different last value;
- a manifest without `index_chain` is refused (no downgrade).

**Negative control** (the PR's body has the numbers): with `server/rounds/indexchain.py` mutated at the rule each
test pins (the `seq` check, the image id in `chain_0`, the length in a link), that test fails on its own assertion.
"""

from __future__ import annotations

import pytest

from server.rounds import indexchain as ic

HEADER = {"kind": "partclone", "chunk_bytes": 4194304, "head_bytes": 1048576, "head_zbytes": 51200,
          "head_xxh64": "00000000deadbeef", "data_bytes": 8589934592, "chunks": 2048, "file_zbytes": 5368709120}
IMAGE = "live_0123456789abcdef"

# BLAKE3 of the bytes (i % 251 for i in range(n)), from the `blake3` 1.0.11 package; n = 0 and 1 are the spec's own vectors.
VECTORS = {
    0: "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262",
    1: "2d3adedff11b61f14c886e35afa036736dcd87a74d27b5c1510225d0f592e213",
    65: "de1e5fa0be70df6d2be8fffd0e99ceaa8eb6e8c93a63f2d8d1c30ecb6b263dee",
    1025: "d00278ae47eb27b34faecf67b4fe263f82d5412916c1ffd97c8cb7fb814b8444",
    3073: "7124b49501012f81cc7f11ca069ec9226cecb8a2c850cfe644e327d22d3e1cd3",
    8192: "aae792484c8efe4f19e2ca7d371d8c467ffb10748d8a5a1ae579948f718a2a63",
}


def segments(count: int = 3) -> list[tuple[int, bytes]]:
    return [(k, (f"segment {k}\n" + "".join(f"{k * 256 + r} 4096 {r:016x}\n" for r in range(256))).encode())
            for k in range(count)]


def last(segs=None, image=IMAGE, part=0, header=HEADER) -> str:
    return ic.compute_chain(image, part, header, segs if segs is not None else segments())


@pytest.mark.parametrize("size", sorted(VECTORS))
def test_blake3_matches_published_vectors(size):
    assert ic.blake3(bytes(i % 251 for i in range(size))).hex() == VECTORS[size]


def test_chain_is_verified_when_nothing_was_touched():
    assert ic.verify_chain(IMAGE, 0, HEADER, segments(), last()) is None
    assert len(last()) == 64 and last() == last()


def test_a_modified_segment_is_caught():
    segs = segments()
    seq, data = segs[1]
    segs[1] = (seq, data.replace(b"4096", b"4097", 1))
    assert ic.verify_chain(IMAGE, 0, HEADER, segs, last()) is not None


def test_an_injected_segment_is_caught():
    segs = segments()
    injected = segs[:2] + [(2, b"2 4096 0000000000000000\n")] + [(3, segs[2][1])]
    assert ic.verify_chain(IMAGE, 0, HEADER, injected, last()) is not None


def test_a_segment_cut_short_or_dropped_is_caught():
    segs = segments()
    cut = segs[:2] + [(2, segs[2][1][:-1])]
    assert ic.verify_chain(IMAGE, 0, HEADER, cut, last()) is not None
    assert ic.verify_chain(IMAGE, 0, HEADER, segs[:2], last()) is not None


def test_reordered_segments_are_refused_by_name():
    segs = segments()
    swapped = [segs[1], segs[0], segs[2]]
    problem = ic.verify_chain(IMAGE, 0, HEADER, swapped, last())
    assert problem is not None and "expected" in problem


def test_a_hole_or_a_repeat_in_seq_is_refused_by_name():
    segs = segments()
    for bad in ([segs[0], segs[2]], [segs[0], segs[1], segs[1]], [(1, segs[0][1])]):
        problem = ic.verify_chain(IMAGE, 0, HEADER, bad, last())
        assert problem is not None and "expected" in problem


def test_same_bytes_with_a_renumbered_seq_give_another_value():
    data = segments()[0][1]
    one = ic.chain_step(ic.chain_0(IMAGE, 0, HEADER), 0, data)
    other = ic.chain_step(ic.chain_0(IMAGE, 0, HEADER), 1, data)
    assert one != other


def test_chain_0_is_committed_to_the_image_the_partition_and_every_header_field():
    base = last()
    assert last(image="live_fedcba9876543210") != base
    assert last(part=1) != base
    for name, value in (("kind", "raw"), ("chunk_bytes", 1048576), ("head_bytes", 0), ("head_zbytes", 1),
                        ("head_xxh64", "ffffffffffffffff"), ("data_bytes", 1), ("chunks", 2049), ("file_zbytes", 1)):
        assert last(header={**HEADER, name: value}) != base, name


def test_a_stream_for_another_partition_does_not_verify_here():
    problem = ic.verify_chain(IMAGE, 1, HEADER, segments(), last(part=0))
    assert problem is not None and "not the index_chain" in problem


def test_a_header_field_missing_is_refused_not_defaulted():
    header = {k: v for k, v in HEADER.items() if k != "chunks"}
    problem = ic.verify_chain(IMAGE, 0, header, segments(), last())
    assert problem is not None and "chunks" in problem


def test_a_manifest_without_index_chain_is_refused():
    for missing in (None, ""):
        problem = ic.verify_chain(IMAGE, 0, HEADER, segments(), missing)
        assert problem is not None and "no index_chain" in problem


def test_no_segments_is_not_equal_to_anything():
    assert ic.verify_chain(IMAGE, 0, HEADER, [], last()) == "chain: no segment at all"


def test_the_chain_is_not_a_plain_hash_of_the_concatenation():
    segs = segments(1)
    assert last(segs) != ic.blake3(segs[0][1]).hex()


def test_the_api_takes_no_chain_value_from_the_sender():
    import inspect
    names = set(inspect.signature(ic.compute_chain).parameters) | set(inspect.signature(ic.verify_chain).parameters)
    assert not {"chain", "chain_k", "claimed_chain", "segment_chain"} & names
