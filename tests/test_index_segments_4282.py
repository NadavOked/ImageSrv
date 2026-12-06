"""#4282, slice 2 (shadow): `server/rounds/indexsegments.py` -- the intake of an index that grows in segments.

Conditions 7, 8 and 12 of the security review (`docs/design/direct-streaming-index-4280.md`). Nothing calls the module yet,
so these tests pin the state machine itself:

- a segment is final: the same bytes again are the same segment, other bytes are a contradiction that FAILS the stream
  (named), a hole is refused and not stored, and nothing is taken after `seal`;
- `seal()` computes the chain by itself from the segments it kept; a missing `index_chain` is refused (no downgrade) and a
  different one fails the stream; a failed stream can never be sealed afterwards;
- only live images; `chunks` is bounded before anything is allocated; the size of a segment, the number of segments and the
  bytes of all the open indexes of one image are capped;
- the open index is a thing apart: it is not a file of `LiveStore` and it writes nothing.

**Negative control** (the PR's body has the numbers): with `indexsegments.py` mutated at the rule each test pins (the
`seq` comparison, the bytes comparison, the chain check in `seal`, the total cap) that test fails on its own assertion.
"""

from __future__ import annotations

import pytest

from server.rounds import indexchain as ic
from server.rounds import indexsegments as seg

IMAGE = "live_0123abcd"
HEADER = {"kind": "partclone", "chunk_bytes": 4194304, "head_bytes": 1048576, "head_zbytes": 51200,
          "head_xxh64": "00000000deadbeef", "data_bytes": 8589934592, "chunks": 2048, "file_zbytes": 5368709120}


def segs(count: int = 3, size: int = 300) -> list[bytes]:
    return [(f"segment {k}\n".encode() + bytes((k + i) % 251 for i in range(size))) for k in range(count)]


def chain_of(data: list[bytes], image=IMAGE, part=0, header=HEADER) -> str:
    return ic.compute_chain(image, part, header, list(enumerate(data)))


def filled(data=None, part=0) -> seg.OpenIndex:
    index = seg.OpenIndex(IMAGE, part, HEADER)
    for k, d in enumerate(data or segs()):
        assert index.put(k, d) == "stored"
    return index


def refused(call, code: str):
    with pytest.raises(seg.SegmentError) as err:
        call()
    assert err.value.code == code, str(err.value)
    return err.value


# ---- opening ---------------------------------------------------------------------------------------------------------


def test_only_a_live_image_has_an_open_index():
    for bad in ("img_7f3a91", "live_0123456789abcdef", "", None, "live_XYZ12345"):
        refused(lambda bad=bad: seg.OpenIndex(bad, 0, HEADER), "bad_image")


def test_a_header_with_a_field_missing_is_refused_by_name():
    header = {k: v for k, v in HEADER.items() if k != "head_xxh64"}
    assert "head_xxh64" in str(refused(lambda: seg.OpenIndex(IMAGE, 0, header), "bad_header"))


@pytest.mark.parametrize("chunks", [0, -1, True, "2048", 2.0, seg.INDEX_MAX // seg.ROW_BYTES + 1])
def test_chunks_is_bounded_before_anything_is_allocated(chunks):
    refused(lambda: seg.OpenIndex(IMAGE, 0, {**HEADER, "chunks": chunks}), "bad_header")


def test_the_biggest_allowed_chunks_opens():
    assert seg.OpenIndex(IMAGE, 0, {**HEADER, "chunks": seg.INDEX_MAX // seg.ROW_BYTES}).ready() == 0


# ---- a segment is final ----------------------------------------------------------------------------------------------


def test_segments_in_order_are_stored_and_counted():
    index = filled()
    assert index.ready() == 3 and index.bytes_held == sum(len(s) for s in segs())


def test_the_same_segment_again_is_the_same_segment():
    index = filled()
    assert index.put(1, segs()[1]) == "same" and index.ready() == 3 and index.failed is None


def test_the_same_number_with_other_bytes_fails_the_stream_by_name():
    index = filled()
    err = refused(lambda: index.put(1, segs()[1] + b"x"), "conflict")
    assert "segment 1" in str(err) and index.failed is not None
    refused(lambda: index.put(3, segs(4)[3]), "failed")                       # nothing is taken after it
    refused(lambda: index.seal(chain_of(segs())), "failed")                   # and it can never be sealed
    assert index.sealed is False


def test_a_hole_is_refused_and_not_stored_and_does_not_fail_the_stream():
    index = filled(segs(2))
    refused(lambda: index.put(3, b"x" * 10), "hole")
    assert index.ready() == 2 and index.failed is None
    assert index.put(2, segs(3)[2]) == "stored"


@pytest.mark.parametrize("seq", [-1, "1", None, 1.0, True])
def test_a_segment_number_that_is_not_a_number_is_refused(seq):
    refused(lambda: seg.OpenIndex(IMAGE, 0, HEADER).put(seq, b"abc"), "hole")


@pytest.mark.parametrize("data", [b"", None, "text", 5])
def test_an_empty_or_non_bytes_segment_is_refused(data):
    refused(lambda: seg.OpenIndex(IMAGE, 0, HEADER).put(0, data), "too_big")


# ---- seal computes by itself -----------------------------------------------------------------------------------------


def test_seal_returns_the_index_when_the_chain_is_the_one_computed():
    index = filled()
    assert index.seal(chain_of(segs())) == b"".join(segs()) and index.sealed is True


def test_nothing_is_taken_after_seal():
    index = filled()
    index.seal(chain_of(segs()))
    refused(lambda: index.put(3, b"x"), "sealed")
    refused(lambda: index.put(0, segs()[0]), "sealed")                        # not even the same bytes
    refused(lambda: index.seal(chain_of(segs())), "sealed")


@pytest.mark.parametrize("missing", [None, "", 0, 5, b"abc"])
def test_a_manifest_without_index_chain_is_refused_and_the_index_stays_open(missing):
    index = filled()
    refused(lambda: index.seal(missing), "no_chain")
    assert index.sealed is False and index.failed is None, "a missing field is a refusal, not a failure of the stream"
    assert index.seal(chain_of(segs())) == b"".join(segs()), "the manifest may be sent again"


def test_a_chain_that_is_not_the_one_computed_fails_the_stream_by_name():
    index = filled()
    wrong = chain_of(segs(2))
    err = refused(lambda: index.seal(wrong), "chain")
    assert "index_chain" in str(err) and index.sealed is False and index.failed is not None


def test_the_chain_follows_the_bytes_that_were_kept_not_the_ones_offered():
    kept = filled(segs())
    other = segs()
    other[1] = other[1][:-1] + b"!"
    refused(lambda: kept.seal(chain_of(other)), "chain")


def test_a_chain_of_another_partition_or_image_does_not_seal():
    refused(lambda: filled(part=1).seal(chain_of(segs(), part=0)), "chain")
    refused(lambda: filled().seal(chain_of(segs(), image="live_ffffffff")), "chain")


def test_sealing_an_index_with_no_segment_is_refused_by_name():
    refused(lambda: seg.OpenIndex(IMAGE, 0, HEADER).seal(chain_of(segs())), "chain")


# ---- caps ------------------------------------------------------------------------------------------------------------


def test_a_segment_over_the_cap_is_refused_and_one_at_the_cap_is_taken():
    index = seg.OpenIndex(IMAGE, 0, HEADER)
    refused(lambda: index.put(0, b"x" * (seg.SEGMENT_MAX + 1)), "too_big")
    assert index.put(0, b"x" * seg.SEGMENT_MAX) == "stored"


def test_the_number_of_segments_is_capped(monkeypatch):
    monkeypatch.setattr(seg, "SEGMENTS_MAX", 3)
    index = filled(segs(3, 10))
    refused(lambda: index.put(3, b"x"), "too_many")
    assert index.ready() == 3


def test_all_the_open_indexes_of_one_image_share_one_total(monkeypatch):
    monkeypatch.setattr(seg, "IMAGE_BYTES_MAX", 1000)
    book = seg.OpenIndexes()
    book.open(IMAGE, 0, HEADER)
    book.open(IMAGE, 1, HEADER)
    assert book.put(IMAGE, 0, 0, b"a" * 600) == "stored"
    refused(lambda: book.put(IMAGE, 1, 0, b"b" * 401), "over_total")          # 600 + 401 > 1000, in the OTHER partition
    assert book.put(IMAGE, 1, 0, b"b" * 400) == "stored"
    book.open("live_aaaaaaaa", 0, HEADER)
    assert book.put("live_aaaaaaaa", 0, 0, b"c" * 900) == "stored", "another image has a total of its own"


def test_the_number_of_open_indexes_is_capped(monkeypatch):
    monkeypatch.setattr(seg, "OPEN_MAX", 2)
    book = seg.OpenIndexes()
    book.open(IMAGE, 0, HEADER)
    book.open(IMAGE, 1, HEADER)
    assert book.open(IMAGE, 1, HEADER) is book.get(IMAGE, 1), "opening again is the same index"
    refused(lambda: book.open(IMAGE, 2, HEADER), "full")


def test_a_segment_for_an_index_nobody_opened_is_refused():
    refused(lambda: seg.OpenIndexes().put(IMAGE, 0, 0, b"x"), "bad_header")


def test_forget_drops_every_index_of_an_image_and_only_that_image():
    book = seg.OpenIndexes()
    book.open(IMAGE, 0, HEADER)
    book.open(IMAGE, 1, HEADER)
    book.open("live_aaaaaaaa", 0, HEADER)
    assert book.forget(IMAGE) == 2 and book.get(IMAGE, 0) is None and book.get("live_aaaaaaaa", 0) is not None


# ---- a thing apart (condition 7) -------------------------------------------------------------------------------------


def test_an_open_index_writes_nothing_and_is_not_in_the_live_store(tmp_path):
    from server.rounds import directchunk                                    # noqa: PLC0415
    store = directchunk.LiveStore(tmp_path)
    index = filled()
    index.seal(chain_of(segs()))
    assert list(tmp_path.iterdir()) == [], "no file, no placeholder: the sealed index is the route's to place"
    assert not store.part_path(IMAGE, 0).exists()
    assert not hasattr(index, "index_xxh64"), "an index that grew has no XXH64 of its own: only the chain closes it"
